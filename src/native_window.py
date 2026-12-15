"""The small native part of a desktop overlay; called on the Qt UI thread."""

import os
import sys

if sys.platform == "win32":
    from ctypes.wintypes import MSG


def is_left_mouse_activation(event_type, message):
    """Inspect the Windows pre-click activation message, before Qt focuses."""
    if sys.platform != "win32" or event_type != b"windows_generic_MSG":
        return False
    msg = MSG.from_address(int(message))
    # WM_MOUSEACTIVATE carries the initiating mouse message in HIWORD(lParam).
    return msg.message == 0x0021 and ((msg.lParam >> 16) & 0xffff) == 0x0201


def prepare_native_window(widget):
    """Create platform handles used by interaction before the first drag."""
    widget.winId()
    if sys.platform == "win32":
        # These imports load native cursor/window bindings. Doing it while the
        # overlay is appearing avoids a one-time pause in the first drag.
        import win32con  # noqa: F401
        import win32gui  # noqa: F401


def main_taskbar_window(pid):
    if sys.platform != "win32":
        return None
    import win32gui
    import win32process

    matches = []

    def find(handle, _):
        if (win32gui.GetClassName(handle) == "Tauri Window"
                and win32gui.GetWindowText(handle) == "RenpyLens"
                and win32process.GetWindowThreadProcessId(handle)[1] == pid):
            matches.append(handle)
        return True

    win32gui.EnumWindows(find, None)
    return matches[0] if len(matches) == 1 else None


def taskbar_window_visible(handle):
    import win32gui

    return bool(win32gui.IsWindowVisible(handle)) and not win32gui.IsIconic(handle)


def set_input_passthrough(widget, enabled):
    """Change only input handling; preserve geometry, opacity and topmost state."""
    if os.environ.get('QT_QPA_PLATFORM', '').casefold() == 'offscreen':
        return
    if sys.platform == 'win32':
        import win32con
        import win32gui
        handle = int(widget.winId())
        flags = win32gui.GetWindowLong(handle, win32con.GWL_EXSTYLE)
        mask = win32con.WS_EX_TRANSPARENT
        win32gui.SetWindowLong(handle, win32con.GWL_EXSTYLE,
                              flags | mask if enabled else flags & ~mask)
    elif sys.platform == 'darwin':
        import objc
        view = objc.objc_object(c_void_p=int(widget.winId()))
        view.window().setIgnoresMouseEvents_(enabled)
    else:
        from PyQt5.QtCore import Qt
        widget.winId()
        widget.windowHandle().setFlag(Qt.WindowTransparentForInput, enabled)


if sys.platform == "darwin":
    from Foundation import NSObject

    class RenpyLensPointerTracker(NSObject):
        """Forward Qt's tracking events and refresh an inactive panel's cursor."""

        def mouseEntered_(self, event):
            self.delegate.mouseEntered_(event)
            self.view.cursorUpdate_(event)

        def mouseMoved_(self, event):
            self.delegate.mouseMoved_(event)
            self.view.cursorUpdate_(event)

        def mouseExited_(self, event):
            self.delegate.mouseExited_(event)


def configure_pointer_tracking(widget):
    """Let a macOS overlay track hovering while the game has focus."""
    if sys.platform != "darwin" or os.environ.get("QT_QPA_PLATFORM", "").casefold() == "offscreen":
        return
    import objc
    from AppKit import (
        NSTrackingArea, NSTrackingActiveInActiveApp, NSTrackingActiveAlways,
        NSTrackingCursorUpdate,
    )

    view = objc.objc_object(c_void_p=int(widget.winId()))
    # NSTrackingArea does not retain its owner. Keep the forwarding objects
    # alive with the Qt widget; the original owner still processes Qt events.
    trackers = []
    for area in view.trackingAreas():
        options = area.options()
        if options & NSTrackingActiveInActiveApp:
            tracker = RenpyLensPointerTracker.alloc().init()
            tracker.view = view
            tracker.delegate = area.owner()
            # AppKit omits cursorUpdate for ActiveAlways, so the tracker
            # refreshes it after forwarding enter/move to Qt.
            options = (options & ~(NSTrackingActiveInActiveApp | NSTrackingCursorUpdate)) | NSTrackingActiveAlways
            replacement = NSTrackingArea.alloc().initWithRect_options_owner_userInfo_(
                area.rect(), options, tracker, area.userInfo(),
            )
            view.removeTrackingArea_(area)
            view.addTrackingArea_(replacement)
            trackers.append(tracker)
    if trackers:
        widget._native_pointer_trackers = trackers


def configure_overlay_behavior(widget):
    """Keep the macOS panel available across spaces at the ordinary floating level.

    Qt's WindowStaysOnTopHint handles normal stacking. Do not repeatedly raise
    the window: screenshot tools and other floating windows must stay usable.
    """
    if sys.platform != "darwin" or os.environ.get("QT_QPA_PLATFORM", "").casefold() == "offscreen":
        return
    import objc
    from AppKit import (
        NSFloatingWindowLevel, NSWindowCollectionBehaviorCanJoinAllSpaces,
        NSWindowCollectionBehaviorFullScreenAuxiliary,
        NSWindowCollectionBehaviorCanJoinAllApplications,
        NSWindowStyleMaskNonactivatingPanel,
    )

    view = objc.objc_object(c_void_p=int(widget.winId()))
    window = view.window()
    window.setHidesOnDeactivate_(False)
    window.setStyleMask_(window.styleMask() | NSWindowStyleMaskNonactivatingPanel)
    window.setCollectionBehavior_(
        NSWindowCollectionBehaviorCanJoinAllSpaces | NSWindowCollectionBehaviorFullScreenAuxiliary
        | NSWindowCollectionBehaviorCanJoinAllApplications
    )
    window.setLevel_(NSFloatingWindowLevel)


class GameOverlayStacking:
    """Repair stacking relative to the foreground game without topping other tools."""

    FOREGROUND_EVENT = 0x0003
    LOCATION_EVENT = 0x800B
    POLL_MS = 250
    CALIBRATION_MS = 1750

    def __init__(self):
        self.executable = ''
        self.pid = 0
        self._foreground = None
        self._is_game = False
        self._queue_update = None
        self._stop_foreground = None
        self._stop_location = None
        self._watched_window = None

    def set_game(self, executable, pid):
        executable = os.path.normcase(os.path.abspath(executable)) if executable else ''
        if (executable, pid) == (self.executable, self.pid):
            return False
        self.stop_tracking()
        self.executable, self.pid = executable, pid
        self._foreground = None
        return True

    @property
    def enabled(self):
        return (sys.platform == 'win32' and bool(self.executable or self.pid)
                and os.environ.get('QT_QPA_PLATFORM', '').casefold() != 'offscreen')

    @property
    def interval(self):
        watching = self._stop_foreground and (not self._watched_window or self._stop_location)
        return self.CALIBRATION_MS if watching else self.POLL_MS

    def start_tracking(self, queue_update):
        if self._queue_update is not None or not self.enabled:
            return
        self._queue_update = queue_update
        self._stop_foreground = _watch_win_event(self.FOREGROUND_EVENT, self._foreground_changed)

    def stop_tracking(self):
        self._queue_update = None
        self._watch_location(None)
        if self._stop_foreground:
            self._stop_foreground()
            self._stop_foreground = None

    def _foreground_changed(self, _window, _object_id, _child_id):
        if self._queue_update is not None:
            self._queue_update()

    def _watch_location(self, target):
        if target == self._watched_window:
            return
        if self._stop_location:
            self._stop_location()
        self._watched_window, self._stop_location = target, None
        if target:
            window, thread_id = target

            def changed(handle, object_id, child_id):
                if (handle == window and object_id == child_id == 0
                        and self._watched_window == target and self._queue_update is not None):
                    self._queue_update()

            self._stop_location = _watch_win_event(self.LOCATION_EVENT, changed, thread_id=thread_id)

    def keep_above_game(self, handles):
        if not self.enabled:
            return
        import win32con
        import win32gui
        import win32process
        from process_runtime import process_ancestry, process_executable_path

        try:
            game = win32gui.GetForegroundWindow()
            if not game:
                self._watch_location(None)
                return
            thread_id, pid = win32process.GetWindowThreadProcessId(game)
            if self._foreground != (game, pid):
                self._foreground = (game, pid)
                self._is_game = bool(
                    (self.pid and (pid == self.pid or self.pid in process_ancestry(pid))) or
                    (self.executable and process_executable_path(pid) == self.executable))
            if self._stop_foreground:
                self._watch_location((game, thread_id) if self._is_game else None)
            if not self._is_game:
                return
            anchor = game
            for handle in handles:
                previous = win32gui.GetWindow(anchor, win32con.GW_HWNDPREV)
                current = previous
                while current and current != handle:
                    current = win32gui.GetWindow(current, win32con.GW_HWNDPREV)
                if not current:
                    # Insert immediately above the game/previous overlay, below
                    # any screenshot or utility window which is already above it.
                    if win32gui.GetForegroundWindow() != game:
                        return
                    win32gui.SetWindowPos(
                        handle, previous or win32con.HWND_TOPMOST, 0, 0, 0, 0,
                        win32con.SWP_NOMOVE | win32con.SWP_NOSIZE |
                        win32con.SWP_NOACTIVATE | win32con.SWP_NOOWNERZORDER)
                anchor = handle
        except win32gui.error:
            # Foreground windows can disappear between these native queries.
            return


def _watch_win_event(event, callback, *, thread_id=0):
    """Subscribe on the Qt thread, which dispatches out-of-context WinEvents."""
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL('user32')
    procedure = ctypes.WINFUNCTYPE(None, wintypes.HANDLE, wintypes.DWORD, wintypes.HWND,
                                   wintypes.LONG, wintypes.LONG, wintypes.DWORD, wintypes.DWORD)
    set_hook = user32.SetWinEventHook
    set_hook.argtypes = (wintypes.DWORD, wintypes.DWORD, wintypes.HMODULE, procedure,
                         wintypes.DWORD, wintypes.DWORD, wintypes.DWORD)
    set_hook.restype = wintypes.HANDLE
    unhook = user32.UnhookWinEvent
    unhook.argtypes = (wintypes.HANDLE,)
    unhook.restype = wintypes.BOOL

    @procedure
    def receive(_hook, _event, window, object_id, child_id, _thread, _time):
        callback(window, object_id, child_id)

    handle = set_hook(event, event, None, receive, 0, thread_id, 0)  # WINEVENT_OUTOFCONTEXT
    if not handle:
        return None
    # The default argument retains the C callback until after unregistration.
    return lambda _receive=receive: unhook(handle)
