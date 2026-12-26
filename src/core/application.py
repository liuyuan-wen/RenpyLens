"""Desktop entrypoint: activate plugins, route commands and own shutdown."""
from __future__ import annotations

import time
from threading import RLock
from core import logging as journal
from plugin_runtime.bootstrap import HostBindings, create_runtime
from renpylens_sdk.contracts import ServiceError
from renpylens_sdk.services_generated import COMMAND_ROUTES
from plugin_runtime.bindings import BindingStore


_STARTUP_CALLER = 'kernel.desktop_startup'
_LIBRARY_READS = {
    'games.list': ('metadata.list_saved_games', {'with_targets': True}),
    'games.library': ('library.list', {}),
    'games.works': ('details.list', {}),
}
STARTUP_ROUTES = dict.fromkeys(_LIBRARY_READS, 'library_ready') | dict.fromkeys((
    'games.select', 'games.activate', 'games.launch', 'games.start', 'games.attach', 'games.disconnect',
), 'launch_ready')


class CommandRouter:
    def __init__(self, runtime, updates=None):
        self.runtime = runtime
        self.handlers = {command:(lambda params, service=service, method=method:
            runtime.call('kernel.gateway', service, method, params))
            for command,(service,method) in COMMAND_ROUTES.items()}
        if updates:
            self.handlers.update({'updates.online_check':lambda _:updates.online_check(),
                'updates.download_start':lambda p:updates.download_start(**p),
                'updates.status':lambda _:updates.status(), 'updates.cancel':lambda p:updates.cancel(**p)})

    def call(self, method, params):
        if method not in self.handlers:
            raise ValueError('Unknown command: ' + method)
        return self.handlers[method](params)


class ApplicationCore:
    def __init__(self, settings=None, *, config=None, db_path=None, publish=None, host_call=None,
                 start_bridge=True, overlay_factory=None, plugin_registry=None, on_startup_stage=None,
                 startup_cancel=None):
        checkpoint = time.perf_counter()
        from config import load_config, save_config, normalize_config
        from plugin_manager import PluginRegistry
        from plugin_runtime.configuration import ConfigurationStore
        configuration = settings.configuration if settings else ConfigurationStore(
            normalize_config(config) if config is not None else load_config(), save_config)
        values = configuration.snapshot()['values']
        registry = plugin_registry or PluginRegistry()
        from plugin_runtime.bundled import seed, migrate_game_tools
        checkpoint = journal.startup_step('configuration_and_registry', checkpoint)
        seed(registry, configuration)
        checkpoint = journal.startup_step('seed_plugins', checkpoint)
        snapshot = configuration.snapshot()
        from copy import deepcopy
        migrated = deepcopy(snapshot['values'])
        migrate_game_tools(migrated)
        if migrated != snapshot['values']:
            configuration.commit({key:value for key,value in migrated.items()
                if value != snapshot['values'].get(key)}, expected_revision=snapshot['revision'], kernel=True)
        values = configuration.snapshot()['values']
        checkpoint = journal.startup_step('migrate_configuration', checkpoint)
        self.host = HostBindings(values, registry, settings,
            db_path, publish, host_call, overlay_factory, start_bridge, self)
        self.host.configuration = configuration
        self.host.bindings = BindingStore(configuration)
        self._release_configuration = configuration.subscribe(lambda event:values.update(event['fields']))
        self.closing = False
        from core.updates import UpdateService
        self.updates = UpdateService(values['version'], publish=publish, activity=self._update_activity)
        from plugin_runtime.runtime import PluginDefinition, PluginRuntime
        self.runtime = PluginRuntime(publish=publish)
        self.host.registry.bind_runtime(self.runtime)
        self.startup_error = None
        self._startup_stages = set()
        self._startup_stage_callback = on_startup_stage
        try:
            checkpoint = journal.startup_step('host_bindings', checkpoint)
            self.runtime = create_runtime(self.host)
            self.runtime.operation_guard = self.updates.guard
            if on_startup_stage:
                self.runtime.add(PluginDefinition(_STARTUP_CALLER, builtin=True,
                    optional_requires=('store.library', 'library', 'session')))
            checkpoint = journal.startup_step('create_runtime', checkpoint)
            self.runtime.start(isolate=True, first=(_STARTUP_CALLER,),
                               on_ready=(lambda _: self.advance_startup()) if on_startup_stage else None,
                               cancel=startup_cancel)
            checkpoint = journal.startup_step('activate_plugins', checkpoint)
            self.host.bindings.confirm()
        except Exception as error:
            self.startup_error = error
            self.host.bindings.failed(error)
        self.commands = CommandRouter(self.runtime, self.updates)
        self.development = None
        self._development_lock = RLock()
        self._release_development = None
        if not self.startup_error and self.runtime.states.get('kernel.gateway')=='ready':
            self._release_development = configuration.subscribe(self._reconcile_development)
            self._reconcile_development()

        journal.startup_step('finalize_application' if not self.startup_error else 'startup_recovery', checkpoint)

    def _reconcile_development(self, event=None):
        key = 'plugin_development_enabled'
        if event is not None and key not in event['fields']:
            return
        with self._development_lock:
            if self.closing:
                return
            # Honor queued revocations even if a newer revision already re-enabled access.
            enabled = (event['fields'] if event else self.host.configuration.snapshot()['values']).get(key)
            if enabled is not True:
                self._stop_development()
            elif self.host.configuration.snapshot()['values'].get(key) is True:
                self._start_development()

    def _start_development(self):
        from plugin_runtime.development import DevelopmentServer
        if self.development and self.development.closed.is_set():
            self._stop_development()
        if self.development is None:
            server = DevelopmentServer(self.host, autostart=False)
            self.development = self.host.components['plugin_api'].development = server
            try:
                server.start()
            except BaseException:
                self._stop_development()
                raise

    def _stop_development(self):
        if self.development:
            self.development.close()
            self.development = self.host.components['plugin_api'].development = None

    def advance_startup(self, *, handoff_complete=False):
        if (not self._startup_stage_callback or self.startup_error
                or self.runtime.states.get(_STARTUP_CALLER) != 'ready'):
            return

        def services_ready(*services):
            return all(self.runtime.states.get(self.runtime.selected.get(service)) == 'ready'
                       for service in services)

        def announce(stage):
            self._startup_stages.add(stage)
            self._startup_stage_callback(self, stage)

        stock_library = self.runtime.selected.get('library') == 'renpylens.library'
        library_ready = services_ready('store.library', 'kernel.data_ready') if stock_library else services_ready('library')
        if 'library_ready' not in self._startup_stages and library_ready:
            announce('library_ready')
        if ('launch_ready' in self._startup_stages
                or not services_ready('engines', 'session', 'library', 'translation.live',
                                      'translation.presentation', 'application')):
            return
        if self.host.config.get('translation_engine') == 'builtin' and not services_ready('builtin.channel'):
            return
        session = (getattr(self.host, 'gameplay', None) or {}).get('session')
        listener = getattr(session.server, '_thread', None) if session else None
        if not listener or not listener.is_alive():
            return
        from application_paths import session_path
        if handoff_complete or not session_path().is_file():
            announce('launch_ready')

    def dispatch_startup(self, method, params):
        if self.closing or self.startup_error or STARTUP_ROUTES.get(method) not in self._startup_stages:
            raise ServiceError('SERVICE_UNAVAILABLE', 'Startup stage is unavailable')
        if (method in _LIBRARY_READS and
                self.runtime.selected.get('library') == 'renpylens.library'):
            operation, values = _LIBRARY_READS[method]
            return self.runtime.call(_STARTUP_CALLER, 'store.library', operation, values)
        service, operation = COMMAND_ROUTES[method]
        return self.runtime.call(_STARTUP_CALLER, service, operation, params)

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
        if self.updates.blocked: return None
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
        if method.startswith('__desktop.'):
            raise ServiceError('UNKNOWN_METHOD', 'Desktop internal command')
        if self.closing and method != 'shutdown':
            raise RuntimeError('Core is shutting down')
        if method == 'shutdown':
            return self.close()
        if method == 'games.hook_status':
            session = (getattr(self.host, 'gameplay', None) or {}).get('session')
            return session.hook_cleanup_status() if session else dict(game_id='', hook_state='no_game', command='games.uninstall_bridge')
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
            server = self.development
            if server is None:
                raise ServiceError('HOST_UNAVAILABLE', 'Local Plugin Development is disabled')
            server.unmount(params['plugin_id'])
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
        self.updates.close()
        errors = self.runtime.prepare_stop()
        if errors:
            if len(errors) == 1: raise errors[0]
            raise ExceptionGroup('Plugin save preparation failed',errors)
        self.closing = True
        if self._release_development:
            self._release_development()
        with self._development_lock:
            try:
                self._stop_development()
            except Exception as error:
                errors.append(error)
        self.host.preserve_hook = preserve_hook
        errors.extend(self.runtime.close())
        self.host.registry.stop()
        self._release_configuration()
        if errors:
            raise ExceptionGroup('Plugin shutdown failed', errors)
        return {'closed':True}

    def _update_activity(self):
        state = self.initial_state()
        session = (getattr(self.host, 'gameplay', None) or {}).get('session')
        live = (getattr(self.host, 'gameplay', None) or {}).get('translation')
        bridge = getattr(getattr(session, 'state', None), 'bridge', None)
        return {'game_connected':state.get('game_connected',False) or bool(bridge and bridge.connected),
                'task_running':state.get('task',{}).get('state') in ('running','cancelling') or
                    bool(live and live.foreground_translation_pending.is_set())}
