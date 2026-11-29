"""Persistent OCR region, input mode and commands, separate from translations."""
from PyQt5.QtCore import Qt, QEvent, QMargins, QRectF, QPointF, QSignalBlocker, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QCursor, QPainter, QPen, QRegion
from PyQt5.QtWidgets import QWidget, QHBoxLayout, QVBoxLayout, QPushButton, QDialog, QTextEdit, QApplication, QLabel, QWidgetAction
from i18n import tr
from overlay_style import (ToolbarPanel, prepare_popup, style_popup, tool_button, toolbar_layout,
                           icon, ToolbarAutoHide, ToolbarVisibilityMenu, PopupToggleCheckBox)
from ocr.actions import TOOLBAR_ACTIONS
from ocr.settings import chrome_config
from overlay_controls import popup_heading


class OcrStatus(ToolbarPanel):
    """A non-activating status surface that follows the region toolbar."""

    def __init__(self, toolbar, colors):
        super().__init__(toolbar, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setObjectName('ocrStatus')
        self.toolbar = toolbar
        self.message = self.details = ''
        self.error = False
        self.glyph = 'ScanText'
        self._key = None
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.setInterval(3000)
        self.timer.timeout.connect(self.expire)
        prepare_popup(self, colors)
        row = QHBoxLayout(self)
        row.setContentsMargins(12, 8, 12, 8)
        row.setSpacing(8)
        self.symbol = QLabel(self)
        self.symbol.setFixedSize(18, 18)
        self.text = QLabel(self)
        self.text.setTextFormat(Qt.PlainText)
        row.addWidget(self.symbol)
        row.addWidget(self.text)
        self.update_style(colors, {})

    def update_style(self, colors, config):
        self.set_toolbar_style(colors, config.get('overlay_background_opacity', .8),
                               config.get('overlay_border', True))
        self.setWindowOpacity(config.get('overlay_opacity', 1))
        self._render()

    def _render(self):
        colors = self._popup_colors
        self.symbol.setPixmap(icon(self.glyph,
            colors['danger' if self.error else 'foreground']).pixmap(18, 18))
        self.setToolTip(self.details or self.message)
        self.setAccessibleName(self.message)
        self.setAccessibleDescription(self.details)
        self.setCursor(Qt.PointingHandCursor if self.error else Qt.ArrowCursor)
        self.position()

    def status(self, message, *, error=False, glyph='ScanText', details='', force=False):
        key = (message, error, glyph, details)
        if not force and key == self._key: return
        self._key = key
        self.message, self.error, self.glyph, self.details = message, error, glyph, details
        if message: self.timer.start()
        else: self.timer.stop()
        self._render()
        self.sync_visibility()

    def sync_visibility(self):
        self.setVisible(self.timer.isActive() and self.toolbar.isVisible())
        if self.isVisible(): self.raise_()

    def expire(self):
        self.timer.stop()
        self.hide()

    def position(self, available=None):
        if available is None:
            screen = QApplication.screenAt(self.toolbar.geometry().center()) or QApplication.primaryScreen()
            available = screen.availableGeometry()
        width = max(0, min(360, available.width() - self.toolbar.width() - 8) - 52)
        self.text.setText(self.text.fontMetrics().elidedText(self.message.replace('\n', ' '), Qt.ElideRight, width))
        self.layout().activate()
        self.adjustSize()
        x = self.toolbar.geometry().right() + 9
        y = self.toolbar.y() + (self.toolbar.height() - self.height()) // 2
        self.move(x, max(available.top(), min(y, available.bottom() - self.height() + 1)))

    def mouseReleaseEvent(self, event):
        if self.error and event.button() == Qt.LeftButton: self.toolbar.show_status()
        else: super().mouseReleaseEvent(event)


class OcrToolbar(ToolbarPanel):
    action = pyqtSignal(str)
    hidden_tools_changed = pyqtSignal(object)
    move_started = pyqtSignal(object)
    move_requested = pyqtSignal(object)
    move_finished = pyqtSignal()

    def __init__(self, colors):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setObjectName('ocrToolbar')
        self.region = None
        self.message = ''
        self.status_error = False
        self._hidden = set()
        self._automatic = False
        self._active = self._pinned = self._editing = False
        self._locked = False
        self._offset = self._drag_start = None
        self.appearance = None
        prepare_popup(self, colors)
        row = toolbar_layout(self)
        self.buttons = {}
        for action, glyph, key in [('drag','GripHorizontal','ocr.drag_toolbar'), *TOOLBAR_ACTIONS,
                                   ('more','Ellipsis','overlay.toolbar_buttons'),('stop','X','ocr.stop')]:
            button = tool_button(self, glyph, colors)
            button.setToolTip(str(tr(key)))
            button.setAccessibleName(button.toolTip())
            row.addWidget(button)
            self.buttons[action] = button
            if action not in ('drag','more'):
                button.clicked.connect(lambda _, name=action: self.action.emit(name))
        self.buttons['refresh'].setToolTip(str(tr('ocr.refresh')) + '\n' + str(tr('ocr.refresh_hint')))
        self.buttons['drag'].setObjectName('overlayDragHandle')
        self.buttons['drag'].setCursor(Qt.OpenHandCursor)
        self.buttons['drag'].installEventFilter(self)
        self.buttons['passthrough'].setCheckable(True)
        self.buttons['toolbar_pinned'].setCheckable(True)
        self.buttons['locked'].setCheckable(True)
        self.menu = ToolbarVisibilityMenu(self)
        self.menu.setAttribute(Qt.WA_NoMouseReplay)
        prepare_popup(self.menu, colors)
        self.menu.installEventFilter(self)
        popup_heading(self.menu, str(tr('overlay.toolbar_buttons')))
        content = QWidget(self.menu)
        content.setObjectName('popupToolbarList')
        options = QVBoxLayout(content)
        options.setContentsMargins(0, 0, 0, 0)
        options.setSpacing(0)
        self.toggles = {}
        for action, _, key in TOOLBAR_ACTIONS:
            box = PopupToggleCheckBox(str(tr(key)), content)
            box.setObjectName('popupToolbarToggle')
            box.setAccessibleName(str(tr(key)))
            box.setCursor(Qt.PointingHandCursor)
            box.setFixedHeight(32)
            box.setChecked(True)
            box.toggled.connect(lambda checked, name=action: self.set_tool_visible(name, checked))
            options.addWidget(box)
            self.toggles[action] = box
        item = QWidgetAction(self.menu)
        item.setDefaultWidget(content)
        self.menu.addAction(item)
        self.menu.setMinimumWidth(200)
        self.buttons['more'].clicked.connect(self.show_tools)
        self.notice = OcrStatus(self, colors)
        self.auto_hide = ToolbarAutoHide(self, self, enabled=lambda: self._active,
            hovered=lambda: self._hovered(), keep_visible=lambda: self._pinned or self._editing
                or self._drag_start is not None or self.has_open_popup())
        self.update_style(colors, {})
        self.set_passthrough(False)
        self.update_state(False, False)

    def update_style(self, colors, config):
        config = chrome_config(config)
        style_popup(self.menu, colors)
        self.set_toolbar_style(colors, config.get('overlay_background_opacity', .8),
                               config.get('overlay_border', True))
        self.setWindowOpacity(config.get('overlay_opacity', 1))
        for button in self.buttons.values():
            button.setIcon(icon(button.property('glyph'), colors['foreground'], colors['muted']))
        self.notice.update_style(colors, config)
        if self.appearance is not None: self.appearance.sync(config,colors)
        self._hidden = set(config.get('ocr_hidden_tools', []))
        self.set_pinned(config.get('ocr_toolbar_pinned', False))
        self.set_locked(config.get('ocr_locked', False))
        for action, box in self.toggles.items():
            with QSignalBlocker(box): box.setChecked(action not in self._hidden)
        self._layout_tools()

    def set_pinned(self, pinned):
        self._pinned = pinned
        self.buttons['toolbar_pinned'].setChecked(pinned)
        self.auto_hide.update()

    def set_locked(self, locked):
        self._locked = locked
        self.buttons['locked'].setChecked(locked)
        self.buttons['drag'].setEnabled(not locked and self.region is not None)
        self.buttons['drag'].setCursor(Qt.ArrowCursor if locked else
            Qt.ClosedHandCursor if self._drag_start is not None else Qt.OpenHandCursor)
        if locked: self._drag_start = None

    def _hovered(self):
        point = QCursor.pos()
        return (self.geometry().contains(point) or bool(self.region and self.region.contains(QPointF(point)))
                or (self.notice.isVisible() and self.notice.geometry().contains(point)))

    def has_open_popup(self):
        return (self.menu.isVisible() or self.appearance is not None
                or any(dialog.isVisible() for dialog in self.findChildren(QDialog)))

    def activate(self):
        self._active = True
        self.auto_hide.hover_timer.start()
        self.auto_hide.reveal()
        self.auto_hide.update()

    def suspend(self):
        self._active = False
        self.auto_hide.stop()
        self.notice.expire()
        self._drag_start = None
        self.buttons['drag'].setCursor(Qt.OpenHandCursor)
        self.hide()

    def _layout_tools(self):
        for action, _, _ in TOOLBAR_ACTIONS:
            self.buttons[action].setVisible(action not in self._hidden and (action != 'pause' or self._automatic))
        self.layout().activate()
        self.adjustSize()
        self.position(self.region)

    def set_tool_visible(self, action, visible):
        if visible: self._hidden.discard(action)
        else: self._hidden.add(action)
        self._layout_tools()
        self.hidden_tools_changed.emit([key for key, _, _ in TOOLBAR_ACTIONS if key in self._hidden])

    def show_tools(self):
        if self.menu.isVisible():
            self.menu.close()
            return
        point = self.buttons['more'].mapToGlobal(self.buttons['more'].rect().bottomLeft())
        screen = QApplication.screenAt(point) or QApplication.primaryScreen()
        available = screen.availableGeometry()
        size = self.menu.sizeHint()
        point.setX(max(available.left(), min(point.x(), available.right() - size.width() + 1)))
        if point.y() + size.height() > available.bottom(): point.setY(self.y() - size.height() - 2)
        self.menu.popup(point)

    def show_appearance(self, config):
        if self.appearance is not None:
            self.appearance.close()
            return
        from desktop_runtime.ocr_appearance import OcrAppearance
        self.appearance = OcrAppearance(self, config, self._popup_colors)
        self.appearance.closed.connect(self._appearance_closed)
        self.appearance.show()
        self.appearance.raise_()
        self.auto_hide.update()

    def _appearance_closed(self):
        self.appearance = None
        self.auto_hide.update()

    def raise_controls(self):
        # Translation/region windows are independent topmost surfaces. Restore
        # controls from parent to child so open combo lists and menus stay above
        # their settings panel when those surfaces are redrawn.
        self.raise_()
        for window in self.findChildren(QWidget):
            if window.isWindow() and window.isVisible(): window.raise_()

    def update_state(self, automatic, paused, *, editing=False, has_result=False, has_region=True):
        self._editing = editing
        button = self.buttons['pause']
        self._automatic = automatic
        button.setEnabled(not editing)
        button.setProperty('glyph', 'Play' if paused else 'Pause')
        button.setIcon(icon(button.property('glyph'), self._popup_colors['foreground'], self._popup_colors['muted']))
        button.setToolTip(str(tr('ocr.resume' if paused else 'ocr.pause')))
        button.setAccessibleName(button.toolTip())
        self.buttons['passthrough'].setEnabled(not editing and has_region)
        self.buttons['refresh'].setEnabled(not editing and has_region)
        self.buttons['drag'].setEnabled(has_region and not self._locked)
        self.buttons['locked'].setEnabled(not editing and has_region)
        self.buttons['results'].setEnabled(has_result)
        self._layout_tools()

    def set_passthrough(self, enabled):
        button = self.buttons['passthrough']
        button.setChecked(enabled)
        button.setAccessibleName(str(tr('overlay.passthrough')))
        button.setToolTip(str(tr('overlay.passthrough'))+'\n'+str(tr('overlay.passthrough_hint')))

    def position(self, region):
        self.region = region
        point = region.topLeft().toPoint() + self._offset if region and self._offset is not None else None
        screen = QApplication.screenAt(point if point is not None else region.topLeft().toPoint()) if region else QApplication.primaryScreen()
        screen = screen or QApplication.primaryScreen()
        available = screen.availableGeometry()
        self.notice.position(available)
        target = region or QRectF(available)
        x = round(target.left())
        y = round(target.top()) - self.height() - 8
        top = available.top()
        if y < top: y = max(top, round(target.top()) + RegionEditor.grip + 4)
        if point is not None: x, y = point.x(), point.y()
        right = available.right() - self.notice.width() - 8
        x = max(available.left(), min(x, right - self.width() + 1))
        y = max(top, min(y, available.bottom() - self.height() + 1))
        self.move(x, y)

    def status(self, message, *, error=False, glyph='ScanText', force=False):
        self.message = message
        self.status_error = error
        self.notice.status(message, error=error,
            glyph='TriangleAlert' if error else glyph, force=force)
        self.position(self.region)

    def moveEvent(self, event):
        super().moveEvent(event)
        if hasattr(self, 'notice'): self.notice.position()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, 'notice'): self.notice.position()

    def eventFilter(self, watched, event):
        if (watched is self.menu
                and event.type() in (QEvent.MouseButtonPress, QEvent.MouseButtonDblClick)
                and event.button() == Qt.LeftButton
                and not watched.rect().contains(event.pos())):
            anchor = self.buttons['more']
            if anchor.rect().contains(anchor.mapFromGlobal(event.globalPos())):
                # Suppress Qt's outside-click replay, which would reopen the
                # menu after dismissing it on the same toolbar button.
                watched.setAttribute(Qt.WA_NoMouseReplay)
                watched.close()
                event.accept()
                return True
        if watched is self.buttons['drag'] and watched.isEnabled():
            if event.type() == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
                self._drag_start = (event.globalPos(), self.pos())
                self._offset = self.pos() - self.region.topLeft().toPoint()
                watched.setCursor(Qt.ClosedHandCursor)
                self.move_started.emit(event.globalPos())
                return True
            if event.type() == QEvent.MouseMove and self._drag_start is not None:
                start, original = self._drag_start
                delta = event.globalPos() - start
                if delta.manhattanLength() >= QApplication.startDragDistance():
                    screen = QApplication.screenAt(event.globalPos()) or QApplication.primaryScreen()
                    available = screen.availableGeometry()
                    self.notice.position(available)
                    point = original + delta
                    right = available.right() - self.notice.width() - 8
                    point.setX(max(available.left(),
                        min(point.x(), right - self.width() + 1)))
                    point.setY(max(available.top(),
                        min(point.y(), available.bottom() - self.height() + 1)))
                    self.move_requested.emit(start + point - original)
                return True
            if event.type() == QEvent.MouseButtonRelease and event.button() == Qt.LeftButton:
                self._drag_start = None
                watched.setCursor(Qt.OpenHandCursor)
                self.move_finished.emit()
                return True
        return super().eventFilter(watched, event)

    def hideEvent(self, event):
        self.menu.hide()
        self.notice.hide()
        if self.appearance is not None: self.appearance.close()
        super().hideEvent(event)

    def showEvent(self, event):
        super().showEvent(event)
        self.notice.sync_visibility()

    def _show_text(self, title, text):
        dialog = QDialog(self, Qt.Tool | Qt.WindowStaysOnTopHint)
        style_popup(dialog, self._popup_colors)
        dialog.setStyleSheet(dialog.styleSheet() + f'QDialog {{ background:{self._popup_colors["surface"]}; }}')
        dialog.setAttribute(Qt.WA_DeleteOnClose)
        dialog.setWindowTitle(title)
        layout = QVBoxLayout(dialog)
        content = QTextEdit(dialog)
        content.setReadOnly(True)
        content.setPlainText(text)
        layout.addWidget(content)
        close = QPushButton(str(tr('common.close')), dialog)
        close.clicked.connect(dialog.close)
        layout.addWidget(close)
        dialog.resize(520, 360)
        dialog.show()

    def show_status(self):
        self._show_text(str(tr('ocr.status')), self.message)

    def show_results(self, blocks):
        self._show_text(str(tr('ocr.view_results')), '\n\n'.join(b['source'] + '\n' + b['translation'] for b in blocks))

    def closeEvent(self, event):
        event.ignore()
        self.action.emit('stop')


class RegionEditor(QWidget):
    """Drag the body or resize edges/corners; explicitly switch to passthrough."""
    started = pyqtSignal()
    committed = pyqtSignal(object)
    changed = pyqtSignal(object)
    grip = 8
    _frame_margins = QMargins(7, 7, 7, 7)

    def __init__(self, region, colors):
        super().__init__(None, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.colors = colors
        self.anchor = None
        self.dragging = self.hovered = self.passthrough = self.locked = False
        self.set_region_geometry(region.toAlignedRect())
        self.setMouseTracking(True)
        self.setCursor(Qt.OpenHandCursor)

    def region_geometry(self):
        return self.geometry().marginsRemoved(self._frame_margins)

    def set_region_geometry(self, region):
        self.setGeometry(region.marginsAdded(self._frame_margins))

    def set_passthrough(self, enabled):
        from native_window import set_input_passthrough
        if self.passthrough == enabled: return
        set_input_passthrough(self, enabled)
        self.setAttribute(Qt.WA_TransparentForMouseEvents, enabled)
        self.passthrough = enabled
        self.hovered = False
        self.update()

    def set_locked(self, locked):
        if self.locked == locked: return
        self.locked = locked
        if locked and self.anchor is not None: self.finish_drag()
        self.setCursor(Qt.ArrowCursor if locked else Qt.OpenHandCursor)
        self.update()

    def enterEvent(self, event):
        self.hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event):
        self.hovered = False
        self.update()
        super().leaveEvent(event)

    def paintEvent(self, event):
        painter = QPainter(self)
        region = self.rect().marginsRemoved(self._frame_margins)
        if not self.passthrough:
            # A zero-alpha layered window passes input through on Windows.
            painter.fillRect(self.rect(), QColor(0, 0, 0, 1))
        # Leave room for screen-capture rounding at fractional display scales.
        painter.setClipRegion(QRegion(self.rect()).subtracted(QRegion(region.adjusted(-1, -1, 1, 1))))
        painter.setRenderHint(QPainter.Antialiasing)
        active = not (self.passthrough or self.locked) and (self.hovered or self.dragging)
        color = QColor(self.colors['accent'] if active else self.colors['border-hover'])
        painter.setPen(QPen(color, 1))
        painter.setBrush(Qt.NoBrush)
        painter.drawRoundedRect(QRectF(region).adjusted(-2.5, -2.5, 2.5, 2.5), 8, 8)
        if active:
            painter.setBrush(QColor(self.colors['surface']))
            handles = QRectF(region).adjusted(-4, -4, 4, 4)
            for corner in (handles.topLeft(), handles.topRight(), handles.bottomLeft(), handles.bottomRight()):
                painter.drawEllipse(corner, 2.5, 2.5)

    def _edges(self, point):
        region = self.rect().marginsRemoved(self._frame_margins)
        return (point.x() < region.left() + self.grip, point.x() > region.right() - self.grip,
                point.y() < region.top() + self.grip, point.y() > region.bottom() - self.grip)

    @staticmethod
    def _cursor_for_edges(edges):
        left,right,top,bottom = edges
        if (left or right) and (top or bottom):
            return Qt.SizeFDiagCursor if left == top else Qt.SizeBDiagCursor
        if left or right: return Qt.SizeHorCursor
        if top or bottom: return Qt.SizeVerCursor
        return Qt.OpenHandCursor

    def mousePressEvent(self, event):
        if self.passthrough or self.locked or event.button() != Qt.LeftButton: return
        self._begin_gesture(event.globalPos(), self._edges(event.pos()))

    def begin_move(self, point):
        self._begin_gesture(point, (False, False, False, False))

    def _begin_gesture(self, point, edges):
        if self.locked: return
        self.anchor = point
        self.original = self.region_geometry()
        self.edges = edges
        self.resizing = any(self.edges)
        self.setCursor(self._cursor_for_edges(self.edges))
        self.dragging = False

    def mouseMoveEvent(self, event):
        if self.passthrough or self.locked: return
        if self.anchor is None:
            self.setCursor(self._cursor_for_edges(self._edges(event.pos())))
            return
        self.drag_to(event.globalPos())

    def drag_to(self, point):
        if self.anchor is None: return
        delta = point - self.anchor
        if not self.dragging:
            if delta.manhattanLength() < QApplication.startDragDistance(): return
            self.dragging = True
            if not self.resizing: self.setCursor(Qt.ClosedHandCursor)
            self.started.emit()
        rect = self.original.translated(delta) if not self.resizing else self.original.adjusted(
            delta.x() if self.edges[0] else 0, delta.y() if self.edges[2] else 0,
            delta.x() if self.edges[1] else 0, delta.y() if self.edges[3] else 0)
        if rect.width() >= 16 and rect.height() >= 16:
            self.set_region_geometry(rect)
            self.changed.emit(QRectF(rect))
            self.update()

    def mouseReleaseEvent(self, event):
        if event.button() != Qt.LeftButton or self.anchor is None: return
        self.finish_drag()
        self.setCursor(self._cursor_for_edges(self._edges(event.pos())))

    def finish_drag(self):
        self.anchor = None
        dragged, self.dragging = self.dragging, False
        if dragged: self.committed.emit(QRectF(self.region_geometry()))
        self.setCursor(Qt.ArrowCursor if self.locked else Qt.OpenHandCursor)
        self.update()
