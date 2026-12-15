"""Manage a lazily launched Qt overlay using the shared Python runtime."""
import os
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


class _HandshakeReader:
    """Keep partial RPC frames intact while polling the startup cancellation."""
    def __init__(self, connection, cancel):
        self.connection = connection
        self.cancel = cancel
        self.deadline = time.monotonic() + 5
        connection.settimeout(.1)

    def recv(self, size):
        while time.monotonic() < self.deadline:
            if self.cancel is not None and self.cancel.is_set():
                raise RuntimeError("Overlay startup was cancelled")
            try:
                return self.connection.recv(size)
            except socket.timeout:
                continue
        raise TimeoutError("Overlay authentication timed out")


class OverlayProcess:
    supports_start_cancellation = True

    def __init__(self, *, config, handle, on_visibility, on_disconnect, cancel_start=None):
        self.handle = handle
        self.on_visibility = on_visibility
        self.on_disconnect = on_disconnect
        self.peer = None
        self.frame_peer = None
        self.visible = False
        self.passthrough = bool(config.get('overlay_passthrough', False))
        self._closing = False
        self._ready = threading.Event()
        self._startup_import_error = None
        self._picking_game_window = False
        self._display_observation = None
        listener = socket.socket()
        listener.bind(("127.0.0.1",0))
        listener.listen(1)
        listener.settimeout(.25)
        token = secrets.token_hex(32)
        journal.register_secrets(token, sensitive=True)
        args = ["--overlay",str(listener.getsockname()[1]),token]
        command = [sys.executable,*args] if getattr(sys,"frozen",False) else [sys.executable,str(Path(__file__).parents[1]/"runtime.py"),*args]
        self.process = subprocess.Popen(command,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.PIPE,
            env={**os.environ, 'RENPYLENS_OVERLAY_FRAME_LANE': '1'},
            creationflags=subprocess.CREATE_NO_WINDOW if sys.platform=="win32" else 0)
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
        conn = None
        frames = None
        self._release_window_process = None
        try:
            self._release_window_process = register_window_process(self.process.pid)
            diagnostic_thread = threading.Thread(target=diagnostics, name="overlay-diagnostics", daemon=True)
            diagnostic_thread.start()
            journal.emit("desktop", "overlay.started", pid=self.process.pid, process="overlay")
            deadline = time.monotonic() + 15
            def accept_connection():
                while True:
                    if cancel_start is not None and cancel_start.is_set():
                        raise RuntimeError("Overlay startup was cancelled")
                    try:
                        return listener.accept()[0]
                    except socket.timeout:
                        exit_code = self.process.poll()
                        if exit_code is not None:
                            diagnostic_thread.join(timeout=1)
                            raise RuntimeError(self._startup_import_error or
                                               f"Translation overlay exited during startup (exit code {exit_code})")
                        if time.monotonic() >= deadline:
                            raise TimeoutError("Translation overlay did not connect")

            conn = accept_connection()
            conn.setsockopt(socket.IPPROTO_TCP,socket.TCP_NODELAY,1)
            if receive(_HandshakeReader(conn, cancel_start)) != {"token":token}:
                raise RuntimeError("Overlay authentication failed")
            frames = accept_connection()
            if receive(_HandshakeReader(frames, cancel_start)) != {'token': token, 'lane': 'ocr-frame'}:
                raise RuntimeError("Overlay frame connection authentication failed")
            conn.settimeout(None)
            frames.settimeout(None)
            self.frame_peer = RpcPeer(frames, self._handle_frame)
            self.peer = RpcPeer(conn,self._handle,on_event=self._event)
            deadline = time.monotonic() + 10
            while not self._ready.wait(.05):
                if cancel_start is not None and cancel_start.is_set():
                    raise RuntimeError("Overlay startup was cancelled")
                if self.peer.closed.is_set() or time.monotonic() >= deadline:
                    raise RuntimeError("Translation overlay did not become ready")
            if self.peer.closed.is_set():
                raise RuntimeError("Translation overlay did not become ready")
            self.notify("config",config)
            self._watcher = threading.Thread(target=self._watch_connection,daemon=True,name="overlay-lifecycle")
            self._watcher.start()
        except Exception as error:
            if self._release_window_process is not None:
                self._release_window_process()
            if cancel_start is None or not cancel_start.is_set():
                journal.exception("desktop", "overlay.start_failed", error, process="overlay")
            try:
                if self.frame_peer is not None:
                    self.frame_peer.close()
                elif frames is not None:
                    frames.close()
                if self.peer is not None:
                    self.peer.close()
                elif conn is not None:
                    conn.close()
            finally:
                self._terminate_and_wait()
            raise
        finally:
            listener.close()

    def _terminate_and_wait(self):
        if self.process.poll() is None:
            self.process.terminate()
        try:
            self.process.wait(timeout=2)
        except subprocess.TimeoutExpired:
            self.process.kill()
            self.process.wait()

    def _event(self, method, params):
        if method == "ready":
            self._ready.set()
        elif method == 'overlay.font_receipt' and not self._closing:
            self.handle(method, params)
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
        self.frame_peer.close()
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

    def _handle_frame(self, method, params):
        if method != 'ocr.frame':
            raise ValueError('Only OCR frames use the frame connection')
        return self.handle(method, params)

    def notify(self, method, params):
        if method == 'display':
            params = {**params, '_overlay_sent_at':time.perf_counter()}
            page = params.get('visible_page')
            diagnostic = params.get('diagnostic') or {}
            if diagnostic.get('page_key') and page:
                self._display_observation = (page[:3], {key:diagnostic[key] for key in (
                    'page_key', 'trace_id', 'content_kind', 'body_slot') if key in diagnostic})
            elif page and self._display_observation and self._display_observation[0] == page[:3]:
                # Queue coalescing can replace the diagnostic-bearing revision.
                # Carry its witness metadata privately, without another log event.
                params['_overlay_observation'] = self._display_observation[1]
            else:
                self._display_observation = None
        elif method == 'reset_content':
            self._display_observation = None
        self.peer.notify(method,params)

    def command(self, method, params=None):
        return self.peer.call(method,params or {},timeout=65 if method.startswith('fonts.') else 35 if method in ("flush", "flush_config") else 10)

    def consumer_statistics(self):
        """Read the current worker's counters on its Qt thread."""
        return self.command('consumer_statistics')

    def flush(self):
        if not self.peer.closed.is_set():
            self.command("flush")

    def close(self):
        self._closing = True
        try:
            self.frame_peer.close()
            self.peer.close()
        finally:
            try:
                self.process.wait(timeout=2)
            except subprocess.TimeoutExpired:
                self._terminate_and_wait()
        if self._watcher is not threading.current_thread():
            self._watcher.join(timeout=2)
