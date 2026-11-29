"""Adapt either external launcher to the same activation/service contract."""
from __future__ import annotations

from functools import partial
from .runtime import PluginDefinition, _call_chain
from .process import PluginProcess
from renpylens_sdk.contracts import ServiceError, CallIdentity, call_cancelled, call_progress, call_identity
from renpylens_sdk.services_generated import SERVICES, CATALOG
from renpylens_sdk.rpc import request_cancelled, request_progress
from renpylens_sdk.contracts import CancellationSignal
import threading
import secrets
import contextvars
import queue


external_call_guard = contextvars.ContextVar('external_call_guard', default=None)


def requires_restart(manifest):
    return manifest.restart_required or any(SERVICES.get(name, contract).get('restart_required',False)
        for name,contract in manifest.services.get('provides',{}).items())


def external_definition(manifest, registry, config, *, data_barrier=False):
    spec = manifest.services
    provides = {name:SERVICES.get(name, contract) for name,contract in spec.get('provides', {}).items()}
    requires = tuple(spec.get('requires', {}))
    optional = tuple(dict.fromkeys([*spec.get('optional_requires',{}),
        *(name for name,info in CATALOG['services'].items() if info.get('implicit'))]))
    if data_barrier and any(name.startswith('store.') for name in requires) and not any(name.startswith('store.') for name in provides):
        requires = (*requires,'kernel.data_ready')
    from .contributions import external_contributions
    contributions = external_contributions(manifest)

    def activate(context):
        from .launchers import validate_runtime
        validate_runtime(manifest, config.get('version'))
        data_dir = registry.data_directory(manifest.id)
        data_dir.mkdir(parents=True, exist_ok=True)
        metadata = {'resource_dir': str(manifest.path), 'data_dir': str(data_dir),
                    'settings':manifest.values(config), 'timeout':config.get('api_timeout_seconds',120)}
        scope_token = secrets.token_urlsafe(32)
        metadata['scope_token'] = scope_token
        worker = None
        invocations = {}
        invocation_lock = threading.Lock()
        event_queue = queue.Queue(maxsize=1024)

        def handle(method, params):
            if method == 'log':
                from .diagnostics import diagnostics
                def log():
                    trusted = diagnostics.context_fields()
                    diagnostics.emit('plugins', params.get('event','plugin.message'),
                        **{key:value for key,value in params.get('details',{}).items()
                           if key not in {'plugin_id','process','message','level','body','locations','event','category','summary',*trusted}},
                        **trusted, plugin_id=manifest.id, message=str(params.get('message', '')),
                        level=params.get('level','INFO'), body=params.get('body', True), process='plugin',
                        locations=params.get('locations',[]))
                with invocation_lock:invocation=invocations.get(params.get('invocation'))
                if invocation:invocation[0].copy().run(log)
                else:log()
                return None
            with invocation_lock:
                invocation = invocations.get(params.get('invocation'))
            # Background work must explicitly use a generation capability. An
            # expired request never acquires this privilege as a fallback.
            if 'invocation' not in params and params.get('scope_token') == scope_token:
                background = contextvars.Context()
                background.run(call_identity.set, CallIdentity(context.id,context.scope.generation))
                invocation = (background, context.scope.cancelled, None, None)
            if invocation is None:
                raise ServiceError('REQUEST_EXPIRED', 'The plugin operation is no longer active')
            calling_context, cancelled, progress, feature_handler = invocation
            cancelled = CancellationSignal(cancelled, request_cancelled.get())
            reply_progress = request_progress.get()
            cleanup = method == 'services.call' and SERVICES.get(params.get('service'),{}).get('methods',{}).get(params.get('method'),{}).get('cleanup',False)
            if cancelled.is_set() and not cleanup:
                raise ServiceError('CANCELLED', 'The plugin operation was cancelled')
            def dispatch():
                if method == 'services.call':
                    return context.require(params['service']).call(params['method'], params.get('params', {}),
                        cancel=cancelled, on_progress=reply_progress, provider=params.get('provider'))
                if method == 'services.providers':
                    return context.require(params['service']).providers()
                if method == 'events.emit':
                    context.emit(params['event'], params['payload'])
                    return None
                if method == 'events.subscribe':
                    def enqueue(payload):
                        try: event_queue.put_nowait((params['event'],payload,call_identity.get()))
                        except queue.Full:
                            failed(ServiceError('EVENT_OVERFLOW','Plugin event receiver is not keeping up'))
                    context.subscribe(params['event'], enqueue)
                    return None
                if feature_handler is not None:
                    return feature_handler(method, params)
                if method == 'ui.progress':
                    if reply_progress: reply_progress(params)
                    if progress: progress(params)
                    return None
                raise ServiceError('UNKNOWN_METHOD', 'Unknown plugin host method: ' + method)
            return calling_context.copy().run(dispatch)

        def invoke(method, params, *, timeout=None, cancel=None, handler=None):
            invocation = secrets.token_urlsafe(24)
            cancelled = cancel or call_cancelled.get() or context.scope.cancelled
            with invocation_lock:
                invocations[invocation] = (contextvars.copy_context(), cancelled, call_progress.get(), handler)
            try:
                identity = call_identity.get()
                caller = {'plugin_id':identity.plugin_id,'generation':identity.generation} if identity else None
                operation_context={**metadata,**params.get('context',{})}
                if manifest.id in registry.development:
                    operation_context.update(settings=metadata['settings'],data_dir=metadata['data_dir'],resource_dir=metadata['resource_dir'])
                guard = external_call_guard.get()
                return worker.call(method, {**params, 'context':{**operation_context,
                    'invocation':invocation, 'caller':caller, 'plugin_id':context.id,
                    'generation':context.scope.generation}}, timeout=timeout, cancel=cancelled,
                    on_progress=call_progress.get(),
                    before_send=partial(guard, method, params) if guard is not None else None)
            finally:
                with invocation_lock: invocations.pop(invocation, None)

        def failed(error):
            threading.Thread(target=context.runtime.fail, args=(manifest.id,error),
                             kwargs={'generation':context.scope.generation}, daemon=True,
                             name='plugin-failure').start()
        worker = PluginProcess(manifest, handle, registry, on_failure=failed)
        def deactivate():
            try:
                if not worker.closed:invoke('deactivate', {}, timeout=5, cancel=threading.Event())
            finally:worker.close()
        context.defer(deactivate)
        activated = invoke('activate', {}, timeout=15)
        expected = {name:sorted(service['methods']) for name,service in provides.items()}
        if activated.get('services', {}) != expected:
            raise ServiceError('SERVICE_METHODS', f'{manifest.id} registered methods that differ from its manifest')
        context.runtime.features[manifest.id] = invoke
        context.defer(lambda:context.runtime.features.pop(manifest.id, None))
        def events():
            while not context.scope.cancelled.is_set():
                try: event, payload, publisher = event_queue.get(timeout=.1)
                except queue.Empty: continue
                token = call_identity.set(publisher)
                try: invoke('event', {'event':event, 'payload':payload},timeout=metadata['timeout'])
                except Exception as error:
                    if not context.scope.cancelled.is_set(): failed(error)
                    return
                finally: call_identity.reset(token)
        event_thread = threading.Thread(target=events, daemon=True, name='plugin-events-'+manifest.id)
        event_thread.start()
        context.defer(lambda:event_thread.join(timeout=2))
        for name, service in provides.items():
            context.provide(name, {method: (lambda params, name=name, method=method:
                invoke('service', {'service':name, 'method':method, 'params':params}, timeout=metadata['timeout']))
                for method in service['methods']})

    return PluginDefinition(manifest.id, provides, requires, activate,
                            restart_required=requires_restart(manifest),
                            contributions=contributions, events=manifest.events,
                            subscribes=tuple(dict.fromkeys([*manifest.subscribes,'plugin.config.changed','plugin.task.changed','services.providers_changed'])),
                            optional_requires=optional,
                            dependency_versions={**spec.get('optional_requires',{}),**spec.get('requires', {})})
