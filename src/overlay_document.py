"""Selectable subtitle document and inline translation editing."""
import re
from math import ceil, floor

from PIL import Image, ImageFilter

from PyQt5.QtCore import Qt, QPointF, QRectF, QCoreApplication, QTimer, pyqtSignal
from PyQt5.QtGui import (QColor, QFont, QImage, QKeySequence, QPainter, QPalette, QPen, QPixmap,
                        QTextBlockFormat, QTextCharFormat, QTextCursor, QTextOption, QTextFormat,
                        QInputMethodEvent, QTextLayout, QTextLine, QTransform)
from PyQt5.QtWidgets import QApplication, QGraphicsDropShadowEffect, QTextEdit, QFrame, QMenu, QWidget
from application_paths import DEFAULT_FONT_FAMILY
from fonts.native import resolve_font_family
from overlay_word_selection import chinese_word_span, prepare_word_selection


class LayeredTextShadowEffect(QGraphicsDropShadowEffect):
    """Gaussian text-shadow layers, with the sharp source painted only once.

    Qt's native drop-shadow blur develops a coarse edge when repeatedly drawn.
    Match CSS text-shadow instead: sigma is half the blur length, and repeated
    shadows accumulate alpha before the unmodified text is drawn on top.
    """

    def __init__(self, parent=None):
        super().__init__(parent)
        self._strength = 0
        self._blur_key = None
        self._blurred_alpha = None
        self._shadow_key = None
        self._shadow_pixmap = None

    def setStrength(self, strength):
        strength = max(0, int(strength))
        if strength != self._strength:
            self._strength = strength
            self.update()

    def strength(self):
        return self._strength

    def boundingRectFor(self, rect):
        margin = ceil(self.blurRadius() * 1.5)
        return rect.adjusted(-margin, -margin, margin, margin)

    def draw(self, painter):
        source, offset = self.sourcePixmap(Qt.DeviceCoordinates,
                                          self.PadToEffectiveBoundingRect)
        if source.isNull():
            return
        dpr = source.devicePixelRatioF()
        blur_key = (source.cacheKey(), self.blurRadius(), dpr)
        if blur_key != self._blur_key:
            image = source.toImage().convertToFormat(QImage.Format_RGBA8888)
            pixels = image.constBits()
            pixels.setsize(image.byteCount())
            rgba = Image.frombytes('RGBA', (image.width(), image.height()),
                                   bytes(pixels), 'raw', 'RGBA', image.bytesPerLine())
            self._blurred_alpha = rgba.getchannel('A').filter(
                ImageFilter.GaussianBlur(self.blurRadius() * dpr / 2))
            self._blur_key = blur_key
        shadow_key = (blur_key, self._strength, self.color().rgba())
        if shadow_key != self._shadow_key:
            color = self.color()
            opacity = color.alphaF()
            # Source-over compositing of N identical shadow layers, computed
            # once so strength cannot thicken the foreground's antialiasing.
            alpha = self._blurred_alpha.point([
                round(255 * (1 - (1 - value / 255 * opacity) ** self._strength))
                for value in range(256)])
            shadow = Image.new('RGBA', alpha.size, color.getRgb())
            shadow.putalpha(alpha)
            pixels = shadow.tobytes()
            image = QImage(pixels, shadow.width, shadow.height, shadow.width * 4,
                           QImage.Format_RGBA8888).copy()
            self._shadow_pixmap = QPixmap.fromImage(image)
            self._shadow_pixmap.setDevicePixelRatio(dpr)
            self._shadow_key = shadow_key
        painter.save()
        painter.setWorldTransform(QTransform())
        painter.drawPixmap(offset, self._shadow_pixmap)
        painter.drawPixmap(offset, source)
        painter.restore()


class EditCaret(QWidget):
    """Keep the insertion point above the viewport's text-shadow effect."""

    def __init__(self, editor):
        super().__init__(editor)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)
        self.setFocusPolicy(Qt.NoFocus)
        self.hide()

    def paintEvent(self, event):
        color = self.parentWidget()._text_color
        edge = QColor(Qt.black if color.lightnessF() > .5 else Qt.white)
        painter = QPainter(self)
        painter.fillRect(self.rect(), edge)
        painter.fillRect(self.rect().adjusted(1, 1, -1, -1), color)


class OverlayDocument(QTextEdit):
    """Reading and editing share one document, font, layout and scroll position.

    Only the active translation run is writable. All positions are Qt UTF-16
    offsets so original text, names and other choices survive edits and IME.
    """
    blank_pressed = pyqtSignal(object)
    pointer_moved = pyqtSignal()
    EFFECT_MARGIN = 5
    SHADOW_RADIUS_RATIO = .2

    def __init__(self, text='', parent=None):
        super().__init__(parent)
        self._text, self._original = '', ''
        self._runs, self._ranges = [], {}
        self.fonts = None
        self.font_game_id = ''
        self.source_typography = {}
        self.source_runs = []
        self._edit_range = None
        self._caption_layout = False
        self._comparison_labels = ('', '')
        self._label_ranges = []
        self._original_range = None
        self._label_color = QColor('#929aad')
        self._outline_width, self._shadow = 0, 0
        self._outline_color = QColor('#000000')
        self._text_color = QColor('#ffffff')
        self._font_size, self._font_family, self._font_bold = 22, DEFAULT_FONT_FAMILY, False
        self._scroll_offset = 0
        self._line_ink_key = None
        self._line_inks = {}
        self._selection_paint_key = None
        self._selection_backgrounds = {}
        self._edit_caret = EditCaret(self)
        self._caret_timer = QTimer(self)
        self._caret_timer.timeout.connect(self._blink_caret)
        # Qt's native caret uses destination inversion, which disappears in
        # the transparent source pixmap used by the text-shadow effect.
        self.setCursorWidth(0)
        self._selection_focus_timer = QTimer(self)
        self._selection_focus_timer.setSingleShot(True)
        self._selection_focus_timer.timeout.connect(self._clear_selection_if_outside)
        QApplication.instance().focusWindowChanged.connect(self._queue_selection_focus_check)
        self.setObjectName('overlayText')
        self.setFrameShape(QFrame.NoFrame)
        self.setAcceptRichText(False)
        self.setAcceptDrops(False)
        self.setReadOnly(True)
        colors = self.palette()
        colors.setColor(QPalette.Highlight, Qt.transparent)
        colors.setColor(QPalette.HighlightedText, colors.color(QPalette.Active, QPalette.HighlightedText))
        self.setPalette(colors)
        self.setMouseTracking(True)
        self.viewport().setMouseTracking(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setWordWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        self.setStyleSheet('QTextEdit#overlayText { background: transparent; border: none; padding: 0; }')
        self._shadow_effect = LayeredTextShadowEffect(self.viewport())
        self._shadow_effect.setColor(QColor(0, 0, 0))
        self._shadow_effect.setOffset(0, 0)
        self._shadow_effect.setEnabled(False)
        self.viewport().setGraphicsEffect(self._shadow_effect)
        # Keep effect padding independent of strength so the slider cannot
        # move the text while the centered glow becomes denser.
        self.document().setDocumentMargin(self.EFFECT_MARGIN)
        self.document().contentsChange.connect(self._contents_changed)
        self.cursorPositionChanged.connect(self._sync_edit_cursor)
        self.selectionChanged.connect(self._sync_edit_cursor)
        self.verticalScrollBar().valueChanged.connect(self._position_caret)
        self.horizontalScrollBar().valueChanged.connect(self._position_caret)
        self._update_font()
        self.setText(text)

    def _update_font(self):
        font = QFont(self._font_family, self._font_size,
                     QFont.Bold if self._font_bold else QFont.Normal)
        font = resolve_font_family(font)
        self.setFont(font)
        self.document().setDefaultFont(font)
        if self.fonts is not None:
            self.fonts.default_font = QFont(font)
        # CSS em uses the rendered font size in pixels, not Qt point sizes.
        font_pixels = font.pointSizeF() * self.logicalDpiY() / 72
        radius = max(1., font_pixels * self.SHADOW_RADIUS_RATIO)
        self._shadow_effect.setBlurRadius(radius)
        # QTextEdit clips its viewport's effect at the outer widget boundary.
        # Reserve the Gaussian tail inside that boundary, even at 100 pt.
        # Viewport margins leave the document's edit/undo history untouched.
        self._effect_padding = max(0, ceil(radius * 2) - self.EFFECT_MARGIN)
        self.fit_vertical_effects()
        self._sync_edit_cursor()

    def minimum_text_height(self, preferred_effects=False):
        document = self.document()
        block = document.firstBlock()
        document.documentLayout().blockBoundingRect(block)
        line = block.layout().lineAt(0)
        return ceil(max(self.fontMetrics().height(), line.y() + line.height())
                    + document.documentMargin() * 2 - self._line_bottom_trim(block, 0)
                    ) + (self._effect_padding * 2 if preferred_effects else 0)

    def _line_ink_bounds(self, block, index):
        """Cache the rendered glyph bounds shared by padding and the caret."""
        document = self.document()
        dpr = self.devicePixelRatioF()
        key = (document.revision(), document.textWidth(), document.defaultFont().key(), dpr)
        if key != self._line_ink_key:
            self._line_ink_key = key
            self._line_inks.clear()
        line_key = (block.position(), index)
        if line_key not in self._line_inks:
            origin = document.documentLayout().blockBoundingRect(block).topLeft()
            layout = block.layout()
            if not layout.lineCount():
                # Font changes can defer shaping until the next width layout.
                return None
            line = layout.lineAt(index if index >= 0 else layout.lineCount() + index)
            rect = line.naturalTextRect().translated(origin)
            # Paint this shaped line so fallback fonts and mixed formats match
            # the editor without collecting ink from neighboring lines.
            margin = self.EFFECT_MARGIN
            sample_rect = rect.adjusted(-margin, -margin, margin, margin)
            image = QImage(max(1, ceil(sample_rect.width() * dpr)),
                           max(1, ceil(sample_rect.height() * dpr)), QImage.Format_RGBA8888)
            image.setDevicePixelRatio(dpr)
            image.fill(Qt.transparent)
            painter = QPainter(image)
            painter.translate(-sample_rect.topLeft())
            line.draw(painter, origin)
            painter.end()
            pixels = image.constBits()
            pixels.setsize(image.byteCount())
            bounds = Image.frombytes('RGBA', (image.width(), image.height()), bytes(pixels),
                                     'raw', 'RGBA', image.bytesPerLine()).getchannel('A').getbbox()
            ink = None
            if bounds:
                ink = QRectF(sample_rect.x() + bounds[0] / dpr,
                             sample_rect.y() + bounds[1] / dpr,
                             (bounds[2] - bounds[0]) / dpr,
                             (bounds[3] - bounds[1]) / dpr)
            self._line_inks[line_key] = ink
        return self._line_inks[line_key]

    def set_caption_layout(self, enabled):
        self._caption_layout = enabled

    def _line_bottom_trim(self, block, index):
        """Remove only the excess bottom whitespace of the shaped glyphs."""
        # Use line boxes when reading successive captions. Their height and
        # baseline should not depend on the ink in any particular sentence.
        if self._caption_layout and self._edit_range is None:
            return 0
        ink = self._line_ink_bounds(block, index)
        if ink is None:
            return 0
        layout = block.layout()
        line = layout.lineAt(index if index >= 0 else layout.lineCount() + index)
        rect = line.naturalTextRect().translated(
            self.document().documentLayout().blockBoundingRect(block).topLeft())
        top = max(0, ink.top() - rect.top())
        bottom = ink.bottom() - rect.top()
        return max(0, floor(rect.height() - bottom - top))

    def _last_line_bottom_trim(self):
        document = self.document()
        block = document.lastBlock()
        return self._line_bottom_trim(block, -1)

    def fit_vertical_effects(self, available_height=None):
        """Let a manually compact viewport trade shadow space for a full line."""
        padding = self._effect_padding
        vertical = padding if available_height is None else min(
            padding, max(0, (available_height - self.minimum_text_height()) // 2))
        # Keep the full line box available to Qt's cursor/scroll handling;
        # its unused descent can extend below the visible widget boundary.
        self.setViewportMargins(padding, vertical, padding, vertical - self._last_line_bottom_trim())
        self._position_caret()

    def set_font_size(self, size):
        self._font_size = size
        self._update_font()

    def set_font_family(self, family):
        self._font_family = family
        self._update_font()

    def set_font_bold(self, bold):
        self._font_bold = bold
        self._update_font()

    def set_text_color(self, color):
        self._text_color = QColor(color)
        colors = self.palette()
        colors.setColor(QPalette.Text, self._text_color)
        self.setPalette(colors)
        self.setStyleSheet(f'QTextEdit#overlayText {{ color: {self._text_color.name()}; background: transparent; border: none; padding: 0; }}')
        self._edit_caret.update()
        self.viewport().update()

    def set_effects(self, outline, outline_color, shadow, shadow_color=None):
        self._outline_width, self._outline_color, self._shadow = outline, QColor(outline_color), shadow
        if shadow_color is not None:
            self._shadow_effect.setColor(QColor(shadow_color))
        self._shadow_effect.setStrength(shadow)
        self._shadow_effect.setEnabled(bool(shadow))
        # Extra selections style text without changing content or undo history.
        selections = []
        body_ranges = []
        previous = 0
        for start, end in self._label_ranges:
            body_ranges.append((previous, start))
            previous = end
        body_ranges.append((previous, self.document().characterCount() - 1))
        for start, end in body_ranges:
            if start == end:
                continue
            selection = QTextEdit.ExtraSelection()
            selection.cursor = QTextCursor(self.document())
            selection.cursor.setPosition(start)
            selection.cursor.setPosition(end, QTextCursor.KeepAnchor)
            selection.format.setTextOutline(QPen(self._outline_color, outline) if outline else QPen(Qt.NoPen))
            selections.append(selection)
        if self._original_range:
            original = QTextEdit.ExtraSelection()
            original.cursor = QTextCursor(self.document())
            original.cursor.setPosition(self._original_range[0])
            original.cursor.setPosition(self._original_range[1], QTextCursor.KeepAnchor)
            # Keep custom subtitle colors while giving the source a quieter
            # tone. Extra selections preserve the active edit's undo history.
            color = QColor.fromRgbF(*(
                foreground * .65 + muted * .35
                for foreground, muted in zip(self._text_color.getRgbF()[:3], self._label_color.getRgbF()[:3])))
            original.format.setForeground(color)
            selections.append(original)
        for start, end in self._label_ranges:
            label = QTextEdit.ExtraSelection()
            label.cursor = QTextCursor(self.document())
            label.cursor.setPosition(start)
            label.cursor.setPosition(end, QTextCursor.KeepAnchor)
            label.format.setForeground(self._label_color)
            label.format.setTextOutline(QPen(Qt.NoPen))
            selections.append(label)
        self.setExtraSelections(selections)
        self.viewport().update()

    def set_comparison_labels(self, original, translation):
        labels = (original, translation)
        if labels != self._comparison_labels:
            self._comparison_labels = labels
            if self._edit_range is None:
                self._compose()

    def set_label_color(self, color):
        self._label_color = QColor(color)
        self.set_effects(self._outline_width, self._outline_color, self._shadow)

    @property
    def original_text(self):
        return self._original

    @original_text.setter
    def original_text(self, value):
        if value != self._original and self._edit_range is None:
            self._original = value
            self._compose()

    def text(self):
        return self._text

    def setText(self, text):
        self.set_runs([{'text': str(text)}])

    def set_runs(self, runs):
        if self._edit_range is not None or runs == self._runs:
            return
        self._runs = runs
        self._text = '\n'.join(run.get('prefix', '') + run['text'] for run in runs)
        self._compose()

    def configure_fonts(self, fonts, config):
        replaced = self.fonts is not fonts
        self.fonts = fonts
        changed = fonts.configure(config)
        if (replaced or changed) and self._edit_range is None:
            self._compose()

    def _insert_display(self, cursor, text, italic=False):
        # Only formatter b/i markup is interpreted. HTML-looking game text
        # cannot become links or images.
        fmt = QTextCharFormat()
        fmt.setFontItalic(italic)
        for part in re.split(r'(</?[bi]>|<div style=\'font-weight: 900;\'>|</div>)', text):
            if part in ('<i>', '</i>'):
                fmt.setFontItalic(part == '<i>')
            elif part not in ('<b>', '</b>', "<div style='font-weight: 900;'>", '</div>'):
                cursor.insertText(part, fmt)

    def _caption_font(self, cursor, text, typography, spans=(), *, italic=False, **options):
        if cursor is None:
            self.fonts.formats(text, typography, spans, **options)
        else:
            self.fonts.insert(cursor, text, typography, spans, italic=italic, **options)

    def _source_fonts(self, cursor, original, runs, typography, game_id):
        if not runs:
            self._caption_font(cursor, original, typography, typography.get('spans', ()),
                               game_id=game_id, original=True)
            return
        for index, run in enumerate(runs):
            if index and cursor is not None:
                cursor.insertText('\n', QTextCharFormat())
            self._caption_font(cursor, run.get('prefix', ''), {'font':run.get('typography', {}).get('speaker_font')},
                               game_id=game_id, original=True)
            self._caption_font(cursor, run['text'], run.get('typography'), run.get('style_spans', ()),
                               game_id=game_id, original=True)

    def _caption_prefix(self, cursor, run, game_id):
        prefix = run.get('prefix', '')
        if run.get('speaker') and prefix:
            self._caption_font(cursor, prefix, {'font':run.get('typography', {}).get('speaker_font')},
                               game_id=run.get('game_id', game_id))
        elif cursor is not None:
            cursor.insertText(prefix, QTextCharFormat())

    def _caption_body(self, cursor, run, game_id):
        self._caption_font(cursor, run['text'], run.get('typography'), run.get('style_spans', ()),
                           game_id=run.get('game_id', game_id), italic=run.get('italic', False))

    def prepare_caption_fonts(self, runs, original, source_runs, source_typography, game_id):
        if original:
            self._source_fonts(None, original, source_runs, source_typography, game_id)
        for run in runs:
            self._caption_prefix(None, run, game_id)
            self._caption_body(None, run, game_id)

    def _compose(self):
        self._label_ranges = []
        self._original_range = None
        self.clear()
        cursor = QTextCursor(self.document())
        cursor.setBlockFormat(QTextBlockFormat())
        if self._original:
            self._insert_label(cursor, self._comparison_labels[0])
            original_format = QTextCharFormat()
            original_format.setProperty(QTextFormat.FontSizeAdjustment, -1)
            cursor.setBlockCharFormat(original_format)
            start = cursor.position()
            if self.fonts is not None and self.fonts.settings.get('enabled'):
                self._source_fonts(cursor, self._original, self.source_runs, self.source_typography, self.font_game_id)
            else:
                cursor.insertText(self._original, original_format)
            self._original_range = (start, cursor.position())
            cursor.insertBlock(QTextBlockFormat(), QTextCharFormat())
            self._insert_label(cursor, self._comparison_labels[1], section_gap=True)
        self._ranges = {}
        for i, run in enumerate(self._runs):
            if i:
                cursor.insertText('\n', QTextCharFormat())
            adapted = self.fonts is not None and self.fonts.settings.get('enabled')
            if adapted:
                self._caption_prefix(cursor, run, self.font_game_id)
            else:
                cursor.insertText(run.get('prefix', ''), QTextCharFormat())
            start = cursor.position()
            if adapted:
                self._caption_body(cursor, run, self.font_game_id)
            else:
                self._insert_display(cursor, run['text'], run.get('italic', False))
            if run.get('key') is not None:
                self._ranges[tuple(run['key'])] = (start, cursor.position())
        self.document().clearUndoRedoStacks()
        self.setTextCursor(QTextCursor(self.document()))
        self.verticalScrollBar().setValue(0)
        self.set_effects(self._outline_width, self._outline_color, self._shadow)

        prepare_word_selection(self.document().toPlainText())

    def _insert_label(self, cursor, text, section_gap=False):
        if not text:
            return
        block = QTextBlockFormat()
        block.setTopMargin(12 if section_gap else 0)
        block.setBottomMargin(4)
        cursor.setBlockFormat(block)
        start = cursor.position()
        fmt = QTextCharFormat()
        # These are interface labels rather than subtitle text. A stable small
        # size keeps them quiet when the user increases the reading font.
        fmt.setFontPointSize(9.5)
        fmt.setFontWeight(QFont.Normal)
        cursor.setBlockCharFormat(fmt)
        cursor.insertText(text, fmt)
        self._label_ranges.append((start, cursor.position()))
        # A separate paragraph keeps every body line and choice aligned, even
        # when a translated label wraps in a narrow subtitle window.
        cursor.insertBlock(QTextBlockFormat(), QTextCharFormat())

    def _sync_edit_cursor(self):
        cursor = self.textCursor()
        writable = (self._edit_range is not None and not cursor.hasSelection()
                    and self._edit_range[0] <= cursor.position() <= self._edit_range[1])
        self._caret_timer.stop()
        visible = writable and self.hasFocus() and self.isVisible()
        self._edit_caret.setVisible(visible)
        if visible:
            self._position_caret()
            self._edit_caret.raise_()
            flash_time = QApplication.cursorFlashTime()
            if flash_time > 0:
                self._caret_timer.start(max(1, flash_time // 2))

    def _position_caret(self):
        rect = self.cursorRect()
        cursor = self.textCursor()
        block = cursor.block()
        origin = self.document().documentLayout().blockBoundingRect(block).topLeft()
        line = block.layout().lineForTextPosition(cursor.positionInBlock())
        if line.isValid():
            baseline = origin.y() + line.y() + line.ascent()
            top, bottom = baseline - self.fontMetrics().capHeight(), baseline
            ink = self._line_ink_bounds(block, line.lineNumber())
            if ink is not None:
                top, bottom = min(top, ink.top()), max(bottom, ink.bottom())
            # Match the visible letters rather than Qt's full line box, whose
            # unused descent otherwise leaves the caret below CJK text.
            scroll = self.verticalScrollBar().value()
            rect.setTop(floor(top - scroll))
            rect.setBottom(ceil(bottom - scroll) - 1)
        rect.setWidth(max(2, min(4, round(self.fontMetrics().height() / 20))) + 2)
        rect = rect.intersected(self.viewport().rect())
        rect.moveTopLeft(self.viewport().mapTo(self, rect.topLeft()))
        self._edit_caret.setGeometry(rect)

    def _blink_caret(self):
        self._edit_caret.setVisible(self._edit_caret.isHidden())

    def focusInEvent(self, event):
        super().focusInEvent(event)
        self._sync_edit_cursor()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._position_caret()

    def hideEvent(self, event):
        self._caret_timer.stop()
        self._edit_caret.hide()
        super().hideEvent(event)

    def clear_selection(self):
        cursor = self.textCursor()
        if cursor.hasSelection():
            horizontal = self.horizontalScrollBar().value()
            vertical = self.verticalScrollBar().value()
            cursor.clearSelection()
            self.setTextCursor(cursor)
            self.horizontalScrollBar().setValue(horizontal)
            self.verticalScrollBar().setValue(vertical)

    def _queue_selection_focus_check(self, _window=None):
        if self.textCursor().hasSelection():
            self._selection_focus_timer.start(0)

    def _clear_selection_if_outside(self):
        active = QApplication.activePopupWidget() or QApplication.activeWindow()
        owner = self.window()
        # Popups and the toolbar are separate native windows, so walk their
        # widget parents instead of using isAncestorOf's window boundary.
        while active is not None:
            if active is owner:
                return
            active = active.parentWidget()
        self.clear_selection()

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self._sync_edit_cursor()
        self._queue_selection_focus_check()

    def _selection_background(self, block, line, origin, start, end, color):
        """Keep Qt's shaped selection spans with equal space above/below ink."""
        rect = line.naturalTextRect().translated(origin)
        margin = self.EFFECT_MARGIN
        sample_rect = rect.adjusted(-margin, -margin, margin, margin)
        dpr = self.devicePixelRatioF()
        image = QImage(max(1, ceil(sample_rect.width() * dpr)),
                       max(1, ceil(sample_rect.height() * dpr)), QImage.Format_RGBA8888)
        image.setDevicePixelRatio(dpr)
        hidden = QTextLayout.FormatRange()
        hidden.start, hidden.length = 0, block.length()
        hidden.format.setForeground(QColor(Qt.transparent))
        hidden.format.setBackground(QColor(Qt.transparent))
        selected = QTextLayout.FormatRange()
        selected.start, selected.length = start - block.position(), end - start
        bounds = []
        for background in (False, True):
            image.fill(Qt.transparent)
            selected.format.setForeground(QColor(Qt.transparent) if background else QColor(Qt.black))
            selected.format.setBackground(color if background else QColor(Qt.transparent))
            painter = QPainter(image)
            painter.translate(-sample_rect.topLeft())
            painter.setClipRect(rect)
            layout = block.layout()
            layout.draw(painter, origin - layout.position(), [hidden, selected])
            painter.end()
            pixels = image.constBits()
            pixels.setsize(image.byteCount())
            bounds.append(Image.frombytes('RGBA', (image.width(), image.height()), bytes(pixels),
                'raw', 'RGBA', image.bytesPerLine()).getchannel('A').getbbox())
        ink, highlight = bounds
        point = sample_rect.topLeft()
        if ink and highlight:
            padding = max(0, min(ink[1] - highlight[1], highlight[3] - ink[3]))
            top, bottom = ink[1] - padding, ink[3] + padding
            image = image.copy(0, top, image.width(), bottom - top)
            point += QPointF(0, top / dpr)
        return image, point

    def paintEvent(self, event):
        cursor = self.textCursor()
        if cursor.hasSelection():
            document = self.document()
            start, end = cursor.selectionStart(), cursor.selectionEnd()
            color = QApplication.palette().color(QPalette.Active, QPalette.Highlight)
            key = (document.revision(), document.textWidth(), document.defaultFont().key(),
                   self.devicePixelRatioF(), start, end, color.rgba())
            if key != self._selection_paint_key:
                self._selection_paint_key = key
                self._selection_backgrounds.clear()
            offset = QPointF(self.horizontalScrollBar().value(), self.verticalScrollBar().value())
            visible = QRectF(self.viewport().rect()).translated(offset)
            painter = QPainter(self.viewport())
            painter.translate(-offset)
            block = document.findBlock(start)
            while block.isValid() and block.position() < end:
                block_rect = document.documentLayout().blockBoundingRect(block)
                if block_rect.top() > visible.bottom():
                    break
                if block_rect.intersects(visible):
                    layout = block.layout()
                    for index in range(layout.lineCount()):
                        line = layout.lineAt(index)
                        left = max(start, block.position() + line.textStart())
                        right = min(end, block.position() + line.textStart() + line.textLength())
                        if left >= right or not line.naturalTextRect().translated(block_rect.topLeft()).intersects(visible):
                            continue
                        line_key = (block.position(), index)
                        if line_key not in self._selection_backgrounds:
                            self._selection_backgrounds[line_key] = self._selection_background(
                                block, line, block_rect.topLeft(), left, right, color)
                        background, point = self._selection_backgrounds[line_key]
                        painter.drawImage(point, background)
                block = block.next()
            painter.end()
        # Qt retains text selection, clipboard, IME and caret handling. Only
        # the native full-line highlight background is transparent.
        super().paintEvent(event)

    def begin_edit(self, key, text):
        bounds = self._ranges.get(tuple(key))
        if bounds is None:
            # An untranslated entry has no displayed run yet. Keep any other
            # entries visible while adding its inline insertion point.
            runs = self._runs if self._ranges else []
            self.set_runs([*runs, {'text': text, 'key': key}])
            bounds = self._ranges[tuple(key)]
        self._edit_range = list(bounds)
        self.setReadOnly(False)
        self.setPlainText(text)
        self.document().clearUndoRedoStacks()
        self.moveCursor(QTextCursor.End)
        self._sync_edit_cursor()

    def end_edit(self):
        self._edit_range = None
        self.setReadOnly(True)
        self._sync_edit_cursor()
        self._compose()

    def toPlainText(self):
        if self._edit_range is None:
            return super().toPlainText()
        cursor = QTextCursor(self.document())
        cursor.setPosition(self._edit_range[0])
        cursor.setPosition(self._edit_range[1], QTextCursor.KeepAnchor)
        return cursor.selectedText().replace('\u2029', '\n')

    def setPlainText(self, text):
        if self._edit_range is None:
            return super().setPlainText(text)
        cursor = QTextCursor(self.document())
        cursor.setPosition(self._edit_range[0])
        cursor.setPosition(self._edit_range[1], QTextCursor.KeepAnchor)
        cursor.insertText(text, QTextCharFormat())
        self.setTextCursor(cursor)

    def _contents_changed(self, position, removed, added):
        if self._edit_range is not None:
            self._edit_range[1] += added - removed
            self.set_effects(self._outline_width, self._outline_color, self._shadow)

    def _prepare_edit(self):
        if self.isReadOnly() or self._edit_range is None:
            return False
        start, end = self._edit_range
        cursor = self.textCursor()
        if cursor.selectionEnd() < start or cursor.selectionStart() > end:
            return False
        left, right = max(start, cursor.selectionStart()), min(end, cursor.selectionEnd())
        cursor.setPosition(left)
        cursor.setPosition(right, QTextCursor.KeepAnchor)
        self.setTextCursor(cursor)
        if not cursor.hasSelection() and cursor.position() == start:
            self.setCurrentCharFormat(QTextCharFormat())
        return True

    def moveCursor(self, operation, mode=QTextCursor.MoveAnchor):
        if self._edit_range is not None and operation in (QTextCursor.Start, QTextCursor.End):
            cursor = self.textCursor()
            cursor.setPosition(self._edit_range[operation == QTextCursor.End], mode)
            self.setTextCursor(cursor)
        else:
            super().moveCursor(operation, mode)

    def selectAll(self):
        if self._edit_range is None:
            return super().selectAll()
        self.moveCursor(QTextCursor.Start)
        self.moveCursor(QTextCursor.End, QTextCursor.KeepAnchor)

    def cut(self):
        if self._prepare_edit():
            super().cut()

    def insertPlainText(self, text):
        if self._prepare_edit():
            super().insertPlainText(text)

    def insertFromMimeData(self, source):
        self.insertPlainText(source.text())

    def keyPressEvent(self, event):
        if self.isReadOnly():
            return super().keyPressEvent(event)
        if event.matches(QKeySequence.SelectAll):
            self.selectAll()
            return
        if event.matches(QKeySequence.Copy):
            self.copy()
            return
        if event.matches(QKeySequence.Cut):
            self.cut()
            return
        if event.key() in (Qt.Key_Left, Qt.Key_Right, Qt.Key_Up, Qt.Key_Down, Qt.Key_Home,
                           Qt.Key_End, Qt.Key_PageUp, Qt.Key_PageDown, Qt.Key_Shift, Qt.Key_Control):
            return super().keyPressEvent(event)
        if not self._prepare_edit():
            return
        if event.key() in (Qt.Key_Backspace, Qt.Key_Delete):
            cursor = self.textCursor()
            if not cursor.hasSelection():
                backward = event.key() == Qt.Key_Backspace
                word = bool(event.modifiers() & Qt.ControlModifier)
                operation = (QTextCursor.PreviousWord if word else QTextCursor.PreviousCharacter) if backward else (
                    QTextCursor.NextWord if word else QTextCursor.NextCharacter)
                cursor.movePosition(operation, QTextCursor.KeepAnchor)
                self.setTextCursor(cursor)
                self._prepare_edit()
            self.textCursor().removeSelectedText()
            return
        super().keyPressEvent(event)

    def inputMethodEvent(self, event):
        if not self._prepare_edit():
            return
        start, end = self._edit_range
        position = self.textCursor().position()
        replace_start = min(end - position, max(start - position, event.replacementStart()))
        replace_length = min(event.replacementLength(), end - position - replace_start)
        bounded = QInputMethodEvent(event.preeditString(), event.attributes())
        bounded.setCommitString(event.commitString(), replace_start, max(0, replace_length))
        super().inputMethodEvent(bounded)
        self._sync_edit_cursor()

    def contextMenuEvent(self, event):
        menu = QMenu(self)
        translate = lambda text: QCoreApplication.translate('QWidgetTextControl', text)
        menu.addAction(translate('&Copy'), self.copy).setEnabled(self.textCursor().hasSelection())
        if not self.isReadOnly():
            menu.addAction(translate('Cu&t'), self.cut)
            menu.addAction(translate('&Paste'), self.paste)
            menu.addAction(translate('&Undo'), self.undo).setEnabled(self.document().isUndoAvailable())
            menu.addAction(translate('&Redo'), self.redo).setEnabled(self.document().isRedoAvailable())
        menu.addAction(translate('Select All'), self.selectAll)
        menu.exec_(event.globalPos())
        menu.deleteLater()

    def contains_text(self, point):
        """Shaped line bounds include spaces, unlike a glyph-pixel hit test."""
        pos = QPointF(point) + QPointF(0, self.verticalScrollBar().value())
        block = self.document().findBlock(self.cursorForPosition(point).position())
        layout = block.layout()
        origin = self.document().documentLayout().blockBoundingRect(block).topLeft()
        return any(layout.lineAt(i).naturalTextRect().translated(origin).contains(pos)
                   for i in range(layout.lineCount()))

    def contains_glyph(self, point):
        """Return whether the viewport pixel under point is painted by text."""
        if not self.viewport().rect().contains(point):
            return False
        dpr = self.devicePixelRatioF()
        extent = max(1, int(dpr + .999))
        sample = QImage(extent, extent, QImage.Format_ARGB32_Premultiplied)
        sample.setDevicePixelRatio(dpr)
        sample.fill(Qt.transparent)
        document_point = QPointF(
            point.x() + self.horizontalScrollBar().value(),
            point.y() + self.verticalScrollBar().value(),
        )
        painter = QPainter(sample)
        painter.translate(-document_point)
        self.document().drawContents(
            painter,
            QRectF(document_point.x(), document_point.y(), 1, 1),
        )
        painter.end()
        return any(
            sample.pixelColor(x, y).alpha()
            for y in range(sample.height())
            for x in range(sample.width())
        )

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton and not self.contains_text(event.pos()):
            self.clear_selection()
            self.blank_pressed.emit(event)
            event.accept()
            return
        super().mousePressEvent(event)
        self._sync_edit_cursor()

    def mouseDoubleClickEvent(self, event):
        if self.contains_text(event.pos()):
            super().mouseDoubleClickEvent(event)
            if event.button() == Qt.LeftButton:
                block = self.document().findBlock(self.cursorForPosition(event.pos()).position())
                origin = self.document().documentLayout().blockBoundingRect(block).topLeft()
                point = QPointF(event.pos()) + QPointF(0, self.verticalScrollBar().value()) - origin
                layout = block.layout()
                for index in range(layout.lineCount()):
                    line = layout.lineAt(index)
                    if line.naturalTextRect().contains(point):
                        # CursorOnCharacter chooses the glyph under either half
                        # of the mouse, rather than the nearest insertion gap.
                        position = line.xToCursor(point.x(), QTextLine.CursorOnCharacter)
                        span = chinese_word_span(block.text(), position, self.textCursor().selectedText())
                        if span is not None:
                            cursor = QTextCursor(block)
                            cursor.setPosition(block.position() + span[0])
                            cursor.setPosition(block.position() + span[1], QTextCursor.KeepAnchor)
                            self.setTextCursor(cursor)
                        break
        else:
            self.mousePressEvent(event)

    def mouseMoveEvent(self, event):
        super().mouseMoveEvent(event)
        self.viewport().setCursor(Qt.IBeamCursor if self.contains_text(event.pos()) else Qt.OpenHandCursor)
        self.pointer_moved.emit()

    def set_scroll_offset(self, value):
        self._scroll_offset = value
        self.verticalScrollBar().setValue(value)

    def set_screen_text_mode(self, enabled):
        pass  # QTextDocument handles shaping and wrapping for every script.

    def _get_text_layout(self, preferred_effects=False, widget_width=None):
        margins = self.viewportMargins()
        text_width = self.viewport().width() if widget_width is None else max(
            1, widget_width - margins.left() - margins.right())
        self.document().setTextWidth(text_width)
        vertical_padding = (self._effect_padding * 2 - self._last_line_bottom_trim()
                            if preferred_effects else margins.top() + margins.bottom())
        return self.document(), ceil(self.document().size().height()
                                     + vertical_padding)
