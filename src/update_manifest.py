"""Private Windows update format shared by packaging and the desktop runtime."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
import stat
from urllib.parse import urlsplit

MANIFEST = 'portable-manifest.json'
METADATA = (MANIFEST, MANIFEST + '.sig')
PROTECTED = {'data', '.git', '.update-stage', '.update-backup'}
APP_INTERNAL = {'assets', 'profiles', 'renpylens_sdk'}
MAX_SIZE = 2 * 1024 ** 3
MAX_FILES = 32768


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError('Duplicate JSON key: ' + key)
        result[key] = value
    return result


def read_json(raw):
    return json.loads(raw, object_pairs_hook=_unique_object,
                      parse_constant=lambda value: (_ for _ in ()).throw(ValueError(value)))


def json_bytes(value):
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2) + '\n').encode('utf-8')


def windows_key(value):
    if os.name != 'nt':
        return value.upper()
    import ctypes
    # Windows invariant case mapping also handles non-ASCII path aliases.
    api = ctypes.windll.kernel32.LCMapStringEx
    units = len(value.encode('utf-16-le')) // 2
    count = api('', 0x200, value, units, None, 0, None, None, 0)
    if not count:
        raise ctypes.WinError()
    output = ctypes.create_unicode_buffer(count)
    if not api('', 0x200, value, units, output, count, None, None, 0):
        raise ctypes.WinError()
    return output[:count]


def validate_path(path, *, metadata=False):
    if not isinstance(path, str) or not path or len(path.encode('utf-8')) > 4096:
        raise ValueError('Invalid update path')
    parts = path.split('/')
    for part in parts:
        if (part in ('', '.', '..') or part[-1:] in (' ', '.') or
                any(ord(c) < 32 or c in '\\:<>"|?*' for c in part)):
            raise ValueError('Unsafe Windows path: ' + path)
        stem = part.split('.')[0].upper()
        if stem in {'CON', 'PRN', 'AUX', 'NUL', 'CONIN$', 'CONOUT$'} or re.fullmatch(r'(COM|LPT)[1-9¹²³]', stem):
            raise ValueError('Windows device path: ' + path)
    if parts[0].lower() in PROTECTED or (not metadata and windows_key(path) in map(windows_key, METADATA)):
        raise ValueError('Protected update path: ' + path)
    return path


def is_runtime_dependency(path):
    validate_path(path)
    parts = path.split('/')
    return parts[:2] == ['runtime', '_internal'] and (len(parts) < 4 or parts[2] not in APP_INTERNAL)


def _fields(value, required, optional=()):
    if not isinstance(value, dict) or set(value) - set(required) - set(optional) or set(required) - set(value):
        raise ValueError('Invalid fields, expected ' + ', '.join(required))


def _integer(value, limit=MAX_SIZE):
    if type(value) is not int or not 0 <= value <= limit:
        raise ValueError('Invalid integer size')


def _hash(value):
    if not isinstance(value, str) or not re.fullmatch('[0-9a-f]{64}', value):
        raise ValueError('Invalid SHA-256')


def version(value):
    if not isinstance(value, str) or not re.fullmatch(r'v(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)', value):
        raise ValueError('Expected stable vX.Y.Z version')
    result = tuple(int(p) for p in value[1:].split('.'))
    if any(p > 0xffffffff for p in result):
        raise ValueError('Version component is too large')
    return result


def validate_files(files):
    if not isinstance(files, list) or not files or len(files) > MAX_FILES:
        raise ValueError('Invalid file count')
    paths = {}
    directories = set()
    total = 0
    for item in files:
        _fields(item, ('path', 'sha256', 'size'))
        path = validate_path(item['path'])
        _hash(item['sha256'])
        _integer(item['size'])
        key = windows_key(path)
        if key in paths:
            raise ValueError('Duplicate Windows path: ' + path)
        paths[key] = path
        parts = key.split('/')
        directories.update('/'.join(parts[:i]) for i in range(1, len(parts)))
        total += item['size']
    if directories.intersection(paths) or total > MAX_SIZE:
        raise ValueError('File/directory collision or oversized payload')
    return files


def runtime_deps_hash(files):
    validate_files(files)
    digest = hashlib.sha256(b'RenpyLens/runtime-deps/v1\0')
    for item in sorted(files, key=lambda row: row['path'].encode('utf-8')):
        if is_runtime_dependency(item['path']):
            digest.update(f"{item['path']}\0{item['size']}\0{item['sha256']}\n".encode())
    return digest.hexdigest()


def validate_manifest(value):
    _fields(value, ('schema_version', 'product', 'version', 'platform', 'payload_layout',
                    'updater_protocol', 'requirements', 'runtime_deps_hash', 'files'))
    if (type(value['schema_version']) is not int or value['schema_version'] != 2 or
            value['product'] != 'RenpyLens' or value['platform'] != 'windows-x64' or
            type(value['payload_layout']) is not int or value['payload_layout'] != 1 or
            type(value['updater_protocol']) is not int or value['updater_protocol'] != 1 or
            not isinstance(value['requirements'], str)):
        raise ValueError('Unsupported portable manifest')
    version(value['version'])
    if value['runtime_deps_hash'] != runtime_deps_hash(value['files']):
        raise ValueError('Runtime dependency fingerprint mismatch')
    return value


def checked_stat(path):
    info = Path(path).lstat()
    if stat.S_ISLNK(info.st_mode) or getattr(info, 'st_file_attributes', 0) & 0x400:
        raise ValueError('Linked update resource: ' + str(path))
    if stat.S_ISREG(info.st_mode) and info.st_nlink != 1:
        raise ValueError('Hard-linked update resource: ' + str(path))
    return info


def file_record(root, path):
    relative = Path(path).relative_to(root).as_posix()
    validate_path(relative)
    info = checked_stat(path)
    if not stat.S_ISREG(info.st_mode):
        raise ValueError('Expected regular file')
    with Path(path).open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    return {'path': relative, 'sha256': digest, 'size': info.st_size}


def scan_files(root):
    root = Path(root)
    checked_stat(root)
    files = []
    for directory, folders, names in os.walk(root, followlinks=False):
        for name in folders:
            path = Path(directory, name)
            validate_path(path.relative_to(root).as_posix())
            checked_stat(path)
        for name in names:
            path = Path(directory, name)
            if path.relative_to(root).as_posix() in METADATA:
                checked_stat(path)
                continue
            files.append(file_record(root, path))
    return validate_files(sorted(files, key=lambda row: row['path'].encode()))


def create_manifest(root, version_string, requirements):
    files = scan_files(root)
    return validate_manifest({'schema_version': 2, 'product': 'RenpyLens', 'version': version_string,
        'platform': 'windows-x64', 'payload_layout': 1, 'updater_protocol': 1,
        'requirements': requirements, 'runtime_deps_hash': runtime_deps_hash(files), 'files': files})


def validate_latest(value):
    _fields(value, ('schema_version', 'product', 'channel', 'version', 'tag_name', 'platform',
        'minimum_installed_version', 'minimum_updater_protocol', 'published_at', 'release_url',
        'notes_summary', 'archive_root', 'manifest_sha256', 'runtime_deps_hash', 'packages'))
    if (type(value['schema_version']) is not int or value['schema_version'] != 1 or
            value['product'] != 'RenpyLens' or value['channel'] != 'stable' or
            value['platform'] != 'windows-x64' or value['tag_name'] != value['version'] or
            type(value['minimum_updater_protocol']) is not int or value['minimum_updater_protocol'] != 1):
        raise ValueError('Unsupported update release')
    target = version(value['version'])
    if version(value['minimum_installed_version']) > target:
        raise ValueError('Minimum version exceeds target')
    root = f"RenpyLens_{value['version']}_windows_x64"
    if value['archive_root'] != root:
        raise ValueError('Invalid archive root')
    _hash(value['manifest_sha256'])
    _hash(value['runtime_deps_hash'])
    if not isinstance(value['published_at'], str) or not re.fullmatch(r'\d{4}-\d\d-\d\dT\d\d:\d\d:\d\dZ', value['published_at']):
        raise ValueError('Expected UTC publication timestamp')
    expected_url = 'https://github.com/liuyuan-wen/RenpyLens/releases/tag/' + value['version']
    if value['release_url'] != expected_url:
        raise ValueError('Unexpected release page')
    if not isinstance(value['notes_summary'], dict) or not value['notes_summary'] or any(
            not isinstance(k, str) or not isinstance(v, str) or len(v) > 4096 for k, v in value['notes_summary'].items()):
        raise ValueError('Invalid release notes')
    _fields(value['packages'], ('full',), ('patch',))
    for kind, package in value['packages'].items():
        _fields(package, ('asset_name', 'size', 'unpacked_size', 'sha256', 'urls'))
        suffix = '_app_patch' if kind == 'patch' else ''
        if package['asset_name'] != root + suffix + '.zip':
            raise ValueError('Unexpected asset name')
        _integer(package['size'], 1024 ** 3)
        _integer(package['unpacked_size'])
        if not package['size'] or not package['unpacked_size']:
            raise ValueError('Empty package')
        _hash(package['sha256'])
        if not isinstance(package['urls'], list) or not 1 <= len(package['urls']) <= 16:
            raise ValueError('Invalid mirror list')
        for url in package['urls']:
            if not isinstance(url, str) or not url.startswith('https://') or any(ord(c) < 33 or c == '\\' for c in url):
                raise ValueError('Expected HTTPS mirror')
            parsed = urlsplit(url)
            if parsed.scheme != 'https' or not parsed.hostname or parsed.username or parsed.password or parsed.fragment:
                raise ValueError('Expected HTTPS mirror')
    return value
