"""The default batch service owns admission, provider clients and task quotas."""
from dataclasses import asdict
import secrets
import threading
import time
import hashlib
import json
from contextvars import ContextVar

from request_policy import AdmissionState, RequestOptions, RequestQuota, RateLimitError, KeyExpiredError, translation_error_kind, retry_delay, pause_on_error
from translator import create_translator
from core.builtin_access import resolve_builtin_credential
from core.service_clients.settings import SettingsClient
from renpylens_sdk.translation_types import BatchRequest, TranslationEntry, TranslationHistoryEntry
from renpylens_sdk.contracts import ServiceError, CallIdentity, call_identity, call_cancelled, call_progress

_delegation = ContextVar('translation_delegation', default=None)


class Cancellation:
    def __init__(self, parent=None, deadline=None):
        self.stopped = threading.Event()
        self.parent, self.deadline = parent, deadline
        self.request = ContextVar('batch_request_cancellation', default=None)
    def is_set(self):
        current = self.request.get()
        return (self.stopped.is_set() or bool(current and current.is_set()) or
                bool(self.parent and self.parent.is_set()) or bool(self.deadline and time.monotonic() >= self.deadline))
    def wait(self, seconds):
        from renpylens_sdk.contracts import CancellationSignal
        return CancellationSignal(self).wait(seconds)


def activate(context, host):
    from renpylens_sdk.automatic_names import NamesPolicy
    names = NamesPolicy.from_context(context)
    channel = context.require('builtin.channel')
    settings = SettingsClient(context, builtin_channel=channel)
    admissions, clients, quotas = {}, {}, {}
    foreground = threading.Event()
    lock = threading.RLock()
    def admission(params):
        from provider_registry import resolve_provider
        from plugin_manager import is_plugin_provider, split_provider_id
        provider_id, config = params['provider_id'], params.get('config',host.config)
        if is_plugin_provider(provider_id):
            owner, translator = split_provider_id(provider_id)
            identity = [owner,translator,config.get('plugins',{}).get(owner,{}).get('settings',{})]
        else:
            provider = resolve_provider(config,provider_id,host.registry)
            if provider is None: raise ServiceError('INVALID_ARGUMENT','Unknown translation provider')
            identity = [provider.protocol,provider.url.rstrip('/'),provider.api_key]
        key = hashlib.sha256(json.dumps(identity,sort_keys=True).encode()).digest()
        with lock: return admissions.setdefault(key,AdmissionState())
    def status(params):
        state = admission(params)
        with state.lock: delay = max(0,state.cooldown_until-time.time())
        if params['provider_id']=='builtin':
            from core.builtin_access import daily_quota_status
            quota=daily_quota_status(settings,params.get('config',host.config))
            if quota['blocked']:delay=max(delay,quota['retry_after'])
        return {'provider_id':params['provider_id'],'retry_after':delay,'ready':delay == 0}
    def revoke(payload):
        owner = CallIdentity(**payload)
        with lock:
            entries = [clients.pop(handle) for handle,entry in list(clients.items()) if entry[0] == owner]
            for key in list(quotas):
                if key[0] == owner: quotas.pop(key)
        for _,client,cancel,_ in entries:
            cancel.stopped.set(); client.close()
    context.subscribe('kernel.scope_stopped',revoke)
    def open_client(params):
        options = dict(params['options'])
        inherited = _delegation.get()
        quota = None
        if inherited:
            options.update(priority=inherited['priority'],purpose=inherited['purpose'])
            quota = inherited['quota']
        elif options.get('quota'):
            key = (call_identity.get(), options['quota']['id'])
            with lock:
                quota = quotas.setdefault(key, RequestQuota(options['quota']['rpm'], foreground))
        cancel = Cancellation(inherited['cancel'] if inherited else None,inherited['deadline'] if inherited else None)
        policy = RequestOptions(plugin_registry=host.registry, builtin_channel=channel, names_policy=names, admission=admission(params), quota=quota, cancel_event=cancel,
                                priority=options['priority'], purpose=options['purpose'],
                                builtin_credential_resolver=lambda rejected_key: resolve_builtin_credential(
                                    settings, params['config'], rejected_key=rejected_key),
                                builtin_credential_revision=lambda: settings.revision,
                                delegation_batch_service=context.require('translation.batch'))
        client = create_translator(params['provider_id'], params['config'], options=policy)
        handle = secrets.token_urlsafe(24)
        with lock: clients[handle] = (call_identity.get(), client, cancel, quota)
        if options['purpose'] == 'realtime' and getattr(client,'has_local_transport',False) is True:
            def prepare_transport(task):
                from core import logging as journal
                started = time.perf_counter()
                try:
                    task.check_cancelled()
                    client.prepare_local_transport()
                except Exception as error:
                    if not cancel.is_set():
                        journal.exception('translation','translation.transport_prepare_failed',error)
                else:
                    journal.emit('translation','translation.transport_prepared', level='DEBUG',
                                 duration_ms=round((time.perf_counter()-started)*1000))
            context.spawn(prepare_transport,name='translation-transport-prepare')
        return {'client':handle}
    def owned(handle):
        with lock: entry = clients.get(handle)
        if entry is None: raise ServiceError('RESOURCE_EXPIRED', 'Translation client has been closed')
        if entry[0] != call_identity.get(): raise ServiceError('RESOURCE_OWNER', 'Translation client belongs to another plugin generation')
        return entry[1:]
    def translate(params):
        from core import logging as journal
        journal.emit('translation', 'translation.batch_entered')
        client,cancel,quota = owned(params['client'])
        request = params['request']
        request = BatchRequest(tuple(TranslationEntry(**entry) for entry in request['entries']),
                               request['source_lang'], request['target_lang'], request['game_title'],
                               tuple(TranslationHistoryEntry(**entry) for entry in request.get('history', ())),
                               request.get('extract_names', False), request.get('collect_name_translations', True),
                               tuple(tuple(TranslationHistoryEntry(**entry) for entry in history) for history in request['histories']) if request.get('histories') is not None else None,
                               request.get('entity_protocol', 'legacy'))
        progress = call_progress.get()
        counters = ('requests','plugin_requests','splits','recoveries')
        before = {key:getattr(quota,key) if quota else 0 for key in counters}
        token = cancel.request.set(call_cancelled.get())
        inherited = {'priority':client.policy.options.priority,'purpose':client.policy.options.purpose,
            'quota':quota,'cancel':cancel,'deadline':cancel.deadline or time.monotonic()+host.config.get('api_timeout_seconds',120)}
        delegation_token = _delegation.set(inherited)
        partial_at = {}
        def report_progress(event):
            if event.state == 'partial':
                if not event.text.strip():
                    return
                now = time.monotonic()
                previous = partial_at.get(event.index)
                if previous is not None and now - previous < .04:
                    return
                partial_at[event.index] = now
            elif event.state == 'reset':
                partial_at.pop(event.index, None)
            payload = asdict(event)
            if not payload['speaker_translation']:
                payload.pop('speaker_translation')
            progress(payload)
        try:
            result = client.translate_batch(request, on_progress=report_progress if progress else None)
        finally:
            _delegation.reset(delegation_token)
            cancel.request.reset(token)
        error = None
        if result.error:
            error = {'code':translation_error_kind(result.error), 'message':str(result.error),'details':{}}
            if isinstance(result.error, ServiceError):
                error.update(code=result.error.code, details=result.error.details or {})
            elif isinstance(result.error, KeyExpiredError): error['code'] = 'key_expired'
            elif isinstance(result.error, RateLimitError):
                error['details'] = result.error.as_details()
                if result.error.pause:
                    error['details']['pause'] = True
            else:
                if pause_on_error(result.error): error['details']['pause'] = True
                if retry_delay(result.error): error['details']['retry_after'] = retry_delay(result.error)
        return {'translations':result.translations,'failures':{str(k):v for k,v in result.failures.items()},
                'pending':sorted(result.pending),'error':error,'timing':client.last_timing,
                'name_updates':[asdict(update) for update in result.name_updates],
                'speaker_translations':{str(index):speaker for index,speaker in result.speaker_translations.items()},
                'style_spans':{str(index):spans for index,spans in result.style_spans.items()},
                'quota':{key:(getattr(quota,key)-before[key]) if quota else 0 for key in counters}}
    def close_client(params):
        client,cancel,_ = owned(params['client'])
        with lock: clients.pop(params['client'])
        cancel.stopped.set(); client.close()
    def priority(params):
        foreground.set() if params['waiting'] else foreground.clear()
        with lock:
            states = tuple(admissions.values())
        for state in states:
            # A transport may be validating ownership under this lock. Priority
            # updates also originate on that owner's lane and must never wait for it.
            if state.condition.acquire(blocking=False):
                try:
                    state.condition.notify_all()
                finally:
                    state.condition.release()
    context.provide('translation.batch', {'open':open_client, 'translate_batch':translate,'close':close_client,'priority':priority})
    context.provide('translation.schedule', {'status':status})
    def close():
        with lock: entries = list(clients.values()); clients.clear(); quotas.clear()
        for _,client,cancel,_ in entries:
            cancel.stopped.set(); client.close()
    return close
