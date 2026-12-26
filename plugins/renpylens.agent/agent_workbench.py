"""Private workbench adapter for the three declared Agent operations."""
from renpylens_sdk.contracts import ServiceError


def register_workbench(bridge, host):
    def provider():
        return host.components.get('workbench') if hasattr(host, 'components') else None

    def clear():
        workbench = provider()
        if workbench is not None:
            workbench.clear_agent_state()

    def invoke(operation, params):
        workbench = provider()
        if workbench is None:
            raise ServiceError('PROVIDER_UNAVAILABLE', '')
        with bridge.access.lock:
            auth_generation = (bridge.access.generation, bridge.access.control_generation)

        def recheck_control():
            bridge.check(auth_generation[0], control=True)
            if bridge.access.control_generation != auth_generation[1]:
                raise ServiceError('PERMISSION_DENIED', '')

        if operation == 'query':
            return workbench.agent_query(params, auth_generation=auth_generation)
        recheck_control()
        if operation == 'preview':
            return workbench.agent_preview(params, auth_generation=auth_generation)
        return workbench.agent_commit(params, auth_generation=auth_generation,
                                      recheck_control=recheck_control)

    releases = [bridge.register('workbench.' + op, lambda params, op=op: invoke(op, params))
                for op in ('query', 'preview', 'commit')]
    bridge.cleanups.append(clear)

    def release():
        for unregister in releases:
            unregister()
        if clear in bridge.cleanups:
            bridge.cleanups.remove(clear)

    return release
