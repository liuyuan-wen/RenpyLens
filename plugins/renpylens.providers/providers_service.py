"""Provider settings, catalogs and connection diagnostics."""
from copy import deepcopy
from dataclasses import asdict
import time
from config import DEFAULT_CONFIG
from core import logging as journal
from core.builtin_access import request_trial, request_plus_trial, refresh_key_info, resolve_builtin_key, resolve_builtin_credential, refresh_expiry
from request_policy import RequestOptions
from core.model_catalog import fetch_models
from provider_registry import iter_provider_options, resolve_provider, provider_display_name, update_provider
from translator import BaseTranslator, create_translator
from translation_errors import describe_translation_error
from i18n import tr
from core.builtin_access import daily_quota_status
from renpylens_sdk.contracts import ServiceError
from concurrent.futures import ThreadPoolExecutor
import threading


class ProviderService:
    def __init__(self, settings, *, registry=None):
        self.plugin_registry = registry
        self.settings, self.config = settings, settings.values
        self.quota_lock = threading.RLock()
        self.quota_state = dict(blocked=False,checking=False,current_limit=None,reset_at='',reset_local='',retry_after=0,revision=0)
        self.quota_changed = lambda _:None
        self.quota_jobs = ThreadPoolExecutor(max_workers=1,thread_name_prefix='daily-quota')
        self.quota_timer = None
        self.quota_closed = False
        self.quota_refresh_pending = False
        self.quota_refresh_revision = 0

    def quota_status(self):
        with self.quota_lock:return deepcopy(self.quota_state)

    def queue_quota_refresh(self, *_):
        with self.quota_lock:
            self.quota_refresh_revision += 1
            if self.quota_closed or self.quota_refresh_pending:return
            self.quota_refresh_pending = True
        def refresh():
            try:
                while True:
                    with self.quota_lock:revision=self.quota_refresh_revision
                    self.refresh_quota()
                    with self.quota_lock:
                        if revision==self.quota_refresh_revision or self.quota_closed:
                            self.quota_refresh_pending=False
                            return
            except BaseException:
                with self.quota_lock:self.quota_refresh_pending=False
                raise
        self.quota_jobs.submit(refresh)

    def refresh_quota(self):
        from datetime import datetime
        config,revision = deepcopy(self.settings.values),self.settings.revision
        try:state = daily_quota_status(self.settings,config)
        except ServiceError:
            state = dict(blocked=False,checking=False,current_limit=None,reset_at='',reset_local='',retry_after=0)
        with self.quota_lock:
            if self.quota_closed:return self.quota_status()
            if revision != self.settings.revision:
                self.quota_refresh_revision += 1
                return self.quota_status()
            old = self.quota_state
            changed = any(state[key]!=old[key] for key in state if key!='retry_after')
            state['revision'] = old['revision']+int(changed)
            self.quota_state = state
            if self.quota_timer:self.quota_timer.cancel()
            deadlines=[]
            if state['reset_at']:
                reset=datetime.fromisoformat(state['reset_at']).timestamp()
                if reset>time.time():deadlines.append(reset)
            for field in ('builtin_key_info','builtin_plus_trial_info'):
                raw=(config.get(field) or {}).get('expires_at')
                if raw:
                    try:expires=datetime.fromisoformat(raw.replace('Z','+00:00')).timestamp()
                    except (ValueError,TypeError):continue
                    if expires>time.time():deadlines.append(expires)
            if deadlines:
                self.quota_timer=threading.Timer(max(.1,min(deadlines)-time.time()),self.queue_quota_refresh)
                self.quota_timer.daemon=True;self.quota_timer.start()
        if changed:self.quota_changed(deepcopy(state))
        return deepcopy(state)

    def retry_quota(self):
        from config import is_official_builtin_url
        from core.builtin_channel import service
        config=deepcopy(self.settings.values)
        channel=service(settings=self.settings)
        params=dict(config=config,official=is_official_builtin_url(config.get('builtin_url')))
        permit=channel.call('quota.retry',params)['permit']
        try:
            self.refresh_quota()
            self.test_provider('builtin',quota_probe=permit,config=config)
        finally:
            channel.call('quota.retry',dict(params,release=permit))
            self.refresh_quota()
        return self.quota_status()

    def close(self):
        with self.quota_lock:
            self.quota_closed=True
            if self.quota_timer:self.quota_timer.cancel()
        self.quota_jobs.shutdown(wait=True,cancel_futures=True)

    def list(self):
        providers = []
        for key, name, spec in iter_provider_options(self.config, self.plugin_registry):
            resolved = resolve_provider(self.config, key, self.plugin_registry)
            values = asdict(resolved) if resolved else {"url":"", "api_key":"", "model":""}
            if key == 'builtin':
                values['api_key'] = self.config['builtin_api_key']
            default_model = DEFAULT_CONFIG.get(key + "_model", "")
            models = list(values.get("recommended_models", ()))
            if default_model and default_model not in models:
                models.insert(0, default_model)
            providers.append({**values, "id":key,
                "name":provider_display_name(spec,tr) if spec else name,
                "protocol":spec.protocol if spec else "openai", "recommended_models":models})
        return providers

    def request_trial(self):
        return request_trial(self.settings)

    def request_plus_trial(self):
        return request_plus_trial(self.settings)

    def refresh_key_info(self):
        return refresh_key_info(self.settings)

    @journal.operation('services', 'service.expiry')
    def refresh_expiry(self):
        return refresh_expiry(self.settings)

    @journal.operation("services", "service.models")
    def fetch_provider_models(self, params):
        journal.register_secrets(params.get("fields", {}))
        config = deepcopy(self.config)
        fields = params.get('fields')
        if params['provider_id'] == 'builtin':
            update_provider(config, 'builtin', **(fields or {}))
            config['builtin_api_key'] = resolve_builtin_key(self.settings, config)
            fields = None
        models = fetch_models(config, params["provider_id"], fields, registry=self.plugin_registry,
                              builtin_channel=getattr(self.settings,'builtin_channel',None))
        journal.emit("services", "service.models_count", provider_id=params["provider_id"], count=len(models))
        return models

    def configure_provider(self, params):
        candidate = deepcopy(self.config)
        update_provider(candidate,params["provider_id"],**params["fields"])
        return self.settings.patch({key:value for key,value in candidate.items() if value != self.config.get(key)})

    @journal.operation('services', 'service.tested')
    @journal.purpose("connection_test")
    def test_provider(self, provider_id, *, quota_probe='', config=None):
        config = deepcopy(config or self.config)
        options = RequestOptions(plugin_registry=getattr(self,'plugin_registry',None),
            builtin_channel=getattr(self.settings,'builtin_channel',None),
            builtin_quota_probe=quota_probe,
            builtin_credential_revision=lambda: self.settings.revision,
            builtin_credential_resolver=lambda rejected_key: resolve_builtin_credential(
                self.settings, config, rejected_key=rejected_key))
        client = create_translator(provider_id,config,options=options)
        if quota_probe:client.max_retries=1
        try:
            if not isinstance(client, BaseTranslator):
                raise ValueError("This provider does not expose a model connection test")
            started = time.monotonic()
            try:
                result = client.test_model()
            except Exception as error:
                raise RuntimeError(describe_translation_error(error)) from error
            return {"translation":result,"milliseconds":round((time.monotonic()-started)*1000)}
        finally:
            client.close()
