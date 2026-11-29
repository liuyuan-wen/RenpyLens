"""Authenticated local authoring connection; mounts are process-lifetime overlays."""
from copy import deepcopy
import json
import os
from pathlib import Path
import secrets
import socket
import threading

from renpylens_sdk.contracts import PROTOCOL, ServiceError, validate
from renpylens_sdk.developer import check_plugin
from renpylens_sdk.rpc import RpcPeer, receive, send
from renpylens_sdk.ui import validate_value
from .diagnostics import diagnostics


class DevelopmentServer:
    def __init__(self, host):
        self.host, self.mounts = host, {}
        self.lock = threading.RLock()
        self.closed = threading.Event()
        self.peers = set()
        self.listener = socket.socket()
        self.listener.bind(('127.0.0.1',0))
        self.listener.listen(8)
        self.listener.settimeout(.2)
        self.token = secrets.token_urlsafe(32)
        self.path = host.registry.config_dir/'plugin-development.json'
        self.path.parent.mkdir(parents=True,exist_ok=True)
        self.descriptor = {'port':self.listener.getsockname()[1],'token':self.token,'protocol':PROTOCOL,
            'host_version':host.config['version'],'pid':os.getpid()}
        self.path.write_text(json.dumps(self.descriptor),encoding='utf-8')
        os.chmod(self.path,0o600)
        self.release_logs = diagnostics.subscribe(self.log)
        self.thread = threading.Thread(target=self.accept,name='plugin-development',daemon=True)
        self.thread.start()

    def accept(self):
        while not self.closed.is_set():
            try:connection,_ = self.listener.accept()
            except socket.timeout:continue
            except OSError:return
            threading.Thread(target=self.connection,args=(connection,),daemon=True,name='plugin-developer').start()

    def connection(self, connection):
        peer = None
        try:
            connection.settimeout(5)
            hello = receive(connection)
            if hello.get('protocol')!=PROTOCOL or not secrets.compare_digest(str(hello.get('token','')),self.token):
                raise ServiceError('AUTHENTICATION','Invalid development connection')
            send(connection,{'protocol':PROTOCOL,'host_version':self.host.config['version']})
            connection.settimeout(None)
            ready=threading.Event()
            def dispatch(method, params):
                ready.wait()
                return self.dispatch(peer,method,params)
            peer=RpcPeer(connection,dispatch)
            ready.set()
            self.peers.add(peer)
            peer.closed.wait()
        except (OSError,EOFError,ValueError,ServiceError):pass
        finally:
            if peer:
                self.peers.discard(peer)
                for owner,row in list(self.mounts.items()):
                    if row['peer'] is peer:
                        try:self.unmount(owner)
                        except Exception as error:
                            diagnostics.exception('plugins','plugin.dev_cleanup_failed',error,plugin_id=owner)
                peer.close()
            connection.close()

    def dispatch(self, peer, method, params):
        if method=='inspect':return self.host.components['plugin_api'].describe()
        if method=='mount':return self.mount(peer,Path(params['directory']),params.get('replace',False))
        owner=params.get('plugin_id','')
        if owner not in self.mounts or self.mounts[owner]['peer'] is not peer:
            raise ServiceError('RESOURCE_OWNER','This connection does not own the development mount')
        if method=='unmount':return self.unmount(owner)
        if method=='reload':
            # All syntax and manifest checks finish before stopping the active generation.
            check_plugin(self.host.registry.development[owner].path)
            from plugin_manager import read_manifest
            manifest=read_manifest(self.host.registry.development[owner].path)
            if manifest.id!=owner:raise ServiceError('INVALID_MANIFEST','Plugin ID changed; stop and mount again')
            from .external import requires_restart
            if requires_restart(manifest):raise ServiceError('RESTART_REQUIRED','Development mounts must support hot reload')
            self.prepare(owner)
            self.host.registry.development[owner]=manifest
            return self.host.management.reload(owner)
        if method=='command':return self.host.components['plugin_api'].command(owner,params)
        if method=='task':return self.host.components['plugin_api'].task(owner,params['task_id'],params.get('cancel',False))
        raise ServiceError('UNKNOWN_METHOD','Unknown development operation')

    def mount(self, peer, directory, replace=False):
        from plugin_manager import read_manifest
        from .external import requires_restart
        directory=directory.expanduser().resolve()
        check_plugin(directory)
        manifest=read_manifest(directory)
        if manifest.error:raise ServiceError('INVALID_MANIFEST',manifest.error)
        if requires_restart(manifest):raise ServiceError('RESTART_REQUIRED','Development mounts must support hot reload')
        owner=manifest.id
        from .feature_packages import NATIVE_PLUGIN_IDS
        if owner in NATIVE_PLUGIN_IDS or owner in self.host.management.components:
            raise ServiceError('RESERVED_PLUGIN', 'Use the official source workflow for bundled components')
        runtime=self.host.registry.runtime
        self.prepare(owner)
        with runtime.lifecycle_lock,self.lock:
            if owner in self.mounts:raise ServiceError('PLUGIN_CONFLICT','Plugin is already mounted for development')
            installed=next((row for row in self.host.registry.discover() if row.id==owner),None)
            if installed and not replace:raise ServiceError('PLUGIN_CONFLICT','Plugin is installed; use --replace to temporarily replace it')
            definition=runtime.definitions.get(owner)
            if definition and (definition.builtin or definition.restart_required):
                raise ServiceError('RESTART_REQUIRED','This installed plugin cannot be temporarily replaced')
            runtime.check_cleanup({owner},dependencies=True)
            self.mounts[owner]={'peer':peer,'installed':installed,'definition':definition}
            self.host.registry.development[owner]=manifest
            try:self.host.management.reload(owner)
            except Exception as error:
                # Retain a failed mount so authors can fix activation errors and retry.
                diagnostics.exception('plugins','plugin.dev_activation_failed',error,plugin_id=owner)
                return {'plugin_id':owner,'state':'failed','error':str(error)}
            return {'plugin_id':owner,'state':runtime.states[owner],'error':''}

    def prepare(self, owner):
        # Ask the existing views to flush before acquiring lifecycle locks:
        # saving a form may itself need to call a plugin service.
        if self.host.host_call:
            self.host.host_call('plugins.prepare',{'plugin_id':owner})

    def unmount(self, owner, *, prepare=True):
        runtime=self.host.registry.runtime
        if prepare:self.prepare(owner)
        with runtime.lifecycle_lock,self.lock:
            if owner not in self.mounts:raise ServiceError('UNKNOWN_PLUGIN','Development mount is unavailable')
            runtime.check_cleanup({owner},dependencies=True)
            affected=runtime.dependents(owner)
            runtime.stop_plugins({owner})
            row=self.mounts.pop(owner)
            self.host.registry.development.pop(owner,None)
            if row['installed'] and row['installed'].enabled(self.host.config):
                # Keep the dependency graph until reload replaces the definition,
                # so strong consumers resume with the installed generation.
                self.host.management.reload(owner)
            else:
                runtime.definitions.pop(owner,None)
                runtime.states[owner]='stopped'
                runtime.errors.pop(owner,None)
                order=runtime.resolve(isolate=True)
                for key,error in runtime.resolution_errors.items():
                    if key in affected:runtime.fail(key,error)
                for key in order:
                    if key in affected:
                        try:runtime._activate(key)
                        except Exception as error:runtime.fail(key,error)
                runtime.changed(owner)
            try:row['peer'].notify('stopped',{'plugin_id':owner})
            except OSError:pass
            return {'plugin_id':owner,'stopped':True}

    def configuration(self, owner, params, patch=False):
        with self.lock:
            root=self.host.registry.config_dir/'plugin_development'/owner
            path=root/'settings.json'
            snapshot=json.loads(path.read_text('utf-8')) if path.is_file() else {'values':{},'revision':0}
            manifest=self.host.registry.development[owner]
            game_id=params.get('game_id','')
            settings=snapshot['values']
            values=deepcopy(settings.get('games',{}).get(game_id,{}) if game_id else {
                **{row['id']:row.get('default','') for row in manifest.settings},**settings})
            if patch:
                if params.get('expected_revision',snapshot['revision'])!=snapshot['revision']:
                    raise ServiceError('CONFIG_CONFLICT','Plugin settings changed')
                values.update(params['fields'])
                if game_id:
                    if manifest.game_settings_schema:validate(values,manifest.game_settings_schema)
                    settings.setdefault('games',{})[game_id]=values
                else:
                    fields={row['id']:row for row in manifest.settings}
                    if params['fields'].keys()-fields.keys():raise ServiceError('INVALID_ARGUMENT','Unknown plugin setting')
                    for key,value in params['fields'].items():validate_value(fields[key],value)
                    settings.update(params['fields'])
                snapshot['revision']+=1
                root.mkdir(parents=True,exist_ok=True)
                stage=path.with_suffix('.tmp')
                stage.write_text(json.dumps(snapshot,ensure_ascii=False),encoding='utf-8')
                stage.replace(path)
                self.host.components['plugin_api'].context.emit('plugin.config.changed',{
                    'plugin_id':owner,'game_id':game_id,'revision':snapshot['revision']})
            return {'values':values,'revision':snapshot['revision']}

    def config_for(self, owner, config):
        config=deepcopy(config)
        config.setdefault('plugins',{})[owner]={'enabled':True,'settings':self.configuration(owner,{})['values']}
        return config

    def log(self, event):
        row=self.mounts.get(event.get('plugin_id'))
        if row:
            try:row['peer'].notify('log',json.loads(diagnostics.redact(json.dumps(event,ensure_ascii=False))))
            except OSError:pass

    def close(self):
        failures=[]
        for owner in list(self.mounts):
            try:self.unmount(owner,prepare=False)
            except Exception as error:failures.append(error)
        self.closed.set()
        self.listener.close()
        self.release_logs()
        for peer in list(self.peers):peer.close()
        self.thread.join(timeout=1)
        try:
            if json.loads(self.path.read_text('utf-8')).get('token')==self.token:self.path.unlink()
        except FileNotFoundError:pass
        if failures:raise ExceptionGroup('Development plugins could not stop',failures)
