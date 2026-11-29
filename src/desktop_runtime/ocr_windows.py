"""Capture a visible Windows application's pixels without affecting desktop streams."""
from dataclasses import dataclass
from contextlib import ExitStack
import ctypes
from ctypes import wintypes
import os
import sys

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


def capture_target_window(target, region):
    """Read the target's compositor content on a worker thread."""
    import win32gui
    import win32ui

    handle = target.handle
    left, top, right, bottom = target.bounds
    width, height = right - left, bottom - top
    if not _can_capture(handle) or win32gui.GetWindowRect(handle) != target.bounds:
        return None
    with ExitStack() as resources:
        window_dc = win32gui.GetWindowDC(handle)
        resources.callback(win32gui.ReleaseDC, handle, window_dc)
        source = win32ui.CreateDCFromHandle(window_dc)
        destination = source.CreateCompatibleDC()
        resources.callback(destination.DeleteDC)
        bitmap = win32ui.CreateBitmap()
        bitmap.CreateCompatibleBitmap(source, width, height)
        previous = destination.SelectObject(bitmap)
        resources.callback(destination.SelectObject, previous)
        print_window = ctypes.windll.user32.PrintWindow
        print_window.argtypes = [wintypes.HWND, wintypes.HDC, wintypes.UINT]
        print_window.restype = wintypes.BOOL
        if not print_window(handle, destination.GetSafeHdc(), 2):
            return None
        pixels = bitmap.GetBitmapBits(True)
        if len(pixels) != width * height * 4:
            return None
        image = QImage(pixels, width, height, width * 4, QImage.Format_RGB32).copy(*target.crop)
    if image.isNull():
        return None
    # Some accelerated windows return a black bitmap instead of their content.
    sample = image.scaled(32, 32).convertToFormat(QImage.Format_RGB888)
    if not any(sample.constBits().asstring(sample.byteCount())):
        return None
    return [(QRectF(region.toAlignedRect()), image)]
