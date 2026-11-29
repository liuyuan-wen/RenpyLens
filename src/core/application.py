"""Desktop entrypoint: activate plugins, route commands and own shutdown."""
from __future__ import annotations

from plugin_runtime.bootstrap import HostBindings, create_runtime
from renpylens_sdk.contracts import ServiceError
from renpylens_sdk.services_generated import COMMAND_ROUTES
from plugin_runtime.bindings import BindingStore


class CommandRouter:
    def __init__(self, runtime):
        self.runtime = runtime
        self.handlers = {command:(lambda params, service=service, method=method:
            runtime.call('kernel.gateway', service, method, params))
            for command,(service,method) in COMMAND_ROUTES.items()}

    def call(self, method, params):
        if method not in self.handlers:
            raise ValueError('Unknown command: ' + method)
        return self.handlers[method](params)


class ApplicationCore:
    def __init__(self, settings=None, *, config=None, db_path=None, publish=None, host_call=None,
                 start_bridge=True, overlay_factory=None, plugin_registry=None):
        from config import load_config, save_config, normalize_config
        from plugin_manager import PluginRegistry
        from plugin_runtime.configuration import ConfigurationStore
        configuration = settings.configuration if settings else ConfigurationStore(
            normalize_config(config) if config is not None else load_config(), save_config)
        values = configuration.snapshot()['values']
        registry = plugin_registry or PluginRegistry()
        from plugin_runtime.bundled import seed, migrate_game_tools
        seed(registry, configuration)
        snapshot = configuration.snapshot()
        from copy import deepcopy
        migrated = deepcopy(snapshot['values'])
        migrate_game_tools(migrated)
        if migrated != snapshot['values']:
            configuration.commit({key:value for key,value in migrated.items()
                if value != snapshot['values'].get(key)}, expected_revision=snapshot['revision'], kernel=True)
        values = configuration.snapshot()['values']
        self.host = HostBindings(values, registry, settings,
            db_path, publish, host_call, overlay_factory, start_bridge, self)
        self.host.configuration = configuration
        self.host.bindings = BindingStore(configuration)
        self._release_configuration = configuration.subscribe(lambda event:values.update(event['fields']))
        self.closing = False
        from plugin_runtime.runtime import PluginRuntime
        self.runtime = PluginRuntime(publish=publish)
        self.host.registry.bind_runtime(self.runtime)
        self.startup_error = None
        try:
            self.runtime = create_runtime(self.host)
            self.runtime.start(isolate=True)
            self.host.bindings.confirm()
        except Exception as error:
            self.startup_error = error
            self.host.bindings.failed(error)
        self.commands = CommandRouter(self.runtime)
        self.development = None
        if not self.startup_error and self.runtime.states.get('kernel.gateway')=='ready':
            from plugin_runtime.development import DevelopmentServer
            self.development = DevelopmentServer(self.host)
            self.host.components['plugin_api'].development = self.development

    @property
    def application(self):
        """The default workflow instance, for its component-level regression suite."""
        return self.host.application

    def initial_state(self):
        if self.startup_error:
            return self.recovery_state()
        return self.dispatch('state.get', {})

    def runtime_status(self):
        from i18n import manager
        from urllib.parse import unquote
        feature_access = self.runtime.feature_access() if hasattr(self.runtime, 'feature_access') else {}
        enabled = lambda owner: self.host.config.get('plugins',{}).get(owner,{}).get('enabled',True) and feature_access.get(owner, {}).get('allowed', True)
        display = {item.id:item.display(manager().locale) for item in self.host.registry.discover()}
        contributions = {kind:[row for row in self.runtime.contributions(kind) if enabled(row['plugin_id'])]
                         for kind in ('pages','panels','toolbar','shortcuts','settings','commands','home_actions','actions','sections')}
        for kind, rows in contributions.items():
            for row in rows:
                metadata = display.get(row['plugin_id'])
                if not metadata: continue
                identity = unquote(row['id'].rsplit(':',1)[-1])
                declaration = next((item for item in metadata['ui'].get(kind,[])
                                    if item.get('id',item.get('command')) == identity),None)
                if declaration and 'name' in declaration:
                    row['label' if kind == 'shortcuts' else 'name'] = declaration['name']
                if kind == 'shortcuts': row['group'] = metadata['name']
        return {'states':dict(self.runtime.states), 'errors':dict(self.runtime.errors),
                'bindings':dict(self.runtime.selected),
                'feature_access':feature_access,
                'available':{service:{'plugin_id':owner,'generation':self.runtime.scopes[owner].generation}
                             for service,owner in self.runtime.selected.items()
                             if enabled(owner) and owner in self.runtime.providers(None,service,check_access=False)},
                'providers':{name:[definition.id for definition in self.runtime.definitions.values() if name in definition.provides]
                             for definition in self.runtime.definitions.values() for name,spec in definition.provides.items()
                             if spec.get('multiplicity') != 'many'},
                'extensions':{name:list(providers) for name,providers in self.runtime.extensions.items()},
                'pending':self.host.config.get('plugin_pending_bindings'),
                'recovery':str(self.startup_error or self.runtime.errors.get('kernel.gateway','')),
                'contributions':contributions}

    def restore_session(self):
        if self.startup_error: return None
        return self.runtime.call('kernel.gateway', 'application', 'session.restore', {})

    def recovery_state(self):
        from i18n import manager, resolve_locale
        values = self.host.config
        locale = resolve_locale(values.get('ui_language', 'auto'))
        return {'protocol_version':1, 'version':values['version'], 'settings':values,
            'games':[], 'game':None, 'scope':{'game_id':'', 'target_lang':values['target_lang'], 'generation':0},
            'task':{'id':'','state':'idle','progress':0,'total':0,'message':''},
            'status':self.runtime_status()['recovery'], 'capabilities':{'platform':'unknown','wayland':False,'overlay':False},
            'game_running':False,'game_connected':False,'overlay_visible':False,'overlay_passthrough':False,
            'game_options':{'enabled':False,'features':{}},'translation_languages':[],
            'shortcut_defaults':{},'shortcut_actions':[],'providers':[],'locale':locale,'messages':dict(manager().catalog(locale)),
            'runtime':self.runtime_status()}

    def dispatch(self, method, params):
        if self.closing and method != 'shutdown':
            raise RuntimeError('Core is shutting down')
        if method == 'shutdown':
            return self.close()
        if method == 'plugins.runtime': return self.runtime_status()
        if method == 'plugins.bindings': return self.host.bindings.stage(params['bindings'], self.runtime.definitions.values())
        if method == 'plugins.discard_bindings': return self.host.bindings.discard()
        if method == 'plugins.list': return self.host.management.list()
        if method == 'plugins.install': return self.host.management.install(params['path'], params.get('replacement'))
        if method == 'plugins.directory': return self.host.management.directory()
        if method == 'plugins.documentation': return self.host.management.documentation(params['locale'])
        if method == 'plugins.uninstall': return self.host.management.uninstall(params['plugin_id'])
        if method == 'plugins.configure': return self.host.management.configure(params)
        if method == 'plugins.reload': return self.host.management.reload(params.get('plugin_id'))
        if method == 'plugins.command': return self.host.components['plugin_api'].command(params['plugin_id'],params)
        if method == 'plugins.task': return self.host.components['plugin_api'].task(params['plugin_id'],params['task_id'])
        if method == 'plugins.cancel_task': return self.host.components['plugin_api'].task(params['plugin_id'],params['task_id'],True)
        if method == 'plugins.stop_development':
            self.host.components['plugin_api'].development.unmount(params['plugin_id'])
            return self.host.management.list()
        if self.startup_error or self.runtime.states.get('kernel.gateway') != 'ready':
            if method == 'state.get': return self.recovery_state()
            raise ServiceError('RECOVERY_REQUIRED', self.runtime_status()['recovery'])
        try:
            if method == 'translation.key_info':
                try:
                    return self.commands.call(method, params)
                finally:
                    self.runtime.recheck_feature_access()
            result = self.commands.call(method, params)
            return {**result, 'runtime':self.runtime_status()} if method == 'state.get' else result
        except ServiceError as error:
            if method == 'instance.prepare' and self.closing and error.code == 'PLUGIN_STOPPED':
                return {'closed':True}
            raise

    def native_service(self, service, method, params):
        """Route requests received on a trusted native host surface."""
        return self.runtime.call('kernel.gateway',service,method,params)

    def close(self, *, preserve_hook=False):
        if self.closing:
            return {'closed':True}
        errors = self.runtime.prepare_stop()
        if errors:
            if len(errors) == 1: raise errors[0]
            raise ExceptionGroup('Plugin save preparation failed',errors)
        self.closing = True
        if self.development:self.development.close()
        self.host.preserve_hook = preserve_hook
        errors.extend(self.runtime.close())
        self.host.registry.stop()
        self._release_configuration()
        if errors:
            raise ExceptionGroup('Plugin shutdown failed', errors)
        return {'closed':True}
