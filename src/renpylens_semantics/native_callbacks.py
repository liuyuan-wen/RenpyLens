"""Native callback factories and their deferred game effects, without execution."""
import ast
import functools
import types

from .expressions import source, parse_expression_ir
from .model import EffectIR, SymbolRef
from .runtime_compat import literal_node, static_attribute, string_types


def native_partial_type(cls):
    if cls is functools.partial:
        return True
    from .engine_contracts import native_function
    return (type(cls) is type and issubclass(cls, functools.partial) and
            cls.__module__ == 'renpy.curry' and cls.__name__ == 'Partial' and
            native_function(static_attribute(cls, '__repr__', None), '__repr__', ('renpy.curry',)) and
            all(static_attribute(cls, name, None) is static_attribute(functools.partial, name, None)
                for name in ('__new__', '__init__', '__call__')))


def curry_factory(registry, node, namespace=None, names=()):
    from .engine_contracts import native_function
    return (isinstance(node, ast.Call) and len(node.args) == 1 and not node.keywords and
            not any(isinstance(item, ast.Name) and item.id in names for item in ast.walk(node.func)) and
            getattr(node, 'starargs', None) is None and getattr(node, 'kwargs', None) is None and
            native_function(registry.value(node.func, namespace), 'curry', ('renpy.curry',)))


def callback_effect(registry, node, argument_shapes, names=(), owner='', namespace=None, local_types=None):
    """Bind engine-provided arguments and any native partial's captured arguments."""
    arguments, keywords = [], []
    if isinstance(node, ast.Call) and curry_factory(registry, node.func, namespace, names):
        from .call_arguments import expand_call
        node = expand_call(registry, node, names, namespace, local_types)
        if node is None:
            return None
        arguments, keywords = list(node.args), list(node.keywords)
        node = node.func.args[0]
    facts = dict(local_types or {})
    parameters = []
    for index, shape in enumerate(argument_shapes):
        name = '__renpylens_callback_%s' % index
        while name in names or name in facts:
            name += '_'
        facts[name] = shape
        parameters.append(ast.Name(id=name, ctx=ast.Load()))
    invocation = ast.Call(func=node, args=arguments + parameters, keywords=keywords)
    effect = registry.resolve_call(invocation, tuple(names) + tuple(item.id for item in parameters), owner, namespace, facts)
    if effect is None:
        return None
    # Engine-created display/history objects belong to engine state. A game
    # callback's other writes retain their original store/parameter targets.
    synthetic = set(item.id for item in parameters)
    def rebase(symbol):
        if symbol.kind == 'local' and symbol.name in synthetic:
            return SymbolRef('module', name='callback_state', owner='renpy')
        if symbol.base is not None:
            return SymbolRef(symbol.kind, base=rebase(symbol.base), member=symbol.member,
                             index=symbol.index, precision=symbol.precision)
        return symbol
    effect.may_read = tuple(rebase(item) for item in effect.may_read)
    effect.may_write = tuple(rebase(item) for item in effect.may_write)
    return effect


def native_callback_effect(registry, candidate, call, names, owner, namespace, local_types):
    from .engine_contracts import native_function
    expr = parse_expression_ir(source(call), names, owner)
    if native_function(candidate, 'run', ('renpy.display.behavior',)):
        from .static_values import constant_value
        keyword_actions = [keyword.value for keyword in call.keywords if keyword.arg == 'action']
        if len(keyword_actions) > 1 or call.args and keyword_actions or not call.args and not keyword_actions:
            return None
        action = call.args[0] if call.args else keyword_actions[0]
        keywords = [keyword for keyword in call.keywords if keyword.arg != 'action']
        reads, writes = list(expr.reads), []
        stopped = [False]

        def invoke(action):
            literal, known = constant_value(source(action))
            if known and literal is None:
                return True
            if isinstance(action, (ast.List, ast.Tuple)):
                return all(invoke(item) for item in action.elts if not stopped[0])
            # A native run can also receive an unknown list of actions. Its
            # iteration and individual callbacks need separate proofs.
            from .data_types import data_shape
            shape = data_shape(registry, action, names, namespace, local_types)
            if shape is None or shape['type'] in ('container', 'optional'):
                return False
            invocation = ast.Call(func=action, args=list(call.args[1:]), keywords=keywords)
            effect = registry.resolve_call(invocation, names, owner, namespace, local_types)
            if effect is None or effect.kind == 'unknown' or effect.precision == 'unknown':
                return False
            if registry.return_behavior(effect) == 'transfer':
                return False
            from .narrative_scope import overlaps
            # A preceding callback may replace data used by the next one or
            # mutate a captured instance through an alias. Do not reuse its
            # original type context after those writes.
            if any(symbol.kind not in ('store', 'local', 'module') for symbol in writes) or any(
                    overlaps(written.display(), read.display())
                    for written in writes for read in effect.may_read):
                return False
            reads.extend(effect.may_read)
            writes.extend(effect.may_write)
            summary = registry.summaries.get(effect.reason[9:], {}) if effect.reason.startswith('function:') else {}
            stopped[0] = effect.kind == 'engine_control' and effect.operator == 'terminate' or bool(summary.get('termination'))
            return True

        if invoke(action):
            return EffectIR('engine_control', operator='terminate' if stopped[0] else '', expression=expr,
                            may_read=tuple(reads), may_write=tuple(writes), precision='conservative',
                            reason='native-run-callback')
    if native_function(candidate, 'scene', ('renpy.exports', 'renpy.exports.displayexports')):
        from .function_effects import plain_container
        from .data_types import data_shape
        callbacks = vars(registry.renpy.config).get('scene_callbacks', ())
        missing = vars(registry.renpy.config).get('missing_scene')
        if (not plain_container(callbacks) or len(call.args) > 1 or
                any(keyword.arg != 'layer' for keyword in call.keywords) or
                call.args and call.keywords):
            return None
        layer = call.args[0] if call.args else next((keyword.value for keyword in call.keywords), literal_node('master'))
        shape = data_shape(registry, layer, names, namespace, local_types)
        if not shape or shape['type'] not in ('string', 'none'):
            return None
        if shape['type'] == 'none':
            shape = {'type': 'string', 'values': ['master']}
        reads, writes = list(expr.reads), []
        for function in ([missing] if missing is not None and missing is not False else []) + list(callbacks):
            if type(function) is not types.FunctionType:
                return None
            key = '__renpylens_scene_callback'
            tag = registry.callable_type(function)
            effect = callback_effect(registry, ast.Name(id=key, ctx=ast.Load()), [shape],
                tuple(names) + (key,), owner, namespace, dict(local_types or {}, **{key: {'type': tag}}))
            if effect is None or effect.precision == 'unknown' or registry.return_behavior(effect) == 'transfer':
                return None
            if effect.reason.startswith('function:') and registry.summaries[effect.reason[9:]].get('termination'):
                return None
            reads.extend(effect.may_read)
            writes.extend(effect.may_write)
        return EffectIR('engine_control' if writes else 'presentation', expression=expr,
                        may_read=tuple(reads), may_write=tuple(writes), precision='conservative', reason='native-scene-callbacks')
    if native_partial_type(type(candidate)):
        function = functools.partial.func.__get__(candidate, type(candidate))
        if native_partial_type(function):
            # The store's curried constructors first build a partial; their
            # wrapped function runs only when that returned partial is called.
            return EffectIR('value', expression=expr, reason='native-partial-constructor')
    if native_function(candidate, 'curry', ('renpy.curry',)) and len(call.args) == 1 and not call.keywords:
        function = registry.value(call.args[0], namespace)
        if type(function) is types.FunctionType:
            return EffectIR('value', expression=expr, reason='native-callback-factory')
    if curry_factory(registry, call.func, namespace, names):
        return EffectIR('value', expression=expr, reason='native-partial-constructor')
    if native_function(candidate, 'context', ('renpy.game',)) and not call.args and not call.keywords:
        return EffectIR('value', expression=expr, reason='native-context-reference')
    if native_function(candidate, 'show_screen', ('renpy.display.screen',)):
        import inspect
        from .static_values import constant_value
        from .screen_semantics import screen_use_invocation, screen_call_bindings
        if any(isinstance(value, getattr(ast, 'Starred', ())) for value in call.args) or any(
                keyword.arg is None for keyword in call.keywords):
            return None
        try:
            bound = inspect.getcallargs(candidate, *call.args, **dict((keyword.arg, keyword.value) for keyword in call.keywords))
        except TypeError:
            return None
        target_node = bound.get('_screen_name')
        if target_node is None:
            return None
        target, known = constant_value(source(target_node))
        record = registry.screens.get(target) if known and isinstance(target, string_types) else None
        if record is None:
            return None
        overrides = next((keyword.value for keyword in call.keywords if keyword.arg == '_widget_properties'), None)
        if overrides is not None and constant_value(source(overrides)) != ({}, True):
            return None
        spec = inspect.getfullargspec(candidate) if hasattr(inspect, 'getfullargspec') else inspect.getargspec(candidate)
        kwargs_name = getattr(spec, 'varkw', getattr(spec, 'keywords', None))
        entries = [(None, source(value)) for value in bound.get(spec.varargs, ())]
        entries += [(key, source(value)) for key, value in bound.get(kwargs_name, {}).items() if not key.startswith('_')]
        invocation = screen_use_invocation({'name': target, 'arguments': entries}, {})
        bindings, error = screen_call_bindings(invocation, record)
        if error:
            return None
        effects, unknown = registry.screen_effects(target, 'display', bindings=bindings, caller_scope=(tuple(names), owner), argument_types=local_types)
        if unknown or any(effect.kind == 'unknown' or effect.kind == 'function_call' and effect.precision == 'unknown' or
                          effect.reason in ('screen-jump', 'screen-call', 'screen-start', 'screen-return', 'screen-end', 'screen-rollback')
                          for effect in effects):
            return None
        return EffectIR('screen_control', expression=expr,
                        may_read=tuple(expr.reads) + tuple(symbol for effect in effects for symbol in effect.may_read),
                        may_write=tuple(symbol for effect in effects for symbol in effect.may_write +
                                        ((effect.target,) if effect.target else ())),
                        precision='conservative', reason='native-show-screen')
    if native_function(candidate, 'hide_screen', ('renpy.display.screen',)) and len(call.args) == 1:
        from .static_values import constant_value
        target, known = constant_value(source(call.args[0]))
        if not known or not isinstance(target, string_types) or any(
                keyword.arg not in ('layer', 'immediately') for keyword in call.keywords):
            return None
        immediate = next((constant_value(source(keyword.value)) for keyword in call.keywords
                          if keyword.arg == 'immediately'), (False, True))
        if immediate == (True, True):
            return EffectIR('presentation', expression=expr, reason='native-hide-screen')
        effects, unknown = registry.hide_screen_effects(target)
        if unknown or any(effect.kind == 'unknown' or effect.kind == 'function_call' and effect.precision == 'unknown' or
                          effect.reason in ('screen-jump', 'screen-call', 'screen-start', 'screen-return', 'screen-end', 'screen-rollback')
                          for effect in effects):
            return None
        return EffectIR('screen_control', expression=expr,
                        may_read=tuple(expr.reads) + tuple(symbol for effect in effects for symbol in effect.may_read),
                        may_write=tuple(symbol for effect in effects for symbol in effect.may_write +
                                        ((effect.target,) if effect.target else ())),
                        precision='conservative', reason='native-hide-screen')
    # context().scene_lists is created by the native Context constructor. Do
    # not infer a general contract from a game method named set_layer_at_list.
    function = call.func
    action_call = function if isinstance(function, ast.Call) else call
    if (action_call is call and isinstance(call.func, ast.Name) and call.func.id not in names and
            registry.native_action(call.func.id)):
        return EffectIR('presentation_constructor', expression=expr, reason='native-screen-action-constructor')
    if isinstance(action_call.func, ast.Name) and action_call.func.id not in names and action_call.func.id in ('Show', 'Hide') and registry.native_action(action_call.func.id):
        if action_call is call:
            return EffectIR('presentation_constructor', expression=expr, reason='native-screen-action-constructor')
        from .screen_semantics import screen_action_invocation, screen_call_bindings
        invocation = screen_action_invocation(action_call)
        if invocation is None:
            return None
        screen_name = invocation.parsed[1]['name']
        from .static_values import constant_value
        event = 'display' if action_call.func.id == 'Show' else 'hide'
        record = registry.screens.get(screen_name)
        if record is None and event == 'display':
            return None
        bindings, error = screen_call_bindings(invocation, record) if event == 'display' else ({}, '')
        if error:
            return None
        immediate = invocation.parsed[1]['native_keywords'].get('immediately', 'False')
        if event == 'hide' and constant_value(immediate) == (True, True):
            return EffectIR('presentation', expression=expr, reason='native-immediate-hide-screen')
        effects, unknown = (registry.hide_screen_effects(screen_name, bindings, (tuple(names), owner), local_types)
                            if event == 'hide' else registry.screen_effects(screen_name, event, bindings, (tuple(names), owner), local_types))
        if unknown or any(effect.kind == 'unknown' or effect.kind == 'function_call' and effect.precision == 'unknown' or
                          effect.reason in ('screen-jump', 'screen-call', 'screen-start', 'screen-return', 'screen-end', 'screen-rollback')
                          for effect in effects):
            return None
        return EffectIR('screen_control', expression=expr,
                        may_read=tuple(expr.reads) + tuple(symbol for effect in effects for symbol in effect.may_read),
                        may_write=tuple(symbol for effect in effects for symbol in effect.may_write +
                                        ((effect.target,) if effect.target else ())),
                        precision='conservative', reason='native-' + event + '-screen')
    if isinstance(function, ast.Attribute) and function.attr == 'set_layer_at_list':
        receiver = function.value
        if isinstance(receiver, ast.Attribute) and receiver.attr == 'scene_lists' and isinstance(receiver.value, ast.Call):
            context = receiver.value
            cls = registry.value(ast.parse('renpy.display.core.SceneLists', mode='eval').body, namespace)
            method = static_attribute(cls, 'set_layer_at_list', None)
            if not context.args and not context.keywords and native_function(
                    registry.value(context.func, namespace), 'context', ('renpy.game',)) and native_function(
                    method, 'set_layer_at_list', ('renpy.display.core',)):
                return EffectIR('presentation', expression=expr, may_read=expr.reads, reason='native-layer-transform')
    if native_function(candidate, 'add_history', ('renpy.character',)):
        callbacks = vars(registry.renpy.config).get('history_callbacks', ())
        from .function_effects import plain_container
        if not plain_container(callbacks):
            return None
        reads, writes = list(expr.reads), [SymbolRef.store('_history_list')]
        for callback in callbacks:
            if native_function(callback, '_voice_history_callback', (), '00voice.rpy'):
                namespace_ = getattr(callback, '__globals__', getattr(callback, 'func_globals', {}))
                from .function_effects import plain_scalar
                if native_function(namespace_.get('_get_voice_info'), '_get_voice_info', (), '00voice.rpy') and plain_scalar(
                        vars(registry.renpy.config).get('auto_voice')):
                    continue
            if type(callback) is not types.FunctionType:
                return None
            name = '__renpylens_history_callback'
            tag = registry.callable_type(callback)
            effect = callback_effect(registry, ast.Name(id=name, ctx=ast.Load()), [{'type': 'engine-history'}],
                                     tuple(names) + (name,), owner, namespace, dict(local_types or {}, **{name: {'type': tag}}))
            if effect is None or effect.precision == 'unknown':
                return None
            reads.extend(effect.may_read); writes.extend(effect.may_write)
        return EffectIR('engine_control', expression=expr, may_read=tuple(reads), may_write=tuple(writes),
                        precision='conservative', reason='native-history-entry')
    return None
