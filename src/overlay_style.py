"""Qt adapter for the desktop's shared design tokens and Lucide icons."""
from functools import lru_cache
import json
from PyQt5.QtCore import Qt, QEvent, QObject, QTimer, QRectF, QSize
from PyQt5.QtGui import QColor, QIcon, QPainter, QPen, QPixmap
from PyQt5.QtSvg import QSvgRenderer
from PyQt5.QtWidgets import QCheckBox, QFrame, QHBoxLayout, QMenu, QStyle, QStyleOption, QStyleOptionToolButton, QToolButton, QToolTip, QWidget
from i18n import resource_path


@lru_cache(maxsize=1)
def tokens():
    return json.loads(resource_path('assets', 'ui', 'theme.json').read_text(encoding='utf-8'))


def palette(theme):
    values = {**tokens()['light'], **(tokens()['dark'] if theme == 'dark' else {})}
    colors = {key.removeprefix('--rl-'): value for key, value in values.items()}
    if theme != 'dark':
        # Give the floating surface enough contrast over pale game scenes.
        colors.update({'foreground': '#141824', 'surface': '#f0f3f8', 'muted': '#525b70',
                       'border': '#b6becc', 'border-hover': '#969fb2',
                       'hover': '#d3dae5', 'pressed': '#c5cedd'})
    return colors


@lru_cache(maxsize=192)
def icon(name, color, disabled_color=None):
    source = resource_path('assets', 'ui', 'icons', name + '.svg').read_text(encoding='utf-8')
    result = QIcon()

    def add_mode(icon_color, mode):
        renderer = QSvgRenderer(source.replace('currentColor', icon_color).encode())
        for dpr in (1, 1.5, 2, 3):
            pixmap = QPixmap(int(18*dpr), int(18*dpr))
            pixmap.setDevicePixelRatio(dpr)
            pixmap.fill(Qt.transparent)
            painter = QPainter(pixmap)
            renderer.render(painter, QRectF(0, 0, 18, 18))
            painter.end()
            result.addPixmap(pixmap, mode, QIcon.Off)
            result.addPixmap(pixmap, mode, QIcon.On)

    add_mode(color, QIcon.Normal)
    if disabled_color:
        add_mode(disabled_color, QIcon.Disabled)
    return result


def rgba(value, opacity):
    color = QColor(value)
    # QSS interprets alpha "1" as fully opaque, not 1/255. Fractional alpha
    # also covers the nearly invisible background used for mouse hit testing.
    return f'rgba({color.red()}, {color.green()}, {color.blue()}, {opacity:.8f})'


class ToolbarButton(QToolButton):
    """Draw highlight corners in one antialiased pass, keeping native icons."""

    def paintEvent(self, event):
        option = QStyleOptionToolButton()
        self.initStyleOption(option)
        colors = self.window()._popup_colors
        fill = None
        if self.objectName() == 'overlayDragHandle' and option.state & QStyle.State_MouseOver:
            pass
        elif option.state & QStyle.State_On:
            fill = colors['accent-soft']
        elif option.state & QStyle.State_Sunken:
            fill = colors['pressed']
        elif option.state & QStyle.State_MouseOver:
            fill = colors['hover']
        painter = QPainter(self)
        if fill:
            painter.save()
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(fill))
            painter.drawRoundedRect(QRectF(self.rect()), 6, 6)
            painter.restore()
        self.style().drawControl(QStyle.CE_ToolButtonLabel, option, painter, self)


def tool_button(parent, glyph, colors=None):
    """Shared floating-window command sizing, icons and pointer behavior."""
    button = ToolbarButton(parent)
    button.setFixedSize(32, 32)
    button.setIconSize(QSize(18, 18))
    button.setCursor(Qt.PointingHandCursor)
    button.setFocusPolicy(Qt.NoFocus)
    button.setProperty('glyph', glyph)
    if colors is not None: button.setIcon(icon(glyph, colors['foreground'], colors['muted']))
    return button


def toolbar_style(colors, name, opacity, border=True):
    fill = rgba(colors['surface'], max(.3, opacity))
    line = colors['border'] if border else 'transparent'
    return (f'''QWidget {{ font-family: {colors['font']};
        font-size: {colors['control-font-size']}; font-weight: normal; }}'''
        + stylesheet(colors)
        + f'QWidget#{name} {{ background: {fill}; border: 1px solid {line}; border-radius: 8px; }}')


def toolbar_layout(parent):
    row = QHBoxLayout(parent)
    row.setContentsMargins(4, 2, 4, 2)
    row.setSpacing(2)
    return row


class ToolbarAutoHide(QObject):
    """Shared delayed hiding and pointer recovery for floating toolbars."""

    def __init__(self, owner, toolbar, *, enabled, hovered, keep_visible,
                 reveal=None, hide=None, revealed=None, tracking_interval=None):
        super().__init__(owner)
        self.toolbar = toolbar
        self.enabled, self.hovered, self.keep_visible = enabled, hovered, keep_visible
        self._reveal = reveal or self._show_toolbar
        self._hide = hide or toolbar.hide
        self._revealed = revealed or toolbar.isVisible
        self._tracking_interval = tracking_interval
        self.hide_timer = QTimer(self)
        self.hide_timer.setSingleShot(True)
        self.hide_timer.setInterval(800)
        self.hide_timer.timeout.connect(self.hide)
        self.hover_timer = QTimer(self)
        self.hover_timer.setInterval(50)
        self.hover_timer.timeout.connect(self.update)

    def _show_toolbar(self):
        self.toolbar.show()
        self.toolbar.raise_()

    def reveal(self):
        if not self.enabled(): return
        self.hide_timer.stop()
        if not self._revealed():
            self._reveal()

    def update(self):
        if not self.enabled():
            self.stop()
            return
        hovered = self.hovered()
        if hovered or self.keep_visible():
            self.reveal()
        elif self._revealed() and not self.hide_timer.isActive():
            self.hide_timer.start()
        if self._tracking_interval is not None:
            interval = self._tracking_interval(hovered)
            if not interval:
                self.hover_timer.stop()
            elif not self.hover_timer.isActive() or interval != self.hover_timer.interval():
                self.hover_timer.start(interval)

    def hide(self):
        if not (self.keep_visible() or self.hovered()):
            self._hide()
            QToolTip.hideText()

    def stop(self):
        self.hide_timer.stop()
        self.hover_timer.stop()


class ToolbarVisibilityMenu(QMenu):
    """Keep the menu open while customizing multiple toolbar icons."""

    def mouseReleaseEvent(self, event):
        action = self.actionAt(event.pos())
        if event.button() == Qt.LeftButton and action and action.isCheckable() and action.isEnabled():
            action.trigger()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event):
        action = self.activeAction()
        if event.key() in (Qt.Key_Space, Qt.Key_Return, Qt.Key_Enter) and action and action.isCheckable() and action.isEnabled():
            action.trigger()
            event.accept()
            return
        super().keyPressEvent(event)


class PopupToggleCheckBox(QCheckBox):
    """Keep the menu's Enter-key behavior for custom checkbox rows."""

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.toggle()
            event.accept()
            return
        super().keyPressEvent(event)


class PopupPanel(QFrame):
    """Paint the styled surface even with a translucent native background."""

    def paintEvent(self, event):
        option = QStyleOption()
        option.initFrom(self)
        painter = QPainter(self)
        self.style().drawPrimitive(QStyle.PE_Widget, option, painter, self)


class OverlayPanel(QWidget):
    """Paint translucent rounded fills and borders as one antialiased shape."""

    def __init__(self, *args):
        super().__init__(*args)
        self._surface = QColor(Qt.transparent)
        self._border = QColor(Qt.transparent)
        self._radius = 0

    def set_surface(self, color, opacity, border, radius):
        fill, line = QColor(color), QColor(border)
        fill.setAlphaF(opacity)
        if (fill, line, radius) != (self._surface, self._border, self._radius):
            self._surface, self._border, self._radius = fill, line, radius
            self.update()

    def set_border(self, color):
        line = QColor(color)
        if line != self._border:
            self._border = line
            self.update()

    def event(self, event):
        result = super().event(event)
        if event.type() in (QEvent.StyleChange, QEvent.Polish):
            # Keep QSS box metrics and child controls, but paint the surface
            # once here. QSS joins separately rasterized edges at the corners.
            self.setAttribute(Qt.WA_StyledBackground, False)
        return result

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        # Fractional display scales can put the far edge on half a physical
        # pixel. Match Qt's backing-store rounding at both sides of the shape.
        dpr = self.devicePixelRatioF()
        rect = QRectF(0, 0, int(self.width() * dpr + .5) / dpr,
                      int(self.height() * dpr + .5) / dpr)
        inset = .5 if self._border.alpha() else 0
        painter.setPen(QPen(self._border, 1) if inset else QPen(Qt.NoPen))
        painter.setBrush(self._surface)
        painter.drawRoundedRect(rect.adjusted(inset, inset, -inset, -inset),
                                self._radius - inset, self._radius - inset)


class ToolbarPanel(OverlayPanel):
    """Shared geometry and antialiased surface for floating toolbars and status."""

    def set_toolbar_style(self, colors, opacity, border=True):
        self._popup_colors = colors
        css = toolbar_style(colors, self.objectName(), opacity, border)
        if self.styleSheet() != css:
            self.setStyleSheet(css)
        self.set_surface(colors['surface'], max(.3, opacity),
                         colors['border'] if border else 'transparent', 8)


def style_popup(widget, colors):
    widget._popup_colors = colors
    # Qt does not propagate parent stylesheet fonts to every child class.
    # Keep this rule local to popups so subtitle font settings stay independent.
    widget.setStyleSheet(f'''QWidget {{ font-family: {colors['font']};
        font-size: {colors['control-font-size']}; font-weight: normal; }}'''
        + stylesheet(colors))


def prepare_popup(widget, colors):
    """One lightweight surface for menus, settings and combo-box popups."""
    widget.setProperty('overlayPopup', True)
    widget.setWindowFlags(widget.windowFlags() | Qt.FramelessWindowHint |
                          Qt.NoDropShadowWindowHint | Qt.WindowStaysOnTopHint)
    # QSS rounding alone leaves an opaque native rectangle at the corners.
    widget.setAttribute(Qt.WA_TranslucentBackground)
    widget.setAttribute(Qt.WA_AlwaysShowToolTips)
    widget.setCursor(Qt.ArrowCursor)
    style_popup(widget, colors)


def stylesheet(p):
    down = resource_path('assets', 'ui', 'icons', 'ChevronDown.svg').as_posix()
    up = resource_path('assets', 'ui', 'icons', 'ChevronUp.svg').as_posix()
    checked = resource_path('assets', 'ui', 'icons', 'checkbox-checked-' + p['color-scheme'] + '.svg').as_posix()
    unchecked = resource_path('assets', 'ui', 'icons', 'checkbox-unchecked-' + p['color-scheme'] + '.svg').as_posix()
    return f'''
    QWidget {{ color: {p['foreground']}; }}
    QToolButton, QPushButton, QMenu, QComboBox, QSpinBox, QDoubleSpinBox, QCheckBox {{ font-size: 13px; font-weight: normal; }}
    QWidget#overlayToolbar, QFrame[overlayPopup="true"], QMenu {{ background: {p['surface']};
        border: 1px solid {p['border']}; border-radius: {p['radius']}; }}
    QWidget#readResizeHandle {{ background: transparent; border: none; }}
    QLabel {{ background: transparent; border: none; }}
    QLabel#muted {{ color: {p['muted']}; }}
    QLabel#popupHeading {{ color: {p['muted']}; font-size: 12px; font-weight: normal; }}
    QLabel#dialogHeading {{ font-size: 16px; font-weight: bold; }}
    QLabel#error {{ color: {p['danger']}; }}
    QFrame#popupCommandRow {{ background: transparent; border: none; border-radius: 4px; }}
    QFrame#popupCommandRow:hover {{ background: {p['hover']}; }}
    QScrollArea#popupMenuScroll, QWidget#popupToolbarList {{ background: transparent; border: none; }}
    QCheckBox#popupToolbarToggle {{ background: transparent; border: none; border-radius: 4px;
        padding: 0 8px 0 12px; spacing: 12px; }}
    QCheckBox#popupToolbarToggle:hover {{ background: {p['hover']}; }}
    QPushButton, QToolButton {{ background: transparent; border: 1px solid transparent;
        border-radius: 6px; padding: 4px; font-size: 13px; font-weight: normal; }}
    QPushButton:hover, QToolButton:hover {{ background: {p['hover']}; }}
    QToolButton#overlayDragHandle:hover {{ background: transparent; }}
    QPushButton:pressed, QToolButton:pressed {{ background: {p['pressed']}; }}
    QToolButton:checked {{ background: {p['accent-soft']}; color: {p['accent']}; }}
    QPushButton:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus {{ border: 1px solid {p['accent']}; }}
    QPushButton:disabled, QToolButton:disabled {{ color: {p['muted']}; }}
    QPushButton#editSaveButton {{ background: {p['accent']}; color: {p['on-accent']};
        border: none; min-width: 72px; padding: 0 12px; }}
    QPushButton#editSaveButton:hover {{ background: {p['accent-hover']}; }}
    QPushButton#editSaveButton:disabled {{ background: {p['border']}; color: {p['muted']}; }}
    QPushButton#editCancelButton {{ border: 1px solid {p['border']}; min-width: 64px; padding: 0 12px; }}
    QPushButton#copyActionButton {{ border: 1px solid {p['border']}; padding: 0 12px; }}
    QTextEdit, QComboBox, QSpinBox, QDoubleSpinBox {{ color: {p['foreground']};
        background: {p['background']}; border: 1px solid {p['border']}; border-radius: 6px; padding: 6px; }}
    QTextEdit:focus {{ border-color: {p['accent']}; }}
    QLineEdit#popupCustomColor {{ color: {p['foreground']}; background: {p['background']};
        border: 1px solid {p['border']}; border-radius: 6px; padding: 0 8px; }}
    QLineEdit#popupCustomColor:focus {{ border-color: {p['accent']}; }}
    QComboBox:hover, QSpinBox:hover, QDoubleSpinBox:hover {{ border-color: {p['border-hover']}; }}
    QComboBox:focus:hover, QSpinBox:focus:hover, QDoubleSpinBox:focus:hover {{ border-color: {p['accent']}; }}
    QToolButton[colorPicker="true"] {{ background: {p['background']};
        border: 1px solid {p['border']}; border-radius: 6px; padding: 0 24px 0 8px; }}
    QToolButton[colorPicker="true"]:hover {{ border-color: {p['border-hover']}; }}
    QToolButton[colorPicker="true"]:focus {{ border-color: {p['accent']}; }}
    QToolButton[colorPicker="true"]::menu-indicator {{ image: url("{down}");
        subcontrol-origin: padding; subcontrol-position: center right; right: 4px;
        width: 14px; height: 14px; }}
    /* Menu-style popups ignore maxVisibleItems and can fill the whole screen. */
    QComboBox {{ combobox-popup: 0; }}
    QComboBox::drop-down {{ border: none; width: 20px; }}
    QComboBox::down-arrow {{ image: url("{down}"); width: 14px; height: 14px; }}
    QSpinBox::up-button, QDoubleSpinBox::up-button {{ subcontrol-origin: border;
        subcontrol-position: top right; width: 22px; border: none; }}
    QSpinBox::down-button, QDoubleSpinBox::down-button {{ subcontrol-origin: border;
        subcontrol-position: bottom right; width: 22px; border: none; }}
    QSpinBox::up-arrow, QDoubleSpinBox::up-arrow {{ image: url("{up}"); width: 12px; height: 12px; }}
    QSpinBox::down-arrow, QDoubleSpinBox::down-arrow {{ image: url("{down}"); width: 12px; height: 12px; }}
    QSlider:horizontal {{ min-height: 24px; background: transparent; }}
    QSlider::groove:horizontal {{ height: 4px; background: {p['border-hover']}; border-radius: 2px; }}
    QSlider::sub-page:horizontal {{ background: {p['accent']}; border-radius: 2px; }}
    QSlider::handle:horizontal {{ width: 12px; height: 12px; margin: -6px 0;
        background: {p['accent']}; border: 2px solid {p['surface']}; border-radius: 8px; }}
    QSlider::handle:horizontal:hover, QSlider::handle:horizontal:pressed {{ background: {p['accent-hover']}; }}
    QSlider::handle:horizontal:focus {{ border-color: {p['accent-soft']}; }}
    QSlider::sub-page:horizontal:disabled, QSlider::handle:horizontal:disabled {{ background: {p['muted']}; }}
    QComboBox QAbstractItemView {{ background: transparent; color: {p['foreground']};
        border: none; outline: none; selection-background-color: {p['hover']};
        selection-color: {p['foreground']}; padding: 4px; }}
    QComboBox QAbstractItemView::item {{ min-height: 32px; padding: 0 8px; border-radius: 4px; }}
    QComboBox QAbstractItemView::item:selected, QComboBox QAbstractItemView::item:hover {{
        background: {p['hover']}; color: {p['foreground']}; }}
    QMenu {{ color: {p['foreground']}; padding: 8px; }}
    QMenu::item {{ min-height: 20px; padding: 6px 12px 6px 24px; border-radius: 4px; }}
    QMenu::indicator {{ width: 16px; height: 16px; }}
    QMenu::indicator:non-exclusive:checked {{ image: url("{checked}"); }}
    QMenu::indicator:non-exclusive:unchecked {{ image: url("{unchecked}"); }}
    QMenu::item:selected {{ background: {p['hover']}; color: {p['foreground']}; }}
    QMenu::item:disabled {{ color: {p['muted']}; }}
    QMenu::separator {{ height: 1px; background: {p['border']}; margin: 6px 4px; }}
    QToolTip {{ color: {p['foreground']}; background: {p['surface']}; border: 1px solid {p['border']}; padding: 6px; }}
    QCheckBox {{ spacing: 8px; }}
    QCheckBox::indicator {{ width: 16px; height: 16px; image: url("{unchecked}"); }}
    QCheckBox::indicator:checked {{ image: url("{checked}"); }}
    QScrollBar:vertical {{ background: transparent; width: 10px; margin: 2px; }}
    QScrollBar::handle:vertical {{ background: {p['border-hover']}; border-radius: 3px; min-height: 24px; }}
    QScrollBar::handle:vertical:hover {{ background: {p['muted']}; }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
    '''
