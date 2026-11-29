"""OCR appearance beside the region, using the shared floating controls."""
from copy import deepcopy
from PyQt5.QtCore import Qt, QPoint, QSignalBlocker, pyqtSignal
from PyQt5.QtWidgets import (QApplication, QCheckBox, QGridLayout, QFrame, QHBoxLayout,
    QLabel, QPushButton, QScrollArea, QSizePolicy, QSpinBox, QVBoxLayout, QWidget)
from i18n import tr
from ocr.settings import normalize_ocr, validate_ocr
from overlay_controls import PopupComboBox, PopupColorPicker, PopupFontComboBox, PopupSlider
from overlay_style import PopupPanel, prepare_popup, style_popup


class OcrAppearance(PopupPanel):
    changed = pyqtSignal(object)
    retry_requested = pyqtSignal()
    closed = pyqtSignal()

    def __init__(self, toolbar, config, colors):
        super().__init__(toolbar, Qt.Popup)
        self.toolbar = toolbar
        self.settings = normalize_ocr(config.get('ocr'))
        self.draft = {}
        self.controls, self.rows = {}, {}
        self.setObjectName('ocrAppearance')
        self.setAttribute(Qt.WA_DeleteOnClose)
        self.setAttribute(Qt.WA_NoMouseReplay)
        prepare_popup(self, colors)
        outer = QVBoxLayout(self)
        outer.setContentsMargins(1, 8, 1, 8)
        self.scroll = QScrollArea(self)
        self.scroll.setObjectName('popupMenuScroll')
        self.scroll.setFrameShape(QFrame.NoFrame)
        self.scroll.setWidgetResizable(True)
        self.scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.content = QWidget()
        self.content.setObjectName('popupToolbarList')
        self.form = QGridLayout(self.content)
        self.form.setContentsMargins(16, 4, 16, 8)
        self.form.setVerticalSpacing(8)
        self.form.setHorizontalSpacing(16)
        self.form.setColumnStretch(1, 1)
        heading = QLabel(str(tr('ocr.adjustments')), self.content)
        heading.setObjectName('popupHeading')
        heading.setContentsMargins(0, 0, 0, 4)
        self._wide(heading)
        self._toggle('inherit', 'ocr.inherit')
        self.fallback_font = config.get('font_family','')
        fonts = PopupFontComboBox(self.settings['style']['font_family'] or self.fallback_font,
            self.settings['style']['recent_fonts'], self)
        fonts.activated.connect(lambda index: self._change('font_family', fonts.itemData(index)))
        self._row('font_family', 'ocr.font_family', fonts)
        for field, label, swatches in (
                ('color','ocr.color',['#FFFFFF','#252B3C','#AAAAAA','#FF5555','#32CD32','#FFD700','#55A0FF']),
                ('background','ocr.background',['#FFFFFF','#E2E6ED','#202020','#20242F','#000000','#302F4A'])):
            picker = PopupColorPicker(self.settings['style'][field], swatches, self,
                allow_auto=False, allow_custom=True)
            picker.color_changed.connect(lambda value, key=field: self._change(key, value))
            self._row(field, label, picker)
        for field, label, minimum in (('opacity','overlay.background_opacity',0),('window_opacity','settings.opacity',.1)):
            slider = PopupSlider(field, str(tr(label)), self.settings['style'][field], minimum, 1, .01, self)
            slider.value_changed.connect(lambda value, key=field: self._change(key,value))
            self._row(field,label,slider)
        self._choice('alignment','ocr.alignment',[(key,tr('ocr.'+key)) for key in ('top_left','top_center','top_right','center')])
        self._toggle('auto_fit','ocr.auto_fit')
        limits = QWidget(self.content)
        bounds = QHBoxLayout(limits)
        bounds.setContentsMargins(0,0,0,0)
        bounds.setSpacing(8)
        for field, label, minimum in (('min_size','ocr.min_size',6),('max_size','ocr.max_size',0)):
            if field == 'max_size': bounds.addWidget(QLabel('~',limits))
            box = QSpinBox(limits)
            box.setObjectName(field)
            box.setAccessibleName(str(tr(label)))
            box.setFixedHeight(32)
            box.setRange(minimum,100)
            box.valueChanged.connect(lambda value, key=field: self._change(key,value))
            bounds.addWidget(box,1)
            self.controls[field] = box
        self._row('font_size_range','ocr.font_size_range',limits,register=False)
        self.controls['max_size'].setToolTip(str(tr('ocr.max_size_hint')))
        self.rows['font_size_range'][0].setToolTip(str(tr('ocr.max_size_hint')))
        self._toggle('show_source','ocr.show_source')
        self.validation = QLabel(self.content)
        self.validation.setObjectName('error')
        self.validation.setWordWrap(True)
        self._wide(self.validation)
        self.validation.hide()
        self.feedback = QWidget(self.content)
        row = QHBoxLayout(self.feedback)
        row.setContentsMargins(0,0,0,0)
        self.save_error = QLabel(self.feedback)
        self.save_error.setObjectName('error')
        self.save_error.setWordWrap(True)
        retry = QPushButton(str(tr('overlay.retry_save')), self.feedback)
        retry.setFixedHeight(32)
        retry.setCursor(Qt.PointingHandCursor)
        retry.clicked.connect(self.retry_requested)
        row.addWidget(self.save_error,1)
        row.addWidget(retry)
        self._wide(self.feedback)
        self.feedback.hide()
        self.scroll.setWidget(self.content)
        outer.addWidget(self.scroll)
        self.sync(config,colors)

    def _wide(self, widget):
        self.form.addWidget(widget, self.form.rowCount(), 0, 1, 2)

    def _row(self, field, key, widget, *, register=True):
        widget.setObjectName(field)
        widget.setAccessibleName(str(tr(key)))
        widget.setFixedHeight(32)
        widget.setMinimumWidth(200)
        widget.setSizePolicy(QSizePolicy.Expanding,QSizePolicy.Fixed)
        label = QLabel(str(tr(key)), self.content)
        label.setWordWrap(True)
        row = self.form.rowCount()
        self.form.addWidget(label, row, 0)
        self.form.addWidget(widget, row, 1)
        if register: self.controls[field] = widget
        self.rows[field] = (label,widget)

    def _choice(self, field, label, options):
        box = PopupComboBox(self)
        for value,text in options: box.addItem(str(text),value)
        box.currentIndexChanged.connect(lambda: self._change(field,box.currentData()))
        self._row(field,label,box)

    def _toggle(self, field, label):
        box = QCheckBox(self.content)
        box.setCursor(Qt.PointingHandCursor)
        box.toggled.connect(lambda value: self._change(field,value))
        self._row(field,label,box)

    def _candidate(self):
        value = deepcopy(self.settings)
        value['style'].update(self.draft)
        return value

    def _change(self, field, value):
        self.draft[field] = value
        candidate = self._candidate()
        if candidate['style']['max_size'] and candidate['style']['min_size'] > candidate['style']['max_size']:
            self.validation.setText(str(tr('ocr.invalid_font_range')))
            self.validation.show()
            self.position()
            return
        validate_ocr(candidate)
        changes = {'style':dict(self.draft)}
        self.settings = candidate
        self.draft.clear()
        self.validation.hide()
        self.changed.emit(changes)
        self._render()

    def sync(self, config, colors):
        self.settings = normalize_ocr(config.get('ocr'))
        self.fallback_font = config.get('font_family','')
        style_popup(self,colors)
        candidate = self._candidate()
        for field,widget in self.controls.items():
            value = candidate['style'][field]
            with QSignalBlocker(widget):
                if isinstance(widget,QCheckBox): widget.setChecked(value)
                elif isinstance(widget,QSpinBox):
                    if not widget.hasFocus(): widget.setValue(value)
                elif isinstance(widget,PopupColorPicker): widget.set_color(value)
                elif isinstance(widget,PopupSlider):
                    if not widget.isAncestorOf(QApplication.focusWidget()): widget.setValue(value)
                elif isinstance(widget,PopupFontComboBox): widget.sync(value or self.fallback_font,candidate['style']['recent_fonts'])
                else: widget.setCurrentIndex(widget.findData(value))
        self._render()

    def _render(self):
        candidate = self._candidate()
        style = candidate['style']
        for field,row in self.rows.items():
            visible = field not in ('font_family','color','background','opacity','window_opacity') or not style['inherit']
            for widget in row: widget.setVisible(visible)
        self.controls['min_size'].setEnabled(style['auto_fit'])
        self.position()

    def position(self):
        self.ensurePolished()
        screen = QApplication.screenAt(self.toolbar.geometry().center()) or QApplication.primaryScreen()
        available = screen.availableGeometry()
        top = self.toolbar.y()
        below_y = self.toolbar.geometry().bottom()+3
        above,below = top-available.top()-2,available.bottom()-below_y+1
        size = self.content.sizeHint()
        width = min(available.width(),max(360,size.width()+18))
        height = min(size.height()+18,max(above,below))
        self.resize(width,height)
        point = self.toolbar.buttons['settings'].mapToGlobal(QPoint(0,0))
        y = below_y if below >= height else top-height-2
        self.move(max(available.left(),min(point.x(),available.right()-width+1)),
            max(available.top(),min(y,available.bottom()-height+1)))

    def saving_failed(self, message):
        self.save_error.setText(str(message))
        self.feedback.setVisible(bool(message))
        self.position()

    def mousePressEvent(self, event):
        anchor = self.toolbar.buttons['settings']
        if (event.button() == Qt.LeftButton and not self.rect().contains(event.pos())
                and anchor.rect().contains(anchor.mapFromGlobal(event.globalPos()))):
            self.close()
            event.accept()
        else: super().mousePressEvent(event)

    def hideEvent(self, event):
        self.closed.emit()
        super().hideEvent(event)
