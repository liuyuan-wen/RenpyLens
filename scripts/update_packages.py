"""Internal full/patch archives from one verified portable tree."""
from datetime import datetime, timezone
import hashlib
from pathlib import Path
import stat
import zipfile

from update_manifest import (MANIFEST, METADATA, checked_stat, is_runtime_dependency, json_bytes,
                             read_json, scan_files, validate_latest, validate_manifest)
from update_crypto import verify_signature
from update_archive import package_members, verify_archive
from scripts.update_signing import sign_bytes


def assert_plain_updater(path):
    import pefile
    pe = pefile.PE(str(path), fast_load=False)
    try:
        if pe.FILE_HEADER.Machine != 0x8664 or any(section.Name.rstrip(b'\0').upper().startswith(b'UPX') for section in pe.sections):
            raise ValueError('Updater must be an uncompressed Windows x64 PE')
        imports = [entry.dll.decode('ascii').lower() for entry in getattr(pe, 'DIRECTORY_ENTRY_IMPORT', [])]
        if any(any(part in name for part in ('webview', 'python', 'qt5', 'qt6')) for name in imports):
            raise ValueError('Updater contains a GUI/runtime dependency')
    finally:
        pe.close()


def write_archive(package, archive, members):
    package = Path(package)
    with zipfile.ZipFile(archive, 'x', compression=zipfile.ZIP_DEFLATED) as output:
        for name in members:
            path = package / name
            checked_stat(path)
            output.write(path, package.name + '/' + name)




def online_archives(package, *, minimum_version, mirrors, notes, key_id, key, trust):
    package = Path(package)
    raw = (package / MANIFEST).read_bytes()
    manifest = validate_manifest(read_json(raw))
    expected = f"RenpyLens_{manifest['version']}_windows_x64"
    if package.name != expected or scan_files(package) != manifest['files']:
        raise ValueError('Online package must use a stable, verified archive root')
    required = {'RenpyLens.exe', 'renpylens-updater.exe', 'runtime/RenpyLensRuntime.exe'}
    if not required.issubset({row['path'] for row in manifest['files']}):
        raise ValueError('Online package missing required executable')
    assert_plain_updater(package / 'renpylens-updater.exe')
    (package / (MANIFEST + '.sig')).write_bytes(sign_bytes('manifest', raw, key_id, key, trust))
    latest = {'schema_version': 1, 'product': 'RenpyLens', 'channel': 'stable',
        'version': manifest['version'], 'tag_name': manifest['version'], 'platform': 'windows-x64',
        'minimum_installed_version': minimum_version, 'minimum_updater_protocol': 1,
        'published_at': datetime.now(timezone.utc).strftime('%Y-%m-%dT%H:%M:%SZ'),
        'release_url': 'https://github.com/liuyuan-wen/RenpyLens/releases/tag/' + manifest['version'],
        'notes_summary': notes, 'archive_root': expected,
        'manifest_sha256': hashlib.sha256(raw).hexdigest(), 'runtime_deps_hash': manifest['runtime_deps_hash'],
        'packages': {}}
    outputs = []
    base = 'https://github.com/liuyuan-wen/RenpyLens/releases/download/' + manifest['version']
    for kind, suffix in (('full', ''), ('patch', '_app_patch')):
        archive = package.with_name(expected + suffix + '.zip')
        members = package_members(manifest, kind)
        write_archive(package, archive, members)
        with archive.open('rb') as stream:
            digest = hashlib.file_digest(stream, 'sha256').hexdigest()
        latest['packages'][kind] = {'asset_name': archive.name, 'size': archive.stat().st_size,
            'unpacked_size': sum((package / name).stat().st_size for name in members),
            'sha256': digest, 'urls': [url.rstrip('/') + '/' + archive.name for url in [base, *mirrors]]}
        outputs.append(archive)
    validate_latest(latest)
    raw_latest = json_bytes(latest)
    signature = sign_bytes('latest', raw_latest, key_id, key, trust)
    verify_signature('latest', raw_latest, signature, trust)
    for kind, archive in zip(('full', 'patch'), outputs):
        verify_archive(archive, latest, kind, trust)
    for name, content in (('latest.json', raw_latest), ('latest.json.sig', signature)):
        path = package.parent / name
        path.write_bytes(content)
        outputs.append(path)
    return outputs
