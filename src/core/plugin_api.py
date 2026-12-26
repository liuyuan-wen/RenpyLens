"""Host-owned configuration, command tasks and interaction for every plugin."""
from copy import deepcopy
import threading
import uuid

from core.tasks import TaskService, TaskCancelled
from plugin_host import HostServices
from plugin_runtime.feature_packages import NATIVE_PLUGIN_IDS
from renpylens_sdk.contracts import ServiceError, call_identity, CallIdentity, validate
from renpylens_sdk.authoring_services import CATALOG, SERVICES
from renpylens_sdk.services_generated import SERVICES as HOST_SERVICES
from renpylens_sdk.ui import validate_inputs, validate_value


class PluginAPI:
    def __init__(self,host,context):
        self.host,self.context=host,context
        self.tasks={}
        self.history={}
        self.lock=threading.RLock()
        self.development=None
        self.saved_plugins=deepcopy(host.configuration.snapshot()['values'].get('plugins',{}))
        context.defer(host.configuration.subscribe(self.configuration_changed))

    def configuration_changed(self,event):
        current=deepcopy(self.host.configuration.snapshot()['values'].get('plugins',{}))
        previous,self.saved_plugins=self.saved_plugins,current
        for owner in current.keys()|previous.keys():
            old=previous.get(owner,{}).get('settings',{})
            new=current.get(owner,{}).get('settings',{})
            if old==new:continue
            games=old.get('games',{}).keys()|new.get('games',{}).keys()
            for game_id in ['',*(key for key in games if old.get('games',{}).get(key)!=new.get('games',{}).get(key))]:
                self.context.emit('plugin.config.changed',{'plugin_id':owner,'game_id':game_id,'revision':event['revision']})

    def owner(self):
        identity=call_identity.get()
        if identity is None:raise ServiceError('CONTEXT_REQUIRED','A plugin caller is required')
        return identity.plugin_id

    def manifest(self,owner):
        return self.host.registry.require(self.host.config,owner)

    def configuration(self,owner,params,patch=False):
        manifest=next((row for row in self.host.registry.discover() if row.id==owner and not row.error),None)
        if manifest is None:raise ServiceError('UNKNOWN_PLUGIN','Plugin is unavailable')
        development = self.development
        if development and owner in development.mounts:
            return development.configuration(owner,params,patch)
        game_id=params.get('game_id','')
        for attempt in range(2):
            snapshot=self.host.configuration.snapshot()
            plugins=deepcopy(snapshot['values'].get('plugins',{}))
            own=plugins.setdefault(owner,{}).setdefault('settings',{})
            values=deepcopy(own.get('games',{}).get(game_id,{}) if game_id else manifest.values(snapshot['values']))
            if not patch:return {'values':values,'revision':snapshot['revision']}
            fields=params['fields']
            if game_id:
                values.update(fields)
                if manifest.game_settings_schema:validate(values,manifest.game_settings_schema)
                own.setdefault('games',{})[game_id]=values
            else:
                definitions={row['id']:row for row in manifest.settings}
                if fields.keys()-definitions.keys():raise ServiceError('INVALID_ARGUMENT','Unknown plugin setting')
                custom=plugins[owner].get('ui_options',{})
                for key,value in fields.items():validate_value(definitions[key],value,custom.get(key,[]))
                own.update(fields)
                values.update(fields)
            try:
                expected=params.get('expected_revision',snapshot['revision'])
                result=self.host.configuration.commit({'plugins':plugins},expected_revision=expected)
            except ServiceError as error:
                if error.code!='CONFIG_CONFLICT' or attempt or 'expected_revision' in params:raise
                continue
            return {'values':values,'revision':result['revision']}

    def snapshot(self):
        workflow=self.host.components.get('workbench')
        live=self.host.components.get('translation')
        scope=workflow.scope() if workflow else {'game_id':'','target_lang':self.host.config['target_lang'],'generation':0}
        return {'scope':scope,'text':deepcopy(getattr(live,'current_text',{}))}

    def shortcuts(self, owner):
        from shortcuts import resolve_shortcuts
        bindings=resolve_shortcuts(self.host.config)
        return {row['id']:bindings.get('plugin:'+owner+':'+row['id'],row.get('keys',''))
                for row in self.manifest(owner).ui.get('shortcuts',[])}

    def describe(self):
        runtime = self.context.runtime
        contracts = {}
        catalog = dict(CATALOG['services'])
        for owner, definition in runtime.definitions.items():
            for name, contract in definition.provides.items():
                if name in SERVICES:
                    contracts[name] = SERVICES[name]
                elif not definition.builtin and owner not in NATIVE_PLUGIN_IDS and name not in HOST_SERVICES:
                    contracts[name] = contract
                    catalog[name] = {'title': name, 'audience': 'business', 'context': 'application',
                                     'lifecycle': 'generation', 'custom': True}
        providers={name:runtime.providers(None,name) for name in catalog}
        return {'catalog':{**CATALOG, 'services': catalog},'services':providers,
                'provider_versions':{name:{owner:runtime.definitions[owner].provides[name].get('version','1.0.0') for owner in owners} for name,owners in providers.items()},
                'contracts':contracts,
                'host_version':self.host.config['version']}

    def command(self,owner,params):
        manifest=self.manifest(owner)
        command=next((row for row in manifest.commands if row['id']==params['command_id']),None)
        if command is None:raise ServiceError('UNKNOWN_COMMAND','Command is not declared')
        workflow=self.host.components.get('workbench')
        if workflow is None:raise ServiceError('SERVICE_UNAVAILABLE','Workbench services are unavailable')
        requested=params.get('context',{})
        kind=command.get('scope','workbench')
        initial=workflow.scope()
        scope={**initial,**{key:requested[key] for key in ('game_id','target_lang') if key in requested}}
        if kind=='application':scope['game_id']=''
        if kind!='application' and not scope['game_id']:raise ServiceError('CONTEXT_REQUIRED','Select a game for this command')
        sources=requested.get('sources',[])
        current=requested.get('source',sources[0] if sources else workflow.translation.last_displayed_data.get('what',''))
        if 'source' in requested and not sources:sources=[current]
        if kind=='text' and not current:raise ServiceError('CONTEXT_REQUIRED','Select a text for this command')
        inputs=validate_inputs(command,params.get('inputs',{}),self.host.config.get('plugins',{}).get(owner,{}).get('ui_options',{}))
        generation=self.host.registry.generation(owner)
        key=(owner,generation)
        with self.lock:
            tasks=self.tasks.get(key)
            if tasks is None:
                def publish(name,payload):
                    if name=='task':
                        self.history[owner,generation,payload['id']]=payload
                        event={'plugin_id':owner,'task':payload}
                        self.context.emit('plugin.task.changed',event)
                        self.context.runtime.publish('plugin.task',event)
                tasks=self.tasks[key]=TaskService(publish)
                plugin_scope=self.context.runtime.scopes[owner]
                plugin_scope.before_stop(lambda:tasks.cancel(reason='plugin_stopped'))
                def close():
                    tasks.close()
                    self.tasks.pop(key,None)
                    for entry in list(self.history):
                        if entry[:2]==key:self.history.pop(entry,None)
                plugin_scope.defer(close)
        config=deepcopy(self.host.config)
        config['target_lang']=scope['target_lang']
        development = self.development
        if development and owner in development.mounts:config=development.config_for(owner,config)
        fixed='game_id' in requested
        def operation(task):
            from request_policy import RequestOptions, RequestQuota
            quota=RequestQuota(config.get('bulk_translate_rpm',60),workflow.translation.foreground_translation_pending)
            options=RequestOptions(plugin_registry=self.host.registry,cancel_event=task.cancelled,quota=quota,priority='background',purpose='plugin')
            repository=task.retain(workflow.repository(scope)) if scope['game_id'] else None
            token=repository.scope_token() if repository else None
            valid=lambda:not task.cancelled.is_set() and (fixed or kind=='application' or workflow.scope()==initial) and (not repository or repository.scope_token()==token)
            services=task.retain(HostServices(config,registry=self.host.registry,game_id=scope['game_id'],
                game_title=repository.get_game_title(scope['game_id']) if repository else '',cache=repository,
                current_source=current,full_scan=(lambda cancel:workflow.scan(task,repository)) if repository else None,
                media=workflow.media if repository else None,valid=valid,cancel=task.cancelled,options=options,
                ui=lambda method,p:workflow._plugin_ui(task,method,p)))
            services.current_sources=sources or ([current] if current else [])
            services.current_ids = requested.get('ids', [])
            context_id=uuid.uuid4().hex
            identity=CallIdentity(owner,generation)
            with workflow.state_lock:workflow._command_contexts[context_id]=(identity,services)
            try:
                return self.host.registry.invoke(manifest,'command',{'command_id':command['id'],'context':{
                    **services.metadata(manifest),'inputs':inputs,'command_context':context_id,
                    'selection':sources or ([current] if current else [])}},handler=services.handle,cancel=task.cancelled)
            except ServiceError as error:
                if error.code == 'CANCELLED':
                    raise TaskCancelled() from error
                raise
            finally:
                with workflow.state_lock:workflow._command_contexts.pop(context_id,None)
        return tasks.start('plugin',scope,operation,plugin_id=owner,panel_id=params.get('panel_id',''),command_id=command['id'],fixed_context=fixed)

    def task(self,owner,task_id,cancel=False):
        generation=self.host.registry.generation(owner)
        tasks=self.tasks.get((owner,generation))
        if tasks is None:raise ServiceError('RESOURCE_EXPIRED','Plugin task has expired')
        if tasks.state['id']!=task_id:
            result=self.history.get((owner,generation,task_id))
            if result is not None:return deepcopy(result)
            raise ServiceError('RESOURCE_EXPIRED','Plugin task has expired')
        return tasks.inspect(task_id,cancel=cancel)

    def ui(self,params):
        if self.host.host_call is None:raise ServiceError('CONTEXT_REQUIRED','Host interaction is unavailable')
        return self.host.host_call('ui.choose_file',params)

    def close(self):
        for tasks in list(self.tasks.values()):tasks.cancel(reason='shutdown')
        for tasks in list(self.tasks.values()):tasks.close()
