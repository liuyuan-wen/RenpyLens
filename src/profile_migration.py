"""Copy a legacy profile before startup; publish only fully verified data."""
from contextlib import closing, contextmanager
import hashlib
import json
import math
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
import stat
import errno
import threading
import time
import uuid

from renpylens_sdk.paths import profile_directory, _profile_location
from plugin_runtime.feature_packages import GAME_TOOL_PLUGIN_IDS, NATIVE_PLUGIN_IDS, PREINSTALLED_PLUGIN_IDS, REQUIRED_PLUGINS

_MIGRATION_SKIP_DIRS = frozenset({'webview'})
_USER_DATA_FILES = ('config.json', 'config.backup.json', 'translation_cache.db')
_ACTIVITY_FILES = (
    'config.json', 'config.backup.json',
    'translation_cache.db', 'translation_cache.db-wal',
    'desktop-session.json', 'migration.json',
)
_PORTABLE_REGISTRY_LIMIT = 12
_MAX_SIBLING_SCAN = 256
_COPY_BUFFER_SIZE = 4 * 1024 * 1024
_PROGRESS_INTERVAL_S = 0.05
_RECENT_MTIME_WINDOW_NS = 2_000_000_000
_copy_state = threading.local()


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


def digest(path, on_bytes=None):
    with path.open('rb') as stream:
        result = hashlib.sha256()
        for block in iter(lambda: stream.read(_COPY_BUFFER_SIZE), b''):
            _cancelled()
            result.update(block)
            if on_bytes is not None:
                on_bytes(len(block))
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


def portable_registry_path():
    if sys.platform == 'win32':
        root = Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData/Local') / 'RenpyLens'
    elif sys.platform == 'darwin':
        root = Path.home() / 'Library/Application Support/RenpyLens'
    else:
        root = Path(os.environ.get('XDG_STATE_HOME') or Path.home() / '.local/state') / 'RenpyLens'
    return root / 'portable-profiles.json'


def _canonical_key(path):
    raw = str(path)
    if sys.platform == 'win32':
        if raw.startswith('\\\\?\\UNC\\'):
            raw = '\\\\' + raw[8:]
        elif raw.startswith('\\\\?\\'):
            raw = raw[4:]
    try:
        resolved = str(Path(raw).resolve())
    except OSError:
        resolved = os.path.abspath(raw)
    return os.path.normcase(resolved)


def _has_linked_ancestor(path):
    path = Path(path)
    try:
        return any(os.path.lexists(part) and _linked(part) for part in (path, *path.parents))
    except OSError:
        return True


def _in_temp_directory(path):
    try:
        return Path(path).resolve().is_relative_to(Path(tempfile.gettempdir()).resolve())
    except (OSError, ValueError):
        return False


def _paths_overlap(first, second):
    first, second = Path(first).resolve(), Path(second).resolve()
    return first == second or first in second.parents or second in first.parents


def _is_portable_install(directory):
    directory = Path(directory)
    try:
        if not directory.is_dir() or _has_linked_ancestor(directory):
            return False
    except OSError:
        return False
    if sys.platform == 'darwin':
        app = directory / 'RenpyLens.app'
        manifest = directory / 'portable-manifest.json'
        try:
            if os.path.lexists(app) and not _linked(app) and app.is_dir():
                return True
            if os.path.lexists(manifest) and not _linked(manifest) and manifest.is_file():
                return True
        except OSError:
            return False
        return False
    markers = ('portable-manifest.json', 'RenpyLens.exe') if sys.platform == 'win32' else ('portable-manifest.json', 'RenpyLens')
    for name in markers:
        candidate = directory / name
        try:
            if os.path.lexists(candidate) and not _linked(candidate) and candidate.is_file():
                return True
        except OSError:
            continue
    return False


def _install_version(install_dir):
    manifest = Path(install_dir) / 'portable-manifest.json'
    try:
        if os.path.lexists(manifest) and not _linked(manifest) and manifest.is_file():
            payload = json.loads(manifest.read_text(encoding='utf-8-sig'))
            version = payload.get('version') if isinstance(payload, dict) else None
            if isinstance(version, str):
                return version.strip()
    except (OSError, ValueError):
        pass
    return ''


def _has_migratable_user_data(profile):
    profile = Path(profile)
    try:
        if not profile.is_dir() or _has_linked_ancestor(profile):
            return False
        for name in _USER_DATA_FILES:
            candidate = profile / name
            if os.path.lexists(candidate) and not _linked(candidate) and candidate.is_file():
                return True
        media = profile / 'game_media'
        if os.path.lexists(media) and not _linked(media) and media.is_dir() and any(media.iterdir()):
            return True
        plugins = profile / 'plugins'
        if (os.path.lexists(plugins) and not _linked(plugins) and plugins.is_dir()
                and any(plugins.iterdir()) and not _preinstalled_packages(profile)):
            return True
    except OSError:
        return False
    return False


def _migration_ancestors(profile):
    ancestors = set()
    profile = Path(profile)
    try:
        receipts = [profile / 'migration.json', *sorted(profile.glob('migration-*.json'))]
    except OSError:
        return ancestors
    for receipt in receipts[:32]:
        try:
            if not os.path.lexists(receipt) or _linked(receipt) or not receipt.is_file():
                continue
            payload = json.loads(receipt.read_text(encoding='utf-8-sig'))
            source = payload.get('source') if isinstance(payload, dict) else None
            if isinstance(source, str) and source.strip():
                ancestors.add(_canonical_key(source))
        except (OSError, ValueError):
            continue
    return ancestors


def _profile_activity_timestamp(profile, recorded_updated_at=0.0):
    latest = 0.0
    if isinstance(recorded_updated_at, (int, float)) and math.isfinite(recorded_updated_at) and recorded_updated_at > 0:
        latest = float(recorded_updated_at)
    profile = Path(profile)
    for name in _ACTIVITY_FILES:
        try:
            candidate = profile / name
            if os.path.lexists(candidate) and not _linked(candidate) and candidate.is_file():
                latest = max(latest, candidate.stat().st_mtime)
        except OSError:
            continue
    try:
        for receipt in sorted(profile.glob('migration-*.json'))[:32]:
            if os.path.lexists(receipt) and not _linked(receipt) and receipt.is_file():
                latest = max(latest, receipt.stat().st_mtime)
    except OSError:
        pass
    return latest


def _is_recordable_portable_profile(destination):
    if not getattr(sys, 'frozen', False):
        return False
    if _profile_location()[1] != 'default':
        return False
    destination = Path(destination)
    if _has_linked_ancestor(destination):
        return False
    if not _is_portable_install(destination.parent):
        return False
    registry = portable_registry_path()
    if _in_temp_directory(destination) and not _in_temp_directory(registry):
        return False
    return True


def _read_portable_registry():
    registry = portable_registry_path()
    try:
        if not os.path.lexists(registry) or _has_linked_ancestor(registry) or not registry.is_file():
            return []
        payload = json.loads(registry.read_text(encoding='utf-8-sig'))
    except (OSError, ValueError):
        return []
    entries = payload.get('profiles') if isinstance(payload, dict) else None
    if not isinstance(entries, list):
        return []
    result = []
    for item in entries:
        if not isinstance(item, dict):
            continue
        data_dir = item.get('data_dir')
        if not isinstance(data_dir, str) or not data_dir.strip():
            continue
        updated_at = item.get('updated_at', 0.0)
        if not isinstance(updated_at, (int, float)) or not math.isfinite(updated_at) or updated_at < 0:
            updated_at = 0.0
        result.append({
            'data_dir': data_dir,
            'install_dir': item.get('install_dir', '') if isinstance(item.get('install_dir'), str) else '',
            'version': item.get('version', '') if isinstance(item.get('version'), str) else '',
            'updated_at': float(updated_at),
        })
    return result


def record_portable_profile(destination, *, version=None):
    """Record a frozen portable profile path so future full-ZIP installs can migrate it."""
    if not _is_recordable_portable_profile(destination):
        return False
    registry = portable_registry_path()
    if _has_linked_ancestor(registry):
        return False
    destination = Path(destination).resolve()
    install_dir = destination.parent
    key = _canonical_key(destination)
    entries = [item for item in _read_portable_registry() if _canonical_key(item['data_dir']) != key]
    entries.insert(0, {
        'data_dir': str(destination),
        'install_dir': str(install_dir),
        'version': version.strip() if isinstance(version, str) else _install_version(install_dir),
        'updated_at': time.time(),
    })
    entries.sort(key=lambda item: item['updated_at'], reverse=True)
    payload = json.dumps({'schema': 1, 'profiles': entries[:_PORTABLE_REGISTRY_LIMIT]}, ensure_ascii=False, indent=2)
    temporary = None
    try:
        registry.parent.mkdir(parents=True, exist_ok=True)
        if _has_linked_ancestor(registry.parent):
            return False
        temporary = registry.parent / f'.portable-profiles-{uuid.uuid4().hex}.tmp'
        with temporary.open('x', encoding='utf-8') as stream:
            stream.write(payload)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, registry)
        return True
    except OSError:
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass
        return False


def _scan_portable_children(container, *, exclude_install, budget):
    found = []
    try:
        if not container.is_dir() or _has_linked_ancestor(container):
            return found
        entries = list(os.scandir(container))
    except OSError:
        return found
    for entry in entries:
        if budget[0] <= 0:
            break
        try:
            if not entry.is_dir(follow_symlinks=False):
                continue
        except OSError:
            continue
        budget[0] -= 1
        child = Path(entry.path)
        try:
            if _linked(child):
                continue
            resolved = child.resolve()
        except OSError:
            continue
        if _paths_overlap(resolved, exclude_install):
            continue
        if _is_portable_install(resolved):
            found.append(resolved / 'data')
            continue
        # Handle Windows "Extract All" double-wrapped folders (e.g. RenpyLens_v2.1.0/RenpyLens_v2.1.0/).
        try:
            nested_dirs = [sub for sub in os.scandir(resolved) if sub.is_dir(follow_symlinks=False)]
        except OSError:
            continue
        if len(nested_dirs) > 8:
            nested_dirs = [sub for sub in nested_dirs if sub.name.lower().startswith('renpylens')][:4]
        elif len(nested_dirs) > 1:
            nested_dirs = [sub for sub in nested_dirs if sub.name.lower().startswith('renpylens')]
        for sub in nested_dirs:
            if budget[0] <= 0:
                break
            budget[0] -= 1
            sub_path = Path(sub.path)
            try:
                if _linked(sub_path):
                    continue
                sub_resolved = sub_path.resolve()
            except OSError:
                continue
            if not _paths_overlap(sub_resolved, exclude_install) and _is_portable_install(sub_resolved):
                found.append(sub_resolved / 'data')
    return found


def _sibling_portable_profiles(destination):
    destination = Path(destination)
    try:
        install_dir = destination.parent.resolve()
    except OSError:
        return []
    parent_dir = install_dir.parent
    if parent_dir == install_dir:
        return []
    budget = [_MAX_SIBLING_SCAN]
    candidates = _scan_portable_children(parent_dir, exclude_install=install_dir, budget=budget)
    grandparent = parent_dir.parent
    if grandparent != parent_dir and budget[0] > 0:
        try:
            sibling_dirs = [entry for entry in os.scandir(parent_dir) if entry.is_dir(follow_symlinks=False)]
        except OSError:
            sibling_dirs = []
        if len(sibling_dirs) == 1:
            candidates.extend(_scan_portable_children(grandparent, exclude_install=install_dir, budget=budget))
    return [candidate for candidate in candidates if _has_migratable_user_data(candidate)]


def _legacy_migration_source(destination):
    if sys.platform == 'win32':
        local = Path(os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData/Local') / 'RenpyLens/data'
        if local.resolve() != destination.resolve() and local.is_dir() and any(path.name != 'logs' for path in local.iterdir()):
            return local
    return legacy_directory()


def migration_source(destination):
    destination = Path(destination).resolve()
    portable = {}
    for entry in _read_portable_registry():
        candidate = Path(entry['data_dir'])
        if not _has_migratable_user_data(candidate):
            continue
        try:
            resolved = candidate.resolve()
        except OSError:
            continue
        if _paths_overlap(resolved, destination):
            continue
        key = _canonical_key(resolved)
        existing = portable.get(key)
        if existing is None or entry['updated_at'] > existing['recorded_at']:
            portable[key] = {'path': resolved, 'recorded_at': entry['updated_at'], 'registered': True}
    for candidate in _sibling_portable_profiles(destination):
        try:
            resolved = candidate.resolve()
        except OSError:
            continue
        if _paths_overlap(resolved, destination):
            continue
        key = _canonical_key(resolved)
        portable.setdefault(key, {'path': resolved, 'recorded_at': 0.0, 'registered': False})
    legacy = _legacy_migration_source(destination)
    if not portable:
        return legacy
    superseded = set()
    for item in portable.values():
        superseded.update(_migration_ancestors(item['path']))
    best_key, best = max(
        portable.items(),
        key=lambda pair: (
            0 if pair[0] in superseded else 1,
            _profile_activity_timestamp(pair[1]['path'], pair[1]['recorded_at']),
            1 if pair[1]['registered'] else 0,
            str(pair[1]['path']),
        ),
    )
    if legacy.is_dir() and not _paths_overlap(legacy, destination) and _has_migratable_user_data(legacy):
        legacy_key = _canonical_key(legacy)
        if legacy_key not in superseded:
            best_ts = _profile_activity_timestamp(best['path'], best['recorded_at'])
            legacy_ts = _profile_activity_timestamp(legacy)
            if legacy_ts > best_ts:
                return legacy
    return best['path']


def resolve_manual_source(chosen, destination):
    """Resolve a user-chosen old install folder or data folder for migration."""
    chosen = Path(chosen)
    destination = Path(destination)
    if not chosen.is_dir() or _has_linked_ancestor(chosen):
        raise ValueError('Profile migration requires directories without links or junctions')
    dest_resolved = destination.resolve()
    candidates = []
    nested_data = chosen / 'data'
    if _is_portable_install(chosen) and nested_data.is_dir():
        candidates.append(nested_data)
    candidates.append(chosen)
    if nested_data.is_dir() and nested_data not in candidates:
        candidates.append(nested_data)
    for candidate in candidates:
        if _has_linked_ancestor(candidate):
            continue
        try:
            resolved = candidate.resolve()
        except OSError:
            continue
        if _paths_overlap(resolved, dest_resolved):
            continue
        if _has_migratable_user_data(resolved):
            return resolved
    raise ValueError('No previous RenpyLens data was found in the selected folder')


def _linked(path):
    info = path.lstat()
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, 'st_file_attributes', 0) & 0x400)


def _cancelled():
    marker = os.environ.get('RENPYLENS_PROFILE_CANCEL_FILE')
    if marker and Path(marker).exists():
        raise InterruptedError('Profile preparation cancelled')


def _scan_tree_metadata(directory, *, skip_runtime_dirs=False):
    root = _io_path(directory)
    meta = {}
    total_files = 0
    total_bytes = 0
    is_root = True
    for parent, folders, files in os.walk(root, followlinks=False):
        if skip_runtime_dirs and is_root:
            folders[:] = [name for name in folders if name not in _MIGRATION_SKIP_DIRS]
            files = [name for name in files if name not in _MIGRATION_SKIP_DIRS]
        is_root = False
        for name in sorted(folders + files):
            _cancelled()
            path = Path(parent) / name
            info = path.lstat()
            if stat.S_ISLNK(info.st_mode) or bool(getattr(info, 'st_file_attributes', 0) & 0x400):
                raise ValueError('Profile migration requires regular files, not links or junctions')
            relative = path.relative_to(root).as_posix()
            if stat.S_ISREG(info.st_mode):
                meta[relative] = (info.st_size, info.st_mtime_ns)
                total_files += 1
                total_bytes += info.st_size
            else:
                meta[relative] = None
    return meta, total_files, total_bytes


class _ProgressTracker:
    def __init__(self, phase, total_files, total_bytes, callback):
        self.phase = phase
        self.total_files = total_files
        self.total_bytes = total_bytes
        self.callback = callback
        self.done_files = 0
        self.done_bytes = 0
        self._last_emit = 0.0
        self.emit(force=True)

    def add_bytes(self, count):
        self.done_bytes += count
        self.emit()

    def finish_file(self):
        self.done_files += 1
        self.emit()

    def emit(self, *, force=False):
        if self.callback is None:
            return
        now = time.monotonic()
        if not force and (now - self._last_emit) < _PROGRESS_INTERVAL_S:
            return
        self._last_emit = now
        self.callback(
            self.phase,
            min(self.done_bytes, self.total_bytes) if self.total_bytes else self.done_bytes,
            self.total_bytes,
            min(self.done_files, self.total_files) if self.total_files else self.done_files,
            self.total_files,
        )


class _CopyStreamContext:
    def __init__(self, stage_root, tracker):
        self.stage_root = _io_path(stage_root)
        self.tracker = tracker
        self.hashes = {}

    def add_bytes(self, count):
        self.tracker.add_bytes(count)

    def finish_file(self, destination, sha256):
        try:
            relative = Path(destination).relative_to(self.stage_root).as_posix()
            self.hashes[relative] = sha256
        except ValueError:
            pass
        self.tracker.finish_file()


def _snapshot(directory, *, skip_caches=False, skip_runtime_dirs=False, tracker=None):
    directory = _io_path(directory)
    result = {}
    is_root = True
    for parent, folders, files in os.walk(directory, followlinks=False):
        if skip_caches:
            folders[:] = [name for name in folders if name not in ('node_modules', '__pycache__', '.git')]
        if skip_runtime_dirs and is_root:
            folders[:] = [name for name in folders if name not in _MIGRATION_SKIP_DIRS]
            files = [name for name in files if name not in _MIGRATION_SKIP_DIRS]
        is_root = False
        for name in sorted(folders + files):
            _cancelled()
            path = Path(parent) / name
            if _linked(path):
                raise ValueError('Profile migration requires regular files, not links or junctions')
            if path.is_file():
                result[path.relative_to(directory).as_posix()] = digest(
                    path, on_bytes=tracker.add_bytes if tracker is not None else None)
                if tracker is not None:
                    tracker.finish_file()
            else:
                result[path.relative_to(directory).as_posix()] = None
    if tracker is not None:
        tracker.emit(force=True)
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
    context = getattr(_copy_state, 'active', None)
    hasher = hashlib.sha256() if context is not None else None
    try:
        with open(source, 'rb') as reader, open(destination, 'xb') as writer:
            for block in iter(lambda: reader.read(_COPY_BUFFER_SIZE), b''):
                _cancelled()
                if hasher is not None:
                    hasher.update(block)
                writer.write(block)
                if context is not None:
                    context.add_bytes(len(block))
        shutil.copystat(source, destination)
    except InterruptedError as error:
        raise _CopyCancelled() from error
    if context is not None and hasher is not None:
        context.finish_file(destination, hasher.hexdigest())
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


def _verify_source_unchanged(source, before_meta, copied_hashes, *, recent_cutoff_ns, stream_hashes=None):
    after_meta, _, _ = _scan_tree_metadata(source, skip_runtime_dirs=True)
    if after_meta != before_meta:
        raise RuntimeError('Profile changed during migration; close RenpyLens and retry')
    source_root = _io_path(source)
    for relative, metadata in before_meta.items():
        if metadata is None:
            continue
        _, mtime_ns = metadata
        needs_rehash = (
            stream_hashes is None
            or relative not in stream_hashes
            or mtime_ns >= recent_cutoff_ns
        )
        if needs_rehash and digest(source_root / relative) != copied_hashes.get(relative):
            raise RuntimeError('Profile changed during migration; close RenpyLens and retry')


def migrate_profile(source, destination, progress=lambda _: None, *, on_progress=None):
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
        source_root = _io_path(source)
        source_root_key = os.path.normcase(str(source_root))
        def _ignore_runtime_dirs(current, names):
            if os.path.normcase(str(current)) == source_root_key:
                return [name for name in names if name in _MIGRATION_SKIP_DIRS]
            return []
        copy_started_ns = time.time_ns()
        recent_cutoff_ns = copy_started_ns - _RECENT_MTIME_WINDOW_NS
        before_meta, total_files, total_bytes = _scan_tree_metadata(source, skip_runtime_dirs=True)
        copy_tracker = _ProgressTracker('copy', total_files, total_bytes, on_progress)
        copy_context = _CopyStreamContext(stage, copy_tracker)
        previous_context = getattr(_copy_state, 'active', None)
        _copy_state.active = copy_context
        try:
            shutil.copytree(source_root, _io_path(stage), dirs_exist_ok=True,
                            ignore=_ignore_runtime_dirs, copy_function=_copy_file)
        except _CopyCancelled as error:
            raise InterruptedError('Profile preparation cancelled') from error
        finally:
            _copy_state.active = previous_context
        copy_tracker.emit(force=True)
        progress('verify')
        verify_tracker = _ProgressTracker('verify', total_files, total_bytes, on_progress)
        copied = _snapshot(stage, skip_runtime_dirs=True, tracker=verify_tracker)
        if set(copied) != set(before_meta):
            raise RuntimeError('Profile changed during migration; close RenpyLens and retry')
        for relative, expected_digest in copy_context.hashes.items():
            if copied.get(relative) != expected_digest:
                raise RuntimeError('Profile changed during migration; close RenpyLens and retry')
        _verify_source_unchanged(
            source, before_meta, copied,
            recent_cutoff_ns=recent_cutoff_ns,
            stream_hashes=copy_context.hashes,
        )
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
        (stage / '.migration-skipped').unlink(missing_ok=True)
        sequence = 1
        while receipt.exists():
            sequence += 1
            receipt = stage / f'migration-{sequence}.json'
        receipt.write_text(json.dumps({
            'source': str(source), 'files': sum(value is not None for value in copied.values()), 'sha256': copied,
            'original_retained': True,
        }, ensure_ascii=False, indent=2), encoding='utf-8')
        _check_source_closed(source)
        _cancelled()
        _verify_source_unchanged(
            source, before_meta, copied,
            recent_cutoff_ns=recent_cutoff_ns,
            stream_hashes=copy_context.hashes,
        )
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


def prepare_profile(progress=lambda _: None, *, fresh=False, source=None, on_progress=None):
    destination = profile_directory()
    _cancelled()
    preflight_profile(destination)
    if _profile_location()[1] == 'default':
        unused = not destination.exists() or not any(destination.iterdir()) or bool(_preinstalled_packages(destination))
        if unused:
            selected = Path(source) if source is not None else migration_source(destination)
        if unused and (fresh or needs_migration(selected, destination)):
            with _profile_write_lock(destination):
                if fresh:
                    if destination.exists() and any(destination.iterdir()) and not _preinstalled_packages(destination):
                        raise RuntimeError('Portable profile changed during preparation')
                    destination.mkdir(parents=True, exist_ok=True)
                    (destination / '.migration-skipped').touch(exist_ok=True)
                else:
                    migrate_profile(selected, destination, progress, on_progress=on_progress)
    destination.mkdir(parents=True, exist_ok=True)
    preflight_profile(destination)
    record_portable_profile(destination)
    return destination
