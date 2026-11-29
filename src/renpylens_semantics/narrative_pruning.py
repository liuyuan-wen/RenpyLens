"""Shared classification of effects and program termination."""

from .static_values import constant_value


def presentation_effect(effect):
    kind = effect.get('kind') if isinstance(effect, dict) else effect.kind
    reason = effect.get('reason', '') if isinstance(effect, dict) else effect.reason
    writes = effect.get('may_write', ()) if isinstance(effect, dict) else effect.may_write
    return not writes and (kind in ('presentation', 'presentation_constructor') or reason == 'presentation-statement')


def program_termination(program, summaries):
    """Prove an unconditional engine exit before any possible Python return.

    Short-circuit calls keep their guards. Compound statements and exception
    handlers require their own flow model, so they do not establish this fact.
    """
    for operation in program.get('operations', ()):
        expressions = [operation.get('expression', {})] + [effect.get('expression', {})
            for effect in operation.get('effects', ())]
        direct_sources = {expression.get('source') for expression in expressions if expression}
        for effect in operation.get('call_effects', ()):
            # A call stored in a comprehension/generator or another expression
            # need not execute. Only prove the statement's direct invocation.
            if (effect.get('expression') or {}).get('source') not in direct_sources or effect.get('scopes'):
                continue
            guard = (effect.get('guard') or {}).get('source', 'True')
            value, known = constant_value(guard)
            if not known or not value:
                continue
            if effect['kind'] == 'engine_control' and effect.get('operator') == 'terminate':
                return effect['reason']
            if effect['kind'] == 'function_call' and effect.get('reason', '').startswith('function:'):
                summary = summaries.get(effect.get('reason', '')[9:], {})
                if summary.get('termination'):
                    return summary['termination']
        if operation['op'] not in ('expression', 'assign', 'delete', 'global', 'pass', 'define_function'):
            return None
    return None
