"""Repair, enablement and reload remain available without business plugins."""
from copy import deepcopy

from renpylens_sdk.contracts import ServiceError
from .feature_packages import BUILTIN_CHANNEL_ID, FEATURE_PLUGIN_IDS, GAME_TOOL_PLUGIN_IDS, NATIVE_PLUGIN_IDS, REQUIRED_PLUGINS
from . import source_packages


def category(manifest):
    if manifest.id in ('renpylens-embedded.mode', 'renpylens-font.adaptation'):
        return 'display'
    if manifest.id in NATIVE_PLUGIN_IDS or manifest.translators:
        return 'translation'
    if manifest.id in GAME_TOOL_PLUGIN_IDS:
        return 'tools'
    if manifest.category:
        return manifest.category
    if manifest.game_extensions:
        return 'tools'
    if 'library.media.source' in manifest.services.get('provides', {}):
        return 'library'
    return 'other'


def package_group(owner):
    if owner in FEATURE_PLUGIN_IDS:
        return 'membership'
    if owner in GAME_TOOL_PLUGIN_IDS:
        return 'game_tools'
    if owner == BUILTIN_CHANNEL_ID:
        return 'basic'
    return 'custom'


class PluginManagement:
    def __init__(self, host, catalog):
        self.host, self.catalog = host, catalog
        self.components = {item['id']:item for item in catalog}
        self.start_enabled = {owner:values['enabled'] for owner,values in host.config.get('plugins', {}).items()
                              if 'enabled' in values}

    @property
    def runtime(self): return self.host.registry.runtime

    def engine_options(self):
        owner = 'renpylens.engine_adapters'
        if self.runtime.states.get('kernel.management') != 'ready' or owner not in self.runtime.providers(None,'engines.adapter'):
            return []
        def call(method, params):
            return self.runtime.call('kernel.management','engines.adapter',method,params,provider=owner)
        disabled = set(self.host.config.get('plugins',{}).get(owner,{}).get('disabled_engines', ()))
        return [{'id':key,'label':call('describe',{'engine':key})['label'],'enabled':key not in disabled}
                for key in call('list', {})]

    def disable_reason(self, owner):
        if owner in REQUIRED_PLUGINS:
            return 'required'
        item = self.components.get(owner)
        if item and not item['optional']:
            return 'required'
        if any(owner in bindings.values() for bindings in (self.runtime.bindings, self.host.config.get('plugin_pending_bindings') or {})):
            return 'in_use'
        definition = self.runtime.definitions.get(owner)
        other = [row for row in self.runtime.definitions.values() if row.id != owner
                 and self.components.get(row.id, {}).get('follows') != owner]
        for service in definition.provides if definition else ():
            if any(service in row.requires for row in other) and not any(service in row.provides for row in other):
                return 'in_use'
        if item and any(service in other.get('requires', ()) for service in item.get('provides', ())
                        for key,other in self.components.items() if key != owner and other.get('follows') != owner
                        and self.host.config.get('plugins',{}).get(key,{}).get('enabled',True)):
            return 'in_use'
        return ''

    def list(self):
        config, registry = self.host.config, self.host.registry
        from i18n import resolve_locale, manager
        locale = resolve_locale(config.get('ui_language', 'auto'))
        if self.runtime.states.get('kernel.management') == 'ready':
            locale = self.runtime.call('kernel.management','settings','locale.get',{})['locale']
        messages = manager().catalog(locale)
        result = []
        root = source_packages.official_root()
        for item in self.catalog:
            owner = item['id']
            saved = config.get('plugins', {}).get(owner, {})
            name = messages.get(f'plugins.component.{owner}.name',item['name'])
            description = messages.get(f'plugins.component.{owner}.description',item['name'])
            follow = self.components.get(item.get('follows'), {})
            blocked_by = {}
            if follow and self.runtime.states.get(follow['id']) != 'ready':
                blocked_by['blocked_by'] = messages.get(f"plugins.component.{follow['id']}.name", follow['name'])
            engine_options = {}
            if owner == 'renpylens.engine_adapters':
                engine_options['engines'] = self.engine_options()
            pages = [page['id'] for page in item.get('contributions', {}).get('pages', [])]
            result.append({'id':owner, 'name':name, 'version':config['version'].removeprefix('v'),
                'description':description, 'usage':'',
                'template':False, 'builtin':True,
                'category':item['category'], 'source_kind':'official_source', 'disable_reason':self.disable_reason(owner),
                'management_group':item.get('management_group', 'basic' if pages else 'system'),
                'restart_pending':item.get('restart_required',True) and saved.get('enabled',True) != self.start_enabled.get(owner,True),
                'related_to':item.get('related_to') or item.get('follows',''),
                'entry_pages':pages,
                'restart_required':item.get('restart_required',True),
                'enabled':saved.get('enabled',True),
                'settings':[], 'values':{}, 'commands':[], 'translators':[], 'ui':{},
                'compatible':True, 'error':self.runtime.errors.get(owner,''), 'path':str(root / owner),
                **blocked_by, **engine_options})
        listed = set(self.components)
        for item in registry.discover():
            if item.id in listed:
                continue
            listed.add(item.id)
            from .external import requires_restart
            definition = self.runtime.definitions.get(item.id)
            scope = self.runtime.scopes.get(item.id)
            restart_required = requires_restart(item) or bool(definition and definition.restart_required) or bool(scope and scope.cleanup_errors)
            result.append({'id':item.id,'name':item.name,'version':item.version,'description':item.description,
                'category':category(item), 'disable_reason':self.disable_reason(item.id),
                'management_group':package_group(item.id),
                'source_kind':('official_binary' if item.id in NATIVE_PLUGIN_IDS else
                               'official_source' if item.id in GAME_TOOL_PLUGIN_IDS else
                               'installed_source' if item.runtime['kind'] == 'python' and not item.runtime.get('python_abi') else 'installed_binary'),
                'usage':item.usage,'template':item.template,'builtin':item.id in REQUIRED_PLUGINS,'restart_required':restart_required,
                'enabled':item.id in REQUIRED_PLUGINS or item.id in registry.development or bool(config.get('plugins',{}).get(item.id,{}).get('enabled')),
                'development':item.id in registry.development,
                'cleanup_required':bool(scope and scope.cleanup_errors),
                'restart_pending':bool(restart_required and item.id not in REQUIRED_PLUGINS and item.id not in registry.development
                                       and bool(config.get('plugins',{}).get(item.id,{}).get('enabled')) != self.start_enabled.get(item.id,False)),
                'settings':item.settings,'values':item.values(config),'commands':item.commands,
                'translators':item.translators,'ui':item.ui,'compatible':not bool(item.error),
                'error':item.error or self.runtime.errors.get(item.id,'') or registry.errors.get(item.id,''),'path':str(item.path),
                **({'bundled_update_version':registry.bundled_updates[item.id]}
                   if item.id in registry.bundled_updates else {}),
                **item.display(locale)})
        return result

    def configure(self, params):
        with self.runtime.lifecycle_lock:
            return self._configure(params)

    def _configure(self, params):
        owner = params['plugin_id']
        values = dict(params['values'])
        if owner == 'renpylens.engine_adapters' and 'engine' in values:
            engine, enabled = values.pop('engine'), values.pop('engine_enabled', None)
            if not isinstance(engine,str) or engine not in {row['id'] for row in self.engine_options()} or not isinstance(enabled,bool):
                raise ServiceError('INVALID_ARGUMENT', 'Select an engine and its enabled state')
            saved = self.host.config.get('plugins', {}).get(owner, {})
            disabled = set(saved.get('disabled_engines', ()))
            (disabled.discard if enabled else disabled.add)(engine)
            values['disabled_engines'] = sorted(disabled)
        reason = self.disable_reason(owner)
        if reason and params['values'].get('enabled') is False:
            raise ServiceError('PLUGIN_IN_USE' if reason == 'in_use' else 'BUILTIN_PLUGIN',
                               'This plugin is required by the current configuration')
        if owner in self.host.registry.development:
            if params['values'].get('enabled') is False:
                development = self.host.components['plugin_api'].development
                if development:
                    development.unmount(owner, missing_ok=True)
                return self.host.configuration.snapshot()
            raise ServiceError('DEVELOPMENT_PLUGIN','Use the development command to reload or stop this plugin')
        if owner not in self.components and owner not in {item.id for item in self.host.registry.discover()}:
            raise ServiceError('UNKNOWN_PLUGIN', 'Plugin is not installed: '+owner)
        if params['values'].get('enabled') and self.runtime.authorize_plugin_enable:
            self.runtime.authorize_plugin_enable(owner)
        result = self._save_values(owner, values)
        definition = self.runtime.definitions.get(owner)
        item = self.components.get(owner,{})
        if definition is None and not item:
            from .external import external_definition
            manifest = next(row for row in self.host.registry.discover() if row.id == owner)
            definition = external_definition(manifest,self.host.registry,self.host.config,data_barrier=True)
        foundational = definition.restart_required if definition else item.get('restart_required',bool(item))
        if not foundational:
            self.reload(owner)
        if owner in FEATURE_PLUGIN_IDS and values.get('enabled') is False:
            session = (getattr(self.host, 'gameplay', None) or {}).get('session')
            if session:
                result = dict(result, game_hook=dict(session.hook_cleanup_status(), effect='capability_disabled'))
        return result

    def _save_values(self, owner, values):
        snapshot = self.host.configuration.snapshot()
        plugins = deepcopy(snapshot['values'].get('plugins',{}))
        plugins[owner] = {**plugins.get(owner,{}), **values}
        fields = {'plugins':plugins,'plugins_revision':snapshot['values'].get('plugins_revision',0)+1}
        if self.runtime.states.get(self.runtime.selected.get('settings')) == 'ready' and self.runtime.states.get('kernel.management') == 'ready':
            result = self.runtime.call('kernel.management','settings','settings.patch',
                {'fields':fields, 'expected_revision':snapshot['revision']})
        else:
            result = self.host.configuration.commit(fields, expected_revision=snapshot['revision'])
        return result

    def install(self, path, replacement=None):
        with self.runtime.lifecycle_lock:
            return self._install(path, replacement)

    def _install(self, path, replacement):
        registry, runtime = self.host.registry, self.runtime
        snapshot = self.host.configuration.snapshot()
        previous_definitions = dict(runtime.definitions)
        previous_states = dict(runtime.states)
        previous_errors = dict(runtime.errors)
        previous_registry_errors = dict(registry.errors)
        enabled = snapshot['values'].get('plugins', {})
        affected_before_reload = set()

        def activate(owner):
            if owner in REQUIRED_PLUGINS or enabled.get(owner, {}).get('enabled'):
                affected_before_reload.update(runtime.dependents(owner))
                self._reload(owner)
                for dependent in sorted(affected_before_reload):
                    if previous_states.get(dependent) == 'ready' and runtime.states.get(dependent) != 'ready':
                        raise ServiceError('PLUGIN_UPDATE_INCOMPATIBLE',
                                           runtime.errors.get(dependent) or f'Plugin unavailable: {dependent}')
            if owner in GAME_TOOL_PLUGIN_IDS:
                installed = {'installation':'installed'}
                if owner not in enabled:
                    installed['enabled'] = False
                self._save_values(owner, installed)
            elif owner not in enabled:
                plugins = deepcopy(enabled)
                plugins[owner] = {'enabled':False}
                self.host.configuration.commit({'plugins':plugins}, expected_revision=snapshot['revision'])

        def restore(owner):
            affected = runtime.dependents(owner) | affected_before_reload
            if owner in previous_definitions:
                runtime.definitions[owner] = previous_definitions[owner]
            else:
                runtime.definitions.pop(owner, None)
            order = runtime.resolve(isolate=True)
            affected |= runtime.dependents(owner)
            for dependent in affected:
                if previous_states.get(dependent) != 'ready':
                    for values, previous in ((runtime.states, previous_states), (runtime.errors, previous_errors),
                                             (registry.errors, previous_registry_errors)):
                        if dependent in previous:
                            values[dependent] = previous[dependent]
                        else:
                            values.pop(dependent, None)
                    if dependent in runtime.definitions:
                        runtime.changed(dependent)
            for dependent in order:
                if (dependent in affected and previous_states.get(dependent) == 'ready'
                        and runtime.states.get(dependent) != 'ready'):
                    runtime._activate(dependent)

        owner = registry.install(path, activate=activate, restore=restore, replacement=replacement)
        registry.bundled_updates.pop(owner, None)
        return self.list()

    def directory(self):
        root = self.host.registry.root
        root.mkdir(parents=True, exist_ok=True)
        return {'path':str(root)}

    def documentation(self, locale):
        from application_paths import resource_path
        name = 'plugin-quickstart'+('.zh-CN' if locale.startswith('zh') else '')+'.html'
        path = resource_path('assets','plugin_development','docs',name)
        if not path.is_file(): raise ServiceError('DOCUMENTATION_MISSING','Bundled plugin documentation is missing')
        return {'path':str(path)}

    def uninstall(self, owner):
        from .runtime import PluginRuntime
        runtime, registry = self.runtime, self.host.registry
        if owner in registry.development:
            raise ServiceError('DEVELOPMENT_PLUGIN','Stop development to remove this mount')
        with runtime.lifecycle_lock:
            definition = runtime.definitions.get(owner)
            if owner in NATIVE_PLUGIN_IDS or owner in self.components or (definition and definition.builtin):
                raise ServiceError('BUILTIN_PLUGIN', 'Built-in modules cannot be uninstalled')
            registry.uninstall_path(owner)  # Validate the registered directory before changing configuration.
            values = self.host.configuration.snapshot()['values']
            services = sorted({name for bindings in (values.get('plugin_service_bindings',{}), values.get('plugin_pending_bindings') or {})
                               for name,provider in bindings.items() if provider == owner})
            if services:
                raise ServiceError('PLUGIN_IN_USE', 'The plugin is selected for services: '+', '.join(services),
                                   {'services':services})
            dependents = sorted(runtime.dependents(owner) - {owner}) if definition else []
            if dependents:
                raise ServiceError('PLUGIN_IN_USE', 'Other modules depend on this plugin: '+', '.join(dependents),
                                   {'plugins':dependents})
            scope = runtime.scopes.get(owner)
            if definition and definition.restart_required and scope and not scope.closed:
                raise ServiceError('RESTART_REQUIRED', 'Disable this plugin and restart before uninstalling it')
            prospective = [item for key,item in runtime.definitions.items() if key != owner]
            PluginRuntime(prospective, bindings=runtime.bindings).resolve(isolate=True)
            runtime.check_cleanup({owner}, dependencies=True)
            was_ready = runtime.states.get(owner) == 'ready'
            registry.stop(owner)
            removed = {'enabled':False}
            if owner in GAME_TOOL_PLUGIN_IDS:
                removed.update(installation='removed', official_files=None)
            try:
                registry.uninstall(owner, removed=lambda: self._save_values(owner, removed))
            except Exception:
                if was_ready:
                    self._reload(owner)
                raise
            registry.bundled_updates.pop(owner, None)
            runtime.definitions.pop(owner,None)
            runtime.states.pop(owner,None)
            runtime.errors.pop(owner,None)
            runtime.scopes.pop(owner,None)
            registry.errors.pop(owner,None)
            runtime.resolve(isolate=True)
            return self.list()

    def reload(self, owner=None):
        with self.runtime.lifecycle_lock:
            return self._reload(owner)

    def _reload(self, owner=None):
        from .external import external_definition
        runtime = self.runtime
        manifests = {item.id:item for item in self.host.registry.discover(force=True)}
        owners = [owner] if owner else [key for key in manifests
            if not runtime.definitions.get(key) or not runtime.definitions[key].restart_required]
        for key in owners:
            definition = runtime.definitions.get(key)
            manifest = manifests.get(key)
            if definition and definition.restart_required:
                raise ServiceError('RESTART_REQUIRED','The plugin will change after a restart')
            item = self.components.get(key)
            if item and item.get('restart_required',True):
                raise ServiceError('RESTART_REQUIRED','The plugin will change after a restart')
            if manifest is None and not item:
                raise ServiceError('UNKNOWN_PLUGIN','Plugin is not installed: '+key)
            enabled = key in REQUIRED_PLUGINS or key in self.host.registry.development or bool(self.host.config.get('plugins',{}).get(key,{}).get('enabled',bool(item)))
            if manifest and manifest.error and enabled: raise ServiceError('INVALID_MANIFEST',manifest.error)
            config=self.host.components['plugin_api'].development.config_for(key,self.host.config) if key in self.host.registry.development else self.host.config
            if item and enabled:
                from .bootstrap import bundled_definition
                candidate = bundled_definition(self.host, item)
            else:
                candidate = external_definition(manifest,self.host.registry,config,data_barrier=True) if manifest else None
            if candidate and candidate.restart_required:
                raise ServiceError('RESTART_REQUIRED','The plugin will change after a restart')
            from .runtime import PluginRuntime
            prospective = {name:definition for name,definition in runtime.definitions.items() if name != key}
            if enabled: prospective[key] = candidate
            probe = PluginRuntime(prospective.values(),bindings=runtime.bindings)
            probe.resolve(isolate=True)
            if key in probe.resolution_errors:
                error = probe.resolution_errors[key]
                if runtime.states.get(key) != 'ready': runtime.fail(key,error)
                raise error
            affected = runtime.dependents(key) | probe.dependents(key)
            runtime.check_cleanup(affected, dependencies=True)
            runtime.stop_plugins(affected)
            runtime.definitions.pop(key,None)
            if enabled: runtime.definitions[key] = candidate
            order = runtime.resolve(isolate=True)
            for plugin,error in runtime.resolution_errors.items():
                if plugin in affected: runtime.fail(plugin,error)
            if not enabled:
                runtime.states[key] = 'stopped'
                runtime.errors.pop(key,None)
                self.host.registry.errors.pop(key,None)
                runtime.changed(key)
            activation_error, blocked = None, set()
            for plugin in order:
                if plugin not in affected or plugin in blocked: continue
                try: runtime._activate(plugin)
                except Exception as error:
                    blocked.update(runtime.dependents(plugin))
                    runtime.fail(plugin,error)
                    if activation_error is None: activation_error = error
                else: self.host.registry.errors.pop(plugin,None)
            if activation_error is not None: raise activation_error
        return self.list()
