"""Install source-free guest binaries without replacing a loaded Windows DLL."""
from contextlib import closing, contextmanager
from contextvars import ContextVar
from pathlib import Path
import hashlib
import json
import logging
import os
import re
import sqlite3
import stat
import tempfile
import time
from .guest_files import guest_io_path, cache_binary, _owned_root, _loader_path

OWNER = "RenpyLens native guest 1"
DIRECTORY = "_renpylens_native"
_transaction = ContextVar('native_guest_transaction', default=None)
_timing_sink = None  # The host may bind internal, content-free telemetry.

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


class _UnownedGuestDirectory(ValueError):
    pass


def _index(root):
    path = root / 'index.json'
    if not root.exists():
        return {'owner': OWNER, 'targets': {}, 'owned_files': []}
    if not path.is_file():
        raise _UnownedGuestDirectory('existing native guest directory is not owned by RenpyLens')
    return _parse_index(path.read_bytes())


def _parse_index(content):
    try:
        value = json.loads(content)
    except ValueError as exc:
        raise _UnownedGuestDirectory('existing native guest directory is not owned by RenpyLens') from exc
    if not isinstance(value, dict) or value.get('owner') != OWNER:
        raise _UnownedGuestDirectory('existing native guest directory is not owned by RenpyLens')
    return value


def _owned_path(root, relative):
    parts = relative.split('/')
    if (len(parts) != 2 or not re.fullmatch('[a-f0-9]{64}', parts[0])
            or Path(parts[1]).name != parts[1] or not parts[1] or parts[1] in ('.', '..')):
        raise ValueError('invalid owned native guest path')
    path = root.joinpath(*parts)
    if root.resolve() not in path.resolve().parents:
        raise ValueError('native guest path escapes installation')
    return path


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
    """Prepared immutable guest binaries and their shared capability index."""

    def __init__(self, root, index, artifacts):
        self.root, self.index, self.artifacts = root, index, artifacts
        self.previous = _read(root/'index.json')
        self.created = []
        self.committed = False

    def _plan(self, transaction, include_index=True):
        if transaction.read(self.root/'index.json') != self.previous:
            raise ValueError('Guest index changed since preparation')
        binaries = {}
        for relative, content in self.artifacts:
            path = _owned_path(self.root, relative)
            current = transaction.read(path)
            if current is not None and current != content:
                raise ValueError(f'Existing guest content differs from its fingerprint: {path}')
            if current is None:
                binaries[path] = content
        # Reusing an identical, unlisted binary does not give the installer
        # ownership. Only record new writes and paths on the previous receipt.
        previous_owned = json.loads(self.previous).get('owned_files', []) if self.previous else []
        self.index['owned_files'] = sorted(set(previous_owned) | {
            path.relative_to(self.root).as_posix() for path in binaries})
        for path, content in binaries.items():
            transaction.put(path, content)
        if include_index:
            transaction.put(self.root/'index.json', self._index_content())
        return list(binaries)

    def _index_content(self):
        return json.dumps(self.index, ensure_ascii=True, indent=2).encode()

    def stage(self):
        # Compatibility for callers which need the inactive binaries at their
        # final paths. Leave their undo journal until commit or the next writer.
        with _game_transaction(self.root.parent, 'stage guests') as tx:
            tx.root.mkdir(parents=True, exist_ok=True)
            self.created = self._plan(tx, include_index=False)
            tx.commit(provisional=True)

    def commit(self):
        if not self.committed:
            with _game_transaction(self.root.parent, 'install guests') as tx:
                tx.root.mkdir(parents=True, exist_ok=True)
                self.created = self._plan(tx)
                tx.commit()
                self.committed = True
        return self.index

    def rollback(self):
        with _game_transaction(self.root.parent, 'roll back guests') as tx:
            if self.committed:
                if tx.read(self.root/'index.json') != self._index_content():
                    raise ValueError('Cannot roll back a newer guest installation')
                tx.put(self.root/'index.json', self.previous)
                for path in self.created:
                    if _digest(tx.read(path)) == path.parent.name:
                        tx.put(path, None)
                        tx.prune.add(path.parent)
                tx.prune.add(self.root)
                tx.commit()
            self.committed = False
            self.created = []


def prepare_guests(source, installation, *, kind='renpy-guest'):
    with _game_transaction(installation, 'prepare guests'):
        return _prepare_guests(source, installation, kind)


def _prepare_guests(source, installation, kind):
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
            if (kind != 'renpy-guest' or runtime.get('python_library') != 'python27.dll'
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
                selected[key]['load_path'] = str(_short_root() / digest / ('rl_nw_' + capability + '.node'))
        artifacts.append((relative, content))
    if kind == 'nwjs-guest':
        index['nwjs'] = nwjs
    else:
        index['targets'] = targets
        index['capabilities'] = capabilities
    return GuestDeployment(root, index, artifacts)


def _digest(content):
    transaction = _transaction.get()
    if transaction is not None:
        return transaction.digest(content)
    return hashlib.sha256(content).hexdigest() if content is not None else None


def _read(path):
    started = time.perf_counter_ns()
    content = None
    try:
        content = path.read_bytes()
        return content
    except FileNotFoundError:
        return None
    finally:
        transaction = _transaction.get()
        if transaction is not None:
            transaction.metrics['read_count'] = transaction.metrics.get('read_count', 0) + 1
            transaction.metrics['read_bytes'] = transaction.metrics.get('read_bytes', 0) + len(content or b'')
            transaction.add_time('read', started)


def _stage_file(path, content):
    transaction = _transaction.get()
    started = time.perf_counter_ns()
    with path.open('xb') as stream:
        stream.write(content)
        stream.flush()
        syncing = time.perf_counter_ns()
        try:
            os.fsync(stream.fileno())
        finally:
            if transaction is not None:
                transaction.add_time('fsync', syncing)
                transaction.metrics['fsync_count'] = transaction.metrics.get('fsync_count', 0) + 1
    if _digest(_read(path)) != _digest(content):
        raise OSError(f'Staged file verification failed: {path}')
    if transaction is not None:
        transaction.add_time('stage', started)
        transaction.metrics['staged_files'] = transaction.metrics.get('staged_files', 0) + 1
        transaction.metrics['staged_bytes'] = transaction.metrics.get('staged_bytes', 0) + len(content)


def _publish(path, staged):
    os.replace(staged, path)


def _prune(directories):
    for directory in sorted(set(directories), key=lambda p: len(p.parts), reverse=True):
        if directory.is_dir() and not any(directory.iterdir()):
            directory.rmdir()


def _short_root():
    user = os.environ.get('LOCALAPPDATA')
    if not user:
        raise ValueError('guest-cache-root-unavailable')
    root = Path(user) / 'RenpyLens' / 'native-guests' / 'v1'
    if any(_linked(part) for part in (root, root.parent, root.parent.parent)):
        raise ValueError('linked guest cache')
    return Path(_loader_path(str(root)))


def _cache_entries(root, index):
    if not index or index.get('owner') != OWNER:
        return
    groups = [('rl_renpy_prediction', index.get('targets', {})),
              ('rl_renpy_embedded', index.get('capabilities', {}).get('embedded', {}))]
    groups.extend(('rl_nw_' + cap, entries) for cap, entries in index.get('nwjs', {}).items()
                  if cap in ('embedded', 'prefetch'))
    for module, entries in groups:
        for key, entry in entries.items():
            source = _owned_path(root, entry['binary'])
            if module.startswith('rl_nw_'):
                name = module + '.node'
            elif key.startswith('windows-') and 'cp27' in key and len(str(source)) >= 260:
                name = module + '.pyd'
            else:
                continue
            if entry['sha256'] != source.parent.name:
                raise ValueError('invalid guest cache fingerprint')
            yield source, source.parent.name, name


def _linked(path):
    try:
        return bool(path.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    except FileNotFoundError:
        return False


@contextmanager
def _reference_store(root):
    _owned_root(str(root))
    path = root / 'references-v1.sqlite'
    if not path.exists():
        fd, temporary = tempfile.mkstemp(dir=root, prefix='.references-')
        os.close(fd)
        try:
            with closing(sqlite3.connect(temporary)) as initial:
                initial.executescript("""PRAGMA application_id = 1380730673;
                    CREATE TABLE modules (digest TEXT, name TEXT, owned INTEGER, PRIMARY KEY(digest,name));
                    CREATE TABLE refs (game TEXT, digest TEXT, name TEXT, PRIMARY KEY(game,digest,name));""")
            try:
                os.rename(temporary, path)
            except FileExistsError:
                pass
        finally:
            Path(temporary).unlink(missing_ok=True)
    if _linked(path):
        raise ValueError('linked guest cache registry')
    db = sqlite3.connect(path, timeout=10)
    try:
        if db.execute('PRAGMA application_id').fetchone() != (1380730673,):
            raise ValueError('unowned guest cache registry')
        with db:
            db.execute('BEGIN IMMEDIATE')
            yield db
    finally:
        db.close()


def _cache_references(transaction, index, *, release):
    files = list(_cache_entries(transaction.root / DIRECTORY, index))
    if not files and not os.environ.get('LOCALAPPDATA'):
        return
    root = _short_root()
    game = os.path.normcase(str(transaction.root))
    if not files and not (root / 'references-v1.sqlite').exists():
        return
    with _reference_store(root) as db:
        if release:
            db.execute('DELETE FROM refs WHERE game=?', (game,))
        for source, digest, name in files:
            folder = root / digest
            destination = folder / name
            if _linked(folder) or _linked(destination):
                raise ValueError('linked guest module')
            db.execute('INSERT OR IGNORE INTO modules VALUES (?,?,?)',
                       (digest, name, int(not destination.exists())))
            db.execute('INSERT OR IGNORE INTO refs VALUES (?,?,?)', (game, digest, name))
        if release:
            _prune_cache(root, db)
    if not release:
        for source, digest, name in files:
            data = transaction.changes[source] if source in transaction.changes else transaction.read(source)
            cache_binary(data, digest, Path(name).stem)


def _prune_cache(root, db):
    for digest, name, owned in db.execute(
            'SELECT * FROM modules WHERE NOT EXISTS (SELECT 1 FROM refs '
            'WHERE refs.digest=modules.digest AND refs.name=modules.name)').fetchall():
        if not re.fullmatch('[a-f0-9]{64}', digest) or name not in (
                'rl_renpy_prediction.pyd', 'rl_renpy_embedded.pyd', 'rl_nw_prefetch.node', 'rl_nw_embedded.node'):
            continue
        folder = root / digest
        path = folder / name
        if owned and not _linked(folder) and not _linked(path):
            try:
                if path.exists() and _digest(path.read_bytes()) == digest:
                    path.unlink()
            except OSError:
                # A mapped Windows module remains locked until its last loader exits.
                continue
            if folder.is_dir() and not any(folder.iterdir()):
                folder.rmdir()
        db.execute('DELETE FROM modules WHERE digest=? AND name=?', (digest, name))


def _retry_cache_cleanup():
    if os.name == 'nt' and os.environ.get('LOCALAPPDATA'):
        root = _short_root()
        if (root / 'references-v1.sqlite').is_file():
            with _reference_store(root) as db:
                _prune_cache(root, db)




class _GameTransaction:
    """An ordered write set. Only a fully staged journal may change game files."""

    def __init__(self, root, intent):
        self.root = root
        self.stage = root / '.renpylens-transaction'
        self.intent = intent
        self.before = {}
        self.changes = {}
        self.prune = set()
        self.inactive = {}
        self.metrics = {}
        self._digests = {}
        self._paths = {}
        self._inventories = {}

    def add_time(self, phase, started):
        key = phase + '_ms'
        self.metrics[key] = self.metrics.get(key, 0) + (time.perf_counter_ns()-started)/1e6

    def digest(self, content):
        if content is None:
            return None
        self.metrics['digest_calls'] = self.metrics.get('digest_calls', 0) + 1
        immutable = isinstance(content, bytes)
        previous = self._digests.get(id(content)) if immutable else None
        if previous is not None and previous[0] is content:
            return previous[1]
        started = time.perf_counter_ns()
        checksum = hashlib.sha256(content).hexdigest()
        self.add_time('digest', started)
        self.metrics['digest_computations'] = self.metrics.get('digest_computations', 0) + 1
        self.metrics['digest_bytes'] = self.metrics.get('digest_bytes', 0) + len(content)
        if immutable:
            self._digests[id(content)] = content, checksum
        return checksum

    def inventory(self, root=None):
        """Share directory metadata during planning, never file ownership checks."""
        root = self.root if root is None else Path(root)
        for parent, entries in self._inventories.items():
            if root.is_relative_to(parent):
                return {p: kind for p, kind in entries.items() if p != root and p.is_relative_to(root)}
        if not root.exists():
            return {}
        started = time.perf_counter_ns()
        entries = {}
        pending = [root]
        while pending:
            directory = pending.pop()
            with os.scandir(directory) as children:
                for child in children:
                    path = directory/child.name
                    directory_entry = child.is_dir(follow_symlinks=False)
                    linked = child.is_symlink()
                    if directory_entry and os.name == 'nt':
                        linked |= bool(child.stat(follow_symlinks=False).st_file_attributes &
                                       stat.FILE_ATTRIBUTE_REPARSE_POINT)
                    entries[path] = 'linked' if linked else 'directory' if directory_entry else 'file'
                    if (directory_entry and not linked and
                            child.name.lower() not in ('save', 'saves', '.renpylens-transaction')):
                        pending.append(path)
        self._inventories[root] = entries
        self.add_time('inventory', started)
        self.metrics['inventory_count'] = self.metrics.get('inventory_count', 0) + 1
        self.metrics['inventory_entries'] = self.metrics.get('inventory_entries', 0) + len(entries)
        return entries

    def path(self, path):
        # www/package games keep their one NW startup entry beside www.
        original = os.path.abspath(path)
        path = self._paths.get(original)
        if path is None:
            path = Path(guest_io_path(os.path.abspath(original), resolve=False))
            self._paths[original] = path
        if not (path.is_relative_to(self.root) and path != self.root
                or self.root.name.lower() == 'www' and path == self.root.parent/'package.json'):
            raise ValueError(f'Path outside game installation: {path}')
        if path != Path(guest_io_path(str(path.resolve()))):
            raise ValueError(f'Linked game installation path: {path}')
        if path.is_relative_to(self.stage):
            raise ValueError(f'Invalid transaction destination: {path}')
        return path

    def read(self, path):
        path = self.path(path)
        if path not in self.before:
            self.before[path] = _read(path)
        return self.before[path]

    def put(self, path, content):
        path = self.path(path)
        if path not in self.before:
            self.before[path] = _read(path)
        if self.before[path] != content:
            self.changes[path] = content

    def entry(self, path, content, inactive):
        path = self.path(path)
        old = self.read(path)
        if self.changes and old is not None and old != inactive:
            self.inactive[path] = inactive
            self.changes[path] = content
        else:
            self.put(path, content)

    def _cursor(self, position):
        temporary = self.stage/'position.tmp'
        temporary.unlink(missing_ok=True)
        _stage_file(temporary, str(position).encode())
        os.replace(temporary, self.stage/'position')

    def _clear_stage(self):
        # A reserved-name collision must never recursively erase a user folder.
        files = list(self.stage.iterdir())
        for path in files:
            if (not re.fullmatch(r'(owner-v1|journal|preparing|finished|commit-v2\.tmp|undo-v2|restore-[0-9]+|position(?:\.tmp)?|(?:new|old)-[0-9]+)', path.name)
                    or not path.is_file() or path.is_symlink()):
                raise ValueError(f'Unknown file in transaction directory: {path}')
        for path in files:
            if path.name not in ('finished', 'owner-v1'):
                path.unlink()
        (self.stage/'finished').unlink(missing_ok=True)
        (self.stage/'owner-v1').unlink(missing_ok=True)
        self.stage.rmdir()

    def _journal_destination(self, name):
        path = self.path(self.root/name)
        relative = Path(os.path.relpath(path, self.root)).as_posix().lower()
        # A journal lives in the game directory. Its paths are data, never
        # authority to replace arbitrary files in the game or a user save.
        if relative in {'_renpylens_semantics.zip', '.renpylens-hook.json', 'js/plugins.js',
                        'js/plugins/renpylensbridge.js', 'package.json', '../package.json',
                        '.renpylens/install.json', '.renpylens/plugins.js.original',
                        '.renpylens/package.json.original', DIRECTORY+'/index.json'}:
            return path
        if (re.fullmatch(r'_renpylens_semantics\.preserved-[a-f0-9]{64}\.zip', relative)
                or re.fullmatch(r'_translator_hook\.preserved-[a-f0-9]{64}\.rpyc\.original', relative)):
            return path
        if relative.startswith(DIRECTORY+'/'):
            _owned_path(self.root/DIRECTORY, relative[len(DIRECTORY)+1:])
            return path
        if (path.name.lower().startswith('_translator_hook') and path.suffix.lower() in ('.rpy', '.rpyc')
                and not {'saves', 'save'} & set(Path(relative).parts)):
            return path
        raise ValueError(f'Unknown transaction destination: {name}')

    def recover(self):
        if not self.stage.exists():
            return
        if self.stage != Path(guest_io_path(str(self.stage.resolve()))) or not self.stage.is_dir():
            raise ValueError(f'Invalid transaction directory: {self.stage}')
        if not (self.stage/'owner-v1').is_file() and any(self.stage.iterdir()):
            raise ValueError(f'Unowned transaction directory: {self.stage}')
        journal = self.stage/'journal'
        finished = self.stage/'finished'
        if journal.is_file() or finished.is_file():
            content = (journal if journal.is_file() else finished).read_bytes()
            record = json.loads(content)
            if record.get('version', 1) not in (1, 2):
                raise ValueError('Unsupported game transaction version')
            if record.get('version') == 2:
                self._recover_removal(record, content)
                return
            rows = [(self._journal_destination(row['path']), row) for row in record['files']]
            parents = {parent for path, _ in rows for parent in path.parents if parent.is_relative_to(self.root)}
            directories = [self.path(self.root/d) for d in record['created_dirs' if journal.is_file() else 'prune']]
            if any(d not in parents for d in directories):
                raise ValueError('Invalid transaction cleanup directory')
            if journal.is_file():
                cursor = self.stage/'position'
                count = int(cursor.read_bytes()) if cursor.exists() else 0
                if not 0 <= count <= len(rows):
                    raise ValueError('Invalid transaction position')
                for i in reversed(range(count)):
                    path, row = rows[i]
                    current = _digest(_read(path))
                    if current != row['old']:
                        if current != row['new']:
                            raise ValueError(f'Game file changed during transaction recovery: {path}')
                        if row['old'] is None:
                            path.unlink()
                        else:
                            backup = self.stage/f'old-{i}'
                            if _digest(_read(backup)) != row['old']:
                                raise OSError(f'Invalid rollback copy for {path}')
                            _publish(path, backup)
                    self._cursor(i)
                _prune(directories)
                journal.unlink()
            else:
                _prune(directories)
        self._clear_stage()

    def _recover_removal(self, record, content):
        rows = [(self._journal_destination(row['path']), row) for row in record['files']]
        if len({p for p, _ in rows}) != len(rows):
            raise ValueError('Duplicate removal transaction destination')
        parents = {parent for path, _ in rows for parent in path.parents if parent.is_relative_to(self.root)}
        prune = [self.path(self.root/name) for name in record['prune']]
        created = [self.path(self.root/name) for name in record['created_dirs']]
        if any(p not in parents for p in prune + created):
            raise ValueError('Invalid transaction cleanup directory')
        finished = self.stage/'finished'
        if finished.exists():
            if finished.is_symlink() or finished.read_bytes() != content:
                raise ValueError('Invalid removal commit marker')
            _prune(prune)
        else:
            undo_path = self.stage/'undo-v2'
            if undo_path.is_symlink():
                raise ValueError('Linked removal undo container')
            undo = _read(undo_path)
            if undo is None or len(undo) != record['undo_size'] or _digest(undo) != record['undo_sha256']:
                raise OSError('Invalid removal undo container')
            # Validate every slice before restoring any destination.
            for _, row in rows:
                offset, size = row['offset'], row['size']
                if (type(offset) is not int or type(size) is not int or offset < 0 or size < 0
                        or offset + size > len(undo) or type(row['mode']) is not int
                        or not 0 <= row['mode'] <= 0o7777):
                    raise ValueError('Invalid removal undo extent')
                if row['old'] is not None and _digest(undo[offset:offset+size]) != row['old']:
                    raise OSError('Invalid removal undo image')
            for i in reversed(range(len(rows))):
                path, row = rows[i]
                self.path(path)  # Fresh reparse/link validation before each mutation.
                current = _digest(_read(path))
                if current == row['old']:
                    continue
                if current != row['new']:
                    raise ValueError(f'Game file changed during transaction recovery: {path}')
                if row['old'] is None:
                    path.unlink()
                else:
                    image = undo[row['offset']:row['offset']+row['size']]
                    staged = self.stage/f'restore-{i}'
                    if staged.exists():
                        if not staged.is_file() or staged.is_symlink():
                            raise ValueError('Invalid removal restore file')
                        staged.unlink()
                    _stage_file(staged, image)
                    staged.chmod(row['mode'])
                    _publish(path, staged)
            _prune(created)
        self._clear_stage()

    def commit(self, publish=_publish, *, provisional=False, removal=False):
        if hasattr(self, '_planning_started'):
            self.add_time('plan', self._planning_started)
        def commit():
            if removal:
                if provisional or self.inactive:
                    raise ValueError('Removal transactions cannot contain installation transitions')
                return self._commit_removal(publish)
            return self._commit(publish, provisional=provisional)
        manifest = self.root / DIRECTORY / 'index.json'
        if os.name != 'nt' or provisional or manifest not in self.before:
            return commit()
        content = self.changes.get(manifest, self.before[manifest])
        try:
            index = _parse_index(content) if content is not None else {}
        except _UnownedGuestDirectory:
            # A capture-only hook transaction may have observed a foreign index.
            # Keep its bytes in the change check, without touching its cache.
            if manifest in self.changes:
                raise
            return commit()
        # Reserve both old and new files durably before publishing the index.
        # A crash conservatively retains reservations until the next transaction.
        try:
            if index and any(_cache_entries(self.root / DIRECTORY, index)):
                _cache_references(self, index, release=False)
            commit()
        finally:
            if not self.stage.exists():
                self.reconcile_cache()

    def reconcile_cache(self):
        started = time.perf_counter_ns()
        try:
            actual = _read(self.root / DIRECTORY / 'index.json')
            index = json.loads(actual) if actual is not None else {}
            if actual is not None and (not isinstance(index, dict) or index.get('owner') != OWNER):
                return
            _cache_references(self, index, release=True)
        except (OSError, ValueError, sqlite3.Error) as error:
            # Game files already committed or rolled back. Preserve uncertain references.
            logging.getLogger(__name__).warning('Native cache cleanup deferred (%s)', type(error).__name__)
        finally:
            self.add_time('reconcile', started)

    def _prepare_steps(self):
        # An update briefly returns to the original game entry before changing
        # shared dependencies. Reverse replay consequently restores the old
        # entry last, even if the recovery process itself is interrupted.
        steps = [(p, self.before[p], data) for p, data in self.inactive.items()]
        steps.extend((p, self.inactive.get(p, self.before[p]), data) for p, data in self.changes.items())
        rows, missing = [], set()
        for path, old, content in steps:
            parent = path.parent
            while not parent.exists():
                missing.add(parent)
                parent = parent.parent
            writable = stat.S_IWUSR | stat.S_IWGRP | stat.S_IWOTH
            if (not os.access(parent, os.W_OK) or not parent.stat().st_mode & writable
                    or self.before[path] is not None and not path.stat().st_mode & writable):
                raise PermissionError(f'Read-only installation path: {path}')
            if not parent.is_dir() or parent.stat().st_dev != self.root.stat().st_dev:
                raise OSError(f'Invalid staging volume for {path}')
            rows.append({'path': os.path.relpath(path, self.root), 'old': _digest(old), 'new': _digest(content)})
        record = dict(intent=self.intent, files=rows,
                      created_dirs=[os.path.relpath(d, self.root) for d in missing],
                      prune=[os.path.relpath(d, self.root) for d in self.prune
                             if any(d in path.parents for path in self.changes)])
        return steps, record

    def _commit_removal(self, publish):
        if not self.changes:
            return
        started = time.perf_counter_ns()
        steps, record = self._prepare_steps()
        record['version'] = 2
        offset, images = 0, []
        for row, (path, old, _) in zip(record['files'], steps):
            row.update(offset=offset, size=len(old or b''),
                       mode=stat.S_IMODE(path.stat().st_mode) if old is not None else 0o600)
            if old is not None:
                images.append(old)
                offset += len(old)
        undo = b''.join(images)
        record.update(undo_size=len(undo), undo_sha256=_digest(undo))
        content = json.dumps(record).encode()
        self.stage.mkdir()
        try:
            (self.stage/'owner-v1').touch(exist_ok=False)
            staging = time.perf_counter_ns()
            _stage_file(self.stage/'undo-v2', undo)
            for i, (path, old, new) in enumerate(steps):
                if new is not None:
                    staged = self.stage/f'new-{i}'
                    _stage_file(staged, new)
                    if old is not None:
                        staged.chmod(record['files'][i]['mode'])
            _stage_file(self.stage/'preparing', content)
            self.add_time('prepare', staging)
            checking = time.perf_counter_ns()
            for path, original in self.before.items():
                self.path(path)
                if _read(path) != original:
                    raise ValueError(f'Game file changed while staging: {path}')
            self.add_time('validate', checking)
            os.replace(self.stage/'preparing', self.stage/'journal')
            applying = time.perf_counter_ns()
            for i, (path, old, new) in enumerate(steps):
                self.path(path)
                if _read(path) != old:
                    raise ValueError(f'Game file changed before replacement: {path}')
                if new is None:
                    path.unlink()
                else:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    publish(path, self.stage/f'new-{i}')
            self.add_time('apply', applying)
            _stage_file(self.stage/'commit-v2.tmp', content)
            os.replace(self.stage/'commit-v2.tmp', self.stage/'finished')
        except Exception:
            self.recover()
            raise
        finally:
            self.add_time('commit', started)
        finalizing = time.perf_counter_ns()
        self.recover()
        self.add_time('finalize', finalizing)

    def _commit(self, publish=_publish, *, provisional=False):
        if not self.changes:
            return
        steps, record = self._prepare_steps()
        self.stage.mkdir()
        try:
            (self.stage/'owner-v1').touch(exist_ok=False)
            for i, (path, old, content) in enumerate(steps):
                for label, data in (('old', old), ('new', content)):
                    if data is not None:
                        staged = self.stage/f'{label}-{i}'
                        _stage_file(staged, data)
                        if self.before[path] is not None:
                            staged.chmod(stat.S_IMODE(path.stat().st_mode))
            _stage_file(self.stage/'preparing', json.dumps(record).encode())
            for path, original in self.before.items():
                if _read(path) != original:
                    raise ValueError(f'Game file changed while staging: {path}')
            os.replace(self.stage/'preparing', self.stage/'journal')
            for i, (path, old, content) in enumerate(steps):
                if _read(path) != old:
                    raise ValueError(f'Game file changed before replacement: {path}')
                self._cursor(i + 1)
                if content is None:
                    path.unlink()
                else:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    publish(path, self.stage/f'new-{i}')
            if provisional:
                return
            os.replace(self.stage/'journal', self.stage/'finished')
        except Exception:
            self.recover()
            raise
        self.recover()


@contextmanager
def _game_transaction(installation, intent):
    started = time.perf_counter_ns()
    root = Path(guest_io_path(str(Path(installation).resolve())))
    # Keep the stable advisory-lock inode outside the installation. The OS
    # releases the lock when its owner dies, even before Python cleanup runs.
    lock_id = hashlib.sha256(os.path.normcase(str(root)).encode('utf-8')).hexdigest()
    lock_path = Path(tempfile.gettempdir()) / ('renpylens-install-' + lock_id + '.lock')
    # Delete the Windows lock on the last close, including forced process exit.
    opener = (lambda path, flags: os.open(path, flags | os.O_TEMPORARY)) if os.name == 'nt' else None
    with open(lock_path, 'a+b', opener=opener) as lock:
        try:
            lock.seek(0)
            if os.name == 'nt':
                import msvcrt
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise OSError(f'Another installation transaction is active for {installation}') from exc
        transaction = _GameTransaction(root, intent)
        transaction.add_time('lock', started)
        token = _transaction.set(transaction)
        status = 'done'
        try:
            recovering = transaction.stage.exists()
            recovery = time.perf_counter_ns()
            transaction.recover()
            transaction.add_time('recovery', recovery)
            if recovering and os.name == 'nt':
                transaction.reconcile_cache()
            transaction._planning_started = time.perf_counter_ns()
            yield transaction
        except BaseException:
            status = 'failed'
            raise
        finally:
            _transaction.reset(token)
            if _timing_sink is not None:
                _timing_sink(dict(status=status,
                    duration_ms=round((time.perf_counter_ns()-started)/1e6, 3),
                    changes=len(transaction.changes),
                    **{k:round(v,3) if k.endswith('_ms') else v for k,v in transaction.metrics.items()}))


def _plan_guests(transaction, source, installation, kind):
    transaction.read(Path(installation)/DIRECTORY/'index.json')
    deployment = _prepare_guests(source, installation, kind)
    deployment._plan(transaction)
    return deployment.index


def _plan_guest_removal(transaction, installation, *, preserved=None):
    root = Path(guest_io_path(str(installation))) / DIRECTORY
    transaction.read(root/'index.json')
    if not root.exists():
        return False
    index = _index(root)
    removed = set()
    for relative in index.get('owned_files', []):
        path = _owned_path(root, relative)
        if _digest(transaction.read(path)) == path.parent.name:
            removed.add(path)
            transaction.prune.add(path.parent)
    index_path = root/'index.json'
    entries = transaction.inventory(root)
    foreign = [p for p in entries if p != index_path and p not in removed and p not in transaction.prune]
    if preserved is not None:
        preserved.extend(p for p in foreign if entries[p] != 'directory')
    empty = {'owner': OWNER, 'targets': {}, 'owned_files': []}
    transaction.put(index_path, json.dumps(empty, indent=2).encode() if foreign else None)
    for path in sorted(removed):
        transaction.put(path, None)
    transaction.prune.add(root)
    return True


def install_guests(source, installation, *, kind='renpy-guest'):
    with _game_transaction(installation, 'install guests') as transaction:
        transaction.root.mkdir(parents=True, exist_ok=True)
        index = _plan_guests(transaction, source, installation, kind)
        transaction.commit()
        return index


def remove_guests(installation):
    with _game_transaction(installation, 'remove guests') as transaction:
        removed = _plan_guest_removal(transaction, installation)
        transaction.commit(removal=True)
        return removed
