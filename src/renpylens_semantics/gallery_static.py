"""Read gallery catalog expressions and getter syntax without running game code.

Catalog loops enumerate data, including entries hidden by category/page filters.
Persistent state stays symbolic, so the exported unlock rule never depends on a save.
"""
import ast
import copy
import types

from .expressions import source
from .function_effects import plain_container, plain_scalar
from .function_source import function_syntax
from .runtime_compat import static_attribute, string_types
from .static_values import constant_value


class Unresolved(Exception):
    pass


class CatalogReader(object):
    def __init__(self, registry):
        self.registry = registry
        self.active = set()
        self.fields_active = set()
        self.derived_cache = {}
        self.class_rules = {}
        self.references = dict((id(value), name) for name, value in vars(registry.renpy.store).items()
                               if not plain_scalar(value) and not plain_container(value))
        self.values = {}
        self.reference_names = {}
        for name, value in vars(registry.renpy.store).items():
            if id(value) in self.references:
                self.reference_names.setdefault(id(value), []).append(name)
            if plain_container(value):
                self.remember(value, name)

    def remember(self, value, path):
        pending = [(value, path)]
        while pending:
            value, path = pending.pop()
            if plain_scalar(value) or id(value) in self.references:
                continue
            self.references[id(value)] = path
            if plain_container(value):
                rows = value.items() if isinstance(value, dict) else enumerate(value)
                pending.extend((item, path + '[%r]' % (key,)) for key, item in rows)

    def native_eval(self):
        from .engine_contracts import native_function
        api = vars(self.registry.renpy.store).get('renpy', self.registry.renpy)
        return native_function(getattr(api, 'eval', None), 'py_eval', ('renpy.python',))

    def literal(self, value):
        if isinstance(value, ast.AST):
            return copy.deepcopy(value)
        if plain_scalar(value):
            return ast.parse(repr(value), mode='eval').body
        if id(value) in self.references:
            return ast.parse(self.references[id(value)], mode='eval').body
        if plain_container(value):
            if isinstance(value, dict):
                return ast.Dict(keys=[self.literal(k) for k in value], values=[self.literal(v) for v in value.values()])
            return ast.List(elts=[self.literal(item) for item in value], ctx=ast.Load())
        raise Unresolved()

    def field(self, value, name):
        # Read instance dictionaries, never properties or game attribute hooks.
        if name == '__class__':
            return type(value)
        if isinstance(value, type) and name == '__name__':
            return type.__getattribute__(value, '__name__')
        descriptor = static_attribute(value if isinstance(value, type) else type(value), name, None)
        if descriptor is None and isinstance(value, type):
            descriptor = static_attribute(type(value), name, None)
        if isinstance(value, type) and plain_container(descriptor):
            return descriptor
        if isinstance(descriptor, property):
            call = ast.parse('item.%s()' % name, mode='eval').body
            result = self.returned(call, {'item': value})
            if result is None:
                raise Unresolved()
            try:
                return self.read(result)
            except Unresolved:
                pass
            return result
        dictionary = static_attribute(type(value), '__dict__', None)
        if type(dictionary) not in (types.GetSetDescriptorType, types.MemberDescriptorType):
            raise Unresolved()
        try:
            fields = object.__getattribute__(value, '__dict__')
        except (AttributeError, TypeError):
            raise Unresolved()
        if name not in fields:
            raise Unresolved()
        if id(value) in self.references:
            self.remember(fields[name], self.references[id(value)] + '.' + name)
        # Cached lock fields must describe their source rule, rather than the
        # boolean computed from the player's current persistent data at init.
        token = (id(value), name)
        if type(fields[name]) is bool and token not in self.fields_active:
            self.fields_active.add(token)
            try:
                if token not in self.derived_cache:
                    self.derived_cache[token] = self.derived_field(value, name, fields)
                derived = self.derived_cache[token]
                if derived is not None:
                    return derived
            finally:
                self.fields_active.remove(token)
        if isinstance(fields[name], string_types):
            for reference in self.reference_names.get(id(value), ()):
                self.values[reference + '.' + name] = fields[name]
        return fields[name]

    def derived_field(self, value, name, fields):
        cls = type(value)
        if cls not in self.class_rules:
            rules = []
            for base in cls.__mro__:
                for method in vars(base).values():
                    if type(method) is types.FunctionType:
                        syntax = function_syntax(method, self.registry.renpy)
                        if syntax is not None and 'renpy.seen_' in source(syntax):
                            rules.append(syntax)
            self.class_rules[cls] = rules
        for syntax in self.class_rules[cls]:
                scope = {'self': value}
                for part in ast.walk(syntax):
                    if isinstance(part, ast.Assign) and isinstance(part.value, ast.Name):
                        for target in part.targets:
                            if isinstance(target, ast.Attribute) and source(target.value) == 'self' and target.attr in fields:
                                scope[part.value.id] = fields[target.attr]
                def assigned(statements):
                    for statement in statements:
                        if isinstance(statement, ast.Assign) and any(source(t) == 'self.' + name for t in statement.targets):
                            if 'renpy.seen_' in source(statement.value):
                                return self.expand(statement.value, scope)
                        elif isinstance(statement, ast.If):
                            test = self.expand(statement.test, scope)
                            known_value, known = constant_value(source(test))
                            if known:
                                result = assigned(statement.body if known_value else statement.orelse)
                            else:
                                yes, no = assigned(statement.body), assigned(statement.orelse)
                                result = ast.IfExp(test=test, body=yes, orelse=no) if yes is not None and no is not None else None
                            if result is not None:
                                return result
                    return None
                result = assigned(syntax.body)
                if result is not None:
                    return result
        return None

    def read(self, node, bindings=None, depth=0):
        bindings = bindings or {}
        if depth > 32:
            raise Unresolved()
        read = lambda part: self.read(part, bindings, depth + 1)
        def symbolic(part):
            try:
                return read(part)
            except Unresolved:
                return self.expand(part, bindings)
        try:
            return ast.literal_eval(node)
        except (ValueError, TypeError):
            pass
        if isinstance(node, ast.Name):
            if node.id in bindings:
                return bindings[node.id]
            if node.id in ('persistent', 'renpy', 'config'):
                raise Unresolved()
            store = vars(self.registry.renpy.store)
            if node.id in store:
                return store[node.id]
        if isinstance(node, ast.Lambda):
            return self.expand(node, bindings)
        if isinstance(node, ast.Attribute):
            return self.field(read(node.value), node.attr)
        if isinstance(node, (ast.List, ast.Tuple)):
            values = []
            for item in node.elts:
                if isinstance(item, getattr(ast, 'Starred', ())):
                    values.extend(read(item.value))
                else:
                    values.append(symbolic(item))
            return tuple(values) if isinstance(node, ast.Tuple) else values
        if isinstance(node, ast.Dict):
            result = {}
            for k, v in zip(node.keys, node.values):
                if k is None:
                    result.update(read(v))
                else:
                    result[read(k)] = symbolic(v)
            return result
        if isinstance(node, (ast.ListComp, ast.GeneratorExp, ast.DictComp)):
            scopes = [bindings]
            for generator in node.generators:
                expanded = []
                for scope in scopes:
                    values = self.read(generator.iter, scope, depth + 1)
                    if not plain_container(values):
                        raise Unresolved()
                    for value in values:
                        local = dict(scope)
                        self.bind(generator.target, value, local)
                        expanded.append(local)
                scopes = expanded
            # UI category filters must not hide catalog entries in the export.
            if isinstance(node, ast.DictComp):
                result = {}
                for scope in scopes:
                    key = self.read(node.key, scope, depth + 1)
                    try:
                        result[key] = self.read(node.value, scope, depth + 1)
                    except Unresolved:
                        result[key] = self.expand(node.value, scope)
                return result
            result = []
            for scope in scopes:
                try:
                    result.append(self.read(node.elt, scope, depth + 1))
                except Unresolved:
                    result.append(self.expand(node.elt, scope))
            return result
        if isinstance(node, ast.IfExp):
            try:
                test = read(node.test)
                if plain_container(test):
                    return read(node.body if test else node.orelse)
            except Unresolved:
                pass
            alternatives = []
            for part in (node.body, node.orelse):
                try:
                    alternatives.append(read(part))
                except Unresolved:
                    pass
            collections = [value for value in alternatives if plain_container(value) and isinstance(value, (list, tuple))]
            if collections:
                return [item for value in collections for item in value]
        if isinstance(node, ast.Subscript):
            value = read(node.value)
            if not plain_container(value) and not isinstance(value, string_types):
                raise Unresolved()
            index = node.slice.value if isinstance(node.slice, getattr(ast, 'Index', ())) else node.slice
            if isinstance(index, ast.Slice):
                index = slice(read(index.lower) if index.lower else None, read(index.upper) if index.upper else None,
                              read(index.step) if index.step else None)
            else:
                index = read(index)
            try:
                return value[index]
            except (KeyError, IndexError, TypeError):
                raise Unresolved()
        if isinstance(node, ast.Call):
            if source(node.func) == 'renpy.eval' and len(node.args) == 1:
                if self.native_eval():
                    text = read(node.args[0])
                    if isinstance(text, string_types):
                        return read(ast.parse(text, mode='eval').body)
            if isinstance(node.func, ast.Name):
                if node.func.id == 'callable' and len(node.args) == 1:
                    return isinstance(read(node.args[0]), ast.Lambda)
                if node.func.id == 'getattr' and len(node.args) in (2, 3):
                    name = read(node.args[1])
                    if isinstance(name, string_types):
                        owner = self.expand(node.args[0], bindings)
                        return ast.Attribute(value=owner, attr=name, ctx=ast.Load())
                if node.func.id == 'isinstance' and len(node.args) == 2:
                    kind = {'list': list, 'tuple': tuple, 'dict': dict, 'str': string_types, 'basestring': string_types,
                            'bool': bool, 'int': int, 'float': float}.get(source(node.args[1]))
                    if kind is not None:
                        value = read(node.args[0])
                        if isinstance(value, ast.AST):
                            value, known = constant_value(source(value))
                            if not known:
                                raise Unresolved()
                        return isinstance(value, kind)
                    kind = vars(self.registry.renpy.store).get(source(node.args[1]))
                    if isinstance(kind, type):
                        return kind in type(read(node.args[0])).__mro__
                if node.func.id in ('any', 'all') and len(node.args) == 1:
                    values = read(node.args[0])
                    if plain_container(values):
                        expressions = [value if isinstance(value, ast.AST) else ast.parse(repr(value), mode='eval').body for value in values]
                        if not expressions:
                            return node.func.id == 'all'
                        return expressions[0] if len(expressions) == 1 else ast.BoolOp(op=ast.Or() if node.func.id == 'any' else ast.And(), values=expressions)
                if node.func.id in ('_', 'list', 'tuple') and len(node.args) == 1:
                    value = read(node.args[0])
                    if node.func.id == '_' and isinstance(value, string_types):
                        return value
                    if plain_container(value):
                        return list(value) if node.func.id == 'list' else tuple(value)
                if node.func.id == 'filter' and len(node.args) == 2:
                    values = read(node.args[1])
                    if not plain_container(values):
                        raise Unresolved()
                    try:
                        fn = read(node.args[0])
                        if isinstance(fn, ast.Lambda):
                            parameter = fn.args.args[0]
                            name = getattr(parameter, 'arg', getattr(parameter, 'id', ''))
                            result = []
                            for item in values:
                                test = self.expand(fn.body, dict(bindings, **{name: item}))
                                truth, known = constant_value(source(test))
                                if not known or truth:
                                    result.append(item)
                            return result
                    except Unresolved:
                        pass
                    return values
                if node.func.id in ('range', 'enumerate', 'len', 'min', 'max'):
                    args = [read(arg) for arg in node.args]
                    if node.func.id == 'range' and all(type(arg) is int for arg in args):
                        return list(range(*args))
                    if node.func.id == 'enumerate' and args and plain_container(args[0]):
                        return list(enumerate(*args))
                    if node.func.id == 'len' and len(args) == 1 and plain_container(args[0]):
                        return len(args[0])
                    if node.func.id in ('min', 'max') and args and all(plain_scalar(arg) for arg in args):
                        return (min if node.func.id == 'min' else max)(args)
            if isinstance(node.func, ast.Attribute):
                owner = read(node.func.value)
                args = [read(arg) for arg in node.args]
                if plain_container(owner) and isinstance(owner, dict):
                    if not args and node.func.attr in ('items', 'values', 'keys'):
                        return list(getattr(dict, node.func.attr)(owner))
                    if node.func.attr == 'get' and 1 <= len(args) <= 2:
                        return dict.get(owner, *args)
                if isinstance(owner, string_types) and node.func.attr == 'format' and all(plain_scalar(arg) for arg in args):
                    return owner.format(*args)
                if isinstance(owner, string_types) and node.func.attr in ('startswith', 'endswith', 'lower', 'upper', 'strip', 'split', 'rsplit') and all(plain_scalar(arg) or isinstance(arg, tuple) and all(plain_scalar(v) for v in arg) for arg in args):
                    return getattr(owner, node.func.attr)(*args)
            returned = self.returned(node, bindings)
            if returned is not None:
                return self.read(returned, {}, depth + 1)
        # Fold arithmetic/comparisons only after replacing catalog fields.
        if isinstance(node, (ast.BinOp, ast.UnaryOp, ast.Compare, ast.BoolOp, ast.IfExp)):
            folded = self.expand(node, bindings, fold=False)
            value, known = constant_value(source(folded))
            if known:
                return value
        raise Unresolved()

    def returned(self, call, bindings):
        receiver = None
        if isinstance(call.func, ast.Attribute):
            try:
                receiver = self.read(call.func.value, bindings)
            except Unresolved:
                return None
            function = static_attribute(receiver if isinstance(receiver, type) else type(receiver), call.func.attr, None)
            if function is None and isinstance(receiver, type):
                function = static_attribute(type(receiver), call.func.attr, None)
            if isinstance(function, property):
                function = function.fget
            if isinstance(function, classmethod):
                function = function.__func__
        else:
            function = vars(self.registry.renpy.store).get(source(call.func))
        if type(function) is not types.FunctionType or id(function) in self.active:
            return None
        filename = getattr(function, '__code__', getattr(function, 'func_code', None)).co_filename.replace('\\', '/')
        if (function.__module__ or '').startswith('renpy.') or '/renpy/common/' in '/' + filename:
            return None
        syntax = function_syntax(function, self.registry.renpy)
        if not isinstance(syntax, ast.FunctionDef) or syntax.args.vararg or syntax.args.kwarg:
            return None
        parameters = list(getattr(syntax.args, 'posonlyargs', ())) + list(syntax.args.args)
        names = [getattr(item, 'arg', getattr(item, 'id', '')) for item in parameters]
        scope = dict(bindings)
        actuals = ([receiver] if receiver is not None else [])
        try:
            actuals += [self.read(arg, bindings) for arg in call.args]
            if len(actuals) > len(names):
                return None
            scope.update(zip(names, actuals))
            scope.update((item.arg, self.read(item.value, bindings)) for item in call.keywords)
            for name, default in zip(names[len(names)-len(syntax.args.defaults):], syntax.args.defaults):
                if name not in scope:
                    scope[name] = self.read(default, bindings)
            if any(name not in scope for name in names):
                return None
        except Unresolved:
            return None

        def body(statements, local):
            for index, statement in enumerate(statements):
                if isinstance(statement, ast.Return):
                    return self.expand(statement.value, local) if statement.value is not None else ast.parse('None', mode='eval').body
                if isinstance(statement, ast.Assign) and all(isinstance(target, ast.Name) for target in statement.targets):
                    try:
                        value = self.read(statement.value, local)
                    except Unresolved:
                        value = self.expand(statement.value, local)
                    for target in statement.targets:
                        local[target.id] = value
                elif isinstance(statement, ast.If):
                    test = self.expand(statement.test, local)
                    value, known = constant_value(source(test))
                    rest = statements[index+1:]
                    if known:
                        return body((statement.body if value else statement.orelse) + rest, dict(local))
                    yes, no = body(statement.body + rest, dict(local)), body(statement.orelse + rest, dict(local))
                    return ast.IfExp(test=test, body=yes, orelse=no) if yes is not None and no is not None else None
                elif isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Constant if hasattr(ast, 'Constant') else ast.Str):
                    continue
                else:
                    return None
            return None

        self.active.add(id(function))
        try:
            return body(syntax.body, scope)
        except Unresolved:
            return None
        finally:
            self.active.remove(id(function))

    def expand(self, node, bindings, fold=True):
        reader = self
        class Expand(ast.NodeTransformer):
            def visit(self, item):
                if item is None:
                    return None
                # Only bound catalog values become constants. Unbound story/UI
                # variables and all persistent reads remain symbolic.
                if isinstance(item, (ast.Attribute, ast.Subscript, ast.Call)) or isinstance(item, ast.Name) and item.id in bindings:
                    try:
                        value = reader.read(item, bindings)
                        return reader.literal(value)
                    except Unresolved:
                        pass
                if isinstance(item, ast.Call):
                    evaluator = source(item.func) == 'eval'
                    if source(item.func) == 'renpy.eval':
                        evaluator = reader.native_eval()
                    if evaluator and len(item.args) == 1:
                        try:
                            text = reader.read(item.args[0], bindings)
                            if isinstance(text, string_types):
                                return self.visit(ast.parse(text, mode='eval').body)
                        except (Unresolved, SyntaxError):
                            pass
                    returned = reader.returned(item, bindings)
                    if returned is not None:
                        return returned
                return super(Expand, self).visit(item)
        result = Expand().visit(copy.deepcopy(node))
        if fold:
            value, known = constant_value(source(result))
            if known:
                return ast.parse(repr(value), mode='eval').body
        return result

    def replay_calls(self, node, scope, active=None, guard='True'):
        """Follow action wrappers to native replay calls, retaining their gates."""
        active = set() if active is None else active
        expanded = self.expand(node, scope)
        for call in ast.walk(expanded):
            if not isinstance(call, ast.Call):
                continue
            name = source(call.func)
            if name == 'Replay':
                yield call, guard
            elif name == 'renpy.call_replay':
                replay = copy.deepcopy(call)
                replay.func = ast.Name(id='Replay', ctx=ast.Load())
                replay.keywords.append(ast.keyword(arg='locked', value=ast.parse('False', mode='eval').body))
                yield replay, guard
            elif name == 'Function' and call.args:
                target = ast.Call(func=call.args[0], args=call.args[1:], keywords=call.keywords)
                for result in self.replay_function(target, scope, active, guard):
                    yield result

    def replay_function(self, call, bindings, active, guard):
        receiver = None
        if isinstance(call.func, ast.Lambda):
            syntax, function = call.func, call.func
        else:
            if isinstance(call.func, ast.Attribute):
                try:
                    receiver = self.read(call.func.value, bindings)
                except Unresolved:
                    return
                function = static_attribute(type(receiver), call.func.attr, None)
            else:
                function = vars(self.registry.renpy.store).get(source(call.func))
            if type(function) is not types.FunctionType:
                return
            syntax = function_syntax(function, self.registry.renpy)
        if syntax is None or id(function) in active or syntax.args.vararg or syntax.args.kwarg:
            return
        names = [getattr(arg, 'arg', getattr(arg, 'id', '')) for arg in list(getattr(syntax.args, 'posonlyargs', ())) + list(syntax.args.args)]
        local = dict(bindings)
        def read(node):
            try:
                return self.read(node, bindings)
            except Unresolved:
                return self.expand(node, bindings)
        args = ([receiver] if receiver is not None else []) + [read(arg) for arg in call.args]
        local.update(zip(names, args))
        local.update((kw.arg, read(kw.value)) for kw in call.keywords)
        for name, default in zip(names[len(names)-len(syntax.args.defaults):], syntax.args.defaults):
            if name not in local:
                local[name] = read(default)
        if any(name not in local for name in names):
            return
        active = active | {id(function)}
        def body(statements, scope, when):
            for statement in statements:
                if isinstance(statement, ast.If):
                    test = source(self.expand(statement.test, scope))
                    for result in body(statement.body, dict(scope), '(%s) and (%s)' % (when, test)):
                        yield result
                    for result in body(statement.orelse, dict(scope), '(%s) and not (%s)' % (when, test)):
                        yield result
                elif isinstance(statement, ast.Assign):
                    try:
                        value = self.read(statement.value, scope)
                    except Unresolved:
                        value = self.expand(statement.value, scope)
                    for target in statement.targets:
                        if isinstance(target, ast.Name):
                            scope[target.id] = value
                elif isinstance(statement, (ast.Expr, ast.Return)) and statement.value is not None:
                    for result in self.replay_calls(statement.value, scope, active, when):
                        yield result
                    # A Function(lambda: helper(...)) invokes the helper directly.
                    if isinstance(statement.value, ast.Call) and source(statement.value.func) not in ('Replay', 'renpy.call_replay', 'Function'):
                        for result in self.replay_function(statement.value, scope, active, when):
                            yield result
        statements = [ast.Expr(value=syntax.body)] if isinstance(syntax, ast.Lambda) else syntax.body
        for result in body(statements, local, guard):
            yield result

    def scopes(self, item, initial=None):
        scopes = [dict(initial or {})]
        def locals_for(scope):
            for name, text in item.get('locals', {}).items():
                if initial and name in initial:
                    continue
                try:
                    scope[name] = self.read(ast.parse(text, mode='eval').body, scope)
                except (Unresolved, SyntaxError):
                    pass
            return scope
        for loop in item.get('loops', ()):
            expanded = []
            for scope in scopes:
                try:
                    local = locals_for(scope)
                    expression = ast.parse(loop['expression'], mode='eval').body
                    values = None
                    if isinstance(expression, ast.Call) and source(expression.func) == 'range':
                        # A paged UI iterates only the current page. Enumerate
                        # the underlying indexed catalog, independent of page.
                        texts = [item.get('source', ''), item.get('guard', '')] + list(item.get('locals', {}).values())
                        lengths = []
                        for text in texts:
                            if not text:
                                continue
                            for part in ast.walk(ast.parse(text, mode='eval')):
                                if isinstance(part, ast.Subscript) and source(part.slice) == loop['variable']:
                                    try:
                                        collection = self.read(part.value, local)
                                        if plain_container(collection):
                                            lengths.append(len(collection))
                                    except Unresolved:
                                        pass
                        if lengths:
                            values = list(range(max(lengths)))
                    if values is None:
                        if isinstance(expression, ast.Subscript):
                            collection = self.read(expression.value, local)
                            if plain_container(collection) and isinstance(collection, (list, tuple)) and collection and all(plain_container(v) and isinstance(v, (list, tuple)) for v in collection):
                                values = [v for page in collection for v in page]
                        if values is None:
                            values = self.read(expression, local)
                    if not plain_container(values):
                        raise Unresolved()
                    for value in values:
                        bound = dict(scope)
                        self.bind(ast.parse(loop['variable'], mode='eval').body, value, bound)
                        expanded.append(bound)
                except (Unresolved, SyntaxError):
                    return []
            scopes = expanded
        return [locals_for(scope) for scope in scopes]

    @staticmethod
    def bind(target, value, scope):
        if isinstance(target, ast.Name):
            scope[target.id] = value
        elif isinstance(target, (ast.Tuple, ast.List)) and plain_container(value) and len(target.elts) == len(value):
            for child, part in zip(target.elts, value):
                CatalogReader.bind(child, part, scope)
        else:
            raise Unresolved()
