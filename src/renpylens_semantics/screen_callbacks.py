"""Describe finite callback paths, including native jumps, without calling Python."""
import ast

from .call_arguments import bind_call
from .expressions import source, parse_expression_ir
from .model import EffectIR, ScreenActionIR, PrecisionSet, SymbolRef, stable_digest
from .static_values import constant_value, substitute_source
from .runtime_compat import string_types


def callback_paths(action, registry, active=()):
    """None means the existing callback boundary must remain authoritative."""
    def invoked(effect, stack):
        guard = effect.guard.source if effect.guard else 'True'
        value, known = constant_value(guard)
        if known and not value:
            return [(None, 'True', [])]
        paths = expand(effect, stack)
        if known:
            return paths
        return [(end, '(%s) and (%s)' % (guard, when), effects) for end, when, effects in paths] + [(None, 'not (%s)' % guard, [])]

    def expand(effect, stack):
        if effect.reason == 'native-jump':
            call = ast.parse(effect.expression.source, mode='eval').body
            target = call.args[0] if call.args else next((kw.value for kw in call.keywords if kw.arg == 'label'), None)
            value, known = constant_value(source(target)) if target is not None else (None, False)
            if not known or not isinstance(value, string_types):
                raise ValueError('dynamic-callback-jump')
            terminal = ScreenActionIR(stable_digest({'callback': action.action_id, 'target': value}, 'A_'),
                'jump', target=value, precision=PrecisionSet(), provenance='native-callback-jump')
            return [(terminal, 'True', [])]
        if not effect.reason.startswith('function:'):
            if effect.precision == 'unknown' or effect.kind == 'unknown':
                raise ValueError('unknown-callback-effect')
            return [(None, 'True', [effect])]
        identifier = effect.reason[9:]
        summary = registry.summaries.get(identifier)
        if identifier in stack or len(stack) >= 8 or not summary or summary['precision'] == 'unknown':
            raise ValueError('unknown-callback')
        call = ast.parse(effect.expression.source, mode='eval').body
        syntax = ast.parse(summary['source']).body[0]
        bound = bind_call(call, syntax.args)
        if bound is None:
            raise ValueError('callback-binding')
        env = dict(summary.get('default_parameters', {}))
        env.update((name, source(value)) for name, value in bound.items())

        def normalized(raw, local):
            row = EffectIR.from_dict(raw)
            if row.expression:
                row.expression = parse_expression_ir(substitute_source(row.expression.source, local))
            if row.guard:
                row.guard = parse_expression_ir(substitute_source(row.guard.source, local))
            if row.target and row.target.kind == 'local':
                raise ValueError('callback-local-write')
            return row

        def walk(operations, states):
            for operation in operations:
                next_states = []
                for terminal, when, prior, local in states:
                    if terminal is not None:
                        next_states.append((terminal, when, prior, local)); continue
                    paths = [(None, when, prior)]
                    for raw in operation.get('call_effects', ()):
                        added = invoked(normalized(raw, local), stack + (identifier,))
                        paths = [(end or stop, '(%s) and (%s)' % (guard, test), before + effects)
                                 for end, guard, before in paths for stop, test, effects in ([(None, 'True', [])] if end else added)]
                    for end, guard, effects in paths:
                        if end is not None:
                            next_states.append((end, guard, effects, local)); continue
                        kind = operation['op']
                        if kind == 'if':
                            test = substitute_source(operation['condition']['source'], local)
                            for key, condition in [('body', test), ('else', 'not (%s)' % test)]:
                                next_states.extend(walk(operation[key], [(None, '(%s) and (%s)' % (guard, condition), effects, dict(local))]))
                        elif kind == 'assign':
                            local = dict(local)
                            for raw in operation['effects']:
                                target = SymbolRef.from_dict(raw['target'])
                                if target.kind == 'local':
                                    value = substitute_source(raw['expression']['source'], local)
                                    if raw['operator'] != 'set' or not constant_value(value)[1]:
                                        raise ValueError('dynamic-callback-local')
                                    local[target.name] = value
                                else:
                                    effects = effects + [normalized(raw, local)]
                            next_states.append((None, guard, effects, local))
                        elif kind == 'return':
                            value = substitute_source((operation.get('expression') or {}).get('source', 'None'), local)
                            if constant_value(value) != (None, True):
                                raise ValueError('callback-return-value')
                            next_states.append(('done', guard, effects, local))
                        elif kind in ('expression', 'global', 'pass'):
                            next_states.append((None, guard, effects, local))
                        else:
                            raise ValueError('unsupported-callback-operation')
                states = next_states
                if len(states) > 256:
                    raise ValueError('callback-path-limit')
            return states
        return [(None if end == 'done' else end, guard, effects)
                for end, guard, effects, _local in walk(summary['program']['operations'], [(None, 'True', [], env)])]

    try:
        paths = [(None, action.guard.source if action.guard else 'True', [])]
        for effect in action.effects:
            added = invoked(effect, active)
            paths = [(end or stop, '(%s) and (%s)' % (guard, test), before + effects)
                     for end, guard, before in paths for stop, test, effects in ([(None, 'True', [])] if end else added)]
        return paths if any(end is not None for end, _guard, _effects in paths) else None
    except (ValueError, SyntaxError, KeyError, TypeError):
        return None
