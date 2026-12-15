"""Private archive verification shared by release packaging and online staging."""
import hashlib
from pathlib import Path
import stat
import zipfile
from update_manifest import MANIFEST, METADATA, MAX_SIZE, MAX_FILES, is_runtime_dependency, validate_latest, validate_manifest, read_json
from update_crypto import verify_signature

def package_members(manifest, kind, *, signed=True):
    files = [item['path'] for item in manifest['files'] if kind == 'full' or not is_runtime_dependency(item['path'])]
    return sorted([*files, MANIFEST, *([MANIFEST + '.sig'] if signed else [])], key=lambda name: name.encode())


def verify_archive(path, latest, kind, trust, *, cancel=None):
    check = cancel.check if cancel else lambda: None
    check()
    validate_latest(latest)
    package = latest['packages'][kind]
    with Path(path).open('rb') as stream:
        digest = hashlib.sha256()
        for chunk in iter(lambda: stream.read(65536), b''):
            check(); digest.update(chunk)
        if Path(path).stat().st_size != package['size'] or digest.hexdigest() != package['sha256']:
            raise ValueError('Archive digest mismatch')
    with zipfile.ZipFile(path) as archive:
        infos = archive.infolist()
        if len(infos) > MAX_FILES + 2 or sum(item.file_size for item in infos) > MAX_SIZE:
            raise ValueError('Oversized archive')
        prefix = latest['archive_root'] + '/'
        if len(infos) != len({item.filename for item in infos}) or any(not item.filename.startswith(prefix) for item in infos):
            raise ValueError('Archive duplicate or unexpected root')
        for name, limit in ((MANIFEST, 16 * 1024 * 1024), (MANIFEST + '.sig', 65536)):
            if archive.getinfo(prefix + name).file_size > limit:
                raise ValueError('Oversized metadata')
        raw = archive.read(prefix + MANIFEST)
        if hashlib.sha256(raw).hexdigest() != latest['manifest_sha256']:
            raise ValueError('Manifest digest mismatch')
        verify_signature('manifest', raw, archive.read(prefix + MANIFEST + '.sig'), trust)
        manifest = validate_manifest(read_json(raw))
        if manifest['version'] != latest['version'] or manifest['runtime_deps_hash'] != latest['runtime_deps_hash']:
            raise ValueError('Manifest release mismatch')
        if {item.filename for item in infos} != {prefix + name for name in package_members(manifest, kind)}:
            raise ValueError('Archive member mismatch')
        if sum(item.file_size for item in infos) != package['unpacked_size']:
            raise ValueError('Archive unpacked size mismatch')
        records = {item['path']: item for item in manifest['files']}
        for info in infos:
            check()
            name = info.filename[len(prefix):]
            if info.flag_bits & 1 or stat.S_IFMT(info.external_attr >> 16) not in (0, stat.S_IFREG):
                raise ValueError('Unsupported archive resource')
            if name not in records:
                continue
            record = records[name]
            digest = hashlib.sha256()
            count = 0
            with archive.open(info) as stream:
                for chunk in iter(lambda: stream.read(1024 * 1024), b''):
                    check()
                    count += len(chunk)
                    if count > record['size']:
                        raise ValueError('Oversized archive member')
                    digest.update(chunk)
            if count != record['size'] or digest.hexdigest() != record['sha256']:
                raise ValueError('Archive member digest mismatch')
    return manifest

