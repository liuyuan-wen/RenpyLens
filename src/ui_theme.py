"""Shared desktop spacing and typography, expressed in Qt logical pixels.

The original desktop styles use large Windows controls.  macOS uses a denser
profile; Retina scaling remains Qt's responsibility.  Keep platform sizing here
so individual views do not need their own operating-system branches.
"""

import os
import re
import sys

from PyQt5.QtCore import QRectF, QSizeF, Qt
from PyQt5.QtGui import QColor, QPainter, QPainterPath, QPen
from PyQt5.QtWidgets import QProxyStyle, QStyle

UI_SCALE = 0.65 if sys.platform == "darwin" else 1.0
PRIMARY_ACTION_FONT_PX = 13 if sys.platform == "darwin" else 26
BRAND_ICON_PX = 40 if sys.platform == "darwin" else 80
_PIXELS = re.compile(r"(font-size\s*:\s*)?(?<![\w.])(\d+)px\b")
_FONT_FAMILY = re.compile(r"font-family\s*:\s*([^;]+);")
_BUTTON_WEIGHT = re.compile(r"(QPushButton\s*\{[^{}]*?)font-weight\s*:\s*bold;", re.DOTALL)


def configure_application_display():
    """Call before QApplication so Qt widget coordinates follow OS scaling."""
    from PyQt5.QtWidgets import QApplication

    if sys.platform == 'win32':
        # Qt's native Windows font engine gives small CJK UI text uneven
        # strokes. Its bundled FreeType backend renders smooth outlines at
        # fractional scaling, without installing fonts or changing UI sizes.
        os.environ.setdefault('QT_QPA_PLATFORM', 'windows:fontengine=freetype')
    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps)
    QApplication.setHighDpiScaleFactorRoundingPolicy(Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)


def ui_px(value: int) -> int:
    """Convert legacy desktop sizes while keeping hairline borders crisp."""
    return value if value <= 1 else max(1, round(value * UI_SCALE))


def ui_font_px(value: int) -> int:
    """Match native macOS control text without scaling it like spacing."""
    if UI_SCALE == 1.0:
        return value
    if value <= 17:
        return 12
    if value < 24:
        return 13
    if value < 32:
        return round(value * 0.6)
    return round(value * 0.55)


def paint_checkbox(painter, rect, checked, *, hovered=False, enabled=True, partial=False):
    """Draw the shared checkbox used by widgets, menus, and item delegates."""
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing)
    if not enabled:
        painter.setOpacity(painter.opacity() * 0.45)
    check = QRectF(rect).adjusted(0.75, 0.75, -0.75, -0.75)
    active = checked or partial
    from desktop_theme import color
    fill = color('primary') if active else color('hover' if hovered else 'field')
    border = color('accent' if active or hovered else 'border')
    painter.setBrush(QColor(fill))
    painter.setPen(QPen(QColor(border), 1.25))
    painter.drawRoundedRect(check, rect.width() * 0.25, rect.height() * 0.25)
    if active:
        mark = QPainterPath()
        if partial:
            mark.moveTo(check.left() + check.width() * 0.25, check.center().y())
            mark.lineTo(check.left() + check.width() * 0.75, check.center().y())
        else:
            mark.moveTo(check.left() + check.width() * 0.24, check.top() + check.height() * 0.50)
            mark.lineTo(check.left() + check.width() * 0.43, check.top() + check.height() * 0.69)
            mark.lineTo(check.left() + check.width() * 0.77, check.top() + check.height() * 0.32)
        mark_pen = QPen(QColor("#f6f9ff"), rect.width() * 0.1)
        mark_pen.setCapStyle(Qt.RoundCap)
        mark_pen.setJoinStyle(Qt.RoundJoin)
        painter.setPen(mark_pen)
        painter.setBrush(Qt.NoBrush)
        painter.drawPath(mark)
    painter.restore()


class DarkCheckboxStyle(QProxyStyle):
    """Give native checkboxes and menu checks the application's dark theme."""

    def pixelMetric(self, metric, option=None, widget=None):
        if metric in (QStyle.PM_IndicatorWidth, QStyle.PM_IndicatorHeight):
            return ui_px(20)
        return super().pixelMetric(metric, option, widget)

    def drawPrimitive(self, element, option, painter, widget=None):
        if element in (QStyle.PE_IndicatorCheckBox, QStyle.PE_IndicatorMenuCheckMark):
            rect = QRectF(option.rect)
            if element == QStyle.PE_IndicatorMenuCheckMark:
                # Fusion passes a narrow tick area; keep the shared box square.
                center = rect.center()
                rect.setSize(QSizeF(ui_px(20), ui_px(20)))
                rect.moveCenter(center)
            paint_checkbox(
                painter, rect,
                element == QStyle.PE_IndicatorMenuCheckMark or bool(option.state & QStyle.State_On),
                hovered=bool(option.state & (QStyle.State_MouseOver | QStyle.State_Selected)),
                enabled=bool(option.state & QStyle.State_Enabled),
                partial=bool(option.state & QStyle.State_NoChange),
            )
            return
        super().drawPrimitive(element, option, painter, widget)


def settings_icon(size: int):
    """Render a font-independent gear at standard and high display densities."""
    from PyQt5.QtCore import QRectF, Qt
    from PyQt5.QtGui import QIcon, QPainter, QPixmap
    from PyQt5.QtSvg import QSvgRenderer

    teeth = ''.join(
        f'<rect x="10" y="1" width="4" height="6" rx="0.6" '
        f'transform="rotate({angle} 12 12)"/>'
        for angle in range(0, 360, 45)
    )
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24">'
        f'<g fill="#888">{teeth}'
        '<path fill-rule="evenodd" d="M12 4a8 8 0 1 0 0 16a8 8 0 1 0 0-16'
        'M12 8.5a3.5 3.5 0 1 0 0 7a3.5 3.5 0 1 0 0-7"/>'
        '</g></svg>'
    )
    renderer = QSvgRenderer(svg.encode('utf-8'))
    icon = QIcon()
    for density in (1, 2, 3):
        pixmap = QPixmap(size * density, size * density)
        pixmap.setDevicePixelRatio(density)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing)
        renderer.render(painter, QRectF(0, 0, size, size))
        painter.end()
        icon.addPixmap(pixmap)
    return icon


def eye_icon(hidden=True):
    from PyQt5.QtGui import QIcon, QPixmap
    icon = QIcon()
    for density in (1, 2, 3):
        pixmap = QPixmap(20 * density, 20 * density)
        pixmap.setDevicePixelRatio(density)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.setPen(QPen(QColor('#8291a6'), 1.5, Qt.SolidLine, Qt.RoundCap))
        painter.drawEllipse(QRectF(2, 5, 16, 10))
        painter.drawEllipse(QRectF(7, 7, 6, 6))
        if hidden:
            painter.drawLine(3, 17, 17, 3)
        painter.end()
        icon.addPixmap(pixmap)
    return icon


def ui_font_family() -> str:
    """Choose Chinese glyphs from the UI locale rather than macOS's locale."""
    from PyQt5.QtGui import QFontDatabase
    from i18n import manager

    chinese_family = {"zh_CN": "PingFang SC", "zh_TW": "PingFang TC"}
    return chinese_family.get(
        manager().locale, QFontDatabase.systemFont(QFontDatabase.GeneralFont).family()
    )


def refresh_ui_font(window):
    """Refresh the shared font after a language switch, keeping sizes intact."""
    if UI_SCALE != 1.0:
        window.setStyleSheet(_FONT_FAMILY.sub(
            lambda match: f'font-family: "{ui_font_family()}";',
            window.styleSheet(),
        ))


def ui_style(style: str) -> str:
    from desktop_theme import modern_style
    return modern_style(legacy_ui_style(style))


def legacy_ui_style(style: str) -> str:
    """Apply desktop sizing to a stylesheet or a CSS declaration list."""
    if UI_SCALE == 1.0:
        return style

    def font_family(match):
        family = match.group(1)
        if "Microsoft YaHei" in family:
            return f'font-family: "{ui_font_family()}";'
        if "Consolas" in family:
            return 'font-family: "Menlo", monospace;'
        return match.group(0)

    style = _FONT_FAMILY.sub(font_family, style)
    style = _BUTTON_WEIGHT.sub(r"\1font-weight: normal;", style)
    def pixels(match):
        font_prefix, number = match.groups()
        size = ui_font_px(int(number)) if font_prefix else ui_px(int(number))
        return f"{font_prefix or ''}{size}px"

    return _PIXELS.sub(pixels, style)


def ui_rich_text(text: str) -> str:
    """Scale inline styles without changing visible text such as game names."""
    return re.sub(r"(style\s*=\s*)([\"'])(.*?)\2",
                  lambda m: m[1] + m[2] + ui_style(m[3]) + m[2], text,
                  flags=re.DOTALL)


def fit_window_to_screen(window):
    """Keep restored desktop windows inside the current usable screen."""
    screen = window.screen()
    if screen is None:
        return
    bounds = screen.availableGeometry().adjusted(12, 12, -12, -12)
    # Leave room for the native title bar, which is outside QWidget's size.
    title_height = max(28, window.frameGeometry().height() - window.height())
    window.resize(min(window.width(), bounds.width()),
                  min(window.height(), bounds.height() - title_height))
    frame = window.frameGeometry()
    x = max(bounds.left(), min(frame.left(), bounds.right() - frame.width() + 1))
    y = max(bounds.top(), min(frame.top(), bounds.bottom() - frame.height() + 1))
    window.move(x, y)
