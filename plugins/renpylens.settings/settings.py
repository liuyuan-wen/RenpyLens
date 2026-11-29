"""Settings and localization service; consumers own independent snapshots."""
from .settings_service import SettingsService
from i18n import manager, set_language


def activate(context, host):
    settings = host.settings or SettingsService(configuration=context.require('kernel.configuration'), registry=host.registry)
    settings.plugin_registry = host.registry
    settings.builtin_channel = context.require('builtin.channel')
    if host.settings is None:
        context.subscribe('settings.changed', settings.accept_change)
    set_language(settings.values.get('ui_language', 'auto'))
    def changed(fields):
        if 'ui_language' in fields: set_language(settings.values['ui_language'])
    settings.changed.connect(changed)
    context.provide('settings', {
        'settings.get':lambda _: context.require('kernel.configuration').call('snapshot'),
        'settings.patch':lambda params:settings.patch(params['fields'], expected_revision=params.get('expected_revision')),
        'locale.get':lambda _: {'locale':manager().locale, 'messages':manager().catalog(manager().locale)},
    })
    return lambda:settings.changed.disconnect(changed)

