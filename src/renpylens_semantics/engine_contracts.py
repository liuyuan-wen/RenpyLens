"""Native API contracts; game replacements still use ordinary source analysis."""
import ast
import calendar
import collections
import types
import inspect

from .expressions import parse_expression_ir, source, literal
from .model import EffectIR, SymbolRef
from .static_values import constant_value
from .function_effects import plain_scalar, plain_container, scalar_types
from .runtime_compat import SimpleNamespace, static_attribute, string_types


def native_data_import(node, namespace):
    """Read already loaded standard data modules; never execute an import."""
    import sys
    from .function_registry import builtins
    builtin_namespace = namespace.get('__builtins__', builtins)
    importer = (vars(builtin_namespace) if isinstance(builtin_namespace, types.ModuleType) else builtin_namespace).get('__import__')
    if not (type(importer) is types.BuiltinFunctionType and importer.__name__ == '__import__' and
            importer.__module__ in ('builtins', '__builtin__')):
        return None
    if isinstance(node, ast.Import):
        result = {}
        for item in node.names:
            module = sys.modules.get(item.name)
            if type(module) is not types.ModuleType:
                return None
            numeric = (item.name == 'math' and type(vars(module).get('sin')) is types.BuiltinFunctionType
                       and module.sin.__module__ == 'math')
            dates = item.name == 'calendar' and module is calendar and native_function(vars(module).get('monthrange'), 'monthrange', ('calendar',))
            if not (numeric or dates):
                return None
            result[item.asname or item.name] = module
        return result
    if node.level or node.module not in ('math', 'random'):
        return None
    module = sys.modules.get(node.module)
    if type(module) is not types.ModuleType:
        return None
    result = {}
    for item in node.names:
        value = vars(module).get(item.name)
        if node.module == 'math':
            proven = plain_scalar(value) or type(value) is types.BuiltinFunctionType and value.__module__ == 'math'
        else:
            proven = (native_function(value, item.name, ('random',)) or
                      type(value) is types.BuiltinFunctionType and item.name == 'random' and
                      type(getattr(value, '__self__', None)).__module__ == 'random')
        if not proven:
            return None
        result[item.asname or item.name] = value
    return result


def native_function(function, name, modules, common_file=''):
    if type(function) is not types.FunctionType:
        return False
    common_name = common_file.rsplit('/', 1)[-1].rsplit('.', 1)[0]
    expected = (name, '_m1_' + common_name + name) if common_file and name.startswith('__') else (name,)
    if function.__name__ not in expected:
        return False
    path = getattr(function, '__code__', getattr(function, 'func_code', None)).co_filename.replace('\\', '/').lower()
    if common_file:
        return path.endswith('/renpy/common/' + common_file) or path == 'renpy/common/' + common_file
    if function.__module__ not in modules:
        return False
    module_path = function.__module__.replace('.', '/')
    return any(path == value or path.endswith('/' + value) for value in (module_path + '.py', module_path + '/__init__.py'))


def native_developer_display_hook(function, key):
    """The engine's missing-image hooks only prepare developer placeholders."""
    if key not in ('missing_show', 'missing_hide', 'missing_scene') or not native_function(
            function, '__' + key + '_callback', (), '_developer/developer.rpym'):
        return False
    if key != 'missing_show':
        return True
    namespace = getattr(function, '__globals__', getattr(function, 'func_globals', {}))
    placeholder = namespace.get('Placeholder')
    if type(placeholder) is not type or placeholder.__name__ != 'Placeholder':
        return False
    # A game may replace either the class or individual rendering methods.
    if not all(native_function(static_attribute(placeholder, name, None), name, (), '00placeholder.rpy')
               for name in ('__init__', '_duplicate', 'guess_base', 'get_child', 'visit', 'render')):
        return False
    return native_function(static_attribute(namespace.get('renpy'), 'count_displayables_in_layer', None),
                           'count_displayables_in_layer', ('renpy.exports', 'renpy.exports.displayexports'))


def native_constant_expression(registry, node, names=()):
    """Use Ren'Py's explicit constant declarations, including not_const revocation."""
    parts = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if not isinstance(node, ast.Name) or node.id in names:
        return False
    parts.append(node.id)
    name = '.'.join(reversed(parts))
    if name.startswith('store.'):
        name = name[6:]
    analysis = vars(registry.renpy).get('pyanalysis')
    if type(analysis) is not types.ModuleType:
        return False
    declare = vars(analysis).get('const')
    modules = ('renpy.pyanalysis', 'renpy.py2analysis', 'renpy.py3analysis')
    if not native_function(declare, 'const', modules):
        return False
    metadata = getattr(declare, '__globals__', getattr(declare, 'func_globals', {}))
    constants, excluded = metadata.get('constants'), metadata.get('not_constants')
    if type(constants) not in (set, frozenset) or type(excluded) not in (set, frozenset):
        return False
    return name in constants and name not in excluded


def native_shuffle(candidate, receiver=None):
    """Recognize native RNG dispatch without invoking instance callbacks."""
    function = candidate
    if type(candidate) is types.MethodType:
        function = getattr(candidate, '__func__', getattr(candidate, 'im_func', None))
        receiver = getattr(candidate, '__self__', getattr(candidate, 'im_self', None))
    if not native_function(function, 'shuffle', ('random',)):
        return False
    import random
    cls = type(receiver)
    engine_rng = (cls.__module__ in ('renpy.revertable', 'renpy.python') and cls.__name__ == 'DetRandom'
                  and native_function(static_attribute(cls, '__init__', None), '__init__', (cls.__module__,)))
    if cls is not random.Random and not engine_rng:
        return False
    if static_attribute(receiver, 'shuffle', None) is not function:
        return False
    # Random.shuffle dispatches through these methods; per-instance overrides
    # and game subclasses must remain ordinary callback analysis.
    for name in ('shuffle', 'random', '_randbelow', 'getrandbits'):
        if static_attribute(receiver, name, None) is not static_attribute(cls, name, None):
            return False
    below = static_attribute(cls, '_randbelow', None)
    if not any(native_function(below, name, ('random',)) for name in
               ('_randbelow', '_randbelow_with_getrandbits', '_randbelow_without_getrandbits')):
        return False
    for name in ('random', 'getrandbits'):
        method = static_attribute(cls, name, None)
        if method is static_attribute(random.Random, name, None):
            continue
        if not engine_rng or not native_function(method, name, (cls.__module__,)):
            return False
    return True


def native_float_random(registry, candidate, call, names=(), namespace=None, local_types=None):
    """Standard float RNG calls with numeric operands and native dispatch."""
    import random
    descriptor = static_attribute(random.Random, 'random', None)
    if type(candidate) not in (types.FunctionType, types.MethodType, types.BuiltinFunctionType) and candidate is not descriptor:
        return False
    if (any(isinstance(item, getattr(ast, 'Starred', ())) for item in call.args) or
            any(item.arg is None for item in call.keywords) or
            getattr(call, 'starargs', None) is not None or getattr(call, 'kwargs', None) is not None):
        return False
    receiver = getattr(candidate, '__self__', getattr(candidate, 'im_self', None))
    if receiver is None and isinstance(call.func, ast.Attribute):
        receiver = registry.value(call.func.value, namespace)
    cls = type(receiver)
    engine_rng = (cls.__module__ in ('renpy.revertable', 'renpy.python') and cls.__name__ == 'DetRandom'
                  and native_function(static_attribute(cls, '__init__', None), '__init__', (cls.__module__,)))
    if cls is not random.Random and not engine_rng:
        return False
    if (type(candidate) is types.BuiltinFunctionType and candidate.__name__ == 'random' or
            candidate is descriptor):
        return not call.args and not call.keywords
    function = (getattr(candidate, '__func__', getattr(candidate, 'im_func', None))
                if type(candidate) is types.MethodType else candidate)
    if not native_function(function, 'uniform', ('random',)):
        return False
    draw = static_attribute(cls, 'random', None)
    if static_attribute(receiver, 'random', None) is not draw:
        return False
    if draw is not static_attribute(random.Random, 'random', None) and not (
            engine_rng and native_function(draw, 'random', (cls.__module__,))):
        return False
    if len(call.args) > 2 or any(item.arg not in ('a', 'b') for item in call.keywords):
        return False
    supplied = ['a', 'b'][:len(call.args)] + [item.arg for item in call.keywords]
    if sorted(supplied) != ['a', 'b']:
        return False
    from .data_types import data_type
    return all(data_type(registry, item, names, namespace, local_types) == 'number'
               for item in list(call.args) + [item.value for item in call.keywords])


def native_absolute(candidate):
    return (type(candidate) is type and candidate.__module__ == 'renpy.display.core' and candidate.__name__ == 'absolute'
            and issubclass(candidate, float) and static_attribute(candidate, '__new__', None) is float.__new__
            and native_function(static_attribute(candidate, '__repr__', None), '__repr__', ('renpy.display.core',)))


def native_regex_pattern(value):
    """Identify the compiled pattern's native descriptors across Python versions."""
    import re
    cls = type(value)
    if not any(cls is vars(re).get(name) for name in ('Pattern', '_pattern_type')):
        return False
    descriptor_type = type(static_attribute(str, 'join'))
    return all(type(static_attribute(cls, name, None)) is descriptor_type
               and static_attribute(cls, name).__objclass__ is cls for name in ('sub', 'subn'))


def native_context_shape(registry, candidate, call):
    """Read the native image-inventory schema without calling the context API."""
    if (not native_function(candidate, 'context', ('renpy.game',)) or call.args or call.keywords
            or getattr(call, 'starargs', None) is not None or getattr(call, 'kwargs', None) is not None):
        return None
    namespace = getattr(candidate, '__globals__', getattr(candidate, 'func_globals', {}))
    contexts = namespace.get('contexts')
    if type(contexts) is not list or not contexts:
        return None
    for context in contexts:
        context_cls = type(context)
        if (context_cls.__module__ != 'renpy.execution' or context_cls.__name__ != 'Context'
                or static_attribute(context_cls, '__getattribute__', None) is not object.__getattribute__
                or static_attribute(context_cls, '__getattr__', None) is not None):
            return None
        images = static_attribute(context, 'images', None)
        images_cls = type(images)
        if (images_cls.__module__ != 'renpy.display.image' or images_cls.__name__ != 'ShownImageInfo'
                or static_attribute(images_cls, '__getattribute__', None) is not object.__getattribute__
                or static_attribute(images_cls, '__getattr__', None) is not None):
            return None
        shown = static_attribute(images, 'shown', None)
        if type(shown) is not set or any(type(item) is not tuple or len(item) != 2
                or not all(isinstance(part, string_types) for part in item) for item in shown):
            return None
    pair = {'type': 'container', 'container_kind': 'sequence', 'immutable': True,
            'length': 2, 'closed_items': True, 'element': {'type': 'string'}, 'items': {}}
    shown = {'type': 'container', 'container_kind': 'set', 'element': pair}
    images = {'type': registry.class_type(images_cls), 'fields': {'shown': shown}}
    return {'type': registry.class_type(context_cls), 'fields': {'images': images}}


def native_regex_substitution(registry, call, names=(), namespace=None, local_types=None):
    from .data_types import data_shape, data_type
    if not isinstance(call.func, ast.Attribute) or call.func.attr not in ('sub', 'subn'):
        return None
    parent = data_shape(registry, call.func.value, names, namespace, local_types)
    if not parent or parent['type'] != 'native-regex-pattern':
        return None
    if (len(call.args) > 3 or any(isinstance(value, getattr(ast, 'Starred', ())) for value in call.args)
            or getattr(call, 'starargs', None) is not None or getattr(call, 'kwargs', None) is not None):
        return None
    arguments = dict(zip(('repl', 'string', 'count'), call.args))
    for keyword in call.keywords:
        if keyword.arg not in ('repl', 'string', 'count') or keyword.arg in arguments:
            return None
        arguments[keyword.arg] = keyword.value
    if not all(name in arguments and data_type(registry, arguments[name], names, namespace, local_types) == 'string'
               for name in ('repl', 'string')):
        return None
    if 'count' in arguments and data_type(registry, arguments['count'], names, namespace, local_types) != 'number':
        return None
    if call.func.attr == 'sub':
        return {'type': 'string'}
    return {'type': 'container', 'container_kind': 'sequence', 'length': 2, 'closed_items': True,
            'empty': False, 'element': {'type': 'scalar'},
            'items': {'0': {'type': 'string'}, '1': {'type': 'number'}}}


def native_regex_query(registry, candidate, call, names=(), namespace=None, local_types=None):
    """String-only standard-library matching cannot invoke a game callback."""
    from .data_types import data_type
    if not any(native_function(candidate, name, ('re',)) for name in ('match', 'search', 'fullmatch')):
        return None
    if (len(call.args) > 3 or getattr(call, 'starargs', None) is not None
            or getattr(call, 'kwargs', None) is not None):
        return None
    arguments = dict(zip(('pattern', 'string', 'flags'), call.args))
    for keyword in call.keywords:
        if keyword.arg not in ('pattern', 'string', 'flags') or keyword.arg in arguments:
            return None
        arguments[keyword.arg] = keyword.value
    if not all(name in arguments and data_type(registry, arguments[name], names, namespace, local_types) == 'string'
               for name in ('pattern', 'string')):
        return None
    if 'flags' in arguments and data_type(registry, arguments['flags'], names, namespace, local_types) != 'number':
        return None
    return {'type': 'optional', 'value': {'type': 'native-regex-match'}}


def native_iterator_query(registry, candidate, call, names=(), namespace=None, local_types=None):
    """Describe a native iterator and an immediate lookup on a fresh iterator."""
    from .function_registry import builtins
    from .data_types import data_shape, iterable_shape, merge_shapes
    if call.keywords or getattr(call, 'starargs', None) is not None or getattr(call, 'kwargs', None) is not None:
        return None
    if candidate is builtins.iter and len(call.args) == 1:
        parent = data_shape(registry, call.args[0], names, namespace, local_types)
        if parent and parent['type'] in ('container', 'string', 'range'):
            return {'type': 'native-data-iterator', 'element': iterable_shape(parent)}
    if candidate is builtins.next and 1 <= len(call.args) <= 2 and isinstance(call.args[0], ast.Call):
        iterator = call.args[0]
        if any(isinstance(part, ast.Name) and (part.id in names or part.id in (local_types or {})) for part in ast.walk(iterator.func)):
            return None
        if registry.value(iterator.func, namespace) is not builtins.iter:
            return None
        parent = native_iterator_query(registry, builtins.iter, iterator, names, namespace, local_types)
        if parent and parent.get('element'):
            fallback = data_shape(registry, call.args[1], names, namespace, local_types) if len(call.args) == 2 else None
            return merge_shapes([parent['element'], fallback]) if len(call.args) == 2 else parent['element']
    return None


def plain_instance_class(registry, shape):
    """A known instance whose class query cannot invoke game descriptors."""
    if not shape or not shape['type'].startswith('class:'):
        return None
    cls = registry.class_types.get(shape['type'])
    if (cls is not None and static_attribute(cls, '__getattribute__', None) is object.__getattribute__
            and static_attribute(cls, '__class__', None) is vars(object)['__class__']):
        return cls
    return None


def native_calendar_attribute(cls, name, member):
    import datetime
    return ((cls is datetime.date or cls is datetime.datetime) and name in ('today', 'now')
            and type(member).__name__ == 'classmethod_descriptor'
            and (getattr(member, '__objclass__', None) is datetime.date
                 or getattr(member, '__objclass__', None) is datetime.datetime))


def native_calendar_query(candidate, call):
    import datetime
    if type(candidate) is not types.BuiltinFunctionType or call.args or call.keywords:
        return None
    cls = getattr(candidate, '__self__', None)
    name = candidate.__name__
    if native_calendar_attribute(cls, name, static_attribute(cls, name, None)):
        return 'native-datetime' if cls is datetime.datetime else 'native-date'
    return None


def native_calendar_value(registry, candidate, call, names=(), namespace=None, local_types=None):
    """Infer native calendar data without calculating dates or running hooks."""
    import datetime
    from .data_types import data_type
    kinds = {datetime.date: 'native-date', datetime.datetime: 'native-datetime',
             datetime.timedelta: 'native-duration'}
    if any(candidate is cls for cls in kinds):
        for value in call.args:
            if data_type(registry, value, names, namespace, local_types) != 'number':
                return None
        for keyword in call.keywords:
            kind = data_type(registry, keyword.value, names, namespace, local_types)
            if keyword.arg is None or kind != ('none' if keyword.arg == 'tzinfo' else 'number'):
                return None
        return {'type': kinds[candidate]}
    if (native_function(candidate, 'monthrange', ('calendar',)) and len(call.args) == 2 and not call.keywords
            and all(data_type(registry, value, names, namespace, local_types) == 'number' for value in call.args)):
        number = {'type': 'number'}
        return {'type': 'container', 'container_kind': 'sequence', 'empty': False,
                'element': number, 'items': {'0': number, '1': number}, 'length': 2, 'closed_items': True}
    return None


def native_analysis_boundary(function):
    modules = {
        'py_eval': ('renpy.python',), 'py_compile': ('renpy.python',),
        'call_in_new_context': ('renpy.exports', 'renpy.exports.contextexports', 'renpy.game'),
        'invoke_in_new_context': ('renpy.exports', 'renpy.exports.contextexports', 'renpy.game'),
        'display_menu': ('renpy.exports', 'renpy.exports.menuexports'),
        'interact': ('renpy.ui',),
        'show': ('renpy.exports', 'renpy.exports.displayexports'),
        'hide': ('renpy.exports', 'renpy.exports.displayexports'),
        'scene': ('renpy.exports', 'renpy.exports.displayexports'),
        'save': ('renpy.loadsave',),
        'force_autosave': ('renpy.loadsave',),
        'call_screen': ('renpy.exports', 'renpy.exports.statementexports'),
        'choice_for_skipping': ('renpy.exports', 'renpy.exports.menuexports'),
        'full_restart': ('renpy.exports', 'renpy.exports.restartexports'),
        'quit': ('renpy.exports', 'renpy.exports.restartexports'),
        'change_language': ('renpy.translation',),
    }
    name = function.__name__ if type(function) is types.FunctionType else ''
    return name in modules and native_function(function, name, modules[name])


def native_language_change(registry, candidate, call, names, owner, namespace, local_types):
    """Bound locale changes while preserving custom translation callbacks."""
    if not native_function(candidate, 'change_language', ('renpy.translation',)):
        return None
    target = call.args[0] if call.args else next((item.value for item in call.keywords if item.arg == 'language'), None)
    if target is None:
        return None
    language, known = registry.constant_argument(target, names, namespace)
    if not known or language is not None and not isinstance(language, string_types):
        return None
    translator = getattr(registry.renpy.game.script, 'translator', None)
    if translator is None:
        return None
    # Translate Python and statement blocks can change arbitrary story state.
    # Dialogue/string translations alone have no such code to invoke.
    if any(getattr(translator, field, {}).get(language) for field in ('python', 'block', 'early_block')):
        return None
    config = vars(registry.renpy.config)
    if (language is not None and config.get('defer_tl_scripts') and
            language not in registry.renpy.game.script.load_languages):
        return None
    clean_stores = config.get('translate_clean_stores', ())
    if any(not isinstance(name, string_types) or name in ('', 'store') for name in clean_stores):
        return None
    reads, writes = [], [SymbolRef.store('_history_list'), SymbolRef.store('nvl_list'),
                         SymbolRef('attribute', base=SymbolRef.store('_preferences'), member='language')]
    writes.extend(SymbolRef('module', name='*', owner='store.' + name) for name in clean_stores)
    callbacks = list(config.get('change_language_callbacks', ()))
    callbacks.extend(config.get('language_callbacks', {}).get(language, ()))
    for callback in callbacks:
        if native_function(callback, '__change_language', (), '00stylepreferences.rpy'):
            continue
        if type(callback) is not types.FunctionType:
            return None
        key = '__renpylens_language_callback'
        facts = dict(local_types or {})
        while key in names or key in facts:
            key += '_'
        facts[key] = {'type': registry.callable_type(callback)}
        effect = registry.resolve_call(ast.Call(func=ast.Name(id=key, ctx=ast.Load()), args=[], keywords=[]),
                                       tuple(names) + (key,), owner, namespace, facts)
        if effect is None or effect.precision == 'unknown':
            return None
        reads.extend(effect.may_read)
        writes.extend(effect.may_write)
    expression = parse_expression_ir(source(call), names, owner)
    return EffectIR('engine_control', expression=expression, may_read=tuple(expression.reads) + tuple(reads),
                    may_write=tuple(writes), precision='conservative', reason='native-language-change')


def native_pure(registry, candidate):
    """Use the engine's own declarations, with function/decorator identity."""
    if type(candidate) is not types.FunctionType:
        return False
    module = candidate.__module__ or ''
    if not module.startswith('renpy.') or not native_function(candidate, candidate.__name__, (module,)):
        return False
    if candidate not in registry.native_purity:
        from .function_source import function_syntax
        syntax = function_syntax(candidate, registry.renpy)
        namespace = getattr(candidate, '__globals__', getattr(candidate, 'func_globals', {}))
        marked = False
        for decorator in getattr(syntax, 'decorator_list', ()):
            if not isinstance(decorator, (ast.Name, ast.Attribute)):
                continue
            declaration = registry.value(decorator, namespace)
            if native_function(declaration, 'renpy_pure', ('renpy.exports', 'renpy.exports.commonexports')) or native_function(
                    declaration, 'pure', ('renpy.pyanalysis',)):
                marked = True
                break
        registry.native_purity[candidate] = marked
    return registry.native_purity[candidate]


def native_object_setter(cls, setter=None):
    """The engine rollback wrapper writes the field and records a plain snapshot."""
    setter = static_attribute(cls, '__setattr__', None) if setter is None else setter
    if setter is object.__setattr__:
        return True
    if type(setter) is not types.FunctionType:
        return False
    code = getattr(setter, '__code__', getattr(setter, 'func_code', None))
    path = code.co_filename.replace('\\', '/').lower()
    if code.co_name != 'do_mutation' or not any(path == name or path.endswith('/' + name)
            for name in ('renpy/revertable.py', 'renpy/python.py')):
        return False
    cells = getattr(setter, '__closure__', getattr(setter, 'func_closure', ())) or ()
    if len(cells) != 1:
        return False
    wrapped = cells[0].cell_contents
    if wrapped is not object.__setattr__:
        # Older engines wrap a small Python forwarder rather than the native
        # descriptor itself. Prove that forwarder without calling it.
        if not native_function(wrapped, '__setattr__', ('renpy.python', 'renpy.revertable')):
            return False
        from .function_source import function_syntax
        syntax = function_syntax(wrapped, None)
        namespace = getattr(wrapped, '__globals__', getattr(wrapped, 'func_globals', {}))
        if namespace.get('object', object) is not object or not isinstance(syntax, ast.FunctionDef) or len(syntax.body) != 1:
            return False
        arguments = [getattr(arg, 'arg', getattr(arg, 'id', '')) for arg in syntax.args.args]
        statement = syntax.body[0]
        if len(arguments) != 3 or not isinstance(statement, (ast.Expr, ast.Return)) or statement.value is None:
            return False
        if source(statement.value) != 'object.__setattr__(%s)' % ', '.join(arguments):
            return False
    # The wrapper calls self._clean(); a game override may execute state code.
    clean = static_attribute(cls, '_clean', None)
    dictionary = static_attribute(cls, '__dict__', None)
    return type(dictionary) in (types.GetSetDescriptorType, types.MemberDescriptorType) and native_function(
        clean, '_clean', ('renpy.revertable', 'renpy.python'))


def native_achievement_effect(candidate, call, names, owner):
    """Bound native achievement state without executing backend callbacks."""
    methods = {
        'grant': ('grant', 'has'), 'sync': ('grant', 'has'),
        'register': ('register',), 'clear': ('clear',), 'clear_all': ('clear_all',),
        'progress': ('progress', 'has', 'grant'), 'grant_progress': ('progress', 'has', 'grant'),
        'has': ('has',), 'get_progress': (),
    }
    name = candidate.__name__ if type(candidate) is types.FunctionType else ''
    if name not in methods or not native_function(candidate, name, (), '00achievement.rpy'):
        return None
    if any(isinstance(value, getattr(ast, 'Starred', ())) for value in call.args) or any(
            keyword.arg is None for keyword in call.keywords):
        return None
    try:
        inspect.getcallargs(candidate, *([None] * len(call.args)),
                            **dict((keyword.arg, None) for keyword in call.keywords))
    except TypeError:
        return None
    namespace = getattr(candidate, '__globals__', getattr(candidate, 'func_globals', {}))
    callbacks = ('progress', 'has') if name == 'grant_progress' else ('has',) if name in ('grant', 'progress') else ()
    if any(not native_function(namespace.get(callback), callback, (), '00achievement.rpy') for callback in callbacks):
        return None
    if methods[name]:
        backends = namespace.get('backends')
        if not plain_container(backends):
            return None
        for backend in backends:
            for method in methods[name]:
                function = static_attribute(backend, method, None)
                if not any(native_function(function, method, (), filename)
                           for filename in ('00achievement.rpy', '00steam.rpy')):
                    return None  # A custom backend can write game state.
    expr = parse_expression_ir(source(call), names, owner)
    granted = SymbolRef.persistent('_achievements')
    progress = SymbolRef.persistent('_achievement_progress')
    backends = SymbolRef('module', name='backends', owner='achievement')
    fields = ((progress,) if name == 'get_progress' else (backends,) if name == 'register'
              else (granted, backends) if name in ('grant', 'has', 'sync') else (granted, progress, backends))
    if name in ('has', 'get_progress'):
        return EffectIR('value', expression=expr, may_read=tuple(expr.reads) + fields,
                        precision='conservative', reason='native-achievement-' + name.replace('_', '-'))
    writes = (backends,) if name in ('sync', 'register') else (granted, backends) if name == 'grant' else fields
    return EffectIR('engine_control', expression=expr, may_read=tuple(expr.reads) + fields,
                    may_write=writes, precision='conservative', reason='native-achievement-' + name.replace('_', '-'))


def native_effect(registry, candidate, call, names, owner, namespace=None, local_types=None):
    from .function_registry import builtins
    from .data_types import data_shape, data_type, SCALARS
    from .native_callbacks import native_callback_effect, callback_effect
    lookup_names = set(names) | set(local_types or {})
    callback = native_callback_effect(registry, candidate, call, names, owner, namespace, local_types)
    if callback is not None:
        return callback
    achievement = native_achievement_effect(candidate, call, names, owner)
    if achievement is not None:
        return achievement
    expr = parse_expression_ir(source(call), names, owner)
    if native_regex_substitution(registry, call, names, namespace, local_types):
        return EffectIR('value', expression=expr, may_read=expr.reads,
                        reason='native-regex-substitution')
    if native_regex_query(registry, candidate, call, names, namespace, local_types):
        return EffectIR('value', expression=expr, may_read=expr.reads, reason='native-regex-query')
    if any(native_function(candidate, name, ('re',)) for name in ('match', 'search', 'fullmatch')):
        return EffectIR('unknown', expression=expr, may_read=(SymbolRef.unknown(),),
                        may_write=(SymbolRef.unknown(),), precision='unknown', reason='unproven-regex-query')
    if native_iterator_query(registry, candidate, call, names, namespace, local_types):
        return EffectIR('value', expression=expr, may_read=expr.reads, reason='native-iterator-query')
    shuffle_receiver = (registry.value(call.func.value, namespace) if native_function(candidate, 'shuffle', ('random',))
                        and isinstance(call.func, ast.Attribute) and not any(
                            isinstance(item, ast.Name) and item.id in lookup_names for item in ast.walk(call.func.value)) else None)
    if (native_shuffle(candidate, shuffle_receiver) and len(call.args) == 1 and not call.keywords
            and getattr(call, 'starargs', None) is None and getattr(call, 'kwargs', None) is None):
        shape = data_shape(registry, call.args[0], names, namespace, local_types)
        if shape and shape['type'] == 'container' and shape.get('container_kind') == 'sequence':
            from .python_semantics import _target_symbol
            target = _target_symbol(call.args[0], names, owner)
            return EffectIR('mutate', target, 'shuffle', expr, expr.reads, (target,),
                            'conservative', 'native-random-shuffle')
    if (native_function(candidate, 'list_files', ('renpy.exports', 'renpy.exports.loaderexports'))
            and len(call.args) <= 1 and all(keyword.arg == 'common' for keyword in call.keywords)
            and not (call.args and call.keywords)
            and getattr(call, 'starargs', None) is None and getattr(call, 'kwargs', None) is None
            and all(data_type(registry, value, names, namespace, local_types) in SCALARS
                    for value in list(call.args) + [keyword.value for keyword in call.keywords])):
        return EffectIR('value', expression=expr, may_read=expr.reads, reason='native-resource-file-list')
    if (candidate is collections.defaultdict and len(call.args) <= 1 and not call.keywords
            and not any(isinstance(value, getattr(ast, 'Starred', ())) for value in call.args)
            and getattr(call, 'starargs', None) is None and getattr(call, 'kwargs', None) is None):
        factory = registry.value(call.args[0], namespace) if call.args and not any(
            isinstance(value, ast.Name) and value.id in lookup_names for value in ast.walk(call.args[0])) else None
        empty = not call.args or constant_value(source(call.args[0])) == (None, True)
        scalar_factory = any(factory is value for value in (builtins.int, builtins.float, builtins.str, builtins.bool))
        container_factory = any(factory is value for value in (builtins.list, builtins.dict, builtins.set, builtins.tuple))
        native_container = (type(factory) is type and factory.__module__ in ('renpy.revertable', 'renpy.python')
                            and factory.__name__ in ('RevertableList', 'RevertableDict', 'RevertableSet'))
        # A missing-key read can invoke the stored factory. Until that callback
        # is modeled separately, keep custom factories opaque at this boundary.
        if empty or scalar_factory or container_factory or native_container:
            return EffectIR('value', expression=expr, may_read=expr.reads, reason='native-defaultdict-constructor')
    if native_function(candidate, 'change_language', ('renpy.translation',)):
        return native_language_change(registry, candidate, call, names, owner, namespace, local_types)
    if native_function(candidate, 'substitute', ('renpy.exports', 'renpy.exports.sayexports')):
        from .data_types import finite_strings
        try:
            bound = inspect.getcallargs(candidate, *call.args,
                                        **dict((keyword.arg, keyword.value) for keyword in call.keywords))
        except TypeError:
            bound = {}
        templates = finite_strings(registry, bound['s'], names, namespace, local_types) if 's' in bound else None
        translate = bound.get('translate', True)
        translate_kind = data_type(registry, translate, names, namespace, local_types) if isinstance(translate, ast.AST) else 'number'
        translate_value, translate_known = constant_value(source(translate)) if isinstance(translate, ast.AST) else (translate, True)
        if templates and translate_kind in SCALARS:
            templates = set(templates)
            if not translate_known or translate_value:
                import re
                translator = getattr(getattr(getattr(registry.renpy, 'game', None), 'script', None), 'translator', None)
                tables = static_attribute(translator, 'strings', {})
                legacy = vars(registry.renpy.config).get('translations')
                mappings = [static_attribute(table, 'translations', {}) for table in dict.values(tables)] if (
                    isinstance(tables, dict) and (plain_container(tables) or type(tables) is collections.defaultdict)) else [None]
                if legacy is not None:
                    mappings.append(legacy)
                original = tuple(templates)
                for translations in mappings:
                    if not isinstance(translations, dict) or not plain_container(translations):
                        return None
                    for text in original:
                        value = dict.get(translations, text, dict.get(translations, re.sub(r'\{\#.*?\}', '', text)))
                        if value is not None:
                            if not isinstance(value, string_types):
                                return None
                            templates.add(value)
            # A literal caption without substitutions never reads scope or
            # invokes an expression/conversion inside the engine formatter.
            if templates and all(isinstance(text, string_types) and '[' not in text for text in templates):
                return EffectIR('value', expression=expr, may_read=expr.reads, reason='native-literal-substitution')
    if any(native_function(candidate, name, ('renpy.loadsave',)) for name in ('save', 'force_autosave')):
        # Saving invokes configured callbacks and object serialization hooks.
        # Keep that uncertainty at the API boundary instead of recursively
        # expanding the engine's rollback log and serializer implementation.
        return EffectIR('unknown', expression=expr, may_read=tuple(expr.reads) + (SymbolRef.unknown(),),
                        may_write=(SymbolRef.unknown(),), precision='unknown', reason='unresolved-save-hooks')
    if native_calendar_query(candidate, call):
        return EffectIR('value', expression=expr, reason='native-calendar-query')
    wrapper = type(candidate)
    if (wrapper.__module__ == 'renpy.ui' and wrapper.__name__ == 'Wrapper' and not call.args and not call.keywords
            and native_function(static_attribute(wrapper, '__call__', None), '__call__', ('renpy.ui',))):
        function = static_attribute(candidate, 'function', None)
        defaults = static_attribute(candidate, 'kwargs', None)
        if (type(function) is type and function.__module__ == 'renpy.display.behavior' and function.__name__ == 'SayBehavior'
                and native_function(static_attribute(function, '__init__', None), '__init__', ('renpy.display.behavior',))
                and type(defaults) is dict and not defaults):
            return EffectIR('presentation', expression=expr, reason='native-dialogue-dismiss-behavior')
    if candidate is builtins.super and len(call.args) == 2 and not call.keywords:
        start = registry.value(call.args[0], namespace)
        receiver = data_shape(registry, call.args[1], names, namespace, local_types)
        cls = registry.class_types.get(receiver['type']) if receiver else None
        if type(start) is type and cls and start in cls.__mro__:
            return EffectIR('value', expression=expr, may_read=expr.reads, reason='native-super-reference')
    if candidate is builtins.callable and len(call.args) == 1 and not call.keywords:
        return EffectIR('value', expression=expr, may_read=expr.reads, reason='native-callable-check')
    if native_absolute(candidate) and not call.keywords and len(call.args) <= 1 and all(
            data_type(registry, node, names, namespace, local_types) in SCALARS for node in call.args):
        return EffectIR('value', expression=expr, may_read=expr.reads, reason='native-absolute-coordinate')
    displayable = (getattr(candidate, '__globals__', getattr(candidate, 'func_globals', {})).get('Displayable')
                   if type(candidate) is types.FunctionType else None)
    if (native_function(candidate, '__init__', ('renpy.display.displayable', 'renpy.display.core')) and call.args
            and type(displayable) is type and static_attribute(displayable, '__init__', None) is candidate):
        from .python_semantics import _target_symbol
        receiver = _target_symbol(call.args[0], names, owner)
        fields = tuple(SymbolRef('attribute', base=receiver, member=name, precision='conservative')
                       for name in ('style', 'focus_name', 'default', '_tooltip', '_args'))
        return EffectIR('value', expression=expr, may_read=expr.reads, may_write=fields,
                        precision='conservative', reason='native-displayable-initializer')
    module = getattr(candidate, '__module__', '') if type(candidate) is types.FunctionType else ''
    name = candidate.__name__ if type(candidate) is types.FunctionType else ''
    if native_function(candidate, 'ConditionSwitch', ('renpy.display.layout',)):
        from .data_types import data_type, SCALARS
        if (not call.args or len(call.args) % 2 or
                any(type(node).__name__ == 'Starred' for node in call.args) or
                any(keyword.arg is None for keyword in call.keywords) or
                getattr(call, 'starargs', None) is not None or getattr(call, 'kwargs', None) is not None):
            return None
        prediction = next((keyword.value for keyword in call.keywords if keyword.arg == 'predict_all'), None)
        if prediction is not None and data_type(registry, prediction, names, namespace, local_types) not in SCALARS:
            return None
        if prediction is None or source(prediction) == 'None':
            prediction_default = static_attribute(getattr(registry.renpy, 'config', None), 'conditionswitch_predict_all', False)
            if not plain_scalar(prediction_default):
                return None
        reads = list(expr.reads)
        for condition in call.args[::2]:
            value, known = constant_value(source(condition))
            if not known:
                return None
            if value is True or value is False or value is None:
                continue
            if not isinstance(value, string_types):
                return None
            try:
                predicate = ast.parse(value, mode='eval').body
            except SyntaxError:
                return None
            # These scalar predicates cannot dispatch a game callback when
            # the displayable later selects its image. Calls, properties and
            # indexed reads need their own deferred evaluation model.
            allowed = (ast.Expression, ast.Name, ast.Load, ast.BoolOp, ast.UnaryOp,
                ast.BinOp, ast.Compare, ast.boolop, ast.unaryop, ast.operator, ast.cmpop) + tuple(
                kind for kind in (getattr(ast, 'Num', None), getattr(ast, 'Str', None),
                                  getattr(ast, 'Constant', None), getattr(ast, 'NameConstant', None))
                if kind is not None)
            if (any(not isinstance(node, allowed) for node in ast.walk(predicate)) or
                    data_type(registry, predicate, names, namespace, local_types) not in SCALARS):
                return None
            reads.extend(parse_expression_ir(value, names, owner).reads)
        return EffectIR('presentation_constructor', expression=expr, may_read=tuple(reads),
                        reason='native-condition-switch')
    graphic_constructors = {'renpy.display.imagelike': ('Solid', 'Frame'),
                            'renpy.display.image': ('ImageReference',),
                            'renpy.display.layout': ('Null', 'AlphaMask', 'MultiBox', 'Grid'),
                            'renpy.display.im': ('Scale', 'AlphaMask', 'Crop', 'Composite', 'MatrixColor'),
                            'renpy.display.video': ('Movie',),
                            'renpy.color': ('Color',),
                            'renpy.display.transform': ('Transform',),
                            'renpy.display.transition': ('Dissolve',),
                            'renpy.text.text': ('Text',)}
    if type(candidate) is type and candidate.__name__ in graphic_constructors.get(candidate.__module__, ()):
        constructor = static_attribute(candidate, '__init__')
        # These constructors prepare graphics. Argument calls are analyzed
        # separately; animation and time-warp callbacks retain their effects.
        allocator = static_attribute(candidate, '__new__', None)
        if type(allocator) is staticmethod:
            allocator = allocator.__func__
        if native_function(constructor, '__init__', (candidate.__module__,)) or (
                constructor is object.__init__ and native_function(allocator, '__new__', (candidate.__module__,))):
            callback = next((keyword.value for keyword in call.keywords if keyword.arg == 'function'), None)
            if any(keyword.arg is None for keyword in call.keywords):
                return None
            if candidate.__name__ == 'Transform' and len(call.args) >= 2:
                callback = call.args[1]
            if candidate.__name__ == 'Dissolve':
                callback = next((keyword.value for keyword in call.keywords if keyword.arg == 'time_warp'), None)
                if len(call.args) >= 5:
                    callback = call.args[4]
            if callback is not None and source(callback) != 'None':
                arguments = ([{'type': 'number'}] if candidate.__name__ == 'Dissolve' else
                             [{'type': 'engine-transform'}, {'type': 'number'}, {'type': 'number'}])
                effect = callback_effect(registry, callback, arguments,
                                         names, owner, namespace, local_types)
                if effect is None:
                    return EffectIR('unknown', expression=expr, may_read=(SymbolRef.unknown(),),
                                    may_write=(SymbolRef.unknown(),), precision='unknown', reason='unresolved-display-callback')
                effect.expression = expr
                return effect
            return EffectIR('presentation_constructor', expression=expr, reason='native-graphic-constructor')
    cls = type(candidate)
    if (cls.__module__ == 'renpy.display.transform' and cls.__name__ == 'ATLTransform' and
            native_function(static_attribute(cls, '__call__', None), '__call__', ('renpy.atl',))):
        # Calling a parameterized ATL transform copies/binds its displayable;
        # it does not execute the animation's statements or function callbacks.
        return EffectIR('presentation_constructor', expression=expr, reason='native-atl-binding')
    if (cls.__module__ == 'renpy.defaultstore' and cls.__name__ == '_layout_class' and
            native_function(static_attribute(cls, '__call__', None), '__call__', ('renpy.defaultstore',))):
        layout = static_attribute(candidate, 'cls', None)
        if (type(layout) is type and layout.__module__ == 'renpy.display.layout' and
                layout.__name__ in ('MultiBox', 'Grid') and
                native_function(static_attribute(layout, '__init__', None), '__init__', ('renpy.display.layout',))):
            return EffectIR('presentation_constructor', expression=expr, reason='native-layout-constructor')
    if native_function(candidate, 'image_exists', ('renpy.display.image',)):
        return EffectIR('value', expression=expr, may_read=expr.reads, reason='native-image-query')
    if name in ('saturation', 'brightness', 'contrast', 'tint', 'invert', 'opacity', 'identity') and native_function(candidate, name, ('renpy.display.im',)):
        return EffectIR('value', expression=expr, may_read=expr.reads, reason='native-color-matrix')
    if native_function(candidate, 'get_screen', ('renpy.display.screen',)):
        return EffectIR('value', expression=expr, may_read=expr.reads, reason='native-screen-query')
    if (native_function(candidate, 'call_stack_depth', ('renpy.exports', 'renpy.exports.contextexports'))
            and not call.args and not call.keywords):
        return EffectIR('value', expression=expr, may_read=expr.reads, reason='native-call-stack-query')
    if native_function(candidate, 'log', ('renpy.exports', 'renpy.exports.debugexports')):
        return EffectIR('presentation', expression=expr, may_read=expr.reads, reason='native-log-output')
    if any(native_function(candidate, spelling, (module_name,)) for module_name, spelling in (
            ('renpy.display.imagelike', 'Crop'), ('renpy.display.im', 'image'),
            ('renpy.display.layout', 'Composite'), ('renpy.display.layout', 'LiveComposite'),
            ('renpy.display.particle', 'SnowBlossom'))):
        return EffectIR('presentation_constructor', expression=expr, reason='native-graphic-constructor')
    if (type(candidate) is type and candidate.__module__ == 'renpy.display.behavior' and candidate.__name__ == 'Adjustment' and
            native_function(static_attribute(candidate, '__init__', None), '__init__', ('renpy.display.behavior',)) and
            not call.args and not call.keywords):
        return EffectIR('presentation_constructor', expression=expr, reason='native-adjustment-constructor')
    if (native_function(candidate, 'change', ('renpy.display.behavior',))
            and isinstance(call.func, ast.Attribute) and len(call.args) == 1 and not call.keywords):
        from .data_types import data_shape, data_type
        receiver = data_shape(registry, call.func.value, names, namespace, local_types)
        cls = registry.class_types.get(receiver['type']) if receiver else None
        fields = receiver.get('fields', {}) if receiver else {}
        if (cls is not None and cls.__module__ == 'renpy.display.behavior' and cls.__name__ == 'Adjustment'
                and native_function(static_attribute(cls, 'end_animation', None), 'end_animation', ('renpy.display.behavior',))
                and all(static_attribute(cls, name, None) is None for name in ('changed', 'raw_changed'))
                and all((fields.get(name) or {}).get('type') == 'none' for name in ('changed', 'raw_changed'))
                and data_type(registry, call.args[0], names, namespace, local_types) == 'number'):
            return EffectIR('presentation', expression=expr, may_read=expr.reads, reason='native-adjustment-change')
    if native_float_random(registry, candidate, call, names, namespace, local_types):
        return EffectIR('value', expression=expr, may_read=expr.reads,
                        precision='conservative', reason='native-random-value')
    if type(candidate) is types.MethodType:
        function = getattr(candidate, '__func__', getattr(candidate, 'im_func', None))
        receiver = getattr(candidate, '__self__', getattr(candidate, 'im_self', None))
        if (type(receiver).__module__ == 'random' and type(receiver).__name__ == 'Random' and
                function.__name__ in ('random', 'randint', 'randrange', 'choice', 'getrandbits') and
                native_function(function, function.__name__, ('random',))):
            return EffectIR('value', expression=expr, may_read=expr.reads,
                            precision='conservative', reason='native-random-value')
    if type(candidate) is type and candidate.__module__ == 'store':
        constructor = static_attribute(candidate, '__init__', None)
        if native_function(constructor, '__init__', (), '00matrixcolor.rpy'):
            return EffectIR('presentation_constructor', expression=expr, reason='native-color-matrix')
    from .function_registry import builtins
    from .data_types import data_type, SCALARS
    if native_calendar_value(registry, candidate, call, names, namespace, local_types):
        return EffectIR('value', expression=expr, may_read=expr.reads, reason='native-calendar-value')
    if type(candidate) is types.BuiltinFunctionType and candidate.__module__ == 'time' and candidate.__name__ in (
            'time', 'monotonic', 'perf_counter', 'clock') and not call.args and not call.keywords:
        return EffectIR('value', expression=expr, reason='native-clock-query')
    if type(candidate) is types.BuiltinFunctionType and candidate.__module__ == 'math' and not call.keywords:
        if all(data_type(registry, value, names, namespace, local_types) in SCALARS for value in call.args):
            return EffectIR('value', expression=expr, may_read=expr.reads, reason='native-math-operation')
    if candidate is builtins.enumerate and 1 <= len(call.args) <= 2 and not call.keywords:
        if data_type(registry, call.args[0], names, namespace, local_types) in ('container', 'string', 'range'):
            return EffectIR('value', expression=expr, may_read=expr.reads, reason='native-data-enumeration')
    if type(candidate) is type and candidate.__module__ == 'builtins' and issubclass(candidate, BaseException):
        if not call.keywords and all(data_type(registry, value, names, namespace, local_types) in SCALARS for value in call.args):
            return EffectIR('value', expression=expr, may_read=expr.reads, reason='native-exception-constructor')
    if candidate is builtins.sum and call.args and len(call.args) <= 2 and not call.keywords:
        from .data_types import data_shape, iterable_shape
        element = iterable_shape(data_shape(registry, call.args[0], names, namespace, local_types))
        if element and element['type'] == 'number' and all(data_type(registry, value, names, namespace, local_types) == 'number' for value in call.args[1:]):
            return EffectIR('value', expression=expr, may_read=expr.reads, reason='native-numeric-reduction')
    if candidate is builtins.min or candidate is builtins.max:
        if call.args and not call.keywords and all(data_type(registry, value, names, namespace, local_types) == 'number' for value in call.args):
            return EffectIR('value', expression=expr, may_read=expr.reads, reason='native-numeric-reduction')
        if len(call.args) == 1 and not call.keywords:
            from .data_types import iterable_shape
            element = iterable_shape(data_shape(registry, call.args[0], names, namespace, local_types))
            if element and element['type'] == 'number':
                return EffectIR('value', expression=expr, may_read=expr.reads, reason='native-numeric-reduction')
        return EffectIR('unknown', expression=expr, may_read=(SymbolRef.unknown(),),
                        may_write=(SymbolRef.unknown(),), precision='unknown', reason='unproven-comparison-operation')
    if any(candidate is value for value in (builtins.str, builtins.int, builtins.float, builtins.bool,
                                            builtins.abs, builtins.round, builtins.pow, getattr(builtins, 'unicode', None))) and candidate is not None:
        types_at_call = [data_type(registry, value, names, namespace, local_types) for value in call.args]
        if not call.keywords and all(value in SCALARS for value in types_at_call):
            return EffectIR('value', expression=expr, may_read=expr.reads, reason='native-scalar-operation')
        # Conversions can invoke user __int__, __str__, __bool__ or __abs__.
        return EffectIR('unknown', expression=expr, may_read=(SymbolRef.unknown(),),
                        may_write=(SymbolRef.unknown(),), precision='unknown', reason='unproven-data-operation')
    if candidate is builtins.callable and len(call.args) == 1 and not call.keywords:
        return EffectIR('value', expression=expr, may_read=expr.reads, reason='native-callability-query')
    if candidate is builtins.type and len(call.args) == 1 and not call.keywords:
        return EffectIR('value', expression=expr, may_read=expr.reads, reason='native-type-query')
    if candidate is builtins.isinstance and len(call.args) == 2 and not call.keywords:
        if any(isinstance(item, ast.Name) and item.id in lookup_names for item in ast.walk(call.args[1])):
            return None
        kind = registry.value(call.args[1], namespace)
        # Dynamic objects may implement __class__, and custom metaclasses may
        # implement __instancecheck__. Known plain instances use native lookup.
        classes = kind if type(kind) is tuple else (kind,)
        shape = data_shape(registry, call.args[0], names, namespace, local_types)
        instance = plain_instance_class(registry, shape.get('value') if shape and shape['type'] == 'optional' else shape)
        bounded_value = (shape and shape['type'] in SCALARS | frozenset(('container',))) or instance is not None
        # Exact type metaclasses use the native instance check. Custom
        # __instancecheck__ and class-query descriptors remain unproven.
        if bounded_value and classes and all(type(item) is type for item in classes):
            return EffectIR('value', expression=expr, may_read=expr.reads,
                            reason='native-instance-type-check' if instance is not None else 'native-scalar-type-check')
    if candidate is builtins.len and len(call.args) == 1 and not call.keywords:
        value = registry.value(call.args[0], namespace) if not any(
            isinstance(item, ast.Name) and item.id in lookup_names for item in ast.walk(call.args[0])) else None
        length = static_attribute(type(value), '__len__', None)
        native_length = plain_container(value) and any(length is static_attribute(kind, '__len__', None) for kind in (list, tuple, dict, set))
        if native_length or data_type(registry, call.args[0], names, namespace, local_types) in ('string', 'container', 'range'):
            return EffectIR('value', expression=expr, may_read=expr.reads, reason='native-data-length')
        return EffectIR('unknown', expression=expr, may_read=(SymbolRef.unknown(),),
                        may_write=(SymbolRef.unknown(),), precision='unknown', reason='unproven-data-operation')
    if any(candidate is value for value in (builtins.range, getattr(builtins, 'xrange', None))) and candidate is not None:
        if call.args and not call.keywords and all(data_type(registry, value, names, namespace, local_types) == 'number' for value in call.args):
            return EffectIR('value', expression=expr, may_read=expr.reads, reason='native-numeric-range')
        return EffectIR('unknown', expression=expr, may_read=(SymbolRef.unknown(),),
                        may_write=(SymbolRef.unknown(),), precision='unknown', reason='unproven-data-operation')
    if (candidate is builtins.getattr or candidate is builtins.hasattr) and len(call.args) >= 2:
        shadowed_base = any(isinstance(item, ast.Name) and item.id in lookup_names for item in ast.walk(call.args[0]))
        base = None if shadowed_base else registry.value(call.args[0], namespace)
        kind = type(base)
        is_namespace = kind is types.ModuleType and '__getattr__' not in vars(base)
        is_namespace = is_namespace or (kind.__module__ == 'renpy.python' and kind.__name__ == 'StoreModule'
            and native_function(static_attribute(kind, '__init__', None), '__init__', ('renpy.python',)))
        persistent = kind.__module__ == 'renpy.persistent' and kind.__name__ == 'Persistent'
        attribute, known = registry.constant_argument(call.args[1], names, namespace)
        if (known and isinstance(attribute, str) and kind.__module__ == 'renpy.defaultstore' and
                kind.__name__ == '_Config' and static_attribute(kind, '__getattribute__', None) is object.__getattribute__ and
                native_function(static_attribute(kind, '__getattr__', None), '__getattr__', ('renpy.defaultstore',))):
            return EffectIR('value', expression=expr, may_read=tuple(expr.reads) + (
                SymbolRef('attribute', base=SymbolRef.store('config'), member=attribute),),
                precision='conservative', reason='native-config-read')
        descriptor = static_attribute(base, attribute, None) if known and isinstance(attribute, str) else None
        if (is_namespace or persistent) and not isinstance(descriptor, property):
            if known and isinstance(attribute, str):
                target = SymbolRef.persistent(attribute) if persistent else SymbolRef.store(attribute)
            else:
                target = SymbolRef.unknown()
            return EffectIR('value', expression=expr, may_read=tuple(expr.reads) + (target,),
                            precision='conservative', reason='native-namespace-read')
    if len(call.args) == 3 and not call.keywords and (candidate is object.__setattr__ or
            any(native_function(candidate, name, ('renpy.python', 'renpy.revertable'))
                for name in ('__setattr__', 'do_mutation'))):
        receiver = data_shape(registry, call.args[0], names, namespace, local_types)
        receiver = receiver['value'] if receiver and receiver['type'] == 'optional' else receiver
        cls = registry.class_types.get(receiver['type']) if receiver and receiver['type'].startswith('class:') else None
        # Older games bind object.__setattr__ to a local alias. Ren'Py's
        # object may be its rollback class, whose setter also records a snapshot.
        direct_setter = candidate is object.__setattr__ or (cls is not None and native_object_setter(cls, candidate))
    else:
        direct_setter = False
    if ((candidate is builtins.setattr or direct_setter) and len(call.args) == 3 or candidate is builtins.delattr and len(call.args) == 2) and not call.keywords:
        from .data_types import data_shape
        shadowed_base = any(isinstance(item, ast.Name) and item.id in lookup_names for item in ast.walk(call.args[0]))
        base = None if shadowed_base else registry.value(call.args[0], namespace)
        kind = type(base)
        plain_module = kind is types.ModuleType
        store_module = kind.__module__ == 'renpy.python' and kind.__name__ == 'StoreModule' and native_function(
            static_attribute(kind, '__init__', None), '__init__', ('renpy.python',))
        persistent = kind.__module__ == 'renpy.persistent' and kind.__name__ == 'Persistent'
        shape = data_shape(registry, call.args[1], names, namespace, local_types)
        member, known = constant_value(source(call.args[1]))
        attributes = (member,) if known and isinstance(member, string_types) else shape.get('values', ()) if shape and shape['type'] == 'string' else ()
        receiver = data_shape(registry, call.args[0], names, namespace, local_types)
        receiver = receiver['value'] if receiver and receiver['type'] == 'optional' else receiver
        cls = registry.class_types.get(receiver['type']) if receiver and receiver['type'].startswith('class:') else None
        if (candidate is builtins.setattr and cls and native_object_setter(cls) or direct_setter and cls) and attributes and all(
                member not in ('__dict__', '__class__') and static_attribute(type(static_attribute(cls, member, None)),
                '__set__', None) is None for member in attributes):
            from .python_semantics import _target_symbol
            base_symbol = _target_symbol(call.args[0], names, owner)
            targets = tuple(SymbolRef('attribute', base=base_symbol, member=member, precision='conservative') for member in attributes)
            return EffectIR('mutate', operator='setattr', expression=expr, may_read=expr.reads,
                            may_write=targets, precision='conservative', reason='native-object-write')
        if not direct_setter and (plain_module or store_module or persistent) and attributes and all(
                member not in ('__dict__', '__class__') and static_attribute(type(static_attribute(base, member, None)),
                '__set__' if candidate is builtins.setattr else '__delete__', None) is None for member in attributes):
            targets = tuple(SymbolRef.persistent(member) if persistent else SymbolRef.store(member)
                            if base is registry.renpy.store or store_module else SymbolRef('module', owner=base.__name__, name=member)
                            for member in attributes)
            return EffectIR('mutate', operator='setattr' if candidate is builtins.setattr else 'delete',
                            expression=expr, may_read=expr.reads, may_write=targets,
                            precision='conservative', reason='native-namespace-write')
    if candidate is builtins.globals and not call.args and not call.keywords:
        return EffectIR('value', expression=expr,
                        precision='conservative', reason='native-namespace-read')
    if native_function(candidate, 'print', ('renpy.minstore',)) or candidate is getattr(builtins, 'print', None) and all(constant_value(source(value))[1] for value in call.args) and not call.keywords:
        return EffectIR('presentation', expression=expr, reason='native-log-output')
    if any(candidate is value for value in (builtins.list, builtins.tuple, builtins.set, builtins.dict, builtins.any, builtins.all)):
        if (candidate is builtins.any or candidate is builtins.all) and len(call.args) == 1 and not call.keywords:
            from .data_types import data_shape, iterable_shape
            shape = data_shape(registry, call.args[0], names, namespace, local_types)
            element = iterable_shape(shape)
            if shape and (shape.get('empty') or element and element['type'] in SCALARS):
                return EffectIR('value', expression=expr, may_read=expr.reads, reason='native-scalar-reduction')
        if (candidate is builtins.list or candidate is builtins.tuple) and not call.keywords and all(
                data_type(registry, value, names, namespace, local_types) in ('container', 'string', 'range') for value in call.args):
            return EffectIR('value', expression=expr, may_read=expr.reads, reason='native-plain-container-operation')
        values = [None if any(isinstance(item, ast.Name) and item.id in lookup_names for item in ast.walk(value))
                  else registry.value(value, namespace) for value in call.args]
        data = all(plain_container(value) for value in values)
        if candidate is builtins.any or candidate is builtins.all:
            data = data and all(all(plain_scalar(item) for item in value) for value in values)
        if data and not call.keywords:
            return EffectIR('value', expression=expr, may_read=expr.reads, reason='native-plain-container-operation')
    if type(candidate) is type and candidate.__module__ == 'renpy.revertable' and candidate.__name__ in ('RevertableList', 'RevertableDict', 'RevertableSet'):
        if all(data_type(registry, value, names, namespace, local_types) in ('container', 'string', 'range') for value in call.args) and not call.keywords:
            return EffectIR('value', expression=expr, may_read=expr.reads, reason='native-container-constructor')
    if name in ('random', 'randint', 'randrange', 'choice', 'uniform', 'getrandbits') and native_function(candidate, name, ('random', 'renpy.revertable', 'renpy.python')) and not native_function(candidate, 'uniform', ('random',)):
        return EffectIR('value', expression=expr, may_read=expr.reads, precision='conservative', reason='native-random-value')
    if name in ('py_eval', 'py_compile') and native_function(candidate, name, ('renpy.python',)):
        if name == 'py_compile':
            return EffectIR('value', expression=expr, may_read=expr.reads, reason='native-python-compiler')
        if len(call.args) == 1 and not call.keywords:
            from .data_types import finite_strings
            from .python_semantics import analyze_ir
            texts = finite_strings(registry, call.args[0], names, namespace, local_types)
            if texts and len(texts) <= 64:
                results = [analyze_ir(text, call_resolver=registry.resolve_call) for text in texts]
                effects = [effect for result in results for effect in result['effects']]
                if all(result['precision'] != 'unknown' for result in results):
                    writes = tuple(symbol for effect in effects for symbol in effect.may_write)
                    return EffectIR('engine_control' if writes else 'value', expression=expr,
                        may_read=tuple(expr.reads) + tuple(symbol for result in results for symbol in result['reads']) +
                                 tuple(symbol for effect in effects for symbol in effect.may_read),
                        may_write=writes, precision='conservative', reason='bounded-python-expression')
        return EffectIR('unknown', expression=expr, may_read=expr.reads,
                        may_write=(SymbolRef.unknown(),), precision='unknown', reason='native-dynamic-python')
    if native_function(candidate, 'Preference', (), '00preferences.rpy'):
        return EffectIR('presentation_constructor', expression=expr, reason='native-interface-constructor')
    if name in ('revertable_range', 'revertable_list', 'revertable_dict', 'revertable_set') and native_function(candidate, name, ('renpy.revertable', 'renpy.python')):
        return EffectIR('value', expression=expr, may_read=expr.reads, reason='native-container-constructor')
    if native_function(candidate, 'jump', ('renpy.exports', 'renpy.exports.statementexports')):
        return EffectIR('engine_control', operator='jump', expression=expr,
                        may_read=expr.reads, reason='native-jump')
    groups = {
        'show': ('renpy.exports', 'renpy.exports.displayexports'),
        'hide': ('renpy.exports', 'renpy.exports.displayexports'),
        'scene': ('renpy.exports', 'renpy.exports.displayexports'),
        'show_layer_at': ('renpy.exports', 'renpy.exports.displayexports'),
        'play': ('renpy.exports', 'renpy.exports.mediaexports'),
        'pause': ('renpy.exports', 'renpy.exports.statementexports'),
        'with_statement': ('renpy.exports', 'renpy.exports.statementexports'),
        'transition': ('renpy.exports', 'renpy.exports.displayexports'),
        'restart_interaction': ('renpy.exports', 'renpy.exports.displayexports'),
        'stop_skipping': ('renpy.exports', 'renpy.exports.skipexports'),
        'clear_keymap_cache': ('renpy.display.behavior',),
        'register_channel': ('renpy.audio.audio',),
        'loadable': ('renpy.exports', 'renpy.exports.loaderexports', 'renpy.loader'),
        'input': ('renpy.exports', 'renpy.exports.inputexports'),
        'say': ('renpy.exports', 'renpy.exports.sayexports'),
        'end_replay': ('renpy.exports', 'renpy.exports.contextexports'),
        'full_restart': ('renpy.exports', 'renpy.exports.restartexports'),
        'quit': ('renpy.exports', 'renpy.exports.restartexports'),
        'call_in_new_context': ('renpy.exports', 'renpy.exports.contextexports', 'renpy.game'),
        'invoke_in_new_context': ('renpy.exports', 'renpy.exports.contextexports', 'renpy.game'),
        'display_menu': ('renpy.exports', 'renpy.exports.menuexports'),
        'choice_for_skipping': ('renpy.exports', 'renpy.exports.menuexports'),
        'interact': ('renpy.ui',),
        'notify': ('renpy.exports', 'renpy.exports.actionexports'),
        'call_screen': ('renpy.exports', 'renpy.exports.statementexports'),
        'pop_call': ('renpy.exports', 'renpy.exports.statementexports', 'renpy.exports.contextexports'),
        'movie_cutscene': ('renpy.exports', 'renpy.exports.mediaexports'),
        'save_persistent': ('renpy.exports', 'renpy.exports.persistentexports'),
        'get_mouse_pos': ('renpy.exports', 'renpy.exports.displayexports'),
        'set_mouse_pos': ('renpy.exports', 'renpy.exports.displayexports'),
        'block_rollback': ('renpy.exports', 'renpy.exports.rollbackexports'),
        'fix_rollback': ('renpy.exports', 'renpy.exports.rollbackexports'),
        'suspend_rollback': ('renpy.exports', 'renpy.exports.rollbackexports'),
        'retain_after_load': ('renpy.exports', 'renpy.exports.rollbackexports'),
        'not_infinite_loop': ('renpy.execution',),
    }
    if name in groups and native_function(candidate, name, groups[name]):
        hooks = {'scene': ('scene_callbacks', 'missing_scene'),
                 'show': ('missing_show', 'missing_hide'), 'hide': ('missing_hide',)}
        if any(vars(registry.renpy.config).get(key) and not native_developer_display_hook(
                vars(registry.renpy.config)[key], key) for key in hooks.get(name, ())):
            return EffectIR('unknown', expression=expr, may_read=expr.reads,
                            may_write=(SymbolRef.unknown(),), precision='unknown', reason='unresolved-display-hook')
        if name in ('call_in_new_context', 'invoke_in_new_context', 'display_menu', 'interact'):
            return EffectIR('unknown', expression=expr, may_read=expr.reads,
                            may_write=(SymbolRef.unknown(),), precision='unknown',
                            reason='native-menu' if name == 'display_menu' else 'native-interaction' if name == 'interact' else 'native-new-context')
        if name == 'pop_call':
            # Restoring dynamic variables changes the active call frame. Keep
            # that control boundary instead of exposing the engine's internal
            # store-dictionary writes as replacements of its API namespace.
            return EffectIR('unknown', expression=expr, may_read=expr.reads,
                            may_write=(SymbolRef.unknown(),), precision='unknown',
                            reason='native-call-stack-pop')
        if name in ('full_restart', 'quit'):
            # FullRestartException abandons the current script and call stack.
            # It cannot write state and then return into this story context.
            return EffectIR('engine_control', operator='terminate', expression=expr,
                            may_read=expr.reads, reason='native-' + name.replace('_', '-'))
        if name == 'call_screen':
            target = call.args[0] if call.args else next((kw.value for kw in call.keywords if kw.arg == '_screen_name'), None)
            target_name, target_ok = literal(target) if target is not None else (None, False)
            if not target_ok or not isinstance(target_name, string_types):
                return None
            from .screen_semantics import screen_call_bindings
            record = registry.screens.get(target_name)
            if record is None:
                return None
            invocation = SimpleNamespace(line='call screen ' + target_name, parsed=((), {'name': target_name, 'arguments': SimpleNamespace(arguments=
                [(None, source(value)) for value in call.args[1:]] + [(keyword.arg, source(keyword.value)) for keyword in call.keywords
                                                                     if keyword.arg != '_screen_name'])}))
            bindings, error = screen_call_bindings(invocation, record)
            if error:
                return None
            effects, unknown = registry.screen_effects(target_name, bindings=bindings,
                caller_scope=(tuple(names), owner), argument_types=local_types)
            if unknown or any(effect.kind == 'unknown' or effect.precision == 'unknown' for effect in effects):
                return None
            return EffectIR('screen_control', expression=expr,
                may_read=tuple(expr.reads) + tuple(symbol for effect in effects for symbol in effect.may_read),
                may_write=tuple(symbol for effect in effects for symbol in effect.may_write),
                precision='conservative', reason='native-call-screen')
        if name == 'notify':
            callback = vars(registry.renpy.config).get('notify')
            if native_function(callback, 'display_notify', ('renpy.exports', 'renpy.exports.actionexports')):
                effects, unknown = registry.screen_effects('notify')
                hide_effects, hide_unknown = registry.screen_effects('notify', 'hide')
                effects += hide_effects; unknown += hide_unknown
                if not effects and not unknown:
                    return EffectIR('presentation', expression=expr, reason='native-notification')
            elif type(callback) is types.FunctionType:
                key = '__renpylens_notify_callback'
                facts = dict(local_types or {})
                while key in names or key in facts:
                    key += '_'
                facts[key] = {'type': registry.callable_type(callback)}
                bound = ast.Call(func=ast.Name(id=key, ctx=ast.Load()),
                                 args=call.args, keywords=call.keywords)
                effect = registry.resolve_call(bound, tuple(names) + (key,), owner, namespace, facts)
                if effect is not None:
                    effect.expression = expr
                    return effect
            return None
        kind = ('value' if name in ('loadable', 'get_mouse_pos') else 'text_display' if name in ('say', 'input')
                else 'engine_control' if name in ('end_replay', 'block_rollback', 'fix_rollback', 'suspend_rollback', 'retain_after_load', 'not_infinite_loop') else 'presentation')
        return EffectIR(kind, expression=expr, may_read=expr.reads,
                        reason='native-' + name.replace('_', '-'))
    if native_function(candidate, 'set_volume', ('renpy.preferences',)):
        return EffectIR('presentation', expression=expr, reason='native-audio-preference')
    if native_function(candidate, '_p', ('renpy.minstore',)):
        argument = call.args[0] if len(call.args) == 1 and not call.keywords else next(
            (kw.value for kw in call.keywords if kw.arg == 's'), None) if not call.args and len(call.keywords) == 1 else None
        if argument is not None and data_type(registry, argument, names, namespace, local_types) == 'string':
            return EffectIR('value', expression=expr, may_read=expr.reads, reason='native-paragraph-text')
        return EffectIR('unknown', expression=expr, may_read=(SymbolRef.unknown(),),
                        may_write=(SymbolRef.unknown(),), precision='unknown', reason='unproven-paragraph-text')
    if native_function(candidate, '_', ('renpy.minstore',)) or any(native_function(candidate, spelling, (), '00obsolete.rpy') for spelling in ('_', '__')) or native_function(candidate, 'translate_string', ('renpy.translation',)):
        return EffectIR('value', expression=expr, may_read=expr.reads, reason='native-translation')
    if name in ('get_playing', 'is_playing', 'get_pos', 'get_duration', 'get_delay', 'get_volume', 'get_pan', 'get_pause') and native_function(candidate, name, ('renpy.audio.music',)):
        return EffectIR('value', expression=expr, may_read=expr.reads, reason='native-audio-query')
    if module == 'renpy.display.behavior' and native_function(candidate, 'queue_event', (module,)):
        event = call.args[0] if call.args else next((kw.value for kw in call.keywords if kw.arg == 'name'), None)
        event_name, event_ok = literal(event) if event is not None else (None, False)
        if event_ok and isinstance(event_name, string_types) and event_name in ('dismiss', 'dismiss_hard_pause'):
            return EffectIR('presentation', expression=expr, reason='native-dismiss-event')
    if native_pure(registry, candidate):
        # Ren'Py's contract fixes the result for the same arguments outside
        # initialization. Argument evaluation is analyzed separately.
        return EffectIR('value', expression=expr, may_read=expr.reads,
                        precision='conservative', reason='native-pure-function')
    return None
