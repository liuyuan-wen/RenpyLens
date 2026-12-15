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
import stat
import errno
import uuid

from renpylens_sdk.paths import profile_directory, _profile_location
from plugin_runtime.feature_packages import GAME_TOOL_PLUGIN_IDS, NATIVE_PLUGIN_IDS, PREINSTALLED_PLUGIN_IDS, REQUIRED_PLUGINS


def legacy_directory():
    if sys.platform == 'win32':
        return Path(os.environ.get('APPDATA') or Path.home() / 'AppData/Roaming') / 'RenpyLens'
    if sys.platform == 'darwin':
        return Path.home() / 'Library/Application Support/RenpyLens'
    return Path.home() / '.renpylens'


def _io_path(path):
    """Allow migrated cache filenames beyond the Windows MAX_PATH limit."""
    path = Path(path)
    if sys.platform != 'win32':
        return path
    value = str(path.absolute())
    if value.startswith('\\\\?\\'):
        return Path(value)
    if value.startswith('\\\\'):
        return Path('\\\\?\\UNC\\' + value[2:])
    return Path('\\\\?\\' + value)


def digest(path):
    with path.open('rb') as stream:
        result = hashlib.sha256()
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            _cancelled()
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
    from plugin_runtime.source_packages import native_distribution_directory, official_root
    for package in packages:
        source = (official_root() / package.name if package.name in GAME_TOOL_PLUGIN_IDS
                  else native_distribution_directory(package.name))
        if not source.is_dir() or _linked(package):
            return []
        installed = _snapshot(package)
        if installed != _snapshot(source, skip_caches=True) and not _known_native_seed(package, source, installed):
            return []
    return packages


def _known_native_seed(package, source, snapshot):
    from plugin_runtime.bundled import _OFFICIAL_RECEIPTS, _verified_distribution, _receipt_id
    if package.name not in _OFFICIAL_RECEIPTS:
        return False
    try:
        components = _verified_distribution(package, package.name)
        allowed = {'LICENSE'}
        if (package/'LICENSE').read_bytes() != (source/'LICENSE').read_bytes():
            return False
        for relative, (info, manifest) in components.items():
            if _receipt_id(info, manifest) not in _OFFICIAL_RECEIPTS[package.name].get(relative.as_posix(), ()):
                return False
            shipped = json.loads((source/relative/'plugin.json').read_bytes())
            if any(manifest.get(key) != shipped.get(key) for key in ('usage', 'locales')):
                return False
            allowed.update((relative/name).as_posix() for name in ('plugin.json', 'build-info.json', info['binary']))
        allowed.update(parent.as_posix() for name in tuple(allowed)
                       for parent in Path(name).parents if parent != Path('.'))
        return set(snapshot) == allowed
    except (OSError, ValueError, KeyError, TypeError):
        return False


def migration_source(destination):
    if sys.platform == 'win32':
        local = Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData/Local') / 'RenpyLens/data'
        if local.resolve() != destination.resolve() and local.is_dir() and any(path.name != 'logs' for path in local.iterdir()):
            return local
    return legacy_directory()


def _linked(path):
    info = path.lstat()
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, 'st_file_attributes', 0) & 0x400)


def _cancelled():
    marker = os.environ.get('RENPYLENS_PROFILE_CANCEL_FILE')
    if marker and Path(marker).exists():
        raise InterruptedError('Profile preparation cancelled')


def _snapshot(directory, *, skip_caches=False):
    directory = _io_path(directory)
    result = {}
    for parent, folders, files in os.walk(directory, followlinks=False):
        if skip_caches:
            folders[:] = [name for name in folders if name not in ('node_modules', '__pycache__', '.git')]
        for name in sorted(folders + files):
            _cancelled()
            path = Path(parent) / name
            if _linked(path):
                raise ValueError('Profile migration requires regular files, not links or junctions')
            result[path.relative_to(directory).as_posix()] = digest(path) if path.is_file() else None
    return result


class ProfileError(RuntimeError):
    def __init__(self, key, directory):
        self.key, self.directory = key, Path(directory)
        super().__init__(f'{key}: {directory}')


def check_writable(directory):
    """Probe actual writes and renames without changing existing profile files."""
    directory = Path(directory)
    temporary = None
    try:
        try:
            probe = directory / ('.renpylens-write-' + uuid.uuid4().hex)
            # tempfile.mkdtemp retries Windows PermissionError when os.access()
            # reports writable despite an ACL deny. One unique mkdir is enough.
            probe.mkdir()
            temporary = probe
            path = Path(temporary) / 'probe'
            with path.open('xb') as stream:
                stream.write(b'RenpyLens permission probe')
                stream.flush()
                os.fsync(stream.fileno())
            path.rename(path.with_name('renamed'))
        finally:
            # Do not recursively retry/chmod an ACL-denied directory. Only remove
            # the probe names we created, then report the original write failure.
            if temporary is not None:
                for name in ('probe', 'renamed'):
                    (Path(temporary) / name).unlink(missing_ok=True)
                Path(temporary).rmdir()
    except OSError as error:
        key = 'profile.disk_full' if error.errno == errno.ENOSPC or getattr(error, 'winerror', None) == 112 else 'profile.not_writable'
        raise ProfileError(key, directory) from error


def preflight_profile(destination):
    destination = Path(destination)
    parent = destination
    while not parent.exists():
        parent = parent.parent
    check_writable(parent)
    if destination.exists():
        check_writable(destination)
        webview = destination / 'webview'
        if webview.exists():
            check_writable(webview)


class _CopyCancelled(Exception):
    """Bypass copytree's aggregation of OSError, including InterruptedError."""


def _copy_file(source, destination):
    source, destination = _io_path(source), _io_path(destination)
    try:
        with open(source, 'rb') as reader, open(destination, 'xb') as writer:
            for block in iter(lambda: reader.read(1024 * 1024), b''):
                _cancelled()
                writer.write(block)
        shutil.copystat(source, destination)
    except InterruptedError as error:
        raise _CopyCancelled() from error
    return destination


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
    source, destination = Path(source), Path(destination)
    for path in (source, destination):
        if any(p.exists() and _linked(p) for p in (path, *path.parents)):
            raise ValueError('Profile migration requires directories without links or junctions')
    source, destination = source.resolve(), destination.resolve()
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
        before = _snapshot(source)
        try:
            shutil.copytree(_io_path(source), _io_path(stage), dirs_exist_ok=True, copy_function=_copy_file)
        except _CopyCancelled as error:
            raise InterruptedError('Profile preparation cancelled') from error
        progress('verify')
        after = _snapshot(source)
        copied = _snapshot(stage)
        if before != after or before != copied:
            raise RuntimeError('Profile changed during migration; close RenpyLens and retry')
        config = stage / 'config.json'
        values = json.loads(config.read_text(encoding='utf-8-sig')) if config.is_file() else {}
        if not isinstance(values, dict):
            raise ValueError('Profile config.json must contain an object')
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
        (stage / 'plugin-development.json').unlink(missing_ok=True)
        sequence = 1
        while receipt.exists():
            sequence += 1
            receipt = stage / f'migration-{sequence}.json'
        receipt.write_text(json.dumps({
            'source': str(source), 'files': sum(value is not None for value in before.values()), 'sha256': before,
            'original_retained': True,
        }, ensure_ascii=False, indent=2), encoding='utf-8')
        _check_source_closed(source)
        _cancelled()
        if _snapshot(source) != before:
            raise RuntimeError('Profile changed during migration; close RenpyLens and retry')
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
            if destination.exists():
                if any(destination.iterdir()):
                    raise RuntimeError('Portable profile changed during migration; close RenpyLens and retry')
                destination.rmdir()
            stage.rename(destination)
        return True
    finally:
        if stage.exists():
            shutil.rmtree(stage)


def needs_migration(source, destination):
    if (destination / '.migration-skipped').exists():
        return False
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
    _cancelled()
    preflight_profile(destination)
    if _profile_location()[1] == 'default':
        unused = not destination.exists() or not any(destination.iterdir()) or bool(_preinstalled_packages(destination))
        if unused:
            source = migration_source(destination)
        if unused and (fresh or needs_migration(source, destination)):
            with _profile_write_lock(destination):
                if fresh:
                    if destination.exists() and any(destination.iterdir()) and not _preinstalled_packages(destination):
                        raise RuntimeError('Portable profile changed during preparation')
                    destination.mkdir(parents=True, exist_ok=True)
                    (destination / '.migration-skipped').touch(exist_ok=True)
                else:
                    migrate_profile(source, destination, progress)
    destination.mkdir(parents=True, exist_ok=True)
    preflight_profile(destination)
    return destination
