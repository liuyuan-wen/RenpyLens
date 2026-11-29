"""Shared Frida process ownership and queued message dispatch."""
from __future__ import annotations
from contextlib import nullcontext
import os
from pathlib import Path
import queue
import threading
import uuid
import psutil

from .process_lease import NativeTextLease

def _launch_argv(exe_path: str, arguments: str) -> list[str]:
    if not arguments:
        return [exe_path]
    import ctypes
    from ctypes import wintypes
    shell = ctypes.WinDLL("shell32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    shell.CommandLineToArgvW.argtypes = [wintypes.LPCWSTR, ctypes.POINTER(ctypes.c_int)]
    shell.CommandLineToArgvW.restype = ctypes.POINTER(wintypes.LPWSTR)
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    count = ctypes.c_int()
    argv = shell.CommandLineToArgvW(f'"{exe_path}" {arguments}', ctypes.byref(count))
    if not argv:
        raise ctypes.WinError(ctypes.get_last_error())
    try:
        return [argv[index] for index in range(count.value)]
    finally:
        kernel.LocalFree(argv)


class FridaBridge:
    engine_label = "Native engine"
    startup_observer_factory = None
    def __init__(self, session_id, source_path, receive):
        self.session_id = session_id
        self.graph_id = uuid.uuid4().hex
        self.source_path = Path(source_path)
        self.receive = receive
        self.pid = 0
        self._process = None
        self._session = None
        self._lease = None
        self._script = None
        self._connected = False
        self._closed = threading.Event()
        self._messages = queue.Queue()
        self._worker = None
        self._sequence = 0

    @property
    def connected(self):
        return self._connected and not self._closed.is_set()

    def _spawn_guard(self, exe_path):
        """Optional loader guard for this newly spawned, suspended player."""
        return nullcontext()

    def start(self, exe_path, *, arguments="", working_directory=None, attach=False, pid=None):
        import frida
        device = frida.get_local_device()
        spawned = False
        phase = "prepare"
        factory = type(self).startup_observer_factory
        observer = factory(exe_path) if factory else None

        def event(name, **fields):
            if observer:
                observer(name, pid=self.pid, owned=spawned, **fields)

        def cleanup_event(name, **fields):
            # Diagnostics and cleanup must not replace the original startup error.
            try:
                event(name, **fields)
            except Exception as diagnostic_error:
                print(f"[NativeBridge] Startup diagnostic: {diagnostic_error}")

        try:
            if attach:
                expected = os.path.normcase(os.path.abspath(exe_path))
                if pid is not None:
                    process = psutil.Process(pid)
                    if os.path.normcase(os.path.abspath(process.exe())) == expected:
                        self.pid = pid
                else:
                    for process in psutil.process_iter(["exe"]):
                        if process.info["exe"] and os.path.normcase(process.info["exe"]) == expected:
                            self.pid = process.pid
                            break
                if not self.pid:
                    raise ProcessLookupError("The selected game is no longer running")
            else:
                phase = "spawn"
                event("spawn_enter")
                self.pid = device.spawn(_launch_argv(exe_path, arguments),
                                        cwd=working_directory or str(Path(exe_path).parent))
                spawned = True
                # Audit observers establish their retained process identity here,
                # before any loader guard or attach can fail.
                event("spawn_return")
            self._process = psutil.Process(self.pid)
            self._lease = NativeTextLease(self.pid)
            phase = "guard"
            event("guard_enter")
            with self._spawn_guard(exe_path) if spawned else nullcontext():
                event("guard_ready")
                phase = "attach"
                event("attach_enter")
                self._session = device.attach(self.pid)
                event("attach_return")
                self._session.on("detached", self._on_detached)
                source = self._source()
                phase = "create"
                event("create_enter")
                self._script = self._session.create_script(source)
                event("create_return")
                self._script.on("message", self._on_message)
                self._connected = True
                phase = "load"
                event("load_enter")
                self._script.load()
                event("load_return")
                phase = "status"
                event("status_enter")
                status = self._script.exports_sync.status()
                event("status_return", status=status)
                if status["loaded"] and not status["hooked"]:
                    raise RuntimeError(status.get("error") or f"{self.engine_label}: no supported runtime hook")
            if spawned:
                phase = "resume"
                event("resume_enter")
                device.resume(self.pid)
                event("resume_return")
            self._worker = threading.Thread(target=self._dispatch, daemon=True, name="native-dialogue")
            self._worker.start()
            return self
        except Exception as exc:
            # Keep the original exception/type/traceback, including on cleanup failure.
            exc.add_note(f"{self.engine_label} startup failed: phase={phase}, pid={self.pid}, owned={spawned}")
            cleanup_event("startup_error", phase=phase, error_type=type(exc).__name__, error=str(exc), session_attached=self._session is not None)
            cleanup_event("pre_cleanup", phase=phase)
            cleanup_event("cleanup_enter")
            try:
                cleanup_event("close_enter")
                self.close()
                cleanup_event("close_return")
            except Exception as cleanup_error:
                cleanup_event("close_error", error_type=type(cleanup_error).__name__, error=str(cleanup_error))
            if spawned:
                try:
                    cleanup_event("kill_enter")
                    device.kill(self.pid)
                    cleanup_event("kill_return")
                except Exception as cleanup_error:
                    cleanup_event("kill_error", error_type=type(cleanup_error).__name__, error=str(cleanup_error))
            cleanup_event("cleanup_return")
            raise
        finally:
            if observer:
                try:
                    observer.close()
                except Exception as diagnostic_error:
                    print(f"[NativeBridge] Startup diagnostic close: {diagnostic_error}")

    def poll(self):
        return None if self._process and self._process.is_running() else 0

    def presentation(self, message):
        if not self.connected:
            raise RuntimeError('The game text connection ended')
        self._script.exports_sync.presentation(message)

    def _on_message(self, message, _data):
        if message.get("type") == "send":
            self._messages.put(message["payload"])
        elif message.get("type") == "error":
            self._messages.put({"type": "bridge_error", "message": message.get("description", "Native hook failed")})

    def _on_detached(self, reason, _crash=None):
        self._connected = False
        if self._lease:
            self._lease.release()
        if reason not in {"application-requested", "process-terminated"}:
            self._messages.put({"type": "bridge_error", "message": f"{self.engine_label} bridge detached: {reason}"})

    def _source(self):
        return self.source_path.read_text(encoding="utf-8")

    def _packet(self, payload):
        return payload

    @staticmethod
    def dialogue_metadata(payload):
        result = {}
        if payload.get('history_position') is not None:
            result['history_position'] = payload['history_position']
        elif payload.get('visit') is not None:
            result['history_position'] = {'visit':str(payload['visit'])}
        for key in ('location', 'native_history'):
            if payload.get(key) is not None:
                result[key] = payload[key]
        return result

    def _dispatch(self):
        while not self._closed.is_set():
            payload = self._messages.get()
            if payload is None or self._closed.is_set():
                return
            try:
                packet = self._packet(payload)
                for item in (packet if isinstance(packet, list) else [packet]):
                    if item and not self._closed.is_set():
                        if item.get('type') == 'current':
                            for key, value in self.dialogue_metadata(payload).items():
                                item.setdefault(key, value)
                        self.receive(item)
            except Exception as exc:
                if not self._closed.is_set():
                    self.receive({"type":"bridge_error", "message":f"{self.engine_label}: {exc}"})

    def close(self):
        if self._closed.is_set():
            return
        self._closed.set()
        self._connected = False
        self._messages.put(None)
        if self._session:
            try:
                self._before_detach()
            except Exception as exc:
                print(f"[NativeBridge] Cleanup: {exc}")
            try:
                detached = self._detach_session()
            except Exception as exc:
                # An exit can race the monitor's normal detach.
                print(f"[NativeBridge] Detach: {exc}")
            else:
                if self._lease and (detached is True or self._session.is_detached is True):
                    self._lease.release()
            self._session = None
        elif self._lease:
            self._lease.release()

    def _before_detach(self):
        pass

    def _detach_session(self):
        self._session.detach()
        return True
