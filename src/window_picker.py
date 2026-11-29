"""Pick an external desktop window without importing a GUI toolkit."""
from contextlib import contextmanager
import ctypes
import os
import sys

from i18n import tr


_window_processes = set()


def register_window_process(pid):
    """Exclude a host-owned window process until its owner releases it."""
    _window_processes.add(pid)
    return lambda: _window_processes.discard(pid)


def pick_window_process(cancel):
    # Start armed only after the click which opened the picker has ended.
    previous = True
    own_processes = {os.getpid(), os.getppid()}
    with _desktop_pointer() as pointer:
        while not cancel.is_set():
            pressed, escape = pointer.buttons()
            if escape:
                return 0
            if pressed and not previous:
                pid = pointer.process_at_cursor()
                # Games launched by the core are descendants too. Only ignore
                # the actual application windows, not the whole process tree.
                if pid and pid not in own_processes and pid not in _window_processes:
                    return pid
            previous = pressed
            cancel.wait(.01)
    return 0


@contextmanager
def _desktop_pointer():
    if os.name == 'nt':
        yield WindowsPointer()
    elif sys.platform == 'darwin':
        yield MacPointer()
    elif os.environ.get('DISPLAY') and not os.environ.get('WAYLAND_DISPLAY'):
        pointer = X11Pointer()
        try:
            yield pointer
        finally:
            pointer.close()
    else:
        raise RuntimeError(str(tr('dialog.window_pick_unavailable')))


class WindowsPointer:
    def __init__(self):
        from ctypes import wintypes
        self.point_type = wintypes.POINT
        self.user32 = ctypes.WinDLL('user32', use_last_error=True)
        self.user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
        self.user32.GetAsyncKeyState.restype = ctypes.c_short
        self.user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]
        self.user32.WindowFromPoint.argtypes = [wintypes.POINT]
        self.user32.WindowFromPoint.restype = wintypes.HWND
        self.user32.GetAncestor.argtypes = [wintypes.HWND, ctypes.c_uint]
        self.user32.GetAncestor.restype = wintypes.HWND
        self.user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]

    def buttons(self):
        return bool(self.user32.GetAsyncKeyState(1) & 0x8000), bool(self.user32.GetAsyncKeyState(0x1B) & 0x8000)

    def process_at_cursor(self):
        from ctypes import wintypes
        point, pid = self.point_type(), wintypes.DWORD()
        if not self.user32.GetCursorPos(ctypes.byref(point)):
            raise ctypes.WinError(ctypes.get_last_error())
        window = self.user32.GetAncestor(self.user32.WindowFromPoint(point), 2)  # GA_ROOT
        self.user32.GetWindowThreadProcessId(window, ctypes.byref(pid))
        return pid.value


class MacPointer:
    def __init__(self):
        class Point(ctypes.Structure):
            _fields_ = [('x', ctypes.c_double), ('y', ctypes.c_double)]
        self.cg = ctypes.CDLL('/System/Library/Frameworks/CoreGraphics.framework/CoreGraphics')
        self.cf = ctypes.CDLL('/System/Library/Frameworks/CoreFoundation.framework/CoreFoundation')
        self.cg.CGEventSourceButtonState.argtypes = [ctypes.c_int, ctypes.c_uint32]
        self.cg.CGEventSourceButtonState.restype = ctypes.c_bool
        self.cg.CGEventSourceKeyState.argtypes = [ctypes.c_int, ctypes.c_uint16]
        self.cg.CGEventSourceKeyState.restype = ctypes.c_bool
        self.cg.CGEventCreate.argtypes = [ctypes.c_void_p]
        self.cg.CGEventCreate.restype = ctypes.c_void_p
        self.cg.CGEventGetLocation.argtypes = [ctypes.c_void_p]
        self.cg.CGEventGetLocation.restype = Point
        self.cg.CGWindowListCopyWindowInfo.argtypes = [ctypes.c_uint32, ctypes.c_uint32]
        self.cg.CGWindowListCopyWindowInfo.restype = ctypes.c_void_p
        self.cf.CFPropertyListCreateData.argtypes = [ctypes.c_void_p, ctypes.c_void_p, ctypes.c_long, ctypes.c_ulong, ctypes.c_void_p]
        self.cf.CFPropertyListCreateData.restype = ctypes.c_void_p
        self.cf.CFDataGetLength.argtypes = [ctypes.c_void_p]
        self.cf.CFDataGetLength.restype = ctypes.c_long
        self.cf.CFDataGetBytePtr.argtypes = [ctypes.c_void_p]
        self.cf.CFDataGetBytePtr.restype = ctypes.c_void_p
        self.cf.CFRelease.argtypes = [ctypes.c_void_p]

    def buttons(self):
        return self.cg.CGEventSourceButtonState(1, 0), self.cg.CGEventSourceKeyState(1, 53)

    def process_at_cursor(self):
        import plistlib
        event = self.cg.CGEventCreate(None)
        if not event:
            raise RuntimeError(str(tr('dialog.window_pick_unavailable')))
        try:
            point = self.cg.CGEventGetLocation(event)
        finally:
            self.cf.CFRelease(event)
        windows = self.cg.CGWindowListCopyWindowInfo(1 | 16, 0)  # On screen, excluding desktop elements.
        if not windows:
            return 0
        try:
            data = self.cf.CFPropertyListCreateData(None, windows, 100, 0, None)
            if not data:
                return 0
            try:
                items = plistlib.loads(ctypes.string_at(self.cf.CFDataGetBytePtr(data), self.cf.CFDataGetLength(data)))
            finally:
                self.cf.CFRelease(data)
        finally:
            self.cf.CFRelease(windows)
        for window in items:
            bounds = window['kCGWindowBounds']
            if (window.get('kCGWindowLayer', 0) == 0
                    and bounds['X'] <= point.x < bounds['X'] + bounds['Width']
                    and bounds['Y'] <= point.y < bounds['Y'] + bounds['Height']):
                return int(window['kCGWindowOwnerPID'])
        return 0


class X11Pointer:
    def __init__(self):
        from ctypes.util import find_library
        self.x = ctypes.CDLL(find_library('X11') or 'libX11.so.6')
        x, ptr, ulong = self.x, ctypes.c_void_p, ctypes.c_ulong
        x.XOpenDisplay.argtypes = [ctypes.c_char_p]; x.XOpenDisplay.restype = ptr
        x.XDefaultRootWindow.argtypes = [ptr]; x.XDefaultRootWindow.restype = ulong
        x.XQueryPointer.argtypes = [ptr, ulong, ctypes.POINTER(ulong), ctypes.POINTER(ulong),
                                   *([ctypes.POINTER(ctypes.c_int)] * 4), ctypes.POINTER(ctypes.c_uint)]
        x.XQueryKeymap.argtypes = [ptr, ctypes.c_char_p]
        x.XKeysymToKeycode.argtypes = [ptr, ulong]; x.XKeysymToKeycode.restype = ctypes.c_ubyte
        x.XInternAtom.argtypes = [ptr, ctypes.c_char_p, ctypes.c_int]; x.XInternAtom.restype = ulong
        x.XGetWindowProperty.argtypes = [ptr, ulong, ulong, ctypes.c_long, ctypes.c_long, ctypes.c_int, ulong,
                                        ctypes.POINTER(ulong), ctypes.POINTER(ctypes.c_int), ctypes.POINTER(ulong),
                                        ctypes.POINTER(ulong), ctypes.POINTER(ptr)]
        x.XFree.argtypes = [ptr]; x.XCloseDisplay.argtypes = [ptr]
        self.display = x.XOpenDisplay(None)
        if not self.display:
            raise RuntimeError(str(tr('dialog.window_pick_unavailable')))
        self.root = x.XDefaultRootWindow(self.display)
        self.escape = x.XKeysymToKeycode(self.display, 0xFF1B)
        self.pid_atom = x.XInternAtom(self.display, b'_NET_WM_PID', False)

    def _pointer(self, window):
        root, child = ctypes.c_ulong(), ctypes.c_ulong()
        coordinates = [ctypes.c_int() for _ in range(4)]
        mask = ctypes.c_uint()
        self.x.XQueryPointer(self.display, window, ctypes.byref(root), ctypes.byref(child),
                             *(ctypes.byref(value) for value in coordinates), ctypes.byref(mask))
        return child.value, mask.value

    def buttons(self):
        _, mask = self._pointer(self.root)
        keys = ctypes.create_string_buffer(32)
        self.x.XQueryKeymap(self.display, keys)
        return bool(mask & 256), bool(keys.raw[self.escape // 8] & (1 << (self.escape % 8)))

    def process_at_cursor(self):
        window, _ = self._pointer(self.root)
        while window:
            actual, count, remaining = ctypes.c_ulong(), ctypes.c_ulong(), ctypes.c_ulong()
            fmt, data = ctypes.c_int(), ctypes.c_void_p()
            status = self.x.XGetWindowProperty(self.display, window, self.pid_atom, 0, 1, False, 0,
                ctypes.byref(actual), ctypes.byref(fmt), ctypes.byref(count), ctypes.byref(remaining), ctypes.byref(data))
            try:
                if status == 0 and data and count.value and fmt.value == 32:
                    return int(ctypes.cast(data, ctypes.POINTER(ctypes.c_ulong))[0])
            finally:
                if data:
                    self.x.XFree(data)
            window, _ = self._pointer(window)
        return 0

    def close(self):
        self.x.XCloseDisplay(self.display)
