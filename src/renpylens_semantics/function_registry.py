"""Symbolic function summaries shared by graph construction and inspection."""
import ast
import types
from collections import OrderedDict
try:
    import __builtin__ as builtins
except ImportError:
    import builtins

from .expressions import source, parse_expression_ir
from .function_source import function_syntax
from .function_effects import plain_container, plain_scalar
from .model import EffectIR, ExprIR, SymbolRef, stable_digest
from .runtime_compat import literal_node, static_attribute, string_literal, string_types, plain_class

MUTATORS = frozenset(("append", "extend", "insert", "add", "update", "remove", "discard",
                      "clear", "pop", "popitem", "reverse", "sort", "setdefault"))
_static_attribute = static_attribute


def _candidate_field(candidate, member, missing=None):
    """Read plain data directly, without invoking game properties."""
    if plain_container(candidate) and isinstance(candidate, dict):
        return dict.get(candidate, member, missing)
    cls = type(candidate)
    try:
        if (_static_attribute(cls, '__getattribute__', None) is not object.__getattribute__
                or _static_attribute(cls, '__getattr__', None) is not None):
            return missing
        descriptor = _static_attribute(cls, member, None)
        if descriptor is not None and not isinstance(descriptor, types.FunctionType):
            return missing
        fields = object.__getattribute__(candidate, '__dict__')
    except (AttributeError, TypeError):
        return missing
    return fields.get(member, missing)


def _mapping_key_expressions(node):
    if isinstance(node, ast.Dict):
        return tuple(key for key in node.keys if key is not None)
    if isinstance(node, ast.Subscript):
        return (node.slice.value if type(node.slice).__name__ == 'Index' else node.slice,)
    if (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)
            and node.func.attr in ('get', 'pop', '__getitem__') and node.args):
        return (node.args[0],)
    return ()


def callable_module(candidate):
    if type(candidate) in (types.FunctionType, types.BuiltinFunctionType):
        return candidate.__module__
    if type(candidate) is type:
        # Extension classes expose __module__ through type's native descriptor.
        # No custom metaclass or game descriptor is invoked here.
        return type.__getattribute__(candidate, '__module__')
    if issubclass(type(candidate), type):
        return ''
    module = _static_attribute(candidate, '__module__', '')
    if type(module) is types.MemberDescriptorType:
        # Cython callables keep metadata in C slots. Reading a native member
        # descriptor cannot invoke a game property or custom __getattribute__.
        return module.__get__(candidate, type(candidate))
    return module


class FunctionRegistry(object):
    def __init__(self, renpy, screens=None):
        self.renpy = renpy
        store_module = getattr(renpy, 'python', None)
        store_dicts = getattr(store_module, 'store_dicts', None)
        primary_store = store_dicts.get('store') if hasattr(store_dicts, 'get') else None
        self.primary_store = primary_store if hasattr(primary_store, 'items') else {}
        self.summaries = {}
        self.ids = {}
        self.active = set()
        self.depth_limited = {}
        self.depth_limit_revision = 0
        self.summary_improvement_revision = 0
        self.screens = screens or {}
        self.screen_cache = {}
        self.active_screens = set()
        self.screen_cycle_revision = 0
        self.native_purity = {}
        self.class_types = {}
        self.class_type_cache = {}
        self.screen_text_cache = OrderedDict()
        self.screen_text_cache_size = 0
        self.attribute_value_cache = {}
        self.selector_collections = {}
        self.selector_parameters = {}
        self.return_parameters = {}
        # A registry describes one export snapshot; game code is never run
        # while its container and instance shapes are being inferred.
        self.runtime_shape_cache = {}
        self.callables = {}
        self.lexical_callables = {}
        self.class_field_shapes = {}
        self.assignment_shapes = {}
        self.class_selector_fields = {}
        self.screen_tag_nodes = ()
        self.screen_tag_inventory = None

    def callable_type(self, function):
        code = getattr(function, '__code__', getattr(function, 'func_code', None))
        native_owner = getattr(function, '__objclass__', None)
        module = getattr(function, '__module__', None) or getattr(native_owner, '__module__', '')
        name = (native_owner.__name__ + '.' if native_owner is not None else '') + function.__name__
        tag = 'callable:' + stable_digest([module, name,
                                          code.co_filename if code else '', code.co_firstlineno if code else 0])
        self.callables[tag] = function
        return tag

    def object_type(self, value):
        """Record ordinary class dispatch without invoking instance hooks."""
        if value is None or value is self.renpy.store or issubclass(type(value), types.ModuleType) or type(value) is type or plain_scalar(value) or plain_container(value):
            return None
        cls = type(value)
        if not plain_class(cls) or _static_attribute(cls, '__getattribute__', None) is not object.__getattribute__:
            return None
        if _static_attribute(cls, '__getattr__', None) is not None:
            return None
        methods = [(name, member) for base in cls.__mro__ for name, member in vars(base).items()
                   if type(member) is types.FunctionType]
        if not methods:
            return None
        dictionary = _static_attribute(cls, '__dict__', None)
        if dictionary is not None and type(dictionary) not in (types.GetSetDescriptorType, types.MemberDescriptorType):
            return None
        if type(dictionary) in (types.GetSetDescriptorType, types.MemberDescriptorType):
            if not issubclass(cls, dictionary.__objclass__):
                return None  # A slotted class can expose its metaclass's descriptor.
            fields = dictionary.__get__(value, cls)
            if any(name in fields for name, member in methods):
                return None
        return self.class_type(cls, methods)

    def class_type(self, cls, methods=None):
        cached = self.class_type_cache.get(id(cls))
        if cached:
            return cached[1]
        methods = methods if methods is not None else [(name, member) for base in cls.__mro__ for name, member in vars(base).items()
                                                       if type(member) is types.FunctionType]
        identity = {'module': cls.__module__, 'name': cls.__name__, 'methods': sorted(
            (name, getattr(member, '__code__', getattr(member, 'func_code', None)).co_filename,
             getattr(member, '__code__', getattr(member, 'func_code', None)).co_firstlineno) for name, member in methods)}
        tag = 'class:' + stable_digest(identity)
        self.class_types[tag] = cls
        self.class_type_cache[id(cls)] = (cls, tag)
        return tag

    def initializer_summary(self, cls, call, names, namespace, local_types):
        from .call_arguments import expand_call, bind_call
        from .data_types import data_shape
        initializer = _static_attribute(cls, '__init__', None)
        syntax = function_syntax(initializer, self.renpy) if type(initializer) is types.FunctionType else None
        if not isinstance(syntax, ast.FunctionDef):
            return None
        positional = list(getattr(syntax.args, 'posonlyargs', ())) + list(syntax.args.args)
        if not positional:
            return None
        call = expand_call(self, call, names, namespace, local_types)
        receiver_name = getattr(positional[0], 'arg', getattr(positional[0], 'id', ''))
        bound = bind_call(call, syntax.args, ast.Name(id=receiver_name, ctx=ast.Load())) if call else None
        if bound is None:
            return None
        facts = {name: data_shape(self, value, names, namespace, local_types)
                 for name, value in bound.items() if name != receiver_name}
        from .static_values import constant_value
        for name, value in bound.items():
            literal, known = constant_value(source(value))
            if name != receiver_name and known and type(literal) is bool:
                facts[name] = {'type': 'number', 'truth': literal}
        # Keep literal mode values only for fields that methods actually test.
        # Captions and asset paths must not create a summary per distinct text.
        if id(cls) not in self.class_selector_fields:
            fields = set()
            from .static_values import constant_value
            for base in cls.__mro__:
                for method in vars(base).values():
                    tree = function_syntax(method, self.renpy) if type(method) is types.FunctionType else None
                    if not isinstance(tree, ast.FunctionDef) or not tree.args.args:
                        continue
                    receiver = getattr(tree.args.args[0], 'arg', getattr(tree.args.args[0], 'id', ''))
                    for comparison in ast.walk(tree):
                        if not isinstance(comparison, ast.Compare) or len(comparison.ops) != 1 or not isinstance(comparison.ops[0], (ast.Eq, ast.NotEq)):
                            continue
                        left, right = comparison.left, comparison.comparators[0]
                        for field, literal in ((left, right), (right, left)):
                            value, known = constant_value(source(literal))
                            if (known and isinstance(value, string_types) and isinstance(field, ast.Attribute)
                                    and isinstance(field.value, ast.Name) and field.value.id == receiver):
                                fields.add(field.attr)
            self.class_selector_fields[id(cls)] = fields
        selectors = self.class_selector_fields[id(cls)]
        defaults = dict(zip([getattr(arg, 'arg', getattr(arg, 'id', '')) for arg in positional][-len(syntax.args.defaults):], syntax.args.defaults)) if syntax.args.defaults else {}
        defaults.update((arg.arg, value) for arg, value in zip(getattr(syntax.args, 'kwonlyargs', ()),
                        getattr(syntax.args, 'kw_defaults', ())) if value is not None)
        from .data_types import finite_strings
        for assignment in ast.walk(syntax):
            if not isinstance(assignment, ast.Assign) or not isinstance(assignment.value, ast.Name):
                continue
            if not any(isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name)
                       and target.value.id == receiver_name and target.attr in selectors for target in assignment.targets):
                continue
            parameter = assignment.value.id
            value = bound.get(parameter, defaults.get(parameter))
            if value is not None:
                values = finite_strings(self, value, names, namespace, local_types) if parameter in bound else finite_strings(self, value, namespace=initializer.__globals__)
                if values:
                    facts[parameter] = {'type': 'string', 'values': values}
        facts[receiver_name] = {'type': self.class_type(cls), 'fields': {}, 'fields_known': True}
        identifier = self.register(initializer, facts)
        return self.summaries.get(identifier) if identifier not in self.active else None

    def constructor_effect(self, cls, call, names, owner, namespace, local_types):
        """Bound native allocation and preserve the initializer's external writes."""
        from .engine_contracts import native_function, native_object_setter
        if not plain_class(cls) or _static_attribute(type(cls), '__call__', None) is not type.__call__:
            return None
        if _static_attribute(cls, '__del__', None) is not None:
            return None
        if _static_attribute(cls, '__getattribute__', None) is not object.__getattribute__ or _static_attribute(cls, '__getattr__', None) is not None:
            return None
        allocator = _static_attribute(cls, '__new__', None)
        if isinstance(allocator, staticmethod):
            allocator = allocator.__get__(None, cls)
        if allocator is not object.__new__ and not native_function(allocator, '__new__', ('renpy.revertable', 'renpy.python', 'renpy.object')):
            return None
        if not native_object_setter(cls):
            return None
        initializer = _static_attribute(cls, '__init__', None)
        if initializer is object.__init__ and not call.args and not call.keywords:
            return EffectIR('value', expression=parse_expression_ir(source(call), names, owner), reason='plain-data-constructor')
        if type(initializer) is not types.FunctionType:
            return None
        from .data_types import data_type, data_shape, SCALARS
        summary = self.initializer_summary(cls, call, names, namespace, local_types)
        if not summary or summary['precision'] == 'unknown':
            return None
        receiver_name = summary['positional_parameters'][0]
        parameter_types = summary['parameter_types']
        initializer_namespace = getattr(initializer, '__globals__', getattr(initializer, 'func_globals', {}))

        def fresh_receiver_mutations(called):
            # A helper can build its own fields before mutating them. Prove
            # ownership from that helper's syntax; borrowed fields and writes
            # hidden inside unrelated callees must keep the boundary opaque.
            receiver = called['positional_parameters'][0] if called.get('positional_parameters') else None
            if not receiver or not called.get('mutations'):
                return False
            tree = ast.parse(called['source']).body[0]
            owned = set()
            def field(target):
                return target.attr if isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name) and target.value.id == receiver else None
            containers = (ast.List,)
            for statement in tree.body:
                if not isinstance(statement, ast.Assign):
                    break
                if isinstance(statement.value, containers):
                    owned.update(name for name in (field(target) for target in statement.targets) if name)
            def own_symbol(raw):
                base = raw.get('base') or {}
                return (raw.get('kind') == 'attribute' and base.get('kind') == 'local'
                        and base.get('name') == receiver and base.get('owner') == called['function_id'])
            if not owned or any(not own_symbol(raw) or raw['member'] not in owned for raw in called['mutations']):
                return False
            for statement in ast.walk(tree):
                if isinstance(statement, ast.Assign):
                    if any(field(target) in owned for target in statement.targets) and not isinstance(statement.value, containers):
                        return False
                elif type(statement).__name__ == 'AnnAssign':
                    if field(statement.target) in owned and not isinstance(statement.value, containers):
                        return False
                elif isinstance(statement, (ast.For, ast.comprehension)):
                    if any(field(target) in owned for target in ast.walk(statement.target)):
                        return False
                elif isinstance(statement, ast.Delete):
                    if any(field(target) in owned for target in statement.targets):
                        return False
            nested = {source(node) for node in ast.walk(tree) if isinstance(node, ast.FunctionDef) and node is not tree}
            def operations(items, active=()):
                for operation in items:
                    for effect in list(operation.get('effects', ())) + list(operation.get('call_effects', ())):
                        writes = [raw for raw in effect.get('may_write', ()) if own_symbol(raw)]
                        if not writes:
                            continue
                        if effect.get('reason') == 'native-object-write':
                            return False
                        if effect['kind'] == 'mutate':
                            if effect.get('operator') != 'append' or any(raw['member'] not in owned for raw in writes):
                                return False
                        if effect['kind'] == 'assign' and effect.get('operator') != 'set':
                            target = effect.get('target') or {}
                            if own_symbol(target) and target['member'] not in owned:
                                return False
                        if effect['kind'] == 'function_call':
                            identifier = effect.get('reason', '')[9:] if effect.get('reason', '').startswith('function:') else ''
                            helper = self.summaries.get(identifier)
                            if (not helper or helper['source'] not in nested or identifier in active
                                    or not operations(helper['program']['operations'], active + (identifier,))):
                                return False
                    for branch in ('body', 'else', 'normal', 'finally'):
                        if not operations(operation.get(branch, ()), active):
                            return False
                return True
            return operations(called['program']['operations'])

        # List appends into fields allocated by this initializer stay local to
        # the new instance. Borrowed fields still require the normal boundary.
        owns_mutations = fresh_receiver_mutations(summary)
        declarations = ast.parse(summary['source'])
        global_targets = {name for node in ast.walk(declarations) if isinstance(node, ast.Global) for name in node.names}
        pending = list(summary['program']['operations'])
        while pending:
            operation = pending.pop()
            if operation['op'] not in ('assign', 'expression', 'global', 'pass', 'return', 'if', 'raise', 'for', 'break', 'continue'):
                return None
            if operation['op'] == 'for':
                iterable = ast.parse(operation['expression']['source'], mode='eval').body
                target = ast.parse(operation['target'], mode='eval').body
                if (data_type(self, iterable, summary['parameters'], initializer_namespace, parameter_types)
                        not in ('string', 'range', 'container') or
                        not all(isinstance(item, (ast.Name, ast.Tuple, ast.List, ast.Load)) for item in ast.walk(target)) or
                        any(item.id == receiver_name or item.id in global_targets
                            for item in ast.walk(target) if isinstance(item, ast.Name))):
                    return None
            if operation['op'] == 'if' and data_type(self, ast.parse(operation['condition']['source'], mode='eval').body,
                                                    summary['parameters'], initializer_namespace, parameter_types) not in SCALARS:
                return None
            if operation['op'] == 'return' and operation.get('expression') and operation['expression'].get('source') != 'None':
                return None
            for raw in list(operation.get('effects', ())) + list(operation.get('call_effects', ())):
                target = raw.get('target') or {}
                base = target.get('base') or {}
                fresh_field = target.get('kind') == 'attribute' and base.get('kind') == 'local' and base.get('name') == receiver_name
                local_assignment = target.get('kind') == 'local'
                external_assignment = target.get('kind') in ('store', 'module', 'persistent')
                if raw['kind'] == 'assign' and fresh_field and raw.get('operator') != 'set':
                    operators = {kind.__name__.lower(): kind for kind in (ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Pow)}
                    operator = operators.get(raw.get('operator'))
                    if operator:
                        expression = ast.BinOp(left=ast.Attribute(value=ast.Name(id=receiver_name, ctx=ast.Load()),
                            attr=target['member'], ctx=ast.Load()), op=operator(),
                            right=ast.parse(raw['expression']['source'], mode='eval').body)
                        shape = self.assignment_shapes.get(summary['function_id'], {}).get(source(expression))
                        if shape and shape['type'] in SCALARS:
                            continue
                if raw['kind'] == 'assign' and (fresh_field or local_assignment or external_assignment) and raw.get('operator') == 'set':
                    value = ast.parse(raw['expression']['source'], mode='eval').body
                    if isinstance(value, ast.Name):
                        continue
                    try:
                        ast.literal_eval(value)
                    except (ValueError, TypeError):
                        if self.assignment_shapes.get(summary['function_id'], {}).get(source(value)) is None:
                            return None
                    continue
                if raw['kind'] in ('value', 'presentation_constructor', 'function_call') and raw.get('precision') != 'unknown':
                    callee = self.summaries.get(raw.get('reason', '')[9:], {}) if raw.get('reason', '').startswith('function:') else {}
                    mutates_receiver = callee.get('mutations') and any(
                        (item.get('base') or {}).get('name') == receiver_name for item in raw.get('may_write', ()))
                    if not callee.get('termination') and (not mutates_receiver or fresh_receiver_mutations(callee)):
                        continue
                if raw['kind'] == 'mutate' and raw.get('precision') != 'unknown':
                    mutation = ast.parse(raw['expression']['source'], mode='eval').body
                    if owns_mutations:
                        continue
                    if (isinstance(mutation, ast.Call) and isinstance(mutation.func, ast.Attribute)
                            and not any(isinstance(item, ast.Name) and item.id == receiver_name for item in ast.walk(mutation.func.value))
                            and data_type(self, mutation.func.value, summary['parameters'], initializer_namespace,
                                          parameter_types) == 'container'):
                        continue
                return None
            for field in ('body', 'else', 'normal', 'finally'):
                pending.extend(operation.get(field, ()))
        expr = parse_expression_ir(source(call), names, owner)
        from .call_arguments import expand_call, bind_call
        from .python_semantics import _target_symbol
        from .static_values import constant_value
        expanded = expand_call(self, call, names, namespace, local_types)
        syntax = function_syntax(initializer, self.renpy)
        bindings = bind_call(expanded, syntax.args, ast.Name(id=receiver_name, ctx=ast.Load()))
        def bind(symbol):
            if symbol.kind == 'subscript' and symbol.base is not None and symbol.base.kind == 'local' and symbol.base.name in bindings:
                value = bindings[symbol.base.name]
                key, known = constant_value(symbol.index.source)
                selected = None
                if known and isinstance(value, (ast.Tuple, ast.List)) and isinstance(key, int) and -len(value.elts) <= key < len(value.elts):
                    selected = value.elts[key]
                elif known and isinstance(value, ast.Dict):
                    selected = next((item for index, item in zip(value.keys, value.values) if constant_value(source(index)) == (key, True)), None)
                if selected is not None:
                    return _target_symbol(selected, names, owner)
            if symbol.kind == 'local' and symbol.owner == summary['function_id']:
                if symbol.name in bindings:
                    return _target_symbol(bindings[symbol.name], names, owner)
                if symbol.name in summary['default_parameters']:
                    return SymbolRef('function_default', name=symbol.name, owner=summary['function_id'], precision='conservative')
            if symbol.base is not None:
                return SymbolRef(symbol.kind, base=bind(symbol.base), member=symbol.member,
                                 index=symbol.index, precision=symbol.precision)
            return symbol
        def external(symbol):
            base = symbol
            while base.base is not None:
                base = base.base
            return not (base.kind == 'local' and base.owner == summary['function_id'] and base.name == receiver_name)
        reads = list(expr.reads)
        for raw in summary['reads']:
            symbol = SymbolRef.from_dict(raw)
            if external(symbol):
                reads.append(bind(symbol))
        writes = tuple(bind(symbol) for symbol in (SymbolRef.from_dict(raw) for raw in summary['writes']) if external(symbol))
        return EffectIR('mutate' if writes else 'value', operator='construct' if writes else '', expression=expr,
                        may_read=tuple(reads), may_write=writes, precision='conservative',
                        reason='bounded-constructor-writes' if writes else 'plain-data-constructor')

    def constant_argument(self, node, names=(), namespace=None):
        from .static_values import constant_value, substitute_source
        value, known = constant_value(source(node))
        if known and plain_scalar(value) and not any(isinstance(item, ast.Call) for item in ast.walk(node)):
            return value, True
        text = source(node)
        constants = getattr(getattr(self.renpy, 'pyanalysis', None), 'constants', ())
        if isinstance(node, (ast.Name, ast.Attribute)) and not any(isinstance(item, ast.Name) and item.id in names for item in ast.walk(node)):
            key = text[6:] if text.startswith('store.') else text
            if key in constants:
                value = self.value(node, namespace)
                if plain_scalar(value):
                    return value, True
        if not isinstance(node, (ast.Name, ast.Attribute)) and not any(isinstance(item, ast.Call) for item in ast.walk(node)):
            bindings = {}
            for part in ast.walk(node):
                if isinstance(part, (ast.Name, ast.Attribute)):
                    candidate, closed = self.constant_argument(part, names, namespace)
                    if closed:
                        bindings[source(part)] = repr(candidate)
            value, known = constant_value(substitute_source(text, bindings))
            if known and plain_scalar(value):
                return value, True
        return None, False

    def register_screen_tags(self, nodes):
        from .screen_tags import collect_screen_tags
        collect_screen_tags(self, nodes)

    def hidden_screen_targets(self, target):
        from .screen_tags import hidden_screen_targets
        return hidden_screen_targets(self, target)

    def hide_screen_effects(self, target, bindings=None, caller_scope=((), ''), argument_types=None):
        targets, unknown = self.hidden_screen_targets(target)
        effects = ()
        for name in targets:
            added, errors = self.screen_effects(name, 'hide', bindings, caller_scope, argument_types)
            effects += added
            unknown += errors
        return effects, unknown

    def screen_effects(self, name, event='show', bindings=None, caller_scope=((), ''), argument_types=None):
        from .screen_effects import summarize_screen
        record = self.screens.get(name) or {}
        # A shared screen scope can contain unrelated parent locals. They do
        # not change this invocation or turn a navigation cycle into recursion.
        referenced = set(record.get('parameters', ()))
        def collect(value):
            if isinstance(value, string_types):
                try:
                    referenced.update(node.id for node in ast.walk(ast.parse(value)) if isinstance(node, ast.Name))
                except SyntaxError:
                    pass
            elif isinstance(value, dict):
                for child in value.values(): collect(child)
            elif isinstance(value, (tuple, list)):
                for child in value: collect(child)
        collect(record)
        collect(bindings or {})
        caller_scope = (tuple(sorted(set(caller_scope[0]) & referenced)), caller_scope[1])
        argument_types = {key: value for key, value in (argument_types or {}).items() if key in referenced}
        caller_scope = (caller_scope[0], caller_scope[1] or name)
        key = (name, event, tuple(sorted((bindings or {}).items())), caller_scope, stable_digest(argument_types or {}))
        if key in self.screen_cache:
            return self.screen_cache[key]
        if key in self.active_screens:
            # The surrounding traversal already collects this identical
            # invocation's effects. Do not cache summaries cut at this cycle.
            self.screen_cycle_revision += 1
            return (), ()
        # A cycle with changed parameters still needs a broader value domain.
        if any(active[:2] == key[:2] for active in self.active_screens):
            return (), ('recursive-screen',)
        revision = self.screen_cycle_revision
        self.active_screens.add(key)
        result = summarize_screen(self, self.screens.get(name), event, bindings, caller_scope, argument_types)
        self.active_screens.remove(key)
        if revision == self.screen_cycle_revision or not self.active_screens:
            self.screen_cache[key] = result
        return result

    def screen_texts(self, node, name):
        """Reuse bound UI text across calls without growing with every call site."""
        from .screen_semantics import screen_call_bindings, instantiate_screen_texts
        record = self.screens[name]
        bindings, error = screen_call_bindings(node, record)
        key = (name, tuple(sorted(bindings.items())), error)
        if key in self.screen_text_cache:
            result = self.screen_text_cache.pop(key)
            self.screen_text_cache[key] = result
            return result
        result = tuple(instantiate_screen_texts(node, record, self.screens, registry=self))
        if len(result) <= 16384:
            while self.screen_text_cache and (len(self.screen_text_cache) >= 256 or
                    self.screen_text_cache_size + len(result) > 16384):
                self.screen_text_cache_size -= len(self.screen_text_cache.popitem(last=False)[1])
            self.screen_text_cache[key] = result
            self.screen_text_cache_size += len(result)
        return result

    def return_behavior(self, effect, _active=()):
        """Function Actions terminate an interaction on any non-None return."""
        if effect.reason == 'native-jump':
            return 'transfer'
        if effect.kind == 'engine_control' and effect.reason.startswith('native-achievement-'):
            return 'none'
        if effect.reason.startswith('function:'):
            identifier = effect.reason[9:]
            if identifier in _active:
                return 'unknown'
            summary = self.summaries[identifier]
            if summary['precision'] == 'unknown':
                return 'unknown'
            pending = list(summary['program'].get('operations', ()))
            while pending:
                operation = pending.pop()
                if any(item.get('reason') == 'native-jump' or item.get('reason', '').startswith('function:')
                       and self.return_behavior(EffectIR.from_dict(item), _active + (identifier,)) == 'transfer'
                       for item in operation.get('call_effects', ())):
                    return 'transfer'
                if operation['op'] == 'return':
                    value = operation.get('expression')
                    if value and not (value.get('constant_known') and value.get('constant_value') is None):
                        return 'unknown'
                pending.extend(operation.get('body', ()))
                pending.extend(operation.get('else', ()))
                pending.extend(operation.get('normal', ())); pending.extend(operation.get('finally', ()))
            return 'none'
        if effect.reason in ('native-restart-interaction', 'native-dismiss-event', 'native-notification',
                             'native-block-rollback', 'native-fix-rollback', 'native-suspend-rollback', 'native-scene-callbacks'):
            return 'none'
        if effect.reason == 'native-adjustment-change':
            return 'none'
        return 'unknown'

    def native_action(self, name):
        candidate = self.value(ast.Name(id=name, ctx=ast.Load()))
        from .engine_contracts import native_function
        if name == 'Preference' and native_function(candidate, 'Preference', (), '00preferences.rpy'):
            return True
        methods = [candidate] if type(candidate) is types.FunctionType else [
            _static_attribute(candidate, '__init__', None), _static_attribute(candidate, '__call__', None)]
        functions = [method for method in methods if type(method) is types.FunctionType]
        action_functions = [method for method in functions if '/renpy/common/00action' in
            ('/' + getattr(method, '__code__', getattr(method, 'func_code', None)).co_filename.replace('\\', '/').lower())]
        return bool(action_functions) and all('/renpy/common/00action' in
            ('/' + getattr(method, '__code__', getattr(method, 'func_code', None)).co_filename.replace('\\', '/').lower())
            or native_function(method, '__init__', ('renpy.object', 'renpy.revertable')) for method in functions)

    def native_input_value(self, node):
        from .engine_contracts import native_function
        candidate = self.value(node)
        return all(native_function(_static_attribute(candidate, method, None), method, (),
                                   '00inputvalues.rpy')
                   for method in ('__init__', 'enter', 'get_text', 'set_text'))

    def store_namespace(self):
        values = dict(vars(getattr(self.renpy, 'store', object())))
        values.update(self.primary_store)
        return values

    def value(self, node, namespace=None, missing=None):
        values = namespace if namespace is not None else vars(getattr(self.renpy, 'store', object()))
        if isinstance(node, ast.Name):
            if namespace is None and node.id in self.primary_store:
                return self.primary_store[node.id]
            if node.id in values:
                return values[node.id]
            builtin_values = values.get('__builtins__', builtins)
            return vars(builtin_values).get(node.id, missing) if isinstance(builtin_values, types.ModuleType) else builtin_values.get(node.id, missing)
        if isinstance(node, ast.Attribute):
            parent = self.value(node.value, namespace, missing)
            if parent is not missing and parent is not None:
                if parent is getattr(self.renpy, 'store', None) and node.attr in self.primary_store:
                    return self.primary_store[node.attr]
                try:
                    value = _static_attribute(parent, node.attr)
                except AttributeError:
                    # The engine's config facade forwards to its module
                    # dictionary. Read that dictionary rather than invoking
                    # the facade or an arbitrary game __getattr__.
                    from .engine_contracts import native_function
                    handler = _static_attribute(type(parent), '__getattr__', None)
                    if _static_attribute(type(parent), '__getattribute__', None) is object.__getattribute__ and native_function(
                            handler, '__getattr__', ('renpy.defaultstore',)):
                        proxy_namespace = getattr(handler, '__globals__', getattr(handler, 'func_globals', {}))
                        configuration = proxy_namespace.get('_config')
                        if configuration is self.renpy.config:
                            return vars(configuration).get(node.attr, missing)
                    return missing
                if type(value) is staticmethod:
                    return value.__func__
                if type(value) is classmethod:
                    cls = parent if issubclass(type(parent), type) else type(parent)
                    return value.__get__(None, cls)
                from .engine_contracts import native_calendar_attribute
                if native_calendar_attribute(parent, node.attr, value):
                    return value.__get__(None, parent)
                if isinstance(value, property):
                    return missing
                return value
        try:
            return ast.literal_eval(node)
        except (ValueError, TypeError):
            pass
        return missing

    def closed_value(self, node, limit=256):
        """Snapshot bounded plain data without invoking game descriptors."""
        remaining = [limit]

        def close(value, depth=0):
            if remaining[0] <= 0 or depth > 8:
                raise ValueError('closed-value-limit')
            remaining[0] -= 1
            if plain_scalar(value):
                return value
            if not plain_container(value):
                raise ValueError('non-plain-value')
            kind = type(value).__name__
            if type(value) in (list, tuple) or kind in ('RevertableList', 'RevertableSet'):
                result = [close(item, depth + 1) for item in value]
                return tuple(result) if type(value) is tuple else result
            if type(value) is set:
                return set(close(item, depth + 1) for item in value)
            return dict((close(key, depth + 1), close(item, depth + 1))
                        for key, item in value.items())

        try:
            return close(self.value(node, missing=object())), True
        except (AttributeError, TypeError, ValueError):
            return None, False

    def scalar_expression_value(self, node, label_names=(), limit=64):
        """Fold a bounded scalar expression without invoking game callables."""
        remaining = [limit]
        label_names = set(label_names or ())

        def resolve(expression):
            remaining[0] -= 1
            if remaining[0] < 0:
                raise ValueError('scalar-expression-limit')
            if isinstance(expression, (ast.Name, ast.Attribute)):
                value = self.value(expression)
                if plain_scalar(value):
                    return value
                raise ValueError('non-scalar-value')
            try:
                value = ast.literal_eval(expression)
            except (ValueError, TypeError):
                value = None
            else:
                if plain_scalar(value):
                    return value
                raise ValueError('non-scalar-literal')
            if isinstance(expression, ast.BinOp) and isinstance(expression.op, ast.Add):
                left, right = resolve(expression.left), resolve(expression.right)
                if isinstance(left, string_types) and isinstance(right, string_types):
                    return left + right
                raise ValueError('non-string-label-concatenation')
            if (isinstance(expression, ast.Call)
                    and isinstance(expression.func, ast.Attribute)
                    and not expression.args and not expression.keywords
                    and expression.func.attr in ('lower', 'upper')):
                receiver = resolve(expression.func.value)
                if not isinstance(receiver, string_types):
                    raise ValueError('non-string-label-method')
                return receiver.lower() if expression.func.attr == 'lower' else receiver.upper()
            if isinstance(expression, ast.IfExp):
                test = expression.test
                if (not isinstance(test, ast.Call)
                        or not isinstance(test.func, ast.Attribute)
                        or not isinstance(test.func.value, ast.Name)
                        or test.func.value.id != 'renpy'
                        or test.func.attr != 'has_label'
                        or len(test.args) != 1 or test.keywords):
                    raise ValueError('dynamic-scalar-condition')
                candidate = resolve(test.args[0])
                body = resolve(expression.body)
                if candidate != body or not isinstance(candidate, string_types):
                    raise ValueError('mismatched-label-test')
                return body if candidate in label_names else resolve(expression.orelse)
            raise ValueError('unsupported-scalar-expression')

        try:
            return resolve(node), True
        except (AttributeError, TypeError, ValueError):
            return None, False

    def indexed_attribute_values(self, source_text, member, limit=512):
        """Read one field from every possible item of an indexed data list."""
        try:
            node = ast.parse(source_text, mode='eval').body
        except (SyntaxError, TypeError):
            return ()
        if not isinstance(node, ast.Subscript):
            return ()
        collection = self.value(node.value)
        if not plain_container(collection) or isinstance(collection, string_types + (bytes,)):
            return ()
        try:
            candidates = list(collection.values()) if isinstance(collection, dict) else list(collection)
        except (AttributeError, TypeError):
            return ()
        if len(candidates) > limit:
            return ()

        values = []
        for candidate in candidates:
            value = _candidate_field(candidate, member)
            if not isinstance(value, string_types):
                return ()
            if value not in values:
                values.append(value)
        return tuple(values)

    def selected_attribute_values(self, source_text, member, limit=512):
        """Read fields from objects a proven collection selector may return.

        Screen code often assigns a local with ``pick_event(location='room')``
        and then jumps to ``event.label``.  This recognizes selectors whose
        non-None returns are all elements of one bounded collection.  It
        evaluates only scalar predicates over ordinary instance fields; game
        properties and calls remain unknown and therefore cannot exclude a
        candidate.
        """
        unknown_value = object()

        try:
            call = ast.parse(source_text, mode='eval').body
        except (SyntaxError, TypeError):
            return ()
        if not isinstance(call, ast.Call):
            return ()
        function = self.value(call.func)
        syntax = function_syntax(function, self.renpy) if isinstance(function, types.FunctionType) else None
        if not isinstance(syntax, ast.FunctionDef):
            return ()
        if (syntax.args.vararg or syntax.args.kwarg
                or getattr(call, 'starargs', None) is not None
                or getattr(call, 'kwargs', None) is not None
                or any(keyword.arg is None for keyword in call.keywords)):
            return ()

        positional = list(getattr(syntax.args, 'posonlyargs', ())) + list(syntax.args.args)
        positional_names = [getattr(item, 'arg', getattr(item, 'id', '')) for item in positional]
        keyword_only = list(getattr(syntax.args, 'kwonlyargs', ()))
        keyword_names = [getattr(item, 'arg', getattr(item, 'id', '')) for item in keyword_only]
        parameters = positional_names + keyword_names
        if len(call.args) > len(positional_names):
            return ()

        bound = dict((name, unknown_value) for name in parameters)
        defaults = getattr(function, '__defaults__', getattr(function, 'func_defaults', ())) or ()
        for name, value in zip(positional_names[len(positional_names) - len(defaults):], defaults):
            bound[name] = value
        keyword_defaults = getattr(function, '__kwdefaults__', None) or {}
        for name, value in keyword_defaults.items():
            if name in bound:
                bound[name] = value

        def closed(expression):
            value, known = self.closed_value(expression, limit=64)
            return value if known else unknown_value

        provided = set()
        for name, expression in zip(positional_names, call.args):
            bound[name] = closed(expression)
            provided.add(name)
        for keyword in call.keywords:
            if keyword.arg not in bound or keyword.arg in provided:
                return ()
            bound[keyword.arg] = closed(keyword.value)
            provided.add(keyword.arg)

        # A selector may iterate a store list directly instead of accepting
        # it as a default argument. Do not capture a shadowed local as data.
        locals_ = {part.id for part in ast.walk(syntax)
                   if isinstance(part, ast.Name) and isinstance(part.ctx, (ast.Store, ast.Del))}
        namespace = getattr(function, '__globals__', getattr(function, 'func_globals', {}))
        for part in ast.walk(syntax):
            if isinstance(part, (ast.For, ast.comprehension)) and isinstance(part.iter, ast.Name):
                key = part.iter.id
                if key not in bound and key not in locals_:
                    bound[key] = namespace.get(key, self.value(part.iter, missing=unknown_value))
        collection_parameters = set(name for name, value in bound.items()
                                    if value is not unknown_value
                                    and plain_container(value)
                                    and not isinstance(value, string_types + (bytes,))
                                    and len(value) <= limit)
        if not collection_parameters:
            return ()

        def expression_value(expression, item_names=None, candidate=None):
            item_names = item_names or set()
            try:
                literal = ast.literal_eval(expression)
            except (ValueError, TypeError):
                literal = unknown_value
            if literal is not unknown_value:
                return literal
            if isinstance(expression, ast.Name):
                if expression.id in item_names:
                    return candidate
                if expression.id in bound:
                    return bound[expression.id]
                return {'list': list, 'tuple': tuple, 'set': set,
                        'dict': dict}.get(expression.id, unknown_value)
            if isinstance(expression, ast.Attribute):
                owner = expression_value(expression.value, item_names, candidate)
                return _candidate_field(owner, expression.attr, unknown_value) if owner is candidate else unknown_value
            return unknown_value

        def truth(expression, item_names=None, candidate=None):
            if isinstance(expression, ast.UnaryOp) and isinstance(expression.op, ast.Not):
                value = truth(expression.operand, item_names, candidate)
                return unknown_value if value is unknown_value else not value
            if isinstance(expression, ast.BoolOp):
                values = [truth(item, item_names, candidate) for item in expression.values]
                if isinstance(expression.op, ast.And):
                    if False in values:
                        return False
                    return unknown_value if unknown_value in values else True
                if isinstance(expression.op, ast.Or):
                    if True in values:
                        return True
                    return unknown_value if unknown_value in values else False
            if isinstance(expression, ast.Compare):
                values = [expression_value(expression.left, item_names, candidate)] + [
                    expression_value(item, item_names, candidate) for item in expression.comparators]
                if any(value is unknown_value for value in values):
                    return unknown_value
                try:
                    for index, operator in enumerate(expression.ops):
                        left, right = values[index], values[index + 1]
                        if isinstance(operator, (ast.Eq, ast.Is)):
                            result = left == right if isinstance(operator, ast.Eq) else left is right
                        elif isinstance(operator, (ast.NotEq, ast.IsNot)):
                            result = left != right if isinstance(operator, ast.NotEq) else left is not right
                        elif isinstance(operator, ast.In):
                            result = left in right
                        elif isinstance(operator, ast.NotIn):
                            result = left not in right
                        else:
                            return unknown_value
                        if not result:
                            return False
                    return True
                except (TypeError, ValueError):
                    return unknown_value
            if (isinstance(expression, ast.Call) and isinstance(expression.func, ast.Name)
                    and expression.func.id == 'isinstance' and len(expression.args) == 2
                    and not expression.keywords):
                value = expression_value(expression.args[0], item_names, candidate)
                kind = expression_value(expression.args[1], item_names, candidate)
                if value is not unknown_value and kind in (list, tuple, set, dict):
                    return isinstance(value, kind)
            value = expression_value(expression, item_names, candidate)
            if isinstance(value, string_types + (bool, type(None), int, float)):
                return bool(value)
            return unknown_value

        def reachable_statements(statements):
            result = []
            for statement in statements:
                result.append(statement)
                if isinstance(statement, ast.If):
                    condition = truth(statement.test)
                    if condition is not False:
                        result.extend(reachable_statements(statement.body))
                    if condition is not True:
                        result.extend(reachable_statements(statement.orelse))
                elif isinstance(statement, (ast.For, ast.While, ast.With)):
                    result.extend(reachable_statements(statement.body))
                    result.extend(reachable_statements(getattr(statement, 'orelse', ())))
                elif isinstance(statement, getattr(ast, 'Try', ())):
                    result.extend(reachable_statements(statement.body))
                    for handler in statement.handlers:
                        result.extend(reachable_statements(handler.body))
                    result.extend(reachable_statements(statement.orelse))
                    result.extend(reachable_statements(statement.finalbody))
            return result

        statements = reachable_statements(syntax.body)
        collections = dict((name, [(name, ())]) for name in collection_parameters)
        items = {}
        builders = {part.targets[0].id for part in statements if isinstance(part, ast.Assign)
                    and len(part.targets) == 1 and isinstance(part.targets[0], ast.Name)
                    and isinstance(part.value, ast.List) and not part.value.elts}
        appends = []
        for part in statements:
            if isinstance(part, ast.Expr) and isinstance(part.value, ast.Call):
                method = part.value.func
                if (isinstance(method, ast.Attribute) and isinstance(method.value, ast.Name)
                        and method.value.id in builders and method.attr == 'append'
                        and len(part.value.args) == 1 and not part.value.keywords
                        and not getattr(part.value, 'starargs', None) and not getattr(part.value, 'kwargs', None)):
                    appends.append(part.value)

        def add(mapping, name, alternatives):
            bucket = mapping.setdefault(name, [])
            changed = False
            for alternative in alternatives:
                if alternative not in bucket:
                    bucket.append(alternative)
                    changed = True
            return changed

        def collection_alternatives(expression):
            if isinstance(expression, ast.Name):
                return collections.get(expression.id, ())
            if (isinstance(expression, (ast.ListComp, ast.SetComp, ast.GeneratorExp))
                    and len(expression.generators) == 1):
                generator = expression.generators[0]
                if (isinstance(generator.target, ast.Name)
                        and isinstance(expression.elt, ast.Name)
                        and expression.elt.id == generator.target.id):
                    sources = collection_alternatives(generator.iter)
                    stage = (generator.target.id, tuple(generator.ifs))
                    return [(root, filters + (stage,)) for root, filters in sources]
            return ()

        def item_alternatives(expression):
            if isinstance(expression, ast.Name):
                return items.get(expression.id, ())
            if isinstance(expression, ast.Subscript) and isinstance(expression.value, ast.Name):
                return collections.get(expression.value.id, ())
            if (isinstance(expression, ast.Call) and isinstance(expression.func, ast.Attribute)
                    and expression.func.attr == 'pop' and isinstance(expression.func.value, ast.Name)):
                return collections.get(expression.func.value.id, ())
            return ()

        # Repeated filtering of an alias can otherwise grow a cyclic chain
        # of predicate stages indefinitely.
        for unused in range(len(statements) + 2):
            changed = False
            for statement in statements:
                if isinstance(statement, ast.Assign) and len(statement.targets) == 1 and isinstance(statement.targets[0], ast.Name):
                    name = statement.targets[0].id
                    changed = add(collections, name, collection_alternatives(statement.value)) or changed
                    changed = add(items, name, item_alternatives(statement.value)) or changed
                elif isinstance(statement, ast.For) and isinstance(statement.target, ast.Name):
                    changed = add(items, statement.target.id,
                                  collection_alternatives(statement.iter)) or changed
            for append in appends:
                changed = add(collections, append.func.value.id, item_alternatives(append.args[0])) or changed
            if not changed:
                break
        else:
            return ()

        # Every insertion must have known provenance. Sorting changes order,
        # but never introduces an element from a different collection.
        if any(not item_alternatives(call.args[0]) for call in appends):
            return ()
        tracked = {key for key, values in list(collections.items()) + list(items.items()) if values}
        for part in ast.walk(syntax):
            if isinstance(part, ast.AugAssign) and isinstance(part.target, ast.Name) and part.target.id in tracked:
                return ()
            if (isinstance(part, ast.For) and isinstance(part.target, ast.Name)
                    and part.target.id in tracked and not collection_alternatives(part.iter)):
                return ()
            if (isinstance(part, ast.Subscript) and isinstance(part.ctx, (ast.Store, ast.Del))
                    and isinstance(part.value, ast.Name) and part.value.id in tracked):
                return ()
            if isinstance(part, ast.Call) and isinstance(part.func, ast.Attribute):
                owner = part.func.value
                if (isinstance(owner, ast.Name) and owner.id in tracked
                        and (part.func.attr in MUTATORS or part.func.attr == '__setitem__')
                        and part not in appends and part.func.attr not in ('sort', 'pop')):
                    return ()
            if isinstance(part, ast.Assign) and any(isinstance(target, ast.Name) and target.id in tracked
                                                   for target in part.targets):
                if not (isinstance(part.value, ast.List) and not part.value.elts
                        or collection_alternatives(part.value) or item_alternatives(part.value)):
                    return ()

        returned = []
        pending = [statement.value for statement in statements if isinstance(statement, ast.Return)]
        for result in pending:
            if result is None:
                continue
            if isinstance(result, ast.IfExp):
                pending.extend((result.body, result.orelse))
                continue
            try:
                value = ast.literal_eval(result)
            except (ValueError, TypeError):
                value = unknown_value
            if value is None:
                continue
            alternatives = item_alternatives(result)
            if not alternatives:
                return ()
            returned.extend(alternatives)
        roots = set(root for root, unused in returned)
        if len(roots) != 1:
            return ()
        root = next(iter(roots))
        collection = bound[root]
        self.selector_collections[(source_text, member)] = collection
        try:
            candidates = list(collection.values()) if isinstance(collection, dict) else list(collection)
        except (AttributeError, TypeError):
            return ()

        def possible(candidate, stages):
            for item_name, predicates in stages:
                for predicate in predicates:
                    if truth(predicate, set((item_name,)), candidate) is False:
                        return False
            return True

        selected = [candidate for candidate in candidates
                    if any(possible(candidate, stages) for candidate_root, stages in returned
                           if candidate_root == root)]
        values = []
        for candidate in selected:
            value = _candidate_field(candidate, member)
            if not isinstance(value, string_types):
                return ()
            if value not in values:
                values.append(value)
        return tuple(values)

    def possible_attribute_values(self, source_text, member, limit=512):
        """Return proven object-field alternatives and their derivation."""
        key = (source_text, member, limit)
        if key in self.attribute_value_cache:
            return self.attribute_value_cache[key]
        values = self.indexed_attribute_values(source_text, member, limit)
        if values:
            result = values, 'runtime-indexed-data-target'
        else:
            values = self.selected_attribute_values(source_text, member, limit)
            result = ((values, 'runtime-selected-data-target') if values else ((), ''))
        self.attribute_value_cache[key] = result
        return result

    def register(self, function, parameter_types=None, parameter_values=None, lexical=None, namespace_types=None):
        if not isinstance(function, types.FunctionType):
            return None
        from .engine_contracts import native_analysis_boundary
        if native_analysis_boundary(function):
            return None
        parameter_types = parameter_types or {}
        namespace_types = namespace_types or {}
        syntax = lexical['syntax'] if lexical else function_syntax(function, self.renpy)
        if not isinstance(syntax, (ast.FunctionDef, ast.Lambda)):
            return None
        namespace = getattr(function, '__globals__', getattr(function, 'func_globals', {}))
        selector_key = (function, lexical['owner'], source(syntax)) if lexical else function
        selector_names = self.selector_parameters.get(selector_key)
        if selector_names is None:
            selector_names = set()
            for item in ast.walk(syntax):
                if isinstance(item, ast.Call) and self.value(item.func, namespace) is builtins.getattr and len(item.args) == 2 and not item.keywords:
                    selector_names.update(value.id for value in ast.walk(item.args[1]) if isinstance(value, ast.Name))
                if (isinstance(item, ast.Call) and getattr(builtins, 'exec', None) is not None
                        and self.value(item.func, namespace) is getattr(builtins, 'exec') and len(item.args) in (1, 2) and not item.keywords):
                    selector_names.update(value.id for value in ast.walk(item.args[0]) if isinstance(value, ast.Name))
                if isinstance(item, (ast.If, ast.IfExp, ast.While)):
                    selector_names.update(value.id for value in ast.walk(item.test) if isinstance(value, ast.Name))
                # Mapping keys can select callbacks or executable source.
                # Keep their caller values through the same specialization.
                selector_names.update(value.id for key in _mapping_key_expressions(item)
                                      for value in ast.walk(key) if isinstance(value, ast.Name))
                if isinstance(item, ast.Call):
                    callee = self.value(item.func, namespace)
                    callee_syntax = function_syntax(callee, self.renpy) if type(callee) is types.FunctionType and callee is not function else None
                    if isinstance(callee_syntax, ast.FunctionDef):
                        key_inputs = {value.id for mapping in ast.walk(callee_syntax)
                                      for key in _mapping_key_expressions(mapping)
                                      for value in ast.walk(key) if isinstance(value, ast.Name)}
                        formals = [getattr(arg, 'arg', getattr(arg, 'id', '')) for arg in callee_syntax.args.args]
                        actuals = list(zip(formals, item.args)) + [(kw.arg, kw.value) for kw in item.keywords]
                        selector_names.update(value.id for name, actual in actuals if name in key_inputs
                                              for value in ast.walk(actual) if isinstance(value, ast.Name))
            assigned_names = {item.id for item in ast.walk(syntax) if isinstance(item, ast.Name) and isinstance(item.ctx, ast.Store)}
            selector_names -= assigned_names
            self.selector_parameters[selector_key] = selector_names
        return_names = self.return_parameters.get(selector_key)
        if return_names is None:
            return_names = {value.id for item in ast.walk(syntax) if isinstance(item, ast.Return)
                            for value in ast.walk(item) if isinstance(value, ast.Name)}
            return_names -= {item.id for item in ast.walk(syntax)
                             if isinstance(item, ast.Name) and isinstance(item.ctx, ast.Store)}
            self.return_parameters[selector_key] = return_names
        parameter_values = {name: value for name, value in (parameter_values or {}).items() if name in selector_names}
        cache_key = (selector_key, stable_digest(parameter_types), tuple(sorted(parameter_values.items()))) if parameter_types or parameter_values else selector_key
        if namespace_types:
            cache_key = (cache_key, stable_digest(namespace_types))
        if lexical:
            lexical_functions = {name: [item['owner'], source(item['syntax'])] for name, item in lexical['functions'].items()}
            cache_key = (cache_key, stable_digest(lexical['types']), stable_digest(lexical_functions))
        if cache_key in self.ids:
            limited = self.depth_limited.get(cache_key)
            if limited is None or self.ids[cache_key] in self.active:
                return self.ids[cache_key]
            limited_depth, improvement_revision = limited
            if len(self.active) >= limited_depth and improvement_revision == self.summary_improvement_revision:
                self.depth_limit_revision += 1
                return self.ids[cache_key]
            # A helper first encountered near the recursion budget can be
            # analyzed more completely when called from a shallower context.
            # Its stable ID is retained so existing references still apply.
        if len(self.active) >= 8:
            self.depth_limit_revision += 1
            return None
        analysis_depth = len(self.active)
        depth_revision = self.depth_limit_revision
        improvement_revision = self.summary_improvement_revision
        previous_precision = self.summaries.get(self.ids.get(cache_key), {}).get('precision')
        syntax_source = source(syntax)
        if not syntax_source:
            return None
        # Generated message/catalog setup often has many literal arguments.
        # Bound executable statements rather than counting every AST leaf.
        if sum(1 for item in ast.walk(syntax) if isinstance(item, ast.stmt)) > 4096:
            return None
        code = getattr(function, '__code__', getattr(function, 'func_code', None))
        namespace = getattr(function, '__globals__', getattr(function, 'func_globals', {}))
        identity = {"source": syntax_source, "file": code.co_filename.replace('\\', '/'), "line": code.co_firstlineno}
        if lexical:
            identity.update(lexical_owner=lexical['owner'], captured_types=lexical['types'], lexical_functions=lexical_functions)
        if parameter_types:
            identity['parameter_types'] = parameter_types
        if parameter_values:
            identity['parameter_values'] = parameter_values
        if namespace_types:
            identity['namespace_types'] = namespace_types
        identifier = stable_digest(identity, "F_")
        self.ids[cache_key] = identifier
        arguments = list(getattr(syntax.args, 'posonlyargs', ())) + list(syntax.args.args) + list(getattr(syntax.args, 'kwonlyargs', ()))
        parameters = [getattr(arg, "arg", getattr(arg, "id", "")) for arg in arguments]
        positional_count = len(getattr(syntax.args, 'posonlyargs', ())) + len(syntax.args.args)
        def argument_name(argument):
            return argument if isinstance(argument, string_types) else getattr(argument, 'arg', '')
        vararg, kwarg = argument_name(syntax.args.vararg), argument_name(syntax.args.kwarg)
        defaults = dict(zip(parameters[positional_count - len(syntax.args.defaults):positional_count],
                            [source(item) for item in syntax.args.defaults]))
        defaults.update((getattr(arg, 'arg', ''), source(value)) for arg, value in
                        zip(getattr(syntax.args, 'kwonlyargs', ()), getattr(syntax.args, 'kw_defaults', ())) if value is not None)
        parameters.extend(name for name in (vararg, kwarg) if name)
        body = syntax.body if isinstance(syntax, ast.FunctionDef) else [ast.Return(value=syntax.body)]
        global_names, nonlocal_names, assigned = set(), set(), set()

        class Scope(ast.NodeVisitor):
            def visit_Global(self, node):
                global_names.update(node.names)

            def visit_Nonlocal(self, node):
                nonlocal_names.update(node.names)

            def visit_Name(self, node):
                if isinstance(node.ctx, (ast.Store, ast.Del)):
                    assigned.add(node.id)

            def visit_FunctionDef(self, node):
                assigned.add(node.name)
                for item in node.decorator_list + list(node.args.defaults):
                    self.visit(item)

            def visit_ClassDef(self, node):
                assigned.add(node.name)

            def visit_Lambda(self, node):
                pass

            def visit_ExceptHandler(self, node):
                if isinstance(node.name, string_types):
                    assigned.add(node.name)
                self.generic_visit(node)

            def visit_ImportFrom(self, node):
                assigned.update(item.asname or item.name for item in node.names)

            visit_Import = visit_ImportFrom

        scope = Scope()
        for statement in body:
            scope.visit(statement)
        own_locals = (assigned | set(parameters)) - global_names
        captures = {name: symbol for name, symbol in lexical['captures'].items()
                    if name not in own_locals and name not in global_names} if lexical else {}
        locals_ = tuple(sorted(own_locals | set(captures)))
        source_body = '\n'.join(source(node) for node in body)
        registry = self

        class NamespaceAccess(ast.NodeTransformer):
            changed = False
            temporary_names = set()

            def visit_Assign(self, node):
                node = self.generic_visit(node)
                if (len(node.targets) != 1 or not isinstance(node.targets[0], (ast.Tuple, ast.List))
                        or isinstance(node.value, (ast.Name, ast.Tuple, ast.List))
                        or any(not isinstance(part, (ast.Name, ast.Tuple, ast.List, ast.Store))
                               for part in ast.walk(node.targets[0]))):
                    return node
                # Python evaluates the RHS once before binding any target.
                # Retain that value so a proven native tuple can be unpacked
                # even when it comes from a call or an indexed collection.
                occupied = {part.id for part in ast.walk(syntax) if isinstance(part, ast.Name)} | set(parameters)
                index = len(self.temporary_names)
                name = '__renpylens_unpack_%s' % index
                while name in occupied or name in self.temporary_names:
                    index += 1
                    name = '__renpylens_unpack_%s' % index
                self.temporary_names.add(name)
                snapshot = ast.Assign(targets=[ast.Name(id=name, ctx=ast.Store())], value=node.value)
                unpack = ast.Assign(targets=node.targets, value=ast.Name(id=name, ctx=ast.Load()))
                return [ast.copy_location(snapshot, node), ast.copy_location(unpack, node)]

            def visit_FunctionDef(self, node):
                return node

            visit_ClassDef = visit_FunctionDef
            visit_Lambda = visit_FunctionDef

            def visit_Call(self, node):
                node = self.generic_visit(node)
                if len(node.args) != 2 or node.keywords or any(isinstance(item, ast.Name) and item.id in locals_
                        for value in (node.func, node.args[0]) for item in ast.walk(value)):
                    return node
                candidate = registry.value(node.func, namespace)
                if candidate is not builtins.getattr:
                    return node
                from .static_values import substitute_source, constant_value
                text = substitute_source(source(node.args[1]), {name: repr(value) for name, value in parameter_values.items()})
                tree = ast.parse(text, mode='eval').body
                if any(isinstance(item, ast.Call) for item in ast.walk(tree)):
                    return node
                member, known = constant_value(text)
                if not known or not isinstance(member, string_types):
                    return node
                try:
                    member_node = ast.parse(member, mode='eval').body
                except SyntaxError:
                    return node
                if not isinstance(member_node, ast.Name) or member_node.id != member:
                    return node
                from .engine_contracts import native_effect
                effect = native_effect(registry, candidate, node, locals_, identifier, namespace, parameter_types)
                if effect is not None and effect.reason == 'native-namespace-read':
                    self.changed = True
                    return ast.copy_location(ast.Attribute(value=node.args[0], attr=member, ctx=ast.Load()), node)
                return node

        normalizer = NamespaceAccess()
        normalized = normalizer.visit(ast.parse(source_body))
        ast.fix_missing_locations(normalized)
        own_locals.update(normalizer.temporary_names)
        locals_ = tuple(sorted(own_locals | set(captures)))
        source_body = '\n'.join(source(node) for node in normalized.body)
        from .text_catalog import python_text_sites
        assumptions = {'native-namespace-access'} if normalizer.changed else set()
        if normalizer.temporary_names:
            assumptions.add('evaluated-tuple-unpack')
        aliases = {}
        local_types = {name: fact for name, fact in namespace_types.items()
                       if name.split('.', 1)[0] not in own_locals}
        if lexical:
            local_types.update(lexical['types'])
        for name in tuple(local_types):
            if '.' in name and name.split('.', 1)[0] in own_locals:
                local_types.pop(name)
        local_types.update(parameter_types)
        from .static_values import constant_value, substitute_source
        constants = dict(parameter_values)
        for name, value in parameter_values.items():
            if isinstance(value, string_types) and local_types.get(name):
                local_types[name] = dict(local_types[name], values=[value])
        local_functions = dict(lexical['functions']) if lexical else {}
        from .data_types import data_type, data_shape, merge_shapes, bind_shape, iterable_shape, container_identity, SCALARS
        captured_defaults = {}
        if not lexical:
            actual_defaults = getattr(function, '__defaults__', getattr(function, 'func_defaults', None)) or ()
            captured_defaults.update(zip(parameters[positional_count - len(actual_defaults):positional_count], actual_defaults))
            captured_defaults.update(getattr(function, '__kwdefaults__', None) or {})
        for name, text in defaults.items():
            if name not in parameter_types:
                if name in captured_defaults:
                    from .data_types import runtime_shape
                    local_types[name] = runtime_shape(self, captured_defaults[name])
                else:
                    local_types[name] = data_shape(self, ast.parse(text, mode='eval').body, locals_, namespace, local_types)
                value, known = constant_value(text)
                if known and plain_scalar(value):
                    constants[name] = value
                    if isinstance(value, string_types) and name in selector_names | return_names:
                        local_types[name] = dict(local_types[name], values=[value])
        if vararg and vararg not in local_types:
            local_types[vararg] = {'type': 'container', 'container_kind': 'sequence'}
        if kwarg and kwarg not in local_types:
            local_types[kwarg] = {'type': 'container', 'container_kind': 'dict', 'key': {'type': 'string'}}
        initial_types, initial_constants = dict(local_types), dict(constants)
        returned_shapes = []
        assigned_shapes = {}
        summary = {"function_id": identifier, "parameters": parameters, "defaults": [source(x) for x in syntax.args.defaults],
                   "positional_parameters": parameters[:positional_count],
                   "posonly_parameters": parameters[:len(getattr(syntax.args, 'posonlyargs', ()))],
                   "default_parameters": defaults,
                   "vararg": vararg, "kwarg": kwarg,
                   "source": syntax_source, "reads": [], "writes": [], "mutations": [],
                   "selector_parameters": sorted(selector_names & set(parameters)),
                   "return_parameters": sorted(return_names & set(parameters)),
                   "texts": python_text_sites(body),
                   "precision": "unknown", "assumptions": [], "program": None}
        if parameter_types:
            summary['parameter_types'] = dict(parameter_types)
        if parameter_values:
            summary['parameter_values'] = dict(parameter_values)
        if namespace_types:
            summary['namespace_types'] = dict(namespace_types)
        self.summaries[identifier] = summary
        self.active.add(identifier)

        def roots(node):
            if isinstance(node, ast.Call) and self.value(node.func, namespace) is builtins.getattr:
                return (SymbolRef.unknown(),)
            from .python_semantics import _target_symbol
            if isinstance(node, ast.Name) and node.id in aliases:
                return aliases[node.id]
            if isinstance(node, ast.Subscript):
                return tuple(SymbolRef('subscript', base=base, index=parse_expression_ir(source(node.slice), locals_, identifier), precision='unknown') for base in roots(node.value))
            if isinstance(node, ast.Attribute) and not (isinstance(node.value, ast.Name) and node.value.id in ('persistent', 'store')):
                return tuple(SymbolRef('attribute', base=base, member=node.attr, precision='unknown') for base in roots(node.value))
            return (_target_symbol(node, locals_, identifier),)

        def forget_empty_collections(reordered=False):
            # Calls can mutate borrowed containers through aliases. Keep the
            # element schema, but no longer prove a previously empty value empty.
            def forget(shape):
                if not isinstance(shape, dict):
                    return shape
                result = {key: forget(value) for key, value in shape.items()}
                if shape.get('type') == 'container':
                    result['comparison_unknown'] = True
                    if shape.get('empty'):
                        result['runtime_empty'] = True
                    if reordered and shape.get('container_kind') == 'sequence':
                        # Borrowed aliases may refer to the shuffled sequence.
                        # Its element union survives, its indexed facts do not.
                        result['items'] = {}
                        result.pop('closed_items', None)
                return result
            for name, shape in list(local_types.items()):
                local_types[name] = forget(shape)

        def set_local_shape(node, shape):
            if isinstance(node, ast.Name) and (node.id in locals_ or node.id in local_types):
                local_types[node.id] = shape
            elif isinstance(node, ast.Call) and self.value(node.func, namespace) is builtins.type and len(node.args) == 1 and not node.keywords:
                set_local_shape(ast.Attribute(value=node.args[0], attr='__class__', ctx=ast.Load()), shape)
            elif isinstance(node, ast.Attribute):
                parent = data_shape(self, node.value, locals_, namespace, local_types)
                optional = parent and parent['type'] == 'optional'
                parent = parent['value'] if optional else parent
                if parent and parent['type'].startswith(('class:', 'class-object:')):
                    fields = dict(parent.get('fields', {})); fields[node.attr] = shape
                    result = dict(parent, fields=fields)
                    set_local_shape(node.value, {'type': 'optional', 'value': result} if optional else result)

        for node in ast.walk(syntax):
            if isinstance(node, (ast.Attribute, ast.Subscript)):
                assumptions.add("plain-data-access")
            if type(node).__name__ in ('Try', 'TryExcept', 'TryFinally'):
                assumptions.add('exception-paths')

        def invalidate_namespace_types(effect):
            # These facts describe the caller's current bindings, not startup
            # values. Keep an explicit unknown after a write so static lookup
            # cannot accidentally restore an obsolete startup object.
            for name, fact in list(local_types.items()):
                root = name.split('.', 1)[0]
                if root in locals_ or root.startswith('$'):
                    continue
                changed = effect is None
                for symbol in effect.may_write if effect is not None else ():
                    written = symbol
                    while symbol.base is not None:
                        symbol = symbol.base
                    if (symbol.kind == 'unknown' or symbol.kind in ('store', 'module') and symbol.name == root
                            and written.base is None and effect.kind != 'mutate'):
                        changed = True
                kind = fact.get('type') if isinstance(fact, dict) else fact
                borrowed = effect is not None and effect.may_write and kind not in SCALARS
                if changed:
                    local_types[name] = None
                elif borrowed:
                    local_types[name] = container_identity(fact)

        def resolve(call, names, owner):
            for argument in list(call.args) + [keyword.value for keyword in call.keywords]:
                if not isinstance(argument, ast.Lambda):
                    continue
                defaults_ = list(argument.args.defaults) + [value for value in getattr(argument.args, 'kw_defaults', ()) if value is not None]
                try:
                    for value in defaults_:
                        try:
                            ast.literal_eval(value)
                        except (ValueError, TypeError):
                            if not isinstance(value, ast.Name) or data_type(self, value, names, namespace, local_types) not in SCALARS:
                                raise ValueError('unproven-lambda-default')
                except (ValueError, TypeError):
                    continue
                bindings = {name: captures.get(name, SymbolRef('local', name=name, owner=identifier)) for name in locals_}
                captured = {name: fact for name, fact in local_types.items()
                            if not name.startswith('$lambda:') and (name in bindings or '.' in name)}
                lexical = {'syntax': argument, 'owner': identifier, 'captures': bindings,
                           'function': function, 'types': captured, 'functions': dict(local_functions)}
                tag = 'callable:' + stable_digest([identifier, source(argument), captured])
                self.lexical_callables[tag] = lexical
                self.callables[tag] = function
                local_types['$lambda:' + source(argument)] = {'type': tag}
            for name, callback in local_functions.items():
                captured = {key: fact for key, fact in local_types.items()
                            if key not in local_functions and not key.startswith('$lambda:') and (key in callback['captures'] or '.' in key)}
                lexical = dict(callback, types=captured, functions=dict(local_functions))
                tag = 'callable:' + stable_digest([callback['owner'], source(callback['syntax']), captured])
                self.lexical_callables[tag] = lexical
                self.callables[tag] = callback['function']
                local_types[name] = {'type': tag}
            if (isinstance(call.func, ast.Attribute) and call.func.attr in MUTATORS
                    and data_type(self, call.func.value, names, namespace, local_types) in (None, 'container')):
                candidate = self.value(call.func, namespace)
                receiver = self.value(call.func.value, namespace)
                if (isinstance(candidate, types.FunctionType) and not plain_container(receiver)
                        and not any(isinstance(item, ast.Name) and item.id in names for item in ast.walk(call.func.value))):
                    effect = self.resolve_call(call, names, owner, namespace, local_types, local_functions)
                    invalidate_namespace_types(effect)
                    if effect is None or effect.may_write:
                        forget_empty_collections()
                    return effect
                targets = roots(call.func.value)
                assumptions.update("plain-container:" + target.display() for target in targets)
                current = data_shape(self, call.func.value, names, namespace, local_types)
                if isinstance(current, dict) and current['type'] == 'container' and 'length' in current:
                    current = dict(current)
                    current.pop('length')
                    set_local_shape(call.func.value, current)
                updated_collection = None
                if call.func.attr in ('append', 'extend') and call.args:
                    if isinstance(current, dict) and current['type'] == 'container':
                        added = data_shape(self, call.args[0], names, namespace, local_types)
                        if call.func.attr == 'extend':
                            added = iterable_shape(added)
                        updated_collection = dict(current, empty=False, items={},
                            element=added if current.get('empty') else merge_shapes([current.get('element'), added]))
                elif (call.func.attr in ('pop', 'remove', 'discard') and isinstance(current, dict)
                        and current['type'] == 'container'):
                    # Removing elements does not introduce a new element type.
                    # Positions and known keys no longer describe the result.
                    updated_collection = dict(current, empty=False, items={}, closed_items=False)
                    updated_collection.pop('closed_keys', None)
                elif isinstance(current, dict) and current['type'] == 'container':
                    set_local_shape(call.func.value, dict(current, empty=False, items={},
                                                         element=None, closed_items=False))
                forget_empty_collections()
                invalidate_namespace_types(EffectIR('mutate', may_write=targets))
                if updated_collection is not None:
                    set_local_shape(call.func.value, updated_collection)
                return EffectIR("mutate", targets[0] if len(targets) == 1 else None, call.func.attr,
                                parse_expression_ir(source(call), names, owner), may_write=targets, precision="conservative")
            effect = self.resolve_call(call, names, owner, namespace, local_types, local_functions)
            if effect is None or effect.may_write:
                forget_empty_collections(effect is not None and effect.reason == 'native-random-shuffle')
            if effect is None:
                invalidate_namespace_types(effect)
            if effect is not None:
                refined_receiver = None
                if effect.reason.startswith('function:') and isinstance(call.func, ast.Attribute):
                    called = self.summaries[effect.reason[9:]]
                    receiver_node = call.func.value
                    receiver = data_shape(self, receiver_node, names, namespace, local_types)
                    class_access = receiver and receiver['type'].startswith('class-object:')
                    if receiver is None and not any(isinstance(item, ast.Name) and item.id in names for item in ast.walk(receiver_node)):
                        class_access = issubclass(type(self.value(receiver_node, namespace)), type)
                    if class_access and call.args:
                        receiver_node = call.args[0]
                        receiver = data_shape(self, receiver_node, names, namespace, local_types)
                    optional = receiver and receiver['type'] == 'optional'
                    receiver = receiver['value'] if optional else receiver
                    cls = self.class_types.get(receiver['type']) if receiver else None
                    if (receiver and receiver['type'].startswith('class:') and called.get('field_shapes')
                            and called['precision'] != 'unknown'
                            and cls is not None and type(_static_attribute(cls, call.func.attr, None)) is types.FunctionType):
                        updated = dict(receiver, fields=called['field_shapes'])
                        refined_receiver = (receiver_node, {'type': 'optional', 'value': updated} if optional else updated)
                invalidate_namespace_types(effect)
                def rebase(symbol):
                    if symbol.kind == 'local' and symbol.owner == identifier and symbol.name in aliases:
                        return aliases[symbol.name]
                    if symbol.base is not None:
                        return tuple(SymbolRef(symbol.kind, base=base, member=symbol.member, index=symbol.index,
                                               precision=symbol.precision) for base in rebase(symbol.base))
                    return (symbol,)
                effect.may_read = tuple(item for symbol in effect.may_read for item in rebase(symbol))
                effect.may_write = tuple(item for symbol in effect.may_write for item in rebase(symbol))
                for symbol in effect.may_write:
                    if symbol.kind == 'attribute' and symbol.base is not None:
                        base = symbol.base
                        changed_class = None
                        if base.kind == 'store':
                            candidate_class = self.value(ast.Name(id=base.name, ctx=ast.Load()), namespace)
                            changed_class = candidate_class if plain_class(candidate_class) else None
                        elif base.kind == 'local':
                            owner_fact = local_types.get(base.name)
                            owner_tag = owner_fact.get('type') if isinstance(owner_fact, dict) else owner_fact
                            if owner_tag and owner_tag.startswith('class-object:'):
                                changed_class = self.class_types.get(owner_tag)
                        if changed_class is not None:
                            for local_name, fact in list(local_types.items()):
                                if not isinstance(fact, dict) or self.class_types.get(fact['type']) is not changed_class:
                                    continue
                                if symbol.member in ('__getattribute__', '__getattr__', '__class__'):
                                    local_types.pop(local_name, None)
                                elif fact.get('fields_known'):
                                    fields = dict(fact.get('fields', {})); fields[symbol.member] = None
                                    defaults = dict(fact.get('field_defaults', {})); defaults[symbol.member] = None
                                    local_types[local_name] = dict(fact, fields=fields, field_defaults=defaults)
                                refined_receiver = None
                    if symbol.kind != 'attribute' or symbol.base is None or symbol.base.kind != 'local':
                        continue
                    name = symbol.base.name
                    fact = local_types.get(name)
                    if isinstance(fact, dict) and fact['type'].startswith('class:'):
                        cls = self.class_types[fact['type']]
                        if symbol.member == '__class__' or type(_static_attribute(cls, symbol.member, None)) is types.FunctionType:
                            local_types.pop(name, None)
                            refined_receiver = None
                        else:
                            fields = dict(fact.get('fields', {})); fields[symbol.member] = None
                            local_types[name] = dict(fact, fields=fields)
                if refined_receiver is not None:
                    set_local_shape(*refined_receiver)
                if effect.reason == 'native-object-write' and len(effect.may_write) == 1:
                    target = ast.Attribute(value=call.args[0], attr=effect.may_write[0].member, ctx=ast.Store())
                    assignment(target, call.args[2])
            return effect

        attribute = lambda node, names, owner: self.attribute_effect(node, names, owner, namespace, local_types)

        resolve.setter = lambda node, value, names, owner: self.property_effect(
            node, names, owner, namespace, local_types, value)

        def executable_sources(call):
            native_exec = getattr(builtins, 'exec', None)
            if (native_exec is None or len(call.args) not in (1, 2) or call.keywords or getattr(call, 'starargs', None) is not None
                    or getattr(call, 'kwargs', None) is not None
                    or not isinstance(call.args[0], ast.Name) and string_literal(call.args[0]) is None
                    or any(isinstance(part, ast.Name) and (part.id in locals_ or part.id in local_types)
                           for part in ast.walk(call.func))
                    or self.value(call.func, namespace) is not native_exec):
                return None
            global_scope = len(call.args) == 2
            if global_scope:
                mapping = call.args[1]
                if (not isinstance(mapping, ast.Call) or mapping.args or mapping.keywords
                        or getattr(mapping, 'starargs', None) is not None or getattr(mapping, 'kwargs', None) is not None
                        or any(isinstance(part, ast.Name) and (part.id in locals_ or part.id in local_types)
                               for part in ast.walk(mapping.func))
                        or self.value(mapping.func, namespace) is not builtins.globals):
                    return None
            from .data_types import finite_strings
            texts = finite_strings(self, call.args[0], locals_, namespace, local_types)
            if not texts or len(texts) > 64:
                return None
            if global_scope:
                # Explicit globals bypass the caller's lexical locals. Until
                # separate environments are represented, keep name collisions
                # opaque rather than binding them to a caller argument.
                try:
                    if any(part.id in locals_ for text in texts for part in ast.walk(ast.parse(text))
                           if isinstance(part, ast.Name)):
                        return None
                except SyntaxError:
                    return None
            return {'texts': texts, 'global_scope': global_scope}
        resolve.executable_sources = executable_sources

        def unpack_bindings(target, value):
            # A native immutable tuple can be read by index without invoking
            # an iterator or losing its RHS value as the target names bind.
            # A target that rebinds the RHS name needs an explicit snapshot.
            if not isinstance(value, ast.Name) or any(
                    not isinstance(part, (ast.Name, ast.Tuple, ast.List, ast.Store))
                    or isinstance(part, ast.Name) and part.id == value.id
                    for part in ast.walk(target)):
                return None
            def bind(pattern, expression, shape):
                if isinstance(pattern, ast.Name):
                    return [(pattern, expression)]
                if (not shape or shape['type'] != 'container' or not shape.get('immutable')
                        or shape.get('container_kind') != 'sequence' or shape.get('length') != len(pattern.elts)):
                    return None
                pairs = []
                for index, child in enumerate(pattern.elts):
                    component = shape.get('items', {}).get(repr(index), shape.get('element'))
                    indexed = ast.parse('(%s)[%s]' % (source(expression), index), mode='eval').body
                    parts = bind(child, indexed, component)
                    if parts is None:
                        return None
                    pairs.extend(parts)
                return pairs
            return bind(target, value, data_shape(self, value, locals_, namespace, local_types))
        resolve.unpack_bindings = unpack_bindings

        def assignment(target, value):
            expression_key = source(value)
            expression_shape = data_shape(self, value, locals_, namespace, local_types)
            if expression_shape and expression_shape['type'] == 'string':
                from .data_types import finite_strings
                values = finite_strings(self, value, locals_, namespace, local_types)
                if values:
                    expression_shape = dict(expression_shape, values=values)
            # A closure captures bindings, not their value at definition time.
            # Read this RHS before invalidating its callable snapshot for the
            # next call. The RHS may itself be the lexical helper's result.
            for callback_name in local_functions:
                local_types.pop(callback_name, None)
            assigned_shapes[expression_key] = merge_shapes([assigned_shapes[expression_key], expression_shape]) if expression_key in assigned_shapes else expression_shape
            if isinstance(target, (ast.Attribute, ast.Subscript)):
                base = target
                while isinstance(base, (ast.Attribute, ast.Subscript)):
                    base = base.value
                for name, fact in list(local_types.items()):
                    kind = fact.get('type') if isinstance(fact, dict) else fact
                    if name not in locals_ and kind not in SCALARS and not (isinstance(base, ast.Name) and name == base.id):
                        local_types[name] = container_identity(fact)
            if isinstance(target, ast.Name) and target.id in global_names:
                local_types[target.id] = expression_shape
            if isinstance(target, ast.Name):
                literal, known = constant_value(substitute_source(source(value), {name: repr(item) for name, item in constants.items()}))
                constants.pop(target.id, None)
                if known and plain_scalar(literal) and target.id not in global_names:
                    constants[target.id] = literal
            if isinstance(target, ast.Subscript):
                def updated(node, part):
                    if isinstance(node, ast.Name) and (node.id in locals_ or node.id in local_types):
                        local_types[node.id] = part
                    elif isinstance(node, ast.Subscript):
                        parent = data_shape(self, node.value, locals_, namespace, local_types)
                        if not parent or parent['type'] != 'container':
                            return
                        index = node.slice.value if type(node.slice).__name__ == 'Index' else node.slice
                        key, known = constant_value(source(index))
                        items = dict(parent.get('items', {}))
                        if known:
                            items[repr(key)] = part
                        else:
                            items = {key_: merge_shapes([shape, part]) for key_, shape in items.items()}
                        result = dict(parent, empty=False, items=items,
                            element=part if parent.get('empty') else merge_shapes([parent.get('element'), part]))
                        if parent.get('container_kind') == 'dict':
                            key_shape = data_shape(self, index, locals_, namespace, local_types)
                            result['key'] = key_shape if parent.get('empty') else merge_shapes([parent.get('key'), key_shape])
                            result['closed_keys'] = parent.get('closed_keys', False) and known
                            result.pop('length', None)
                        updated(node.value, result)
                updated(target, expression_shape)
            if isinstance(target, ast.Attribute) and not any(isinstance(item, ast.Name) and item.id in locals_ for item in ast.walk(target.value)):
                local_types[source(target)] = expression_shape
            if isinstance(target, ast.Attribute) and isinstance(target.value, ast.Name):
                name = target.value.id
                fact = local_types.get(name)
                tag = fact.get('type') if isinstance(fact, dict) else fact
                cls = self.class_types.get(tag)
                if cls and (target.attr == '__class__' or type(_static_attribute(cls, target.attr, None)) is types.FunctionType):
                    # Replacing a method or class invalidates subsequent dispatch.
                    local_types.pop(name, None)
                elif cls:
                    fields = dict(fact.get('fields', {})) if isinstance(fact, dict) else {}
                    fields[target.attr] = expression_shape
                    local_types[name] = dict(fact, fields=fields) if isinstance(fact, dict) else {
                        'type': self.class_type(cls), 'fields': fields}
                    if isinstance(fact, dict) and fact.get('fields_known'):
                        defaults = dict(fact.get('field_defaults', {}))
                        if target.attr not in defaults:
                            missing = object()
                            member = _static_attribute(cls, target.attr, missing)
                            # A missing field on a fresh ordinary instance can
                            # raise on another arm, but cannot supply an
                            # arbitrary value to a successful attribute read.
                            defaults[target.attr] = {'type': 'absent-attribute'} if member is missing else None
                        local_types[name]['field_defaults'] = defaults
            if isinstance(target, ast.Name) and target.id not in global_names:
                local_functions.pop(target.id, None)
                known_type = expression_shape
                if known_type:
                    local_types[target.id] = known_type
                else:
                    local_types.pop(target.id, None)
                if isinstance(value, (ast.Name, ast.Attribute, ast.Subscript)):
                    aliases[target.id] = roots(value)
                else:
                    aliases.pop(target.id, None)
                if isinstance(value, ast.Lambda):
                    defaults_ = list(value.args.defaults) + [item for item in getattr(value.args, 'kw_defaults', ()) if item is not None]
                    try:
                        for item in defaults_:
                            ast.literal_eval(item)
                    except (ValueError, TypeError):
                        return
                    bindings = {name: captures.get(name, SymbolRef('local', name=name, owner=identifier)) for name in locals_}
                    local_functions[target.id] = {'syntax': value, 'owner': identifier,
                        'captures': bindings, 'function': function}

        def iteration(target, value):
            for name in (item.id for item in ast.walk(target) if isinstance(item, ast.Name)):
                local_functions.pop(name, None)
            shape = data_shape(self, value, locals_, namespace, local_types)
            bind_shape(target, iterable_shape(shape), local_types)
            if isinstance(target, ast.Name):
                aliases[target.id] = tuple(SymbolRef('subscript', base=base,
                                                     index=ExprIR('*', precision='unknown'), precision='unknown') for base in roots(value))
            return bool(shape and shape.get('length', 0) > 0)

        def merge(left):
            previous_aliases, previous_types, previous_functions, previous_constants = left
            for name in tuple(constants):
                if name not in previous_constants or constants[name] != previous_constants[name]:
                    constants.pop(name)
            for name in tuple(local_functions):
                if local_functions[name] is not previous_functions.get(name):
                    local_functions.pop(name)
            for name, values in previous_aliases.items():
                combined = values + aliases.get(name, values)
                aliases[name] = tuple({repr(item.to_dict()): item for item in combined}.values())
            for name in set(local_types) | set(previous_types):
                if local_types.get(name) != previous_types.get(name):
                    current, previous = local_types.get(name), previous_types.get(name)
                    shapes = [value if isinstance(value, dict) or value is None else {'type': value} for value in (current, previous)]
                    local_types[name] = merge_shapes(shapes)

        resolve.assignment = assignment
        def deleted(target):
            if isinstance(target, ast.Name):
                aliases.pop(target.id, None)
                local_types.pop(target.id, None)
                local_functions.pop(target.id, None)
        resolve.deleted = deleted
        resolve.attribute = attribute
        resolve.target = roots
        resolve.iteration = iteration
        def empty_iteration(value):
            shape = data_shape(self, value, locals_, namespace, local_types)
            return bool(shape and shape['type'] == 'container' and shape.get('empty')
                        and not shape.get('runtime_empty'))
        resolve.empty_iteration = empty_iteration
        def iteration_completed(node):
            # A complete field-copy loop preserves each key/value association.
            # Ordinary loop merging loses it by unioning every value type.
            if (node.orelse or len(node.body) != 1 or not isinstance(node.body[0], ast.Expr)
                    or not isinstance(node.target, (ast.Tuple, ast.List)) or len(node.target.elts) != 2
                    or not all(isinstance(item, ast.Name) for item in node.target.elts)):
                return
            iterable, call = node.iter, node.body[0].value
            if (not isinstance(iterable, ast.Call) or iterable.args or iterable.keywords
                    or not isinstance(iterable.func, ast.Attribute) or iterable.func.attr != 'items'
                    or not isinstance(call, ast.Call) or len(call.args) != 3 or call.keywords
                    or self.value(call.func, namespace) is not builtins.setattr
                    or any(isinstance(item, ast.Name) and item.id in locals_ for item in ast.walk(call.func))):
                return
            key, value = node.target.elts
            if not (isinstance(call.args[0], ast.Name) and call.args[0].id not in (key.id, value.id)
                    and isinstance(call.args[1], ast.Name) and call.args[1].id == key.id
                    and isinstance(call.args[2], ast.Name) and call.args[2].id == value.id):
                return
            mapping = data_shape(self, iterable.func.value, locals_, namespace, local_types)
            if not mapping or mapping['type'] != 'container' or not mapping.get('closed_keys'):
                return
            updates = []
            for literal in mapping.get('items', {}):
                member, known = constant_value(literal)
                if not known or not isinstance(member, string_types):
                    return
                expression = ast.parse('(%s)[%s]' % (source(iterable.func.value), literal), mode='eval').body
                bound = ast.Call(func=call.func, args=[call.args[0], literal_node(member), expression], keywords=[])
                effect = self.resolve_call(bound, locals_, identifier, namespace, local_types)
                if effect is None or effect.reason != 'native-object-write':
                    return
                updates.append((ast.Attribute(value=call.args[0], attr=member, ctx=ast.Store()), expression))
            for target, expression in updates:
                assignment(target, expression)
        resolve.iteration_completed = iteration_completed
        def returned(value):
            shape = data_shape(self, value, locals_, namespace, local_types) if value is not None else {'type': 'none'}
            if shape and shape['type'] == 'string':
                from .data_types import finite_strings
                values = finite_strings(self, value, locals_, namespace, local_types)
                if values:
                    shape = dict(shape, values=values)
            returned_shapes.append(shape)
        resolve.returned = returned
        def define_function(node):
            # Keep source and lexical bindings, not a runtime function object.
            # Decorators can replace the callable, so their result stays opaque.
            local_functions.pop(node.name, None)
            defaults_ = list(node.args.defaults) + [value for value in getattr(node.args, 'kw_defaults', ()) if value is not None]
            try:
                for value in defaults_:
                    ast.literal_eval(value)
            except (ValueError, TypeError):
                return
            if not node.decorator_list:
                bindings = {name: captures.get(name, SymbolRef('local', name=name, owner=identifier)) for name in locals_}
                local_functions[node.name] = {'syntax': node, 'owner': identifier, 'captures': bindings,
                                             'function': function}
        resolve.function = define_function
        def imported(node):
            from .engine_contracts import native_data_import
            bindings = native_data_import(node, namespace)
            if bindings is None:
                return False
            from .data_types import runtime_shape
            for name, value in bindings.items():
                local_types[name] = runtime_shape(self, value)
            return True
        resolve.imported = imported
        def truth(node):
            text = substitute_source(source(node), {name: repr(item) for name, item in constants.items()})
            value, known = constant_value(text)
            if known and plain_scalar(value):
                return bool(value)
            from .data_types import proven_truth
            proven = proven_truth(self, node, locals_, namespace, local_types)
            if proven is not None:
                return proven
            return None
        resolve.truth = truth
        def assume(node, positive):
            if isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
                return assume(node.operand, not positive)
            if isinstance(node, ast.Compare) and len(node.ops) == 1 and isinstance(node.ops[0], (ast.Eq, ast.NotEq)):
                for value, other in ((node.left, node.comparators[0]), (node.comparators[0], node.left)):
                    literal, known = constant_value(source(other))
                    root = value
                    while isinstance(root, ast.Attribute):
                        root = root.value
                    if not known or not isinstance(literal, string_types) or not isinstance(root, ast.Name) or root.id not in locals_:
                        continue
                    shape = data_shape(self, value, locals_, namespace, local_types)
                    if shape and shape['type'] == 'string' and shape.get('values'):
                        equal = positive == isinstance(node.ops[0], ast.Eq)
                        values = [item for item in shape['values'] if (item == literal) == equal]
                        if values:
                            set_local_shape(value, dict(shape, values=values))
                return
            value, nonnull = node, positive
            if isinstance(node, ast.Compare) and len(node.ops) == 1 and isinstance(node.ops[0], (ast.Is, ast.IsNot)):
                other = node.comparators[0]
                if constant_value(source(other)) != (None, True):
                    return
                value = node.left
                nonnull = positive == isinstance(node.ops[0], ast.IsNot)
            elif not positive:
                # An empty native container is false too, so falsity alone
                # does not establish that an optional value is None.
                return
            if isinstance(value, ast.Name):
                shape = local_types.get(value.id)
                if isinstance(shape, dict) and shape['type'] == 'optional':
                    local_types[value.id] = shape['value'] if nonnull else {'type': 'none'}
        resolve.assume = assume
        resolve.checkpoint = lambda: (dict(aliases), dict(local_types), dict(local_functions), dict(constants))
        resolve.restore = lambda state: (aliases.clear(), aliases.update(state[0]), local_types.clear(), local_types.update(state[1]),
                                         local_functions.clear(), local_functions.update(state[2]), constants.clear(), constants.update(state[3]))
        resolve.merge = merge

        from .python_semantics import analyze_ir
        analyzed = analyze_ir(source_body, locals_, identifier, resolve)
        self.assignment_shapes[identifier] = assigned_shapes
        def always_exits(operations):
            if not operations:
                return False
            last = operations[-1]
            if last['op'] in ('return', 'raise'):
                return True
            if last['op'] == 'if':
                return always_exits(last['body']) and always_exits(last['else'])
            if last['op'] == 'try':
                return always_exits(last['finally']) or (always_exits(last['body']) and
                    all(always_exits(handler['body']) for handler in last['else']))
            return False
        summary['return_shape'] = merge_shapes(returned_shapes + ([] if always_exits(analyzed['program']['operations']) else [{'type': 'none'}]))
        if summary['return_shape'] and summary['return_shape']['type'] == 'scalar' and any(
                isinstance(fact, dict) and fact['type'] == 'container' and fact.get('length')
                for fact in initial_types.values()):
            from .finite_returns import exhaustive_string_returns
            proven_return = exhaustive_string_returns(self, normalized, initial_types, initial_constants, namespace)
            if proven_return:
                summary['return_shape'] = proven_return
                assumptions.add('exhaustive-finite-numeric-paths')
        receiver_shape = local_types.get(parameters[0]) if parameters else None
        if isinstance(receiver_shape, dict) and receiver_shape['type'] == 'optional':
            receiver_shape = receiver_shape['value']
        if isinstance(receiver_shape, dict) and receiver_shape['type'].startswith('class:'):
            summary['field_shapes'] = receiver_shape.get('fields', {})
            known = self.class_field_shapes.setdefault(receiver_shape['type'], {})
            def complete(shape):
                if not shape:
                    return False
                if shape['type'].startswith('class:'):
                    return all(complete(field) for field in shape.get('fields', {}).values())
                if shape['type'] == 'container':
                    return (shape.get('empty') or complete(shape.get('element')) or
                            shape.get('closed_items') and bool(shape.get('items')) and
                            all(complete(item) for item in shape['items'].values()))
                return shape['type'] in ('number', 'string', 'none', 'scalar')
            for name, shape in summary['field_shapes'].items():
                if shape and shape['type'] == 'container' and shape.get('element') and complete(shape):
                    known[name] = merge_shapes([known[name], shape]) if name in known else shape
        def qualify(record):
            value = dict(record)
            if value.get('kind') == 'store' and namespace is not vars(self.renpy.store):
                value['kind'], value['owner'] = 'module', function.__module__
            if isinstance(value.get('base'), dict):
                value['base'] = qualify(value['base'])
            return value

        def resolved_symbols(reason):
            return reason.startswith('function:') or reason == 'bounded-callable-alternatives'

        effects = analyzed['effects']
        writes, mutations = {}, {}
        for effect in effects:
            symbols = list(effect.may_write)
            if effect.target is not None and effect.kind == 'assign' and not effect.may_write:
                symbols.append(effect.target)
            for symbol in symbols:
                # Function-local assignments do not write caller state;
                # local parameter mutations do, and remain parameterized.
                if symbol.kind == 'local' and symbol.name not in parameters and symbol.name not in captures:
                    continue
                if effect.kind == 'assign' and symbol.kind == 'local':
                    continue
                record = symbol.to_dict() if resolved_symbols(effect.reason) else qualify(symbol.to_dict())
                writes[SymbolRef.from_dict(record).display()] = record
                # A proven native setattr replaces an attribute binding, just
                # like assignment; it does not mutate the value held there.
                if effect.kind == 'mutate' and effect.reason != 'native-object-write':
                    mutations[SymbolRef.from_dict(record).display()] = record
        reads = [qualify(symbol.to_dict()) for symbol in analyzed['reads'] if symbol.kind != 'local' or symbol.name in parameters or symbol.name in captures]
        closure = getattr(function, '__closure__', getattr(function, 'func_closure', None)) or ()
        freevars = getattr(function, '__code__', getattr(function, 'func_code', None)).co_freevars
        # Python adds a read-only class cell to methods that use super(),
        # including its explicit two-argument form. It is not a state closure.
        state_closure = any(name != '__class__' or type(cell.cell_contents) is not type
                            for name, cell in zip(freevars, closure))
        if state_closure or nonlocal_names:
            writes['*'] = SymbolRef.unknown().to_dict()
        summary.update(reads=reads, writes=list(writes.values()), mutations=list(mutations.values()),
                       precision='unknown' if '*' in writes or any(effect.precision == 'unknown' and effect.kind in ('unknown', 'function_call') for effect in effects)
                       else 'conservative' if assumptions or writes or any(effect.precision != 'exact' for effect in effects) else 'exact',
                       assumptions=sorted(assumptions), program=analyzed['program'])
        from .narrative_pruning import program_termination
        termination = program_termination(summary['program'], self.summaries)
        if termination:
            summary['termination'] = termination
        if namespace is not vars(self.renpy.store):
            def qualify_program(value):
                if isinstance(value, dict):
                    # Callee summaries and their bound arguments already carry
                    # their namespaces. Only the caller's syntax belongs here.
                    resolved = resolved_symbols(value.get('reason', ''))
                    return {key: item if resolved and key in ('may_read', 'may_write') else qualify_program(item)
                            for key, item in qualify(value).items()}
                if isinstance(value, list):
                    return [qualify_program(item) for item in value]
                return value
            summary['program'] = qualify_program(summary['program'])
        # Resolved calls carry dependencies that syntax alone cannot see,
        # including helpers reading store fields and dynamic namespace reads.
        # Those symbols already have the callee's namespace qualification.
        reads = {repr(record): record for record in summary['reads']}
        for effect in effects:
            if effect.kind not in ('function_call', 'value', 'text_display', 'screen_control', 'unknown'):
                continue
            for symbol in effect.may_read:
                base = symbol
                while base.base is not None:
                    base = base.base
                if base.kind == 'local' and base.owner == identifier and base.name not in parameters:
                    continue
                record = symbol.to_dict() if resolved_symbols(effect.reason) else qualify(symbol.to_dict())
                reads[repr(record)] = record
        summary['reads'] = list(reads.values())
        if captures:
            def bind_captures(value):
                if isinstance(value, dict):
                    if value.get('kind') == 'local' and value.get('owner') == identifier and value.get('name') in captures:
                        return captures[value['name']].to_dict()
                    return {key: bind_captures(item) for key, item in value.items()}
                if isinstance(value, list):
                    return [bind_captures(item) for item in value]
                return value
            for field in ('reads', 'writes', 'mutations', 'program'):
                summary[field] = bind_captures(summary[field])
        summary['global_namespace'] = 'store' if namespace is vars(self.renpy.store) else function.__module__
        self.active.remove(identifier)
        if previous_precision == 'unknown' and summary['precision'] != 'unknown':
            self.summary_improvement_revision += 1
        if depth_revision != self.depth_limit_revision:
            self.depth_limited[cache_key] = (analysis_depth, improvement_revision)
        else:
            self.depth_limited.pop(cache_key, None)
        return identifier

    def attribute_effect(self, node, names=(), owner='', namespace=None, local_types=None):
        from .data_types import data_type
        from .engine_contracts import native_object_setter
        parent_type = data_type(self, node.value, names, namespace, local_types)
        cls = self.class_types.get(parent_type)
        if cls is None:
            return None
        member = _static_attribute(cls, node.attr, None)
        if parent_type.startswith('class-object:') and member is object.__setattr__ and isinstance(node.ctx, ast.Load):
            return None
        if parent_type.startswith('class-object:') and node.attr == '__name__' and member is vars(type)['__name__'] and isinstance(node.ctx, ast.Load):
            return None
        if parent_type.startswith('class:') and node.attr == '__class__' and member is vars(object)['__class__'] and isinstance(node.ctx, ast.Load):
            return None
        from .engine_contracts import native_calendar_attribute
        if native_calendar_attribute(cls, node.attr, member) and isinstance(node.ctx, ast.Load):
            return None
        descriptor = type(member)
        if isinstance(node.ctx, ast.Store) and not native_object_setter(cls):
            return EffectIR('unknown', expression=parse_expression_ir(source(node), names, owner),
                            may_read=(SymbolRef.unknown(),), may_write=(SymbolRef.unknown(),),
                            precision='unknown', reason='unresolved-object-setter')
        if isinstance(node.ctx, ast.Del) and _static_attribute(cls, '__delattr__', None) is not object.__delattr__:
            return EffectIR('unknown', expression=parse_expression_ir(source(node), names, owner),
                            may_read=(SymbolRef.unknown(),), may_write=(SymbolRef.unknown(),),
                            precision='unknown', reason='unresolved-object-deleter')
        if type(member) is property and isinstance(node.ctx, ast.Load):
            return self.property_effect(node, names, owner, namespace, local_types)
        if isinstance(member, property) or (descriptor not in (types.FunctionType, types.MemberDescriptorType, staticmethod, classmethod)
                and _static_attribute(descriptor, '__get__', None) is not None):
            return EffectIR('unknown', expression=parse_expression_ir(source(node), names, owner),
                            may_read=(SymbolRef.unknown(),), may_write=(SymbolRef.unknown(),),
                            precision='unknown', reason='unresolved-object-descriptor')
        return None

    def property_effect(self, node, names=(), owner='', namespace=None, local_types=None, value=None):
        """Analyze an ordinary property's getter without reading the property."""
        from .data_types import data_shape
        parent = data_shape(self, node.value, names, namespace, local_types)
        if parent and parent['type'] == 'optional':
            parent = parent['value']
        cls = self.class_types.get(parent['type']) if parent else None
        member = _static_attribute(cls, node.attr, None) if cls else None
        function = (member.fset if value is not None else member.fget) if type(member) is property else None
        if type(function) is not types.FunctionType:
            return None
        key = '__renpylens_property_getter'
        facts = dict(local_types or {}, **{key: {'type': self.callable_type(function)}})
        call = ast.Call(func=ast.Name(id=key, ctx=ast.Load()), args=[node.value] + ([value] if value is not None else []), keywords=[])
        effect = self.resolve_call(call, tuple(names) + (key,), owner, namespace, facts)
        if effect:
            effect.expression = parse_expression_ir(source(node), names, owner)
        return effect

    def resolve_call(self, call, local_names=(), local_owner="", namespace=None, local_types=None, local_functions=None):
        from .data_types import data_type, data_shape, SCALARS
        if isinstance(call.func, ast.Attribute) and isinstance(call.func.value, ast.Call):
            parent = call.func.value
            if (self.value(parent.func, namespace) is builtins.super and len(parent.args) == 2 and not parent.keywords
                    and not any(isinstance(node, ast.Name) and node.id in local_names for node in ast.walk(parent.func))):
                start = self.value(parent.args[0], namespace)
                receiver = data_shape(self, parent.args[1], local_names, namespace, local_types)
                cls = self.class_types.get(receiver['type']) if receiver else None
                if type(start) is type and cls and start in cls.__mro__:
                    bases = cls.__mro__[cls.__mro__.index(start) + 1:]
                    member = next((vars(base)[call.func.attr] for base in bases if call.func.attr in vars(base)), None)
                    if member is object.__init__ and not call.args and not call.keywords:
                        return EffectIR('value', expression=parse_expression_ir(source(call), local_names, local_owner), reason='native-object-initializer')
                    if type(member) is types.FunctionType:
                        key = '__renpylens_super_method'
                        facts = dict(local_types or {}, **{key: {'type': self.callable_type(member)}})
                        bound = ast.Call(func=ast.Name(id=key, ctx=ast.Load()), args=[parent.args[1]] + list(call.args), keywords=call.keywords)
                        effect = self.resolve_call(bound, tuple(local_names) + (key,), local_owner, namespace, facts, local_functions)
                        if effect: effect.expression = parse_expression_ir(source(call), local_names, local_owner)
                        return effect
        if isinstance(call.func, ast.Attribute):
            receiver = self.value(call.func.value, namespace)
            known_receiver = not any(isinstance(item, ast.Name) and
                (item.id in local_names or item.id in (local_types or {})) for item in ast.walk(call.func.value))
            member = _static_attribute(receiver, call.func.attr, None) if known_receiver and plain_class(receiver) else None
            if type(member) is classmethod and type(member.__func__) is types.FunctionType:
                key = '__renpylens_class_method'
                facts = dict(local_types or {}, **{key: {'type': self.callable_type(member.__func__)}})
                bound = ast.Call(func=ast.Name(id=key, ctx=ast.Load()), args=[call.func.value] + list(call.args), keywords=call.keywords)
                effect = self.resolve_call(bound, tuple(local_names) + (key,), local_owner, namespace, facts, local_functions)
                if effect:
                    effect.expression = parse_expression_ir(source(call), local_names, local_owner)
                return effect
        if getattr(call, 'starargs', None) is not None or getattr(call, 'kwargs', None) is not None or any(
                isinstance(item, getattr(ast, 'Starred', ())) for item in call.args) or any(keyword.arg is None for keyword in call.keywords):
            from .call_arguments import expand_call, forward_sequence_pack
            expanded = expand_call(self, call, local_names, namespace, local_types)
            if expanded is None:
                expanded = forward_sequence_pack(self, call, local_names, namespace, local_types)
            if expanded is None:
                packs = [keyword.value for keyword in call.keywords if keyword.arg is None]
                if getattr(call, 'kwargs', None) is not None:
                    packs.append(call.kwargs)
                key_names = {node.id for pack in packs if isinstance(pack, ast.Dict) for key in pack.keys if key is not None
                             for node in ast.walk(key) if isinstance(node, ast.Name)}
                alternatives = [(name, (local_types or {}).get(name)) for name in sorted(key_names)]
                alternatives = [(name, fact['values']) for name, fact in alternatives if isinstance(fact, dict) and len(fact.get('values', ())) > 1]
                count = 1
                for name, values in alternatives:
                    count *= len(values)
                if alternatives and count <= 64:
                    import itertools
                    effects = []
                    for values in itertools.product(*(values for name, values in alternatives)):
                        facts = dict(local_types or {})
                        for (name, choices), value in zip(alternatives, values):
                            facts[name] = dict(facts[name], values=[value])
                        effect = self.resolve_call(call, local_names, local_owner, namespace, facts, local_functions)
                        if effect is None or effect.precision == 'unknown':
                            break
                        effects.append(effect)
                    else:
                        return EffectIR('function_call', expression=parse_expression_ir(source(call), local_names, local_owner),
                                        may_read=tuple(symbol for effect in effects for symbol in effect.may_read),
                                        may_write=tuple(symbol for effect in effects for symbol in effect.may_write),
                                        precision='conservative', reason='bounded-unpacked-calls')
                return EffectIR('unknown', expression=parse_expression_ir(source(call), local_names, local_owner),
                                may_read=(SymbolRef.unknown(),), may_write=(SymbolRef.unknown(),),
                                precision='unknown', reason='unresolved-function-unpacking')
            effect = self.resolve_call(expanded, local_names, local_owner, namespace, local_types, local_functions)
            if effect is not None:
                effect.expression = parse_expression_ir(source(call), local_names, local_owner)
            return effect
        shadowed = any(isinstance(item, ast.Name) and (item.id in local_names or item.id in (local_types or {}))
                       for item in ast.walk(call.func))
        lexical = (local_functions or {}).get(call.func.id) if isinstance(call.func, ast.Name) and shadowed else None
        shape = data_shape(self, call.func, local_names, namespace, local_types)
        instance = shape.get('value') if shape and shape['type'] == 'optional' else shape
        cls = self.class_types.get(instance['type']) if instance and instance['type'].startswith('class:') else None
        member = _static_attribute(cls, '__call__', None) if cls else None
        if type(member) is types.FunctionType:
            # Native callable factories have contracts for deferred display
            # work. A factory's arguments may reference locals while the
            # factory itself is native; syntax contracts check its identity.
            from .engine_contracts import native_effect
            native = native_effect(self, None if shadowed else self.value(call.func, namespace), call,
                                   local_names, local_owner, namespace, local_types)
            if native is not None:
                return native
            # Python looks up special methods on the type, even if an
            # instance field or __getattribute__ shadows the same spelling.
            # Bind self as data; neither the factory nor __call__ is executed.
            key = '__renpylens_instance_call'
            while key in local_names or key in (local_types or {}):
                key += '_'
            facts = dict(local_types or {}, **{key: {'type': self.callable_type(member)}})
            bound = ast.Call(func=ast.Name(id=key, ctx=ast.Load()), args=[call.func] + list(call.args), keywords=call.keywords)
            effect = self.resolve_call(bound, tuple(local_names) + (key,), local_owner, namespace, facts, local_functions)
            if effect is not None:
                effect.expression = parse_expression_ir(source(call), local_names, local_owner)
            return effect
        captured_callable = self.lexical_callables.get(shape['type']) if shape else None
        if captured_callable is not None:
            lexical = captured_callable
        if shape and shape['type'] == 'callable-set':
            effects = []
            key = '__renpylens_callable'
            for tag in shape['choices']:
                bound = ast.Call(func=ast.Name(id=key, ctx=ast.Load()), args=call.args, keywords=call.keywords)
                effect = self.resolve_call(bound, tuple(local_names) + (key,), local_owner, namespace,
                                           dict(local_types or {}, **{key: {'type': tag}}), local_functions)
                if effect is None or effect.precision == 'unknown':
                    return None
                effects.append(effect)
            return EffectIR('function_call', expression=parse_expression_ir(source(call), local_names, local_owner),
                            may_read=tuple(symbol for effect in effects for symbol in effect.may_read),
                            may_write=tuple(symbol for effect in effects for symbol in effect.may_write),
                            precision='conservative', reason='bounded-callable-alternatives')
        bound_callable = self.callables.get(shape['type']) if shape else None
        bound_class = self.class_types.get(shape['type']) if shape and shape['type'].startswith('class-object:') else None
        if shadowed and isinstance(call.func, ast.Name) and lexical is None and bound_callable is None and bound_class is None:
            return EffectIR('unknown', expression=parse_expression_ir(source(call), local_names, local_owner),
                            may_read=(SymbolRef.unknown(),), may_write=(SymbolRef.unknown(),),
                            precision='unknown', reason='local-callable')
        candidate = lexical['function'] if lexical else bound_callable if bound_callable is not None else bound_class if bound_class is not None else None if shadowed else self.value(call.func, namespace)
        if lexical and captured_callable is None:
            lexical = dict(lexical, types={name: fact for name, fact in (local_types or {}).items() if name in lexical['captures'] or '.' in name},
                           functions=dict(local_functions or {}))
        typed_receiver = None
        if isinstance(call.func, ast.Attribute) and (shadowed or bound_callable is not None):
            shape = data_shape(self, call.func.value, local_names, namespace, local_types)
            if shape and shape['type'] == 'optional':
                shape = shape['value']
            tag = shape['type'] if shape else None
            typed_receiver = self.class_types.get(tag)
            # A callable stored on this instance is already bound as a value.
            # It shadows class defaults and does not receive an implicit self.
            if bound_callable is not None and call.func.attr in (shape or {}).get('fields', {}):
                typed_receiver = None
            if typed_receiver:
                candidate = _static_attribute(typed_receiver, call.func.attr, None)
                if type(candidate) is staticmethod:
                    candidate = candidate.__func__
                    typed_receiver = None
                elif type(candidate) is classmethod and tag.startswith('class-object:'):
                    candidate = candidate.__func__
                elif tag.startswith('class-object:'):
                    # An instance method accessed through its class is unbound;
                    # its receiver is already an explicit argument.
                    typed_receiver = None
                if type(candidate) is not types.FunctionType and candidate is not object.__setattr__:
                    candidate = None
        from .data_types import data_shape, SCALARS
        if isinstance(call.func, ast.Attribute) and call.func.attr == 'get' and isinstance(call.func.value, ast.Call):
            receiver_call = call.func.value
            global_function = None if any(isinstance(item, ast.Name) and item.id in local_names for item in ast.walk(receiver_call.func)) else self.value(receiver_call.func, namespace)
            if global_function is builtins.globals and not receiver_call.args and not receiver_call.keywords and 1 <= len(call.args) <= 2 and not call.keywords:
                if data_type(self, call.args[0], local_names, namespace, local_types) in SCALARS:
                    expr = parse_expression_ir(source(call), local_names, local_owner)
                    key, known = self.constant_argument(call.args[0], local_names, namespace)
                    shape = data_shape(self, call.args[0], local_names, namespace, local_types)
                    targets = ((SymbolRef.store(key),) if known and isinstance(key, string_types) else
                               tuple(SymbolRef.store(value) for value in shape['values']) if shape and shape.get('values') else (SymbolRef.unknown(),))
                    return EffectIR('value', expression=expr, may_read=tuple(expr.reads) + targets,
                                    precision='conservative', reason='native-namespace-read')
        if isinstance(call.func, ast.Attribute) and (not shadowed and plain_container(self.value(call.func.value, namespace))
                or data_type(self, call.func.value, local_names, namespace, local_types) == 'container') and call.func.attr in (
                'get', 'keys', 'values', 'items', 'copy', 'count', 'index'):
            receiver = self.value(call.func.value, namespace)
            method = _static_attribute(type(receiver), call.func.attr, None)
            # Plain built-in data and the engine's revertable containers only;
            # a custom override is analyzed as ordinary game code.
            if shadowed or not isinstance(method, types.FunctionType) or callable_module(method) == 'renpy.revertable':
                if call.func.attr in ('get', 'count', 'index') and any(data_type(self, value, local_names, namespace, local_types) not in SCALARS
                        for value in call.args[:1]):
                    from .data_types import plain_equality_shape
                    collection = data_shape(self, call.func.value, local_names, namespace, local_types)
                    if (call.func.attr not in ('count', 'index') or call.keywords or not collection
                            or collection.get('container_kind') != 'sequence'
                            or not plain_equality_shape(self, collection)
                            or not all(plain_equality_shape(self, data_shape(self, value, local_names, namespace, local_types))
                                       for value in call.args)):
                        return None
                expr = parse_expression_ir(source(call), local_names, local_owner)
                return EffectIR('value', expression=expr, may_read=expr.reads, reason='plain-container-query')
        from .data_types import data_type
        def string_result(node):
            # A native number/None has none of these string methods and raises
            # before entering game code. It has no additional may-write state.
            return data_type(self, node, local_names, namespace, local_types) in SCALARS
        def scalar_argument(node):
            from .data_types import SCALARS
            return data_type(self, node, local_names, namespace, local_types) in SCALARS
        def string_arguments():
            method = call.func.attr
            if any(isinstance(value, getattr(ast, 'Starred', ())) for value in call.args) or any(keyword.arg is None for keyword in call.keywords):
                return False
            offset = {'split': 1, 'rsplit': 1, 'replace': 2, 'startswith': 1, 'endswith': 1,
                      'zfill': 0, 'ljust': 0, 'rjust': 0, 'center': 0}.get(method)
            if offset is not None and not all(scalar_argument(value) for value in list(call.args[offset:]) + [keyword.value for keyword in call.keywords]):
                return False
            if method == 'join':
                return len(call.args) == 1 and not call.keywords and data_type(
                    self, call.args[0], local_names, namespace, local_types) in ('container', 'string', 'range')
            return True
        if isinstance(call.func, ast.Attribute) and string_result(call.func.value) and string_arguments() and (call.func.attr in (
                'strip', 'lstrip', 'rstrip', 'lower', 'upper', 'replace', 'title', 'split', 'rsplit', 'join', 'startswith', 'endswith',
                'capitalize', 'casefold', 'swapcase', 'zfill', 'ljust', 'rjust', 'center')
                or call.func.attr == 'format' and all(keyword.arg is not None for keyword in call.keywords)
                and all(scalar_argument(value) for value in list(call.args) + [keyword.value for keyword in call.keywords])):
            expr = parse_expression_ir(source(call), local_names, local_owner)
            return EffectIR('value', expression=expr, may_read=expr.reads, reason='plain-string-operation')
        module = callable_module(candidate)
        from .engine_contracts import native_effect
        if (candidate is builtins.filter or candidate is builtins.map) and len(call.args) == 2 and not call.keywords:
            from .data_types import iterable_shape
            collection = data_shape(self, call.args[1], local_names, namespace, local_types)
            element = iterable_shape(collection)
            if collection and collection['type'] in ('container', 'string', 'range') and element:
                key = '__renpylens_callback_element'
                facts = dict(local_types or {}, **{key: element})
                scoped_names = tuple(local_names) + (key,)
                predicate = ast.Call(func=call.args[0], args=[ast.Name(id=key, ctx=ast.Load())], keywords=[])
                callback = self.resolve_call(predicate, scoped_names, local_owner, namespace, facts, local_functions)
                result = data_shape(self, predicate, scoped_names, namespace, facts)
                if callback is not None and callback.precision != 'unknown' and result and (candidate is builtins.map or result['type'] in SCALARS):
                    from .python_semantics import _target_symbol
                    base = _target_symbol(call.args[1], local_names, local_owner)
                    def bind_element(symbol):
                        if symbol.kind == 'local' and symbol.name == key:
                            return SymbolRef('subscript', base=base, index=ExprIR('*', precision='unknown'), precision='conservative')
                        if symbol.base is not None:
                            return SymbolRef(symbol.kind, base=bind_element(symbol.base), member=symbol.member,
                                             index=symbol.index, precision=symbol.precision)
                        return symbol
                    expression = parse_expression_ir(source(call), local_names, local_owner)
                    return EffectIR('function_call', expression=expression,
                        may_read=tuple(expression.reads) + tuple(bind_element(symbol) for symbol in callback.may_read),
                        may_write=tuple(bind_element(symbol) for symbol in callback.may_write),
                        precision='conservative', reason='bounded-map-callback' if candidate is builtins.map else 'bounded-filter-callback')
        native = native_effect(self, candidate, call, local_names, local_owner, namespace, local_types)
        if native is not None:
            return native
        constructor = self.constructor_effect(candidate, call, local_names, local_owner, namespace, local_types)
        if constructor is not None:
            return constructor
        if module == 'renpy.audio.filter':
            return EffectIR('presentation_constructor', expression=parse_expression_ir(source(call), local_names, local_owner))
        if (module == 'renpy.audio.music' and type(candidate) is types.FunctionType
                and candidate.__name__ in ('play', 'queue', 'stop', 'set_volume', 'set_pan',
                                           'set_audio_filter', 'set_pause', 'set_mixer')):
            return EffectIR('presentation', expression=parse_expression_ir(source(call), local_names, local_owner),
                            precision='conservative', reason='native-engine-operation')
        if isinstance(call.func, ast.Attribute) and call.func.attr in MUTATORS and plain_container(self.value(call.func.value, namespace)):
            from .python_semantics import _target_symbol
            target = _target_symbol(call.func.value, local_names, local_owner)
            return EffectIR('mutate', target, call.func.attr, parse_expression_ir(source(call), local_names, local_owner),
                            may_write=(target,), precision='conservative', reason='requires-plain-container')
        if type(candidate) is types.FunctionType:
            callee_namespace = getattr(candidate, '__globals__', getattr(candidate, 'func_globals', {}))
            same_namespace = (callee_namespace is namespace if namespace is not None else
                              callee_namespace is vars(self.renpy.store) or callee_namespace is self.primary_store)
            namespace_types = {name: fact for name, fact in (local_types or {}).items()
                               if same_namespace and name.split('.', 1)[0] not in local_names
                               and not name.startswith('$')}
            identifier = self.register(candidate, lexical=lexical, namespace_types=namespace_types)
            if identifier is None:
                return EffectIR('unknown', may_read=(SymbolRef.unknown(),), may_write=(SymbolRef.unknown(),),
                                precision='unknown', reason='unavailable-or-bounded-function-source',
                                expression=parse_expression_ir(source(call), local_names, local_owner))
            if identifier in self.active:
                return EffectIR('unknown', may_write=(SymbolRef.unknown(),), precision='unknown', reason='recursive-function')
            summary = self.summaries[identifier]
            arguments = list(call.args)
            if isinstance(call.func, ast.Attribute):
                receiver = self.value(call.func.value, namespace)
                if typed_receiver or (receiver is not None and not isinstance(receiver, (types.ModuleType, type))
                        and _static_attribute(type(receiver), call.func.attr, None) is candidate):
                    arguments.insert(0, call.func.value)
            positional = summary['positional_parameters']
            bindings = dict(zip(positional, arguments))
            vararg, kwarg = summary.get('vararg'), summary.get('kwarg')
            invalid = len(arguments) > len(positional) and not vararg or any(isinstance(item, getattr(ast, 'Starred', ())) for item in arguments)
            extra_keywords = []
            if vararg:
                bindings[vararg] = (call._sequence_pack if hasattr(call, '_sequence_pack')
                                    else ast.Tuple(elts=arguments[len(positional):], ctx=ast.Load()))
            keyword_parameters = set(summary['parameters']) - {vararg, kwarg} - set(summary['posonly_parameters'])
            seen_keywords = set()
            for keyword in call.keywords:
                if keyword.arg is None or keyword.arg in seen_keywords:
                    invalid = True
                elif keyword.arg in keyword_parameters:
                    if keyword.arg in bindings:
                        invalid = True
                    else:
                        bindings[keyword.arg] = keyword.value
                elif kwarg:
                    extra_keywords.append(keyword)
                else:
                    invalid = True
                seen_keywords.add(keyword.arg)
            if kwarg:
                bindings[kwarg] = ast.Dict(keys=[literal_node(item.arg) for item in extra_keywords], values=[item.value for item in extra_keywords])
            invalid = invalid or any(name not in bindings and name not in summary['default_parameters'] for name in summary['parameters'])
            if invalid:
                return EffectIR('unknown', expression=parse_expression_ir(source(call), local_names, local_owner),
                                may_read=(SymbolRef.unknown(),), may_write=(SymbolRef.unknown(),),
                                precision='unknown', reason='unresolved-function-arguments:' + identifier)
            types_at_call = {name: data_shape(self, value, local_names, namespace, local_types) for name, value in bindings.items()}
            # Keep finite string return inputs in the type context. Numeric
            # arguments still share summaries by type, rather than by value.
            from .data_types import finite_strings
            for name in summary.get('return_parameters', ()):
                fact = types_at_call.get(name)
                if fact and fact['type'] == 'string':
                    values = finite_strings(self, bindings[name], local_names, namespace, local_types)
                    if values:
                        types_at_call[name] = dict(fact, values=values)
            if typed_receiver and positional and _static_attribute(type(None), call.func.attr, None) is None:
                receiver_shape = types_at_call.get(positional[0])
                # Binding a method absent on None proves its instance exists
                # on this continuation. Keep that fact inside the method;
                # an explicit unbound call can still receive None.
                if receiver_shape and receiver_shape['type'] == 'optional':
                    types_at_call[positional[0]] = receiver_shape['value']
            values_at_call = {}
            for name in summary.get('selector_parameters', ()):
                if name not in bindings:
                    continue
                value, known = self.constant_argument(bindings[name], tuple(set(local_names) | set(local_types or {})), namespace)
                fact = types_at_call.get(name)
                if not known and fact and len(fact.get('values', ())) == 1:
                    value, known = fact['values'][0], True
                if known:
                    values_at_call[name] = value
            needs_types = (summary['precision'] == 'unknown' or summary.get('return_shape') is None or
                           any(value and value.get('values') for value in types_at_call.values()) or
                           any(value and (value['type'].startswith('class:') or value['type'] in ('container', 'optional')) for value in types_at_call.values()) or
                           bool(set(bindings) & set(summary['default_parameters'])))
            if values_at_call or needs_types and types_at_call and types_at_call != summary.get('parameter_types', {}):
                specialized = self.register(candidate, types_at_call, values_at_call, lexical, namespace_types)
                if specialized is not None:
                    identifier, summary = specialized, self.summaries[specialized]
            from .python_semantics import _target_symbol

            def fresh_container(value):
                if isinstance(value, (ast.List, ast.Tuple, ast.Set)):
                    children = value.elts
                elif isinstance(value, ast.Dict) and all(key is not None for key in value.keys):
                    children = value.keys + value.values
                else:
                    return False
                return all(fresh_container(child) or data_type(self, child, local_names, namespace, local_types) in SCALARS
                           for child in children)

            def argument_symbol(value):
                from .static_values import constant_value
                literal, known = constant_value(source(value))
                if fresh_container(value) or known and plain_scalar(literal):
                    return SymbolRef('temporary', name='literal-container', owner=local_owner, precision='exact')
                symbol = _target_symbol(value, local_names, local_owner)
                if namespace is not None and namespace is not vars(self.renpy.store):
                    def qualify_argument(item):
                        if item.kind == 'store':
                            return SymbolRef('module', name=item.name, owner=namespace.get('__name__', ''), precision=item.precision)
                        if item.base is not None:
                            return SymbolRef(item.kind, name=item.name, owner=item.owner, base=qualify_argument(item.base),
                                             member=item.member, index=item.index, precision=item.precision)
                        return item
                    symbol = qualify_argument(symbol)
                return symbol

            def bind(record):
                symbol = SymbolRef.from_dict(record)
                if symbol.kind == 'subscript' and symbol.base is not None and symbol.base.kind == 'local' and symbol.base.name in bindings:
                    value = bindings[symbol.base.name]
                    from .static_values import constant_value
                    key, known = constant_value(symbol.index.source)
                    selected = None
                    if known:
                        def matches(index):
                            from .data_types import finite_strings
                            literal, exact = constant_value(source(index))
                            if exact:
                                return literal == key
                            values = finite_strings(self, index, local_names, namespace, local_types)
                            return values == [key]
                        selected = (value.elts[key] if isinstance(value, (ast.Tuple, ast.List)) and isinstance(key, int) and -len(value.elts) <= key < len(value.elts)
                                    else next((item for index, item in zip(value.keys, value.values) if index is not None and matches(index)), None)
                                    if isinstance(value, ast.Dict) else None)
                    # A new one-entry dictionary owns its slots. A mutation
                    # through any successful lookup can only escape through
                    # that one value, even when the lookup key is dynamic.
                    if selected is None and isinstance(value, ast.Dict) and len(value.values) == 1 and value.keys[0] is not None:
                        selected = value.values[0]
                    if selected is not None:
                        return argument_symbol(selected)
                if symbol.kind == 'local' and symbol.name in bindings:
                    return argument_symbol(bindings[symbol.name])
                if symbol.kind == 'local' and symbol.name in summary['default_parameters']:
                    return SymbolRef('function_default', name=symbol.name, owner=identifier, precision='conservative')
                if symbol.base is not None:
                    base = bind(symbol.base.to_dict())
                    index = symbol.index
                    if index is not None and index.source != '*':
                        from .static_values import substitute_source
                        index = parse_expression_ir(substitute_source(index.source, dict((name, source(value)) for name, value in bindings.items())), local_names, local_owner)
                    return SymbolRef(symbol.kind, base=base, member=symbol.member, index=index, precision=symbol.precision)
                return symbol

            def escapes(symbol):
                while symbol.base is not None:
                    symbol = symbol.base
                return symbol.kind != 'temporary'

            return EffectIR('function_call', expression=parse_expression_ir(source(call), local_names, local_owner),
                            may_read=tuple(bind(item) for item in summary['reads']),
                            may_write=tuple(symbol for symbol in (bind(item) for item in summary['writes']) if escapes(symbol)),
                            precision=summary['precision'], reason='function:' + identifier)
        if (isinstance(call.func, ast.Attribute) and call.func.attr in MUTATORS
                and data_type(self, call.func.value, local_names, namespace, local_types) in (None, 'container')):
            from .python_semantics import _target_symbol
            target = _target_symbol(call.func.value, local_names, local_owner)
            return EffectIR('mutate', target, call.func.attr, parse_expression_ir(source(call), local_names, local_owner),
                            may_write=(target,), precision='conservative', reason='requires-plain-container')
        return None
