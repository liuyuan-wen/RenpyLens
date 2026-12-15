"""Qt screenshot selection and click-through text overlays. No OCR runs here."""
import base64
from bisect import bisect_right
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
import hashlib
import sys
import threading
import time
from PyQt5.QtCore import Qt, QObject, pyqtSignal, QTimer, QRectF, QPointF, QBuffer, QIODevice
from PyQt5.QtGui import QColor, QFont, QFontMetrics, QImage, QPainter, QPen
from PyQt5.QtWidgets import (QApplication, QWidget, QLabel, QPushButton, QHBoxLayout,
                            QVBoxLayout, QDialog, QTextEdit, QMenu)
from desktop_runtime.ocr_capture import capture_windows, capture_macos, crop_frames, capture_guard
from desktop_runtime.ocr_windows import window_capture_target, capture_target_window, WindowCaptureWorker
from core import logging as journal
from i18n import tr
from overlay_style import palette, style_popup
from ocr.settings import normalize_ocr, validate_ocr, chrome_config
from font_settings import recent_fonts
from ocr.pipeline import pixels_changed, capture_pixels
from desktop_runtime.ocr_controls import OcrToolbar, RegionEditor
from native_window import main_taskbar_window, taskbar_window_visible
from process_runtime import foreground_process_id


OCR_APPEARANCE_FIELDS = frozenset({
    'ocr', 'ocr_locked', 'ocr_toolbar_pinned', 'ocr_hidden_tools',
    'font_size', 'font_family', 'font_color', 'overlay_background_opacity',
    'overlay_opacity', 'overlay_border', 'overlay_theme', 'ui_theme', 'ui_language',
})


class TranslationBox(QLabel):
    def __init__(self, block, parent):
        super().__init__(block['translation'],parent)
        self.block = block
        self.more = None
        self.setTextFormat(Qt.PlainText)
        self.setWordWrap(True)
        self.setAlignment(Qt.AlignLeft | Qt.AlignTop)
        self.setMargin(4)
        self.setCursor(Qt.PointingHandCursor)

    def fit_text(self, font, minimum, width, height, automatic):
        font = QFont(font)
        sizes = range(font.pointSize(),minimum-1,-1) if automatic else [font.pointSize()]
        for size in sizes:
            font.setPointSize(size)
            for margin in range(4,-1,-1):
                measured = QFontMetrics(font).boundingRect(0,0,max(1,width-2*margin),10000,
                    Qt.TextWordWrap,self.text())
                if measured.height()+2*margin <= height:
                    break
            if measured.height()+2*margin <= height:
                break
        self.setFont(font)
        self.setMargin(margin)
        return measured

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            dialog = QDialog(self.window())
            dialog.setWindowTitle(str(tr('overlay.ocr')))
            layout = QVBoxLayout(dialog)
            text = QTextEdit(dialog)
            text.setReadOnly(True)
            text.setPlainText(self.block['source']+'\n\n'+self.block['translation'])
            layout.addWidget(text)
            close = QPushButton(str(tr('common.close')),dialog)
            close.clicked.connect(dialog.accept)
            layout.addWidget(close)
            dialog.resize(480,320)
            dialog.exec_()


class ScreenCanvas(QWidget):
    selected = pyqtSignal(object)
    quit_requested = pyqtSignal()

    def __init__(self, config, *, frames=None, region=None, automatic=False, colors=None):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        self.config, self.frames, self.region, self.automatic = config, frames, region, automatic
        self.colors = colors or palette('dark')
        self.selecting = region is None
        self.origin = None
        self.drag_rect = QRectF()
        self.boxes = []
        self._boxes_by_id = {}
        self._geometry_key = None
        self.source_masks = []
        self.paused = False
        self.setAttribute(Qt.WA_TranslucentBackground)
        if region is not None:
            virtual = QRectF(region)
        elif frames:
            virtual = QRectF(frames[0][0])
            for rect,_ in frames[1:]:
                virtual = virtual.united(rect)
        else:
            virtual = QRectF(QApplication.primaryScreen().virtualGeometry())
        self.virtual = virtual
        self.setGeometry(virtual.toAlignedRect())
        self.setMouseTracking(True)
        self.setCursor(Qt.CrossCursor if self.selecting else Qt.ArrowCursor)
        self.bar = QWidget(self)
        row = QHBoxLayout(self.bar)
        row.setContentsMargins(8,5,8,5)
        self.message = QLabel(str(tr('ocr.select_region')),self.bar)
        self.message.setTextFormat(Qt.PlainText)
        row.addWidget(self.message)
        self.bar.setAttribute(Qt.WA_TransparentForMouseEvents)
        style_popup(self.bar,self.colors)
        self.bar.setObjectName('ocrSelectionHint')
        self.bar.setStyleSheet(self.bar.styleSheet()+f'QWidget#ocrSelectionHint {{ background:{self.colors["surface"]}; border-radius:4px; }}')
        row.activate()
        self.bar.adjustSize()
        self._position_bar()
        if not self.selecting:
            self.set_interactive(False)

    def _position_bar(self):
        screen = QApplication.screenAt(self.mapToGlobal(self.rect().center())) or QApplication.primaryScreen()
        available = screen.availableGeometry()
        target = self.region or QRectF(available)
        x = max(available.left(),min(target.x(),available.right()-self.bar.width()))
        y = max(available.top(),target.y()-self.bar.height()-8)
        self.bar.move(round(x-self.virtual.x()),round(y-self.virtual.y()))

    def set_interactive(self, enabled):
        # Pause never changes the hit testing of the translation surface.
        self.paused = enabled
        self.setAttribute(Qt.WA_TransparentForMouseEvents,True)
        self.setWindowFlag(Qt.WindowTransparentForInput,True)
        self.setAttribute(Qt.WA_ShowWithoutActivating,True)
        self.bar.hide()

    def set_message(self, message):
        self.message.setText(message)
        self.bar.adjustSize()
        self._position_bar()

    def clear_boxes(self):
        for box in self.boxes:
            box.hide(); box.deleteLater()
        self.boxes.clear()
        self._boxes_by_id.clear()
        self.source_masks.clear()
        self.update()

    def _block_geometry(self, blocks, image_size):
        polygons = tuple(tuple(map(tuple, block['polygon'])) for block in blocks)
        key = polygons, tuple(image_size)
        if key == self._geometry_key:
            return
        self._geometry_key = key
        width, height = image_size
        sx, sy = self.region.width() / width, self.region.height() / height
        offset_x, offset_y = self.region.x() - self.virtual.x(), self.region.y() - self.virtual.y()
        self._rectangles = []
        for points in polygons:
            xs, ys = zip(*points)
            self._rectangles.append((offset_x + min(xs)*sx, offset_y + min(ys)*sy,
                                     offset_x + max(xs)*sx, offset_y + max(ys)*sy))
        self._by_top = sorted((rect[1], i) for i, rect in enumerate(self._rectangles))
        self._by_left = sorted((rect[0], i) for i, rect in enumerate(self._rectangles))
        self._lower_limits, self._right_limits = {}, {}

    def _block_limit(self, index, *, horizontal):
        cache, ordered = ((self._right_limits, self._by_left) if horizontal else
                          (self._lower_limits, self._by_top))
        if index not in cache:
            left, top, right, bottom = self._rectangles[index]
            after = right if horizontal else top + max(4, (bottom-top)*.5)
            start = bisect_right(ordered, (after, len(ordered)))
            limit = self.region.right()-self.virtual.x() if horizontal else self.region.bottom()-self.virtual.y()
            for position in range(start, len(ordered)):
                coordinate, neighbor = ordered[position]
                if coordinate >= limit:
                    break
                if neighbor == index:
                    continue
                x1, y1, x2, y2 = self._rectangles[neighbor]
                overlaps = y1 < bottom and y2 > top if horizontal else min(x2, right) > max(x1, left)
                if overlaps:
                    limit = coordinate
                    break
            cache[index] = limit
        return cache[index]

    def set_blocks(self, blocks, image_size):
        if not self.region:
            return
        style = normalize_ocr(self.config.get('ocr'))['style']
        cover = QColor(self.colors['surface'] if style['inherit'] else style['background'])
        cover.setAlpha(255)
        maximum = style['max_size'] or int(self.config.get('font_size',18))
        minimum = min(maximum, int(style['min_size']))
        family = self.config.get('font_family', '')
        font = QFont(family if style['inherit'] else style['font_family'] or family, maximum)
        color = self.config.get('font_color','auto') if style['inherit'] else style['color']
        foreground = self.colors['foreground'] if color == 'auto' else color
        alignment = {'top_left':Qt.AlignLeft|Qt.AlignTop,'top_center':Qt.AlignHCenter|Qt.AlignTop,
                     'top_right':Qt.AlignRight|Qt.AlignTop,'center':Qt.AlignCenter}[style['alignment']]
        tooltip = str(tr('ocr.expand'))
        render_style = (font.key(), minimum, style['auto_fit'], alignment, cover.name(), foreground,
                        tooltip, self.logicalDpiY(), self.devicePixelRatioF())
        cover_changed = cover != getattr(self, 'cover_color', None)
        self.cover_color = cover
        self.rendered_blocks, self.rendered_size = blocks, image_size
        self._block_geometry(blocks, image_size)
        region_right = self.region.right() - self.virtual.x()
        previous = self._boxes_by_id
        current = {}
        masks = []
        for index, block in enumerate(blocks):
            if not block['translation']:
                continue
            key = block.get('id', index)
            existing = previous.get(key)
            text = block['source'] + '\n' + block['translation'] if style['show_source'] else block['translation']
            left, top, right, bottom = self._rectangles[index]
            box_left, box_top = round(left), round(top)
            max_height = max(1, int(self._block_limit(index, horizontal=False))-box_top)
            available_width = max(1, min(int(region_right)-box_left, max(40,int(right-left)+12)))
            available_height = min(max_height, max(18,int(bottom-top)+8))
            box_style = (text, render_style, available_width, available_height, max_height)
            if existing is None:
                box = TranslationBox(block, self)
            else:
                box = existing[0]
                box.block = block
            # A changed neighbor can affect an overflowing label's second fit.
            expanded_width = max(available_width, int(self._block_limit(index, horizontal=True))-box_left) if (
                existing and existing[2] is not None and existing[1] == box_style) else None
            if existing and existing[1] == box_style and existing[2] == expanded_width:
                width, height = box.width(), box.height()
                box.move(box_left, box_top)
            else:
                if box.text() != text:
                    box.setText(text)
                box.setAlignment(alignment)
                measured = box.fit_text(font, minimum, available_width, available_height, style['auto_fit'])
                overflowed = measured.height()+2*box.margin() > available_height
                width = available_width
                if overflowed:
                    expanded_width = max(width, int(self._block_limit(index, horizontal=True))-box_left)
                    width = expanded_width
                    if width != available_width:
                        measured = box.fit_text(font, minimum, width, available_height, style['auto_fit'])
                else:
                    expanded_width = None
                height = min(max_height, max(available_height, measured.height()+2*box.margin()))
                box.setGeometry(box_left, box_top, width, height)
                sheet = f'background:{cover.name()};color:{foreground};border-radius:0;'
                if box.styleSheet() != sheet:
                    box.setStyleSheet(sheet)
                box.setToolTip(tooltip)
                clipped = measured.height()+2*box.margin() > height
                if clipped and box.more is None:
                    box.more = QLabel('…', box)
                    box.more.setAlignment(Qt.AlignCenter)
                    box.more.setAttribute(Qt.WA_TransparentForMouseEvents)
                if box.more is not None:
                    box.more.setGeometry(max(0,width-24), max(0,height-20), 24, 20)
                    box.more.setVisible(clipped)
            source = QRectF(QPointF(left,top),QPointF(right,bottom)).adjusted(-2,-2,2,2)
            masks.append(source.united(QRectF(box.geometry())).toAlignedRect().intersected(self.rect()))
            if existing is None:
                box.show()
            current[key] = box, box_style, expanded_width
        for key in previous.keys() - current.keys():
            box = previous[key][0]
            box.hide()
            box.deleteLater()
        self._boxes_by_id = current
        boxes = [row[0] for row in current.values()]
        if boxes != self.boxes:
            for box in boxes:
                box.raise_()
            self.bar.raise_()
        self.boxes = boxes
        if cover_changed or masks != self.source_masks:
            self.source_masks = masks
            self.update()
        message = str(tr('ocr.finished' if blocks else 'ocr.no_text'))
        if message != self.message.text():
            self.set_message(message)

    def paintEvent(self,event):
        painter = QPainter(self)
        if self.frames:
            for rect,image in self.frames:
                painter.drawImage(rect.translated(-self.virtual.topLeft()),image)
        if self.selecting:
            painter.fillRect(self.rect(),QColor(0,0,0,95))
            if not self.drag_rect.isEmpty():
                local = self.drag_rect.translated(-self.virtual.topLeft())
                if self.frames:
                    for rect,image in self.frames:
                        painter.save(); painter.setClipRect(local)
                        painter.drawImage(rect.translated(-self.virtual.topLeft()),image)
                        painter.restore()
                painter.setPen(QPen(QColor('#68a8ff'),2))
                painter.drawRect(local)
        else:
            for rect in self.source_masks:
                painter.fillRect(rect,self.cover_color)
        painter.end()

    def mousePressEvent(self,event):
        if self.selecting and event.button() == Qt.RightButton:
            self.origin = None
            self.quit_requested.emit()
        elif self.selecting and event.button() == Qt.LeftButton:
            self.origin = QPointF(event.globalPos())

    def mouseMoveEvent(self,event):
        if self.selecting and self.origin is not None:
            self.drag_rect = QRectF(self.origin,QPointF(event.globalPos())).normalized()
            self.update()

    def mouseReleaseEvent(self,event):
        if self.selecting and self.origin is not None and event.button() == Qt.LeftButton:
            self.region = QRectF(self.origin,QPointF(event.globalPos())).normalized().intersected(self.virtual)
            self.origin = None
            if self.region.width() < 16 or self.region.height() < 16:
                return
            self.selecting = False
            self.setCursor(Qt.ArrowCursor)
            self.set_message(str(tr('status.translating')))
            self.selected.emit(self.region)

    def keyPressEvent(self,event):
        if self.selecting and event.key() == Qt.Key_Escape:
            self.origin = None
            self.quit_requested.emit()
        else:
            super().keyPressEvent(event)

    def closeEvent(self,event):
        event.ignore()
        self.quit_requested.emit()


def prepare_capture(image, *, encode=True, local=False):
    """Worker-only image comparison and encoding; no QWidget access."""
    rgb = image.convertToFormat(QImage.Format_RGBX8888)
    pointer = rgb.constBits(); pointer.setsize(rgb.byteCount())
    pixels = capture_pixels((rgb.width(), rgb.height()), memoryview(pointer), local=local)
    if not encode: return image, pixels, None
    return encode_capture(image, pixels)


def encode_capture(image, pixels=None):
    while True:
        buffer = QBuffer(); buffer.open(QIODevice.WriteOnly)
        image.save(buffer,'PNG')
        data = bytes(buffer.data())
        if len(data) <= 20*1024*1024: break
        image = image.scaled(max(1,image.width()*3//4),max(1,image.height()*3//4),Qt.KeepAspectRatio,Qt.SmoothTransformation)
    return image, pixels, base64.b64encode(data).decode()


class OcrController(QObject):
    captured = pyqtSignal(object,object,object)
    prepared = pyqtSignal(object,object,object)
    window_captured = pyqtSignal(object,object)

    def __init__(self, overlay, send, *, pending_settings=None, pending_frames=lambda: 0, discard_frames=lambda: None):
        super().__init__(overlay)
        self.overlay, self.send = overlay, send
        self._pending_frames = pending_frames
        self.discard_frames = discard_frames
        self._capture_cancel = threading.Event()
        self._metrics_lock = threading.Lock()
        self._metrics = dict(capture_backend=None, capture_ms=None, diff_ms=None, encode_ms=None,
                             native_capture_ms=None, desktop_capture_ms=None, native_timeouts=0)
        self.pending_settings = pending_settings or (lambda: self.overlay._pending_config)
        self.appearance_save_error = ''
        self.pool = ThreadPoolExecutor(max_workers=1,thread_name_prefix='ocr-capture')
        self.session = None
        self.canvas = self.toolbar = self.editor = None
        self.canvas_creations = 0
        self.frame = self.generation = 0
        self.image_size = (1,1)
        self.current_pixels = self.accepted_pixels = None
        self.accepted_frame = 0
        self.pending_pixels = {}
        self.stable_at = self.last_sent = self.retry_at = 0
        self.capturing = False
        self.window_job = None
        self.window_failed_target = None
        self.window_worker = WindowCaptureWorker(lambda *args: capture_target_window(*args), self.window_captured.emit)
        self.window_timeout = QTimer(self)
        self.window_timeout.setSingleShot(True)
        self.window_timeout.timeout.connect(self._expire_window_capture)
        self.blocks = []
        self.frozen_frames = None
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.poll)
        self.host_focused = False
        self.host_window = None
        self.host_window_visible = None
        self.focus_timer = QTimer(self)
        self.focus_timer.setInterval(120)
        self.focus_timer.timeout.connect(self._sync_host_focus)
        self.captured.connect(self._captured)
        self.window_captured.connect(self._window_capture_finished)
        self.prepared.connect(self._prepared)

    def statistics(self):
        with self._metrics_lock:
            return dict(self._metrics, pending_queue_depth=self._pending_frames(), canvas_creations=self.canvas_creations)

    def _record_duration(self, field, started, backend=None):
        elapsed = (time.perf_counter() - started) * 1000
        with self._metrics_lock:
            self._metrics[field] = elapsed
            if backend:
                self._metrics['capture_backend'] = backend
            if backend in ('window', 'window_timeout', 'desktop'):
                key = 'desktop_capture_ms' if backend == 'desktop' else 'native_capture_ms'
                self._metrics[key] = elapsed
                if backend == 'window_timeout':
                    self._metrics['native_timeouts'] += 1
        if elapsed > 50:
            journal.emit('desktop', 'ocr.stage_slow', process='overlay', stage=field,
                         **{field:round(elapsed, 3)}, capture_backend=backend,
                         pending_queue_depth=self._pending_frames())

    def _encode_capture(self, image, pixels=None):
        started = time.perf_counter()
        try:
            return encode_capture(image, pixels)
        finally:
            self._record_duration('encode_ms', started)

    def _delete(self, name):
        widget = getattr(self,name)
        if widget:
            if name == 'toolbar': widget.suspend()
            widget.hide(); widget.deleteLater(); setattr(self,name,None)

    def start(self, params):
        self.stop()
        self.session = dict(params,paused=params.get('paused',False))
        self.session.setdefault('passthrough',False)
        self.session.setdefault('automation',normalize_ocr({})['automation'])
        self.timer.setInterval(int(self.session['automation']['poll_ms']))
        self.frame = params.get('frame_id',0)
        self.result_frame = self.frame if params.get('blocks') else -1
        self.blocks = params.get('blocks',[])
        self.image_size = params.get('image_size',[1,1])
        self._watch_main_window()
        if params.get('region'):
            self.session['region'] = QRectF(*[params['region'][k] for k in ('x','y','width','height')])
            self._show_output()
            if self.session['automatic'] and not self.session['paused']: self.timer.start()
        else:
            self.session.pop('region',None)
            self.capture('select')

    def _advance_generation(self):
        self.generation += 1
        self.pending_pixels.clear()
        self._capture_cancel.set()
        self._capture_cancel = threading.Event()
        self.discard_frames()
        if self.session:
            self.session.pop('pending_capture', None)

    def stop(self):
        self._advance_generation()
        self.window_worker.reset()
        self.timer.stop()
        self.focus_timer.stop()
        self.host_focused = False
        self.host_window = None
        self.host_window_visible = None
        self.session = None
        self.window_failed_target = None
        self.frozen_frames = None
        self.blocks = []
        self.current_pixels = self.accepted_pixels = None
        self.accepted_frame = 0
        self.last_sent = self.retry_at = 0
        for name in ('canvas','toolbar','editor'): self._delete(name)

    def _show_output(self):
        s = self.session
        if s.get('preview_id'): return
        region = s.get('region')
        hosts = s.get('exclude_windows', [])
        if region and hosts:
            self.host_focused = foreground_process_id() in hosts
        if self.editor and self.editor.anchor is not None:
            region = QRectF(self.editor.region_geometry())
        if region and 'before_selection' not in s:
            if self.canvas is None or self.canvas.selecting or self.canvas.region != region or self.canvas.frames is not None:
                self._delete('canvas')
                self.canvas = ScreenCanvas(self.overlay.config, region=region, automatic=s['automatic'], colors=self.overlay.colors)
                self.canvas_creations += 1
            self.canvas.config = self.overlay.config
            self.canvas.colors = self.overlay.colors
            self.canvas.automatic = s['automatic']
            if self.canvas.paused != s['paused']:
                self.canvas.set_interactive(s['paused'])
            self.canvas.set_blocks(self.blocks, self.image_size)
        if region:
            if not self.editor:
                self.editor = RegionEditor(region,self.overlay.colors)
                self.editor.started.connect(self._begin_drag)
                self.editor.changed.connect(self.toolbar_position)
                self.editor.committed.connect(self._commit_drag)
            elif self.editor.anchor is None:
                self.editor.set_region_geometry(region.toAlignedRect())
            self.editor.colors = self.overlay.colors
            self.editor.setWindowOpacity(chrome_config(self.overlay.config).get('overlay_opacity',1))
            self.editor.update()
            self.editor.set_passthrough(s['passthrough'])
        if not self.toolbar:
            self._create_toolbar()
        self.toolbar.update_style(self.overlay.colors,self.overlay.config)
        self._sync_locked()
        self.toolbar.set_passthrough(s['passthrough'])
        self.toolbar.position(region)
        self.toolbar.update_state(s['automatic'],s['paused'],editing='before_selection' in s,has_result=bool(self.blocks),has_region=bool(region))
        if not self.toolbar.message:
            self.toolbar.status(str(tr('ocr.paused' if s['paused'] else 'ocr.stage.waiting')))
        self._set_output_visible(not self.host_focused)

    def update_appearance(self, fields):
        if (self.session.get('region') and 'before_selection' not in self.session
                and (fields is None or OCR_APPEARANCE_FIELDS.intersection(fields))):
            self._show_output()

    def _set_output_visible(self, visible):
        if self.canvas: self.canvas.setVisible(visible)
        if self.editor: self.editor.setVisible(visible)
        if visible:
            if self.editor: self.editor.raise_()
            self.toolbar.activate()
            self.toolbar.raise_controls()
        else:
            self.toolbar.suspend()

    def _watch_main_window(self):
        hosts = self.session.get('exclude_windows', [])
        if hosts:
            self.host_window = main_taskbar_window(hosts[0])
            if self.host_window:
                self.host_window_visible = taskbar_window_visible(self.host_window)
            self.focus_timer.start()

    def _sync_host_focus(self):
        s = self.session
        if not s: return
        hosts = s.get('exclude_windows', [])
        focused = bool(hosts and foreground_process_id() in hosts)
        if self.host_window:
            visible = taskbar_window_visible(self.host_window)
            restored = visible and self.host_window_visible is False
            self.host_window_visible = visible
            if restored:
                if not focused:
                    # The Windows taskbar can restore the frame without the app's show handler.
                    self.send('main.show', {})
                if self.canvas and self.canvas.selecting:
                    self._delete('canvas')
                    self.action('cancel_selection')
                    return
        if not s.get('region') or 'before_selection' in s or not self.toolbar: return
        if focused != self.host_focused:
            self.host_focused = focused
            self._set_output_visible(not focused)

    def action(self, action):
        if action == 'locked':
            locked = not self.overlay.config.get('ocr_locked',False)
            self.overlay.set_option('ocr_locked',locked)
            self._sync_locked()
            return
        if action == 'toolbar_pinned':
            pinned = not self.overlay.config.get('ocr_toolbar_pinned',False)
            self.overlay.set_option('ocr_toolbar_pinned', pinned)
            self.toolbar.set_pinned(pinned)
            self.toolbar.status(str(tr('overlay.toolbar_pinned' if pinned else 'ocr.toolbar_auto_hide')))
            return
        if action == 'passthrough':
            self.session['passthrough'] = not self.session['passthrough']
            self.editor.set_passthrough(self.session['passthrough'])
            self.toolbar.set_passthrough(self.session['passthrough'])
            self.send('ocr.region',{'session_id':self.session['session_id'],
                'phase':'interaction','passthrough':self.session['passthrough']})
            return
        if action == 'results':
            self.toolbar.show_results(self.blocks)
            return
        if action == 'settings':
            self.toolbar.show_appearance(self.overlay.config)
            if self.toolbar.appearance is not None:
                self.toolbar.appearance.changed.connect(self._change_appearance)
                self.toolbar.appearance.retry_requested.connect(self.overlay.flush_config)
                self.toolbar.appearance.saving_failed(self.appearance_save_error)
            return
        if action == 'refresh':
            self.toolbar.status(str(tr('ocr.stage.recognition')), force=True)
        if action == 'pause': action = 'resume' if self.session['paused'] else 'pause'
        if action in ('pause', 'reselect', 'refresh', 'capture_current'):
            self._advance_generation()
            if action != 'capture_current':
                self.timer.stop()
        if action == 'stop':
            self.stop()  # Local controls respond before the RPC round trip.
        self.send('ocr.control',{'action':action})

    def _create_toolbar(self):
        self.toolbar = OcrToolbar(self.overlay.colors)
        self.toolbar.action.connect(self.action)
        self.toolbar.hidden_tools_changed.connect(lambda hidden: self.overlay.set_option('ocr_hidden_tools', hidden))
        self.toolbar.move_started.connect(lambda point: self.editor.begin_move(point))
        self.toolbar.move_requested.connect(lambda point: self.editor.drag_to(point))
        self.toolbar.move_finished.connect(lambda: self.editor.finish_drag())
        self.toolbar.update_style(self.overlay.colors, self.overlay.config)

    def _sync_locked(self):
        locked = self.overlay.config.get('ocr_locked',False)
        if self.editor: self.editor.set_locked(locked)
        if self.toolbar: self.toolbar.set_locked(locked)

    def _change_appearance(self, changes):
        settings = normalize_ocr(self.overlay.config.get('ocr'))
        previous = deepcopy(settings['style'])
        settings['style'].update(changes.get('style',{}))
        if settings['style']['font_family'] != previous['font_family']:
            settings['style']['recent_fonts'] = recent_fonts(settings['style']['font_family'],
                previous['font_family'], previous['recent_fonts'])
        validate_ocr(settings)
        self.overlay.set_option('ocr',settings)
        self.configure({'session_id':self.session['session_id'],'settings':settings,'restart':False})

    def settings_completed(self, error=None):
        self.appearance_save_error = str(error) if error is not None else ''
        if self.toolbar and self.toolbar.appearance is not None:
            self.toolbar.appearance.saving_failed(self.appearance_save_error)

    def toolbar_position(self, region):
        if self.toolbar: self.toolbar.position(region)

    def _begin_drag(self, *, notify=True):
        s = self.session
        if not s or 'before_selection' in s: return
        self._advance_generation()
        self.timer.stop()
        s['before_selection'] = s['paused']
        s['paused'] = True
        s.pop('refreshing', None)
        self._delete('canvas')
        if self.toolbar: self.toolbar.update_state(s['automatic'],True,editing=True,has_result=bool(self.blocks))
        if notify: self.send('ocr.region',{'session_id':s['session_id'],'phase':'begin'})

    def _commit_drag(self, region):
        if not self.session: return
        self._accept_region(region)
        if not self.session['paused']: self.capture('current')

    def control(self, params):
        if not self.session or params['session_id'] != self.session['session_id']: return
        s = self.session
        if '_capture_revision' in params:
            s['_capture_revision'] = params['_capture_revision']
        action = params['action']
        if action == 'adjust_region':
            if s['passthrough']: self.action('passthrough')
            self._begin_drag(notify=False)
            return
        if action == 'reselect':
            self._advance_generation()
            self.timer.stop()
            s.pop('refreshing', None)
            s.setdefault('before_selection',s['paused'])
            s['paused'] = True
            self._delete('canvas')
            self._delete('editor')
            if self.toolbar: self.toolbar.suspend()
            self.capture('select')
            return
        if action == 'cancel_selection':
            self._advance_generation()
            self._delete('editor')
            self._delete('canvas')
            s['paused'] = s.pop('before_selection',params.get('paused',False))
            if s.get('region'):
                self._show_output()
                self.current_pixels = self.accepted_pixels = None
                if s['automatic'] and not s['paused']: self.timer.start()
            return
        if action in ('capture_current', 'refresh'):
            self._advance_generation()
            if action == 'refresh':
                self.frame += 1
                self.result_frame = self.frame
                self.session['refreshing'] = True
                self.timer.stop()
            if 'region' not in s: self.capture('select')
            elif time.monotonic() < self.retry_at:
                ticket = (s['session_id'],self.generation)
                QTimer.singleShot(max(1,round((self.retry_at-time.monotonic())*1000)),
                    lambda:self.capture('current') if self.session and ticket == (self.session['session_id'],self.generation) else None)
            else: self.capture('current')
            return
        self._advance_generation()
        s.pop('refreshing', None)
        s['automatic'] = params.get('automatic',s['automatic'])
        if action == 'start_auto': s['automatic'] = True
        s['paused'] = action == 'pause'
        self.current_pixels = self.accepted_pixels = None
        self.last_sent = 0
        if self.toolbar: self.toolbar.update_state(s['automatic'],s['paused'],has_result=bool(self.blocks))
        if s['paused']:
            self.timer.stop()
        elif 'region' not in s: self.capture('select')
        elif s['automatic']: self.timer.start()

    def capture(self, purpose):
        if not self.session or self.capturing:
            if self.session and purpose != 'poll': self.session['pending_capture'] = purpose
            return
        self.capturing = True
        ticket = (self.session['session_id'],self.generation,purpose)
        region = self.session.get('region') if purpose != 'select' else None
        if sys.platform == 'darwin':
            exclusions = self.session.get('exclude_windows',[])
            def run():
                started = time.perf_counter()
                try:
                    frames = capture_macos(region,exclusions)
                except Exception as error:
                    self.captured.emit(ticket,None,error)
                else:
                    self.captured.emit(ticket,frames,None)
                finally:
                    self._record_duration('capture_ms', started, 'macos')
            self.pool.submit(run)
        elif (purpose == 'poll' and self.canvas and self.canvas.boxes
              and self._try_window_capture(ticket, region)):
            return
        else:
            self._capture_desktop(ticket, region)

    def _capture_desktop(self, ticket, region):
        area = region.toAlignedRect() if region is not None else None
        # The matching region editor paints its border outside the capture area.
        editor = self.editor if self.editor and area == self.editor.region_geometry() else None
        visible = [w for w in QApplication.topLevelWidgets()
                   if w is not editor and w.isVisible() and (area is None or area.intersects(w.frameGeometry()))]
        started = time.perf_counter()
        try:
            with capture_guard(visible, wait_for_frame=False) if ticket[2] == 'poll' else capture_guard(visible):
                frames = capture_windows(region)
        except Exception as error:
            self._record_duration('capture_ms', started, 'desktop')
            self._captured(ticket,None,error)
        else:
            self._record_duration('capture_ms', started, 'desktop')
            self._captured(ticket,frames,None)

    def _try_window_capture(self, ticket, region):
        if self.window_job is not None:
            return False
        target = window_capture_target(region, self.session.get('exclude_windows', []))
        identity = getattr(target, 'handle', target)
        if target is None or (self.window_failed_target and self.window_failed_target[0] == identity
                              and time.monotonic() < self.window_failed_target[1]):
            return False
        job = {'ticket': ticket, 'region': QRectF(region), 'target': target, 'expired': False,
               'cancel': self._capture_cancel, 'identity': identity}
        job['started'] = time.perf_counter()
        self.window_job = job

        self.window_worker.submit(job)
        self.window_timeout.start(160)
        return True

    def _finish_window_poll(self, job, frames):
        self._record_duration('capture_ms', job['started'], 'window_timeout' if job['expired'] else 'window')
        ticket, region = job['ticket'], job['region']
        if (not self._matches(ticket) or self.host_focused
                or (self.toolbar and self.toolbar.has_open_popup())):
            self._done_capture()
        elif frames is None:
            self._capture_desktop(ticket, region)
        else:
            self._captured(ticket, frames, None)

    def _expire_window_capture(self):
        job = self.window_job
        if job is not None:
            job['expired'] = True
            if self._matches(job['ticket']):
                self.window_failed_target = job['identity'], time.monotonic() + 2
            self._finish_window_poll(job, None)

    def _window_capture_finished(self, job, frames):
        self.window_job = None
        self.window_timeout.stop()
        if job['expired']:
            return
        if self._matches(job['ticket']):
            if frames is None:
                self.window_failed_target = job['identity'], time.monotonic() + 2
            elif window_capture_target(job['region'], self.session.get('exclude_windows', [])) != job['target']:
                frames = None
            else:
                self.window_failed_target = None
        self._finish_window_poll(job, frames)

    def _matches(self,ticket):
        return self.session and ticket[:2] == (self.session['session_id'],self.generation)

    def _done_capture(self):
        self.capturing = False
        if self.session and self.session.get('pending_capture'):
            self.capture(self.session.pop('pending_capture'))

    def _failed(self,error):
        self._advance_generation()
        self.timer.stop()
        self.session['paused'] = True
        self.send('ocr.capture_error',{'session_id':self.session['session_id'],'message':str(error)})
        if not self.toolbar and not self.session.get('preview_id'):
            self._create_toolbar()
            self.toolbar.update_state(self.session['automatic'],True,has_region=False)
            self.toolbar.status(str(error),error=True)
            self.toolbar.activate()
        self.show_error(str(error))
        self._done_capture()

    def _captured(self,ticket,frames,error):
        if not self._matches(ticket):
            self._done_capture()
            return
        if error:
            self._failed(error)
            return
        if ticket[2] == 'select':
            self._delete('canvas')
            self.canvas = ScreenCanvas(self.overlay.config,frames=frames,colors=self.overlay.colors)
            self.canvas_creations += 1
            self.canvas.selected.connect(self.selected)
            self.canvas.quit_requested.connect(lambda:self.action('cancel_selection'))
            self.canvas.show(); self.canvas.raise_(); self.canvas.activateWindow(); self.canvas.setFocus()
            self._done_capture()
        else:
            self._prepare(ticket,frames,self.session['region'])

    def _prepare(self,ticket,frames,region):
        self.capturing = True
        cancel = self._capture_cancel
        s = self.session
        previous = self.current_pixels
        # Suppress repeats while the latest frame is queued. A rejection
        # removes that fingerprint so the next stable poll can try again.
        newest_pending = next(reversed(self.pending_pixels), 0)
        submitted = (self.pending_pixels[newest_pending] if newest_pending > self.accepted_frame
                     else self.accepted_pixels)
        stable_at, last_sent, retry_at = self.stable_at, self.last_sent, self.retry_at
        options = dict(s['automation'])
        interval = s['interval_ms'] / 1000
        manual = ticket[2] == 'current'

        def run():
            try:
                if cancel.is_set():
                    self.prepared.emit(ticket, None, None)
                    return
                image, pixels, _ = prepare_capture(crop_frames(frames,region), encode=False,
                    local=bool(options['stable_tolerance'] or options['duplicate_tolerance']))
                now = time.monotonic()
                data = None
                stable_since = stable_at
                if manual:
                    current, stable_since, ready = pixels, now, True
                else:
                    started = time.perf_counter()
                    changed = pixels_changed(pixels, previous, options['stable_tolerance'])
                    current = pixels if changed else previous
                    if changed:
                        stable_since = now
                    ready = (now >= retry_at and now - last_sent >= interval and (
                        options['mode'] == 'periodic' or (
                            now - stable_since >= options['stable_ms'] / 1000 and
                            pixels_changed(pixels, submitted, options['duplicate_tolerance']))))
                    self._record_duration('diff_ms', started)
                if ready and not cancel.is_set():
                    image, _, data = self._encode_capture(image, pixels)
                self.prepared.emit(ticket, (image, pixels, data, current, stable_since), None)
            except Exception as error:
                self.prepared.emit(ticket, None, error)
        self.pool.submit(run)

    def _prepared(self,ticket,result,error):
        if self._matches(ticket):
            if error:
                self._failed(error)
                return
            image, pixels, data, current, stable_since = result
            manual = ticket[2] == 'current'
            if manual or not self.session['paused']:
                self.current_pixels = current
                self.stable_at = stable_since
            if data is not None and (manual or not self.session['paused']):
                self.frame += 1
                self.pending_pixels[self.frame] = pixels
                if manual:
                    self.result_frame = self.frame
                self._submit_frame(image, data, automatic=not manual)
        self._done_capture()

    def frame_receipt(self, receipt):
        session_id, generation, frame, status = receipt
        if not self._matches((session_id, generation)):
            return
        pixels = self.pending_pixels.pop(frame, None)
        if status == 'accepted' and pixels is not None and frame > self.accepted_frame:
            self.accepted_frame = frame
            self.accepted_pixels = pixels

    def _accept_region(self, region):
        s = self.session
        self.window_failed_target = None
        s['region'] = QRectF(region)
        s['paused'] = s.pop('before_selection',s['paused'])
        self.blocks = []
        self.current_pixels = self.accepted_pixels = None
        self.last_sent = 0
        self.frozen_frames = None
        self.frame += 1
        self.result_frame = self.frame
        self.send('ocr.region',{'session_id':s['session_id'],'frame_id':self.frame,
            'region':{'x':region.x(),'y':region.y(),'width':region.width(),'height':region.height()}})
        self._show_output()
        if s['automatic'] and not s['paused']: self.timer.start()

    def selected(self, region):
        frames = self.canvas.frames
        self._accept_region(region)
        self._prepare((self.session['session_id'],self.generation,'current'),frames,region)

    def poll(self):
        self._sync_host_focus()
        if (self.session and not self.session['paused'] and not self.host_focused
                and not (self.toolbar and self.toolbar.has_open_popup())):
            # The screen-capture fallback hides overlapping windows and would close the popup.
            self.capture('poll')

    def _submit_frame(self, image, data, *, automatic):
        self.image_size = (image.width(),image.height())
        self.last_sent = time.monotonic()
        self.send('ocr.frame',{'session_id':self.session['session_id'],'frame_id':self.frame,
            'png':data,'image_size':list(self.image_size), '_automatic_capture':automatic,
            '_capture_generation':self.generation,
            **({'_capture_revision':self.session['_capture_revision']} if '_capture_revision' in self.session else {}),
            **({'preview_id':self.session['preview_id']} if self.session.get('preview_id') else {})})

    def result(self,params):
        if not self.session or params['session_id'] != self.session['session_id']: return
        if 'before_selection' in self.session: return
        if params['frame_id'] < self.result_frame: return
        if not self.session['automatic'] and params['frame_id'] != self.frame: return
        self.blocks = params['blocks']
        self.result_frame = params['frame_id']
        self.image_size = params.get('image_size',self.image_size)
        self._finish_refresh()
        if self.canvas and not self.canvas.selecting: self.canvas.set_blocks(self.blocks,self.image_size)
        if self.toolbar:
            self.toolbar.status(str(tr('ocr.finished' if self.blocks else 'ocr.no_text')), glyph='Check' if self.blocks else 'ScanText')
            self.toolbar.update_state(self.session['automatic'],self.session['paused'],has_result=bool(self.blocks))
        return bool(self.canvas and not self.canvas.selecting)

    def error(self,params):
        if not self.session or params['session_id'] != self.session['session_id']: return
        if 'before_selection' in self.session or params['frame_id'] < self.result_frame: return
        if not self.session['automatic'] and params['frame_id'] != self.frame: return
        self.show_error(params['message'])
        self._advance_generation()
        self.retry_at = time.monotonic()+params['retry_after']
        self.accepted_pixels = None
        if params['paused']: self.control({'session_id':params['session_id'],'action':'pause'})

    def state(self, params):
        if not self.session or params['session_id'] != self.session['session_id'] or not self.toolbar: return
        stage, error = params['stage'], params['error']
        if error:
            message = error
            if params.get('retry_after',0) and not params['paused']:
                message += ' · ' + str(tr('ocr.retry_wait', seconds=max(1,round(params['retry_after']))))
        elif stage == 'ready':
            message = str(tr('ocr.finished' if self.blocks else 'ocr.no_text'))
            if params['paused']: message += ' · ' + str(tr('ocr.paused'))
        else:
            message = str(tr('ocr.paused' if params['paused'] and not params.get('busy') else 'ocr.stage.' + stage))
        if 'before_selection' not in self.session:
            self.toolbar.status(message, error=bool(error),
                glyph='Check' if stage == 'ready' and self.blocks else 'Pause' if params['paused'] else 'ScanText')
        self.toolbar.update_state(params['automatic'],params['paused'],editing='before_selection' in self.session,has_result=bool(self.blocks),has_region=bool(self.session.get('region')))

    def configure(self, params):
        if not self.session or params['session_id'] != self.session['session_id']: return
        settings = normalize_ocr(params['settings'])
        pending = self.pending_settings().get('ocr')
        if pending is not None:
            settings = {**settings,'style':pending['style']}
        self.session.update(interval_ms=settings['interval_ms'],automation=settings['automation'])
        self.timer.setInterval(int(settings['automation']['poll_ms']))
        self.overlay.config['ocr'] = settings
        region = self.session.get('region')
        if params.get('invalidate',params['restart']):
            self._advance_generation()
            self.frame = max(self.frame,params.get('frame_id',self.frame+1))
            self.result_frame = self.frame
            self.retry_at = 0
            self.session.pop('pending_capture',None)
            self.session.pop('refreshing',None)
        if '_capture_revision' in params:
            self.session['_capture_revision'] = params['_capture_revision']
        self.session['paused'] = params.get('paused',self.session['paused'])
        if 'blocks' in params: self.blocks = params['blocks']
        if 'image_size' in params: self.image_size = params['image_size']
        if params['restart']:
            self.blocks = []
            self.current_pixels = self.accepted_pixels = None
            self.last_sent = 0
        self._sync_locked()
        if self.session['paused']:
            self.timer.stop()
        elif self.session.get('refreshing'): self.timer.stop()
        elif region and 'before_selection' not in self.session:
            if self.session['automatic']: self.timer.start()
            elif params['restart']: self.capture('current')
        if region and 'before_selection' not in self.session:
            self._show_output()

    def show_error(self, message):
        if not self.session: return
        if not self.toolbar and not self.session.get('preview_id'):
            self._create_toolbar()
            self.toolbar.update_state(self.session['automatic'],self.session['paused'],has_region=bool(self.session.get('region')))
            self.toolbar.activate()
        self._finish_refresh()
        if self.toolbar:
            self.toolbar.status(str(message),error=True)

    def _finish_refresh(self):
        if self.session.pop('refreshing',False) and self.session['automatic'] and not self.session['paused']:
            self.timer.start()

    def close(self):
        self.stop()
        self.window_worker.close()
        self.pool.shutdown(wait=True,cancel_futures=True)
