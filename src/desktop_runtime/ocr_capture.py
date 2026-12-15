"""Desktop capture with per-display pixel/logical transforms and self exclusion."""
import ctypes
from contextlib import contextmanager
import os
import sys
import threading
from PyQt5 import sip
from PyQt5.QtCore import QRectF
from PyQt5.QtGui import QImage
from PyQt5.QtWidgets import QApplication
from i18n import tr


_EXCLUDE_FROM_CAPTURE = 0x11


def set_capture_affinity(handle, value):
    setter = ctypes.windll.user32.SetWindowDisplayAffinity
    setter.argtypes = [ctypes.c_void_p,ctypes.c_uint]
    setter.restype = ctypes.c_bool
    return setter(handle, value)


class CaptureExclusions:
    """Exclude the application's overlapping windows for one screen grab."""

    def __init__(self):
        self._affinities = {}

    def update(self, windows):
        if sys.platform != 'win32':
            return []
        if sys.getwindowsversion().build < 19041:
            return list(windows)

        getter = ctypes.windll.user32.GetWindowDisplayAffinity
        getter.argtypes = [ctypes.c_void_p,ctypes.POINTER(ctypes.c_uint)]
        getter.restype = ctypes.c_bool
        failed = []
        for window in windows:
            handle = int(window.winId())
            previous = ctypes.c_uint()
            if not getter(handle, ctypes.byref(previous)):
                failed.append(window)
            elif previous.value != _EXCLUDE_FROM_CAPTURE:
                if set_capture_affinity(handle, _EXCLUDE_FROM_CAPTURE):
                    self._affinities[window] = (handle, previous.value)
                else:
                    failed.append(window)
        return failed

    def _restore(self, window):
        handle, value = self._affinities.pop(window)
        if not sip.isdeleted(window) and int(window.effectiveWinId() or 0) == handle:
            set_capture_affinity(handle, value)

    def restore(self):
        for window in list(self._affinities):
            self._restore(window)


def flush_compositor():
    if sys.platform == 'win32':
        ctypes.windll.dwmapi.DwmFlush()


@contextmanager
def capture_guard(windows, *, wait_for_frame=True):
    """Restore capture visibility before yielding back to the desktop."""
    scope = CaptureExclusions()
    hidden = []
    try:
        hidden = scope.update(windows)
        for window in hidden:
            window.hide()
        # Native affinity applies to the grab immediately. Only hidden windows
        # and explicit capture need to wait for a new compositor frame.
        if hidden or wait_for_frame:
            flush_compositor()
        yield
    finally:
        scope.restore()
        for window in hidden:
            window.show()


def capture_windows(region=None):
    """Called on Qt's GUI thread; each image retains its own screen transform."""
    frames = []
    for screen in QApplication.screens():
        rect = QRectF(screen.geometry())
        visible = rect.intersected(region).toAlignedRect() if region is not None else screen.geometry()
        if visible.isEmpty(): continue
        image = screen.grabWindow(0,visible.x()-screen.geometry().x(),visible.y()-screen.geometry().y(),
                                  visible.width(),visible.height()).toImage()
        if image.isNull():
            raise RuntimeError(str(tr('ocr.capture_failed')))
        image.setDevicePixelRatio(1)
        frames.append((QRectF(visible),image))
    return frames


def capture_macos(region=None, excluded_processes=()):
    import objc
    with objc.autorelease_pool():
        return _capture_macos(region,excluded_processes)


def _capture_macos(region=None, excluded_processes=()):
    """ScreenCaptureKit callbacks run outside Qt. Requires macOS 14 or newer."""
    import Quartz
    import ScreenCaptureKit as SC
    from Foundation import NSMutableData
    if not Quartz.CGPreflightScreenCaptureAccess():
        Quartz.CGRequestScreenCaptureAccess()
        raise PermissionError(str(tr('ocr.screen_permission')))
    ready, output = threading.Event(), {}
    def content_done(content,error):
        output.update(content=content,error=error)
        ready.set()
    SC.SCShareableContent.getShareableContentExcludingDesktopWindows_onScreenWindowsOnly_completionHandler_(True,True,content_done)
    if not ready.wait(10) or output.get('error'):
        raise RuntimeError(str(output.get('error') or tr('ocr.capture_failed')))
    content = output['content']
    excluded = [w for w in content.windows() if w.owningApplication() and
                w.owningApplication().processID() in (os.getpid(),*excluded_processes)]
    frames = []
    for display in content.displays():
        bounds = Quartz.CGDisplayBounds(display.displayID())
        rect = QRectF(bounds.origin.x,bounds.origin.y,bounds.size.width,bounds.size.height)
        if region is not None and not rect.intersects(region): continue
        capture_filter = SC.SCContentFilter.alloc().initWithDisplay_excludingWindows_(display,excluded)
        config = SC.SCStreamConfiguration.alloc().init()
        config.setWidth_(Quartz.CGDisplayPixelsWide(display.displayID()))
        config.setHeight_(Quartz.CGDisplayPixelsHigh(display.displayID()))
        config.setShowsCursor_(False)
        event, result = threading.Event(), {}
        def image_done(image,error, result=result, event=event):
            result.update(image=image,error=error)
            event.set()
        SC.SCScreenshotManager.captureImageWithFilter_configuration_completionHandler_(capture_filter,config,image_done)
        if not event.wait(10) or result.get('error'):
            raise RuntimeError(str(result.get('error') or tr('ocr.capture_failed')))
        data = NSMutableData.data()
        destination = Quartz.CGImageDestinationCreateWithData(data,'public.png',1,None)
        Quartz.CGImageDestinationAddImage(destination,result['image'],None)
        if not Quartz.CGImageDestinationFinalize(destination):
            raise RuntimeError(str(tr('ocr.capture_failed')))
        image = QImage.fromData(bytes(data),'PNG')
        if image.isNull():
            raise RuntimeError(str(tr('ocr.capture_failed')))
        frames.append((rect,image))
    return frames


def crop_frames(frames, region):
    """Compose at the highest participating display density, not a global DPR."""
    from PyQt5.QtCore import Qt
    from PyQt5.QtGui import QPainter
    pieces = [(rect,image) for rect,image in frames if rect.intersects(region)]
    if not pieces:
        raise RuntimeError(str(tr('ocr.region_unavailable')))
    scale = max(image.width()/rect.width() for rect,image in pieces)
    # Bound inference and IPC payloads while retaining an exact inverse transform.
    scale = min(scale,4096/max(region.width(),region.height()))
    width, height = max(1,round(region.width()*scale)), max(1,round(region.height()*scale))
    if len(pieces) == 1:
        rect, image = pieces[0]
        if (rect == region and (image.width(), image.height()) == (width, height)
                and image.format() == QImage.Format_RGB32 and image.devicePixelRatio() == 1):
            return image
    output = QImage(width,height,QImage.Format_RGB32)
    output.fill(Qt.black)
    painter = QPainter(output)
    for rect,image in pieces:
        visible = rect.intersected(region)
        sx, sy = image.width()/rect.width(), image.height()/rect.height()
        source = QRectF((visible.x()-rect.x())*sx,(visible.y()-rect.y())*sy,visible.width()*sx,visible.height()*sy)
        target = QRectF((visible.x()-region.x())*scale,(visible.y()-region.y())*scale,visible.width()*scale,visible.height()*scale)
        painter.drawImage(target,image,source)
    painter.end()
    return output
