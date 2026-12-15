"""Capture a visible Windows application's pixels without affecting desktop streams."""
from dataclasses import dataclass
from contextlib import closing
import ctypes
from ctypes import wintypes
import os
import sys
from threading import Condition, Thread

from PyQt5.QtCore import QRectF
from PyQt5.QtGui import QImage
from PyQt5.QtWidgets import QApplication


@dataclass(frozen=True)
class WindowTarget:
    handle: int
    bounds: tuple[int, int, int, int]
    crop: tuple[int, int, int, int]


def _contains(outer, inner):
    return (outer[0] <= inner[0] and outer[1] <= inner[1]
            and outer[2] >= inner[2] and outer[3] >= inner[3])


def _overlaps(a, b):
    return max(a[0], b[0]) < min(a[2], b[2]) and max(a[1], b[1]) < min(a[3], b[3])


def _cloaked(handle):
    value = wintypes.DWORD()
    get_attribute = ctypes.windll.dwmapi.DwmGetWindowAttribute
    return (get_attribute(wintypes.HWND(handle), 14, ctypes.byref(value), ctypes.sizeof(value)) == 0
            and value.value != 0)


def _can_capture(handle):
    affinity = wintypes.DWORD()
    return (ctypes.windll.user32.GetWindowDisplayAffinity(wintypes.HWND(handle), ctypes.byref(affinity))
            and affinity.value == 0)


def window_capture_target(region, excluded_pids=()):
    """Return one window when it owns every pixel in the selected rectangle."""
    if sys.platform != "win32" or os.environ.get("QT_QPA_PLATFORM") == "offscreen":
        return None
    import pywintypes
    import win32api
    import win32con
    import win32gui
    import win32process

    logical = region.toAlignedRect()
    screen = QApplication.screenAt(logical.center())
    if screen is None or not screen.geometry().contains(logical):
        return None
    excluded = {os.getpid(), *excluded_pids}
    try:
        monitors = (win32api.GetMonitorInfo(handle) for handle, _, _ in win32api.EnumDisplayMonitors())
        monitor = next((item for item in monitors if item["Device"].casefold() == screen.name().casefold()), None)
        if monitor is None:
            return None
        origin = monitor["Monitor"]
        geometry = screen.geometry()
        ratio = screen.devicePixelRatio()
        x = origin[0] + round((logical.x() - geometry.x()) * ratio)
        y = origin[1] + round((logical.y() - geometry.y()) * ratio)
        width, height = round(logical.width() * ratio), round(logical.height() * ratio)
        area = (x, y, x + width, y + height)
        handle = win32gui.GetTopWindow(0)
        while handle:
            bounds = win32gui.GetWindowRect(handle)
            if (win32gui.IsWindowVisible(handle) and not win32gui.IsIconic(handle)
                    and _overlaps(bounds, area)
                    and win32process.GetWindowThreadProcessId(handle)[1] not in excluded
                    and not _cloaked(handle)):
                break
            handle = win32gui.GetWindow(handle, win32con.GW_HWNDNEXT)
        if (not handle or win32gui.GetWindowLong(handle, win32con.GWL_EXSTYLE) & win32con.WS_EX_LAYERED
                or win32gui.GetClassName(handle) in ("Progman", "WorkerW", "Shell_TrayWnd")
                or not _can_capture(handle)):
            return None
        left, top = win32gui.ClientToScreen(handle, (0, 0))
        _, _, client_width, client_height = win32gui.GetClientRect(handle)
        if (not _contains(bounds, area)
                or not _contains((left, top, left + client_width, top + client_height), area)):
            return None
        return WindowTarget(handle, bounds, (x - bounds[0], y - bounds[1], width, height))
    except pywintypes.error:
        # Native windows can disappear or change placement during enumeration.
        return None


class _Bitmap:
    def __init__(self, source, size):
        import win32gui

        self.size = size
        self.dc = win32gui.CreateCompatibleDC(source)
        self.handle = None
        self.previous = None
        try:
            self.handle = win32gui.CreateCompatibleBitmap(source, *size)
            self.previous = win32gui.SelectObject(self.dc, self.handle)
        except Exception:
            self.close()
            raise

    def close(self):
        import win32gui

        if self.previous:
            win32gui.SelectObject(self.dc, self.previous)
        if self.handle:
            win32gui.DeleteObject(self.handle)
        win32gui.DeleteDC(self.dc)


class WindowCapture:
    """Reuse the PrintWindow surface and read back only the selected pixels."""

    def __init__(self):
        self.window = self.roi = self.pixels = None

    def close(self):
        for bitmap in (self.roi, self.window):
            if bitmap is not None:
                bitmap.close()
        self.window = self.roi = self.pixels = None

    def capture(self, target):
        import win32con
        import win32gui

        handle = target.handle
        left, top, right, bottom = target.bounds
        size = (right - left, bottom - top)
        x, y, width, height = target.crop
        if not _can_capture(handle) or win32gui.GetWindowRect(handle) != target.bounds:
            return None
        if self.window is None or self.window.size != size or self.roi is None or self.roi.size != (width, height):
            window_dc = win32gui.GetWindowDC(handle)
            try:
                if self.window is None or self.window.size != size:
                    old, self.window = self.window, None
                    if old is not None:
                        old.close()
                    self.window = _Bitmap(window_dc, size)
                if self.roi is None or self.roi.size != (width, height):
                    old, self.roi = self.roi, None
                    if old is not None:
                        old.close()
                    self.roi = _Bitmap(window_dc, (width, height))
                    self.pixels = ctypes.create_string_buffer(width * height * 4)
            finally:
                win32gui.ReleaseDC(handle, window_dc)
        print_window = ctypes.windll.user32.PrintWindow
        print_window.argtypes = [wintypes.HWND, wintypes.HDC, wintypes.UINT]
        print_window.restype = wintypes.BOOL
        # A successful PrintWindow can leave accelerated content blank.
        win32gui.PatBlt(self.window.dc, x, y, width, height, win32con.BLACKNESS)
        if not print_window(handle, self.window.dc, 2):
            return None
        win32gui.BitBlt(self.roi.dc, 0, 0, width, height, self.window.dc, x, y, win32con.SRCCOPY)
        get_pixels = ctypes.windll.gdi32.GetBitmapBits
        get_pixels.argtypes = [wintypes.HBITMAP, wintypes.LONG, ctypes.c_void_p]
        get_pixels.restype = wintypes.LONG
        if get_pixels(int(self.roi.handle), len(self.pixels), self.pixels) != len(self.pixels):
            return None
        return QImage(self.pixels.raw, width, height, width * 4, QImage.Format_RGB32).copy()


def capture_target_window(target, region, capture=None):
    """Read the target's compositor content on a worker thread."""
    if capture is None:
        with closing(WindowCapture()) as temporary:
            return capture_target_window(target, region, temporary)
    image = capture.capture(target)
    if image is None:
        return None
    if image.isNull():
        return None
    # Some accelerated windows return a black bitmap instead of their content.
    sample = image.scaled(32, 32).convertToFormat(QImage.Format_RGB888)
    if not any(sample.constBits().asstring(sample.byteCount())):
        return None
    return [(QRectF(region.toAlignedRect()), image)]


class WindowCaptureWorker:
    """A single native call can outlive its deadline, without stalling Qt."""

    def __init__(self, capture, completed):
        self.capture, self.completed = capture, completed
        self._condition = Condition()
        self._thread = self._job = None
        self._closed = self._reset = False

    def submit(self, job):
        with self._condition:
            self._job = job
            if self._thread is None:
                self._thread = Thread(target=self._run, name='ocr-window-capture', daemon=True)
                self._thread.start()
            self._condition.notify()

    def reset(self):
        with self._condition:
            self._reset = True
            self._condition.notify()

    def close(self):
        with self._condition:
            self._closed = True
            self._job = None
            self.completed = None
            self._condition.notify()

    def _run(self):
        with closing(WindowCapture()) as buffers:
            while True:
                with self._condition:
                    self._condition.wait_for(lambda: self._closed or self._reset or self._job is not None)
                    if self._closed:
                        return
                    job, self._job = self._job, None
                    reset, self._reset = self._reset, False
                if reset:
                    buffers.close()
                if job is None:
                    continue
                frames = None
                try:
                    if not job['cancel'].is_set():
                        frames = self.capture(job['target'], job['region'], buffers)
                except Exception:
                    pass  # The controller can fall back to the desktop.
                # A native capture can finish after the GUI has closed. Fence
                # only the queued signal emission, never the native call.
                with self._condition:
                    if self._closed:
                        return
                    self.completed(job, frames)
