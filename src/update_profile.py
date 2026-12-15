"""Keep portable user profiles outside updater-owned paths."""
import os
from pathlib import Path

from update_manifest import windows_key
from updater import UpdateError, cache_root


def _key(path):
    value = str(Path(path).resolve())
    if value.startswith('\\\\?\\UNC\\'):
        value = '\\\\' + value[8:]
    elif value.startswith('\\\\?\\'):
        value = value[4:]
    return Path(windows_key(value) if os.name == 'nt' else value)


def validate_profile(install, profile, files, *, updates=None):
    root, profile = _key(install), _key(profile)
    protected = [root / '.UPDATE-STAGE' if os.name == 'nt' else root / '.update-stage',
                 root / '.UPDATE-BACKUP' if os.name == 'nt' else root / '.update-backup',
                 _key(updates if updates is not None else cache_root().parent)]
    protected.extend(_key(Path(install) / record['path']) for record in files)
    if any(profile.is_relative_to(path) or path.is_relative_to(profile) for path in protected):
        raise UpdateError('profile_conflict')
