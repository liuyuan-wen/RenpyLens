"""Read bundled plugin metadata; business modules load only during activation."""
from dataclasses import dataclass, field

from renpylens_sdk.services_generated import SERVICES, EVENTS
from .runtime import PluginDefinition, PluginRuntime
from .external import external_definition
from .resources import Resources
from . import source_packages


@dataclass
class HostBindings:
    config: dict
    registry: object
    settings: object = None
    db_path: str | None = None
    publish: object = None
    host_call: object = None
    overlay_factory: object = None
    start_bridge: bool = True
    kernel: object = None
    application: object = None
    preserve_hook: bool = False
    bindings: object = None
    configuration: object = None
    components: dict = field(default_factory=dict)


def bundled_definition(host, item):
    owner = item['id']
    def activate(context):
        if 'entrypoint' in item:
            return source_packages.load_entry(item, context)(context, host)
    requires = list(item.get('requires', []))
    if any(name.startswith('store.') for name in requires) and not any(name.startswith('store.') for name in item.get('provides', [])):
        requires.append('kernel.data_ready')
    return PluginDefinition(owner, {key:SERVICES[key] for key in item.get('provides', [])},
        tuple(requires), activate, builtin=True, restart_required=item.get('restart_required', True),
        contributions=item.get('contributions', {}), events={name:EVENTS.get(name,spec) for name,spec in item.get('events', {}).items()},
        subscribes=tuple(item.get('subscribes', [])), optional_requires=tuple(item.get('optional_requires', [])),
        startup_critical=not item.get('optional'))


def create_runtime(host):
    catalog = source_packages.catalog()
    from .management import PluginManagement
    host.management = PluginManagement(host, catalog)
    definitions = []
    def configuration(context):
        context.provide('kernel.configuration', host.configuration.handlers())
        def changed(event):
            context.emit('settings.changed', event)
            context.runtime.publish('settings', {**event, 'changed_plugins':[]})
        context.defer(host.configuration.subscribe(changed))
    definitions.append(PluginDefinition('kernel.configuration', {'kernel.configuration':SERVICES['kernel.configuration']},
        activate=configuration, builtin=True, restart_required=True, events={'settings.changed':EVENTS['settings.changed']}))
    for item in catalog:
        if host.config.get('plugins', {}).get(item['id'], {}).get('enabled', True) is False:
            continue
        if item.get('follows') and host.config.get('plugins',{}).get(item['follows'],{}).get('enabled') is False:
            continue
        definitions.append(bundled_definition(host, item))
    for manifest in host.registry.discover():
        if manifest.enabled(host.config):
            definitions.append(external_definition(manifest, host.registry, host.config,data_barrier=True))
    def resources(context):
        manager = Resources(context.runtime)
        context.runtime.resources = manager
        context.provide('kernel.resources', manager.handlers())
    definitions.append(PluginDefinition('kernel.resources', {'kernel.resources':SERVICES['kernel.resources']},
                                        activate=resources, builtin=True))
    def storage_ready(context):
        if host.bindings: host.bindings.migrate_storage(context)
        context.provide('kernel.storage_ready', {'ready':lambda _:True})
    definitions.append(PluginDefinition('kernel.storage_ready', {'kernel.storage_ready':SERVICES['kernel.storage_ready']},
        ('storage.database',), storage_ready, builtin=True, restart_required=True))
    def data_ready(context):
        if host.bindings: host.bindings.migrate_domains(context)
        context.require('store.records').call('records.recover')
        context.require('store.library').call('details.sync')
        context.provide('kernel.data_ready', {'ready':lambda _:True})
    definitions.append(PluginDefinition('kernel.data_ready', {'kernel.data_ready':SERVICES['kernel.data_ready']},
        ('kernel.storage_ready','store.texts','store.library','store.records'), data_ready,builtin=True,restart_required=True))
    required = tuple(dict.fromkeys(service for item in catalog if not item.get('optional')
                                   for service in item.get('provides', []) if SERVICES[service].get('multiplicity') != 'many'))
    definitions.append(PluginDefinition('kernel.gateway', requires=required, builtin=True,
        optional_requires=tuple(name for name in SERVICES if name not in required and not name.startswith('kernel.'))))
    definitions.append(PluginDefinition('kernel.management',requires=('settings',),builtin=True,
                                        optional_requires=('engines.adapter',)))
    runtime = PluginRuntime(definitions, bindings=host.bindings.selected if host.bindings else
                            host.config.get('plugin_service_bindings', {}), publish=host.publish)
    host.registry.bind_runtime(runtime)
    host.registry.config = host.config
    return runtime
