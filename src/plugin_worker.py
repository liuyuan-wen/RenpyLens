"""Headless entry point shared by source runs and the frozen executable."""

from __future__ import annotations

import hashlib
import json
import importlib
import io
import os
from pathlib import Path
import socket
import sys
import threading
import time
import traceback
import types
from contextvars import ContextVar

from renpylens_sdk.rpc import RpcPeer, send, request_cancelled
from renpylens_sdk.contracts import PROTOCOL, ServiceError, CancellationSignal
from renpylens_sdk import PluginContext, HttpClient, TextEntry, to_dict


def describe_error(error):
    if isinstance(error, ServiceError): return error.to_dict()
    from renpylens_sdk.errors import http_error
    converted = http_error(error)
    if converted is not None:return converted.to_dict()
    frames = traceback.extract_tb(error.__traceback__)
    if isinstance(error, SyntaxError):
        frames.append(traceback.FrameSummary(error.filename, error.lineno, '<module>'))
    # Locations identify plugin bugs without copying source lines or local values.
    stack = ''.join(f'  File "{frame.filename}", line {frame.lineno}, in {frame.name}\n' for frame in frames)
    message = f'{type(error).__name__}: {error}'
    from renpylens_sdk import PluginCancelled
    return {'code':'CANCELLED' if isinstance(error,PluginCancelled) else 'PLUGIN_ERROR',
            'message':message, 'details':{'traceback':stack+message,
                'locations':[{'file':frame.filename,'line':frame.lineno,'function':frame.name} for frame in frames]}}


class PluginOutput(io.TextIOBase):
    def __init__(self, peer, stream): self.peer, self.stream = peer, stream
    @property
    def encoding(self): return 'utf-8'
    def writable(self): return True
    def write(self, value):
        for offset in range(0,len(value),8192):
            text = value[offset:offset+8192]
            if text.strip(): self.peer.notify('log', {'message':text,'level':'DEBUG','body':True,'stream':self.stream})
        return len(value)


def main(arguments):
    port = os.environ.pop('RENPYLENS_PLUGIN_PORT')
    token = os.environ.pop('RENPYLENS_PLUGIN_TOKEN')
    root = os.environ.pop('RENPYLENS_PLUGIN_ROOT')
    entrypoint = os.environ.pop('RENPYLENS_PLUGIN_ENTRYPOINT')
    root = Path(root).resolve()
    if (root/'vendor').is_dir():sys.path.insert(0,str(root/'vendor'))
    sock = socket.create_connection(("127.0.0.1", int(port)), timeout=15)
    sock.settimeout(None)
    send(sock, {"token": token, "protocol": PROTOCOL})
    cancelled = threading.Event()
    operation_lock = threading.Lock()
    plugin = None
    load_evidence = None
    registrations = {}
    subscriptions = {}
    http_client=HttpClient()
    releases = [http_client.close]
    tasks = []
    tasks_lock = threading.Lock()
    stopping = threading.Event()
    disposal_errors = None
    current_metadata = ContextVar('plugin_operation_metadata')

    def make_context(metadata, signal):
        def remote(name, value, *, cancel=None, on_progress=None):
            authority = current_metadata.get()
            key = 'invocation' if 'invocation' in authority else 'scope_token'
            from renpylens_sdk.services_generated import SERVICES
            cleanup = name=='services.call' and SERVICES.get(value['service'],{}).get('methods',{}).get(value['method'],{}).get('cleanup',False)
            return peer.call(name, {**value,key:authority[key]},
                             cancel=None if cleanup else CancellationSignal(None if authority.get('operation')=='deactivate' else signal,
                                                       request_cancelled.get(), cancel), on_progress=on_progress)
        context = PluginContext(metadata, remote, lambda:(request_cancelled.get() or signal).is_set(),
                                current_metadata=current_metadata.get, spawn=spawn,http_client=http_client)
        context._services, context._subscriptions, context._releases = registrations, subscriptions, releases
        return context

    def report_error(error):
        from renpylens_sdk.diagnostics import exception_details
        from concurrent.futures import CancelledError
        from renpylens_sdk import PluginCancelled
        authority={key:current_metadata.get({})[key] for key in ('invocation','scope_token') if key in current_metadata.get({})}
        if isinstance(error,(CancelledError,PluginCancelled)) or getattr(error,'code',None)=='CANCELLED':
            peer.notify('log',{'message':'','level':'INFO','body':False,'event':'plugin.cancelled',
                               'details':{'reason':'cancelled'},**authority})
            return
        details = exception_details(error)
        if isinstance(details,dict) and details.get('locations'):
            peer.notify('log',{'message':type(error).__name__,'level':'ERROR','body':False,
                               'locations':details['locations'],'event':'plugin.failed','details':details,
                               **authority})
        peer.notify('log',{'message':traceback.format_exc(),'level':'DEBUG','body':True})

    def spawn(operation, name):
        from renpylens_sdk.contracts import CancellationSignal
        metadata = {key:value for key,value in current_metadata.get().items() if key != 'invocation'}
        metadata['caller'] = None
        metadata['interactive'] = False
        ended = threading.Event()
        signal = CancellationSignal(stopping,cancelled,ended)
        def run():
            current_metadata.set(metadata)
            try: operation(make_context(metadata,signal))
            except Exception as error:
                if not signal.is_set():
                    report_error(error)
            finally:
                with tasks_lock:
                    tasks.remove((thread,ended))
        thread = threading.Thread(target=run,name=name,daemon=True)
        with tasks_lock:
            if stopping.is_set(): raise RuntimeError('Plugin is stopping')
            tasks.append((thread,ended))
        thread.start()
        return ended.set

    def stop_tasks():
        stopping.set()
        with tasks_lock: active = list(tasks)
        for _,signal in active: signal.set()
        deadline = time.monotonic() + 2
        for thread,_ in active: thread.join(timeout=max(0, deadline-time.monotonic()))
        if any(thread.is_alive() for thread,_ in active):
            raise ServiceError('TASK_DRAIN_TIMEOUT', 'Plugin background tasks did not stop')

    def dispose():
        nonlocal disposal_errors
        if disposal_errors is None:
            disposal_errors = []
            try: stop_tasks()
            except Exception as error: disposal_errors.append(error)
            try:
                if callable(getattr(plugin, 'deactivate', None)): plugin.deactivate()
            except Exception as error: disposal_errors.append(error)
            while releases:
                try: releases.pop()()
                except Exception as error: disposal_errors.append(error)
        if disposal_errors:
            raise ServiceError('PLUGIN_CLEANUP', '; '.join(str(error) for error in disposal_errors),
                               {'errors':[{'type':type(error).__name__, 'message':str(error)} for error in disposal_errors]})

    def handle(method, params):
        nonlocal plugin, load_evidence
        if method == 'service.poll_builtin':
            metadata = params['context']
            token = current_metadata.set({**metadata, 'operation':method})
            try:
                context = make_context(metadata, request_cancelled.get() or cancelled)
                context.check_cancelled()
                return context._invoke_service(params['service'], params['method'], params.get('params', {}))
            finally:
                current_metadata.reset(token)
        with operation_lock:
            current_metadata.set({**params['context'],'operation':method})
            # A process serves one operation at a time. Cancellation can arrive
            # while an import or the operation itself is blocked.
            context = make_context(params['context'],request_cancelled.get() or cancelled)
            try:
                context.check_cancelled()
                if method == 'deactivate':
                    dispose()
                    return {'stopped': True}
                if plugin is None:
                    namespace = "_renpylens_extension"
                    package = types.ModuleType(namespace)
                    package.__path__ = [str(root)]
                    sys.modules[namespace] = package
                    sys.path.insert(1, str(root))
                    # Reload must see edits even when file size and the whole-
                    # second bytecode timestamp are unchanged. Use an unused
                    # cache location and never write bytecode for plugin code.
                    sys.dont_write_bytecode = True
                    sys.pycache_prefix = str(context.data_dir / ".source-only")
                    module_name, class_name = entrypoint.split(":")
                    module = importlib.import_module(f"{namespace}.{module_name}")
                    entry = Path(module.__file__).resolve()
                    if not entry.is_relative_to(root):
                        raise ServiceError('INVALID_ENTRYPOINT', 'Loaded module escapes plugin root')
                    load_evidence = {'plugin_id': params['context']['plugin_id'],
                        'generation': params['context']['generation'],
                        'manifest_version': json.loads((root/'plugin.json').read_text('utf-8-sig'))['version'],
                        'entry_relative_path': entry.relative_to(root).as_posix(),
                        'entry_sha256': hashlib.sha256(entry.read_bytes()).hexdigest()}
                    plugin = getattr(module, class_name)()
                    if callable(getattr(plugin, 'activate', None)):
                        try: plugin.activate(context)
                        except Exception as activation_error:
                            try: dispose()
                            except Exception as cleanup_error:
                                raise ServiceError('PLUGIN_CLEANUP', f'{activation_error}; {cleanup_error}',
                                    {'activation':str(activation_error),'cleanup':str(cleanup_error)}) from activation_error
                            raise
                if method == 'activate':
                    return {'ready': True, 'load_evidence': load_evidence, 'services':{name:sorted(methods) for name,methods in registrations.items()}}
                if method == 'event':
                    for callback in tuple(subscriptions.get(params['event'], ())):
                        callback(params['payload'])
                    return None
                if method == 'service':
                    return context._invoke_service(params['service'], params['method'], params.get('params', {}))
                if method == "translate":
                    entries = [TextEntry.from_dict(row) for row in params["entries"]]
                    return [to_dict(result) for result in plugin.translate_batch(entries, context)]
                if method == "command":
                    return plugin.run(params["command_id"], context)
                raise ValueError(f"Unknown worker operation: {method}")
            except Exception as error:
                report_error(error)
                raise

    peer = RpcPeer(sock, handle, cancelled.set, describe_error=describe_error)
    sys.excepthook = lambda kind,error,tb:report_error(error.with_traceback(tb))
    threading.excepthook = lambda args:report_error(args.exc_value.with_traceback(args.exc_traceback))
    sys.stdout, sys.stderr = PluginOutput(peer,'stdout'), PluginOutput(peer,'stderr')
    # The main thread owns process lifetime; an IPC disconnect exits even if
    # plugin code has stopped responding in a daemon thread.
    peer.closed.wait()
    # A plugin may ignore cancellation inside native or Python code. Once its
    # authenticated host connection is gone, no operation may keep it alive.
    os._exit(0)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
