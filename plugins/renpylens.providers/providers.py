"""Provider settings and diagnostics, with selected OCR/live retranslation."""
from .providers_service import ProviderService
from core.service_clients.settings import SettingsClient
from core.service_clients.gameplay_client import LiveClient
from core.service_clients.workflow_clients import OcrClient
from renpylens_sdk.contracts import call_identity, ServiceError


def activate(context, host):
    providers = ProviderService(SettingsClient(context, builtin_channel=context.require('builtin.channel')),registry=host.registry)
    ocr, live = OcrClient(context),LiveClient(context)
    context.defer(providers.close)
    def quota_changed(state):
        context.emit('translation.daily_quota.changed',state)
        if host.publish:host.publish('daily_quota',state)
    providers.quota_changed=quota_changed
    context.subscribe('builtin.quota.changed',providers.queue_quota_refresh)
    context.subscribe('services.providers_changed',providers.queue_quota_refresh)
    providers.settings.changed.connect(providers.queue_quota_refresh)
    def quota_private(handler, *, retry=False):
        def call(_):
            identity=call_identity.get()
            allowed={'kernel.gateway'} if retry else {'kernel.gateway','renpylens.gameplay','renpylens.ocr','renpylens.overlay'}
            if identity is None or identity.plugin_id not in allowed:
                raise ServiceError('FORBIDDEN','Daily quota projection is private')
            return handler()
        return call
    context.provide('translation',{
        'translation.providers':lambda _:providers.list(),
        'translation.retranslate':lambda _:ocr.control('retranslate') if ocr.session else live.on_retranslate_requested(),
        'translation.test':lambda p:providers.test_provider(p['provider_id']),
        'translation.models':providers.fetch_provider_models,'translation.configure':providers.configure_provider,
        'translation.trial':lambda _:providers.request_trial(),'translation.expiry':lambda _:providers.refresh_expiry(),
        'translation.plus_trial':lambda _:providers.request_plus_trial(),
        'translation.key_info':lambda _:providers.refresh_key_info(),
        'translation.daily_quota.status':quota_private(providers.quota_status),
        'translation.daily_quota.retry':quota_private(providers.retry_quota,retry=True)})
    providers.queue_quota_refresh()
    host.components['providers'] = providers
