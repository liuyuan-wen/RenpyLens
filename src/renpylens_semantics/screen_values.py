"""Follow finite screen records and action fields without creating game objects."""
import ast
import copy
import types

from .call_arguments import bind_call, expand_call
from .expressions import source
from .function_source import function_syntax
from .runtime_compat import literal_node, plain_class, static_attribute, string_literal
from .static_values import constant_value


def stable_default_bindings(record, registry, bindings):
    """Retain fresh native objects only when actions cannot change their callbacks."""
    from .data_types import data_shape
    from .screen_semantics import analyze_action_source
    from .static_values import substitute_source
    result = {}
    for item in record.get('defaults', ()):
        if item.get('guard'):
            continue
        text = substitute_source(item['source'], bindings)
        call = ast.parse(text, mode='eval').body
        if not isinstance(call, ast.Call):
            continue
        shape = data_shape(registry, call)
        effect = registry.resolve_call(call)
        if shape and shape.get('fields') and effect and effect.reason == 'native-adjustment-constructor':
            result[item['name']] = text
    if not result:
        return result
    for item in record.get('python', ()):
        if any(isinstance(node, ast.Name) and node.id in result for node in ast.walk(ast.parse(item['source']))):
            return {}
    names = tuple(result)
    for item in record.get('actions', ()):
        text = item['source'] if isinstance(item, dict) else item
        pending = [analyze_action_source(substitute_source(text, dict(bindings, **result)),
                                         call_resolver=registry.resolve_call)]
        while pending:
            action = pending.pop()
            if action.kind == 'unknown':
                return {}
            pending.extend(action.children)
            for effect in action.effects:
                for symbol in effect.may_write + ((effect.target,) if effect.target else ()):
                    while symbol.base is not None:
                        symbol = symbol.base
                    if symbol.kind == 'unknown' or symbol.kind in ('local', 'store') and symbol.name in names:
                        return {}
    return result


def record_constructor(text, registry):
    """Identify a fresh record whose fields can be traced from assignments."""
    from .engine_contracts import native_object_setter, native_function
    try:
        call = ast.parse(text, mode='eval').body
    except SyntaxError:
        return None
    if not isinstance(call, ast.Call):
        return None
    cls = registry.value(call.func)
    if (not plain_class(cls) or static_attribute(cls, '__getattribute__', None) is not object.__getattribute__
            or static_attribute(cls, '__getattr__', None) is not None or not native_object_setter(cls)):
        return None
    allocator = static_attribute(cls, '__new__', None)
    if type(allocator) is staticmethod:
        allocator = allocator.__func__
    if (static_attribute(type(cls), '__call__', None) is not type.__call__ or
            allocator is not object.__new__ and not native_function(
                allocator, '__new__', ('renpy.revertable', 'renpy.python'))):
        return None
    initializer = static_attribute(cls, '__init__', None)
    syntax = function_syntax(initializer, registry.renpy) if type(initializer) is types.FunctionType else None
    if not isinstance(syntax, ast.FunctionDef) or not syntax.args.args:
        return None
    if any(not isinstance(item, (ast.Assign, ast.Pass)) and not (
            isinstance(item, ast.Expr) and string_literal(item.value) is not None) for item in syntax.body):
        return None
    return cls, syntax


def expand_source(text, registry, bindings=None):
    from .function_registry import builtins
    environment = {name: ast.parse(value, mode='eval').body for name, value in (bindings or {}).items()}

    def sequence(node):
        return list(node.elts) if isinstance(node, (ast.List, ast.Tuple)) else None

    def bind(target, value, scope):
        if isinstance(target, ast.Name):
            scope[target.id] = value
        elif isinstance(target, (ast.List, ast.Tuple)) and sequence(value) is not None and len(target.elts) == len(value.elts):
            for child, item in zip(target.elts, value.elts):
                bind(child, item, scope)
        else:
            raise ValueError('symbolic-unpacking')

    def field(call, member, depth):
        record = record_constructor(source(call), registry)
        if record is None:
            return None
        cls, syntax = record
        descriptor = static_attribute(cls, member, None)
        if static_attribute(type(descriptor), '__set__', None) is not None:
            return None
        receiver = getattr(syntax.args.args[0], 'arg', getattr(syntax.args.args[0], 'id', ''))
        expanded = expand_call(registry, call, (), None, {})
        scope = bind_call(expanded, syntax.args, ast.Name(id=receiver, ctx=ast.Load())) if expanded else None
        if scope is None:
            return None
        positional = list(getattr(syntax.args, 'posonlyargs', ())) + list(syntax.args.args)
        defaults = dict(zip([getattr(arg, 'arg', getattr(arg, 'id', '')) for arg in positional][-len(syntax.args.defaults):],
                            syntax.args.defaults)) if syntax.args.defaults else {}
        defaults.update((arg.arg, value) for arg, value in zip(getattr(syntax.args, 'kwonlyargs', ()),
                         getattr(syntax.args, 'kw_defaults', ())) if value is not None)
        for name, value in defaults.items():
            scope.setdefault(name, value)
        fields = ast.Dict(keys=[], values=[])
        fields._screen_record = True
        scope[receiver] = fields
        for statement in syntax.body:
            if isinstance(statement, ast.Pass) or isinstance(statement, ast.Expr) and string_literal(statement.value) is not None:
                continue
            if not isinstance(statement, ast.Assign) or len(statement.targets) != 1:
                return None
            # Passing the fresh receiver to another function can change fields
            # already assigned by this initializer.
            if any((isinstance(part.func, ast.Attribute) and isinstance(part.func.value, ast.Name)
                    and part.func.value.id == receiver) or any(
                        isinstance(argument, ast.Name) and argument.id == receiver
                        for argument in list(part.args) + [kw.value for kw in part.keywords])
                   for part in ast.walk(statement.value) if isinstance(part, ast.Call)):
                return None
            target = statement.targets[0]
            value = simplify(statement.value, scope, depth + 1)
            if isinstance(target, ast.Name) and not any(isinstance(part, ast.Name) and part.id == receiver for part in ast.walk(statement.value)):
                scope[target.id] = value
            elif isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name) and target.value.id == receiver:
                fields.keys.append(literal_node(target.attr)); fields.values.append(value)
            else:
                return None
        for key, value in reversed(list(zip(fields.keys, fields.values))):
            if key.s == member:
                return value
        return None

    def simplify(node, scope, depth=0):
        if depth >= 64:
            return node
        if isinstance(node, ast.Name) and node.id in scope:
            nested = dict(scope); value = nested.pop(node.id)
            return simplify(value, nested, depth + 1)
        if isinstance(node, ast.ListComp):
            scopes = [dict(scope)]
            for generator in node.generators:
                pending = []
                for local in scopes:
                    values = sequence(simplify(generator.iter, local, depth + 1))
                    if values is None or len(pending) + len(values) > 256:
                        return node
                    for value in values:
                        bound = dict(local); bind(generator.target, value, bound)
                        tests = [constant_value(source(simplify(test, bound, depth + 1))) for test in generator.ifs]
                        if any(not known for value, known in tests):
                            return node
                        if all(value for value, known in tests):
                            pending.append(bound)
                scopes = pending
            return ast.List(elts=[simplify(node.elt, local, depth + 1) for local in scopes], ctx=ast.Load())
        result = copy.copy(node)
        for name, value in ast.iter_fields(node):
            if isinstance(value, ast.AST):
                setattr(result, name, simplify(value, scope, depth + 1))
            elif isinstance(value, list):
                setattr(result, name, [simplify(item, scope, depth + 1) if isinstance(item, ast.AST) else item for item in value])
        if isinstance(result, ast.Attribute):
            if isinstance(result.value, ast.Dict) and getattr(result.value, '_screen_record', False):
                for key, value in reversed(list(zip(result.value.keys, result.value.values))):
                    if string_literal(key) == result.attr:
                        return value
            if isinstance(result.value, ast.Call):
                value = field(result.value, result.attr, depth + 1)
                if value is not None:
                    return simplify(value, scope, depth + 1)
        if isinstance(result, ast.Call):
            candidate = registry.value(result.func)
            if candidate is builtins.len and len(result.args) == 1 and not result.keywords:
                values = sequence(result.args[0])
                if values is not None:
                    return literal_node(len(values))
            if candidate is builtins.enumerate and len(result.args) == 1 and not result.keywords:
                values = sequence(result.args[0])
                if values is not None and len(values) <= 256:
                    return ast.List(elts=[ast.Tuple(elts=[literal_node(index), value], ctx=ast.Load())
                                          for index, value in enumerate(values)], ctx=ast.Load())
        if isinstance(result, ast.Compare) and len(result.ops) == 1 and isinstance(result.ops[0], (ast.Is, ast.IsNot)):
            left, right = result.left, result.comparators[0]
            action = left if constant_value(source(right)) == (None, True) else right if constant_value(source(left)) == (None, True) else None
            if (isinstance(action, ast.Call) and isinstance(action.func, ast.Name)
                    and action.func.id in ('Jump', 'Call', 'Start', 'Replay', 'Return')
                    and registry.native_action(action.func.id)):
                from .python_semantics import analyze_ir
                effects = analyze_ir(source(action), call_resolver=registry.resolve_call)['effects']
                if all(effect.kind in ('value', 'presentation_constructor') for effect in effects):
                    return ast.parse(repr(isinstance(result.ops[0], ast.IsNot)), mode='eval').body
        if isinstance(result, ast.Subscript):
            index = result.slice.value if type(result.slice).__name__ == 'Index' else result.slice
            value, known = constant_value(source(index))
            values = sequence(result.value)
            if values is not None and known and isinstance(value, int) and -len(values) <= value < len(values):
                return values[value]
        if getattr(result, '_screen_record', False):
            return result
        value, known = constant_value(source(result))
        return ast.parse(repr(value), mode='eval').body if known else result

    try:
        return source(simplify(ast.parse(text, mode='eval').body, environment))
    except (SyntaxError, ValueError, TypeError):
        return text
