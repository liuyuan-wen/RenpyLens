"""Attach authoring tools to the running application; never starts another host."""
from collections import deque
import json
from pathlib import Path
import queue
import socket
import sys
import threading
import time

from .contracts import PROTOCOL, ServiceError
from .developer import check_plugin
from .paths import profile_directory
from .rpc import RpcPeer, receive, send


class DevelopmentClient:
    def __init__(self, directory=None, *, on_event=None, timeout=5):
        try: path=profile_directory(directory)/'plugin-development.json'
        except ValueError as error: raise ServiceError('HOST_UNAVAILABLE', 'Specify a supported host profile') from error
        try:
            descriptor=json.loads(path.read_text('utf-8'))
            if not isinstance(descriptor, dict) or type(descriptor.get('port')) is not int or not 0 < descriptor['port'] < 65536 or not isinstance(descriptor.get('token'), str) or 'protocol' not in descriptor:
                raise ValueError('Invalid descriptor')
        except FileNotFoundError as error:
            raise ServiceError('HOST_UNAVAILABLE',
                'RenpyLens is not running in this profile or Local Plugin Development is disabled in Settings') from error
        except (ValueError, OSError) as error:
            raise ServiceError('HOST_DESCRIPTOR_INVALID', 'Invalid development descriptor') from error
        if descriptor['protocol']!=PROTOCOL:raise ServiceError('PROTOCOL_MISMATCH', 'Use the SDK shipped with this application')
        handshake_deadline = time.monotonic()+timeout
        connection=socket.create_connection(('127.0.0.1',descriptor['port']),timeout=timeout)
        try:
            connection.settimeout(max(.001, handshake_deadline-time.monotonic()))
            send(connection,{'protocol':PROTOCOL,'token':descriptor['token']})
            self.host=receive(connection)
            if not isinstance(self.host, dict) or self.host.get('protocol') != PROTOCOL:
                raise ServiceError('PROTOCOL_MISMATCH', 'Invalid host handshake')
        except BaseException as error:
            connection.close()
            if isinstance(error, (ServiceError, TimeoutError, KeyboardInterrupt)): raise
            raise ServiceError('HOST_UNAVAILABLE', 'Host handshake failed') from error
        connection.settimeout(None)
        self.peer=RpcPeer(connection,lambda *_:None,on_event=on_event)
        self.plugin_id=None
    def call(self, method, params=None, *, timeout=45, deadline=None):
        if deadline is not None: timeout = min(timeout, deadline-time.monotonic())
        if timeout <= 0: raise TimeoutError('Development request timed out')
        return self.peer.call(method,params or {},timeout=timeout)
    def mount(self, directory, *, replace=False):
        result=self.call('mount',{'directory':str(Path(directory).resolve()),'replace':replace})
        self.plugin_id=result['plugin_id']
        return result
    def reload(self):return self.call('reload',{'plugin_id':self.plugin_id})
    def close(self):
        try:
            if self.plugin_id and not self.peer.closed.is_set():self.call('unmount',{'plugin_id':self.plugin_id})
        finally:self.peer.close()
    def __enter__(self):return self
    def __exit__(self,*_):self.close()


def fingerprint(root):
    ignored={'vendor','data','node_modules','__pycache__','.git','.venv','venv','.pytest_cache','frontend','.cache'}
    return tuple(sorted((str(path.relative_to(root)),path.stat().st_mtime_ns,path.stat().st_size)
        for path in root.rglob('*') if path.is_file() and not ignored.intersection(path.relative_to(root).parts)))


def develop(root, *, config_dir=None, replace=False, watch=False):
    root=Path(root).resolve()
    check_plugin(root)
    stopped=threading.Event()
    def event(name,payload):
        if name=='stopped':stopped.set();return
        if name=='log':
            locations=' '.join(f"{row.get('file','')}:{row.get('line','')}" for row in payload.get('locations',[]))
            print(f"[{payload.get('level','INFO')}] {locations} {payload.get('message',payload['event'])}",flush=True)
            if payload.get('traceback'):print(payload['traceback'],flush=True)
    with DevelopmentClient(config_dir,on_event=event) as client:
        print(json.dumps(client.mount(root,replace=replace),ensure_ascii=False),flush=True)
        print('r + Enter: reload; q + Enter: stop. Ctrl+C also stops development.',flush=True)
        commands=queue.Queue()
        def read():
            for line in sys.stdin:commands.put(line.strip().lower())
            commands.put('q')
        threading.Thread(target=read,name='developer-input',daemon=True).start()
        previous=fingerprint(root)
        changed_at=None
        try:
            while not stopped.is_set() and not client.peer.closed.is_set():
                try:command=commands.get(timeout=.2)
                except queue.Empty:command=''
                if command in ('q','quit','exit'):break
                if watch:
                    current=fingerprint(root)
                    if current!=previous:previous,changed_at=current,time.monotonic()
                reload=command in ('r','reload') or changed_at is not None and time.monotonic()-changed_at>.35
                if reload:
                    changed_at=None
                    try:
                        check_plugin(root)
                        client.reload()
                        print('Reloaded.',flush=True)
                    except (ValueError,OSError,SyntaxError,ServiceError) as error:print(str(error),flush=True)
        except KeyboardInterrupt:pass
        if stopped.is_set():client.plugin_id=None


def require_capability(description, name):
    if description.get('development_capabilities', {}).get(name) != 1:
        raise ServiceError('HOST_CAPABILITY_UNAVAILABLE', 'Host does not support '+name)


def check_compatibility(manifest, description):
    from .versions import version_matches
    if manifest.get('requires_host') and not version_matches(description['host_version'].removeprefix('v'), manifest['requires_host']):
        raise ServiceError('HOST_VERSION_MISMATCH', 'Host version does not satisfy requires_host')
    for name, constraint in manifest.get('services', {}).get('requires', {}).items():
        if not any(version_matches(version, constraint) for version in description.get('provider_versions', {}).get(name, {}).values()):
            raise ServiceError('HOST_PROVIDER_UNAVAILABLE', 'Required provider unavailable: '+name)


def doctor(root=None, *, config_dir=None):
    import platform
    from . import paths
    from .contracts import PROTOCOL
    manifest = check_plugin(root) if root else None
    result = dict(sdk_version=paths.sdk_version(), protocol=PROTOCOL,
                  execution='frozen' if getattr(sys, 'frozen', False) else 'python',
                  platform=platform.system().lower()+'-'+platform.machine().lower(),
                  python_version=platform.python_version(), python_abi=sys.implementation.cache_tag.replace('cpython-', 'cp'),
                  test_worker_available=__import__('importlib.util', fromlist=['find_spec']).find_spec('renpylens_sdk.test_worker') is not None,
                  docs_root=paths.documentation_directory(), examples_root=paths.examples_directory(),
                  skill_path=paths.skill_path(), host={'status': 'unavailable'}, instances=[])
    try:
        with DevelopmentClient(config_dir) as client:
            description = client.call('inspect')
            result['host'] = {'status': 'connected', 'version': client.host.get('host_version'), 'pid': client.host.get('pid')}
            result['instances'] = [{'config_dir': str(paths.profile_directory(config_dir)), **result['host']}]
            if manifest: check_compatibility(manifest, description)
    except (OSError, ValueError, ServiceError) as error:
        if result['host']['status'] == 'connected': raise
        if isinstance(error, ServiceError) and error.code == 'HOST_UNAVAILABLE':
            result['host'].update(code=error.code, message=str(error))
        result['online_compatibility'] = 'unavailable'
    if manifest: result.update(plugin_id=manifest['id'], version=manifest['version'])
    return result


class DevelopmentLogs:
    """Bounded public diagnostics for a single development connection."""

    def __init__(self):
        self.rows = deque()
        self.lock = threading.Lock()
        self.size = 0
        self.dropped = 0
        self.last_dropped = 0

    def event(self, name, payload):
        if name != 'log':
            return
        fields = ('seq', 'plugin_id', 'generation', 'level', 'event', 'message', 'locations')
        row = {key: payload[key] for key in fields if key in payload}
        size = len(json.dumps(row, ensure_ascii=False).encode('utf-8')) + 2
        with self.lock:
            if size > 8192 + 2:
                self._drop(row)
                return
            self.rows.append((row, size))
            self.size += size
            while len(self.rows) > 200 or self.size > 128 * 1024:
                removed, length = self.rows.popleft()
                self.size -= length
                self._drop(removed)

    def _drop(self, row):
        self.dropped += 1
        self.last_dropped = max(self.last_dropped, row.get('seq', self.dropped))

    def snapshot(self, *, after=0, limit=200, generation=None):
        with self.lock:
            entries = [row for row, _ in self.rows
                       if generation is None or row.get('generation') == generation]
            return {'entries': [row for row in entries if row.get('seq', 1) > after][:limit],
                    'first_seq': entries[0].get('seq') if entries else None,
                    'last_seq': entries[-1].get('seq') if entries else None,
                    'dropped_count': self.dropped, 'gap': after < self.last_dropped}


def verify(root, *, live=False, command=None, inputs=None, context=None, timeout=60, config_dir=None, replace=False):
    from .test_worker import run_tests
    from .contracts import validate
    from .authoring_services import DEFINITIONS
    deadline = time.monotonic()+timeout
    manifest = check_plugin(root)
    inputs, context = inputs or {}, context or {}
    if not isinstance(inputs, dict) or not isinstance(context, dict): raise ValueError('inputs and context must be JSON objects')
    validate(context, DEFINITIONS['PluginCommandContext'], DEFINITIONS)
    data = {'plugin_id': manifest['id'], 'validation': {'manifest': 'passed', 'unit': 'not_run', 'host_activation': 'not_run', 'command': 'not_run', 'cleanup': 'not_run', 'real_game': 'not_run'}}
    data['tests'] = run_tests(root, timeout=max(.001, deadline-time.monotonic()))
    data['validation']['unit'] = 'passed'
    if not live: return data
    logs = DevelopmentLogs()
    client, task_id, mounted, primary = None, None, False, None
    def call(method, params=None): return client.call(method, params, deadline=deadline)
    try:
        client = DevelopmentClient(config_dir, on_event=logs.event, timeout=max(.001, min(5, deadline-time.monotonic())))
        description = call('inspect')
        require_capability(description, 'verify')
        check_compatibility(manifest, description)
        mounted = True  # A timed-out mount may still have reached the host.
        client.plugin_id = manifest['id']
        result = call('mount', {'directory': str(Path(root).resolve()), 'replace': replace})
        data['mount'] = result
        if result.get('state') != 'ready': raise ServiceError('PLUGIN_ACTIVATION_FAILED', 'Plugin activation failed')
        data['validation']['host_activation'] = 'passed'
        if command:
            task = call('command', {'plugin_id': manifest['id'], 'command_id': command, 'inputs': inputs, 'context': context})
            task_id = task['id']
            while task['state'] not in ('completed','failed','cancelled'):
                if time.monotonic() >= deadline: raise TimeoutError('Task timed out')
                time.sleep(min(.05, max(0, deadline-time.monotonic())))
                task = call('task', {'plugin_id': manifest['id'], 'task_id': task_id, 'cancel': False})
            data['task'] = task
            if task['state'] != 'completed': raise ServiceError('TASK_'+task['state'].upper(), 'Plugin task '+task['state'])
            data['validation']['command'] = 'passed'
    except BaseException as error:
        primary = error
        if task_id and (isinstance(error, (TimeoutError, KeyboardInterrupt)) or getattr(error, 'code', None) == 'TIMEOUT'):
            try: client.call('task', {'plugin_id': manifest['id'], 'task_id': task_id, 'cancel': True}, timeout=2)
            except Exception: data['cancellation'] = 'unconfirmed'
    finally:
        if client:
            if mounted:
                try:
                    client.call('unmount', {'plugin_id': manifest['id']}, timeout=3)
                    data['validation']['cleanup'] = 'passed'
                except Exception as error:
                    data['validation']['cleanup'] = 'failed'
                    data['cleanup_error'] = {'code': getattr(error, 'code', 'CLEANUP_FAILED')}
                    if primary is None: primary = ServiceError('CLEANUP_FAILED', 'Unable to confirm unmount')
            client.plugin_id = None
            client.close()
        window = logs.snapshot()
        data['logs'] = window.pop('entries')
        data['log_window'] = {'truncated': window.pop('gap'), **window}
    if primary:
        primary.data = data
        raise primary
    return data


def install(source, *, enable=False, sha256=None, replace_version=None, config_dir=None, timeout=60):
    import tempfile
    from .packaging import package, verify_archive
    deadline = time.monotonic()+timeout
    with tempfile.TemporaryDirectory(prefix='renpylens-install-') as temporary:
        archive = Path(temporary)/'plugin.zip'
        if Path(source).is_dir(): checked = package(source, archive, verify=True)
        else:
            import shutil
            shutil.copyfile(source, archive)
            checked = verify_archive(archive)
        if sha256 is not None and sha256.lower() != checked['package_sha256']:
            raise ServiceError('PACKAGE_HASH_MISMATCH', 'Package hash differs')
        with DevelopmentClient(config_dir, timeout=max(.001, min(5, deadline-time.monotonic()))) as client:
            require_capability(client.call('inspect', deadline=deadline), 'install')
            replacement = {} if replace_version is None else {'id': checked['plugin_id'], 'installed': replace_version, 'incoming': checked['version']}
            try:
                return client.call('install', {'archive': str(archive), 'plugin_id': checked['plugin_id'],
                    'package_sha256': checked['package_sha256'], 'enable': enable, 'replacement': replacement}, deadline=deadline)
            except (TimeoutError, ServiceError) as error:
                if isinstance(error, ServiceError) and error.code != 'TIMEOUT': raise
                error.data = {'plugin_id': checked['plugin_id'], 'outcome': 'unknown', 'retry_install': False}
                try: error.data['status'] = client.call('plugin_status', {'plugin_id': checked['plugin_id']}, timeout=2)
                except Exception: pass
                raise


def status(plugin_id, *, config_dir=None):
    with DevelopmentClient(config_dir) as client:
        require_capability(client.call('inspect'), 'plugin_status')
        return client.call('plugin_status', {'plugin_id': plugin_id})
