"""Authenticated local authoring connection; mounts are process-lifetime overlays."""
from copy import deepcopy
import json
import hashlib
import re
import shutil
import tempfile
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
from .private_descriptor import remove_owned_descriptor, write_private_descriptor


class DevelopmentServer:
    def __init__(self, host, *, autostart=True):
        self.host, self.mounts = host, {}
        self.lock = threading.RLock()
        self.closed = threading.Event()
        self.peers = set()
        self.pending = set()
        self.sequences = {}
        self.log_lock = threading.RLock()
        self.listener = socket.socket()
        self.path = host.registry.config_dir/'plugin-development.json'
        self.instance_id = secrets.token_hex(16)
        self.token = secrets.token_urlsafe(32)
        diagnostics.register_secrets({'token': self.token})
        self.thread = threading.Thread(target=self.accept, name='plugin-development', daemon=True)
        self.release_logs = diagnostics.subscribe(self.log)
        try:
            self.listener.bind(('127.0.0.1', 0))
            self.listener.listen(8)
            self.listener.settimeout(.2)
            self.descriptor = dict(port=self.listener.getsockname()[1], token=self.token, protocol=PROTOCOL,
                host_version=host.config['version'], pid=os.getpid(), instance_id=self.instance_id)
            write_private_descriptor(
                self.path, self.descriptor, busy_message='Profile already has an active development server',
            )
            if autostart:
                self.start()
        except BaseException:
            self.close()
            raise

    def start(self):
        self._require_open()
        self.thread.start()

    def _require_open(self, peer=None):
        if self.closed.is_set() or (peer is not None and peer.closed.is_set()):
            raise ServiceError('HOST_UNAVAILABLE', 'Development connection closed')

    def accept(self):
        while not self.closed.is_set():
            try:connection,_ = self.listener.accept()
            except socket.timeout:continue
            except OSError:return
            with self.lock:
                if self.closed.is_set():
                    connection.close()
                    return
                self.pending.add(connection)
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
            with self.lock:
                self._require_open()
                peer=RpcPeer(connection,dispatch)
                self.pending.discard(connection)
                self.peers.add(peer)
                ready.set()
            peer.closed.wait()
        except (OSError,EOFError,ValueError,ServiceError):pass
        finally:
            with self.lock:
                self.pending.discard(connection)
                self.peers.discard(peer)
                mounts = list(self.mounts.items()) if not self.closed.is_set() else []
            if peer:
                for owner,row in mounts:
                    if row['peer'] is peer:
                        try:self.unmount(owner, missing_ok=True, expected_peer=peer)
                        except Exception as error:
                            diagnostics.exception('plugins','plugin.dev_cleanup_failed',error,plugin_id=owner)
                peer.close()
                with self.log_lock:self.sequences.pop(peer, None)
            connection.close()

    def dispatch(self, peer, method, params):
        self._require_open(peer)
        if method=='inspect':
            return {**self.host.components['plugin_api'].describe(), 'development_capabilities': {
                'verify':1, 'install':1, 'plugin_status':1, 'log_sequence':1, 'mount_status':1,
                'install_allowed':self.install_allowed()}}
        if method=='install':return self.install(peer, params)
        if method=='plugin_status':return self.plugin_status(params.get('plugin_id'))
        if method=='mount':return self.mount(peer,Path(params['directory']),params.get('replace',False))
        owner=params.get('plugin_id','')
        with self.lock:
            self._require_open(peer)
            row = self.mounts.get(owner)
            if not row or row['peer'] is not peer:
                raise ServiceError('RESOURCE_OWNER','This connection does not own the development mount')
            if method == 'mount_status':
                runtime = self.host.registry.runtime
                scope = runtime.scopes.get(owner)
                result = {'plugin_id': owner, 'state': runtime.states.get(owner, 'stopped'),
                          'generation': scope.generation if scope else None}
                if runtime.errors.get(owner):
                    result['error'] = str(runtime.errors[owner])
                return result
            directory = self.host.registry.development[owner].path
        if method=='unmount':return self.unmount(owner, expected_peer=peer)
        if method=='reload':
            # All syntax and manifest checks finish before stopping the active generation.
            check_plugin(directory)
            from plugin_manager import read_manifest
            manifest=read_manifest(directory)
            if manifest.id!=owner:raise ServiceError('INVALID_MANIFEST','Plugin ID changed; stop and mount again')
            from .external import requires_restart
            if requires_restart(manifest):raise ServiceError('RESTART_REQUIRED','Development mounts must support hot reload')
            self.prepare(owner)
            with self.host.registry.runtime.lifecycle_lock, self.lock:
                self._require_open(peer)
                if self.mounts.get(owner) is not row:
                    raise ServiceError('RESOURCE_OWNER', 'Development mount changed')
                self.host.registry.development[owner]=manifest
                return self.host.management.reload(owner)
        if method=='command':return self.host.components['plugin_api'].command(owner,params)
        if method=='task':return self.host.components['plugin_api'].task(owner,params['task_id'],params.get('cancel',False))
        raise ServiceError('UNKNOWN_METHOD','Unknown development operation')

    def install_allowed(self):
        values = self.host.configuration.snapshot()['values']
        return (not self.closed.is_set() and values.get('plugin_development_enabled') is True
                and values.get('allow_local_plugin_install') is True)

    def require_install(self, peer):
        self._require_open(peer)
        if not self.install_allowed():
            raise ServiceError('INSTALL_DISABLED', 'Local plugin installation is disabled in host settings')

    def custom_owner(self, owner):
        from .feature_packages import NATIVE_PLUGIN_IDS, GAME_TOOL_PLUGIN_IDS
        if not isinstance(owner, str) or not re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_.-]*', owner):
            raise ServiceError('INVALID_ARGUMENT', 'Invalid plugin ID')
        if (owner.startswith(('renpylens.', 'kernel.')) or owner in NATIVE_PLUGIN_IDS
                or owner in GAME_TOOL_PLUGIN_IDS or owner in self.host.management.components):
            raise ServiceError('RESERVED_PLUGIN', 'Official components cannot be installed through development tools')
        return owner

    def install(self, peer, params):
        from renpylens_sdk.packaging import verify_archive, digest
        self.require_install(peer)
        owner = self.custom_owner(params.get('plugin_id'))
        archive, expected = params.get('archive'), params.get('package_sha256')
        replacement = params.get('replacement')
        if (not isinstance(archive, str) or not archive or
                not isinstance(expected, str) or not re.fullmatch(r'[0-9a-f]{64}', expected) or
                type(params.get('enable')) is not bool or not isinstance(replacement, dict) or
                replacement and (set(replacement) != {'id','installed','incoming'} or
                    any(not isinstance(v, str) or not v for v in replacement.values()) or replacement['id'] != owner)):
            raise ServiceError('INVALID_ARGUMENT', 'Archive, hash, enable and explicit replacement are required')
        with tempfile.TemporaryDirectory(prefix='renpylens-host-install-') as temporary:
            verified = Path(temporary)/'verified.zip'
            shutil.copyfile(Path(archive).expanduser(), verified)
            if digest(verified) != expected:
                raise ServiceError('PACKAGE_HASH_MISMATCH', 'Package bytes differ from the expected SHA-256')
            def check(root):
                data = json.loads((root/'plugin.json').read_text('utf-8-sig'))
                if data.get('id') != owner:
                    raise ServiceError('PLUGIN_ID_MISMATCH', 'Package ID differs from requested plugin')
                self.custom_owner(data['id'])
                if (data.get('runtime', {}).get('kind', 'python') != 'python' or
                        data.get('runtime', {}).get('python_abi') or data.get('native_guests') or
                        any(p.suffix.lower() in ('.pyd','.dll','.so','.dylib','.exe') for p in root.rglob('*'))):
                    raise ServiceError('RESERVED_PLUGIN', 'Development installation accepts custom source plugins only')
                return check_plugin(root)
            verify_archive(verified, checker=check)
            runtime = self.host.registry.runtime
            with self.lock:
                row = self.mounts.get(owner)
                if row and row['peer'] is not peer:
                    raise ServiceError('RESOURCE_OWNER', 'Another connection owns this development mount')
            if row:
                self.prepare(owner)
            with runtime.lifecycle_lock:
                if self.mounts.get(owner) is not row:
                    raise ServiceError('RESOURCE_OWNER', 'Development mount changed during installation')
                if row:
                    self.require_install(peer)
                    self.unmount(owner, prepare=False, expected_peer=peer)
                self.require_install(peer)
                self.host.management.install(verified, replacement=replacement)
                try:
                    if params['enable']:
                        self.require_install(peer)
                        self.host.management.configure({'plugin_id':owner, 'values':{'enabled':True}})
                except Exception as error:
                    result = self.plugin_status(owner)
                    result.update(package_sha256=expected, partial_success=True,
                        enable_error={'code':getattr(error, 'code', 'PLUGIN_ENABLE_FAILED'), 'message':str(error)})
                    return result
                result = self.plugin_status(owner)
                result['package_sha256'] = expected
                return result

    def plugin_status(self, owner):
        from .external import requires_restart
        from renpylens_sdk.packaging import digest
        self.custom_owner(owner)
        runtime = self.host.registry.runtime
        with runtime.lifecycle_lock:
            # Discover the installed layer separately from a temporary development overlay.
            from plugin_manager import read_manifest
            manifests = (read_manifest(path.parent) for path in self.host.registry.root.glob('*/plugin.json'))
            installed = next((manifest for manifest in manifests if manifest.id == owner), None)
            scope = runtime.scopes.get(owner)
            state = runtime.states.get(owner, 'stopped')
            evidence = getattr(scope, 'load_evidence', None) if scope and state == 'ready' and not scope.closed else None
            if evidence and evidence.get('generation') != scope.generation:
                evidence = None
            installed_hash = None
            if installed and installed.runtime.get('kind', 'python') == 'python':
                module = installed.entrypoint.split(':')[0].replace('.', '/')
                relative = evidence['entry_relative_path'] if evidence else (module+'.py'
                    if (installed.path/(module+'.py')).is_file() else module+'/__init__.py')
                path = (installed.path/relative).resolve()
                if path.is_relative_to(installed.path.resolve()) and path.is_file():
                    installed_hash = digest(path)
            loaded_hash = evidence.get('entry_sha256') if evidence else None
            restart = bool(installed and requires_restart(installed))
            enabled = bool(self.host.configuration.snapshot()['values'].get('plugins', {}).get(owner, {}).get('enabled'))
            return {'plugin_id':owner, 'installed':installed is not None, 'enabled':enabled,
                'state':state, 'restart_required':restart,
                'restart_pending':restart and enabled != self.host.management.start_enabled.get(owner, False),
                'development':owner in self.mounts,
                'installed_version':installed.version if installed else None,
                'loaded_version':evidence.get('manifest_version') if evidence else None,
                'generation':scope.generation if scope else None, 'package_sha256':None,
                'installed_path':str(installed.path) if installed else None,
                'installed_entry_sha256':installed_hash, 'loaded_entry_sha256':loaded_hash,
                'matches_installed':(loaded_hash == installed_hash and evidence.get('manifest_version') == installed.version)
                    if evidence and installed_hash and installed else None,
                'verification':'loaded' if evidence else 'unavailable'}

    def mount(self, peer, directory, replace=False):
        from plugin_manager import read_manifest
        from .external import requires_restart
        self._require_open(peer)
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
            self._require_open(peer)
            if owner in self.mounts:raise ServiceError('PLUGIN_CONFLICT','Plugin is already mounted for development')
            installed=next((row for row in self.host.registry.discover() if row.id==owner),None)
            if installed and not replace:raise ServiceError('PLUGIN_CONFLICT','Plugin is installed; use --replace to temporarily replace it')
            definition=runtime.definitions.get(owner)
            if definition and (definition.builtin or definition.restart_required):
                raise ServiceError('RESTART_REQUIRED','This installed plugin cannot be temporarily replaced')
            runtime.check_cleanup({owner},dependencies=True)
            self._require_open(peer)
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

    def unmount(self, owner, *, prepare=True, missing_ok=False, expected_peer=None):
        runtime=self.host.registry.runtime
        if prepare:self.prepare(owner)
        with runtime.lifecycle_lock,self.lock:
            if owner not in self.mounts:
                if missing_ok:return {'plugin_id':owner,'stopped':True}
                raise ServiceError('UNKNOWN_PLUGIN','Development mount is unavailable')
            if expected_peer is not None and self.mounts[owner]['peer'] is not expected_peer:
                raise ServiceError('RESOURCE_OWNER', 'Development mount ownership changed')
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
        with self.log_lock:
            row=self.mounts.get(event.get('plugin_id'))
            if row:
                peer = row['peer']
                seq = self.sequences.get(peer, 0) + 1
                self.sequences[peer] = seq
                generation = event.get('generation')
                if type(generation) is not int or generation <= 0:
                    scope = self.host.registry.runtime.scopes.get(event['plugin_id'])
                    generation = scope.generation if scope else None
                payload = {**event, 'seq':seq, 'generation':generation}
                try:peer.notify('log',json.loads(diagnostics.redact(json.dumps(payload,ensure_ascii=False))))
                except OSError:pass

    def close(self):
        self.closed.set()
        self.listener.close()
        if self.thread.is_alive():
            self.thread.join()
        failures=[]
        # Drain any commit that passed its admission check before revocation.
        with self.host.registry.runtime.lifecycle_lock, self.lock:
            owners = list(self.mounts)
        for owner in owners:
            try:self.unmount(owner,prepare=False,missing_ok=True)
            except Exception as error:failures.append(error)
        with self.lock:
            peers, pending = list(self.peers), list(self.pending)
        for peer in peers:
            peer.close()
        for connection in pending:
            try:
                connection.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            connection.close()
        self.release_logs()
        remove_owned_descriptor(self.path, self.instance_id, pid=os.getpid())
        if failures:raise ExceptionGroup('Development plugins could not stop',failures)
