"""Shared desktop process inspection, independent of Qt and engine adapters."""

from dataclasses import dataclass
import os

import psutil
import sys

if os.name == "nt":
    # Initialize the native inspector with the host, not on the first game click.
    from windows_process_runtime import process_entries as _windows_process_entries


@dataclass(frozen=True)
class ProcessEntry:
    pid: int
    ppid: int
    name: str


class RunningGameProcess:
    """Observe a user-started game without taking ownership of its lifetime."""
    def __init__(self, process):
        self._process = process
        self.pid = process.pid

    def poll(self):
        return None if self._process.is_running() else 0


def foreground_process_id() -> int:
    """Resolve the active desktop process without importing a GUI toolkit."""
    if sys.platform == "darwin":
        from AppKit import NSWorkspace
        application = NSWorkspace.sharedWorkspace().frontmostApplication()
        return int(application.processIdentifier()) if application else 0
    import ctypes
    if os.name == "nt":
        from ctypes import wintypes
        user32 = ctypes.WinDLL('user32', use_last_error=True)
        user32.GetForegroundWindow.restype = wintypes.HWND
        user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
        pid = wintypes.DWORD()
        user32.GetWindowThreadProcessId(user32.GetForegroundWindow(), ctypes.byref(pid))
        return pid.value
    if os.environ.get('WAYLAND_DISPLAY') or not os.environ.get('DISPLAY'):
        return 0
    from ctypes.util import find_library
    library = find_library('X11')
    if not library:
        return 0
    x11 = ctypes.CDLL(library)
    x11.XOpenDisplay.argtypes = [ctypes.c_char_p];x11.XOpenDisplay.restype = ctypes.c_void_p
    x11.XDefaultRootWindow.argtypes = [ctypes.c_void_p];x11.XDefaultRootWindow.restype = ctypes.c_ulong
    x11.XInternAtom.argtypes = [ctypes.c_void_p,ctypes.c_char_p,ctypes.c_int];x11.XInternAtom.restype = ctypes.c_ulong
    x11.XGetWindowProperty.argtypes = [ctypes.c_void_p,ctypes.c_ulong,ctypes.c_ulong,ctypes.c_long,ctypes.c_long,
        ctypes.c_int,ctypes.c_ulong,ctypes.POINTER(ctypes.c_ulong),ctypes.POINTER(ctypes.c_int),
        ctypes.POINTER(ctypes.c_ulong),ctypes.POINTER(ctypes.c_ulong),ctypes.POINTER(ctypes.c_void_p)]
    x11.XFree.argtypes=[ctypes.c_void_p];x11.XCloseDisplay.argtypes=[ctypes.c_void_p]
    display = x11.XOpenDisplay(None)
    if not display:
        return 0
    def property_value(window, name):
        actual, length, remaining = ctypes.c_ulong(),ctypes.c_ulong(),ctypes.c_ulong()
        format = ctypes.c_int();data=ctypes.c_void_p()
        status=x11.XGetWindowProperty(display,window,x11.XInternAtom(display,name,False),0,1,False,0,
            ctypes.byref(actual),ctypes.byref(format),ctypes.byref(length),ctypes.byref(remaining),ctypes.byref(data))
        try:
            return ctypes.cast(data,ctypes.POINTER(ctypes.c_ulong))[0] if status==0 and data and length.value and format.value==32 else 0
        finally:
            if data:x11.XFree(data)
    try:
        window=property_value(x11.XDefaultRootWindow(display),b'_NET_ACTIVE_WINDOW')
        return int(property_value(window,b'_NET_WM_PID')) if window else 0
    finally:
        x11.XCloseDisplay(display)


def process_entries() -> list[ProcessEntry]:
    if os.name == "nt":
        # Reading ppid/name/status separately for every Windows process is slow.
        return [ProcessEntry(*entry) for entry in _windows_process_entries()]
    entries = []
    for process in psutil.process_iter(["pid", "ppid", "name", "status"]):
        try:
            info = process.info
            if info["status"] != psutil.STATUS_ZOMBIE:
                entries.append(ProcessEntry(info["pid"], info["ppid"], info["name"] or ""))
        except (psutil.NoSuchProcess, psutil.AccessDenied):
            continue
    return entries


def process_executable_path(pid: int) -> str:
    if pid <= 0:
        return ""
    try:
        path = psutil.Process(pid).exe()
        return os.path.normcase(os.path.abspath(path)) if path else ""
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return ""


def process_ancestry(pid: int) -> set[int]:
    if pid <= 0:
        return set()
    if os.name == 'nt':
        # Windows retains a child's creator PID after its launcher exits.
        # psutil.parents() omits that exited launcher, breaking game handshakes.
        parents = {entry.pid: entry.ppid for entry in process_entries()}
        ancestors = {pid}
        while pid in parents:
            parent = parents[pid]
            if parent <= 0 or parent in ancestors:
                break
            ancestors.add(parent)
            pid = parent
        return ancestors
    try:
        return {pid, *(parent.pid for parent in psutil.Process(pid).parents() if parent.pid > 0)}
    except (psutil.NoSuchProcess, psutil.AccessDenied):
        return {pid}


def terminate_port_listener(process: psutil.Process, port: int, timeout: float = 2.0) -> bool:
    """Stop an identified owner only while it still listens on the app's port."""
    if process.pid == os.getpid():
        return False
    try:
        connections = process.net_connections(kind='tcp')
        if not any(connection.status == psutil.CONN_LISTEN
                   and connection.laddr.ip == '127.0.0.1'
                   and connection.laddr.port == port for connection in connections):
            return False
        process.terminate()
        try:
            process.wait(timeout)
        except psutil.TimeoutExpired:
            process.kill()
            process.wait(timeout)
        return True
    except psutil.NoSuchProcess:
        return True
    except psutil.AccessDenied as error:
        raise PermissionError(str(error)) from error
    except psutil.TimeoutExpired as error:
        raise TimeoutError(str(error)) from error
