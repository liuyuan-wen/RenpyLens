"""Modern overlay presentation; business requests remain in the worker bridge."""
from copy import deepcopy
from PyQt5.QtCore import Qt, QEvent, QTimer, QPoint, pyqtSignal
from PyQt5.QtGui import QFont, QCursor
from PyQt5.QtWidgets import (QApplication, QFrame, QHBoxLayout, QVBoxLayout, QLabel,
    QToolButton, QMenu, QToolTip, QCheckBox,
    QFormLayout, QGridLayout, QLayout, QWidget, QWidgetAction, QSizePolicy, QPushButton, QTextEdit, QDialog, QScrollArea)
from overlay_window import OverlayWindow, target_key
from overlay_style import palette, stylesheet, icon, rgba, ToolbarPanel, PopupPanel, prepare_popup, style_popup, tool_button, toolbar_layout, ToolbarAutoHide, ToolbarVisibilityMenu, PopupToggleCheckBox
from overlay_controls import PopupComboBox, PopupColorPicker, PopupFontComboBox, PopupSlider, popup_heading
from config import DEFAULT_CONFIG
from font_settings import recent_fonts
from overlay_actions import TOOLBAR_ACTIONS
from i18n import tr
from shortcuts import resolve_shortcuts
import sys


def original_display(context, names):
    source = str(context.get('what') or '')
    choices = context.get('choices') or []
    caption = bool(source and choices and source.strip() == str(choices[0]).strip())
    speaker = str(context.get('who') or '')
    lines = [f'【{speaker}】{source}' if names and speaker and not caption else source] if source else []
    start = 1 if caption else 0
    lines.extend(f'[{i + 1 - start}] {text}' for i, text in enumerate(choices) if i >= start)
    return '\n'.join(lines)


class PopupCommandRow(QFrame):
    """Full-width popup command with a trailing icon."""

    clicked = pyqtSignal()

    def __init__(self, title, icon_name, colors, parent=None):
        super().__init__(parent)
        self.setObjectName('popupCommandRow')
        self.setAccessibleName(title)
        self.setCursor(Qt.PointingHandCursor)
        self.setFocusPolicy(Qt.NoFocus)
        self.setAttribute(Qt.WA_StyledBackground)
        self.setMinimumWidth(200)
        self.setFixedHeight(32)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(12, 0, 4, 0)
        layout.setSpacing(8)
        label = QLabel(title, self)
        label.setAttribute(Qt.WA_TransparentForMouseEvents)
        symbol = QLabel(self)
        symbol.setObjectName('popupCommandIcon')
        symbol.setAttribute(Qt.WA_TransparentForMouseEvents)
        symbol.setPixmap(icon(icon_name, colors['muted']).pixmap(18, 18))
        layout.addWidget(label)
        layout.addStretch(1)
        layout.addWidget(symbol)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton and self.rect().contains(event.pos()):
            self.clicked.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)


class OverlayToolbar(ToolbarPanel):
    def showEvent(self, event):
        super().showEvent(event)
        from native_window import configure_overlay_behavior, configure_pointer_tracking
        configure_overlay_behavior(self)
        configure_pointer_tracking(self)

    def nativeEvent(self, event_type, message):
        from native_window import is_left_mouse_activation
        if is_left_mouse_activation(event_type, message):
            return True, 3  # Keep the foreground game active when using tools.
        return super().nativeEvent(event_type, message)


class TranslationOverlay(OverlayWindow):
    interaction_changed = pyqtSignal(dict)
    config_patch_requested = pyqtSignal(dict)
    ocr_requested = pyqtSignal(dict)
    window_pick_requested = pyqtSignal(bool)
    presentation_requested = pyqtSignal(str)
    game_translation_requested = pyqtSignal(bool)
    HEADER_HEIGHT = 40

    def __init__(self, config):
        self._chrome_ready = False
        self.ocr_state = {}
        self.passthrough = bool(config.get('overlay_passthrough', False))
        self._menu_open = False
        self._text_panel_visible = True
        self._text_panel_override = None
        self._rate_limited = False
        self._toolbar_collapsed = False
        self._presentation = {'mode':'overlay', 'available':False, 'switching':False}
        self._game_translation = {'available':False, 'paused':False}
        self._game_translation_pending = False
        self._capabilities = {'fonts.adaptation':False,'presentation.embedded':False,'ocr':True}
        self._after_edit_exit = None
        self._popup_panel = None
        self._original = ''
        self._status = False
        self._partial = False
        self._drafts = {}
        self._failed = set()
        self._manual_save = None
        self._edit_exit_dialog = None
        self._display_context = {}
        self._display_runs = []
        self._last_display_payload = None
        self._window_pick_state = None
        self._window_pick_message = False
        self._config_snapshot = deepcopy(config)
        self._pending_config = {}
        super().__init__(deepcopy(config))
        self.setObjectName('translationOverlay')
        # The foreground game normally keeps focus. Qt otherwise suppresses
        # tooltip wakeups for buttons in this inactive top-level window.
        self.setAttribute(Qt.WA_AlwaysShowToolTips)
        self.toolbar_anchor = QWidget(self)
        self.toolbar_anchor.setFixedHeight(36)
        self.toolbar = OverlayToolbar(self, Qt.Tool | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.WindowDoesNotAcceptFocus)
        self.toolbar.setAttribute(Qt.WA_TranslucentBackground)
        self.toolbar.setAttribute(Qt.WA_ShowWithoutActivating)
        self.toolbar.setAttribute(Qt.WA_AlwaysShowToolTips)
        self.toolbar.setObjectName('overlayToolbar')
        self.toolbar.setFixedHeight(36)
        policy = self.toolbar.sizePolicy()
        policy.setRetainSizeWhenHidden(True)
        self.toolbar.setSizePolicy(policy)
        row = toolbar_layout(self.toolbar)
        self.tool_strip = QWidget(self.toolbar)
        self.tool_strip.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self._tool_grid = QGridLayout(self.tool_strip)
        self._tool_grid.setContentsMargins(0, 0, 0, 0)
        self._tool_grid.setSpacing(2)
        self._tool_grid.setSizeConstraint(QLayout.SetNoConstraint)
        self._tool_grid.setAlignment(Qt.AlignTop | Qt.AlignLeft)
        self._toolbar_layout_key = None
        row.addWidget(self.tool_strip, 1, Qt.AlignTop)
        self.tools = {}
        self._tool_slots = {}
        callbacks = {'retranslate': self.retranslate_requested.emit,
                     'translation_toggle': self.toggle_game_translation,
                     'ocr': lambda: self.ocr_requested.emit({'automatic':True}),
                     'edit_dialogue': self.edit_menu, 'copy': self.copy_menu,
                     'show_workbench': self.show_workbench_requested.emit,
                     'show_home': self.show_home_requested.emit,
                     'select_game_window': self.select_game_window,
                     'embedded': self.toggle_presentation,
                     'hide_text': lambda: self.set_text_panel_visible(not self._text_panel_visible),
                     'appearance': self.show_settings,
                     'passthrough': lambda: self.set_passthrough(not self.passthrough),
                     'hide': self.hide, 'more': self.more_menu}
        for key, glyph, field in (*TOOLBAR_ACTIONS, ('more', 'Ellipsis', None)):
            # Qt ignores a disabled widget's cursor. An enabled, non-draggable
            # parent keeps its hit area an arrow instead of inheriting the grip.
            slot = QWidget(self.tool_strip)
            slot.setFixedSize(32, 32)
            slot.setCursor(Qt.ArrowCursor)
            slot.setAttribute(Qt.WA_NoMousePropagation)
            self._tool_slots[key] = slot
            button = tool_button(slot, glyph)
            if field:
                button.setCheckable(True)
                button.clicked.connect(lambda checked, name=field: self.set_option(name, checked))
            elif key != 'drag':
                button.clicked.connect(lambda checked=False, cb=callbacks[key]: (QToolTip.hideText(), cb()))
            button.installEventFilter(self)
            self.tools[key] = button
        self.tools['drag'].setObjectName('overlayDragHandle')
        self._register_drag_surface(self.tools['drag'])
        self.tools['passthrough'].setCheckable(True)
        self.tools['edit_dialogue'].setCheckable(True)
        self.tools['select_game_window'].setCheckable(True)
        self.tools['embedded'].setCheckable(True)
        self.tools['translation_toggle'].setCheckable(True)
        self.tools['hide_text'].setCheckable(True)
        self.toolbar.setCursor(Qt.ArrowCursor)
        self.tool_strip.setCursor(Qt.ArrowCursor)
        self.toolbar.setMouseTracking(True)
        self.tool_strip.setMouseTracking(True)
        # Window sizing is clamped by OverlayWindow. Let it shrink before the
        # fixed-width toolbar reflows, rather than inheriting its old minimum.
        self.layout().setSizeConstraint(QLayout.SetNoConstraint)
        self.layout().insertWidget(0, self.toolbar_anchor)
        self.toolbar.installEventFilter(self)
        self.tool_strip.installEventFilter(self)
        self._toolbar_visibility = ToolbarAutoHide(self, self.toolbar,
            enabled=lambda: self._chrome_ready and self.isVisible(),
            hovered=lambda: self._toolbar_hovered(),
            keep_visible=lambda: bool(self.config.get('overlay_toolbar_pinned') or self._menu_open
                or self._editing_target or self._drag_pos is not None or self._is_resizing),
            reveal=self._expand_toolbar, hide=self._collapse_toolbar,
            revealed=lambda: self.toolbar.isVisible() and not self._toolbar_collapsed)
        self._hide_timer = self._toolbar_visibility.hide_timer
        # Body, toolbar and popups are separate native windows. Poll while the
        # overlay is visible so a missed enter/leave cannot strand the toolbar.
        self._toolbar_hover_timer = self._toolbar_visibility.hover_timer
        self._toolbar_hover_timer.timeout.connect(self._update_read_border)
        self._config_timer = QTimer(self)
        self._config_timer.setSingleShot(True)
        self._config_timer.setInterval(300)
        self._config_timer.timeout.connect(self.flush_config)
        self.label.pointer_moved.connect(self._update_toolbar_hover)
        self.label.viewport().installEventFilter(self)
        self.label.document().documentLayout().documentSizeChanged.connect(
            lambda size: self._height_adjust_timer.start(0) if self._editing_target else None)
        self.editor_footer.layout().setContentsMargins(0, 2, 24, 0)
        self.editor_footer.layout().setSpacing(8)
        # Disabled buttons retain an arrow without turning their area into a
        # drag surface, just like the enabled slots around toolbar buttons.
        for button in (self.btn_cancel_edit, self.btn_save_edit):
            slot = QWidget(self.editor_footer)
            slot.setCursor(Qt.ArrowCursor)
            slot.setAttribute(Qt.WA_NoMousePropagation)
            row = QHBoxLayout(slot)
            row.setContentsMargins(0, 0, 0, 0)
            self.editor_footer.layout().replaceWidget(button, slot)
            row.addWidget(button)
        self.recovery_container = QWidget(self)
        recovery_layout = QVBoxLayout(self.recovery_container)
        recovery_layout.setContentsMargins(0, 0, 0, 0)
        recovery_layout.setSpacing(self.layout().spacing())
        self.notice = QLabel(self.recovery_container)
        self.notice.setObjectName('error')
        self.notice.setWordWrap(True)
        self.notice.setTextFormat(Qt.PlainText)
        self._register_drag_surface(self.notice)
        self.retry = QPushButton(tr('overlay.retry_save'), self.recovery_container)
        self.retry.setCursor(Qt.PointingHandCursor)
        self.retry.clicked.connect(self.retry_saves)
        self.review = QPushButton(tr('overlay.review_drafts'), self.recovery_container)
        self.review.setCursor(Qt.PointingHandCursor)
        self.review.clicked.connect(self.review_drafts)
        recovery_layout.addWidget(self.notice)
        recovery = QHBoxLayout()
        recovery.setSpacing(8)
        recovery.addStretch()
        recovery.addWidget(self.retry)
        recovery.addWidget(self.review)
        recovery_layout.addLayout(recovery)
        self.layout().addWidget(self.recovery_container)
        self.retry.setFixedHeight(32)
        self.review.setFixedHeight(32)
        self.notice.hide(); self.retry.hide(); self.review.hide()
        for widget in (self.notice, self.retry, self.review):
            widget.installEventFilter(self)
        self._chrome_ready = True
        self.apply_theme()
        self.retranslate_ui()
        self._adjust_height()
        self._hide_toolbar()

    def apply_theme(self):
        theme = self.config.get('overlay_theme', 'app')
        if theme == 'app':
            theme = self.config.get('ui_theme', 'dark')
            if theme == 'system':
                from desktop_theme import system_theme
                theme = system_theme()
        self.colors = palette(theme)
        self._resolved_theme = theme
        self.setStyleSheet(stylesheet(self.colors))
        self._sync_panel_styles()
        self._sync_toolbar_appearance()
        self.text_scrollbar.setStyleSheet('')
        self.text_scrollbar.setFixedWidth(10)
        self.label.set_font_bold(self.config.get('font_bold', False))
        color = self.config.get('font_color', 'auto')
        self.label.set_text_color(self.colors['foreground'] if color == 'auto' else color)
        self.label.set_label_color(self.colors['muted'])
        contrast_color = '#000000' if theme == 'dark' else '#ffffff'
        shadow_color = self.config.get('overlay_shadow_color', 'auto')
        self.label.set_effects(int(self.config.get('overlay_outline', 1)),
                              contrast_color, int(self.config.get('overlay_shadow', DEFAULT_CONFIG['overlay_shadow'])),
                              contrast_color if shadow_color == 'auto' else shadow_color)
        self.setWindowOpacity(float(self.config.get('overlay_opacity', 1)))
        for button in self.tools.values():
            button.setIcon(icon(button.property('glyph'), self.colors['foreground'], self.colors['muted']))
        self._sync_tools()

    def _sync_tools(self):
        if not self._chrome_ready:
            return
        for key, _, field in TOOLBAR_ACTIONS:
            if field:
                self.tools[key].setChecked(bool(self.config.get(field)))
        self.tools['drag'].setEnabled(not self.config.get('overlay_locked', False))
        self.tools['passthrough'].setChecked(self.passthrough)
        visibility = self.tools['hide_text']
        visibility.setChecked(not self._text_panel_visible)
        glyph = 'CaptionsOff' if self._text_panel_visible else 'Captions'
        visibility.setProperty('glyph', glyph)
        visibility.setIcon(icon(glyph, self.colors['foreground'], self.colors['muted']))
        label = tr('overlay.hide_text' if self._text_panel_visible else 'overlay.show_text')
        visibility.setToolTip(label)
        visibility.setAccessibleName(label)
        self.tools['embedded'].setChecked(self._presentation['mode'] == 'embedded')
        self.tools['embedded'].setEnabled(bool(self._presentation['available'])
            and not self._presentation['switching'] and not self.ocr_state.get('owns_pane'))
        self.tools['passthrough'].setEnabled(not bool(self._editing_target))
        toggle = self.tools['translation_toggle']
        paused = self._game_translation['paused']
        toggle.setChecked(paused)
        toggle.setEnabled(self._game_translation['available'] and not self._game_translation_pending)
        glyph = 'Play' if paused else 'Pause'
        if toggle.property('glyph') != glyph:
            toggle.setProperty('glyph', glyph)
            toggle.setIcon(icon(glyph, self.colors['foreground'], self.colors['muted']))
        label = tr('overlay.translation_start' if paused else 'overlay.translation_pause')
        toggle.setToolTip(label)
        toggle.setAccessibleName(label)
        can_retranslate = ('retranslate' in self.ocr_state.get('actions',['retranslate']) if self.ocr_state.get('active')
                           else not paused and self._display_context.get('can_retranslate', bool(self._edit_context.get('dialogue'))))
        self.tools['retranslate'].setEnabled(can_retranslate and not self._status and not self._partial)
        self.tools['edit_dialogue'].setChecked(bool(self._editing_target))
        self.tools['edit_dialogue'].setEnabled(self._manual_save is None and bool(
            self._editing_target or ((self._edit_context.get('dialogue') or self._edit_context.get('choices')) and not self._status and not self._partial))
            and self._window_pick_state is None)
        picker = self.tools['select_game_window']
        picker.setChecked(self._window_pick_state in ('picking', 'cancelling'))
        picker.setEnabled(not self._editing_target and self._window_pick_state not in ('cancelling', 'attaching'))
        picker.setToolTip(tr('main.cancel_window_pick') if self._window_pick_state == 'picking'
                          else tr('main.select_game_window_tip'))
        self._layout_toolbar()

    def toggle_game_translation(self):
        self._game_translation_pending = True
        self._sync_tools()
        self.game_translation_requested.emit(not self._game_translation['paused'])

    def set_game_translation_state(self, state):
        if state is not None:
            self._game_translation = state
        self._game_translation_pending = False
        self._sync_tools()

    def _layout_toolbar(self):
        hidden = self.config.get('overlay_hidden_tools', [])
        visible = (['drag'] if self._toolbar_collapsed and not self._text_panel_visible else
                   [key for key in self.tools if key not in hidden or (key == 'drag' and not self._text_panel_visible)])
        if not self._capabilities['presentation.embedded']:
            visible = [key for key in visible if key != 'embedded']
        if not self._capabilities['ocr']:
            visible = [key for key in visible if key != 'ocr']
        # Fit the background to the selected actions, wrapping only when the
        # window is narrower. Reflow only at row boundaries/selection changes.
        margins = self.toolbar.layout().contentsMargins()
        outer = self.layout().contentsMargins()
        reading_width = self.width() if self._text_panel_visible else self.config.get('overlay_width', 800)
        available = reading_width - outer.left() - outer.right() - margins.left() - margins.right()
        columns = max(1, min(len(visible), (available + 2) // 34))
        layout_key = (tuple(visible), columns)
        if layout_key == self._toolbar_layout_key:
            return
        self._toolbar_layout_key = layout_key
        while self._tool_grid.count():
            self._tool_grid.takeAt(0)
        for key, button in self.tools.items():
            button.setVisible(key in visible)
            self._tool_slots[key].setVisible(key in visible)
        rows = (len(visible) + columns - 1) // columns
        for index, key in enumerate(visible):
            row, column = divmod(index, columns)
            self._tool_grid.addWidget(self._tool_slots[key], row, column)
        self.tool_strip.setFixedSize(columns * 34 - 2, rows * 34 - 2)
        self.toolbar.setFixedWidth(columns * 34 - 2 + margins.left() + margins.right())
        height = self.tool_strip.height() + margins.top() + margins.bottom()
        if height != self.toolbar.height():
            self.toolbar.setFixedHeight(height)
            self.toolbar_anchor.setFixedHeight(height)
            self.HEADER_HEIGHT = height + self.layout().spacing()
            self._height_adjust_timer.start(0)
        if not self._text_panel_visible:
            self.resize(self.toolbar.width() + outer.left() + outer.right(),
                        self.toolbar.height() + outer.top() + outer.bottom())

    def set_text_panel_visible(self, visible, *, automatic=False):
        visible = bool(visible)
        if not automatic:
            self._text_panel_override = visible
        if not visible and self._editing_target:
            self._after_edit_exit = lambda: self.set_text_panel_visible(False, automatic=automatic)
            self._request_exit_edit()
            return
        if visible == self._text_panel_visible:
            return
        self._clear_pointer_interaction()
        self._text_panel_visible = visible
        self._toolbar_layout_key = None
        self.read_container.setVisible(visible)
        self.recovery_container.setVisible(visible)
        self._sync_input_passthrough()
        self._sync_tools()
        self._adjust_height()
        self._expand_toolbar()
        self._update_toolbar_hover()

    def set_presentation_state(self, state):
        previous = self._presentation
        self._presentation = deepcopy(state)
        changed_mode = state.get('game_id') != previous.get('game_id') or state['mode'] != previous['mode']
        if changed_mode:
            self._text_panel_override = None
        if not self._rate_limited and (changed_mode or (self._text_panel_override is None and
                bool(state.get('overlay_fallback')) != bool(previous.get('overlay_fallback')))):
            self._restore_text_panel_visibility()
        self._sync_tools()

    def _restore_text_panel_visibility(self):
        visible = self._text_panel_override
        if visible is None:
            visible = self._presentation['mode'] != 'embedded' or self._presentation.get('overlay_fallback', False)
        self.set_text_panel_visible(visible, automatic=True)

    def toggle_presentation(self):
        self.tools['embedded'].setChecked(self._presentation['mode'] == 'embedded')
        if self._editing_target:
            self._after_edit_exit = self.toggle_presentation
            self._request_exit_edit()
            return
        if self._presentation['available'] and not self._presentation['switching']:
            self.presentation_requested.emit('overlay' if self._presentation['mode'] == 'embedded' else 'embedded')

    def _set_toolbar_collapsed(self, collapsed):
        if self._toolbar_collapsed != collapsed:
            self._toolbar_collapsed = collapsed
            self._sync_toolbar_appearance()
        self._layout_toolbar()

    def _expand_toolbar(self):
        self._set_toolbar_collapsed(False)
        self.toolbar.show()
        self.toolbar.raise_()

    def _collapse_toolbar(self):
        if self._text_panel_visible:
            self.toolbar.hide()
        else:
            self._set_toolbar_collapsed(True)
            self.toolbar.show()

    def set_tool_visible(self, key, visible):
        hidden = set(self.config.get('overlay_hidden_tools', []))
        if visible:
            hidden.discard(key)
        else:
            hidden.add(key)
        self.set_option('overlay_hidden_tools', [name for name, _, _ in TOOLBAR_ACTIONS if name in hidden])

    def retranslate_ui(self, *_):
        super().retranslate_ui()
        if self._chrome_ready:
            self.label.set_comparison_labels(tr('overlay.original_label'), tr('overlay.translation_label'))
            self.edit_text.setAccessibleName(tr('workbench.translation'))
            for key, button in self.tools.items():
                label = tr('overlay.' + key)
                if key == 'translation_toggle':
                    label = tr('overlay.translation_start' if self._game_translation['paused'] else 'overlay.translation_pause')
                if key == 'hide_text' and not self._text_panel_visible:
                    label = tr('overlay.show_text')
                action = {'retranslate': 'overlay_retranslate', 'hide': 'toggle_overlay',
                          'ocr': 'ocr_capture',
                          'passthrough': 'toggle_overlay_passthrough'}.get(key)
                button.setToolTip(self.shortcut_title(action, label))
                button.setAccessibleName(label)
            self.retry.setText(tr('overlay.retry_save'))
            self.review.setText(tr('overlay.review_drafts'))

    def shortcut_title(self, action, label):
        chord = resolve_shortcuts(self.config).get(action, '')
        if sys.platform == 'darwin':
            chord = chord.replace('Meta+', '⌃').replace('Ctrl+', '⌘').replace('Alt+', '⌥').replace('Shift+', '⇧')
        return f'{label} ({chord})' if chord else label

    def changeEvent(self, event):
        super().changeEvent(event)
        if self._chrome_ready and event.type() == QEvent.ApplicationPaletteChange and self.config.get('overlay_theme') == 'app' and self.config.get('ui_theme') == 'system':
            from desktop_theme import system_theme
            if system_theme() != self._resolved_theme:
                self.apply_theme()
                self._adjust_height()

    def _save_config(self):
        # Only the core writes configuration. This also merges continuous drags.
        if self._chrome_ready:
            self._pending_config.update({key: deepcopy(value) for key, value in self.config.items()
                                         if value != self._config_snapshot.get(key)})
            self._config_snapshot = deepcopy(self.config)
            self._config_timer.start()

    def flush_config(self):
        if self._pending_config:
            self._config_timer.stop()
            patch = self._pending_config
            self._pending_config = {}
            self.config_patch_requested.emit(patch)
            self.config_updated.emit(deepcopy(self.config))

    def set_option(self, key, value):
        if key == 'overlay_auto_height' and not value and self.config.get(key):
            footer = self.editor_footer.sizeHint().height() if self._editing_target else 0
            self.config['overlay_read_height'] = self.read_container.height() - footer
        if key == 'font_family':
            self.config['overlay_recent_fonts'] = recent_fonts(value, self.config['font_family'],
                self.config.get('overlay_recent_fonts', []))
        self.config[key] = value
        self._save_config()
        self.update_config(self.config)

    def select_font(self, family):
        if family is None and not self._capabilities['fonts.adaptation']: return
        adaptation = {**self.config['font_adaptation'], 'enabled': family is None}
        if family is None:
            self.set_option('font_adaptation', adaptation)
        else:
            self.config['font_adaptation'] = adaptation
            self.set_option('font_family', family)

    def update_config(self, config):
        geometry = {key: value for key, value in self.config.items()
                    if key in ('overlay_x', 'overlay_y', 'overlay_width', 'overlay_long_height',
                               'overlay_read_height')}
        interacting = self._drag_pos is not None or self._is_resizing
        self.config = {**deepcopy(config), **deepcopy(self._pending_config)}
        self._config_snapshot = deepcopy(self.config)
        if interacting:
            self.config.update(geometry)
        super().update_config(self.config)
        if self.label.fonts is not None:
            self.label.configure_fonts(self.label.fonts, self.config)
        if self._chrome_ready:
            self._apply_passthrough(self.config.get('overlay_passthrough', False) and self._editing_target is None)
            self.apply_theme()
            self.retranslate_ui()
            if self._popup_panel is not None:
                fonts = self._popup_panel.findChild(PopupFontComboBox, 'font_family')
                if fonts is not None:
                    self._sync_font_choice(fonts)
            self._sync_original()
            self._sync_translation()
            if not interacting:
                self._adjust_height()
            if self.isVisible() and self.config.get('overlay_toolbar_pinned'):
                self.toolbar.show()
            if self.config.get('overlay_locked') and (self._drag_pos is not None or self._is_resizing):
                self._clear_pointer_interaction()

    def display(self, payload):
        page=payload.get('visible_page')
        previous=getattr(self,'_visible_page',None)
        last=self._last_display_payload
        if page:
            if previous and page[:2]==previous[:2] and page[2:]<previous[2:]:
                return
            self._visible_page=page
        self._last_display_payload = deepcopy(payload)
        if self._window_pick_state in ('picking', 'cancelling'):
            return
        if (page and previous and page[:3]==previous[:3] and last and not self._window_pick_message
                and all(payload.get(key)==last.get(key) for key in ('text','runs','screen_text','is_status','is_partial','rate_limited'))
                and all((payload.get('context') or {}).get(key)==(last.get('context') or {}).get(key)
                        for key in ('who','what','choices','italic','original_runs','typography','game_id','can_retranslate'))):
            self._display_context=payload.get('context') or {}
            self._update_display_actions(payload)
            return
        self._window_pick_message = False
        self._display_payload(payload)

    def _display_payload(self, payload):
        was_limited = self._rate_limited
        self._rate_limited = bool(payload.get('rate_limited'))
        reveal = self._rate_limited and not was_limited
        if reveal:
            self.set_text_panel_visible(True, automatic=True)
        elif was_limited and not self._rate_limited:
            self._restore_text_panel_visibility()
        self._status = bool(payload.get('is_status'))
        self._partial = bool(payload.get('is_partial'))
        caption_update = not self._status and (self._partial or bool(payload['text']))
        self.label.set_caption_layout(caption_update)
        self._display_context = payload.get('context') or {}
        self._original = original_display(self._display_context, self.config.get('show_character_name', False))
        self._sync_original()
        self.set_screen_text_mode(payload.get('screen_text', False))
        self._display_runs = deepcopy(payload.get('runs', []))
        if self._display_runs and not self._editing_target:
            self._showing_waiting_text = False
            self._sync_translation()
        else:
            self.set_text(payload['text'], adjust_height=False)
        self._adjust_height(caption_update=caption_update)
        self._update_display_actions(payload)
        if reveal:
            super().reset_to_default_position()
            self.show()

    def _update_display_actions(self, payload):
        if not (self._partial and self._editing_target):
            self.set_edit_context(payload.get('dialogue'), payload.get('choices', []))
        self.auto_copy_display(payload['text'], not self._status and not self._partial)

    def select_game_window(self):
        if self._window_pick_state == 'picking':
            self._window_pick_state = 'cancelling'
            self._sync_tools()
            self.window_pick_requested.emit(False)
        elif self._window_pick_state is None and not self._editing_target:
            self._window_pick_state = 'picking'
            self._window_pick_message = True
            self._display_payload({'text': str(tr('main.select_game_window_pending')), 'is_status': True})
            self._sync_tools()
            self.flush_config()
            self.window_pick_requested.emit(True)

    def window_pick_completed(self, result):
        cancelled = self._window_pick_state == 'cancelling'
        error = result if isinstance(result, Exception) else None
        pid = 0 if error or cancelled else result['pid']
        self._window_pick_state = 'attaching' if pid else None
        if error:
            payload = {'text': str(error), 'is_status': True}
        elif pid:
            payload = {'text': str(tr('main.attaching_game')), 'is_status': True}
        else:
            payload = self._last_display_payload or {'text': str(tr('overlay.waiting')), 'is_status': True}
        self._window_pick_message = bool(error or pid)
        self._display_payload(payload)
        self._sync_tools()
        return pid

    def window_attach_completed(self, result):
        self._window_pick_state = None
        if isinstance(result, Exception):
            self._window_pick_message = True
            self._display_payload({'text': str(result), 'is_status': True})
        elif self._window_pick_message:
            self._window_pick_message = False
            self._display_payload({'text': str(tr('main.game_attached')), 'is_status': True})
        self._sync_tools()

    def reset_content(self):
        self._visible_page=None
        if self._editing_target:
            self._autosave_current_edit_if_needed()
            self._pending_text = ''
            self._exit_edit_mode()
        self.display({'text': ''})

    def _project_original(self, context):
        runs = deepcopy(context.get('original_runs', []))
        for run in runs:
            if run.get('speaker'):
                run['prefix'] = f"【{run['speaker']}】" if self.config.get('show_character_name') else ''
        original = ('\n'.join(run.get('prefix', '') + run['text'] for run in runs) if runs else
                    original_display(context, self.config.get('show_character_name', False)))
        return original, runs

    def prepare_caption_fonts(self, payload):
        fonts = self.label.fonts
        if self._editing_target or payload.get('is_status') or fonts is None or not fonts.settings.get('enabled'):
            return
        context = payload.get('context') or {}
        runs = self._translation_runs(payload.get('runs', []))
        if not runs:
            text = self._normalize_caption(payload['text'])
            if not text.strip():
                return
            runs = [{'text':text}]
        original, source_runs = self._project_original(context)
        if not self.config.get('overlay_show_original'):
            original = ''
        elif not context:
            original = self._original
        self.label.prepare_caption_fonts(runs, original, source_runs, context.get('typography', {}),
                                         context.get('game_id', ''))

    def _sync_original(self):
        previous_runs = self.label.source_runs
        original, self.label.source_runs = self._project_original(self._display_context)
        if self._display_context:
            self._original = original
        original = self._original if self.config.get('overlay_show_original') and not self._status else ''
        unchanged = original == self.label.original_text
        self.label.original_text = original
        if original and unchanged and previous_runs != self.label.source_runs and self.label._edit_range is None:
            self.label._compose()

    def _sync_translation(self):
        if self._editing_target or not self._display_runs:
            return
        self.label.set_runs(self._translation_runs())

    def _translation_runs(self, runs=None):
        runs = deepcopy(self._display_runs if runs is None else runs)
        for run in runs:
            if run.get('speaker'):
                run['prefix'] = f"【{run['speaker']}】" if self.config.get('show_character_name') else ''
        return runs

    def set_edit_context(self, dialogue, choices):
        if self._failed or self._edit_exit_dialog is not None or self._manual_save is not None:
            # Keep the active draft stable while deciding/saving, or after a
            # failure, instead of following every incoming game line.
            self._edit_context = {'dialogue': dialogue, 'choices': choices}
        else:
            super().set_edit_context(dialogue, choices)
        self._sync_tools()

    def _apply_read_window_size(self, width, height):
        chrome_height = 0
        if self._chrome_ready:
            self.recovery_container.setVisible(self._text_panel_visible and any(
                not widget.isHidden() for widget in (self.notice, self.retry, self.review)))
            chrome_height = self.HEADER_HEIGHT
            if not self.notice.isHidden():
                available = width - self.layout().contentsMargins().left() - self.layout().contentsMargins().right()
                chrome_height += max(self.notice.sizeHint().height(), self.notice.heightForWidth(available)) + self.layout().spacing()
            if not self.retry.isHidden() or not self.review.isHidden():
                chrome_height += 32 + self.layout().spacing()
        super()._apply_read_window_size(width, height + chrome_height)
        self._position_toolbar()

    def _sync_toolbar_appearance(self):
        background_opacity = float(self.config.get('overlay_background_opacity', .8))
        window_opacity = float(self.config.get('overlay_opacity', 1))
        border = self.config.get('overlay_border', True)
        if self._toolbar_collapsed:
            background_opacity = max(background_opacity, .8)
            window_opacity = 1.0
            border = True
        self.toolbar.set_toolbar_style(self.colors, background_opacity, border)
        self.toolbar.setWindowOpacity(window_opacity)

    def _sync_panel_styles(self):
        opacity = float(self.config.get('overlay_background_opacity', .8))
        # Nonzero alpha keeps Windows layered-window blank pixels hit-testable,
        # even at the minimum overall window opacity (0.1).
        from math import ceil
        hit_opacity = ceil(255 / round(255 * float(self.config.get('overlay_opacity', 1)))) / 255
        fill = rgba(self.colors['surface'], max(opacity, hit_opacity))
        border = self.colors['border'] if self.config.get('overlay_border', True) else 'transparent'
        panel_style = f'QWidget#readContainer {{ background: {fill}; border: 1px solid {border}; border-radius: 10px; }}'
        if self.read_container.styleSheet() != panel_style:
            self.read_container.setStyleSheet(panel_style)
        self.read_container.set_surface(self.colors['surface'], max(opacity, hit_opacity),
                                        self._read_border_color(), 10)

    def _read_panel_contains(self, point):
        return self._text_panel_visible and self.read_container.rect().contains(self.read_container.mapFromGlobal(point))

    def _read_border_color(self):
        if (self.config.get('overlay_border', True) or
                (not self.passthrough and self.isVisible() and self._read_panel_contains(QCursor.pos()))):
            return self.colors['border']
        return 'transparent'

    def _update_read_border(self):
        if self._chrome_ready:
            self.read_container.set_border(self._read_border_color())

    def _adjust_height(self, *, caption_update=False):
        if self._chrome_ready and not self._text_panel_visible:
            self._caption_shrink_timer.stop()
            self._layout_toolbar()
            self._position_toolbar()
            for handle in self._read_resize_handles.values():
                handle.hide()
            return
        super()._adjust_height(caption_update=caption_update, pending=caption_update and self._partial)
        if self._chrome_ready:
            self._sync_panel_styles()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._sync_tools()
        self._position_toolbar()

    def moveEvent(self, event):
        super().moveEvent(event)
        self._position_toolbar()

    def _reveal_toolbar(self):
        self._toolbar_visibility.reveal()

    def _toolbar_hovered(self):
        if not self.isVisible():
            return False
        point = QCursor.pos()
        if self.toolbar.rect().contains(self.toolbar.mapFromGlobal(point)):
            return True
        if self.passthrough and float(self.config.get('overlay_background_opacity', .8)) == 0:
            return self.label.contains_glyph(self.label.viewport().mapFromGlobal(point))
        return self._read_panel_contains(point)

    def _update_toolbar_hover(self):
        self._toolbar_visibility.update()
        self._update_read_border()

    def _hide_toolbar(self):
        self._toolbar_visibility.hide()

    def enterEvent(self, event):
        self._update_toolbar_hover()
        super().enterEvent(event)

    def mouseMoveEvent(self, event):
        self._update_toolbar_hover()
        super().mouseMoveEvent(event)

    def leaveEvent(self, event):
        if self._chrome_ready:
            self._update_toolbar_hover()
            QToolTip.hideText()
        super().leaveEvent(event)

    def hideEvent(self, event):
        if self._chrome_ready:
            if self._window_pick_state == 'picking':
                self.select_game_window()
            self._toolbar_visibility.stop()
            QToolTip.hideText()
            self.toolbar.hide()
            self.flush_config()
        super().hideEvent(event)
        self._update_read_border()

    def showEvent(self, event):
        super().showEvent(event)
        if self._chrome_ready:
            self._sync_input_passthrough()
            self._position_toolbar()
            self._toolbar_hover_timer.start()
            self._update_toolbar_hover()

    def set_passthrough(self, enabled):
        if enabled and self._editing_target:
            return self.interaction_state()
        enabled = bool(enabled)
        if enabled != self.config.get('overlay_passthrough', False):
            self.config['overlay_passthrough'] = enabled
            self._save_config()
        self._apply_passthrough(enabled, force=True)
        return self.interaction_state()

    def _apply_passthrough(self, enabled, *, force=False):
        if self.passthrough == enabled and not force:
            return
        self.passthrough = enabled
        if self.isVisible():
            self._sync_input_passthrough()
            self._clear_pointer_interaction()
            if enabled and not self.config.get('overlay_toolbar_pinned') and not self._toolbar_hovered():
                self._collapse_toolbar()
                QToolTip.hideText()
            else:
                self._reveal_toolbar()
        self._update_read_border()
        self._sync_tools()
        self.interaction_changed.emit(self.interaction_state())

    def _sync_input_passthrough(self):
        from native_window import set_input_passthrough
        # Only the independent toolbar window owns input while the body is
        # hidden. Its transparent parent/margins must not catch game clicks.
        set_input_passthrough(self, self.passthrough or not self._text_panel_visible)

    def _position_toolbar(self):
        if self._chrome_ready:
            self.toolbar.move(self.toolbar_anchor.mapToGlobal(QPoint(0, 0)))

    def interaction_state(self):
        return {'visible': self.isVisible(), 'passthrough': self.passthrough}

    def _game_stacking_handles(self):
        handles = super()._game_stacking_handles()
        if self._chrome_ready and self.toolbar.isVisible():
            handles.append(int(self.toolbar.winId()))
        return handles

    def eventFilter(self, watched, event):
        if self._chrome_ready:
            if watched in (self.notice, self.retry, self.review) and event.type() in (
                    QEvent.Show, QEvent.Hide, QEvent.ShowToParent, QEvent.HideToParent):
                self._height_adjust_timer.start(0)
            if (watched in (self.toolbar, self.tools['drag'])
                    and self._drag_grabber is self.tools['drag'] and self._drag_pos is not None
                    and event.type() in (QEvent.UngrabMouse, QEvent.WindowDeactivate, QEvent.Hide)):
                self._clear_pointer_interaction()
                self._persist_window_geometry(include_size=self._editing_target is not None)
            if event.type() == QEvent.Show and hasattr(watched, '_toolbar_popup_y'):
                # Scrollable QMenus can shift upward by a scroller's height.
                watched.move(watched.x(), watched._toolbar_popup_y)
            if watched.property('overlayPopup') and event.type() in (QEvent.Show, QEvent.Enter, QEvent.MouseMove):
                point = event.globalPos() if event.type() == QEvent.MouseMove else QCursor.pos()
                shape = Qt.ArrowCursor
                if not watched.rect().contains(watched.mapFromGlobal(point)):
                    button = self.toolbar.childAt(self.toolbar.mapFromGlobal(point))
                    if button in self.tools.values() and button.isEnabled():
                        shape = button.cursor().shape()
                # Popups grab the mouse, so Qt cannot use the underlying
                # button's cursor when it remains clickable outside the menu.
                watched.setCursor(shape)
            anchor = getattr(watched, '_toolbar_anchor', None)
            if (anchor is not None and event.type() == QEvent.Hide
                    and not anchor.rect().contains(anchor.mapFromGlobal(QCursor.pos()))):
                # Popup mouse grabs can suppress the trigger's normal leave.
                QApplication.sendEvent(anchor, QEvent(QEvent.Leave))
                anchor.update()
            if (anchor is not None
                    and event.type() in (QEvent.MouseButtonPress, QEvent.MouseButtonDblClick)
                    and event.button() == Qt.LeftButton
                    and not watched.rect().contains(event.pos())
                    and anchor.rect().contains(anchor.mapFromGlobal(event.globalPos()))):
                # Qt otherwise replays the outside press to the toolbar button
                # after dismissing the popup, causing that same click to reopen
                # it. Consume only clicks on this popup's original trigger.
                watched.setAttribute(Qt.WA_NoMouseReplay)
                watched.close()
                event.accept()
                return True
            if watched is self._popup_panel and event.type() == QEvent.Hide:
                self._settings_closed(watched)
            if event.type() in (QEvent.Enter, QEvent.Leave, QEvent.MouseMove, QEvent.FocusIn):
                self._update_toolbar_hover()
            if event.type() in (QEvent.MouseButtonPress, QEvent.Leave):
                QToolTip.hideText()
            if self.config.get('overlay_locked') and watched in [*self._drag_surfaces, *self._read_resize_handles.values()]:
                return False
            if watched is self.tools['drag']:
                return self._handle_editor_footer_event(event, grabber=watched)
        return super().eventFilter(watched, event)

    def mousePressEvent(self, event):
        if not self.config.get('overlay_locked'):
            super().mousePressEvent(event)

    def _position_read_resize_handles(self):
        if not self._text_panel_visible:
            for handle in self._read_resize_handles.values():
                handle.hide()
            return
        super()._position_read_resize_handles()
        if self.config.get('overlay_locked'):
            for handle in self._read_resize_handles.values():
                handle.hide()

    def _apply_edit_target(self, target, move_cursor_end=True):
        self.set_text_panel_visible(True)
        if self._chrome_ready and self.passthrough:
            self._apply_passthrough(False)
        if self._display_runs:
            self.label.end_edit()
            self.label.original_text = self._original if self.config.get('overlay_show_original') and not self._status else ''
            self.label.set_runs(self._translation_runs())
        super()._apply_edit_target(target, move_cursor_end)
        if self._chrome_ready:
            saved = self._drafts.get(target_key(target))
            if saved:
                self._set_edit_text_programmatically(saved['translation'])
                self._set_edit_dirty_state(True)
            self._reveal_toolbar()
            self._sync_tools()

    def _exit_edit_mode(self):
        super()._exit_edit_mode()
        self._sync_original()
        self._sync_translation()
        self._adjust_height()
        self._apply_passthrough(self.config.get('overlay_passthrough', False))
        self._sync_tools()
        callback, self._after_edit_exit = self._after_edit_exit, None
        if callback:
            QTimer.singleShot(0, callback)

    def _submit_edit(self, manual=False):
        payload = self._build_edit_payload()
        if not payload:
            return
        key = target_key(payload)
        pending = self._drafts.get(key) == payload and key not in self._failed
        if manual:
            self._manual_save = deepcopy(payload)
            self.btn_save_edit.setEnabled(False)
            self.btn_cancel_edit.setEnabled(False)
            self._sync_tools()
        if pending:
            return
        self._drafts[key] = deepcopy(payload)
        self._failed.discard(key)
        self._set_edit_dirty_state(False, base_text=self.edit_text.toPlainText())
        (self.edit_saved if manual else self.autosave_requested).emit(payload)

    def _autosave_current_edit_if_needed(self):
        if self._editing_target and self._edit_is_dirty:
            self._submit_edit()

    def _emit_save(self):
        self._submit_edit(manual=True)

    def save_completed(self, payload, result):
        key = target_key(payload)
        manual = bool(self._manual_save and target_key(self._manual_save) == key
                      and self._manual_save['translation'] == payload['translation'])
        if isinstance(result, Exception):
            # A queued save may finish after its draft was explicitly discarded.
            if key in self._drafts:
                self._failed.add(key)
                self.notice.setText(tr('overlay.save_failed') + '\n' + str(result))
                self.notice.show(); self.retry.show(); self.review.show()
        else:
            if self._drafts.get(key) == payload:
                self._drafts.pop(key, None)
                self._failed.discard(key)
            if self._editing_target and target_key(self._editing_target) == key:
                self._editing_target['expected_version'] = result['version']
                if manual and not self._edit_is_dirty:
                    current = [self._edit_context.get('dialogue'), *self._edit_context.get('choices', [])]
                    if any(entry and target_key(entry) == key for entry in current):
                        for run in self._display_runs:
                            if tuple(run.get('key', ())) == (payload.get('entry_type', 'dialogue'), payload.get('choice_index', -1)):
                                run['text'] = payload['translation']
                    self._exit_edit_mode()
            if not self._failed:
                self.notice.hide(); self.retry.hide(); self.review.hide()
        if manual:
            self._manual_save = None
            self.btn_save_edit.setEnabled(True)
            self.btn_cancel_edit.setEnabled(True)
        self._sync_tools()
        self._adjust_height()

    def retry_saves(self):
        for key in list(self._failed):
            self.autosave_requested.emit(deepcopy(self._drafts[key]))

    def review_drafts(self):
        if not self._failed:
            return
        panel = PopupPanel(self, Qt.Popup | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        panel.setObjectName('overlaySettings')
        panel.setAttribute(Qt.WA_DeleteOnClose)
        prepare_popup(panel, self.colors)
        layout = QVBoxLayout(panel)
        entries = PopupComboBox(panel)
        for key in self._failed:
            draft = self._drafts[key]
            entries.addItem(str(draft['source'])[:80], key)
        body = QTextEdit(panel); body.setReadOnly(True)
        def selected():
            key = tuple(entries.currentData())
            return key, self._drafts[key]
        def refresh():
            _, draft = selected()
            body.setPlainText(str(draft['source']) + '\n\n' + draft['translation'])
        entries.currentIndexChanged.connect(refresh)
        layout.addWidget(entries); layout.addWidget(body)
        copy_button = QPushButton(tr('overlay.copy_translation'), panel)
        copy_button.clicked.connect(lambda: QApplication.clipboard().setText(selected()[1]['translation']))
        discard = QPushButton(tr('overlay.discard_draft'), panel)
        def discard_selected():
            key, _ = selected()
            self._drafts.pop(key); self._failed.discard(key)
            if self._editing_target and target_key(self._editing_target) == key:
                self._exit_edit_mode()
            if not self._failed:
                self.notice.hide(); self.retry.hide(); self.review.hide()
            panel.close()
        discard.clicked.connect(discard_selected)
        layout.addWidget(copy_button); layout.addWidget(discard)
        refresh(); panel.resize(min(self.width(), 520), 280)
        panel.move(self.mapToGlobal(QPoint(0, self.HEADER_HEIGHT)))
        self._show_popup_panel(panel)

    def popup(self, menu, button='more'):
        anchor = self.tools[button]
        menu._toolbar_anchor = anchor
        self._exec_context_menu(menu, self.mapFromGlobal(anchor.mapToGlobal(QPoint(0, anchor.height() + 2))))

    def _watch_popup(self, popup, anchor=None):
        popup._toolbar_anchor = anchor
        popup.setMouseTracking(True)
        popup.installEventFilter(self)

    def _exec_context_menu(self, menu, pos):
        prepare_popup(menu, self.colors)
        anchor = getattr(menu, '_toolbar_anchor', None)
        self._watch_popup(menu, anchor)
        if anchor is not None:
            screen = anchor.screen().availableGeometry()
            top = anchor.mapToGlobal(QPoint(0, 0))
            below = screen.bottom() + 1 - top.y() - anchor.height() - 2
            above = top.y() - screen.top() - 2
            menu.setStyleSheet(menu.styleSheet() + 'QMenu { menu-scrollable: 1; }')
            available_height = max(above, below)
            preferred_height = getattr(menu, '_preferred_max_height', available_height)
            menu.setMaximumHeight(min(available_height, preferred_height))
            height = min(menu.sizeHint().height(), menu.maximumHeight())
            point = self.mapToGlobal(pos)
            point.setY(top.y() + anchor.height() + 2 if below >= height else top.y() - height - 2)
            menu._toolbar_popup_y = point.y()
            pos = self.mapFromGlobal(point)
        self._menu_open = True
        QToolTip.hideText()
        try:
            super()._exec_context_menu(menu, pos)
        finally:
            self._menu_open = self._popup_panel is not None
            if not self._menu_open:
                self._update_toolbar_hover()
            menu.deleteLater()

    def clipboard_text(self, kind):
        if self._status:
            return ''
        return {'translation': self.label.text(), 'original': self._original_text_for_clipboard(),
                'all': self._all_text_for_clipboard(self.label.text())}[kind]

    def invoke_shortcut(self, action):
        if action != 'overlay_retranslate':
            raise ValueError('Unknown overlay shortcut')
        if not self.tools['retranslate'].isEnabled():
            return False
        self.tools['retranslate'].click()
        return True

    def copy_menu(self):
        menu = QMenu(self)
        content = QWidget(menu)
        grid = QGridLayout(content)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(4)
        for row, (key, title, value) in enumerate([
                ('translation', 'copy_translation', self.clipboard_text('translation')),
                ('original', 'copy_original', self.clipboard_text('original')),
                ('all', 'copy_all', self.clipboard_text('all'))]):
            button = QPushButton(tr('overlay.' + title), content)
            button.setObjectName('copyActionButton')
            button.setFixedHeight(32)
            button.setCursor(Qt.PointingHandCursor)
            button.setEnabled(bool(value) and not self._status)
            button.clicked.connect(lambda checked=False, text=value: QApplication.clipboard().setText(text))
            button.clicked.connect(menu.close)
            auto_copy = QCheckBox(tr('overlay.auto_copy'), content)
            auto_copy.setAccessibleName(tr('overlay.auto_copy') + ' · ' + tr('overlay.' + title))
            auto_copy.setFixedHeight(32)
            auto_copy.setCursor(Qt.PointingHandCursor)
            auto_copy.setChecked(self.config.get('auto_copy_' + key, False))
            auto_copy.toggled.connect(lambda checked, field='auto_copy_' + key: self.set_option(field, checked))
            grid.addWidget(button, row, 0)
            grid.addWidget(auto_copy, row, 1)
        action = QWidgetAction(menu)
        action.setDefaultWidget(content)
        menu.addAction(action)
        self.popup(menu, 'copy')

    def edit_menu(self):
        if self._editing_target:
            self._sync_tools()
            self._request_exit_edit()
            return
        targets = ([self._edit_context['dialogue']] if self._edit_context.get('dialogue') else []) + self._edit_context.get('choices', [])
        if len(targets) == 1:
            self.start_edit(targets[0]); return
        menu = QMenu(self)
        for target in targets:
            title = tr('overlay.edit_dialogue') if target['entry_type'] == 'dialogue' else f"{tr('overlay.choice')} {target.get('choice_index', 0)+1}"
            menu.addAction(title).triggered.connect(lambda checked=False, item=target: self.start_edit(item))
        self.popup(menu, 'edit_dialogue')

    def _request_exit_edit(self):
        if self._manual_save is not None or self._edit_exit_dialog is not None:
            return
        key = target_key(self._editing_target)
        if not self._edit_is_dirty and key not in self._failed:
            if key in self._drafts:
                self._submit_edit(manual=True)  # Wait for the already queued save.
            else:
                self._exit_edit_mode()
            return
        dialog = QDialog(self)
        dialog.setWindowTitle(tr('workbench.unsaved_title'))
        dialog.setWindowModality(Qt.WindowModal)
        dialog.setAttribute(Qt.WA_DeleteOnClose)
        prepare_popup(dialog, self.colors)
        outer = QVBoxLayout(dialog)
        outer.setContentsMargins(0, 0, 0, 0)
        panel = PopupPanel(dialog)
        panel.setObjectName('editConfirmationSurface')
        panel.setProperty('overlayPopup', True)
        outer.addWidget(panel)
        layout = QVBoxLayout(panel)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(16)
        heading = QLabel(tr('workbench.unsaved_title'), panel)
        heading.setObjectName('dialogHeading')
        layout.addWidget(heading)
        message = QLabel(tr('desktop.close_unsaved'), panel)
        message.setWordWrap(True)
        layout.addWidget(message)
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addStretch()
        for name, text, result in [('cancel', 'common.cancel', QDialog.Rejected),
                                   ('discard', 'common.discard', 2),
                                   ('save', 'common.save', QDialog.Accepted)]:
            button = QPushButton(tr(text), panel)
            button.setObjectName('editSaveButton' if name == 'save' else 'editCancelButton')
            button.setProperty('editDecision', name)
            button.setFixedHeight(32)
            button.setCursor(Qt.PointingHandCursor)
            button.setDefault(name == 'save')
            button.setAutoDefault(False)
            button.clicked.connect(lambda checked=False, value=result: dialog.done(value))
            buttons.addWidget(button)
        layout.addLayout(buttons)
        dialog.setMinimumWidth(380)
        self._edit_exit_dialog = dialog
        self._menu_open = True

        def finished(result):
            self._edit_exit_dialog = None
            self._menu_open = self._popup_panel is not None
            if result == QDialog.Accepted:
                self._submit_edit(manual=True)
            elif result == 2:
                failed = key in self._failed
                self._drafts.pop(key, None)
                self._failed.discard(key)
                if failed and not self._failed:
                    self.notice.hide(); self.retry.hide(); self.review.hide()
                self._exit_edit_mode()
            else:
                self._after_edit_exit = None
                self.edit_text.setFocus()

        dialog.finished.connect(finished)
        dialog.open()

    def more_menu(self, pos=None):
        menu = ToolbarVisibilityMenu(self)
        menu.setMinimumWidth(216)
        menu._preferred_max_height = 420

        def add_heading(key):
            popup_heading(menu, tr(key))

        def add_setting_checkbox(field, title, hint):
            row = QWidget(menu)
            row.setObjectName('popupSettingRow')
            row.setMinimumWidth(200)
            row.setFixedHeight(32)
            layout = QHBoxLayout(row)
            layout.setContentsMargins(12, 0, 4, 0)
            layout.setSpacing(8)
            label = QLabel(tr(title), row)
            box = QCheckBox(row)
            box.setObjectName(field)
            box.setAccessibleName(tr(title))
            box.setCursor(Qt.PointingHandCursor)
            box.setFixedHeight(16)
            box.setChecked(self.config.get(field, False))
            label.setBuddy(box)
            for widget in (row, label, box):
                widget.setToolTip(tr(hint))
            layout.addWidget(label)
            layout.addStretch(1)
            layout.addWidget(box)
            action = QWidgetAction(menu)
            action.setText(tr(title))
            action.setToolTip(tr(hint))
            action.setCheckable(True)
            action.setChecked(box.isChecked())
            action.setDefaultWidget(row)
            action.toggled.connect(box.setChecked)
            box.toggled.connect(action.setChecked)
            box.toggled.connect(lambda checked, key=field: self.set_option(key, checked))
            menu.addAction(action)
            return action, box

        def add_setting_command(title, icon_name, callback):
            action = QWidgetAction(menu)
            action.setText(tr(title))
            row = PopupCommandRow(tr(title), icon_name, self.colors, menu)
            action.setDefaultWidget(row)
            row.clicked.connect(action.trigger)
            action.triggered.connect(menu.close)
            action.triggered.connect(callback)
            menu.addAction(action)
            return action

        add_heading('overlay.settings')
        add_setting_checkbox(
            'show_character_name', 'overlay.show_speaker', 'settings.show_speaker_tip')
        menu.setToolTipsVisible(True)
        add_setting_command('main.reset_overlay_position', 'RotateCcw', self.reset_to_default_position)
        menu.addSeparator()
        add_heading('overlay.toolbar_buttons')
        hidden = self.config.get('overlay_hidden_tools', [])
        toolbar_content = QWidget(menu)
        toolbar_content.setObjectName('popupToolbarList')
        toolbar_layout = QVBoxLayout(toolbar_content)
        toolbar_layout.setContentsMargins(0, 0, 0, 0)
        toolbar_layout.setSpacing(0)
        menu._toolbar_toggles = []
        for key, _, _ in TOOLBAR_ACTIONS:
            box = PopupToggleCheckBox(tr('overlay.' + key), toolbar_content)
            box.setObjectName('popupToolbarToggle')
            box.setAccessibleName(tr('overlay.' + key))
            box.setCursor(Qt.PointingHandCursor)
            box.setFixedHeight(32)
            box.setChecked(key not in hidden)
            box.toggled.connect(lambda checked, name=key: self.set_tool_visible(name, checked))
            toolbar_layout.addWidget(box)
            menu._toolbar_toggles.append(box)
        toolbar_scroll = QScrollArea(menu)
        toolbar_scroll.setObjectName('popupMenuScroll')
        toolbar_scroll.setFrameShape(QFrame.NoFrame)
        toolbar_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        toolbar_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        toolbar_scroll.setWidgetResizable(True)
        toolbar_scroll.setMinimumWidth(200)
        toolbar_scroll.setFixedHeight(min(256, len(TOOLBAR_ACTIONS) * 32))
        toolbar_scroll.setWidget(toolbar_content)
        scroll_action = QWidgetAction(menu)
        scroll_action.setDefaultWidget(toolbar_scroll)
        menu.addAction(scroll_action)
        if isinstance(pos, QPoint):
            self._exec_context_menu(menu, pos)
        else:
            self.popup(menu)

    def _show_context_menu(self, pos):
        self.more_menu(pos)

    def _sync_font_choice(self, fonts):
        fonts.sync(self.config['font_family'], self.config.get('overlay_recent_fonts', []))
        if self._capabilities['fonts.adaptation'] and self.config['font_adaptation']['enabled']:
            fonts.setCurrentIndex(0)

    def set_capability_state(self, state):
        self._capabilities.update({key:bool(state[key]) for key in self._capabilities if key in state})
        if self._popup_panel is not None:
            fonts=self._popup_panel.findChild(PopupFontComboBox,'font_family')
            if fonts is not None:
                fonts.set_default_label(tr('overlay.font_auto') if self._capabilities['fonts.adaptation'] else None)
                self._sync_font_choice(fonts)
        self._layout_toolbar()

    def show_settings(self):
        panel = PopupPanel(self, Qt.Popup | Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint)
        panel.setObjectName('overlaySettings')
        prepare_popup(panel, self.colors)
        panel.setAttribute(Qt.WA_DeleteOnClose)
        form = QFormLayout(panel)
        form.setContentsMargins(16, 12, 16, 16)
        form.setVerticalSpacing(8)
        form.setHorizontalSpacing(16)
        form.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        heading = QLabel(tr('overlay.appearance'), panel)
        heading.setObjectName('popupHeading')
        heading.setContentsMargins(0, 0, 0, 4)
        form.addRow(heading)
        def control(widget):
            widget.setFixedHeight(32)
            widget.setMinimumWidth(200)
            widget.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
            return widget
        def choice(field, title, options):
            box = control(PopupComboBox(panel))
            box.setObjectName(field)
            for value, text in options: box.addItem(text, value)
            box.setCurrentIndex(max(0, box.findData(self.config.get(field))))
            def changed():
                self.set_option(field, box.currentData())
                style_popup(panel, self.colors)
            box.currentIndexChanged.connect(changed)
            form.addRow(tr(title), box)
        choice('overlay_theme', 'overlay.theme', [(v, tr('overlay.theme_' + v)) for v in ('app', 'dark', 'light')])
        fonts = control(PopupFontComboBox(self.config['font_family'], self.config.get('overlay_recent_fonts', []), panel,
            default_label=tr('overlay.font_auto') if self._capabilities['fonts.adaptation'] else None))
        fonts.setObjectName('font_family')
        self._sync_font_choice(fonts)
        fonts.activated.connect(lambda index: self.select_font(fonts.itemData(index)))
        form.addRow(tr('overlay.font'), fonts)
        for field, title, minimum, maximum, step in [('font_size', 'overlay.font_size', 8, 100, 1),
                ('overlay_background_opacity', 'overlay.background_opacity', 0, 1, .01),
                ('overlay_opacity', 'settings.opacity', .1, 1, .01), ('overlay_outline', 'overlay.outline', 0, 3, 1),
                ('overlay_shadow', 'overlay.shadow', 0, 10, 1)]:
            row = control(PopupSlider(field, tr(title), self.config[field], minimum, maximum, step, panel))
            row.value_changed.connect(lambda value, key=field: self.set_option(key, value))
            form.addRow(tr(title), row)
        colors = ['#FFFFFF', '#AAAAAA', '#FF5555', '#32CD32', '#FFD700', '#55A0FF', '#FF80DF']
        for field, title, swatches in [('font_color', 'overlay.font_color', colors),
                ('overlay_shadow_color', 'overlay.shadow_color', [*colors, '#95A5FF'])]:
            picker = control(PopupColorPicker(self.config.get(field, 'auto'), swatches, panel))
            picker.setObjectName(field)
            picker.setAccessibleName(tr(title))
            def color_changed(value, key=field):
                self.set_option(key, value)
                style_popup(panel, self.colors)
            picker.color_changed.connect(color_changed)
            form.addRow(tr(title), picker)
        for field, title, hint in [
                ('font_bold', 'overlay.bold', ''),
                ('overlay_border', 'overlay.border', ''),
                ('overlay_auto_height', 'overlay.auto_height', 'overlay.auto_height_hint')]:
            box = QCheckBox(panel); box.setObjectName(field); box.setChecked(self.config.get(field, False))
            box.setFixedHeight(32)
            box.toggled.connect(lambda checked, key=field: self.set_option(key, checked))
            form.addRow(tr(title), box)
            if hint:
                box.setToolTip(tr(hint))
                form.labelForField(box).setToolTip(tr(hint))
        panel.ensurePolished()
        # adjustSize() caps top-level windows at 2/3 of the screen and can
        # shrink translated combo labels even when the full form would fit.
        panel.resize(panel.sizeHint())
        screen = self.screen().availableGeometry()
        anchor = self.tools['appearance']
        point = anchor.mapToGlobal(QPoint(0, anchor.height() + 2))
        above = self.toolbar.y() - screen.top() - 2
        below = screen.bottom() - point.y() + 1
        available = max(above, below)
        if panel.height() > available:
            # On short screens keep the triggering button outside the popup,
            # with scrolling rather than covering the toolbar with settings.
            content = QWidget()
            content.setLayout(form)
            scroll = QScrollArea(panel)
            scroll.setFrameShape(QFrame.NoFrame)
            scroll.setWidgetResizable(True)
            scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
            scroll.setWidget(content)
            scroll.viewport().setAutoFillBackground(False)
            content.setAutoFillBackground(False)
            outer = QVBoxLayout(panel)
            outer.setContentsMargins(1, 8, 1, 8)
            outer.addWidget(scroll)
            panel.resize(panel.width() + 16, available)
        if below < panel.height():
            point.setY(self.toolbar.y() - panel.height() - 2)
        panel.move(max(screen.left(), min(point.x(), screen.right()-panel.width() + 1)),
                   max(screen.top(), min(point.y(), screen.bottom()-panel.height() + 1)))
        self._show_popup_panel(panel, 'appearance')

    def _show_popup_panel(self, panel, button=None):
        if self._popup_panel is not None:
            previous = self._popup_panel
            self._popup_panel = None
            previous.close()
        self._popup_panel = panel
        self._menu_open = True
        self._watch_popup(panel, self.tools[button] if button is not None else None)
        panel.destroyed.connect(lambda *_args, current=panel: self._settings_closed(current))
        panel.show()
        panel.raise_()

    def _settings_closed(self, panel=None):
        if panel is not None and self._popup_panel is not panel:
            return
        self._popup_panel = None
        self._menu_open = False
        self._update_toolbar_hover()
