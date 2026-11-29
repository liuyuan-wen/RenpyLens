"""Capability-scoped UI operations shared by built-in rendering and plugin windows."""
from copy import deepcopy
from plugin_manager import PluginRegistry
from renpylens_sdk.ui import validate_inputs, validate_value
from renpylens_sdk import entry_id
import secrets
import threading

class PluginUIService:
    def __init__(self, *, settings, tasks, workbench, media, host_call, plugin_registry=None):
        self.plugin_registry = plugin_registry or PluginRegistry()
        self.settings, self.config, self.tasks = settings, settings.values, tasks
        self.workbench, self.media = workbench, media
        self.host_call = host_call
        self.cache = workbench.cache
        self.pages = {}
        self.page_contexts = {}
        self.requests = {}
        self.request_lock = threading.RLock()

    def open_page(self, request):
        manifest = self.plugin_registry.require(self.config, request['plugin_id'])
        page = next((p for kind in ('pages','windows','panels') for p in manifest.ui.get(kind, []) if p['id'] == request['page_id'] and 'entry' in p), None)
        if page is None:
            raise ValueError('Plugin page is not declared')
        token = secrets.token_urlsafe(32)
        self.pages[token] = (manifest.id, page['id'], self.plugin_registry.generation(manifest.id))
        self.page_contexts[token] = deepcopy(request.get('context',{}))
        return {'instance':token, 'path':str(manifest.path), 'entry':page['entry']}

    def close_page(self, instance):
        with self.request_lock:
            self.pages.pop(instance, None)
            self.page_contexts.pop(instance,None)
            for (owner, _), entry in list(self.requests.items()):
                if owner == instance:
                    entry['cancel'].set()
                    if not entry['started']: self.requests.pop((owner, _))
        return None

    def close(self):
        for instance in list(self.pages): self.close_page(instance)

    def revoke(self, plugin_id):
        for instance, entry in list(self.pages.items()):
            if entry[0] == plugin_id: self.close_page(instance)

    def call(self, request):
        if 'generation' in request:
            runtime=getattr(self.plugin_registry,'runtime',None)
            if (request['generation'] != self.plugin_registry.generation(request['plugin_id']) or
                    runtime and runtime.states.get(request['plugin_id']) != 'ready'):
                raise ValueError('Plugin settings generation has expired')
        if request.get('instance'):
            expected = (request['plugin_id'], request['panel_id'], self.plugin_registry.generation(request['plugin_id']))
            if self.pages.get(request['instance']) != expected:
                raise ValueError('Plugin page instance has expired')
            runtime = getattr(self.plugin_registry,'runtime',None)
            if runtime and runtime.states.get(request['plugin_id']) != 'ready':
                raise ValueError('Plugin page instance has expired')
        if request['panel_id'] == '__settings' or request['method'] in ('settings.get', 'settings.patch', 'context.get'):
            manifest = next((item for item in self.plugin_registry.discover() if item.id == request['plugin_id'] and not item.error), None)
            if manifest is None:
                raise ValueError('Plugin unavailable')
        else:
            manifest = self.plugin_registry.require(self.config, request["plugin_id"])
        panel = next((row for kind in ("windows", "pages", "panels") for row in manifest.ui.get(kind, []) if row["id"]==request["panel_id"]), None)
        if request["panel_id"] == "__settings":
            panel = {"id":"__settings", "name":manifest.name, "capabilities":["settings.read", "settings.write"], "content":[]}
        if panel is None:
            raise ValueError("Plugin window is not declared")
        method, params = request["method"], request["params"]
        captured=self.page_contexts.get(request.get('instance'),request.get('context',{}))
        if method=='tasks.start' and captured:params={**params,'context':captured}
        capability = {"context.get": None, "settings.get":"settings.read", "settings.patch":"settings.write", "tasks.results":"commands.run", "tasks.get":"commands.run", "tasks.cancel":"commands.run", "texts.query":"texts.read","texts.locate":"texts.read","tasks.start":"commands.run",
                      "changes.preview":"changes.preview","changes.commit":"changes.write","services.call":"services.call","services.open":"services.call","services.cancel":"services.call","events.subscribe":"events.subscribe"}.get(method)
        if method == "ui.describe":
            from i18n import manager
            return {"settings":manifest.display(manager().locale)['settings'], "commands":manifest.commands, "panel":panel}
        if method == "context.get":
            from i18n import manager
            return {"plugin_id":manifest.id, "theme":self.config["ui_theme"], "locale":manager().locale, "scope":{**self.workbench.scope(),**captured}}
        if capability is None or capability not in panel.get("capabilities",[]):
            raise ValueError("Plugin did not declare this capability")
        if method == 'services.open':
            from renpylens_sdk.contracts import ServiceError
            instance = request.get('instance')
            if not instance: raise ServiceError('CONTEXT_REQUIRED', 'A page instance is required')
            request_id = secrets.token_urlsafe(24)
            with self.request_lock:
                if instance not in self.pages: raise ServiceError('REQUEST_EXPIRED','Plugin page instance has expired')
                self.requests[instance, request_id] = {'cancel':threading.Event(), 'started':False}
            return {'request_id':request_id}
        if method == 'services.cancel':
            from renpylens_sdk.contracts import ServiceError
            key = (request.get('instance'), params['request_id'])
            with self.request_lock:
                entry = self.requests.get(key)
                if entry is None: raise ServiceError('REQUEST_EXPIRED', 'Service request is no longer active')
                entry['cancel'].set()
                if not entry['started']: self.requests.pop(key)
            return None
        if method == 'services.call':
            runtime = self.plugin_registry.runtime
            from renpylens_sdk.contracts import ServiceError
            instance, request_id = request.get('instance'), params.get('request_id')
            if not instance or not request_id: raise ServiceError('CONTEXT_REQUIRED', 'A page instance and request ID are required')
            key = (instance, request_id)
            with self.request_lock:
                entry = self.requests.get(key)
                if entry is None: raise ServiceError('REQUEST_EXPIRED', 'Service request is no longer active')
                if entry['started']: raise ServiceError('DUPLICATE_REQUEST', 'Request ID is already active')
                entry['started'] = True
                signal = entry['cancel']
            def progress(value):
                if not signal.is_set() and instance in self.pages:
                    runtime.publish('plugins.progress', {'plugin_id':manifest.id, 'panel_id':request['panel_id'],
                        'instance':instance, 'request_id':request_id, 'value':value})
            try:
                return runtime.call(manifest.id,params['service'],params['method'],params.get('params',{}),
                    provider=params.get('provider'), cancel=signal, on_progress=progress,
                    generation=self.plugin_registry.generation(manifest.id))
            finally:
                with self.request_lock: self.requests.pop(key, None)
        if method == 'events.subscribe':
            if not request.get('instance') or params['name'] not in (*manifest.subscribes,*manifest.events):
                raise ValueError('Plugin did not declare this event')
            return {'name':params['name']}
        if method in ('settings.get', 'settings.patch'):
            runtime=getattr(self.plugin_registry,'runtime',None)
            api=getattr(self,'plugin_api',None)
            if api and manifest.id in self.plugin_registry.development:
                if method=='settings.patch':api.configuration(manifest.id,{'fields':params.get('fields',{})},True)
                return {'values':api.configuration(manifest.id,{})['values'],'options':{}}
            if method == 'settings.patch':
                def update(config):
                    plugins = config.get('plugins', {})
                    configuration = plugins.setdefault(manifest.id, {})
                    fields = {row['id']: row for row in manifest.settings}
                    option_fields = {**fields, **{command['id'] + ':' + field['id']:field
                        for command in manifest.commands for field in command.get('inputs', [])}}
                    patch, options = params.get('fields', {}), params.get('options', {})
                    if not isinstance(patch, dict) or patch.keys() - fields.keys() or not isinstance(options, dict) or options.keys() - option_fields.keys():
                        raise ValueError('Unknown plugin setting')
                    custom = deepcopy(configuration.get('ui_options', {}))
                    for key, values in options.items():
                        if option_fields[key]['type'] != 'managed_choice' or not isinstance(values, list) or any(not isinstance(v, str) or not v.strip() for v in values) or len(set(values)) != len(values):
                            raise ValueError('Invalid custom options')
                        custom[key] = values
                    values = {**manifest.values(config), **patch}
                    for key, value in values.items():
                        if key in fields:
                            validate_value(fields[key], value, custom.get(key, []))
                    configuration.update(settings=values, ui_options=custom)
                    return {'plugins': plugins}
                self.settings.patch(update)
            return {'values': manifest.values(self.config),
                    'options': deepcopy(self.config.get('plugins', {}).get(manifest.id, {}).get('ui_options', {}))}
        if method in ('tasks.get', 'tasks.cancel', 'tasks.results'):
            api=getattr(self,'plugin_api',None)
            task=api.tasks.get((manifest.id,self.plugin_registry.generation(manifest.id))) if api else None
            if task:return task.plugin_call(method,params,plugin_id=manifest.id,panel_id=request['panel_id'])
            return self.tasks.plugin_call(method, params, plugin_id=manifest.id, panel_id=request['panel_id'])
        if method == "texts.query":
            if type(params.get('offset',0)) is not int or params.get('offset',0) < 0 or type(params.get('limit',200)) is not int or not 1 <= params.get('limit',200) <= 2000:
                raise ValueError('Invalid page bounds')
            scope = {**self.workbench.scope(),**captured}
            return self.cache.query(scope["game_id"],scope["target_lang"],offset=params.get("offset",0),limit=params.get("limit",200),
                                    search=params.get("search",""),status=params.get("status","all"),
                                    **{key:params[key] for key in ('entry_type','association') if key in params})
        if method == "tasks.start":
            command = next((row for row in manifest.commands if row['id'] == params['command_id']), None)
            if command is None:
                raise ValueError("Plugin command is not declared")
            inputs = validate_inputs(command, params.get('inputs', {}), self.config.get('plugins', {}).get(manifest.id, {}).get('ui_options', {}))
            if command.get('scope') and getattr(self,'plugin_api',None):
                return self.plugin_api.command(manifest.id,{**params,'panel_id':request['panel_id']})
            return self.workbench.start_task("plugin",{"plugin_id":manifest.id,"panel_id":request['panel_id'],"command_id":params["command_id"], "inputs":inputs})
        if method == "texts.locate":
            scope = {**self.workbench.scope(),**captured}
            for row in self.cache.iter_scope(scope["game_id"],scope["target_lang"]):
                if row["id"] == params["id"]:
                    entry = self.cache.lookup(scope["game_id"],scope["target_lang"],id=row['id'])
                    return self.host_call("workbench.locate",{**entry,"id":params["id"]})
            raise ValueError("Text is outside the current scope")
        if method == 'changes.preview':
            return self.workbench.preview_changes(params, owner=(manifest.id, request['panel_id']))
        if method == 'changes.commit':
            return self.workbench.commit_changes(params, owner=(manifest.id, request['panel_id']))
