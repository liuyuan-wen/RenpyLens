"""Show the legacy profile migration before the desktop opens its data files."""

from concurrent.futures import ThreadPoolExecutor
import json
import os
import shutil
import sys

from application_paths import resource_path
from i18n import manager as i18n_manager, set_language, tr
from profile_migration import (
    migration_source, needs_migration, prepare_profile, preflight_profile,
    resolve_manual_source, ProfileError, _cancelled, _preinstalled_packages,
)
from renpylens_sdk.paths import profile_directory, _profile_location


def _format_size(num_bytes):
    value = float(max(0, int(num_bytes)))
    for unit in ('B', 'KB', 'MB', 'GB', 'TB'):
        if value < 1024.0 or unit == 'TB':
            if unit == 'B':
                return f'{int(value)} B'
            if unit == 'KB':
                return f'{value:.0f} KB'
            return f'{value:.2f} {unit}' if unit in ('GB', 'TB') else f'{value:.1f} {unit}'
        value /= 1024.0
    return f'{int(num_bytes)} B'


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
    selected_source = None
    error = None
    try:
        preflight_profile(destination)
        if (_profile_location()[1] != 'default' or destination.exists() and any(destination.iterdir())
                and not _preinstalled_packages(destination)):
            return prepare_profile()
        source = migration_source(destination)
        selected_source = source
        if not needs_migration(source, destination):
            return prepare_profile()
    except InterruptedError:
        return None
    except (OSError, RuntimeError, ValueError) as failure:
        error = failure

    from PyQt5.QtCore import QObject, Qt, QUrl, QTimer, pyqtSignal
    from PyQt5.QtGui import QDesktopServices, QFont, QFontDatabase, QIcon
    from PyQt5.QtWidgets import (QApplication, QDialog, QDialogButtonBox, QFileDialog,
                                 QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout, QWidget)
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
    source_label = QLabel()
    source_label.setObjectName('subtle')
    source_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
    source_label.setTextFormat(Qt.PlainText)
    source_label.setWordWrap(True)
    layout.addWidget(source_label)
    source_label.hide()
    progress_label = QLabel()
    progress_label.setObjectName('subtle')
    progress_label.setTextFormat(Qt.PlainText)
    progress_label.setWordWrap(True)
    layout.addWidget(progress_label)
    progress_label.hide()
    detail = QLabel()
    detail.setObjectName('subtle')
    detail.setTextInteractionFlags(Qt.TextSelectableByMouse)
    detail.setTextFormat(Qt.PlainText)
    detail.setWordWrap(True)
    layout.addWidget(detail)
    progress = QProgressBar()
    progress.setRange(0, 0)
    progress.setTextVisible(False)
    layout.addWidget(progress)
    folder_actions = QWidget()
    folder_layout = QHBoxLayout(folder_actions)
    folder_layout.setContentsMargins(0, 0, 0, 0)
    folder_layout.setSpacing(8)
    choose_source = QPushButton(str(tr('profile.choose_old')))
    open_source = QPushButton(str(tr('profile.open_old')))
    folder_layout.addWidget(choose_source)
    folder_layout.addWidget(open_source)
    folder_layout.addStretch(1)
    layout.addWidget(folder_actions)
    buttons = QDialogButtonBox()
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
    if sys.platform == 'win32':
        locale_preferred = {
            'zh_CN': ['Microsoft YaHei UI', 'Microsoft YaHei', 'Segoe UI'],
            'zh_TW': ['Microsoft JhengHei UI', 'Microsoft JhengHei', 'Microsoft YaHei UI', 'Microsoft YaHei'],
            'ja_JP': ['Yu Gothic UI', 'Meiryo UI', 'Meiryo', 'Microsoft YaHei UI'],
            'ko_KR': ['Malgun Gothic', 'Microsoft YaHei UI'],
        }.get(i18n_manager().locale, ['Segoe UI Variable', 'Segoe UI', 'Microsoft YaHei UI', 'Microsoft YaHei'])
        ordered = [*locale_preferred, *fonts]
    else:
        ordered = fonts
    family = next((font for font in ordered if font in available), app.font().family())
    fallbacks = [font for font in dict.fromkeys([*ordered, 'Microsoft YaHei UI', 'Microsoft YaHei', 'Yu Gothic UI', 'Malgun Gothic'])
                 if font != family and font in available]
    if fallbacks:
        QFont.insertSubstitutions(family, fallbacks)
    dialog.setAttribute(Qt.WA_StyledBackground)
    dialog.setStyleSheet(f"""
        QWidget {{ font-family: "{family}"; color: {tokens['--rl-foreground']};
            font-size: {tokens['--rl-control-font-size']}; }}
        #desktopPage {{ background-color: {tokens['--rl-background']}; }}
        QLabel#sectionTitle {{ font-size: 15px; font-weight: 600; }}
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
            min-height: 8px; max-height: 8px; border-radius: 4px; }}
        QProgressBar::chunk {{ background-color: {tokens['--rl-accent']}; border-radius: 3px; }}
    """)
    dialog.ensurePolished()
    for button in [choose_source, open_source, *buttons.buttons(), *confirmation.buttons()]:
        button.ensurePolished()
        button.setMinimumWidth(button.fontMetrics().horizontalAdvance(button.text()) + 28)

    class Result(QObject):
        phase = pyqtSignal(str)
        progress_update = pyqtSignal(str, object, object, int, int)
        success = pyqtSignal(object)
        failure = pyqtSignal(object)

    signals = Result()
    prepared = None
    writable = True

    def set_phase(phase):
        label.setText(str(tr('profile.' + phase)))

    def update_progress(phase, done_bytes, total_bytes, done_files, total_files):
        label.setText(str(tr('profile.' + phase)))
        if total_bytes > 0:
            ratio = min(1.0, max(0.0, done_bytes / total_bytes))
        elif total_files > 0:
            ratio = min(1.0, max(0.0, done_files / total_files))
        else:
            ratio = None
        if ratio is None:
            progress.setRange(0, 0)
            progress_label.hide()
        else:
            was_hidden = progress_label.isHidden()
            progress.setRange(0, 1000)
            progress.setValue(int(round(ratio * 1000)))
            progress_label.setText(str(tr(
                'profile.progress_stats',
                done_files=f'{done_files:,}',
                total_files=f'{total_files:,}',
                done_size=_format_size(done_bytes),
                total_size=_format_size(total_bytes),
                percent=int(round(ratio * 100)),
            )))
            progress_label.show()
            if was_hidden:
                dialog.adjustSize()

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
        if source != destination and source.exists():
            source_label.setText(str(tr('profile.source_path', path=str(source))))
            source_label.show()
        else:
            source_label.hide()
        progress_label.hide()
        detail.setText(str(reason)[:4000])
        detail.show()
        progress.hide()
        confirmation.hide()
        folder_actions.show()
        buttons.show()
        choose_source.setEnabled(writable)
        open_source.setEnabled(source.is_dir() and source != destination)
        fresh.setEnabled(writable)
        dialog.adjustSize()

    def run(fresh_profile=False):
        dialog.busy = True
        set_phase('preparing')
        if not fresh_profile and source != destination and source.exists():
            source_label.setText(str(tr('profile.source_path', path=str(source))))
            source_label.show()
        else:
            source_label.hide()
        progress_label.hide()
        progress.setRange(0, 0)
        detail.hide()
        folder_actions.hide()
        buttons.hide()
        confirmation.hide()
        progress.show()
        dialog.adjustSize()

        def prepare():
            try:
                path = prepare_profile(
                    signals.phase.emit,
                    fresh=fresh_profile,
                    source=None if fresh_profile else selected_source,
                    on_progress=signals.progress_update.emit,
                )
            except Exception as error:
                signals.failure.emit(error)
            else:
                signals.success.emit(path)

        pool.submit(prepare)

    def choose_fresh():
        set_phase('confirm_new')
        source_label.hide()
        progress_label.hide()
        detail.hide()
        folder_actions.hide()
        buttons.hide()
        confirmation.show()
        confirmation.button(QDialogButtonBox.No).setFocus()
        dialog.adjustSize()

    def pick_source():
        nonlocal source, selected_source
        start_dir = str(source.parent if source.exists() else destination.parent)
        chosen = QFileDialog.getExistingDirectory(dialog, str(tr('profile.choose_old_title')), start_dir)
        if not chosen:
            return
        try:
            resolved = resolve_manual_source(chosen, destination)
        except ValueError:
            failed(str(tr('profile.invalid_old_folder', path=chosen)))
            return
        source = resolved
        selected_source = resolved
        run()

    def show_source():
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(source))):
            detail.setText(f'{detail.text()}\n{source}')

    signals.phase.connect(set_phase)
    signals.progress_update.connect(update_progress)
    signals.success.connect(succeeded)
    signals.failure.connect(failed)
    choose_source.clicked.connect(pick_source)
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
