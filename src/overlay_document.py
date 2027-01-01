"""Selectable subtitle document and inline translation editing."""
import re
from time import perf_counter
from math import ceil, floor

from PIL import Image, ImageFilter

from PyQt5.QtCore import Qt, QPointF, QRectF, QCoreApplication, QTimer, pyqtSignal
from PyQt5.QtGui import (QAbstractTextDocumentLayout, QColor, QFont, QFontInfo, QImage, QKeySequence, QPainter, QPalette, QPen, QPixmap,
                        QTextBlockFormat, QTextCharFormat, QTextCursor, QTextOption, QTextFormat,
                        QInputMethodEvent, QTextLayout, QTextLine, QTransform)
from PyQt5.QtWidgets import QApplication, QGraphicsDropShadowEffect, QTextEdit, QFrame, QMenu, QWidget
from application_paths import DEFAULT_FONT_FAMILY
from desktop_runtime.latest_display import caption_font_continues
from fonts.native import resolve_font_family, shaping_fragments
from overlay_word_selection import chinese_word_span
from renpylens_sdk.typography import checked_spans


DISPLAY_MARKUP = re.compile(r"(</?[bi]>|<div style='font-weight: 900;'>|</div>)")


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
        self._source_id = self._alpha_mask = None
        self._shadow_origin = QPointF()
        self._band = None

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

    def _blur_mask(self, dpr):
        mask = self._alpha_mask
        pixels = mask.constBits().asstring(mask.byteCount())
        alpha = Image.frombytes('L', (mask.width(), mask.height()), pixels,
                                'raw', 'L', mask.bytesPerLine())
        box = alpha.getbbox()
        if not box:
            return None
        sigma = self.blurRadius() * dpr / 2
        pad = ceil(3 * sigma)
        left, top = max(0, box[0] - pad), max(0, box[1] - pad)
        self._shadow_origin = QPointF(left / dpr, top / dpr)
        region = alpha.crop((left, top, min(mask.width(), box[2] + pad),
                             min(mask.height(), box[3] + pad)))
        return region.filter(ImageFilter.GaussianBlur(sigma))

    def _render_shadow(self, dpr):
        alpha = self._blurred_alpha
        if alpha is None:
            return None
        color = self.color()
        opacity = color.alphaF()
        # Repeated source-over layers change the halo without thickening glyphs.
        shadow = Image.new('RGBA', alpha.size, color.getRgb())
        shadow.putalpha(alpha.point([
            round(255 * (1 - (1 - value / 255 * opacity) ** self._strength))
            for value in range(256)]))
        image = QImage(shadow.tobytes(), shadow.width, shadow.height, shadow.width * 4,
                       QImage.Format_RGBA8888)
        pixmap = QPixmap.fromImage(image)
        pixmap.setDevicePixelRatio(dpr)
        return pixmap

    def _paint_shadow(self, painter, source, offset):
        dpr = source.devicePixelRatioF()
        # Qt can regenerate the pixmap for an unrelated ancestor repaint.
        # The shadow depends on the actual alpha mask, not the pixmap serial.
        if source.cacheKey() != self._source_id:
            self._alpha_mask = source.toImage().convertToFormat(QImage.Format_Alpha8)
            self._source_id = source.cacheKey()
        blur_key = (self._alpha_mask, self.blurRadius(), dpr)
        shadow_key = (blur_key, self._strength, self.color().rgba())
        if shadow_key != self._shadow_key:
            if blur_key != self._blur_key:
                self._blurred_alpha = self._blur_mask(dpr)
                self._blur_key = blur_key
            self._shadow_pixmap = self._render_shadow(dpr)
            self._shadow_key = shadow_key
        if self._shadow_pixmap is not None:
            painter.drawPixmap(QPointF(offset) + self._shadow_origin, self._shadow_pixmap)

    @staticmethod
    def _line_geometry(document, top, bottom):
        # A width change only invalidates the raster if glyphs actually moved
        # or rewrapped. Inspect the cached strip, not the whole document.
        layout = document.documentLayout()
        start = max(0, layout.hitTest(QPointF(0, top), Qt.FuzzyHit))
        block = document.findBlock(start)
        rows = []
        while block.isValid():
            origin = layout.blockBoundingRect(block).topLeft()
            if origin.y() >= bottom:
                break
            lines = block.layout()
            first = lines.lineForTextPosition(max(0, start - block.position()))
            for i in range(first.lineNumber() if first.isValid() else 0, lines.lineCount()):
                line = lines.lineAt(i)
                rect = line.naturalTextRect().translated(origin)
                if rect.top() >= bottom:
                    break
                if rect.bottom() >= top:
                    rows.append((block.position() + line.textStart(), line.textLength(), rect))
            block = block.next()
        return rows

    def _draw_reading_band(self, painter, editor):
        viewport = editor.viewport()
        document = editor.document()
        dpr = viewport.devicePixelRatioF()
        width = viewport.width()
        y = editor.verticalScrollBar().value()
        height = ceil(document.size().height())
        end = min(y + viewport.height(), height)
        margin = ceil(self.blurRadius() * 1.5)
        key = (document.revision(), editor._effects_key, editor._font_key(), dpr, margin,
               document.documentMargin(), editor.palette().cacheKey())
        band = self._band
        if band is not None:
            old_key, top, bottom, old_width, rows, source = band
            if (key != old_key or y < top or end > bottom or
                    (width != old_width and rows != self._line_geometry(document, top - margin, bottom + margin))):
                band = None
        if band is None:
            # Bound extra storage independently of the number of scrollable lines.
            overscan = 128
            top = max(0, y - overscan)
            bottom = min(height, end + overscan)
            rows = self._line_geometry(document, top - margin, bottom + margin)
            source = QPixmap(ceil((width + 2 * margin) * dpr), ceil((bottom - top + 2 * margin) * dpr))
            source.setDevicePixelRatio(dpr)
            source.fill(Qt.transparent)
            context = QAbstractTextDocumentLayout.PaintContext()
            context.palette = editor.palette()
            context.clip = QRectF(0, top - margin, width, bottom - top + 2 * margin)
            selections = []
            fill_selections = []
            for extra in editor.extraSelections():
                selection = QAbstractTextDocumentLayout.Selection()
                selection.cursor, selection.format = extra.cursor, extra.format
                selections.append(selection)
                if editor._outline_width > 0:
                    fill_sel = QAbstractTextDocumentLayout.Selection()
                    fill_fmt = QTextCharFormat(extra.format)
                    fill_fmt.setTextOutline(QPen(Qt.NoPen))
                    fill_sel.cursor, fill_sel.format = extra.cursor, fill_fmt
                    fill_selections.append(fill_sel)
            context.selections = selections
            buffer = QPainter(source)
            buffer.translate(margin, margin - top)
            document.documentLayout().draw(buffer, context)
            if editor._outline_width > 0:
                # Paint-order: stroke fill — restore solid glyph ink over outline strokes.
                fill_context = QAbstractTextDocumentLayout.PaintContext()
                fill_context.palette = editor.palette()
                fill_context.clip = context.clip
                fill_context.selections = fill_selections
                document.documentLayout().draw(buffer, fill_context)
            buffer.end()
        self._band = key, top, bottom, width, rows, source
        origin = QPointF(-margin, top - y - margin)
        painter.save()
        # Keep hidden lines out of the padding at a scrolled edge.
        clip = viewport.rect().adjusted(-margin, 0 if y else -margin, margin, 0 if end < height else margin)
        painter.setClipRect(clip, Qt.IntersectClip)
        self._paint_shadow(painter, source, origin)
        painter.setClipRect(viewport.rect(), Qt.IntersectClip)
        painter.drawPixmap(origin, source)
        painter.restore()
        editor._record_body_paint(viewport.rect())

    def draw(self, painter):
        viewport = self.parent()
        editor = viewport.parentWidget() if viewport else None
        if (isinstance(editor, OverlayDocument) and editor.isReadOnly()
                and not editor.textCursor().hasSelection() and not editor.horizontalScrollBar().value()
                and (editor._outline_width or editor.verticalScrollBar().maximum() > 0)):
            self._draw_reading_band(painter, editor)
            return
        self._band = None
        source, offset = self.sourcePixmap(Qt.DeviceCoordinates, self.PadToEffectiveBoundingRect)
        if source.isNull():
            return
        painter.save()
        painter.setWorldTransform(QTransform())
        self._paint_shadow(painter, source, offset)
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
        self.compose_count = self.hidden_compose_count = 0
        self.full_rebuild_count = self.tail_append_count = 0
        self.measure_count = self.glyph_scan_count = self.first_paint_count = 0
        self.last_first_paint = None
        self.pending_body_paint = self._plain_body_range = None
        self._text, self._original = '', ''
        self._runs, self._ranges = [], {}
        self.fonts = None
        self.font_game_id = ''
        self.source_typography = {}
        self.source_runs = []
        self.source_italic = False
        self._caption_page = None
        self._caption_base_fonts = False
        self._font_generation = 0
        self._rendered_revision = None
        self._rendered_style = None
        self._source_font_plan = ()
        self._source_font_scope = None
        self._run_font_plans = []
        self._glyph_state_key = self._glyph_state = None
        self._measurement_key = None
        self._text_heights, self._minimum_heights = {}, {}
        self._effects_key = None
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
        self._font_generation += 1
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

    def minimum_text_height(self, preferred_effects=False, *, widget_width=None):
        document = self.document()
        self._invalidate_measurements()
        width = document.textWidth() if widget_width is None else self._text_width(widget_width)
        key = self._measurement_width(width)
        if key not in self._minimum_heights:
            if document.textWidth() != width:
                document.setTextWidth(width)
            self.measure_count += 1
            block = document.firstBlock()
            document.documentLayout().blockBoundingRect(block)
            line = block.layout().lineAt(0)
            if len(self._minimum_heights) >= 4:
                self._minimum_heights.clear()
            # A multi-line viewport uses the last line's trim for scrolling.
            # Its first line must fit even if the two descents differ.
            trim = self._line_bottom_trim(block, 0) if document.lineCount() == 1 else 0
            self._minimum_heights[key] = ceil(
                max(self.fontMetrics().height(), line.y() + line.height())
                + document.documentMargin() * 2 - trim)
        return self._minimum_heights[key] + (self._effect_padding * 2 if preferred_effects else 0)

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
        changed = self._caption_layout != enabled
        self._caption_layout = enabled
        return changed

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

    def fit_vertical_effects(self, available_height=None, *, widget_width=None):
        """Let a manually compact viewport trade shadow space for a full line."""
        padding = self._effect_padding
        vertical = padding if available_height is None else min(
            padding, max(0, (available_height - self.minimum_text_height(widget_width=widget_width)) // 2))
        # Keep the full line box available to Qt's cursor/scroll handling;
        # its unused descent can extend below the visible widget boundary.
        if self._caption_layout and self._edit_range is None:
            trim = 0
        else:
            trim = (self._text_measurement(widget_width, apply_width=False)[1]
                    if widget_width is not None else self._last_line_bottom_trim())
        margins = (padding, vertical, padding, vertical - trim)
        current = self.viewportMargins()
        if margins != (current.left(), current.top(), current.right(), current.bottom()):
            self.setViewportMargins(*margins)
        self._position_caret()

    def set_reading_font(self, family, size, bold):
        if (family, size, bold) != (self._font_family, self._font_size, self._font_bold):
            self._font_family, self._font_size, self._font_bold = family, size, bold
            self._update_font()

    def set_font_size(self, size):
        self.set_reading_font(self._font_family, size, self._font_bold)

    def set_font_family(self, family):
        self.set_reading_font(family, self._font_size, self._font_bold)

    def set_font_bold(self, bold):
        self.set_reading_font(self._font_family, self._font_size, bold)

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
        key = (self.document().revision(), outline, self._outline_color.rgba(),
               self._text_color.rgba(), self._label_color.rgba(), tuple(self._label_ranges), self._original_range)
        if key == self._effects_key:
            return
        self._effects_key = key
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

    def set_comparison_labels(self, original, translation, *, recompose=True):
        labels = (original, translation)
        if labels != self._comparison_labels:
            self._comparison_labels = labels
            if recompose and self._edit_range is None and self._original:
                self._compose()

    def set_label_color(self, color):
        self._label_color = QColor(color)
        self.set_effects(self._outline_width, self._outline_color, self._shadow)

    @property
    def original_text(self):
        return self._original

    @original_text.setter
    def original_text(self, value):
        self.set_caption(original=value, source_runs=self.source_runs,
                         source_typography=self.source_typography, game_id=self.font_game_id,
                         page=self._caption_page)

    def text(self):
        return self._text

    def setText(self, text):
        self.set_runs([{'text': str(text)}])

    def set_runs(self, runs):
        self.set_caption(runs, original=self._original, source_runs=self.source_runs,
                         source_typography=self.source_typography, game_id=self.font_game_id,
                         page=self._caption_page)

    def configure_fonts(self, fonts, config, *, recompose=True):
        replaced = self.fonts is not fonts
        self.fonts = fonts
        changed = fonts.configure(config)
        if replaced or changed:
            self._font_generation += 1
            if recompose and self._edit_range is None:
                self._compose()

    def _font_key(self):
        return self._font_generation, self.document().defaultFont().key()

    def _style_key(self, original):
        formatting = self._font_key(), self._comparison_labels if original else ()
        effects = (self._caption_layout, self._outline_width, self._outline_color.rgba(), self._text_color.rgba(),
                   self._label_color.rgba(), self._shadow, self._shadow_effect.color().rgba())
        return formatting, effects

    def _source_plan_key(self, page, game_id, original):
        return page,game_id,original,self._font_key()

    def _retained_source_plan(self, page, game_id, original):
        if self._source_font_scope is not None:
            previous, game, source, style = self._source_font_scope
            if (style == self._font_key() and (not game or not game_id or game == game_id)
                    and caption_font_continues(previous, page)):
                if original == source:
                    return list(self._source_font_plan)
                prefix = 0
                for before, after in zip(source, original):
                    if before != after:
                        break
                    prefix += 1
                # A late speaker prefix can also shift an unchanged body.
                # Match only the two unchanged edges within the owned source.
                suffix = 0
                limit = min(len(source),len(original))-prefix
                while suffix < limit and source[-suffix-1] == original[-suffix-1]:
                    suffix += 1
                ranges = ((0,prefix,0), (len(source)-suffix,len(source),len(original)-len(source)))
                return [dict(part,start=max(left,part['start'])+shift,end=min(right,part['end'])+shift)
                        for left,right,shift in ranges for part in self._source_font_plan
                        if max(left,part['start']) < min(right,part['end'])]
        return []

    def set_caption(self, runs=None, *, original, source_runs, source_typography, game_id,
                    page=None, allow_append=False, refresh_fonts=False, caption_base=None, source_italic=None):
        if self._edit_range is not None:
            return False
        runs = self._runs if runs is None else runs
        source_italic = self.source_italic if source_italic is None else bool(source_italic)
        runs, source_runs, source_typography = self.retain_caption_typography(
            page, runs, original, source_runs, source_typography, game_id)
        caption_base = self._caption_base_fonts if caption_base is None else caption_base
        same_fonts = caption_base == self._caption_base_fonts
        style = self._style_key(original)
        same_source = (original == self._original and game_id == self.font_game_id and (not original or (
            source_runs == self.source_runs and source_typography == self.source_typography
            and source_italic == self.source_italic)))
        same_page = page == self._caption_page
        same_document = self._rendered_revision == self.document().revision()
        # Color and effects are extra selections. They don't require a rebuild,
        # but an append must start from the same style and font generation.
        same_format = same_fonts and self._rendered_style is not None and style[0] == self._rendered_style[0]
        unchanged = same_page and same_document and same_source and same_format and runs == self._runs
        if unchanged and not refresh_fonts:
            return False

        append = None
        if (allow_append and same_fonts and page is not None and same_page and same_source
                and same_document and style == self._rendered_style):
            append = self._caption_tail(runs)
        font_plan = None
        if (append is not None or unchanged) and self._adapts_fonts():
            font_plan = self.prepare_caption_fonts(runs, original, source_runs, source_typography, game_id,
                                                   caption_base=caption_base,page=page,source_italic=source_italic)
            if unchanged and font_plan == (self._source_font_plan, self._run_font_plans):
                return False
            if append is not None and not self._same_prefix_fonts(font_plan, append):
                index, offset = append
                if offset is not None and any(start < offset < end for start, end in shaping_fragments(runs[index]['text'])):
                    append = None  # A new code point can complete a glyph cluster already on screen.
                else:
                    font_plan = self._retain_prefix_fonts(font_plan, append, runs)
        elif unchanged:
            return False

        if (append is None and not refresh_fonts and same_page and page is not None and same_format
                and self._adapts_fonts() and self._run_font_plans):
            if font_plan is None:
                font_plan = self.prepare_caption_fonts(runs, original, source_runs, source_typography, game_id,
                                                       caption_base=caption_base,page=page,source_italic=source_italic)
            font_plan = self._retain_rebuilt_fonts(font_plan, runs)

        self._original, self.source_runs, self.source_typography = original, source_runs, source_typography
        self.source_italic = source_italic
        self.font_game_id, self._caption_page, self._runs = game_id, page, runs
        self._caption_base_fonts = caption_base
        self._text = '\n'.join(run.get('prefix', '') + run['text'] for run in runs)
        self._compose(append, font_plan)
        return True

    def retain_caption_typography(self, page, runs, original, source_runs, source_typography, game_id):
        """Keep typography for text already presented on this page."""
        if (page is None or page != self._caption_page or game_id != self.font_game_id
                or self._rendered_style is None or self._font_key() != self._rendered_style[0][0]):
            return runs, source_runs, source_typography
        runs = self._retain_run_typography(runs, self._runs)
        return runs, source_runs, source_typography

    @staticmethod
    def _retain_run_typography(runs, previous):
        by_slot = {tuple(run.get('key') or (index,)): run for index, run in enumerate(previous)}
        retained = []
        for index, run in enumerate(runs):
            old = by_slot.get(tuple(run.get('key') or (index,)))
            if old and old != run and old['text'] and run['text'].startswith(old['text']):
                # Refinements and final stream markers can introduce fonts for
                # a range the player has already read. Use them on new text.
                boundary = len(old['text'])
                spans = [{**span, 'start': max(span['start'], boundary)}
                         for span in checked_spans(run['text'], run.get('style_spans')) if span['end'] > boundary]
                run = dict(run)
                for field in ('typography', 'italic', 'style_spans'):
                    if field in old:
                        run[field] = old[field]
                    else:
                        run.pop(field, None)
                if spans:
                    run['style_spans'] = [*(old.get('style_spans') or ()), *spans]
            retained.append(run)
        return retained

    def _caption_tail(self, runs):
        previous = self._runs
        count = len(previous)
        if not count or len(runs) < count:
            return None
        if runs[:count] == previous:
            return (count, None) if len(runs) > count else None
        if runs[:count - 1] != previous[:-1]:
            return None
        old, new = previous[-1], runs[count - 1]
        text = old['text']
        if len(new['text']) <= len(text) or not new['text'].startswith(text):
            return None
        prefix = dict(new, text=text)
        if 'style_spans' in prefix:
            spans = [{**span, 'end': min(span['end'], len(text))} for span in (prefix['style_spans'] or ())
                     if span['start'] < len(text)]
            if 'style_spans' in old or spans:
                prefix['style_spans'] = spans
            else:
                del prefix['style_spans']
        if prefix != old:
            return None
        if text.endswith('\r') and new['text'][len(text)] == '\n':
            return None  # Qt folds CRLF only when inserted together.
        if not self._adapts_fonts() and '<' in text and any(
                match.start() < len(text) < match.end() for match in DISPLAY_MARKUP.finditer(new['text'])):
            return None  # Appending completed a tag that was previously plain text.
        return count - 1, len(text)

    def _same_prefix_fonts(self, plan, append):
        source, runs = plan
        index, offset = append
        if source != self._source_font_plan or runs[:index] != self._run_font_plans[:index]:
            return False
        if offset is None:
            return True
        old_prefix, old_body = self._run_font_plans[index]
        prefix, body = runs[index]
        return old_prefix == prefix and old_body == [
            {**segment, 'end': min(segment['end'], offset)} for segment in body if segment['start'] < offset]

    def _retain_prefix_fonts(self, plan, append, new_runs):
        _, runs = plan
        index, offset = append
        retained = self._run_font_plans[:index]
        if offset is not None:
            prefix, body = self._run_font_plans[index]
            body = self._continue_rendered_fonts(new_runs[index]['text'], body, runs[index][1], offset)
            retained.append((prefix, body))
            index += 1
        return self._source_font_plan, retained + runs[index:]

    def _retain_rebuilt_fonts(self, plan, runs):
        """Preserve the paint of a surviving run even when an edit requires a rebuild."""
        source, new_plans = plan
        old = {tuple(run.get('key') or (i,)): (run, fonts)
               for i, (run, fonts) in enumerate(zip(self._runs, self._run_font_plans))}
        for i, run in enumerate(runs):
            prior = old.get(tuple(run.get('key') or (i,)))
            if prior is None:
                continue
            previous, (old_prefix, old_body) = prior
            prefix, body = new_plans[i]
            if run.get('prefix') == previous.get('prefix'):
                prefix = old_prefix
            text, old_text = run['text'], previous['text']
            if run.get('italic', False) == previous.get('italic', False):
                if text == old_text:
                    body = old_body
                elif text and old_text and text[0] == old_text[0]:
                    shared = next((i for i, (a, b) in enumerate(zip(old_text, text)) if a != b),
                                  min(len(old_text), len(text)))
                    boundary = max((end for _, end in shaping_fragments(text) if end <= shared), default=0)
                    body = self._continue_rendered_fonts(text, old_body, body, boundary)
                elif (len(old_body) == len(body) == 1 and not run.get('style_spans')
                      and not previous.get('style_spans')
                      and (old_body[0]['font'] == body[0]['font'] or self._font_covers(old_body[0]['font'], text))):
                    body = [{**old_body[0], 'end': len(text)}]
            new_plans[i] = prefix, body
        return source, new_plans

    def _continue_rendered_fonts(self, text, old, new, boundary):
        head = [{**part, 'end': min(part['end'], boundary)} for part in old if part['start'] < boundary]
        tail = [part for part in new if part['end'] > boundary]
        if head and tail and tail[0]['start'] < boundary:
            # The same formatting run extends into new text. Keep its first-paint
            # face when it can shape the new characters as well.
            first, last = tail[0], head[-1]
            if last['font'] == first['font'] or self._font_covers(last['font'], text[boundary:first['end']]):
                head[-1] = {**last, 'end': first['end']}
                tail = tail[1:]
        return head + [{**part, 'start': max(part['start'], boundary)} for part in tail]

    def _font_covers(self, font, text):
        covers = self.fonts.coverage_check(font)
        return all(covers(text[start:end]) for start, end in shaping_fragments(text))

    def _insert_display(self, cursor, text, italic=False, offset=0):
        # Only formatter b/i markup is interpreted. HTML-looking game text
        # cannot become links or images.
        fmt = QTextCharFormat()
        if italic:
            fmt.setFontItalic(True)
        position = 0
        for part in DISPLAY_MARKUP.split(text):
            if part in ('<i>', '</i>'):
                if italic or part=='<i>':
                    fmt.setFontItalic(True)
                else:
                    fmt.clearProperty(QTextFormat.FontItalic)
            elif part in ('<b>', "<div style='font-weight: 900;'>"):
                fmt.setFontWeight(QFont.Bold if part=='<b>' else QFont.Black)
            elif part in ('</b>', '</div>'):
                fmt.clearProperty(QTextFormat.FontWeight)
            elif position + len(part) > offset:
                cursor.insertText(part[max(0, offset - position):], fmt)
            position += len(part)

    def _caption_font(self, cursor, text, typography, spans=(), *, italic=False, caption_base=None, **options):
        options['caption_base'] = self._caption_base_fonts if caption_base is None else caption_base
        if cursor is None:
            return self.fonts.formats(text, typography, spans, **options)
        segments = self.fonts.insert(cursor, text, typography, spans, italic=italic, **options) or []
        if not options.get('original'):
            self._record_caption_fonts(segments)
        return segments

    def _record_caption_fonts(self, segments):
        for segment in segments:
            self.caption_font_families.add(QFontInfo(segment['font']).family())
            if segment['identity'] == 'display-default':
                self.used_default_font = True

    def _adapts_fonts(self):
        return self.fonts is not None and self.fonts.settings.get('enabled')

    def _source_fonts(self, cursor, original, runs, typography, game_id, **options):
        plan = options.pop('plan',None)
        page = options.pop('page', self._caption_page)
        source_italic = bool(options.pop('source_italic', self.source_italic))
        if plan is None:
            # Retain actual painted faces; only new ranges need a plan.
            # Source metadata may be regrouped or refined independently.
            retained = self._retained_source_plan(page, game_id, original)
            if retained:
                # The base decision owns painted ranges, not future source text.
                options['caption_base'] = False
            plan,offset = list(retained),0
            def write(text, reference, spans=(), italic=False):
                nonlocal offset
                checked = checked_spans(text,spans)
                def prepare(start,end):
                    spans = [dict(span, start=max(start,span['start'])-start, end=min(end,span['end'])-start)
                             for span in checked if span['end'] > start and span['start'] < end]
                    segments=self._caption_font(None,text[start:end],reference,spans,
                                                game_id=game_id,original=True,italic=italic,**options)
                    plan.extend(dict(part,start=offset+start+part['start'],end=offset+start+part['end'],
                                     italic=bool(italic) or bool(part.get('italic')))
                                for part in segments)
                start = 0
                for part in retained:
                    left,right = max(0,part['start']-offset),min(len(text),part['end']-offset)
                    if left >= right:
                        continue
                    if start < left:
                        prepare(start,left)
                    start = right
                if start < len(text):
                    prepare(start,len(text))
                offset+=len(text)
            if not runs:
                prefix, body = self._split_original_speaker(original)
                if prefix:
                    write(prefix, {'font': typography.get('speaker_font')}, (), False)
                if body:
                    first_line, sep, rest = body.partition('\n')
                    write(first_line, typography, typography.get('spans', ()), source_italic)
                    if sep:
                        write(sep + rest, typography, (), False)
            else:
                for index,run in enumerate(runs):
                    if index:
                        write('\n',{})
                    write(run.get('prefix',''),{'font':run.get('typography',{}).get('speaker_font')},(),False)
                    run_italic = bool(run.get('italic')) if 'italic' in run else (index == 0 and source_italic)
                    write(run['text'],run.get('typography'),run.get('style_spans',()),run_italic)
            plan.sort(key=lambda part:part['start'])
        if cursor is not None:
            self._insert_planned_fonts(cursor,original,plan,original=True)
        return plan

    @staticmethod
    def _split_original_speaker(text):
        if text.startswith('【'):
            end = text.find('】 ')
            if end > 0:
                return text[:end + 2], text[end + 2:]
        return '', text

    def _caption_prefix(self, cursor, run, game_id, **options):
        prefix = run.get('prefix', '')
        if run.get('speaker') and prefix:
            return self._caption_font(cursor, prefix, {'font':run.get('typography', {}).get('speaker_font')},
                                      game_id=run.get('game_id', game_id), **options)
        if cursor is not None:
            cursor.insertText(prefix, QTextCharFormat())
        return []

    def _caption_body(self, cursor, run, game_id, **options):
        return self._caption_font(cursor, run['text'], run.get('typography'), run.get('style_spans', ()),
                                  game_id=run.get('game_id', game_id), italic=run.get('italic', False), **options)

    def prepare_caption_fonts(self, runs, original, source_runs, source_typography, game_id, *, caption_base=False,
                              page=None, source_italic=None):
        source = tuple(self._source_fonts(None, original, source_runs, source_typography, game_id,
                                          caption_base=caption_base, page=page,
                                          source_italic=self.source_italic if source_italic is None else source_italic)) if original else ()
        return source, [(self._caption_prefix(None, run, game_id, caption_base=caption_base),
                         self._caption_body(None, run, game_id, caption_base=caption_base))
                        for run in runs]

    def _rebuild(self, cursor, font_plan=None):
        self.used_default_font = False
        self.caption_font_families = set()
        self._label_ranges = []
        self._original_range = None
        self._run_font_plans = []
        cursor.select(QTextCursor.Document)
        cursor.removeSelectedText()
        cursor.setBlockFormat(QTextBlockFormat())
        cursor.setBlockCharFormat(QTextCharFormat())
        if self._original:
            self._insert_label(cursor, self._comparison_labels[0])
            original_format = QTextCharFormat()
            original_format.setProperty(QTextFormat.FontSizeAdjustment, -1)
            cursor.setBlockCharFormat(original_format)
            start = cursor.position()
            if self._adapts_fonts():
                self._source_font_plan = tuple(self._source_fonts(
                    cursor, self._original, self.source_runs, self.source_typography, self.font_game_id,
                    plan=font_plan[0] if font_plan is not None else None))
            else:
                self._source_font_plan = ()
                italic_format = QTextCharFormat(original_format)
                italic_format.setFontItalic(True)
                if self.source_runs:
                    for index, run in enumerate(self.source_runs):
                        if index:
                            cursor.insertText('\n', original_format)
                        prefix = run.get('prefix', '')
                        if prefix:
                            cursor.insertText(prefix, original_format)
                        run_italic = bool(run.get('italic')) if 'italic' in run else (index == 0 and self.source_italic)
                        cursor.insertText(run['text'], italic_format if run_italic else original_format)
                elif self.source_italic:
                    prefix, body = self._split_original_speaker(self._original)
                    if prefix:
                        cursor.insertText(prefix, original_format)
                    first_line, sep, rest = body.partition('\n')
                    if first_line:
                        cursor.insertText(first_line, italic_format)
                    if sep:
                        cursor.insertText(sep + rest, original_format)
                else:
                    cursor.insertText(self._original, original_format)
            self._original_range = (start, cursor.position())
            cursor.insertBlock(QTextBlockFormat(), QTextCharFormat())
            self._insert_label(cursor, self._comparison_labels[1], section_gap=True)
        self._ranges = {}
        self._plain_body_range = None
        self._insert_runs(cursor, 0, font_plan[1] if font_plan is not None else None)

    def _insert_runs(self, cursor, index, plans=None):
        adapted = self._adapts_fonts()
        for i in range(index, len(self._runs)):
            run = self._runs[i]
            if i:
                cursor.insertText('\n', QTextCharFormat())
            if plans is not None:
                prefix, body = plans[i]
                if prefix:
                    self._insert_planned_fonts(cursor, run.get('prefix', ''), prefix)
                else:
                    cursor.insertText(run.get('prefix', ''), QTextCharFormat())
            elif adapted:
                prefix = self._caption_prefix(cursor, run, self.font_game_id)
            else:
                cursor.insertText(run.get('prefix', ''), QTextCharFormat())
            start = cursor.position()
            if plans is not None:
                self._insert_planned_fonts(cursor, run['text'], body, italic=run.get('italic', False))
                self._run_font_plans.append((prefix, body))
            elif adapted:
                body = self._caption_body(cursor, run, self.font_game_id)
                self._run_font_plans.append((prefix, body))
            else:
                self._insert_display(cursor, run['text'], run.get('italic', False))
            if i == 0:
                self._plain_body_range = (start, cursor.position())
            if run.get('key') is not None:
                self._ranges[tuple(run['key'])] = (start, cursor.position())

    def _insert_planned_fonts(self, cursor, text, segments, *, italic=False, offset=0, original=False):
        visible = [part for part in segments if part['end'] > offset]
        for part in visible:
            fmt = QTextCharFormat()
            fmt.setFont(part['font'])
            if original:
                fmt.clearProperty(QTextFormat.FontPointSize)
                fmt.setProperty(QTextFormat.FontSizeAdjustment,-1)
            if italic or part.get('italic'):
                fmt.setFontItalic(True)
            cursor.insertText(text[max(offset, part['start']):part['end']], fmt)
        if not original:
            self._record_caption_fonts(visible)

    def _append_runs(self, cursor, append, font_plan):
        cursor.movePosition(QTextCursor.End)
        index, offset = append
        if offset is not None:
            run = self._runs[index]
            if font_plan is not None:
                prefix, body = font_plan[1][index]
                self._insert_planned_fonts(cursor, run['text'], body, italic=run.get('italic', False), offset=offset)
                self._run_font_plans[index] = (prefix, body)
            else:
                self._insert_display(cursor, run['text'], run.get('italic', False), offset)
            if index == 0:
                self._plain_body_range = (self._plain_body_range[0], cursor.position())
            if run.get('key') is not None:
                key = tuple(run['key'])
                self._ranges[key] = (self._ranges[key][0], cursor.position())
            index += 1
        self._insert_runs(cursor, index)

    def _compose(self, append=None, font_plan=None):
        self.compose_count += 1
        if not self.isVisible():
            self.hidden_compose_count += 1
        document = self.document()
        cursor = QTextCursor(document)
        reading_cursor = self.textCursor()
        anchor, position = reading_cursor.anchor(), reading_cursor.position()
        scroll = self.verticalScrollBar().value()
        if append is None and self._original and self._adapts_fonts() and font_plan is None:
            source = tuple(self._source_fonts(None,self._original,self.source_runs,self.source_typography,
                                              self.font_game_id,page=self._caption_page))
            font_plan = source,None
        elif not self._original and self._source_font_scope is not None:
            # Status/hidden-original frames do not own the source snapshot.
            # An actual replacement page still invalidates it while hidden.
            previous, game, _, _ = self._source_font_scope
            if ((self.font_game_id and game and self.font_game_id != game) or
                    self._caption_page is not None and not caption_font_continues(previous,self._caption_page)):
                self._source_font_scope = None
                self._source_font_plan = ()
        cursor.beginEditBlock()
        try:
            if append is None:
                self.full_rebuild_count += 1
                self._rebuild(cursor, font_plan)
            else:
                self.tail_append_count += 1
                self._append_runs(cursor, append, font_plan)
        finally:
            cursor.endEditBlock()
        document.clearUndoRedoStacks()
        if append is None:
            self.setTextCursor(QTextCursor(document))
            self.verticalScrollBar().setValue(0)
        else:
            current_cursor = self.textCursor()
            if (current_cursor.anchor(), current_cursor.position()) != (anchor, position):
                reading_cursor.setPosition(anchor)
                reading_cursor.setPosition(position, QTextCursor.KeepAnchor)
                self.setTextCursor(reading_cursor)
            self.verticalScrollBar().setValue(scroll)
        self._rendered_revision = document.revision()
        self._rendered_style = self._style_key(self._original)
        if self._original:
            self._source_font_scope = (self._source_plan_key(self._caption_page,self.font_game_id,self._original)
                                       if self._adapts_fonts() else None)
        self.set_effects(self._outline_width, self._outline_color, self._shadow)

    def caption_font_state(self):
        """Inspect the shaped translation, excluding comparison labels and source text."""
        document = self.document()
        key = document.revision(), self._font_key()
        if key != self._glyph_state_key:
            self._glyph_state = self._scan_caption_fonts(document)
            self._glyph_state_key = key
        return self._glyph_state

    def _scan_caption_fonts(self, document):
        start = self._original_range[1] if self._original_range else 0
        if self._label_ranges:
            start = max(start, self._label_ranges[-1][1])
        block = document.findBlock(start)
        fallback = self.used_default_font
        while block.isValid():
            offset = max(0, start - block.position())
            document.documentLayout().blockBoundingRect(block)
            self.glyph_scan_count += 1
            for run in block.layout().glyphRuns(offset, max(0, block.length() - 1 - offset)):
                if 0 in run.glyphIndexes():
                    return 'missing'
                if self.caption_font_families and run.rawFont().familyName() not in self.caption_font_families:
                    fallback = True
            block = block.next()
        return 'fallback' if fallback else 'effective'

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
        if self._edit_range is None:
            return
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
        self._record_body_paint(event.region())

    def _record_body_paint(self, region):
        pending = self.pending_body_paint
        if pending and self.isVisible() and self._edit_range is None:
            page_key, trace_id, started, slot = pending
            bounds = self.body_range(slot)
            if bounds and bounds[1] > bounds[0]:
                cursor = QTextCursor(self.document())
                cursor.setPosition(bounds[0])
                if region.intersects(self.cursorRect(cursor)):
                    painted = perf_counter()
                    self.first_paint_count += 1
                    self.last_first_paint = dict(page_key=page_key, trace_id=trace_id,
                                                 monotonic_ms=round(painted * 1000, 3),
                                                 paint_wait_ms=round((painted - started) * 1000, 3))
                    self.pending_body_paint = None

    def body_range(self, slot):
        return self._ranges.get(slot) if slot else self._plain_body_range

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

    def end_edit(self, *, recompose=True):
        if self._edit_range is None:
            return
        self._edit_range = None
        self.setReadOnly(True)
        self._sync_edit_cursor()
        if recompose:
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

    def _invalidate_measurements(self):
        document = self.document()
        key = (document.revision(), self._font_key(), document.documentMargin(), self.devicePixelRatioF(),
               self._caption_layout and self._edit_range is None)
        if key != self._measurement_key:
            self._measurement_key = key
            self._text_heights.clear()
            self._minimum_heights.clear()
            self._unwrapped_width = None

    def _measurement_width(self, width):
        # All wider probes share the same heights once every block fits
        # on one line. Only the final viewport width needs to reach Qt.
        if self._unwrapped_width and width >= self._unwrapped_width[0]:
            return self._unwrapped_width[1]
        return width

    def _text_width(self, widget_width):
        margins = self.viewportMargins()
        return self.viewport().width() if widget_width is None else max(1, widget_width - margins.left() - margins.right())

    def _text_measurement(self, widget_width, *, apply_width):
        self._invalidate_measurements()
        document = self.document()
        text_width = self._text_width(widget_width)
        key = self._measurement_width(text_width)
        cached = self._text_heights.get(key)
        if (apply_width or cached is None) and document.textWidth() != text_width:
            document.setTextWidth(text_width)
        if cached is None:
            self.measure_count += 1
            cached = (document.size().height(), self._last_line_bottom_trim())
            if len(self._text_heights) >= 4:
                self._text_heights.clear()
            if document.lineCount() == document.blockCount():
                self._unwrapped_width = ceil(document.idealWidth()), text_width
            self._text_heights[text_width] = cached
        return cached

    def _get_text_layout(self, preferred_effects=False, widget_width=None, *, apply_width=True):
        height, trim = self._text_measurement(widget_width, apply_width=apply_width)
        margins = self.viewportMargins()
        vertical_padding = self._effect_padding * 2 - trim if preferred_effects else margins.top() + margins.bottom()
        return self.document(), ceil(height + vertical_padding)
