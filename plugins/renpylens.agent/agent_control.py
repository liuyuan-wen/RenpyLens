"""Private Agent controls; all game admission belongs to the session provider."""
from renpylens_sdk.contracts import ServiceError

_INTERACTION = {'BRIDGE_INSTALL_REQUIRED': 'bridge_install_required',
                'RESTART_REQUIRED': 'restart_required', 'UNSUPPORTED': 'unsupported'}


def register_control(bridge, host):
    """Register C2b tools. The caller owns the returned idempotent cleanup.

    C3 integration: invoke from Agent activation, declare settings and
    translation.presentation dependencies, and use agent_game_control's
    session_state().session_ref for both query and control session witnesses.
    This module exports no public service and never falls back to session RPC
    for starting or attaching games.
    """
    def provider():
        control = host.components.get('agent_game_control')
        if control is None:
            raise ServiceError('PROVIDER_UNAVAILABLE', '')
        return control

    def admission(control, params, generation):
        bridge.check(generation, control=True)
        if provider() is not control:
            raise ServiceError('PROVIDER_UNAVAILABLE', '')
        if control.session_state()['session_ref'] != params['expected_session']:
            raise ServiceError('STALE_SESSION', '')

    def game_operation(method, params):
        generation = bridge.access.generation
        control = provider()
        def check(): admission(control, params, generation)
        def continuing():
            bridge.check(generation, control=True)
            if provider() is not control or not control.available():
                raise ServiceError('PROVIDER_UNAVAILABLE', '')
        check.continuing = continuing
        check()
        try:
            result = getattr(control, method)(params, check)
        except ServiceError as error:
            if error.code not in _INTERACTION:
                raise
            bridge.check(generation, control=True)
            reason = str(error) if str(error) in ('bridge_install_required', 'bridge_update_required',
                                                 'restart_required', 'unsupported') else _INTERACTION[error.code]
            return dict(status='requires_interaction', reason=reason,
                        session_ref=control.session_state()['session_ref'])
        bridge.check(generation, control=True)
        # games.select has a narrower result contract.
        if method == 'select_existing':
            result = {key: result[key] for key in ('game_id', 'session_ref')}
        return dict(status='available', **result)

    def configure(params):
        if set(params) - {'expected_session', 'target_lang', 'display_mode'} or not (
                {'target_lang', 'display_mode'} & params.keys()):
            raise ServiceError('INVALID_ARGUMENT', '')
        generation = bridge.access.generation
        control = provider()
        applied, failed = {}, {}
        # Share the session command lock through its restricted adapter. This
        # prevents a queued language/mode change from crossing a selection.
        from builtin_plugins.game_session import _bridge_permission
        with control._commands:
            admission(control, params, generation)
            for field in ('target_lang', 'display_mode'):
                if field not in params:
                    continue
                admission(control, params, generation)
                token = _bridge_permission.set(False)
                try:
                    control.session._bridge_preflight('configure', False)
                    control.session._admit_bridge_operation(False)
                    runtime = host.registry.runtime
                    if field == 'target_lang':
                        revision = host.configuration.snapshot()['revision']
                        result = runtime.call('renpylens.agent', 'settings', 'settings.patch',
                            {'fields': {'target_lang': params[field]}, 'expected_revision': revision})
                        actual = result['values']['target_lang']
                    else:
                        # This adapter can execute guest deployment; preflight
                        # first and retain the no-write permission for callbacks.
                        control.session._bridge_preflight('configure', False)
                        control.session._admit_bridge_operation(False)
                        result = runtime.call('renpylens.agent', 'translation.presentation', 'set_mode',
                                              {'mode': params[field]})
                        actual = result['mode']
                        if result.get('error') or result.get('switching') or actual != params[field]:
                            failed[field] = 'requires_interaction'
                            continue
                    if actual == params[field]:
                        applied[field] = actual
                    else:
                        failed[field] = 'not_applied'
                except (ServiceError, ValueError) as error:
                    # A settings observer can fail after the revision commits.
                    # Report the committed value rather than claiming rollback.
                    committed = host.configuration.snapshot().get('values', {})
                    if field == 'target_lang' and committed.get(field) == params[field]:
                        applied[field] = committed[field]
                    else:
                        failed[field] = _INTERACTION.get(getattr(error, 'code', ''),
                                                         getattr(error, 'code', 'INVALID_ARGUMENT'))
                finally:
                    _bridge_permission.reset(token)
            bridge.check(generation, control=True)
            return dict(status='incomplete' if failed and applied else 'requires_interaction' if failed else 'available',
                        session_ref=control.session_state()['session_ref'], applied=applied, failed=failed)

    releases = []
    try:
        for tool, method in (('games.select', 'select_existing'), ('games.start', 'start_selected'),
                             ('games.attach', 'attach_selected')):
            releases.append(bridge.register(tool, lambda params, method=method: game_operation(method, params)))
        releases.append(bridge.register('session.configure', configure))
    except BaseException:
        for release in reversed(releases): release()
        raise
    def close():
        while releases:
            releases.pop()()
    return close
