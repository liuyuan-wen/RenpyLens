"""Stage service choices and confirm them only after a successful restart."""
from renpylens_sdk.contracts import ServiceError


class BindingStore:
    def __init__(self, configuration):
        self.configuration = configuration
        self.error = ''

    @property
    def values(self):
        return self.configuration.snapshot()['values']

    @property
    def selected(self):
        values = self.values
        pending = values.get('plugin_pending_bindings')
        return dict(pending if pending is not None else values.get('plugin_service_bindings', {}))

    def save(self, fields):
        return self.configuration.commit(fields, expected_revision=self.configuration.snapshot()['revision'], kernel=True)

    def stage(self, bindings, definitions):
        from .runtime import PluginRuntime
        if not isinstance(bindings, dict) or any(not isinstance(key, str) or not isinstance(value, str)
                                                for key,value in bindings.items()):
            raise ServiceError('INVALID_VALUE', 'Bindings map service IDs to plugin IDs')
        probe = PluginRuntime(definitions, bindings=bindings)
        probe.resolve()
        self.save({'plugin_pending_bindings':bindings, 'plugin_binding_error':''})
        return {'restart_required':True}

    def confirm(self):
        snapshot = self.configuration.snapshot()
        pending = snapshot['values'].get('plugin_pending_bindings')
        if pending is not None:
            self.configuration.commit({'plugin_service_bindings':pending, 'plugin_pending_bindings':None,
                'plugin_binding_error':''}, expected_revision=snapshot['revision'], kernel=True)

    def failed(self, error):
        self.error = str(error)
        self.save({'plugin_binding_error':self.error})

    def discard(self):
        self.save({'plugin_pending_bindings':None, 'plugin_binding_error':''})
        return {'restart_required':True}

    def migrate_domains(self, context):
        """Transfer portable records before any workflow or UI can write."""
        if self.values.get('plugin_pending_bindings') is None: return
        from dataclasses import replace
        from .runtime import PluginDefinition, PluginRuntime
        runtime = context.runtime
        domains = ('store.texts','store.library','store.records')
        previous = dict(self.values.get('plugin_service_bindings',{}))
        changed = []
        for service in domains:
            defaults = [d.id for d in runtime.definitions.values() if d.builtin and service in d.provides]
            source = previous.get(service,defaults[0] if defaults else None)
            if source != runtime.selected[service]: changed.append((service,source))
        if not changed: return
        if any(source not in runtime.definitions for _,source in changed):
            raise ServiceError('MISSING_PROVIDER','Enable the previous storage provider to transfer its data')
        bindings = dict(previous)
        definitions = dict(runtime.definitions)
        for name in ('kernel.storage_ready','kernel.data_ready'):
            if name in definitions:
                original = definitions[name]
                def ready(c, services=original.provides):
                    for service in services: c.provide(service,{'ready':lambda _:True})
                definitions[name] = replace(original,requires=(),activate=ready)
        probe = PluginRuntime(definitions.values(),bindings=bindings)
        probe.resolve()
        owners = set()
        def include(owner):
            if owner in owners: return
            owners.add(owner)
            for service in definitions[owner].requires:
                for dependency in probe.extensions.get(service,(probe.selected.get(service),)):
                    if dependency != owner: include(dependency)
        for _,owner in changed: include(owner)
        available = {name for owner in owners for name in definitions[owner].provides}
        old = PluginRuntime([*(definitions[owner] for owner in definitions if owner in owners),
            PluginDefinition('kernel.transfer',requires=tuple(service for service,_ in changed),builtin=True)],
            bindings={name:owner for name,owner in probe.selected.items() if name in available})
        opened, transfers = [],[]
        try:
            old.start()
            for service,_ in changed:
                snapshot = old.call('kernel.transfer',service,'export.open',{})
                opened.append((service,snapshot['snapshot']))
                incoming = context.require(service)
                transfer = incoming.call('import.begin',{'collections':snapshot['collections']})['transfer']
                transfers.append((incoming,transfer))
                for collection in snapshot['collections']:
                    for offset in range(0,collection['count'],500):
                        rows = old.call('kernel.transfer',service,'export.read',{'snapshot':snapshot['snapshot'],
                            'collection':collection['name'],'offset':offset,'limit':500})
                        incoming.call('import.write',{'transfer':transfer,'collection':collection['name'],'rows':rows})
                incoming.call('import.prepare',{'transfer':transfer})
            for service,snapshot in opened: old.call('kernel.transfer',service,'export.close',{'snapshot':snapshot})
            opened.clear()
            old.close()
            for incoming,transfer in list(transfers):
                incoming.call('import.commit',{'transfer':transfer})
                transfers.remove((incoming,transfer))
        finally:
            try:
                for incoming,transfer in transfers: incoming.call('import.abort',{'transfer':transfer})
                for service,snapshot in opened: old.call('kernel.transfer',service,'export.close',{'snapshot':snapshot})
            finally: old.close()

    def migrate_storage(self, context):
        """Only transfer at startup, before the first domain storage consumer starts."""
        if self.values.get('plugin_pending_bindings') is None: return
        runtime = context.runtime
        destination = runtime.selected['storage.database']
        defaults = [definition.id for definition in runtime.definitions.values()
                    if definition.builtin and 'storage.database' in definition.provides]
        source = self.values.get('plugin_service_bindings', {}).get('storage.database', defaults[0])
        if source == destination: return
        if source not in runtime.definitions:
            raise ServiceError('MISSING_PROVIDER', 'The previous storage provider is required to transfer its data')
        from .runtime import PluginDefinition, PluginRuntime
        old_bindings = {**runtime.selected, **self.values.get('plugin_service_bindings', {}), 'storage.database':source}
        owners = set()
        def include(owner):
            if owner in owners: return
            owners.add(owner)
            for service in runtime.definitions[owner].requires: include(old_bindings[service])
        include(source)
        definitions = [runtime.definitions[owner] for owner in owners]
        definitions.append(PluginDefinition('kernel.transfer', requires=('storage.database',), builtin=True))
        names = {name for definition in definitions for name in definition.provides}
        old = PluginRuntime(definitions, bindings={name:owner for name,owner in old_bindings.items() if name in names})
        snapshot = transfer = None
        incoming = context.require('storage.database')
        def read(method, params=None): return old.call('kernel.transfer','storage.database',method,params or {})
        try:
            old.start()
            snapshot = read('snapshot.open')
            transfer = incoming.call('import.begin', {'tables':snapshot['tables'],'schema':snapshot['schema']})['transfer']
            for table in snapshot['tables']:
                for offset in range(0,table['count'],500):
                    rows = read('snapshot.read', {'snapshot':snapshot['snapshot'],'table':table['name'],'offset':offset,'limit':500})
                    incoming.call('import.write', {'transfer':transfer,'table':table['name'],'rows':rows})
            read('snapshot.close', {'snapshot':snapshot['snapshot']})
            snapshot = None
            old.close()
            if incoming.call('import.commit', {'transfer':transfer}) != {'verified':True}:
                raise ServiceError('SNAPSHOT_MISMATCH', 'The new storage provider did not verify the transferred data')
            transfer = None
        finally:
            try:
                if transfer: incoming.call('import.abort', {'transfer':transfer})
                if snapshot: read('snapshot.close', {'snapshot':snapshot['snapshot']})
            finally:
                old.close()
