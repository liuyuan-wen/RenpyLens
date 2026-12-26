"""One development mount per NDJSON session."""
import json
from pathlib import Path
import queue
import sys
import threading

from .cli import error_info, sanitize
from .contracts import ServiceError
from .developer import check_plugin
from .development import DevelopmentClient, DevelopmentLogs, check_compatibility, require_capability


_PARAMS = {
    'reload': (), 'command': ('command_id', 'inputs'), 'task': ('task_id', 'cancel'),
    'logs': ('after', 'limit', 'generation'), 'status': (), 'stop': (),
}


def _lines(stream, closed):
    # Read only on demand so stop never consumes a subsequent request.
    requests = queue.Queue()
    lines = queue.Queue()

    def read():
        while requests.get():
            try:
                line = stream.readline()
            except BaseException as error:
                lines.put(error)
                return
            lines.put(line)
            if not line:
                return

    threading.Thread(target=read, daemon=True, name='sdk-session-input').start()
    try:
        while True:
            requests.put(True)
            while not closed.is_set():
                try:
                    line = lines.get(timeout=.1)
                except queue.Empty:
                    continue
                if isinstance(line, BaseException):
                    raise line
                if not line:
                    return
                yield line
                break
            else:
                raise ServiceError('HOST_UNAVAILABLE', 'Development connection closed')
    finally:
        requests.put(False)


def _error(exc, method):
    code, name, stage = error_info(exc, method)
    return code, {'code': name, 'stage': stage, 'message': str(exc),
                  'retryable': code in (5, 8), 'details': getattr(exc, 'details', None) or {}}


def run_session(plugin_dir, *, replace=False, config_dir=None, json_output=True, stdin=None, stdout=None):
    """Keep stdout exclusively NDJSON, including in interactive mode."""
    stream = sys.stdin if stdin is None else stdin
    output = sys.stdout if stdout is None else stdout
    logs = DevelopmentLogs()
    last_task = None

    def emit(frame):
        print(json.dumps(sanitize(frame), ensure_ascii=False, allow_nan=False), file=output, flush=True)

    def status():
        return client.call('mount_status', {'plugin_id': owner})

    def execute(method, params):
        nonlocal last_task
        if method not in _PARAMS:
            raise ServiceError('UNKNOWN_METHOD', 'Unknown session method')
        if not isinstance(params, dict) or params.keys() - set(_PARAMS[method]):
            raise ServiceError('INVALID_ARGUMENT', 'Unexpected session parameters')
        if method == 'stop':
            result = client.call('unmount', {'plugin_id': owner})
            client.plugin_id = None
            return result
        if method == 'reload':
            updated = check_plugin(root)
            if updated['id'] != owner:
                raise ServiceError('INVALID_MANIFEST', 'Plugin ID changed')
            check_compatibility(updated, client.call('inspect'))
            client.reload()
            last_task = None
            return status()
        if method in ('command', 'task'):
            key = method + '_id'
            if not isinstance(params.get(key), str) or not params[key]:
                raise ValueError('Missing or invalid ' + key)
            if not isinstance(params.get('inputs', {}), dict) or not isinstance(params.get('cancel', False), bool):
                raise ValueError('Expected object inputs or boolean cancel')
            task = client.call(method, {'plugin_id': owner, **params})
            last_task = task['id']
            return task
        current = status()
        if method == 'logs':
            if any(type(value) is not int or value < (0 if key == 'after' else 1)
                   for key, value in params.items()):
                raise ValueError('Invalid log cursor, limit or generation')
            generation = params.get('generation', current['generation'])
            return {'generation': generation, **logs.snapshot(
                after=params.get('after', 0), limit=params.get('limit', 200), generation=generation)}
        window = logs.snapshot(generation=current['generation'])
        window.pop('entries')
        current.update(logs=window, task=None)
        if last_task and current['state'] == 'ready':
            task = client.call('task', {'plugin_id': owner, 'task_id': last_task})
            current['task'] = {'id': last_task, 'state': task['state']}
        return current

    try:
        root = Path(plugin_dir).expanduser().resolve()
        manifest = check_plugin(root)
        owner = manifest['id']
        with DevelopmentClient(config_dir, on_event=logs.event) as client:
            description = client.call('inspect')
            require_capability(description, 'mount_status')
            check_compatibility(manifest, description)
            mounted = client.mount(root, replace=replace)
            if client.plugin_id != owner:
                raise ServiceError('INVALID_MANIFEST', 'Plugin ID changed during mount')
            if mounted['state'] != 'ready':
                raise ServiceError('PLUGIN_ACTIVATION_FAILED', mounted.get('error') or 'Plugin activation failed')
            current = status()
            if current['state'] != 'ready':
                raise ServiceError('PLUGIN_ACTIVATION_FAILED', current.get('error') or 'Plugin unavailable')
            # A blocked pipe reader must not hold Python's stdin buffer lock
            # during interpreter shutdown if the host disappears.
            if stream is sys.__stdin__ and not stream.isatty():
                stream = open(stream.fileno(), encoding='utf-8', closefd=False)
            emit({'type': 'ready', 'ok': True, **current})
            for line in _lines(stream, client.peer.closed):
                request_id, method, data, error = None, 'request', {}, None
                try:
                    request = json.loads(line)
                    if not isinstance(request, dict):
                        raise ValueError('Expected request object')
                    request_id = request.get('id')
                    if not isinstance(request.get('method'), str):
                        raise ValueError('Expected method name')
                    method = request['method']
                    if request.keys() - {'id', 'method', 'params'}:
                        raise ValueError('Unexpected request fields')
                    data = execute(method, request.get('params', {}))
                except Exception as exc:
                    _, error = _error(exc, method)
                    if method == 'reload' and not client.peer.closed.is_set():
                        data = status()
                        if data['state'] != 'ready':
                            last_task = None
                emit({'id': request_id, 'ok': error is None, 'command': 'sdk.session.' + method,
                      'data': data, 'error': error})
                if method == 'stop' and error is None:
                    break
        return 0
    except (Exception, KeyboardInterrupt) as exc:
        code, error = _error(exc, 'session')
        try:
            emit({'type': 'error', 'ok': False, 'error': error})
        except OSError:
            pass
        return code
