"""Read-only, bounded discovery for games.detect."""

import ntpath
import os
from pathlib import Path
import stat


def _linked(info):
    return (stat.S_ISLNK(info.st_mode)
            or getattr(info, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)


def _local_target(path):
    if not path or os.fspath(path).replace('/', '\\').startswith('\\\\'):
        return None
    target = Path(os.path.abspath(path))
    if not target.name or target.drive.startswith('\\\\'):
        return None
    if os.name == 'nt':
        from ctypes import windll
        if windll.kernel32.GetDriveTypeW(target.anchor) == 4:  # DRIVE_REMOTE
            return None
    # lstat on the leaf alone would traverse a junction in a parent.
    for parent in reversed(target.parents):
        if _linked(os.lstat(parent)):
            return None
    info = os.lstat(target)
    return None if _linked(info) else info


def _public(target):
    result = {}
    for key in ('engine', 'title'):
        value = target.get(key)
        if isinstance(value, str):
            result[key] = ntpath.basename(value) if ntpath.isabs(value) else value
    return result


def _candidate(path, info):
    if stat.S_ISDIR(info.st_mode):
        return path.lower().endswith('.app')
    return stat.S_ISREG(info.st_mode) and (
        path.lower().endswith('.exe') or (os.name != 'nt' and info.st_mode & 0o111))


def detect_candidates(path, detect):
    """Delegate engine selection to engines.detect, including disabled engines."""
    unsupported = {'status': 'unsupported', 'supported': False}
    incomplete = {'status': 'incomplete', 'supported': False}
    try:
        info = _local_target(path)
    except (OSError, ValueError):
        return unsupported
    if info is None:
        return unsupported
    directory = stat.S_ISDIR(info.st_mode)
    if stat.S_ISREG(info.st_mode) or (directory and Path(path).suffix.lower() == '.app'):
        target = detect(os.fspath(path))
        return {'status': 'available', 'supported': True, **_public(target)} if target else unsupported
    if not directory:
        return unsupported

    matches = {}
    inspected = 0
    try:
        with os.scandir(os.fspath(path)) as entries:
            for count, entry in enumerate(entries, 1):
                if count > 256:
                    return incomplete
                info = os.lstat(entry.path)
                if _linked(info) or not _candidate(entry.path, info):
                    continue
                if inspected == 32:
                    return incomplete
                inspected += 1
                target = detect(entry.path)
                if target:
                    launch = target.get('exe_path') or entry.path
                    key = os.path.normcase(os.path.realpath(launch))
                    matches.setdefault(key, (entry.name, target))
    except OSError:
        return incomplete

    if not matches:
        return unsupported
    if len(matches) == 1:
        _, target = next(iter(matches.values()))
        return {'status': 'available', 'supported': True, **_public(target)}
    candidates = [{'name': name, **_public(target)} for name, target in matches.values()]
    return {'status': 'ambiguous', 'supported': True,
            'candidates': sorted(candidates, key=lambda item: item['name'].casefold())}
