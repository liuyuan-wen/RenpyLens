"""Copy a legacy profile before startup; publish only fully verified data."""
from contextlib import closing, contextmanager
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile

from renpylens_sdk.paths import application_directory, profile_directory
from plugin_runtime.feature_packages import GAME_TOOL_PLUGIN_IDS, NATIVE_PLUGIN_IDS, PREINSTALLED_PLUGIN_IDS, REQUIRED_PLUGINS


def legacy_directory():
    if sys.platform == 'win32':
        return Path(os.environ.get('APPDATA', Path.home())) / 'RenpyLens'
    if sys.platform == 'darwin':
        return Path.home() / 'Library/Application Support/RenpyLens'
    return Path.home() / '.renpylens'


def digest(path):
    with path.open('rb') as stream:
        result = hashlib.sha256()
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            result.update(block)
        return result.hexdigest()


def _preinstalled_packages(profile):
    plugins = profile/'plugins'
    if (not plugins.is_dir() or plugins.is_symlink()
            or set(profile.iterdir()) != {plugins}):
        return []
    packages = list(plugins.iterdir())
    package_ids = {path.name for path in packages}
    if package_ids not in (PREINSTALLED_PLUGIN_IDS, NATIVE_PLUGIN_IDS, GAME_TOOL_PLUGIN_IDS):
        return []
    if not all(path.is_dir() and not path.is_symlink() and (path/'plugin.json').is_file() for path in packages):
        return []
    return packages


def migration_source(destination):
    if sys.platform == 'win32':
        portable = application_directory() / 'data'
        if (portable.resolve() != destination.resolve() and portable.is_dir()
                and any(portable.iterdir()) and not _preinstalled_packages(portable)):
            return portable
    return legacy_directory()


def _check_source_closed(source):
    database = source / 'translation_cache.db'
    if sys.platform != 'win32' or not database.is_file():
        return
    import ctypes
    from ctypes import wintypes

    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    open_file = kernel.CreateFileW
    open_file.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD, wintypes.LPVOID,
                          wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    open_file.restype = wintypes.HANDLE
    handle = open_file(str(database), 0x80000000, 0, None, 3, 0x80, None)
    if handle == ctypes.c_void_p(-1).value:
        error = ctypes.get_last_error()
        if error in (32, 33):
            raise RuntimeError('The old profile is in use; close RenpyLens and retry')
        raise ctypes.WinError(error)
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)
    kernel.CloseHandle(handle)


def _installed_preinstalled_paths(plugins):
    """Portable profiles predating the release layout can use different names."""
    paths = {}
    for path in sorted(plugins.glob('*/plugin.json')):
        if path.parent.name.startswith('.'):
            continue
        try:
            metadata = json.loads(path.read_text(encoding='utf-8-sig'))
        except (OSError, ValueError):
            continue
        if not isinstance(metadata, dict):
            continue
        plugin_id = metadata.get('id')
        if isinstance(plugin_id, str) and plugin_id in PREINSTALLED_PLUGIN_IDS:
            paths.setdefault(plugin_id, []).append(path.parent)
    return paths


def migrate_profile(source, destination, progress=lambda _: None):
    """Migrate into an unused portable profile, which may ship with feature packages."""
    source, destination = Path(source).resolve(), Path(destination).resolve()
    if source == destination or not source.is_dir():
        return False
    if source in destination.parents or destination in source.parents:
        raise ValueError('Profile directories must not contain each other')
    preinstalled = []
    if destination.exists():
        preinstalled = _preinstalled_packages(destination)
        if any(destination.iterdir()) and not preinstalled:
            return False
    _check_source_closed(source)
    if destination.exists():
        if not preinstalled:
            destination.rmdir()
    destination.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix='.renpylens-migration-', dir=destination.parent))
    try:
        progress('copy')
        if any(p.is_symlink() for p in source.rglob('*')):
            raise ValueError('Profile migration requires regular files, not symbolic links')
        before = {str(p.relative_to(source)): digest(p) for p in source.rglob('*') if p.is_file()}
        shutil.copytree(source, stage, dirs_exist_ok=True)
        progress('verify')
        after = {str(p.relative_to(source)): digest(p) for p in source.rglob('*') if p.is_file()}
        copied = {str(p.relative_to(stage)): digest(p) for p in stage.rglob('*') if p.is_file()}
        if before != after or before != copied:
            raise RuntimeError('Profile changed during migration; close RenpyLens and retry')
        config = stage / 'config.json'
        values = json.loads(config.read_text(encoding='utf-8-sig')) if config.is_file() else {}
        if preinstalled:
            from plugin_runtime.bundled import tool_previously_installed, upgrade_legacy_preinstalled
            receipts = (values.get('plugins') or {}) if isinstance(values, dict) else {}
            plugins = stage/'plugins'
            installed_by_id = _installed_preinstalled_paths(plugins)
            for package in preinstalled:
                plugin_id = package.name
                installed = installed_by_id.get(plugin_id, [])
                if installed:
                    if len(installed) == 1 and plugin_id in NATIVE_PLUGIN_IDS:
                        upgrade_legacy_preinstalled(package, installed[0], plugin_id)
                elif not (plugins/plugin_id).exists():
                    previous_install = (tool_previously_installed(receipts.get(plugin_id))
                                        if plugin_id in GAME_TOOL_PLUGIN_IDS else plugin_id in receipts)
                    if not previous_install or plugin_id in REQUIRED_PLUGINS:
                        shutil.copytree(package, plugins/plugin_id)
        database = stage / 'translation_cache.db'
        if database.is_file():
            # Opening the copy also recovers a copied WAL before integrity checks.
            with closing(sqlite3.connect(str(database))) as connection:
                if connection.execute('PRAGMA quick_check').fetchall() != [('ok',)]:
                    raise RuntimeError('Migrated translation database failed integrity check')
                if connection.execute("SELECT 1 FROM sqlite_master WHERE name='game_media'").fetchone():
                    for game, identity, raw in connection.execute('SELECT game_id,id,data FROM game_media').fetchall():
                        item = json.loads(raw)
                        changed = False
                        for field in ('file', 'thumbnail_file'):
                            if item.get(field):
                                try:
                                    relative = Path(item[field]).relative_to(source / 'game_media')
                                except ValueError:
                                    continue
                                item[field] = relative.as_posix()
                                changed = True
                        if changed:
                            connection.execute('UPDATE game_media SET data=? WHERE game_id=? AND id=?',
                                               (json.dumps(item, ensure_ascii=False), game, identity))
                    connection.commit()
        receipt = stage / 'migration.json'
        sequence = 1
        while receipt.exists():
            sequence += 1
            receipt = stage / f'migration-{sequence}.json'
        receipt.write_text(json.dumps({
            'source': str(source), 'files': len(before), 'sha256': before,
            'original_retained': True,
        }, ensure_ascii=False, indent=2), encoding='utf-8')
        _check_source_closed(source)
        if preinstalled:
            with tempfile.TemporaryDirectory(prefix='.renpylens-migration-', dir=destination.parent) as temporary:
                backup = Path(temporary)/'preinstalled'
                if set(_preinstalled_packages(destination)) != set(preinstalled):
                    raise RuntimeError('Portable profile changed during migration; close RenpyLens and retry')
                destination.rename(backup)
                try:
                    stage.rename(destination)
                except BaseException:
                    backup.rename(destination)
                    raise
        else:
            stage.rename(destination)
        return True
    finally:
        if stage.exists():
            shutil.rmtree(stage)


def needs_migration(source, destination):
    if source.resolve() == destination.resolve() or not source.is_dir():
        return False
    return not destination.exists() or not any(destination.iterdir()) or bool(_preinstalled_packages(destination))


@contextmanager
def _profile_write_lock(destination):
    # The lock lives beside the destination so it survives the final directory rename.
    destination.parent.mkdir(parents=True, exist_ok=True)
    with (destination.parent / f'.{destination.name}-migration.lock').open('a+b') as handle:
        try:
            if sys.platform == 'win32':
                import msvcrt
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as error:
            raise RuntimeError('Another RenpyLens instance is preparing this data directory') from error
        yield


def prepare_profile(progress=lambda _: None, *, fresh=False):
    destination = profile_directory()
    if not os.environ.get('RENPYLENS_CONFIG_DIR'):
        source = migration_source(destination)
        if fresh or needs_migration(source, destination):
            with _profile_write_lock(destination):
                if fresh:
                    destination.mkdir(parents=True, exist_ok=True)
                    (destination / '.migration-skipped').touch(exist_ok=True)
                else:
                    migrate_profile(source, destination, progress)
    destination.mkdir(parents=True, exist_ok=True)
    return destination
