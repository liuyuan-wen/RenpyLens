"""Ordered engine extensions with caller-owned handles and authenticated events."""
import secrets
from dataclasses import asdict
from renpylens_sdk.contracts import ServiceError, CallIdentity, call_identity, call_cancelled, call_progress
from renpylens_sdk.services_generated import SERVICES
from native_engines import ENGINE_EXPERIMENTAL_CAPTURE, experimental_capture_enabled

EXPERIMENTAL_PROVIDER = 'renpylens.engine_adapters'


def activate(context, host):
    adapters = context.require('engines.adapter')
    engines, handles = {}, {}
    for provider in adapters.providers():
        for engine in adapters.call('list', {}, provider=provider):
            if engine == ENGINE_EXPERIMENTAL_CAPTURE:
                raise ServiceError('INVALID_ENGINE', 'This engine ID is reserved for local experiments')
            if engine in engines:
                raise ServiceError('DUPLICATE_ENGINE', 'Duplicate engine ID: ' + engine)
            engines[engine] = provider

    def invoke(provider, method, params):
        return adapters.call(method, params, provider=provider, cancel=call_cancelled.get(), on_progress=call_progress.get())

    def release(handle):
        _, provider, remote = handles.pop(handle)
        invoke(provider, 'process', {'handle':remote, 'operation':'close', 'values':{}})

    def revoke(payload):
        identity = CallIdentity(**payload)
        for handle, (owner, _, _) in list(handles.items()):
            if owner == identity: release(handle)
    context.subscribe('kernel.scope_stopped', revoke)

    def packet(payload):
        publisher = call_identity.get()
        for handle, (_, provider, remote) in list(handles.items()):
            if publisher.plugin_id == provider and payload['handle'] == remote:
                context.emit('engines.packet', {'handle':handle,'packet':payload['packet']})
                break
    context.subscribe('engines.adapter.packet', packet)

    def dispatch(method, params):
        if method == 'list': return list(engines)
        if method == 'process':
            handle = params['handle']
            entry = handles.get(handle)
            if entry is None: raise ServiceError('RESOURCE_EXPIRED', 'Engine handle has expired')
            owner, provider, remote = entry
            if owner != call_identity.get(): raise ServiceError('RESOURCE_OWNER', 'Engine handle belongs to another caller')
            if params['operation'] == 'close':
                release(handle)
                return None
            return invoke(provider, method, {**params,'handle':remote})
        if method == 'detect':
            # Each extension preserves its own detection order; bundled engines
            # remain first, followed by discovered extension IDs.
            experimental = None
            for provider in adapters.providers():
                game = invoke(provider, method, params)
                if game:
                    engine = game['engine']
                    declared = (EXPERIMENTAL_PROVIDER if engine == ENGINE_EXPERIMENTAL_CAPTURE else engines.get(engine))
                    if declared != provider:
                        raise ServiceError('INVALID_ENGINE', 'Detector returned an undeclared engine')
                    descriptor = invoke(provider, 'describe', {'engine':engine})
                    game = {**game, 'engine_name':descriptor['label']}
                    if game['engine'] != ENGINE_EXPERIMENTAL_CAPTURE:
                        return game
                    experimental = game
            return experimental
        engine = params.get('engine') or params['target']['engine']
        provider = engines.get(engine)
        if (engine == ENGINE_EXPERIMENTAL_CAPTURE and experimental_capture_enabled()
                and EXPERIMENTAL_PROVIDER in adapters.providers()):
            provider = EXPERIMENTAL_PROVIDER
        if provider is None: raise ServiceError('UNKNOWN_ENGINE', 'Unknown engine: '+engine)
        result = invoke(provider, method, params)
        if method in ('bridge.create','attach') and result:
            handle = secrets.token_urlsafe(24)
            handles[handle] = (call_identity.get(), provider, result['handle'])
            return {'handle':handle}
        return result

    context.provide('engines', {method:(lambda p, method=method:dispatch(method,p))
                                for method in SERVICES['engines']['methods']})
    def close():
        for handle in list(handles): release(handle)
    return close
