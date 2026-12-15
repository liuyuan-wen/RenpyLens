"""Show the legacy profile migration before the desktop opens its data files."""

from concurrent.futures import ThreadPoolExecutor
import json
import os
import shutil

from application_paths import resource_path
from i18n import set_language, tr
from profile_migration import migration_source, needs_migration, prepare_profile, preflight_profile, ProfileError, _cancelled, _preinstalled_packages
from renpylens_sdk.paths import profile_directory, _profile_location


def _appearance(source, destination):
    for profile in (destination, source):
        for name in ('config.json', 'config.backup.json'):
            try:
                values = json.loads((profile / name).read_text(encoding='utf-8-sig'))
            except (OSError, ValueError):
                continue
            if isinstance(values, dict):
                theme = values.get('ui_theme')
                language = values.get('ui_language')
                return (theme if theme in ('dark', 'light', 'system') else 'dark',
                        language if isinstance(language, str) else 'auto')
    return 'dark', 'auto'


def prepare_interactively():
    destination = profile_directory()
    source = destination
    error = None
    try:
        preflight_profile(destination)
        if (_profile_location()[1] != 'default' or destination.exists() and any(destination.iterdir())
                and not _preinstalled_packages(destination)):
            return prepare_profile()
        source = migration_source(destination)
        if not needs_migration(source, destination):
            return prepare_profile()
    except InterruptedError:
        return None
    except (OSError, RuntimeError, ValueError) as failure:
        error = failure

    from PyQt5.QtCore import QObject, Qt, QUrl, QTimer, pyqtSignal
    from PyQt5.QtGui import QDesktopServices, QFontDatabase, QIcon
    from PyQt5.QtWidgets import (QApplication, QDialog, QDialogButtonBox, QLabel,
                                 QProgressBar, QVBoxLayout)
    from desktop_theme import apply_theme, system_theme
    from ui_theme import configure_application_display

    configure_application_display()
    app = QApplication([])
    theme, language = _appearance(source, destination)
    set_language(language, app)
    if theme == 'system':
        theme = system_theme()

    class RecoveryDialog(QDialog):
        busy = True

        def reject(self):
            if not self.busy:
                super().reject()

    dialog = RecoveryDialog()
    dialog.setObjectName('desktopPage')
    dialog.setWindowTitle('RenpyLens')
    dialog.setWindowIcon(QIcon(str(resource_path('assets', 'icon.png'))))
    dialog.setMinimumWidth(480)
    dialog.setWindowFlag(Qt.WindowContextHelpButtonHint, False)
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(20, 18, 20, 18)
    layout.setSpacing(12)
    label = QLabel()
    label.setObjectName('sectionTitle')
    label.setWordWrap(True)
    label.setTextFormat(Qt.PlainText)
    layout.addWidget(label)
    detail = QLabel()
    detail.setObjectName('subtle')
    detail.setTextInteractionFlags(Qt.TextSelectableByMouse)
    detail.setTextFormat(Qt.PlainText)
    detail.setWordWrap(True)
    layout.addWidget(detail)
    progress = QProgressBar()
    progress.setRange(0, 0)
    layout.addWidget(progress)
    buttons = QDialogButtonBox()
    open_source = buttons.addButton(str(tr('profile.open_old')), QDialogButtonBox.ActionRole)
    retry = buttons.addButton(str(tr('common.retry')), QDialogButtonBox.ActionRole)
    retry.setObjectName('primaryAction')
    fresh = buttons.addButton(str(tr('profile.use_new')), QDialogButtonBox.ActionRole)
    close = buttons.addButton(str(tr('common.close')), QDialogButtonBox.RejectRole)
    layout.addWidget(buttons)
    confirmation = QDialogButtonBox(QDialogButtonBox.Yes | QDialogButtonBox.No)
    confirmation.button(QDialogButtonBox.No).setDefault(True)
    layout.addWidget(confirmation)
    confirmation.hide()

    apply_theme(theme)
    # Use the same control tokens as the Tauri window while Python owns startup.
    themes = json.loads(resource_path('assets', 'ui', 'theme.json').read_text(encoding='utf-8'))
    tokens = {**themes['light'], **themes.get(theme, themes['dark'])}
    fonts = [font.strip(' "') for font in tokens['--rl-font'].split(',')]
    available = set(QFontDatabase().families())
    family = next((font for font in fonts if font in available), app.font().family())
    dialog.setAttribute(Qt.WA_StyledBackground)
    dialog.setStyleSheet(f"""
        QWidget {{ font-family: "{family}"; color: {tokens['--rl-foreground']};
            font-size: {tokens['--rl-control-font-size']}; }}
        #desktopPage {{ background-color: {tokens['--rl-background']}; }}
        QLabel#sectionTitle {{ font-size: 15px; }}
        QLabel#subtle {{ color: {tokens['--rl-muted']}; }}
        QPushButton {{ background-color: {tokens['--rl-surface']}; border: 1px solid {tokens['--rl-border']};
            min-height: {tokens['--rl-control-height']}; padding: 0 11px;
            border-radius: {tokens['--rl-control-radius']}; font-size: {tokens['--rl-control-font-size']}; }}
        QPushButton:hover {{ background: {tokens['--rl-hover']}; border-color: {tokens['--rl-border-hover']}; }}
        QPushButton:pressed {{ background: {tokens['--rl-pressed']}; }}
        QPushButton:focus {{ border-color: {tokens['--rl-accent']}; }}
        QPushButton#primaryAction {{ background: {tokens['--rl-accent']}; color: {tokens['--rl-on-accent']};
            border-color: {tokens['--rl-accent']}; }}
        QPushButton#primaryAction:hover {{ background: {tokens['--rl-accent-hover']}; }}
        QProgressBar {{ background-color: {tokens['--rl-surface']}; border: 1px solid {tokens['--rl-border']};
            border-radius: {tokens['--rl-control-radius']}; }}
        QProgressBar::chunk {{ background-color: {tokens['--rl-accent']}; border-radius: 4px; }}
    """)
    dialog.ensurePolished()
    for button in buttons.buttons() + confirmation.buttons():
        button.ensurePolished()
        button.setMinimumWidth(button.fontMetrics().horizontalAdvance(button.text()) + 28)

    class Result(QObject):
        phase = pyqtSignal(str)
        success = pyqtSignal(object)
        failure = pyqtSignal(object)

    signals = Result()
    prepared = None
    writable = True

    def set_phase(phase):
        label.setText(str(tr('profile.' + phase)))

    def succeeded(path):
        nonlocal prepared
        prepared = path
        dialog.accept()

    def failed(reason):
        nonlocal writable
        if isinstance(reason, shutil.Error):
            failures = reason.args[0]
            reason = '\n'.join(str(item[2]) for item in failures[:3])
        if isinstance(reason, Exception):
            writable = not isinstance(reason, ProfileError)
            reason = str(tr(reason.key, path=str(reason.directory))) if isinstance(reason, ProfileError) else str(reason)
        dialog.busy = False
        label.setText(str(tr('profile.failed')))
        detail.setText(str(reason)[:4000])
        detail.show()
        progress.hide()
        confirmation.hide()
        buttons.show()
        fresh.setEnabled(writable)
        dialog.adjustSize()

    def run(fresh_profile=False):
        dialog.busy = True
        set_phase('preparing')
        detail.hide()
        buttons.hide()
        confirmation.hide()
        progress.show()

        def prepare():
            try:
                path = prepare_profile(signals.phase.emit, fresh=fresh_profile)
            except Exception as error:
                signals.failure.emit(error)
            else:
                signals.success.emit(path)

        pool.submit(prepare)

    def choose_fresh():
        set_phase('confirm_new')
        detail.hide()
        buttons.hide()
        confirmation.show()
        confirmation.button(QDialogButtonBox.No).setFocus()
        dialog.adjustSize()

    def show_source():
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(source))):
            detail.setText(f'{detail.text()}\n{source}')

    signals.phase.connect(set_phase)
    signals.success.connect(succeeded)
    signals.failure.connect(failed)
    open_source.clicked.connect(show_source)
    retry.clicked.connect(lambda: run())
    fresh.clicked.connect(choose_fresh)
    confirmation.accepted.connect(lambda: run(True))
    confirmation.rejected.connect(lambda: failed(detail.text()))
    close.clicked.connect(dialog.reject)
    timer = QTimer(dialog)
    def cancel_requested():
        try:
            _cancelled()
        except InterruptedError:
            dialog.done(QDialog.Rejected)
    timer.timeout.connect(cancel_requested)
    timer.start(100)
    with ThreadPoolExecutor(max_workers=1) as pool:
        if error:
            failed(error)
        else:
            run()
        dialog.exec()
    return prepared
