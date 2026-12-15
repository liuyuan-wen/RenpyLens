# -*- coding: utf-8 -*-
"""Translation overlay window with read mode and inline edit mode."""

from __future__ import annotations

import re
from PyQt5.QtWidgets import QWidget, QVBoxLayout, QApplication, QMenu, QPushButton, QHBoxLayout, QScrollBar, QLayout
from PyQt5.QtCore import QEvent, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QCursor, QFont, QTextCursor
from ui_theme import fit_window_to_screen
from native_window import configure_pointer_tracking, configure_overlay_behavior, prepare_native_window, is_left_mouse_activation, GameOverlayStacking
from application_paths import DEFAULT_FONT_FAMILY
from i18n import manager as i18n_manager, tr
from overlay_document import OverlayDocument
from overlay_format import speaker_prefix
from overlay_style import OverlayPanel


def target_key(target):
    return (target.get('game_id'), target.get('target_lang'), target.get('id') or target.get('source'),
            target.get('entry_type'), target.get('choice_index'))


class OverlayWindow(QWidget):
    config_updated = pyqtSignal(dict)
    visibility_changed = pyqtSignal(bool)
    edit_saved = pyqtSignal(dict)
    autosave_requested = pyqtSignal(dict)
    show_workbench_requested = pyqtSignal()
    show_home_requested = pyqtSignal()
    retranslate_requested = pyqtSignal()

    READ_MIN_WIDTH = 280
    LONG_TEXT_THRESHOLD_RATIO = 0.35
    LONG_TEXT_HEIGHT_RATIO = 0.30
    AUTO_HEIGHT_RATIO = 0.25
    LONG_TEXT_MIN_HEIGHT = 120
    READ_MIN_HEIGHT = 24
    READ_PANEL_VERTICAL_PADDING = 4
    READ_PANEL_HORIZONTAL_PADDING = 12
    READ_OUTER_MARGIN = 4
    READ_RESIZE_HANDLE_SIZE = 10
    READ_RESIZE_CORNER_SIZE = 18

    def __init__(self, config: dict):
        super().__init__()
        self.config = config
        self._auto_copy_original = None
        self._auto_copy_translation = None
        self._drag_pos = None
        self._drag_grabber = None
        self._is_resizing = False
        self._resize_edges = set()
        self._resize_start_pos = None
        self._resize_start_geometry = None
        self._pending_resize_pos = None
        self._long_text_mode = False
        self._edit_context = {"dialogue": None, "choices": []}
        self._editing_target = None
        self._pending_text = None
        self._edit_base_text = ""
        self._edit_is_dirty = False
        self._is_programmatic_text_change = False
        # Construct the native hand cursors before the window is shown. On
        # Windows the first standard-cursor switch can otherwise stall the
        # first drag while the cursor resource is created.
        self._open_hand_cursor = QCursor(Qt.OpenHandCursor)
        self._closed_hand_cursor = QCursor(Qt.ClosedHandCursor)
        self._interaction_warmed = False

        self.setWindowFlags(
            Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
        )
        self.setAttribute(Qt.WA_TranslucentBackground)
        self.setAttribute(Qt.WA_ShowWithoutActivating)
        self.setAttribute(Qt.WA_MacAlwaysShowToolWindow)
        self.setMouseTracking(True)
        self.setCursor(self._open_hand_cursor)

        self._game_stacking = GameOverlayStacking()
        self._game_stacking_timer = QTimer(self)
        self._game_stacking_timer.timeout.connect(self._maintain_game_stacking)
        self._stacking_event_timer = QTimer(self)
        self._stacking_event_timer.setSingleShot(True)
        self._stacking_event_timer.setInterval(16)
        self._stacking_event_timer.timeout.connect(self._maintain_game_stacking)
        self.destroyed.connect(self._game_stacking.stop_tracking)

        self._height_adjust_timer = QTimer(self)
        self._height_adjust_timer.setSingleShot(True)
        self._height_adjust_timer.timeout.connect(self._adjust_height)
        self._resize_frame_timer = QTimer(self)
        self._resize_frame_timer.setSingleShot(True)
        self._resize_frame_timer.setTimerType(Qt.PreciseTimer)
        self._resize_frame_timer.setInterval(16)
        self._resize_frame_timer.timeout.connect(self._flush_read_resize)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(4, 4, 4, 4)
        layout.setSpacing(4)

        self._showing_waiting_text = True
        self.read_container = OverlayPanel(self)
        self.read_container.setObjectName("readContainer")
        self.read_container.setCursor(Qt.OpenHandCursor)
        self.read_container.setMouseTracking(True)
        read_layout = QVBoxLayout(self.read_container)
        text_row = QHBoxLayout()
        text_row.setContentsMargins(0, 0, 0, 0)
        text_row.setSpacing(0)
        read_layout.addLayout(text_row, 1)
        read_layout.setSizeConstraint(QLayout.SetNoConstraint)
        read_layout.setContentsMargins(self.READ_PANEL_HORIZONTAL_PADDING, self.READ_PANEL_VERTICAL_PADDING,
                                       self.READ_PANEL_HORIZONTAL_PADDING, self.READ_PANEL_VERTICAL_PADDING)
        read_layout.setSpacing(0)
        self._read_layout = read_layout
        self._text_row = text_row

        self.label = OverlayDocument(tr("overlay.waiting"), self.read_container)
        self.label.set_font_family(config.get("font_family", DEFAULT_FONT_FAMILY))
        self.label.set_font_size(config.get("font_size", 22))
        self.label.set_font_bold(config.get("font_bold", False))
        color = config.get("font_color", "auto")
        self.label.set_text_color("#FFFFFF" if color == "auto" else color)
        self.label.setCursor(Qt.OpenHandCursor)
        text_row.addWidget(self.label, 1)
        self.label.blank_pressed.connect(self._begin_blank_drag)

        self.text_scrollbar = QScrollBar(Qt.Vertical, self.read_container)
        self.text_scrollbar.setCursor(Qt.ArrowCursor)
        self.text_scrollbar.setFixedWidth(16)
        self.text_scrollbar.valueChanged.connect(self.label.set_scroll_offset)
        self.text_scrollbar.hide()
        text_row.addWidget(self.text_scrollbar)
        self.label.verticalScrollBar().valueChanged.connect(self.text_scrollbar.setValue)
        layout.addWidget(self.read_container)

        self.editor_container = self.read_container
        self.edit_text = self.label
        self.edit_text.textChanged.connect(self._on_edit_text_changed)

        self.editor_footer = QWidget(self.editor_container)
        self.editor_footer.setObjectName("editorFooter")
        self.editor_footer.setCursor(self._open_hand_cursor)
        self.editor_footer.setMouseTracking(True)
        self._drag_surfaces = [self.editor_footer]
        self._register_drag_surface(self.editor_container)
        self.editor_footer.setToolTip(tr("overlay.drag_footer"))
        btn_row = QHBoxLayout(self.editor_footer)
        btn_row.setContentsMargins(0, 0, 34, 0)
        btn_row.setSpacing(6)
        btn_row.addStretch()

        self.btn_cancel_edit = QPushButton(tr("common.cancel"))
        self.btn_cancel_edit.setObjectName("editCancelButton")
        self.btn_cancel_edit.setCursor(Qt.PointingHandCursor)
        self.btn_cancel_edit.clicked.connect(self.cancel_edit)
        btn_row.addWidget(self.btn_cancel_edit)

        self.btn_save_edit = QPushButton(tr("common.save"))
        self.btn_save_edit.setObjectName("editSaveButton")
        self.btn_save_edit.setCursor(Qt.PointingHandCursor)
        self.btn_save_edit.clicked.connect(self._emit_save)
        btn_row.addWidget(self.btn_save_edit)

        read_layout.addWidget(self.editor_footer)
        self.editor_footer.hide()

        self.read_container.installEventFilter(self)
        self.editor_container.installEventFilter(self)
        self.editor_footer.installEventFilter(self)
        self._apply_editor_fonts()



        self._read_resize_handles = {}
        handle_cursors = {
            "left": Qt.SizeHorCursor,
            "right": Qt.SizeHorCursor,
            "bottom": Qt.SizeVerCursor,
            "bottom_left": Qt.SizeBDiagCursor,
            "bottom_right": Qt.SizeFDiagCursor,
        }
        for name, cursor in handle_cursors.items():
            handle = QWidget(self)
            handle.setObjectName("readResizeHandle")
            handle.setCursor(cursor)
            handle.setMouseTracking(True)
            handle.installEventFilter(self)
            handle.hide()
            self._read_resize_handles[name] = handle

        self.setGeometry(
            config.get("overlay_x", 560),
            config.get("overlay_y", 800),
            config.get("overlay_width", 800),
            80,
        )
        fit_window_to_screen(self)

        self.setContextMenuPolicy(Qt.CustomContextMenu)
        self.customContextMenuRequested.connect(self._show_context_menu)
        i18n_manager().language_changed.connect(self.retranslate_ui)
        self.destroyed.connect(lambda *_: i18n_manager().language_changed.disconnect(self.retranslate_ui))

    def showEvent(self, event):
        super().showEvent(event)
        if not self._interaction_warmed:
            prepare_native_window(self)
            self._set_read_drag_cursor(Qt.ClosedHandCursor)
            self._set_read_drag_cursor(Qt.OpenHandCursor)
            if self.label.isVisible():
                self.label.grab()
            self._interaction_warmed = True
        configure_pointer_tracking(self)
        try:
            configure_overlay_behavior(self)
        except Exception as e:
            print(f"[Overlay] Failed to configure window: {e}")
        self._sync_game_stacking()
        self.visibility_changed.emit(True)

    def retranslate_ui(self, *_, caption=True):
        self.edit_text.setPlaceholderText(tr("overlay.edit_placeholder"))
        self.editor_footer.setToolTip(tr("overlay.drag_footer"))
        self.btn_cancel_edit.setText(tr("common.cancel"))
        self.btn_save_edit.setText(tr("common.save"))
        if caption and self._showing_waiting_text:
            self.label.setText(tr("overlay.waiting"))

    def hideEvent(self, event):
        self._stop_game_stacking()
        self._clear_pointer_interaction()
        super().hideEvent(event)
        self.visibility_changed.emit(False)

    def set_game_context(self, executable, pid=0):
        if self._game_stacking.set_game(executable, pid):
            self._sync_game_stacking()

    def _sync_game_stacking(self):
        if self.isVisible() and self._game_stacking.enabled:
            self._game_stacking.start_tracking(self._queue_stacking_update)
            self._maintain_game_stacking()
            if not self._game_stacking_timer.isActive():
                self._game_stacking_timer.start(self._game_stacking.interval)
        else:
            self._stop_game_stacking()

    def _stop_game_stacking(self):
        self._game_stacking_timer.stop()
        self._stacking_event_timer.stop()
        self._game_stacking.stop_tracking()

    def _queue_stacking_update(self):
        if self.isVisible() and self._game_stacking.enabled and not self._stacking_event_timer.isActive():
            self._stacking_event_timer.start()

    def _game_stacking_handles(self):
        return [int(self.winId())]

    def _maintain_game_stacking(self):
        self._stacking_event_timer.stop()
        if (not self.isVisible() or getattr(self, '_menu_open', False)
                or self._drag_pos is not None or self._is_resizing):
            return
        self._game_stacking.keep_above_game(self._game_stacking_handles())
        timer = self._game_stacking_timer
        if timer.isActive() and timer.interval() != self._game_stacking.interval:
            timer.setInterval(self._game_stacking.interval)

    def _save_config(self):
        self.config_updated.emit(self.config)

    def _screen_limits(self) -> tuple[int, int]:
        screen = QApplication.screenAt(self.frameGeometry().center())
        if screen is None:
            screen = QApplication.primaryScreen()
        if screen:
            geometry = screen.availableGeometry()
            return geometry.width(), geometry.height()
        return 1920, 1080

    def _clamp_overlay_width(self, width: int) -> int:
        screen_width, _ = self._screen_limits()
        max_width = max(self.READ_MIN_WIDTH, screen_width - 24)
        return max(self.READ_MIN_WIDTH, min(int(width), max_width))

    def _apply_editor_fonts(self):
        font = QFont(QApplication.font())
        font.setPixelSize(13)
        for button in (self.btn_cancel_edit, self.btn_save_edit):
            button.setFont(font)
            button.setFixedHeight(32)

    def _position_read_resize_handles(self):
        if not hasattr(self, "_read_resize_handles"):
            return
        edge = self.READ_RESIZE_HANDLE_SIZE
        corner = self.READ_RESIZE_CORNER_SIZE
        rect = self.read_container.geometry()
        left, top, width, height = rect.x(), rect.y(), rect.width(), rect.height()
        geometries = {
            "left": (left, top, edge, max(1, height - corner)),
            "right": (left + max(0, width - edge), top, edge, max(1, height - corner)),
            "bottom": (left + corner, top + max(0, height - edge),
                       max(1, width - corner * 2), edge),
            "bottom_left": (left, top + max(0, height - corner), corner, corner),
            "bottom_right": (left + max(0, width - corner),
                             top + max(0, height - corner), corner, corner),
        }
        for name, handle in self._read_resize_handles.items():
            handle.setGeometry(*geometries[name])
            if handle.isHidden():
                handle.show()
                handle.raise_()

    def resizeEvent(self, event):
        self._position_read_resize_handles()
        super().resizeEvent(event)

    def _set_edit_dirty_state(self, dirty: bool, base_text: str | None = None):
        self._edit_is_dirty = bool(dirty and self._editing_target)
        if base_text is not None:
            self._edit_base_text = str(base_text)

    def _set_edit_text_programmatically(self, text: str):
        self._is_programmatic_text_change = True
        try:
            self.edit_text.setPlainText(str(text or ""))
        finally:
            self._is_programmatic_text_change = False

    def _on_edit_text_changed(self):
        if self._is_programmatic_text_change or not self._editing_target:
            return
        current_text = self.edit_text.toPlainText()
        self._set_edit_dirty_state(current_text != self._edit_base_text)

    def _build_edit_payload(self) -> dict | None:
        if not self._editing_target:
            return None
        payload = dict(self._editing_target)
        payload["translation"] = self.edit_text.toPlainText().strip()
        return payload

    def _same_edit_target(self, left: dict | None, right: dict | None) -> bool:
        return bool(left and right and target_key(left) == target_key(right))

    def _resolve_follow_target(self, dialogue_target: dict | None, choice_targets: list[dict]) -> dict | None:
        if not self._editing_target:
            return None

        entry_type = self._editing_target.get("entry_type")
        if entry_type == "choice":
            choice_index = int(self._editing_target.get("choice_index", -1))
            if 0 <= choice_index < len(choice_targets):
                return dict(choice_targets[choice_index])
            if dialogue_target:
                return dict(dialogue_target)
            return None

        if dialogue_target:
            return dict(dialogue_target)
        return None

    def _apply_edit_target(self, target: dict, move_cursor_end: bool = True):
        entering = self._editing_target is None
        if not entering:
            self.label.end_edit()
        else:
            self._clear_pointer_interaction()
        self._editing_target = dict(target)
        base_text = str(target.get("translation") or "")
        self._is_programmatic_text_change = True
        try:
            self.label.begin_edit((target.get('entry_type', 'dialogue'), target.get('choice_index', -1)), base_text)
        finally:
            self._is_programmatic_text_change = False
        self._set_edit_dirty_state(False, base_text=base_text)
        self.editor_footer.show()
        if self._drag_pos is None and not self._is_resizing:
            self._adjust_height()
        if entering:
            self.activateWindow()
        self.edit_text.setFocus()
        if move_cursor_end:
            self.edit_text.moveCursor(QTextCursor.End)

    def _exit_edit_mode(self):
        self._clear_pointer_interaction()
        self._editing_target = None
        self._set_edit_dirty_state(False, base_text="")
        self._restore_read_caption()
        self.editor_footer.hide()
        self._adjust_height()

    def _restore_read_caption(self):
        self.label.end_edit()
        if self._pending_text is not None:
            self.label.setText(self._pending_text)
            self._pending_text = None

    def _autosave_current_edit_if_needed(self):
        if not self._editing_target or not self._edit_is_dirty:
            return
        payload = self._build_edit_payload()
        if not payload:
            return
        self._set_edit_dirty_state(False, base_text=self.edit_text.toPlainText())
        self.autosave_requested.emit(payload)

    def _restore_read_window(self):
        self.config["overlay_width"] = self._clamp_overlay_width(self.config.get("overlay_width", self.width()))
        self.resize(self.config["overlay_width"], self.height())
        self._adjust_height()

    def _read_chrome_height(self, width):
        footer = self.editor_footer.sizeHint().height() if self._editing_target else 0
        return self.READ_OUTER_MARGIN * 2 + footer

    def _persist_window_geometry(self, include_size: bool = False):
        self.config["overlay_x"] = self.x()
        self.config["overlay_y"] = self.y()
        if include_size:
            self.config["overlay_width"] = self.width()
        self._save_config()

    def _begin_blank_drag(self, event):
        if not self.config.get('overlay_locked'):
            self._handle_editor_footer_event(event)

    def _set_read_drag_cursor(self, cursor):
        """Update the draggable body without coupling it to edge hovering."""
        if cursor == Qt.OpenHandCursor:
            cursor = self._open_hand_cursor
        elif cursor == Qt.ClosedHandCursor:
            cursor = self._closed_hand_cursor
        self.setCursor(cursor)
        self.read_container.setCursor(cursor)
        self.label.viewport().setCursor(cursor)

    def _register_drag_surface(self, widget):
        widget.setCursor(self._open_hand_cursor)
        widget.setMouseTracking(True)
        widget.installEventFilter(self)
        if widget not in self._drag_surfaces:
            self._drag_surfaces.append(widget)

    def _set_drag_surface_cursor(self, cursor):
        if cursor == Qt.OpenHandCursor:
            cursor = self._open_hand_cursor
        elif cursor == Qt.ClosedHandCursor:
            cursor = self._closed_hand_cursor
        for widget in self._drag_surfaces:
            widget.setCursor(cursor)

    def _clear_pointer_interaction(self):
        """End any drag/resize whose release event may have been lost."""
        if self._drag_pos is not None or self._is_resizing:
            self._queue_stacking_update()
        grabber = self._drag_grabber or self
        self._drag_grabber = None
        self._drag_pos = None
        self._is_resizing = False
        self._resize_edges = set()
        self._resize_start_pos = None
        self._resize_start_geometry = None
        self._pending_resize_pos = None
        self._resize_frame_timer.stop()
        self._set_read_drag_cursor(Qt.OpenHandCursor)
        self._set_drag_surface_cursor(Qt.OpenHandCursor)
        if QWidget.mouseGrabber() is grabber:
            grabber.releaseMouse()

    def event(self, event):
        if (event.type() in (QEvent.UngrabMouse, QEvent.WindowDeactivate)
                and (getattr(self, '_drag_pos', None) is not None
                     or getattr(self, '_is_resizing', False))):
            was_resizing = self._is_resizing
            editing = self._editing_target is not None
            if was_resizing:
                self._flush_read_resize()
            self._clear_pointer_interaction()
            if was_resizing:
                self._adjust_height()
            self._persist_window_geometry(include_size=was_resizing or editing)
        return super().event(event)

    def _is_drag_surface_at(self, point):
        if not self.rect().contains(point):
            return False
        child = self.childAt(point)
        if child is self.label.viewport():
            return not self.label.contains_text(self.label.viewport().mapFrom(self, point))
        if child is None:
            return True
        return (child in (self.read_container, self.label)
                or child in self._drag_surfaces
                or child in self._read_resize_handles.values())

    def nativeEvent(self, event_type, message):
        # WA_ShowWithoutActivating covers show(), not the first mouse press.
        # Dragging/resizing does not need keyboard focus: activating here can
        # initialize input services and make the foreground game lose focus
        # before the first movement is processed. Keep delivering the click;
        # buttons, menus and the text editor retain Qt's normal focus handling.
        if (is_left_mouse_activation(event_type, message)
                and self._is_drag_surface_at(self.mapFromGlobal(QCursor.pos()))):
            return True, 3  # MA_NOACTIVATE, without discarding the mouse event.
        return super().nativeEvent(event_type, message)

    def eventFilter(self, watched, event):
        if watched in getattr(self, "_read_resize_handles", {}).values():
            return self._handle_read_resize_event(watched, event)
        if watched is self.read_container and event.type() == QEvent.Wheel:
            return self._scroll_long_text_with_wheel(event)
        if watched in self._drag_surfaces:
            if (event.type() == QEvent.MouseButtonPress
                    and not self._is_drag_surface_at(self.mapFromGlobal(event.globalPos()))):
                return False
            return self._handle_editor_footer_event(event)
        return super().eventFilter(watched, event)

    def _scroll_long_text_with_wheel(self, event) -> bool:
        if not self._long_text_mode or self.text_scrollbar.maximum() <= 0:
            return False

        pixel_delta = event.pixelDelta().y()
        if pixel_delta:
            delta = -pixel_delta
        else:
            angle_delta = event.angleDelta().y()
            if not angle_delta:
                return False
            lines = angle_delta / 120.0
            delta = int(-lines * self.text_scrollbar.singleStep() * 3)

        self.text_scrollbar.setValue(self.text_scrollbar.value() + delta)
        event.accept()
        return True

    def wheelEvent(self, event):
        if self._scroll_long_text_with_wheel(event):
            return
        super().wheelEvent(event)

    def _handle_read_resize_event(self, watched, event):
        if event.type() == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
            name = next(
                key for key, handle in self._read_resize_handles.items() if handle is watched
            )
            self._height_adjust_timer.stop()
            self._resize_edges = set(name.split("_"))
            self._is_resizing = True
            self._resize_start_pos = event.globalPos()
            self._resize_start_geometry = self.geometry()
            self.grabMouse(watched.cursor())
            return True
        if event.type() == QEvent.MouseMove and self._is_resizing:
            if event.buttons() & Qt.LeftButton:
                self._queue_read_resize(event.globalPos())
            else:
                self._finish_read_resize()
            return True
        if event.type() == QEvent.MouseButtonRelease and self._is_resizing:
            self._finish_read_resize()
            return True
        return False

    def _handle_editor_footer_event(self, event, grabber=None):
        if event.type() == QEvent.MouseButtonPress and event.button() == Qt.LeftButton:
            self._height_adjust_timer.stop()
            self._drag_pos = event.globalPos() - self.frameGeometry().topLeft()
            self._set_read_drag_cursor(Qt.ClosedHandCursor)
            self._set_drag_surface_cursor(Qt.ClosedHandCursor)
            # Toolbar drags capture on their handle so the body can keep
            # passing mouse input through to the game.
            self._drag_grabber = grabber or self
            self._drag_grabber.grabMouse(self._closed_hand_cursor)
            return True
        if event.type() == QEvent.MouseMove:
            if self._drag_pos is not None:
                if event.buttons() & Qt.LeftButton:
                    self.move(event.globalPos() - self._drag_pos)
                    self.config["overlay_x"] = self.x()
                    self.config["overlay_y"] = self.y()
                    return True
                self._clear_pointer_interaction()
                self._persist_window_geometry(include_size=self._editing_target is not None)
                return True
            self._set_drag_surface_cursor(Qt.OpenHandCursor)
        if event.type() == QEvent.MouseButtonRelease and event.button() == Qt.LeftButton:
            moved = self._drag_pos is not None
            self._clear_pointer_interaction()
            if moved:
                # Store the displayed editor size, including native layout/DPI
                # adjustments, so the configuration ack cannot snap it back.
                self._persist_window_geometry(include_size=self._editing_target is not None)
            return moved
        return False

    def update_config(self, new_config: dict, *, font_family=None, adjust_height=True):
        self.config = new_config
        self.label.set_reading_font(font_family or self.config.get("font_family", DEFAULT_FONT_FAMILY),
                                    self.config.get("font_size", 22), self.config.get("font_bold", False))
        color = self.config.get("font_color", "auto")
        self.label.set_text_color("#FFFFFF" if color == "auto" else color)
        self._apply_editor_fonts()
        if adjust_height and self._drag_pos is None and not self._is_resizing:
            self._restore_read_window()

    def set_edit_context(self, dialogue_target: dict | None, choice_targets: list[dict]):
        self._edit_context = {
            "dialogue": dict(dialogue_target) if dialogue_target else None,
            "choices": [dict(item) for item in (choice_targets or [])],
        }
        if not self._editing_target:
            return

        next_target = self._resolve_follow_target(
            self._edit_context.get("dialogue"),
            self._edit_context.get("choices", []),
        )
        if self._same_edit_target(self._editing_target, next_target):
            return

        self._autosave_current_edit_if_needed()
        if self._same_edit_target(self._editing_target, next_target):
            return

        if next_target:
            self._apply_edit_target(next_target)
            return

        self._exit_edit_mode()

    @staticmethod
    def _normalize_caption(text):
        text = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
        return re.sub(r"\n(?:[ \t]*\n)+", "\n", text)

    def set_text(self, text: str, *, adjust_height=True):
        text = self._normalize_caption(text)
        if self._editing_target:
            self._pending_text = text
            return
        self._pending_text = None
        self._showing_waiting_text = not text.strip()
        self.text_scrollbar.setValue(0)
        self.label.set_scroll_offset(0)
        self.label.setText(tr("overlay.waiting") if self._showing_waiting_text else text)
        self._height_adjust_timer.stop()
        if adjust_height:
            self._adjust_height()

    def set_screen_text_mode(self, enabled: bool):
        self.label.set_screen_text_mode(enabled)

    def _original_text_for_clipboard(self) -> str:
        dialogue_target = self._edit_context.get("dialogue") or {}
        choice_targets = self._edit_context.get("choices", [])
        original = str(dialogue_target.get("source") or "")
        choices = [str(target.get("source") or "") for target in choice_targets]

        first_is_caption = bool(
            original
            and choices
            and choices[0].strip() == original.strip()
        )
        lines = []
        if first_is_caption:
            lines.append(original)
        elif original:
            speaker = str(dialogue_target.get("speaker") or "")
            if speaker and self.config.get("show_character_name", True):
                original = speaker_prefix(speaker) + original
            lines.append(original)

        choice_start_index = 1 if first_is_caption else 0
        for index in range(choice_start_index, len(choices)):
            lines.append(f"[{index + 1 - choice_start_index}] {choices[index]}")

        return "\n".join(lines)

    def _all_text_for_clipboard(self, translation: str) -> str:
        return '\n\n'.join(part for part in (self._original_text_for_clipboard(), translation) if part)

    def auto_copy_display(self, text: str, translation_ready: bool):
        original = self._original_text_for_clipboard()
        if original != self._auto_copy_original:
            self._auto_copy_original = original
            self._auto_copy_translation = None
            if original and self.config.get("auto_copy_original", False):
                QApplication.clipboard().setText(original)
        if not translation_ready or not original or not text:
            return
        if text != self._auto_copy_translation:
            self._auto_copy_translation = text
            if self.config.get("auto_copy_all", False):
                QApplication.clipboard().setText(self._all_text_for_clipboard(text))
            elif self.config.get("auto_copy_translation", False):
                QApplication.clipboard().setText(text)

    def _set_auto_copy(self, key: str, checked: bool):
        self.config[key] = checked
        self._save_config()

    def start_edit(self, target: dict | None):
        if not target:
            return
        self._apply_edit_target(dict(target))

    def cancel_edit(self):
        if not self._editing_target:
            return
        self._exit_edit_mode()

    def _emit_save(self):
        if not self._editing_target:
            return
        payload = self._build_edit_payload()
        if not payload:
            return
        self._exit_edit_mode()
        self.edit_saved.emit(payload)

    def reset_to_default_position(self):
        self._clear_pointer_interaction()
        primary_screen = QApplication.primaryScreen()
        if primary_screen:
            screen = primary_screen.geometry()
            screen_w = screen.width()
            screen_h = screen.height()
            width = self.config.get("overlay_width", 800)
            x = (screen_w - width) // 2
            y = int(screen_h * 0.70)
        else:
            x, y = 560, 800

        self.move(x, y)
        self._persist_window_geometry()

    def _read_label_width(self, width):
        return max(1, width - 2 * (self.READ_OUTER_MARGIN + self.READ_PANEL_HORIZONTAL_PADDING))

    def _minimum_read_height(self, preferred_effects=False, *, widget_width=None):
        """Keep one complete line without imposing optional shadow space."""
        margins = self._read_layout.contentsMargins()
        return max(self.READ_MIN_HEIGHT, self.label.minimum_text_height(preferred_effects, widget_width=widget_width)
                   + margins.top() + margins.bottom())

    def _adjust_height(self, *, caption_update=False, pending=False, origin=None):
        if self._drag_pos is not None or caption_update and self._is_resizing:
            return
        current_label_height = self.label.height()

        def settle_caption_height(height):
            # A same-page stream can briefly lose lines as it is revised.
            # Complete captions and the first frame of a new page settle now.
            if (caption_update and pending and self.isVisible() and not self._is_resizing
                    and not self._editing_target and height < current_label_height):
                return current_label_height
            return height

        width = self._clamp_overlay_width(self.config.get("overlay_width", self.width()))
        self.config["overlay_width"] = width
        chrome_height = self._read_chrome_height(width)
        padding = self.READ_PANEL_VERTICAL_PADDING
        label_width = self._read_label_width(width)
        # Measure the full glow without temporarily changing a compact viewport.
        _, content_height = self.label._get_text_layout(
            preferred_effects=True, widget_width=label_width, apply_width=False)
        _, screen_height = self._screen_limits()
        # Once this content needs a scrolling viewport, width changes must not
        # unexpectedly switch it back to an auto-height subtitle mid-drag.
        text = self.label.text()
        same_text = text == getattr(self, "_panel_text", None)
        long_text = (same_text and self._long_text_mode) or (
            content_height > int(screen_height * self.LONG_TEXT_THRESHOLD_RATIO)
        )
        self._panel_text = text
        manual_height = int(self.config.get("overlay_read_height", 0) or 0)
        legacy_height = int(self.config.get("overlay_long_height", 0) or 0)
        panel_height = manual_height or (legacy_height if long_text else 0)
        auto_height = self.config.get('overlay_auto_height', False)
        minimum = self._minimum_read_height(widget_width=label_width) if auto_height or panel_height else 0
        if auto_height:
            cap = max(minimum, manual_height or legacy_height or
                      (int(screen_height * self.AUTO_HEIGHT_RATIO) - chrome_height))
            preview = self._is_resizing and 'bottom' in self._resize_edges
            panel_height = cap if preview else min(cap, max(minimum, content_height + padding * 2))
            long_text = False
        elif long_text and not panel_height:
            panel_height = int(screen_height * self.LONG_TEXT_HEIGHT_RATIO)

        if panel_height:
            if not manual_height and not auto_height:
                minimum = max(self._minimum_read_height(preferred_effects=not legacy_height, widget_width=label_width),
                              self.LONG_TEXT_MIN_HEIGHT)
            panel_height = max(minimum, min(panel_height, screen_height - 24))
            visible_height = settle_caption_height(panel_height - padding * 2)
            if auto_height:
                visible_height = min(visible_height, cap - padding * 2)
        else:
            visible_height = settle_caption_height(content_height)

        # Only apply the final document width. A height-only drag reuses
        # both cached measurements, even while the scrollbar is present.
        self.label.fit_vertical_effects(visible_height if panel_height else None, widget_width=label_width)
        _, content_height = self.label._get_text_layout(widget_width=label_width, apply_width=False)
        scrolling = bool(panel_height and content_height > visible_height)
        if scrolling:
            label_width = max(1, label_width - self.text_scrollbar.width())
            visible_height = max(visible_height, self.label.minimum_text_height(widget_width=label_width))
            self.label.fit_vertical_effects(visible_height, widget_width=label_width)
        self._long_text_mode = long_text or scrolling
        if scrolling == self.text_scrollbar.isHidden():
            self.text_scrollbar.setVisible(scrolling)
        if self.label.height() != visible_height or self.label.minimumHeight() != visible_height:
            self.label.setFixedHeight(visible_height)
        height = visible_height + padding * 2 + chrome_height
        resized = self.isVisible() and (self.width() != width or self.height() != height)
        if origin is not None and origin != (self.x(), self.y()):
            self.setGeometry(*origin, width, height)
        elif self.width() != width or self.height() != height:
            self.resize(width, height)
        if self.label.width() != label_width:
            self.label.resize(label_width, visible_height)
        _, content_height = self.label._get_text_layout(widget_width=label_width)
        self.text_scrollbar.setPageStep(visible_height)
        self.text_scrollbar.setRange(0, max(0, content_height - visible_height) if scrolling else 0)
        self.text_scrollbar.setSingleStep(max(20, self.label.fontMetrics().height()))
        if not scrolling:
            self.label.set_scroll_offset(0)
        if not resized:
            self._position_read_resize_handles()

    def _resize_edges_at(self, pos) -> set[str]:
        # The widgets supply both the resize cursor and the click target.
        # Do not extend resizing into the body's open-hand drag area.
        for name, handle in self._read_resize_handles.items():
            if handle.isVisible() and handle.geometry().contains(pos):
                return set(name.split("_"))
        return set()

    @staticmethod
    def _cursor_for_edges(edges: set[str]):
        if "right" in edges and "bottom" in edges:
            return Qt.SizeFDiagCursor
        if "left" in edges and "bottom" in edges:
            return Qt.SizeBDiagCursor
        if "left" in edges or "right" in edges:
            return Qt.SizeHorCursor
        if "top" in edges or "bottom" in edges:
            return Qt.SizeVerCursor
        return Qt.OpenHandCursor

    def _resize_read_window(self, global_pos):
        start = self._resize_start_geometry
        if start is None:
            return
        delta = global_pos - self._resize_start_pos
        left = start.left()
        top = start.top()
        right = start.right() + 1
        bottom = start.bottom() + 1

        if "left" in self._resize_edges:
            left += delta.x()
        if "right" in self._resize_edges:
            right += delta.x()
        if "bottom" in self._resize_edges:
            bottom += delta.y()

        min_width = self.READ_MIN_WIDTH
        if right - left < min_width:
            if "left" in self._resize_edges:
                left = right - min_width
            else:
                right = left + min_width

        width = self._clamp_overlay_width(right - left)
        if "left" in self._resize_edges:
            left = right - width
        height = bottom - top
        previous_height = self.config.get("overlay_read_height", 0)
        self.config["overlay_width"] = width
        if "bottom" in self._resize_edges:
            label_width = self._read_label_width(width)
            self.config["overlay_read_height"] = max(
                self._minimum_read_height(widget_width=label_width), height - self._read_chrome_height(width))
        if ((left, top, width) == (self.x(), self.y(), self.width())
                and self.config.get("overlay_read_height", 0) == previous_height):
            return
        self._adjust_height(origin=(left, top))

    def _queue_read_resize(self, global_pos):
        self._pending_resize_pos = global_pos
        if not self._resize_frame_timer.isActive():
            self._resize_frame_timer.start()

    def _flush_read_resize(self):
        position, self._pending_resize_pos = self._pending_resize_pos, None
        if position is not None:
            self._resize_read_window(position)

    def _finish_read_resize(self):
        pending = self._pending_resize_pos is not None
        preview = 'bottom' in self._resize_edges and self.config.get('overlay_auto_height')
        self._flush_read_resize()
        self._clear_pointer_interaction()
        if preview or not pending:
            self._adjust_height()
        self._persist_window_geometry(include_size=True)

    def set_font_size(self, size: int):
        self.config["font_size"] = size
        self.label.set_font_size(size)
        self._apply_editor_fonts()
        self._adjust_height()
        self._save_config()

    def set_font_family(self, family: str):
        self.config["font_family"] = family
        self.label.set_font_family(family)
        self._apply_editor_fonts()
        self._adjust_height()
        self._save_config()

    def set_font_bold(self, bold: bool):
        self.config["font_bold"] = bold
        self.label.set_font_bold(bold)
        self._apply_editor_fonts()
        self._adjust_height()
        self._save_config()

    def set_text_color(self, color_str: str):
        self.config["font_color"] = color_str
        self.label.set_text_color(color_str)
        self._save_config()

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._height_adjust_timer.stop()
            self._resize_edges = self._resize_edges_at(event.pos())
            if self._resize_edges:
                self._is_resizing = True
                self._resize_start_pos = event.globalPos()
                self._resize_start_geometry = self.geometry()
                self.setCursor(self._cursor_for_edges(self._resize_edges))
            else:
                self._drag_pos = event.globalPos() - self.frameGeometry().topLeft()
                self._set_read_drag_cursor(Qt.ClosedHandCursor)
            self.grabMouse()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event):
        # Text double-clicks select words; blank space remains draggable.
        self.mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if (self._drag_pos is not None or self._is_resizing) and not event.buttons() & Qt.LeftButton:
            if self._is_resizing:
                self._finish_read_resize()
            else:
                self._clear_pointer_interaction()
                self._persist_window_geometry(include_size=False)
            event.accept()
            return
        if self._is_resizing:
            self._queue_read_resize(event.globalPos())
        elif self._drag_pos is not None:
            self.move(event.globalPos() - self._drag_pos)
            self.config["overlay_x"] = self.x()
            self.config["overlay_y"] = self.y()
        else:
            # Resize handles and the outer window use resize cursors. The
            # read_container keeps its own OpenHandCursor, so entering the body
            # immediately restores the drag affordance without a click.
            self.setCursor(self._cursor_for_edges(self._resize_edges_at(event.pos())))
        event.accept()

    def mouseReleaseEvent(self, event):
        if self._is_resizing:
            self._finish_read_resize()
        else:
            changed = self._drag_pos is not None
            self._clear_pointer_interaction()
            if changed:
                self._persist_window_geometry(include_size=False)
        event.accept()

    def _show_context_menu(self, pos):
        raise NotImplementedError

    def _exec_context_menu(self, menu: QMenu, pos):
        menu.exec_(self.mapToGlobal(pos))

    def _toggle_show_name(self, checked: bool):
        self.config["show_character_name"] = checked
        self._save_config()

