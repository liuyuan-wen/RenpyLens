"""Desktop theme tokens shared by pages, menus and detached windows."""
import re
import sys

from PyQt5.QtGui import QColor, QPalette, QPainter, QPainterPath, QPen
from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QApplication, QWidget, QAbstractButton, QLabel

PALETTES = {
    'dark': dict(bg='#1b1d22', sidebar='#202228', panel='#24272e', field='#202329', hover='#2c3038',
                 border='#353a44', text='#e9ebef', muted='#9ba3b2', accent='#a5b1fb',
                 selected='#30364b', primary='#5667c8', success='#72cba8', error='#f08b91'),
    'light': dict(bg='#f7f8fa', sidebar='#f0f2f5', panel='#ffffff', field='#ffffff', hover='#e9ecf2',
                  border='#e0e4eb', text='#292e39', muted='#727b8c', accent='#5262ba',
                  selected='#eeeeF8', primary='#5667c8', success='#217a57', error='#bd3546'),
}
_current = 'dark'
_enabled = False


def system_theme():
    """Read the OS preference without depending on our own application palette."""
    if sys.platform == 'win32':
        import winreg
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                                r'Software\Microsoft\Windows\CurrentVersion\Themes\Personalize') as key:
                return 'light' if winreg.QueryValueEx(key, 'AppsUseLightTheme')[0] else 'dark'
        except OSError:
            return 'light'
    if sys.platform == 'darwin':
        import subprocess
        try:
            result = subprocess.run(['defaults', 'read', '-g', 'AppleInterfaceStyle'],
                                    capture_output=True, text=True, timeout=2)
            return 'dark' if result.stdout.strip().lower() == 'dark' else 'light'
        except (OSError, subprocess.TimeoutExpired):
            return 'light'
    return 'dark' if QApplication.style().standardPalette().color(QPalette.Window).lightness() < 128 else 'light'


class DropZoneLabel(QLabel):
    """A scalable folder illustration, independent of installed emoji fonts."""
    def __init__(self, text='', parent=None):
        super().__init__(parent)
        self.setContentsMargins(64, 0, 12, 0)
        self.setText(text)

    def setText(self, text):
        text = re.sub(r'^<span[^>]*>🎮</span><br\s*/?>', '', str(text))
        super().setText(text)

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        painter.translate(20, self.height() / 2 - 14)
        painter.scale(0.85, 0.85)
        painter.setPen(QPen(QColor(color('accent')), 1.7, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        path = QPainterPath()
        path.moveTo(2, 8); path.lineTo(2, 3); path.lineTo(14, 3)
        path.lineTo(19, 8); path.lineTo(36, 8); path.lineTo(36, 29)
        path.lineTo(2, 29); path.lineTo(2, 8); path.lineTo(36, 8)
        painter.drawPath(path)
        painter.end()


def color(role):
    return PALETTES[_current][role]


def modern_style(style):
    """Translate the remaining legacy desktop styles through shared tokens.

    Overlay styling uses legacy_ui_style and is intentionally independent.
    """
    if not _enabled:
        return style
    groups = {
        'bg': '#1a1a2e #141827 #0b1220 #111827 #101626',
        'panel': '#16213e #202538 #2a2a3e #303044 #111525 #0f1320 #0d1117',
        'hover': '#253451 #1a2744 #38394e #303144 #202d46 #111a30 #252638',
        'field': '#171e30',
        'border': '#333 #444 #555 #333a52 #232a3f #43506d #55576a #505165 #3d3e50 #4a5877',
        'text': '#eee #eeeeee #ddd #ccc #d7def4 #edf2ff #cdd6eb #d7d9e5 #c5c8d8 #d0d1d8',
        'muted': '#aaa #888 #666 #777 #85879b #9698a5 #8b949e #696b79 #505163 #55576a',
        'accent': '#4a9eff #6bb5ff #7aa2ff #65a5ff',
        'selected': '#22314f',
        'success': '#69e3a9',
        'primary': '#e94560 #ff6b81',
    }
    replacements = {value: color(role) for role, values in groups.items() for value in values.split()}
    style = re.sub(r'#[0-9a-fA-F]{3,8}\b', lambda m: replacements.get(m[0].lower(), m[0]), style)
    style = re.sub(r'font-size:\s*(\d+)px', lambda m: f'font-size: {max(12, min(18, round(int(m[1]) * .8)))}px', style)
    return style


def stylesheet():
    p = PALETTES[_current]
    return """
    QWidget { color: %(text)s; font-family: 'Microsoft YaHei UI', 'Microsoft YaHei', 'Segoe UI', 'PingFang SC'; font-size: 14px; font-weight: normal; }
    QWidget#desktopShell, QWidget#desktopPage { background: %(bg)s; }
    QFrame#titlebar { background: %(bg)s; border-bottom: 1px solid %(border)s; }
    QFrame#sidebar { background: %(sidebar)s; border-right: 1px solid %(border)s; }
    QFrame#navDivider { background: %(border)s; border: none; margin: 0 11px; }
    QLabel { background: transparent; }
    QLabel#brand { font-size: 16px; }
    QLabel#brandTagline { font-size: 11px; color: %(muted)s; }
    QLabel#pageTitle { font-size: 22px; }
    QLabel#sectionTitle { font-size: 15px; }
    QLabel#subtle, QLabel#pageDescription { color: %(muted)s; }
    QLabel#pageDescription { font-size: 12px; }
    QLabel[entryMeta="true"] { font-size: 12px; color: %(muted)s; }
    QFrame#statusbar { background: %(bg)s; border-top: 1px solid %(border)s; }
    QLabel#status, QLabel#versionLabel { color: %(muted)s; font-size: 11px; padding: 0; }
    QFrame#card { background: %(panel)s; border: 1px solid %(border)s; border-radius: 8px; }
    QFrame#sectionDivider { background: %(border)s; border: none; }
    QPushButton, QToolButton { background: %(panel)s; color: %(text)s; border: 1px solid %(border)s;
        border-radius: 5px; padding: 6px 11px; }
    QPushButton:hover, QToolButton:hover { background: %(hover)s; border-color: %(muted)s; }
    QPushButton:pressed { background: %(selected)s; }
    QPushButton:checked { background: %(selected)s; color: %(accent)s; border-color: %(accent)s; }
    QPushButton::menu-indicator { subcontrol-origin: padding; subcontrol-position: center right; right: 6px; }
    QPushButton:disabled, QToolButton:disabled { color: %(muted)s; }
    QPushButton#primaryAction { background: %(primary)s; color: white; border: 1px solid %(primary)s; }
    QPushButton#primaryAction:hover { background: #6576d7; }
    QPushButton#primaryAction:disabled { background: %(hover)s; color: %(muted)s; border-color: %(border)s; }
    QPushButton[nav="true"] { text-align: left; border: none; background: transparent; padding: 8px 11px; border-radius: 6px; }
    QPushButton[nav="true"]:hover { background: %(hover)s; }
    QPushButton[nav="true"]:checked { background: %(selected)s; color: %(accent)s; }
    QPushButton[iconButton="true"], QToolButton[iconButton="true"] { padding: 0; }
    QLineEdit, QTextEdit, QPlainTextEdit, QComboBox, QSpinBox, QDoubleSpinBox, QKeySequenceEdit {
        background: %(field)s; color: %(text)s; border: 1px solid %(border)s; border-radius: 6px;
        padding: 5px 8px; selection-background-color: %(selected)s; selection-color: %(text)s; }
    QLineEdit:focus, QTextEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus { border-color: %(accent)s; }
    QComboBox QLineEdit { border: none; background: transparent; padding: 0; }
    QLineEdit[invalid="true"], QComboBox[invalid="true"], QKeySequenceEdit[invalid="true"] { border-color: %(error)s; }
    QTextEdit#activityLog { font-family: 'Consolas', 'Menlo', monospace; font-size: 12px; }
    QComboBox::drop-down { border: none; width: 25px; }
    QAbstractItemView { background: %(panel)s; color: %(text)s; border: 1px solid %(border)s;
        selection-background-color: %(selected)s; selection-color: %(text)s; outline: none; }
    QListWidget::item { padding: 7px; border-bottom: 1px solid %(border)s; }
    QGroupBox { background: %(panel)s; border: 1px solid %(border)s; border-radius: 8px;
        margin-top: 16px; padding: 15px 12px 10px; }
    QGroupBox::title { subcontrol-origin: margin; left: 14px; padding: 0 5px; }
    QFrame#settingsSurface, QWidget#pluginDetails { background: %(panel)s; border: 1px solid %(border)s; border-radius: 8px; }
    QGroupBox[settingsSection="true"] { background: transparent; border: none; border-top: 1px solid %(border)s;
        border-radius: 0; margin-top: 12px; padding: 18px 0 4px; }
    QGroupBox[settingsSection="true"]::title { left: 0; padding: 0 12px 0 0; color: %(muted)s; font-size: 12px; }
    QGroupBox[firstSection="true"] { border-top: none; }
    QListWidget#pluginList { background: %(panel)s; border: 1px solid %(border)s; border-radius: 8px; }
    QListWidget#pluginList::item { padding: 12px 10px; border: none; border-radius: 5px; margin: 3px; }
    QListWidget#pluginList::item:selected { background: %(selected)s; color: %(accent)s; }
    QWidget#pluginForm { background: %(panel)s; }
    QScrollArea, QStackedWidget { background: transparent; border: none; }
    QScrollBar:vertical { background: transparent; width: 9px; margin: 2px; }
    QScrollBar:horizontal { background: transparent; height: 9px; margin: 2px; }
    QScrollBar::handle { background: %(border)s; border-radius: 3px; min-height: 26px; min-width: 26px; }
    QScrollBar::add-line, QScrollBar::sub-line { width: 0; height: 0; }
    QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
    QMenu, QToolTip { background: %(panel)s; color: %(text)s; border: 1px solid %(border)s; padding: 5px; }
    QMenu::item { padding: 6px 22px; border-radius: 4px; }
    QMenu::item:selected { background: %(selected)s; }
    QTabWidget::pane { border: none; }
    QTabBar::tab { background: transparent; padding: 7px 13px; color: %(muted)s; border-bottom: 2px solid transparent; }
    QTabBar::tab:selected { color: %(accent)s; border-bottom: 2px solid %(accent)s; }
    QHeaderView::section { background: %(panel)s; color: %(muted)s; padding: 8px; border: none; }
    QCheckBox { spacing: 6px; }
    QCheckBox::indicator { width: 16px; height: 16px; }
    QProgressBar { border: 1px solid %(border)s; border-radius: 5px; text-align: center; background: %(field)s; }
    QProgressBar::chunk { background: %(primary)s; border-radius: 4px; }
    QSplitter::handle { background: %(border)s; }
    QLabel#drop_zone { background: %(bg)s; border: 1px dashed %(border)s; border-radius: 6px; padding: 12px; font-size: 15px; }
    QFrame#overlayToggleGroup, QFrame#rpgmakerQolSwitchGroup { border: 1px solid %(border)s; border-radius: 6px; }
    QFrame#overlayToggleGroup QPushButton, QFrame#rpgmakerQolSwitchGroup QPushButton,
    QFrame#overlayToggleGroup QToolButton, QFrame#rpgmakerQolSwitchGroup QToolButton {
        border: none; background: transparent; padding: 4px 8px; }
    QFrame#overlayToggleGroup QPushButton:hover, QFrame#rpgmakerQolSwitchGroup QPushButton:hover,
    QFrame#overlayToggleGroup QToolButton:hover, QFrame#rpgmakerQolSwitchGroup QToolButton:hover { background: %(hover)s; }
    QFrame#rpgmakerQolSwitchGroup QPushButton:checked { color: %(success)s; background: %(selected)s; }
    QFrame#overlayToggleGroup QToolButton::menu-indicator, QFrame#rpgmakerQolSwitchGroup QToolButton::menu-indicator { image: none; width: 0px; }
    """ % p


def apply_theme(theme, roots=()):
    global _current, _enabled
    _current = theme if theme in PALETTES else 'dark'
    _enabled = True
    app = QApplication.instance()
    palette = QPalette()
    for role, token in ((QPalette.Window, 'bg'), (QPalette.Base, 'field'), (QPalette.AlternateBase, 'panel'),
                        (QPalette.Text, 'text'), (QPalette.WindowText, 'text'), (QPalette.Button, 'panel'),
                        (QPalette.ButtonText, 'text'), (QPalette.Highlight, 'selected'),
                        (QPalette.HighlightedText, 'text'), (QPalette.ToolTipBase, 'panel'), (QPalette.ToolTipText, 'text')):
        palette.setColor(role, QColor(color(token)))
    palette.setColor(QPalette.Disabled, QPalette.Text, QColor(color('muted')))
    palette.setColor(QPalette.Disabled, QPalette.ButtonText, QColor(color('muted')))
    app.setPalette(palette)
    for root in roots:
        for widget in [root, *root.findChildren(QWidget)]:
            if isinstance(widget, QAbstractButton) and widget.maximumWidth() <= 48:
                widget.setProperty('iconButton', True)
            widget.setStyleSheet('')
        root.setStyleSheet(stylesheet())
        root.update()
