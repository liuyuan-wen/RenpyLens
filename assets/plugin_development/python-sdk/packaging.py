"""Static package planning, safe extraction and atomic publication."""
import hashlib
import os
from pathlib import Path, PurePosixPath
import re
import stat
import tempfile
import zipfile

EXCLUDED = {'.git','node_modules','__pycache__','.venv','venv','.pytest_cache','frontend'}


def digest(path):
    with Path(path).open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def path_policy(name):
    parts = PurePosixPath(name).parts
    if name != PurePosixPath(name).as_posix(): raise ValueError('Noncanonical package path: '+name)
    if not parts or name.startswith('/') or '\\' in name or any(p in ('.','..') or ':' in p or p.rstrip(' .') != p for p in parts):
        raise ValueError('Unsafe package path: '+name)
    if any(re.fullmatch(r'(?i)(CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9])(?:\..*)?', p) for p in parts):
        raise ValueError('Reserved package path: '+name)
    base = parts[-1].lower()
    if EXCLUDED.intersection(p.lower() for p in parts) or base.endswith(('.pyc','.pyo')) or base in ('.ds_store','thumbs.db'):
        return 'excluded'
    if (base in ('.env','.npmrc','.pypirc','id_rsa','id_ed25519','plugin-development.json') or
        base.startswith('.env.') and base != '.env.example' or
        base.endswith(('.key','.pfx','.p12','.log','-wal','-shm','.bak','.tmp','~'))):
        raise ValueError('Sensitive or temporary package file: '+name)
    return 'review' if base.endswith(('.db','.sqlite','.sqlite3','.crt','.cer','.pem')) else 'included'


def inventory(root, output=None):
    root = Path(root).resolve()
    files, excluded, warnings, seen = [], [], [], set()
    for path in sorted(root.rglob('*')):
        relative = path.relative_to(root).as_posix()
        if output and path.resolve() == Path(output).resolve(): continue
        if not path.resolve().is_relative_to(root): raise ValueError('Resource escapes plugin: '+relative)
        policy = path_policy(relative)
        if policy == 'excluded':
            if path.is_file(): excluded.append(relative)
            continue
        if not path.is_file(): continue
        key = relative.casefold()
        if key in seen: raise ValueError('Duplicate or case-colliding package path: '+relative)
        seen.add(key)
        if policy == 'review': warnings.append({'path': relative, 'reason': 'Review database or certificate resource'})
        # Explicit private-key markers, never a heuristic scan of arbitrary source.
        if path.name == '.env.example' or path.suffix.lower() == '.pem':
            content = path.read_bytes()
            if b'PRIVATE KEY-----' in content: raise ValueError('Private key content: '+relative)
            if path.name == '.env.example':
                for line in content.decode('utf-8', errors='replace').splitlines():
                    if '=' in line:
                        keyname, value = line.split('=', 1)
                        if any(word in keyname.upper() for word in ('TOKEN','PASSWORD','SECRET','API_KEY')) and value.strip().strip('"\'') not in ('','example','placeholder','your-token','your-key','changeme'):
                            raise ValueError('Credential value in template: '+relative)
        files.append({'path': relative, 'size': path.stat().st_size, 'sha256': digest(path)})
    return files, excluded, warnings


def verify_archive(archive, *, checker=None):
    if checker is None:
        from .developer import check_plugin
        checker = check_plugin
    with tempfile.TemporaryDirectory(prefix='renpylens-package-') as temporary:
        target = Path(temporary)
        seen, roots = set(), set()
        with zipfile.ZipFile(archive) as source:
            total = 0
            for member in source.infolist():
                name = member.filename.rstrip('/')
                policy = path_policy(name)
                key = name.casefold()
                if key in seen: raise ValueError('Duplicate ZIP target: '+name)
                seen.add(key)
                if stat.S_ISLNK(member.external_attr >> 16): raise ValueError('ZIP links are unsupported: '+name)
                if policy == 'excluded': raise ValueError('Excluded content in ZIP: '+name)
                total += member.file_size
                if total > 1024**3: raise ValueError('Package exceeds 1 GiB extraction limit')
                roots.add(PurePosixPath(name).parts[0])
                destination = target / name
                if not destination.resolve().is_relative_to(target): raise ValueError('ZIP path escape')
                if member.is_dir(): destination.mkdir(parents=True, exist_ok=True)
                else:
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    with source.open(member) as incoming, destination.open('wb') as outgoing:
                        import shutil
                        shutil.copyfileobj(incoming, outgoing)
        if len(roots) != 1: raise ValueError('ZIP requires one plugin root')
        root = target / next(iter(roots))
        manifest = checker(root)
        if root.name != manifest['id']: raise ValueError('ZIP root differs from plugin ID')
        files, excluded, warnings = inventory(root)
        return {'plugin_id': manifest['id'], 'version': manifest['version'], 'files': files,
                'excluded': excluded, 'warnings': warnings, 'verified': True, 'package_sha256': digest(archive)}


def package(root, output=None, *, dry_run=False, verify=False, checker=None):
    if dry_run and verify: raise ValueError('--dry-run and --verify are mutually exclusive')
    if not dry_run and output is None: raise ValueError('An output ZIP is required')
    if checker is None:
        from .developer import check_plugin
        checker = check_plugin
    root = Path(root).resolve()
    manifest = checker(root)
    files, excluded, warnings = inventory(root, output)
    result = {'plugin_id': manifest['id'], 'version': manifest['version'], 'files': files,
              'excluded': excluded, 'warnings': warnings, 'file_count': len(files),
              'total_bytes': sum(row['size'] for row in files), 'package_sha256': None, 'verified': False}
    if dry_run: return result
    output = Path(output).resolve()
    output.parent.mkdir(parents=True, exist_ok=True)
    descriptor, name = tempfile.mkstemp(prefix='.sdk-package-', suffix='.zip', dir=output.parent)
    os.close(descriptor)
    temporary = Path(name)
    try:
        with zipfile.ZipFile(temporary, 'w', zipfile.ZIP_DEFLATED) as archive:
            for row in files: archive.write(root / row['path'], manifest['id']+'/'+row['path'])
        if verify:
            checked = verify_archive(temporary, checker=checker)
            if checked['files'] != files: raise ValueError('Package changed during creation')
            result['verified'] = True
        result['package_sha256'] = digest(temporary)
        os.replace(temporary, output)
    finally:
        temporary.unlink(missing_ok=True)
    return result
