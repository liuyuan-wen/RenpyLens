"""A supervised plugin process, independent of business services and UI."""
from pathlib import Path
from contextlib import contextmanager
import io
import secrets
import socket
import subprocess
import threading
import time
from renpylens_sdk import PluginCancelled, PluginError
from renpylens_sdk.rpc import RpcPeer, receive
from renpylens_sdk.contracts import PROTOCOL, ServiceError
from .launchers import launch_command
from .process_tree import ProcessTree

class PluginProcess:
    @property
    def closed(self):
        return self._closed or bool(self.peer and self.peer.closed.is_set())

    def __init__(self, manifest, handler, registry, *, on_failure=None):
        self.registry = registry
        from plugin_runtime.diagnostics import diagnostics
        self.journal = diagnostics
        self.manifest = manifest
        self.handler = handler
        self.on_failure = on_failure
        self.process = None
        self._tree = None
        self.peer = None
        self._connection = None
        self._call_lock = threading.Lock()
        self._read_slots = threading.BoundedSemaphore(2)
        self._lifecycle_lock = threading.RLock()
        self._closed = False
        self._failure_reported = False
        self._output_threads = []
        self.registry.track(self)

    def _read_output(self, stream, name):
        with io.TextIOWrapper(stream,encoding='utf-8',errors='replace') as reader:
            for line in iter(lambda:reader.readline(8192),''):
                self.journal.emit('plugins','plugin.output',level='DEBUG',body=True,
                                  message=line.rstrip(),plugin_id=self.manifest.id,process='plugin',stream=name)

    def _notify_failure(self, error):
        with self._lifecycle_lock:
            if self._closed or self._failure_reported:
                return
            self._failure_reported = True
        if self.on_failure:
            self.on_failure(error)

    def _start(self, cancel=None):
        with self._lifecycle_lock:
            if self._closed:
                raise PluginError("Plugin worker has been stopped; reload the engine to restart it")
            if self.peer is not None:
                return
        listener = socket.socket()
        listener.bind(("127.0.0.1", 0))
        listener.listen(1)
        listener.settimeout(0.1)
        token = secrets.token_hex(32)
        self.journal.register_secrets(token, sensitive=True)
        try:
            command, environment = launch_command(self.manifest, listener.getsockname()[1], token)
            with self._lifecycle_lock:
                if self._closed:
                    raise PluginCancelled("Plugin worker has been stopped")
                self._tree = ProcessTree(
                    command, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                    cwd=self.manifest.path, env=environment,
                )
                self.process = self._tree.process
                for name in ('stdout','stderr'):
                    thread = threading.Thread(target=self._read_output,args=(getattr(self.process,name),name),
                                              name='plugin-output-'+name,daemon=True)
                    self._output_threads.append(thread)
                    thread.start()
            deadline = time.monotonic() + 15
            while True:
                if cancel is not None and cancel.is_set():
                    raise PluginCancelled("Plugin startup was cancelled")
                if self._closed or self.process.poll() is not None:
                    raise PluginError("Plugin worker exited during startup")
                if time.monotonic() >= deadline:
                    raise TimeoutError("Plugin worker startup timed out")
                try:
                    connection, _address = listener.accept()
                    break
                except socket.timeout:
                    continue
            with self._lifecycle_lock:
                self._connection = connection
                if self._closed:
                    connection.close()
                    raise PluginCancelled("Plugin worker has been stopped")
            connection.settimeout(5)
            if receive(connection) != {"token": token, "protocol": PROTOCOL}:
                raise PluginError("Plugin worker authentication failed")
            connection.settimeout(None)
            with self._lifecycle_lock:
                if self._closed:
                    raise PluginCancelled("Plugin worker has been stopped")
                self.peer = RpcPeer(connection, self.handler, on_event=lambda method, params: self.handler(method, params) if method == "log" else None)
                self.journal.emit("plugins", "plugin.started", plugin_id=self.manifest.id, pid=self.process.pid)
                def watch():
                    self.peer.closed.wait()
                    if not self._closed and not self._call_lock.locked():
                        self.journal.emit("plugins", "plugin.disconnected", level="ERROR", plugin_id=self.manifest.id,
                                     exit_code=self.process.poll(), process="plugin")
                    self._notify_failure(PluginError('Plugin process disconnected'))
                threading.Thread(target=watch, name="plugin-lifecycle", daemon=True).start()
        except Exception as error:
            if isinstance(error, PluginCancelled):
                self.journal.emit("plugins", "plugin.cancelled", plugin_id=self.manifest.id)
            else:
                self.journal.exception("plugins", "plugin.start_failed", error, plugin_id=self.manifest.id)
            self.close()
            raise
        finally:
            listener.close()

    @contextmanager
    def operation(self, cancel, timeout, *, before_send=None, read=False, rpc_method=None):
        started = time.monotonic()
        deadline = started + timeout if timeout is not None else None
        acquired = None
        lane = self._read_slots if read else self._call_lock
        try:
            while not lane.acquire(timeout=.05):
                if self.closed or cancel is not None and cancel.is_set():
                    raise PluginCancelled('Plugin operation cancelled while queued')
                if before_send is not None:
                    before_send()
                if deadline is not None and time.monotonic() >= deadline:
                    raise TimeoutError('Plugin operation timed out while queued')
            acquired = time.monotonic()
            if cancel is not None and cancel.is_set():
                raise PluginCancelled('Plugin operation cancelled')
            yield None if deadline is None else max(0, deadline - time.monotonic())
        finally:
            finished = time.monotonic()
            if acquired is not None:
                lane.release()
            # DevelopmentServer subscribes to plugin diagnostics. These spans
            # are private host journal records, outside that subscription.
            if finished-started >= .05 and self.journal.sink:
                self.journal.sink.emit('plugins', 'plugin.rpc_timing',
                    plugin_id=self.manifest.id, rpc_method=rpc_method, rpc_lane='read' if read else 'serial',
                    rpc_lock_wait_ms=round(((acquired or finished)-started)*1000),
                    rpc_exec_ms=round((finished-acquired)*1000) if acquired is not None else 0)

    def call(self, method, params, *, timeout=None, cancel=None, on_progress=None, before_send=None):
        callback_error = None
        def report(value):
            nonlocal callback_error
            try:on_progress(value)
            except Exception as error:
                callback_error = error
                raise
        read = method in ('service.read', 'service.poll_builtin')
        rpc_method = (params['service'] + '.' + params['method']
                      if method in ('service', 'service.read', 'service.poll_builtin')
                      and isinstance(params.get('service'), str) and isinstance(params.get('method'), str) else method)
        with self.operation(cancel, timeout, before_send=before_send, read=read, rpc_method=rpc_method) as remaining:
            if before_send is not None:
                before_send()
            if not read:
                self._start(cancel)
            try:
                if method == "command":
                    self.journal.emit("plugins", "plugin.command_started", plugin_id=self.manifest.id, command_id=params["command_id"])
                result = self.peer.call(method, params, timeout=remaining, cancel=cancel,
                    on_progress=report if on_progress else None, before_send=before_send)
                if method == "command":
                    self.journal.emit("plugins", "plugin.command_completed", plugin_id=self.manifest.id, command_id=params["command_id"])
                return result
            except PluginCancelled:
                self.journal.emit("plugins", "plugin.cancelled", plugin_id=self.manifest.id)
                raise
            except ServiceError:
                # A declared application error does not kill a healthy provider.
                raise
            except Exception as exc:
                if exc is callback_error and not self.peer.closed.is_set():raise
                self.journal.exception("plugins", "plugin.failed", exc, plugin_id=self.manifest.id, command=method)
                self.registry.errors[self.manifest.id] = str(exc)
                self._notify_failure(exc)
                self.close()
                raise

    def cancel(self):
        if self.peer:
            self.peer.notify_cancel()
        # Cooperative cancellation gets a grace period; a stuck plugin cannot
        # delay the GUI thread or survive indefinitely.
        timer = threading.Timer(2.0, self.close)
        timer.daemon = True
        timer.start()

    def close(self):
        with self._lifecycle_lock:
            was_closed = self._closed
            self._closed = True
            if self.peer is not None:
                self.peer.close()
            elif self._connection is not None:
                self._connection.close()
            if self._tree is not None:
                self._tree.close()
            if self.process is not None and not was_closed:
                self.journal.emit("plugins", "plugin.stopped", plugin_id=self.manifest.id, exit_code=self.process.poll())


