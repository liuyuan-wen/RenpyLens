"""Manage a lazily launched Qt overlay using the shared Python runtime."""
import secrets
import socket
import subprocess
import sys
import threading
import time
from pathlib import Path
from renpylens_sdk.rpc import RpcPeer, receive
from core import logging as journal
from window_picker import register_window_process


class OverlayProcess:
    def __init__(self, *, config, handle, on_visibility, on_disconnect):
        self.handle = handle
        self.on_visibility = on_visibility
        self.on_disconnect = on_disconnect
        self.peer = None
        self.visible = False
        self.passthrough = bool(config.get('overlay_passthrough', False))
        self._closing = False
        self._ready = threading.Event()
        self._startup_import_error = None
        self._picking_game_window = False
        listener = socket.socket()
        listener.bind(("127.0.0.1",0))
        listener.listen(1)
        listener.settimeout(.25)
        token = secrets.token_hex(32)
        journal.register_secrets(token, sensitive=True)
        args = ["--overlay",str(listener.getsockname()[1]),token]
        command = [sys.executable,*args] if getattr(sys,"frozen",False) else [sys.executable,str(Path(__file__).parents[1]/"runtime.py"),*args]
        self.process = subprocess.Popen(command,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform=="win32" else 0)
        self._release_window_process = register_window_process(self.process.pid)
        def diagnostics():
            with self.process.stderr as stream:
                for line in iter(lambda: stream.readline(65536), b""):
                    message = line.decode("utf-8", "replace")
                    if message.startswith('RENPYLENS_DIAGNOSTIC '):
                        import json
                        try:record = json.loads(message[len('RENPYLENS_DIAGNOSTIC '):])
                        except ValueError:
                            journal.emit('desktop','overlay.diagnostic_invalid',level='WARNING',reason='invalid_record')
                            continue
                        details = record.get('details',{})
                        if details.get('error_type') == 'ModuleNotFoundError' and details.get('missing_module'):
                            self._startup_import_error = f"ModuleNotFoundError: No module named {details['missing_module']!r}"
                        journal.emit(record.get('module','desktop'),record.get('event','overlay.failed'),
                                     level=record.get('level','ERROR'),**{**record.get('details',{}),'process':'overlay'})
                        continue
                    if message.startswith(("ModuleNotFoundError:", "ImportError:")):
                        self._startup_import_error = message.strip()
                    journal.emit("desktop", "overlay.output", message, level="DEBUG", body=True, process="overlay")
        diagnostic_thread = threading.Thread(target=diagnostics, name="overlay-diagnostics", daemon=True)
        diagnostic_thread.start()
        journal.emit("desktop", "overlay.started", pid=self.process.pid, process="overlay")
        try:
            deadline = time.monotonic() + 15
            while True:
                try:
                    conn, _ = listener.accept()
                    break
                except socket.timeout:
                    exit_code = self.process.poll()
                    if exit_code is not None:
                        diagnostic_thread.join(timeout=1)
                        raise RuntimeError(self._startup_import_error or
                                           f"Translation overlay exited during startup (exit code {exit_code})")
                    if time.monotonic() >= deadline:
                        raise TimeoutError("Translation overlay did not connect")
            conn.settimeout(5)
            if receive(conn) != {"token":token}:
                conn.close()
                raise RuntimeError("Overlay authentication failed")
            conn.settimeout(None)
            self.peer = RpcPeer(conn,self._handle,on_event=self._event)
            if not self._ready.wait(10) or self.peer.closed.is_set():
                raise RuntimeError("Translation overlay did not become ready")
            self.notify("config",config)
        except Exception as error:
            self._release_window_process()
            journal.exception("desktop", "overlay.start_failed", error, process="overlay")
            if self.peer is not None:
                self.peer.close()
            if self.process.poll() is None:
                self.process.terminate()
            self.process.wait(timeout=2)
            raise
        finally:
            listener.close()
        self._watcher = threading.Thread(target=self._watch_connection,daemon=True,name="overlay-lifecycle")
        self._watcher.start()

    def _event(self, method, params):
        if method == "ready":
            self._ready.set()
        elif method == 'diagnostic':
            journal.emit('translation', params['event'], process='overlay',
                         **{key:value for key,value in params.items() if key != 'event'})
        elif method == "visibility" and not self._closing:
            self._visibility_changed(params["visible"])
        elif method == "interaction" and not self._closing:
            if self.passthrough != params["passthrough"]:
                journal.emit("desktop", "overlay.interaction", passthrough=params["passthrough"])
            self.passthrough = params["passthrough"]
            self.on_visibility({"visible":self.visible,"passthrough":self.passthrough})

    def _visibility_changed(self, visible):
        from core import logging as journal
        if self.visible != visible:
            journal.emit("desktop", "overlay.shown" if visible else "overlay.hidden", process="overlay")
        self.visible = visible
        self.on_visibility({"visible":visible,"passthrough":self.passthrough})

    def _watch_connection(self):
        self.peer.closed.wait()
        self._release_window_process()
        self._visibility_changed(False)
        if not self._closing:
            self.on_disconnect(self._picking_game_window)
            from core import logging as journal
            journal.emit("desktop", "overlay.disconnected", level="ERROR", exit_code=self.process.poll())

    @property
    def closed(self):
        return self.process.poll() is not None or self.peer.closed.is_set()

    def _handle(self, method, params):
        if method == 'games.pick_window':
            self._picking_game_window = True
            try:
                return self.handle(method, params)
            finally:
                self._picking_game_window = False
        return self.handle(method, params)

    def notify(self, method, params):
        if method=='display':params={**params,'_overlay_sent_at':time.perf_counter()}
        self.peer.notify(method,params)

    def command(self, method, params=None):
        return self.peer.call(method,params or {},timeout=65 if method.startswith('fonts.') else 35 if method in ("flush", "flush_config") else 10)

    def flush(self):
        if not self.peer.closed.is_set():
            self.command("flush")

    def close(self):
        self._closing = True
        self.peer.close()
        try:
            self.process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            self.process.terminate()
            self.process.wait(timeout=2)
        self._watcher.join(timeout=2)
