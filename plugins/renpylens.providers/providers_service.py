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


class ProviderService:
    def __init__(self, settings, *, registry=None):
        self.plugin_registry = registry
        self.settings, self.config = settings, settings.values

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
    def test_provider(self, provider_id):
        config = deepcopy(self.config)
        options = RequestOptions(plugin_registry=getattr(self,'plugin_registry',None),
            builtin_channel=getattr(self.settings,'builtin_channel',None),
            builtin_credential_revision=lambda: self.settings.revision,
            builtin_credential_resolver=lambda rejected_key: resolve_builtin_credential(
                self.settings, config, rejected_key=rejected_key))
        client = create_translator(provider_id,config,options=options)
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
