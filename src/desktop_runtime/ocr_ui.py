"""Qt screenshot selection and click-through text overlays. No OCR runs here."""
import base64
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
from desktop_runtime.ocr_windows import window_capture_target, capture_target_window
from i18n import tr
from overlay_style import palette, style_popup
from ocr.settings import normalize_ocr, validate_ocr, chrome_config
from font_settings import recent_fonts
from ocr.pipeline import image_difference, comparison_pixels
from PIL import Image
from desktop_runtime.ocr_controls import OcrToolbar, RegionEditor
from native_window import main_taskbar_window, taskbar_window_visible
from process_runtime import foreground_process_id


class TranslationBox(QLabel):
    def __init__(self, block, parent):
        super().__init__(block['translation'],parent)
        self.block = block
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
        self.source_masks.clear()
        self.update()

    def set_blocks(self, blocks, image_size):
        self.clear_boxes()
        if not self.region:
            return
        self.rendered_blocks, self.rendered_size = blocks, image_size
        style = normalize_ocr(self.config.get('ocr'))['style']
        self.cover_color = QColor(self.colors['surface'] if style['inherit'] else style['background'])
        self.cover_color.setAlpha(255)
        width,height = image_size
        sx,sy = self.region.width()/width,self.region.height()/height
        for block in blocks:
            if not block['translation']: continue
            xs,ys = zip(*block['polygon'])
            left = self.region.x()-self.virtual.x()+min(xs)*sx
            top = self.region.y()-self.virtual.y()+min(ys)*sy
            right = self.region.x()-self.virtual.x()+max(xs)*sx
            bottom = self.region.y()-self.virtual.y()+max(ys)*sy
            # Mask the full source independently of translated-text layout and
            # round outward so fractional coordinates cannot expose glyph edges.
            source = QRectF(QPointF(left,top),QPointF(right,bottom)).adjusted(-2,-2,2,2)
            region_right = self.region.right()-self.virtual.x()
            region_bottom = self.region.bottom()-self.virtual.y()
            box = TranslationBox(block,self)
            if style['show_source'] and block['translation']:
                box.setText(block['source']+'\n'+block['translation'])
            maximum = style['max_size'] or int(self.config.get('font_size',18))
            minimum = min(maximum, int(style['min_size']))
            font = QFont(self.config.get('font_family','') if style['inherit'] else style['font_family'] or self.config.get('font_family',''),maximum)
            box.setAlignment({'top_left':Qt.AlignLeft|Qt.AlignTop,'top_center':Qt.AlignHCenter|Qt.AlignTop,
                'top_right':Qt.AlignRight|Qt.AlignTop,'center':Qt.AlignCenter}[style['alignment']])
            lower_edges = [min(p[1] for p in other['polygon'])*sy+self.region.y()-self.virtual.y()
                for other in blocks if other is not block
                and min(p[1] for p in other['polygon'])*sy+self.region.y()-self.virtual.y() > top+max(4,(bottom-top)*.5)
                and min(max(p[0] for p in other['polygon'])*sx+self.region.x()-self.virtual.x(),right)
                    > max(min(p[0] for p in other['polygon'])*sx+self.region.x()-self.virtual.x(),left)]
            # Resolve neighboring rows before choosing the font and padding.
            # Clipping an already fitted label here can cut through glyphs.
            bottom_limit = min([region_bottom,*lower_edges])
            box_left,box_top = round(left),round(top)
            max_height = max(1,int(bottom_limit)-box_top)
            available_width = max(1,min(int(region_right)-box_left,max(40,int(right-left)+12)))
            available_height = min(max_height,max(18,int(bottom-top)+8))
            measured = box.fit_text(font,minimum,available_width,available_height,style['auto_fit'])
            if measured.height()+2*box.margin() > available_height:
                neighbors = [min(p[0] for p in other['polygon'])*sx+self.region.x()-self.virtual.x()
                    for other in blocks if other is not block
                    and min(p[0] for p in other['polygon'])*sx+self.region.x()-self.virtual.x() > right
                    and min(p[1] for p in other['polygon'])*sy+self.region.y()-self.virtual.y() < bottom
                    and max(p[1] for p in other['polygon'])*sy+self.region.y()-self.virtual.y() > top]
                available_width = max(available_width,int(min([region_right,*neighbors]))-box_left)
                measured = box.fit_text(font,minimum,available_width,available_height,style['auto_fit'])
            height = min(max_height,max(available_height,measured.height()+2*box.margin()))
            box.setGeometry(box_left,box_top,available_width,height)
            self.source_masks.append(source.united(QRectF(box.geometry())).toAlignedRect().intersected(self.rect()))
            color = self.config.get('font_color','auto') if style['inherit'] else style['color']
            if color == 'auto':
                color = self.colors['foreground']
            box.setStyleSheet(f'background:{self.cover_color.name()};color:{color};border-radius:0;')
            box.setToolTip(str(tr('ocr.expand')))
            if measured.height()+2*box.margin() > height:
                more = QLabel('…',box)
                more.setAlignment(Qt.AlignCenter)
                more.setGeometry(max(0,available_width-24),max(0,height-20),24,20)
                more.setAttribute(Qt.WA_TransparentForMouseEvents)
            box.show()
            self.boxes.append(box)
        self.bar.raise_()
        self.set_message(str(tr('ocr.finished' if blocks else 'ocr.no_text')))
        self.update()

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


def prepare_capture(image, *, encode=True):
    """Worker-only image comparison and encoding; no QWidget access."""
    rgb = image.convertToFormat(QImage.Format_RGB888)
    pointer = rgb.constBits(); pointer.setsize(rgb.byteCount())
    pixels = comparison_pixels(Image.frombytes('RGB',(rgb.width(),rgb.height()),bytes(pointer),'raw','RGB',rgb.bytesPerLine()))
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
    encoded = pyqtSignal(object,object,object)
    window_captured = pyqtSignal(object,object)

    def __init__(self, overlay, send, *, pending_settings=None):
        super().__init__(overlay)
        self.overlay, self.send = overlay, send
        self.pending_settings = pending_settings or (lambda: self.overlay._pending_config)
        self.appearance_save_error = ''
        self.pool = ThreadPoolExecutor(max_workers=1,thread_name_prefix='ocr-capture')
        self.session = None
        self.canvas = self.toolbar = self.editor = None
        self.frame = self.generation = 0
        self.image_size = (1,1)
        self.current_pixels = self.sent_pixels = None
        self.current_hash = self.sent_hash = None
        self.stable_at = self.last_sent = self.retry_at = 0
        self.capturing = False
        self.window_job = None
        self.window_failed_target = None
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
        self.encoded.connect(self._encoded)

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

    def stop(self):
        self.generation += 1
        self.timer.stop()
        self.focus_timer.stop()
        self.host_focused = False
        self.host_window = None
        self.host_window_visible = None
        self.session = None
        self.window_failed_target = None
        self.frozen_frames = None
        self.blocks = []
        self.current_pixels = self.sent_pixels = None
        self.current_hash = self.sent_hash = None
        self.last_sent = self.retry_at = 0
        for name in ('canvas','toolbar','editor'): self._delete(name)

    def _show_output(self):
        s = self.session
        self._delete('canvas')
        if s.get('preview_id'): return
        region = s.get('region')
        hosts = s.get('exclude_windows', [])
        if region and hosts:
            self.host_focused = foreground_process_id() in hosts
        if self.editor and self.editor.anchor is not None:
            region = QRectF(self.editor.region_geometry())
        if region and 'before_selection' not in s:
            self.canvas = ScreenCanvas(self.overlay.config,region=region,automatic=s['automatic'],colors=self.overlay.colors)
            self.canvas.set_interactive(s['paused'])
            if self.blocks: self.canvas.set_blocks(self.blocks,self.image_size)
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
        self.generation += 1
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
        action = params['action']
        if action == 'adjust_region':
            if s['passthrough']: self.action('passthrough')
            self._begin_drag(notify=False)
            return
        if action == 'reselect':
            self.generation += 1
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
            self.generation += 1
            self._delete('editor')
            self._delete('canvas')
            s['paused'] = s.pop('before_selection',params.get('paused',False))
            if s.get('region'):
                self._show_output()
                self.current_pixels = self.sent_pixels = None
                if s['automatic'] and not s['paused']: self.timer.start()
            return
        if action in ('capture_current', 'refresh'):
            if action == 'refresh':
                self.generation += 1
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
        self.generation += 1
        s.pop('refreshing', None)
        s['automatic'] = params.get('automatic',s['automatic'])
        if action == 'start_auto': s['automatic'] = True
        s['paused'] = action == 'pause'
        self.current_pixels = self.sent_pixels = None
        self.current_hash = self.sent_hash = None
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
                try: self.captured.emit(ticket,capture_macos(region,exclusions),None)
                except Exception as error: self.captured.emit(ticket,None,error)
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
        try:
            with capture_guard(visible, wait_for_frame=False) if ticket[2] == 'poll' else capture_guard(visible):
                frames = capture_windows(region)
            self._captured(ticket,frames,None)
        except Exception as error: self._captured(ticket,None,error)

    def _try_window_capture(self, ticket, region):
        if self.window_job is not None:
            return False
        target = window_capture_target(region, self.session.get('exclude_windows', []))
        if target is None or target == self.window_failed_target:
            return False
        job = {'ticket': ticket, 'region': QRectF(region), 'target': target, 'expired': False}
        self.window_job = job

        def run():
            try:
                frames = capture_target_window(target, job['region'])
            except Exception:
                frames = None
            try:
                self.window_captured.emit(job, frames)
            except RuntimeError:
                pass  # Qt may have disposed the controller during shutdown.

        # PrintWindow depends on the foreign window responding. Keep it out of
        # the UI and encoding lanes and allow only one in-flight native call.
        threading.Thread(target=run, name='ocr-window-capture', daemon=True).start()
        self.window_timeout.start(160)
        return True

    def _finish_window_poll(self, job, frames):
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
                self.window_failed_target = job['target']
            self._finish_window_poll(job, None)

    def _window_capture_finished(self, job, frames):
        self.window_job = None
        self.window_timeout.stop()
        if job['expired']:
            return
        if self._matches(job['ticket']):
            if frames is None:
                self.window_failed_target = job['target']
            elif window_capture_target(job['region'], self.session.get('exclude_windows', [])) != job['target']:
                frames = None
        self._finish_window_poll(job, frames)

    def _matches(self,ticket):
        return self.session and ticket[:2] == (self.session['session_id'],self.generation)

    def _done_capture(self):
        self.capturing = False
        if self.session and self.session.get('pending_capture'):
            self.capture(self.session.pop('pending_capture'))

    def _failed(self,error):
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
            self.canvas.selected.connect(self.selected)
            self.canvas.quit_requested.connect(lambda:self.action('cancel_selection'))
            self.canvas.show(); self.canvas.raise_(); self.canvas.activateWindow(); self.canvas.setFocus()
            self._done_capture()
        else:
            self._prepare(ticket,frames,self.session['region'])

    def _prepare(self,ticket,frames,region):
        self.capturing = True
        def run():
            try: self.prepared.emit(ticket,prepare_capture(crop_frames(frames,region), encode=ticket[2] == "current"),None)
            except Exception as error: self.prepared.emit(ticket,None,error)
        self.pool.submit(run)

    def _prepared(self,ticket,result,error):
        if self._matches(ticket):
            if error:
                self._failed(error)
                return
            image,pixels,data = result
            if ticket[2] == 'current':
                self.current_pixels = self.sent_pixels = pixels
                self.stable_at = time.monotonic()
                self.frame += 1
                self.result_frame = self.frame
                self.submit(image,data)
            elif not self.session['paused']:
                self.observe(image,pixels,data)
                if data is None and self.capturing and self.sent_pixels is pixels:
                    return
        self._done_capture()

    def _accept_region(self, region):
        s = self.session
        self.window_failed_target = None
        s['region'] = QRectF(region)
        s['paused'] = s.pop('before_selection',s['paused'])
        self.blocks = []
        self.current_pixels = self.sent_pixels = None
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

    def observe(self,image,pixels=None,data=None):
        if pixels is None: image,pixels,_ = prepare_capture(image, encode=False)
        now = time.monotonic()
        options = self.session['automation']
        periodic = options['mode'] == 'periodic'
        changed = self.current_pixels is None or image_difference(pixels,self.current_pixels) > options['stable_tolerance']
        if changed:
            self.current_pixels = pixels
            self.stable_at = now
        ready = periodic or (now-self.stable_at >= options['stable_ms']/1000 and
                    (self.sent_pixels is None or image_difference(pixels,self.sent_pixels) > options['duplicate_tolerance']))
        if ready and now >= self.retry_at and now-self.last_sent >= self.session['interval_ms']/1000:
            # A transient change may settle back to the frame already being translated.
            self.frame += 1
            self.sent_pixels = pixels
            self.submit(image,data)

    def _encoded(self, ticket, result, error):
        if self._matches(ticket) and ticket[3] == self.frame:
            if error: self._failed(error)
            else: self.submit(result[0],result[2])
        self._done_capture()

    def submit(self,image,data=None):
        if data is None:
            ticket = (self.session['session_id'],self.generation,'encode',self.frame)
            self.capturing = True
            def encode():
                try: self.encoded.emit(ticket,encode_capture(image),None)
                except Exception as error: self.encoded.emit(ticket,None,error)
            self.pool.submit(encode)
            return
        self.image_size = (image.width(),image.height())
        self.last_sent = time.monotonic()
        self.send('ocr.frame',{'session_id':self.session['session_id'],'frame_id':self.frame,
            'png':data,'image_size':list(self.image_size),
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
        self.retry_at = time.monotonic()+params['retry_after']
        self.sent_pixels = None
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
            self.generation += 1
            self.frame = max(self.frame,params.get('frame_id',self.frame+1))
            self.result_frame = self.frame
            self.retry_at = 0
            self.session.pop('pending_capture',None)
            self.session.pop('refreshing',None)
        self.session['paused'] = params.get('paused',self.session['paused'])
        if 'blocks' in params: self.blocks = params['blocks']
        if 'image_size' in params: self.image_size = params['image_size']
        if params['restart']:
            self.blocks = []
            self.current_pixels = self.sent_pixels = None
            self.current_hash = self.sent_hash = None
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
        self.pool.shutdown(wait=True,cancel_futures=True)
