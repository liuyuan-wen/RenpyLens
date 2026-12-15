"""Engine algorithms and native bridge handles behind one JSON service contract."""
from dataclasses import asdict, fields, replace
import secrets

from .adapter_implementation import (ENGINE_ADAPTERS, EngineAdapter, GameTarget, EngineCapabilities,
    HookOptions, detect_game, engine_adapter)
from renpylens_sdk.contracts import ServiceError, CallIdentity, call_identity, call_cancelled, call_progress


def target(value):
    return GameTarget(**{**value, 'capabilities':EngineCapabilities(**value['capabilities'])})


def activate(context, host):
    from renpylens_sdk.automatic_names import NamesPolicy
    names = NamesPolicy.from_context(context)
    from renpylens_sdk.fes_capture import FesCapture, classify_buttons
    context.provide('engines.fes.capture', {'classify': classify_buttons})
    fes_capture = FesCapture()
    from core.prefetch_policy import PrefetchPolicy
    policy = PrefetchPolicy(context.require('translation.prefetch'))
    context.subscribe('services.providers_changed',
        lambda event:policy.invalidate() if event['service'] == 'translation.prefetch' else None)
    handles, prefetch = {}, {}
    def release(handle):
        _, item = handles.pop(handle)
        close = getattr(item, 'close', None)
        if close is not None:
            close()
    def revoke(payload):
        owner = CallIdentity(**payload)
        for handle,(identity,_) in list(handles.items()):
            if identity == owner:
                release(handle)
    context.subscribe('kernel.scope_stopped',revoke)
    def adapter(params): return engine_adapter(params['target']['engine'])
    def options(params):
        from plugin_runtime.native_guests import selected_guest_sources
        value = HookOptions(**params['options'])
        return replace(value,lookahead_limit=policy.sizes(value.prefetch_count)['lookahead'],
                       guest_sources=selected_guest_sources(host.registry, context.runtime))
    def describe(params):
        selected = engine_adapter(params['engine'])
        return {field.name:bool(getattr(selected, field.name)) if callable(getattr(selected, field.name))
                or getattr(selected, field.name) is None else getattr(selected, field.name)
                for field in fields(EngineAdapter) if field.name != 'capabilities'} | {'capabilities':asdict(selected.capabilities)}
    def detect(params):
        disabled = host.config.get('plugins',{}).get(context.id,{}).get('disabled_engines', [])
        found = detect_game(params['path'], disabled) if disabled else detect_game(params['path'])
        return asdict(found) if found else None
    def check():
        cancelled = call_cancelled.get()
        if cancelled and cancelled.is_set(): raise ServiceError('CANCELLED', 'Engine operation cancelled')
    def scan(params):
        progress = call_progress.get()
        if progress is None: raise ServiceError('PROGRESS_REQUIRED', 'Scanning requires a progress receiver')
        def chunk(items):
            check(); progress({'items':items})
        adapter(params).scan(target(params['target']), chunk, check,
            lambda:bool(call_cancelled.get() and call_cancelled.get().is_set()),
            lambda done,total,name:progress({'done':done,'total':total,'message':name}))
        return None
    def create_bridge(params):
        handle = secrets.token_urlsafe(24)
        bridge = adapter(params).bridge_factory(target(params['target']), params['session_id'],
            lambda packet:context.emit('engines.adapter.packet', {'handle':handle,'packet':packet}), params['prefetch_count'])
        bridge.prefetch_policy = policy
        bridge.fes_capture = fes_capture
        handles[handle] = (call_identity.get(), bridge)
        return {'handle':handle}
    def process(params):
        entry = handles.get(params['handle'])
        if not entry: raise ServiceError('RESOURCE_EXPIRED', 'Native process handle has expired')
        owner, item = entry
        if owner != call_identity.get(): raise ServiceError('RESOURCE_OWNER', 'Native handle belongs to another plugin generation')
        operation = params['operation']
        if operation == 'start':
            values = params['values']
            item.start(values['executable'], **{name: value for name, value in values.items() if name != 'executable'})
        elif operation == 'prefetch': item.prefetch_count = params['values']['count']
        elif operation == 'presentation': item.presentation(params['values']['message'])
        elif operation == 'close':
            release(params['handle'])
            return None
        return {'pid':item.pid or 0, 'exit_code':item.poll(), 'connected':bool(getattr(item,'connected',False))}
    def attach(params):
        process = adapter(params).attach(target(params['target']), options(params), params.get('pid'))
        if process is None: return None
        handle = secrets.token_urlsafe(24)
        handles[handle] = (call_identity.get(), process)
        return {'handle':handle}
    def lookahead(params):
        key = (params['target']['cache_id'], params['count'])
        if key not in prefetch:
            prefetch[key] = adapter(params).prefetch_provider(target(params['target']), lambda:params['count'], policy=policy)
        return prefetch[key](params['message'])
    context.provide('engines.adapter', {
        'list':lambda _:list(ENGINE_ADAPTERS), 'describe':describe,'detect':detect,
        'install':lambda p:list(adapter(p).install(target(p['target']), options(p))),
        'uninstall':lambda p:list(adapter(p).uninstall(target(p['target']))),
        'environment':lambda p:adapter(p).launch_environment(target(p['target'])),
        'characters':lambda p:adapter(p).character_scan(target(p['target']), names_policy=names)
            if names.available and host.config.get('auto_collect_names', True) else [], 'scan':scan,
        'bridge.create':create_bridge,'process':process,'attach':attach,'lookahead':lookahead})
    def close():
        for _,item in list(handles.values()):
            if callable(getattr(item,'close',None)): item.close()
        handles.clear(); prefetch.clear()
    return close
