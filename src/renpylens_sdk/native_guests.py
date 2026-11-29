"""Install source-free guest binaries without replacing a loaded Windows DLL."""
from pathlib import Path
import hashlib
import json
import os
import tempfile
from .guest_files import guest_io_path, cache_binary

OWNER = "RenpyLens native guest 1"
DIRECTORY = "_renpylens_native"

GUEST_CAPABILITIES = {
    ('translation.prefetch', 'renpy-guest'): 'renpylens-prefetch.renpy-guest',
    ('translation.prefetch', 'nwjs-guest'): 'renpylens-prefetch.nwjs-guest',
    ('presentation.embedded', 'renpy-guest'): 'renpylens-embedded.renpy-guest',
    ('presentation.embedded', 'nwjs-guest'): 'renpylens-embedded.nwjs-guest',
}


def guest_resource_roots(plugin_root, manifest=None, *, kind=None):
    """Resolve manifest-declared game binaries within one installed feature package.

    Returned roots can be combined in one ``prepare_guests`` transaction. Their
    build metadata identifies ABI families, not independently installed plugins.
    """
    plugin_root = Path(plugin_root).resolve()
    if manifest is None:
        manifest = json.loads((plugin_root/'plugin.json').read_text(encoding='utf-8'))
    result, seen = [], set()
    for resource in manifest.get('native_guests', []):
        service, runtime = resource['service'], resource['kind']
        expected = GUEST_CAPABILITIES.get((service, runtime))
        if expected is None or service not in manifest.get('services', {}).get('provides', {}):
            raise ValueError('Native guest resources must belong to a provided feature service')
        if (service, runtime) in seen:
            raise ValueError('Duplicate native guest resource declaration')
        seen.add((service, runtime))
        root = (plugin_root/resource['root']).resolve()
        if root == plugin_root or not root.is_relative_to(plugin_root) or not root.is_dir():
            raise ValueError('Native guest root must be a directory inside the plugin')
        infos = sorted(root.rglob('build-info.json'))
        if not infos:
            raise ValueError('Native guest resource directory is empty')
        for path in root.rglob('*'):
            if not path.resolve().is_relative_to(root):
                raise ValueError('Native guest resource escapes its directory')
        for path in infos:
            info = json.loads(path.read_text(encoding='utf-8'))
            if info.get('plugin_id') != expected or info.get('runtime', {}).get('kind') != runtime:
                raise ValueError('Native guest resource belongs to a different capability or runtime')
        if kind is None or kind == runtime:
            result.append(root)
    return result


class GuestDeploymentError(ValueError):
    def __init__(self, capability, error):
        super().__init__(str(error))
        self.capability = capability


def _index(root):
    path = root / 'index.json'
    if not root.exists():
        return {'owner': OWNER, 'targets': {}, 'owned_files': []}
    if not path.is_file():
        raise ValueError('existing native guest directory is not owned by RenpyLens')
    value = json.loads(path.read_text(encoding='utf-8'))
    if value.get('owner') != OWNER:
        raise ValueError('existing native guest directory is not owned by RenpyLens')
    return value


def _owned_path(root, relative):
    parts = relative.split('/')
    if len(parts) != 2 or any(part in ('', '.', '..') for part in parts):
        raise ValueError('invalid owned native guest path')
    path = root.joinpath(*parts)
    if root.resolve() not in path.resolve().parents:
        raise ValueError('native guest path escapes installation')
    return path


def _write_index(root, index):
    _write_index_content(root, json.dumps(index, ensure_ascii=True, indent=2).encode('utf-8'))


def _write_index_content(root, content):
    with tempfile.NamedTemporaryFile(mode='wb', dir=root,
                                     prefix='.index-', delete=False) as stream:
        stream.write(content)
        temporary = Path(stream.name)
    try:
        os.replace(temporary, root/'index.json')
    finally:
        temporary.unlink(missing_ok=True)


def nwjs_target(compat):
    """Name a native ABI family, independent of NW/Node release versions."""
    binding = compat.get('binding')
    fields = ('platform', 'arch', 'binding')
    values = [compat.get(field) for field in fields]
    if any(not isinstance(value, str) or not value or
           any(char not in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-' for char in value)
           for value in values):
        raise ValueError('invalid NW.js compatibility family')
    if compat.get('guest_contract') != 1:
        raise ValueError('invalid NW.js guest contract')
    if binding == 'napi':
        minimum = compat.get('napi_min')
        if type(minimum) is not int or minimum < 1:
            raise ValueError('invalid NW.js N-API minimum')
        return '~'.join(values + [str(minimum), 'guest1'])
    if binding == 'v8':
        profile = [compat.get(name) for name in ('modules', 'v8_profile', 'calling_abi')]
        if (not all(isinstance(value, str) and value and
                    all(char in 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789._-' for char in value)
                    for value in profile)):
            raise ValueError('invalid NW.js V8 ABI profile')
        return '~'.join(values + profile + ['guest1'])
    raise ValueError('unknown NW.js native binding')


class GuestDeployment:
    """Stage immutable files; publish/restore the shared index with its caller.

    Bridge installers can roll back their own files and this index together.
    Existing binaries are checked, never overwritten or forcibly unloaded.
    """
    def __init__(self, root, index, artifacts):
        self.root, self.index, self.artifacts = root, index, artifacts
        self.previous = (root/'index.json').read_bytes() if root.exists() else None
        self.created = []
        self.committed = False

    def stage(self):
        self.root.mkdir(parents=True, exist_ok=True)
        for relative, content in self.artifacts:
            path = _owned_path(self.root, relative)
            path.parent.mkdir(exist_ok=True)
            if path.exists():
                if path.read_bytes() != content:
                    raise ValueError('existing guest content differs from its fingerprint')
            else:
                with path.open('xb') as stream:
                    self.created.append(path)
                    stream.write(content)

    def commit(self):
        self.stage()
        _write_index(self.root, self.index)
        self.committed = True
        return self.index

    def rollback(self):
        if self.committed:
            if self.previous is None:
                (self.root/'index.json').unlink(missing_ok=True)
            else:
                _write_index_content(self.root, self.previous)
        for path in reversed(self.created):
            path.unlink(missing_ok=True)
            if path.parent.exists() and not any(path.parent.iterdir()):
                path.parent.rmdir()
        if self.root.exists() and not any(self.root.iterdir()):
            self.root.rmdir()


def prepare_guests(source, installation, *, kind='renpy-guest'):
    root = Path(guest_io_path(str(installation))) / DIRECTORY
    index = _index(root)
    targets, capabilities, nwjs = {}, {}, {}
    artifacts = []
    # One transaction must see every active feature package. Publishing each
    # package separately would replace the other package's capability index.
    sources = [source] if isinstance(source, (str, os.PathLike)) else source
    info_paths = [info for item in sources
                  for info in sorted(Path(guest_io_path(str(item))).rglob('build-info.json'))]
    for info_path in info_paths:
        info = json.loads(info_path.read_text(encoding='utf-8'))
        capability = {'renpylens-prefetch.renpy-guest':'prediction',
            'renpylens-embedded.renpy-guest':'embedded',
            'renpylens-prefetch.nwjs-guest':'prefetch',
            'renpylens-embedded.nwjs-guest':'embedded'}.get(info.get('plugin_id'))
        if capability is None: raise ValueError('unknown native guest capability')
        try:
            runtime = info['runtime']
            if runtime.get('kind') not in ('renpy-guest', 'nwjs-guest'):
                raise ValueError('invalid guest artifact runtime')
            if runtime['kind'] != kind:
                continue
            binary = info_path.parent / info['binary']
            suffixes = ('.node',) if kind == 'nwjs-guest' else ('.pyd', '.so')
            if binary.parent != info_path.parent or binary.suffix not in suffixes:
                raise ValueError('invalid guest artifact filename')
            content = binary.read_bytes()
            digest = hashlib.sha256(content).hexdigest()
            if digest != info['binary_sha256']:
                raise ValueError('guest artifact hash mismatch')
        except (ValueError, OSError, KeyError) as error:
            raise GuestDeploymentError(capability,error) from error
        relative = digest + '/' + binary.name
        selected = (nwjs.setdefault(capability,{}) if kind == 'nwjs-guest' else
                    targets if capability == 'prediction' else capabilities.setdefault(capability,{}))
        key = nwjs_target(info['compat']) if kind == 'nwjs-guest' else info_path.parent.name
        if key == 'windows-x86-cp27-python27':
            if (capability != 'prediction' or runtime.get('python_library') != 'python27.dll'
                    or runtime.get('python_abi') != 'cp27' or runtime.get('bits') != 32):
                raise GuestDeploymentError(capability, 'invalid Python 2.7 guest variant')
        if key in selected: raise ValueError('duplicate native guest ABI target')
        selected[key] = {'binary': relative, 'runtime': runtime,
            'sha256': digest, 'version': json.loads((info_path.parent/'plugin.json').read_text())['version']}
        if kind == 'nwjs-guest':
            handshake = info['handshake']
            if (handshake.get('contract') != 'renpylens.nwjs-guest' or handshake.get('contract_version') != 1 or
                handshake.get('capability') != capability or handshake.get('plugin_id') != info['plugin_id'] or
                handshake.get('version') != selected[key]['version'] or
                handshake.get('compat') != info['compat'] or
                handshake.get('source_sha256') != info.get('source_sha256')):
                raise GuestDeploymentError(capability, 'invalid NW.js guest handshake manifest')
            selected[key]['compat'] = info['compat']
            selected[key]['build_runtime'] = info.get('build_runtime', {})
            selected[key]['handshake'] = handshake
            if os.name == 'nt':
                selected[key]['load_path'] = cache_binary(content, digest, 'rl_nw_'+capability)
        artifacts.append((relative, content))
    if kind == 'nwjs-guest':
        index['nwjs'] = nwjs
    else:
        index['targets'] = targets
        index['capabilities'] = capabilities
    index['owned_files'] = sorted(set(index.get('owned_files', [])) | {name for name, _ in artifacts})
    return GuestDeployment(root, index, artifacts)


def install_guests(source, installation, *, kind='renpy-guest'):
    deployment = prepare_guests(source, installation, kind=kind)
    try:
        return deployment.commit()
    except Exception:
        deployment.rollback()
        raise


def remove_guests(installation):
    root = Path(guest_io_path(str(installation))) / DIRECTORY
    if not root.exists():
        return False
    index = _index(root)
    # Only listed files belong to us; unknown content is retained even inside
    # a directory which carries our ownership marker.
    for relative in index.get('owned_files', []):
        path = _owned_path(root, relative)
        path.unlink(missing_ok=True)
        if path.parent.exists() and not any(path.parent.iterdir()):
            path.parent.rmdir()
    if any(path.name != 'index.json' for path in root.iterdir()):
        _write_index(root, {'owner': OWNER, 'targets': {}, 'owned_files': []})
    else:
        (root/'index.json').unlink()
        root.rmdir()
    return True
