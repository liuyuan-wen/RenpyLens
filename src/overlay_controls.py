"""Shared native popup controls for floating windows."""
from PyQt5.QtCore import Qt, QEvent, QSize, QRegExp, QSignalBlocker, pyqtSignal
from PyQt5.QtGui import QColor, QIcon, QPainter, QPixmap, QRegExpValidator, QFontDatabase
from PyQt5.QtWidgets import (QComboBox, QListView, QStyledItemDelegate, QToolButton,
    QSizePolicy, QMenu, QWidget, QHBoxLayout, QWidgetAction, QLineEdit, QLabel,
    QSlider, QSpinBox, QDoubleSpinBox)
from overlay_style import PopupPanel, prepare_popup, style_popup
from font_settings import recent_fonts
from i18n import tr


class PopupItemDelegate(QStyledItemDelegate):
    """Give combo separators their own compact height and themed rule."""

    def sizeHint(self, option, index):
        if index.data(Qt.AccessibleDescriptionRole) == 'separator':
            return QSize(0, 7)
        return super().sizeHint(option, index)

    def paint(self, painter, option, index):
        if index.data(Qt.AccessibleDescriptionRole) == 'separator':
            painter.save()
            painter.setPen(QColor(self.parent().window()._popup_colors['border']))
            rect = option.rect.adjusted(8, 0, -8, 0)
            painter.drawLine(rect.left(), rect.center().y(), rect.right(), rect.center().y())
            painter.restore()
            return
        super().paint(painter, option, index)


class PopupComboBox(QComboBox):
    """Render selection lists with the same popup surface as toolbar menus."""

    def __init__(self, parent):
        super().__init__(parent)
        view = QListView(self)
        view.setUniformItemSizes(False)
        view.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setView(view)
        view.setItemDelegate(PopupItemDelegate(self))
        view.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        view.window().installEventFilter(self)
        self.setMaxVisibleItems(10)
        # Popup styling can change the font after options have been added.
        # Recalculate the size hint rather than keeping the first font's width.
        self.setSizeAdjustPolicy(QComboBox.AdjustToContents)

    def showPopup(self):
        container = self.view().window()
        prepare_popup(container, self.window()._popup_colors)
        super().showPopup()

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Paint and watched is self.view().window():
            # Qt only paints its popup background in menu mode. Reuse the
            # shared surface for the bounded, scrollable list as well.
            PopupPanel.paintEvent(watched, event)
        return super().eventFilter(watched, event)


class PopupFontComboBox(PopupComboBox):
    """System fonts, recent families and an optional default choice."""

    def __init__(self, selected, history, parent, *, default_label=None):
        super().__init__(parent)
        self._families = QFontDatabase().families()
        self._default_label = default_label
        self._order = None
        self.sync(selected, history)

    def sync(self, selected, history):
        pinned = recent_fonts(selected, '', history)
        with QSignalBlocker(self):
            if pinned != self._order:
                self.clear()
                if self._default_label is not None:
                    self.addItem(self._default_label, None)
                    self.insertSeparator(self.count())
                for family in pinned: self.addItem(family, family)
                if pinned: self.insertSeparator(self.count())
                for family in self._families:
                    if family not in pinned: self.addItem(family, family)
                self._order = pinned
            self.setCurrentIndex(self.findData(selected))

    def set_default_label(self, label):
        if label != self._default_label:
            self._default_label = label
            self._order = None


class PopupSlider(QWidget):
    """A slider and numeric input sharing one value and one change signal."""

    value_changed = pyqtSignal(object)

    def __init__(self, field, title, value, minimum, maximum, step, parent):
        super().__init__(parent)
        self.setObjectName(field)
        self.setFixedHeight(32)
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(12)
        self.scale = 1 if step == 1 else 100
        self.slider = QSlider(Qt.Horizontal, self)
        self.slider.setObjectName(field + '_slider')
        self.slider.setAccessibleName(title)
        self.slider.setRange(round(minimum * self.scale), round(maximum * self.scale))
        self.slider.setSingleStep(round(step * self.scale))
        self.slider.setPageStep(max(self.slider.singleStep(), (self.slider.maximum() - self.slider.minimum()) // 10))
        self.box = QSpinBox(self) if step == 1 else QDoubleSpinBox(self)
        self.box.setObjectName(field + '_value')
        self.box.setAccessibleName(title)
        self.box.setFixedSize(80, 32)
        self.box.setRange(minimum, maximum)
        self.box.setSingleStep(step)
        self.setValue(value)
        self.box.valueChanged.connect(self._changed)
        self.slider.valueChanged.connect(lambda number: self.box.setValue(number if self.scale == 1 else number / self.scale))
        row.addWidget(self.slider, 1)
        row.addWidget(self.box)

    def _changed(self, value):
        with QSignalBlocker(self.slider): self.slider.setValue(round(value * self.scale))
        self.value_changed.emit(value)

    def setValue(self, value):
        self.box.setValue(value)
        with QSignalBlocker(self.slider): self.slider.setValue(round(self.box.value() * self.scale))

    def value(self):
        return self.box.value()


def popup_heading(menu, text):
    caption = QLabel(text, menu)
    caption.setObjectName('popupHeading')
    caption.setContentsMargins(8, 4, 8, 8)
    heading = QWidgetAction(menu)
    heading.setDefaultWidget(caption)
    heading.setEnabled(False)
    menu.addAction(heading)
    return heading


class PopupColorPicker(QToolButton):
    """A theme default and one compact row of directly selectable swatches."""

    color_changed = pyqtSignal(str)

    def __init__(self, value, colors, parent, *, allow_auto=True, allow_custom=False):
        super().__init__(parent)
        self.setProperty('colorPicker', True)
        self.setCursor(Qt.PointingHandCursor)
        self.setPopupMode(QToolButton.InstantPopup)
        self.setToolButtonStyle(Qt.ToolButtonTextBesideIcon)
        self.setIconSize(QSize(28, 16))
        self.setFixedHeight(32)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        menu = QMenu(self)
        prepare_popup(menu, self.window()._popup_colors)
        self.setMenu(menu)
        self._auto_action = menu.addAction(tr('overlay.color_auto'))
        self._auto_action.setVisible(allow_auto)
        self._auto_action.setCheckable(True)
        self._auto_action.triggered.connect(lambda: self._select_color('auto'))
        swatches = QWidget(menu)
        swatches.setObjectName('popupColorSwatches')
        row = QHBoxLayout(swatches)
        row.setContentsMargins(8, 6, 8, 4)
        row.setSpacing(6)
        self._swatches = {}
        for color in colors:
            button = QToolButton(swatches)
            button.setAccessibleName(color)
            button.setCursor(Qt.PointingHandCursor)
            button.setFixedSize(26, 26)
            button.setCheckable(True)
            button.clicked.connect(lambda checked, selected=color: self._select_color(selected))
            row.addWidget(button)
            self._swatches[color] = button
        action = QWidgetAction(menu)
        action.setDefaultWidget(swatches)
        menu.addAction(action)
        self._custom = None
        if allow_custom:
            self._custom = QLineEdit(menu)
            self._custom.setObjectName('popupCustomColor')
            self._custom.setAccessibleName(tr('overlay.color_hex'))
            self._custom.setPlaceholderText('#RRGGBB')
            self._custom.setValidator(QRegExpValidator(QRegExp('#[0-9a-fA-F]{6}'), self._custom))
            self._custom.setFixedHeight(32)
            self._custom.editingFinished.connect(lambda: self._select_color(self._custom.text())
                if self._custom.hasAcceptableInput() else None)
            custom = QWidgetAction(menu)
            custom.setDefaultWidget(self._custom)
            menu.addAction(custom)
        menu.aboutToShow.connect(self._prepare_menu)
        self.set_color(value)

    def sizeHint(self):
        size = super().sizeHint()
        # Keep the auto label's width when a selected color shows only a chip.
        size.setWidth(max(size.width(), self.fontMetrics().horizontalAdvance(tr('overlay.color_auto')) + 48))
        return size

    def set_color(self, value):
        self._value = value
        self._auto_action.setChecked(value == 'auto')
        self.setText(tr('overlay.color_auto') if value == 'auto' else '')
        self.setIcon(QIcon())
        if value != 'auto':
            dpr = self.devicePixelRatioF()
            swatch = QPixmap(round(28 * dpr), round(16 * dpr))
            swatch.setDevicePixelRatio(dpr)
            swatch.fill(Qt.transparent)
            painter = QPainter(swatch)
            painter.setRenderHint(QPainter.Antialiasing)
            painter.setPen(QColor('#888888'))
            painter.setBrush(QColor(value))
            painter.drawRoundedRect(1, 1, 26, 14, 3, 3)
            painter.end()
            self.setIcon(QIcon(swatch))
        for color, button in self._swatches.items():
            button.setChecked(color.upper() == value.upper())

    def _prepare_menu(self):
        colors = self.window()._popup_colors
        style_popup(self.menu(), colors)
        if self._custom is not None: self._custom.setText(self._value)
        for color, button in self._swatches.items():
            button.setStyleSheet(f'''QToolButton {{ background: {color};
                border: 1px solid {colors['border-hover']}; border-radius: 4px; padding: 0; }}
                QToolButton:hover, QToolButton:focus {{ border: 2px solid {colors['accent']}; }}
                QToolButton:checked {{ border: 3px solid {colors['foreground']}; }}''')

    def _select_color(self, value):
        changed = value != self._value
        self.set_color(value)
        self.menu().close()
        if changed:
            self.color_changed.emit(value)


