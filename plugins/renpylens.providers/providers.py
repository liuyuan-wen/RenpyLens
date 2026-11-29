"""Provider settings and diagnostics, with selected OCR/live retranslation."""
from .providers_service import ProviderService
from core.service_clients.settings import SettingsClient
from core.service_clients.gameplay_client import LiveClient
from core.service_clients.workflow_clients import OcrClient


def activate(context, host):
    providers = ProviderService(SettingsClient(context, builtin_channel=context.require('builtin.channel')),registry=host.registry)
    ocr, live = OcrClient(context),LiveClient(context)
    context.provide('translation',{
        'translation.providers':lambda _:providers.list(),
        'translation.retranslate':lambda _:ocr.control('retranslate') if ocr.session else live.on_retranslate_requested(),
        'translation.test':lambda p:providers.test_provider(p['provider_id']),
        'translation.models':providers.fetch_provider_models,'translation.configure':providers.configure_provider,
        'translation.trial':lambda _:providers.request_trial(),'translation.expiry':lambda _:providers.refresh_expiry(),
        'translation.plus_trial':lambda _:providers.request_plus_trial(),
        'translation.key_info':lambda _:providers.refresh_key_info()})
    host.components['providers'] = providers
