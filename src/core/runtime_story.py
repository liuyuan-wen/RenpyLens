"""Prepare version and render data independently of the game launch and text database."""
from concurrent.futures import CancelledError, ThreadPoolExecutor
from collections import OrderedDict
from copy import deepcopy
from functools import lru_cache, partial
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
from threading import Event, Lock
import time
from uuid import uuid4

from core import logging as journal
from renpylens_semantics.guest_cache import guest_io_path
from renpylens_semantics.render_index import RenderIndex, read_record
from renpylens_semantics.story_identity import compatible_story_record, digest, speaker_slot, translation_id


def _check_cancel(cancel):
    if cancel is not None and cancel.is_set():
        raise CancelledError()


def files_for_version(directory, cancel=None):
    """List effective loose scripts and archives without reading their payloads."""
    root = Path(directory)
    paths = {}
    def failed(error):
        raise error

    for folder, dirs, names in os.walk(root, onerror=failed):
        _check_cancel(cancel)
        dirs[:] = [name for name in dirs if name.lower() not in {
            'cache', 'saves', 'save', 'tmp', 'temp', '.renpy', '__pycache__', '_renpylens_native',
        } and not name.lower().startswith(('zz_renpylens_', '.renpylens-'))]
        for name in names:
            _check_cancel(cancel)
            path = Path(folder, name)
            suffix = path.suffix.lower()
            if suffix not in ('.rpy', '.rpyc', '.rpa') or name.lower().startswith(
                    ('_translator_hook', 'zz_renpylens_')):
                continue
            logical = (path.with_suffix('.rpy') if suffix == '.rpyc' else path).relative_to(root).as_posix()
            if logical not in paths or suffix != '.rpyc':
                paths[logical] = path
    entries = []
    for logical, path in sorted(paths.items()):
        _check_cancel(cancel)
        stat = path.stat()
        entries.append([logical, path.relative_to(root).as_posix(), stat.st_size, stat.st_mtime_ns,
                        stat.st_ctime_ns, stat.st_ino])
    return entries


def content_revision(directory, entries, previous=None, cancel=None):
    """Fingerprint archives conservatively. Reuse hashes of unchanged files."""
    old = {tuple(row): checksum for row, checksum in (previous or {}).get('files', ())}
    hashed = []
    for row in entries:
        _check_cancel(cancel)
        checksum = old.get(tuple(row))
        if not checksum:
            with open(Path(directory, row[1]), 'rb') as stream:
                fingerprint = hashlib.sha256()
                while True:
                    _check_cancel(cancel)
                    block = stream.read(1024 * 1024)
                    if not block:
                        break
                    fingerprint.update(block)
                checksum = fingerprint.hexdigest()
        hashed.append([row, checksum])
    if files_for_version(directory, cancel) != entries:
        raise ValueError('Game scripts changed during version verification')
    version = 'C_' + digest([[row[0], checksum] for row, checksum in hashed])
    return dict(version=version, files=hashed)


def rpgmaker_content_graph(directory):
    """Version actual data and executable scripts, excluding our installed bridge.

    File names are project-relative. Neither timestamps, installation paths nor
    the session parameters inserted into plugins.js contribute to this scope.
    An incomplete/encrypted project cannot prove persistent cache identity.
    """
    root = Path(directory)
    data = sorted((root / 'data').glob('*.json'))
    if not data:
        raise ValueError('RPG Maker data files are unavailable')
    scripts = sorted((root / 'js').rglob('*.js'))
    paths = [*data, *(path for path in scripts if path.name != 'RenpyLensBridge.js')]
    hashes, observations = [], []
    def stamp(path):
        stat = path.stat()
        return stat.st_size,stat.st_mtime_ns,stat.st_ctime_ns,stat.st_ino
    for path in paths:
        before = stamp(path)
        contents = path.read_bytes()
        if before != stamp(path):
            raise ValueError('RPG Maker content changed during verification')
        observations.append((path,before))
        if path == root / 'js' / 'plugins.js':
            text = contents.decode('utf-8-sig')
            text = re.sub(r'/\* RENPYLENS_BRIDGE_BEGIN \*/.*?/\* RENPYLENS_BRIDGE_END \*/', '', text, flags=re.S)
            # The ordinary registry is JSON inside a JS assignment. Normalize
            # its own bridge entry too, for projects using that registration.
            match = re.fullmatch(r'\s*(?://[^\n]*\n\s*)*var\s+\$plugins\s*=\s*(\[.*\])\s*;?\s*', text, re.S)
            if match:
                # RPG Maker executes JavaScript: an outer trailing comma is
                # valid there, although the editor normally emits strict JSON.
                # Other JS registries still have a byte-exact content proof;
                # normalization must never evaluate them or reject a game.
                try:
                    registry = json.loads(re.sub(r',\s*\]$', ']', match[1]))
                except ValueError:
                    registry = None
            else:
                registry = None
            if isinstance(registry, list) and all(isinstance(item, dict) for item in registry):
                contents = json.dumps([item for item in registry if item.get('name') != 'RenpyLensBridge'],
                                      sort_keys=True, ensure_ascii=True, separators=(',', ':')).encode('ascii')
            else:
                contents = text.strip().encode('utf-8')
        hashes.append([path.relative_to(root).as_posix(), hashlib.sha256(contents).hexdigest()])
    # Detect additions/removals during hashing; reads themselves supply the
    # content proof rather than a path/mtime-derived pseudo version.
    if (data != sorted((root / 'data').glob('*.json')) or scripts != sorted((root / 'js').rglob('*.js'))
            or any(stamp(path) != before for path,before in observations)):
        raise ValueError('RPG Maker content changed during verification')
    return 'rpgmaker-content-v1:' + digest(hashes)


@lru_cache(maxsize=1)
def _windows_rename():
    import ctypes
    from ctypes import wintypes

    class RenameInfo(ctypes.Structure):
        _fields_ = [('flags', wintypes.DWORD), ('directory', wintypes.HANDLE),
                    ('name_length', wintypes.DWORD), ('name', wintypes.WCHAR * 1)]

    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.CreateFileW.argtypes = (wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                                   wintypes.LPVOID, wintypes.DWORD, wintypes.DWORD, wintypes.HANDLE)
    kernel.CreateFileW.restype = wintypes.HANDLE
    kernel.SetFileInformationByHandle.argtypes = (wintypes.HANDLE, ctypes.c_int, wintypes.LPVOID, wintypes.DWORD)
    kernel.SetFileInformationByHandle.restype = wintypes.BOOL
    kernel.CloseHandle.argtypes = (wintypes.HANDLE,)

    def replace(source, destination):
        # FileRenameInfoEx keeps the old inode readable by existing handles.
        # MoveFileEx (os.replace) fails even with a share-delete reader open.
        name = str(destination).encode('utf-16-le')
        size = max(ctypes.sizeof(RenameInfo), RenameInfo.name.offset + len(name) + ctypes.sizeof(wintypes.WCHAR))
        info = ctypes.create_string_buffer(size)
        fields = RenameInfo.from_buffer(info)
        fields.flags = 3  # REPLACE_IF_EXISTS | POSIX_SEMANTICS
        fields.name_length = len(name)
        ctypes.memmove(ctypes.addressof(info) + RenameInfo.name.offset, name, len(name))
        handle = kernel.CreateFileW(str(source), 0x10000, 7, None, 3, 0, None)
        if handle == ctypes.c_void_p(-1).value:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            if kernel.SetFileInformationByHandle(handle, 22, info, size):  # FileRenameInfoEx
                return
            error = ctypes.get_last_error()
        finally:
            kernel.CloseHandle(handle)
        if error in (1, 50, 87):  # Filesystem or Windows version lacks extended rename.
            os.replace(source, destination)
        else:
            raise ctypes.WinError(error)

    return replace


def atomic_record(path, value):
    path = Path(guest_io_path(str(path)))
    path.parent.mkdir(parents=True, exist_ok=True)
    pending = path.with_name('.' + uuid4().hex + '.pending')
    try:
        pending.write_text(json.dumps(value, ensure_ascii=True, separators=(',', ':')), encoding='ascii')
        replace = _windows_rename() if sys.platform == 'win32' else os.replace
        replace(pending, path)
    finally:
        pending.unlink(missing_ok=True)


POLICY_FIELDS = ('source_lang', 'batch_prompt', 'keep_original_names', 'entity_protocol',
                 'temperature', 'auto_collect_names', 'history_count', 'provide_history_translations')

_policy_lock = Lock()
_policy_cache = OrderedDict()

def legacy_story_policy(config):
    from config import batch_prompt_cache_key
    fields = ('translation_engine', *POLICY_FIELDS[:-1])
    return digest(['story-policy-v1', [batch_prompt_cache_key(config.get(key)) if key == 'batch_prompt'
                                      else config.get(key) for key in fields]])


def translation_policy(config):
    from config import batch_prompt_cache_key
    from provider_registry import find_custom_channel, get_provider_spec, machine_provider
    from plugin_manager import is_plugin_provider, split_provider_id

    provider = config.get('translation_engine') or 'builtin'
    values = {key: config.get(key) for key in POLICY_FIELDS}
    if is_plugin_provider(provider):
        owner, _ = split_provider_id(provider)
        destination = (config.get('plugins_revision', 0),
                       config.get('plugins', {}).get(owner, {}).get('settings', {}))
    else:
        channel = find_custom_channel(config, provider) if get_provider_spec(provider) is None else None
        if channel is not None:
            destination = (channel.get('model'), channel.get('url'), channel.get('profile'))
        else:
            destination = tuple((key in config, config.get(key)) for key in (provider + '_model', provider + '_url'))
    inputs = (values, destination)
    with _policy_lock:
        cached = _policy_cache.get(provider)
        if cached and cached[0] == inputs:
            return cached[1]
    values = {**values, 'batch_prompt': batch_prompt_cache_key(values['batch_prompt'])}
    result = digest(['story-policy-v2', machine_provider(config), values])
    with _policy_lock:
        _policy_cache[provider] = deepcopy(inputs), result
        _policy_cache.move_to_end(provider)
        if len(_policy_cache) > 16:
            _policy_cache.popitem(last=False)
    return result


class RuntimeStory:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.active = None
        self._reclaimer = ThreadPoolExecutor(max_workers=1, thread_name_prefix="render-cleanup")
        self.workers = ThreadPoolExecutor(max_workers=2, thread_name_prefix='game-content-version')
        self.lock = Lock()
        self.authorize = lambda: True
        self.deployment_roots = tuple
        self.branch_epoch = None
        self._request = None
        self._cancel = Event()
        self._future = None
        self._index = lru_cache(maxsize=32)(partial(RenderIndex, str(self.directory / 'render')))
        self._name_revisions = {}
        self._verified_legacy = None
        self._legacy_scope_cache = None
        self._legacy_migration = None
        self._legacy_revision = 0

    def cancel(self):
        with self.lock:
            self._cancel.set()
            if self._future:
                self._future.cancel()
            self._request = self._future = self.active = None

    def close(self):
        self.cancel()
        self.workers.shutdown(wait=False, cancel_futures=True)
        self._reclaimer.shutdown(wait=True)

    @staticmethod
    def guest_abis(target):
        if not target or target.engine != 'renpy':
            return ()
        lib = Path(target.root_dir) / 'lib'
        abis = ['windows-x64-cp'+''.join(match.groups())
                for dll in (lib / 'py3-windows-x86_64').glob('libpython*.dll')
                if (match := re.fullmatch(r'libpython(3)\.(\d+)\.dll', dll.name))]
        for arch, bits in (('i686', 'x86'), ('x86_64', 'x64')):
            for prefix in ('windows-', 'py2-windows-'):
                directory = lib / (prefix + arch)
                if (directory / 'libpython2.7.dll').is_file():
                    abis.append('windows-' + bits + '-cp27')
                if bits == 'x86' and (directory / 'python27.dll').is_file():
                    abis.append('windows-x86-cp27-python27')
        return tuple(dict.fromkeys(abis))

    @classmethod
    def supported(cls, target):
        from engine_adapters import renpy_hook_directory
        from renpylens_sdk.native_guests import DIRECTORY

        abis = cls.guest_abis(target)
        if not abis:
            return False
        root = Path(renpy_hook_directory(target)) / DIRECTORY
        index = read_record(str(root / 'index.json')) or {}
        embedded = index.get('capabilities',{}).get('embedded',{})
        return any(embedded.get(abi,{}).get('runtime',{}).get('protocols',{}).get('story_cache') == 1
                   for abi in abis)

    def can_prepare(self, target):
        """Check the selected installation resources before the first deployment."""
        abis = self.guest_abis(target)
        if not abis:
            return False
        for root in self.deployment_roots():
            for abi in abis:
                info = read_record(str(root / abi / 'build-info.json')) or {}
                if (info.get('plugin_id') == 'renpylens-embedded.renpy-guest'
                        and info.get('runtime',{}).get('protocols',{}).get('story_cache') == 1):
                    return True
        return False

    def prepare(self, target, session, ready, expected_version=None):
        key = (target.cache_id, target.content_dir, session, expected_version)
        with self.lock:
            if self._request == key and self._future and (
                    not self._future.done() or self.active):
                return self._future
            self._cancel.set()
            if self._future:
                self._future.cancel()
            self.active = None
            self._request, self._cancel = key, Event()
            self._future = self.workers.submit(self._verify, key, self._cancel, ready)
            return self._future

    def _verify(self, key, cancel, ready):
        game, directory, session, expected_version = key
        path = self.directory / 'versions' / (digest(game) + '.json')
        for attempt in range(3):
            try:
                _check_cancel(cancel)
                entries = files_for_version(directory, cancel)
                stamp = digest(entries)
                verified = self.directory / 'verified' / (stamp + '.json')
                previous = read_record(str(path))
                result = content_revision(directory, entries, previous, cancel)
                content = result['version']
                legacy = dict((previous or {}).get('legacy_namespaces', {}))
                if previous and previous.get('namespace') == 'V_' + str(previous.get('stamp')):
                    old_stamp = previous['stamp']
                    old_content = previous.get('version')
                    old_marker = read_record(str(self.directory / 'verified' / (old_stamp + '.json')))
                    if old_marker == dict(content=old_content, stamp=old_stamp) and old_content:
                        legacy.setdefault(old_content, previous['namespace'])
                # Pin a verified legacy namespace to its content so its machine
                # entries and shared manual overrides keep their original IDs.
                namespace = legacy.get(content, content)
                if expected_version and expected_version != namespace:
                    return
                marker = dict(content=content, stamp=stamp)
                with self.lock:
                    _check_cancel(cancel)
                    if read_record(str(verified)) != marker:
                        atomic_record(verified, marker)
                    record = dict(result, stamp=stamp, namespace=namespace)
                    if legacy:
                        record['legacy_namespaces'] = legacy
                    if previous != record:
                        atomic_record(path, record)
                    self.active = game, namespace, verified
                break
            except CancelledError:
                return
            except (OSError, ValueError) as error:
                if attempt == 2:
                    journal.exception('game', 'story.content_verification_failed', error)
                    return
                if cancel.wait(.1 * (attempt + 1)):
                    return
        if not cancel.is_set():
            ready()

    def bootstrap(self, config, *, fonts=True):
        from core.interface_localization import presentation_labels
        from fonts.presentation import fallback_fonts
        revision = time.time_ns()
        config = dict(config)
        game, version, verified = self.active
        scope = (game, config['target_lang'], version, translation_policy(config))
        self.migrate_legacy_story(scope, config)
        labels = presentation_labels(config, ())
        sample = ''.join(sorted(set(''.join(text for table in labels.values() for text in table.values()))))
        return dict(scope=scope, root=str(self.directory / 'render'), host_pid=os.getpid(), clear_epoch=self.index(scope).epoch(),
                    scope_revision=revision,
                    labels=labels, fonts=fallback_fonts(sample, config['font_family']) if fonts else [],
                    verified=str(verified), graphs=str(self.directory / 'graphs'))

    def launch_descriptor(self, target, config, characters):
        """Reuse a completed verifier; a cold launch keeps the pending path."""
        active = self.active
        if not active or active[0] != target.cache_id or not self.authorize():
            return None
        record = read_record(str(self.directory / 'versions' / (digest(target.cache_id) + '.json'))) or {}
        marker = read_record(str(active[2])) or {}
        if (record.get('namespace') != active[1] or marker.get('content') != record.get('version')
                or marker.get('stamp') != digest(files_for_version(target.content_dir))):
            return None
        scope = self.scope(config)
        names = self.refresh_names(scope, config, characters)
        if names is None:
            return None
        descriptor = self.bootstrap(config, fonts=False)
        from fonts import embedded_config
        from fonts.presentation import ready_default_fonts, warm_default_fonts
        settings = embedded_config(config, target.cache_id)
        samples = [text for table in descriptor['labels'].values() for text in table.values()]
        samples.extend(names.values())
        warm_default_fonts(settings, '\n'.join(samples))
        descriptor.update(fonts=ready_default_fonts(settings,target.cache_id), character_names=names,
                          embedded=config.get('translation_presentation_modes',{}).get(target.cache_id)=='embedded')
        if (self.active is not active or not self.matches(scope,config) or not self.authorize()
                or marker['stamp'] != digest(files_for_version(target.content_dir))):
            return None
        return descriptor

    def matches(self, scope, config):
        return (self.active is not None and len(scope) == 4
                and tuple(scope) == (self.active[0], config['target_lang'], self.active[1], translation_policy(config)))

    def index(self, scope):
        return self._index(tuple(scope))

    def verified_legacy_scope(self, scope):
        active = self.active
        if (not active or (active[0], active[1]) != (scope[0], scope[2])
                or not re.fullmatch(r'V_[0-9a-f]{64}', active[1])):
            return False
        cached = self._verified_legacy
        if cached and cached[0] is active:
            return cached[1]
        # The content verifier only preserves a V_ namespace when the old
        # marker proves that it names the current script contents.
        marker = read_record(str(active[2])) or {}
        valid = bool(re.fullmatch(r'C_[0-9a-f]{64}', marker.get('content', '')))
        self._verified_legacy = active, valid
        return valid

    def legacy_story_scopes(self, scope):
        active = self.active
        address = tuple(scope[:3])
        with self.lock:
            cached = self._legacy_scope_cache
            if cached and cached[0] is active and cached[1] == address:
                return cached[2]
        if not self.verified_legacy_scope(scope):
            return ()
        root = Path(guest_io_path(str(Path(self.index(scope).directory).parent)))
        legacy = []
        for path in root.glob('*/scope.json'):
            old = tuple((read_record(str(path)) or {}).get('scope', ()))
            if (len(old) == 4 and old[:3] == address and old != tuple(scope)
                    and str(path.parent) == guest_io_path(self.index(old).directory)):
                legacy.append(old)
        result = tuple(legacy)
        with self.lock:
            if self.active is active:
                self._legacy_scope_cache = active, address, result
        return result

    @staticmethod
    def _legacy_record(row, old, scope, legacy_policy, key=None):
        if not row or not row.get('translation') or not str(row.get('version', '')).isdecimal():
            return None
        if not compatible_story_record(row, old, scope, legacy_policy):
            return None
        key = key or row['story_key']
        return dict(row, id=translation_id(scope, key), entry_id=row.get('entry_id') or row['id'],
                    story_key=key, _legacy_scope=list(old), _legacy_id=row['id'])

    def migrate_legacy_story(self, scope, config):
        """Seed the current Guest directories before it receives the scope."""
        legacy_policy = legacy_story_policy(config)
        active, epoch = self.active, self.index(scope).epoch()
        with self.lock:
            revision = self._legacy_revision
            stamp = tuple(scope), tuple(epoch), revision
            if self._legacy_migration and self._legacy_migration[0] is active and self._legacy_migration[1] == stamp:
                return
        try:
            for old in self.legacy_story_scopes(scope):
                index = self.index(old)
                root = Path(guest_io_path(index.directory))
                for path in root.glob('[0-9a-f][0-9a-f]/*.json'):
                    raw = read_record(str(path))
                    if not raw or (not raw.get('is_manual') and raw.get('clear_epoch', ['', '']) != epoch):
                        continue
                    record = self._legacy_record(raw, old, scope, legacy_policy)
                    if record:
                        self.publish(scope, [dict(record, clear_epoch=epoch)], migration=(active, revision))
        except OSError as error:
            journal.exception('translation', 'presentation.legacy_story_migration_failed', error)
        else:
            with self.lock:
                if self.active is active and self._legacy_revision == revision:
                    self._legacy_migration = active, stamp

    def story_record(self, item, config, lookup, epoch=None):
        scope, key = tuple(item['story_scope']), item['story_key']
        index = self.index(scope)
        epoch = index.epoch() if epoch is None else epoch
        saved = index.story(key, epoch)
        if saved and saved.get('is_manual'):
            return saved
        if not self.verified_legacy_scope(scope):
            return saved
        legacy_policy = legacy_story_policy(config)
        base = item.get('base_story_key') or key
        with self.lock:
            migration = self.active, self._legacy_revision
        candidates = []
        legacy_scopes = self.legacy_story_scopes(scope)
        probable = (*scope[:3], legacy_policy)
        if not saved and probable not in legacy_scopes:
            legacy_scopes = (*legacy_scopes, probable)
        for old in legacy_scopes:
            old_index = self.index(old)
            for old_key in dict.fromkeys((key, base)):
                identity = translation_id(old, old_key)
                raw = old_index.get(identity, epoch)
                if raw is None and (old[3] != legacy_policy or saved):
                    continue
                # V1 machine files did not always include their story key.
                # The matching database row can supply it and its provenance.
                if raw is None or not raw.get('story_key') or old_key != key:
                    row = lookup(game_id=scope[0], target_lang=scope[1], id=identity)
                    if not row or tuple(row.get('story_scope') or ()) != old:
                        continue
                    if old_key != key and not any(item.get(field) and item[field] == row.get(field)
                                                 for field in ('render_visit', 'render_context', 'pack_context')):
                        continue
                    from core.visible_dialogue import VisibleDialogue
                    raw = VisibleDialogue.render_record(dict(row, who=row['speaker']), row)
                    raw['story_machine_policy'] = row.get('story_machine_policy')
                record = self._legacy_record(raw, old, scope, legacy_policy, key)
                if record and record['source'] == item['source'] and (record.get('is_manual') or saved is None):
                    candidates.append(record)
        if candidates:
            best = max(candidates, key=lambda row: (bool(row.get('is_manual')), int(row['version'])))
            try:
                self.publish(scope, [dict(best, clear_epoch=epoch)], migration=migration)
            except OSError as error:
                journal.exception('translation', 'presentation.legacy_story_migration_failed', error)
            return index.story(key, epoch)
        return saved

    def scope(self, config):
        return (self.active[0], config['target_lang'], self.active[1], translation_policy(config)) if self.active else ()

    def publish(self, scope, rows, *, replace_manual=False, migration=None, valid=None):
        index = self.index(scope)
        with self.lock:
            if (valid is not None and not valid() or migration is not None
                    and (migration[0] is not self.active or migration[1] != self._legacy_revision)):
                return
            scope_file = Path(index.directory) / 'scope.json'
            if not scope_file.is_file():
                atomic_record(scope_file, dict(scope=scope))
            epoch = index.epoch()
            published = []
            for row in rows:
                row = dict(row)
                expected = row.pop('_branch_epoch', None)
                if expected is not None and self.branch_epoch and expected != self.branch_epoch():
                    continue
                if row.get('clear_epoch', epoch) != epoch:
                    continue
                key = row.get('story_key')
                shared = bool(key and row.get('is_manual'))
                path = index.path(key if shared else row['id'], manual=shared)
                previous = read_record(path) if shared else index.get(row['id'], epoch)
                if previous and (int(previous['version']) >= int(row['version'])
                                 or previous.get('is_manual') and not (row.get('is_manual') or replace_manual)):
                    continue
                if replace_manual and key:
                    override = index.manual(key)
                    if override and int(override['version']) > int(row['version']):
                        continue
                    if override and override.get('entry_id') == row.get('entry_id'):
                        self._legacy_revision += 1
                        Path(guest_io_path(index.path(key, manual=True))).unlink(missing_ok=True)
                        self._remove_legacy_file(override)
                atomic_record(path, dict(row, clear_epoch=epoch))
                if key:
                    published.append(key)
            return (epoch, published) if published else None

    def _remove_legacy_file(self, row):
        old, identity = row.get('_legacy_scope'), row.get('_legacy_id')
        if old and identity:
            Path(guest_io_path(self.index(old).path(identity))).unlink(missing_ok=True)

    @staticmethod
    def _ui_records(rows):
        from core.interface_names import interface_usage
        return [
            dict(row, id=digest(['interface',[row['source'],row.get('number_structure',[])]]),
                 entry_id=row['id'], version=row.get('version') or str(time.time_ns()))
            for row in rows if not interface_usage(row) and 'ui_name_ref' not in row
        ]

    def publish_ui(self, scope, rows, *, valid=None):
        self.publish(scope, self._ui_records(rows), valid=valid)

    def sync_ui_projection(self, scope, rows, previous=(), *, clear_epoch=None):
        """Publish a compiled UI view and retire only its superseded records."""
        index = self.index(scope)
        epoch = index.epoch() if clear_epoch is None else list(clear_epoch)
        records = {row['id']:dict(row,clear_epoch=epoch) for row in self._ui_records(rows)}
        self.publish(scope, list(records.values()))
        with self.lock:
            if index.epoch() != epoch:
                return
            for row in self._ui_records(previous):
                saved = index.get(row['id'], epoch)
                if (saved and saved.get('entry_id') == row['entry_id']
                        and int(saved['version']) <= int(row['version'])):
                    replacement = records.get(row['id'])
                    if replacement:
                        if all(saved.get(key) == replacement.get(key) for key in
                               ('entry_id','version','translation','is_manual','style_spans')):
                            continue
                        # Removing a manual winner can expose an older machine
                        # row. Replace only the exact prior index record;
                        # a later manual edit still wins the version check.
                        atomic_record(Path(guest_io_path(index.path(row['id']))), replacement)
                    else:
                        Path(guest_io_path(index.path(row['id']))).unlink(missing_ok=True)

    def discard_ui_echoes(self, scope, rows):
        from renpylens_sdk.names import name_key
        index = self.index(scope)
        with self.lock:
            for row in rows:
                identity = digest(['interface', [row['source'], row.get('number_structure', [])]])
                saved = index.get(identity)
                if saved and not saved.get('is_manual') and (
                        name_key(saved['translation']) == name_key(row['source'])):
                    Path(guest_io_path(index.path(identity))).unlink(missing_ok=True)

    def publish_names(self, scope, labels):
        index = self.index(scope)
        with self.lock:
            if index.names() != labels:
                atomic_record(index.names_path(), dict(scope=scope, labels=labels))

    def invalidate_names(self, games):
        self.remove_translations(games, None, machine=False, manual=False, names=True)

    def refresh_names(self, scope, config, characters, *, profiles=None):
        from core.interface_localization import story_name_labels
        if not self.matches(scope, config):
            return None
        settings = dict(config)
        game = scope[0]
        with self.lock:
            revision = self._name_revisions.get(game, 0)
        try:
            snapshot = characters.snapshot(game) if characters is not None else None
            if profiles is None:
                profiles = characters.render_profiles(game_id=game)
            labels = story_name_labels(settings, profiles)
            if characters is not None and characters.snapshot(game) != snapshot:
                return None
            with self.lock:
                if revision != self._name_revisions.get(game, 0) or not self.matches(scope, config):
                    return None
                index = self.index(scope)
                if index.names() != labels:
                    atomic_record(index.names_path(), dict(scope=scope, labels=labels))
            return labels
        except (OSError, ValueError) as error:
            journal.exception('translation', 'presentation.name_index_write_failed', error)

    def remove(self, scope, identity):
        with self.lock:
            Path(guest_io_path(self.index(scope).path(identity))).unlink(missing_ok=True)

    @staticmethod
    def _reclaim_index(retired):
        try:
            shutil.rmtree(retired)
        except OSError as error:
            journal.emit('translation', 'presentation.index_reclaim_failed', level='WARNING',
                         error_code=type(error).__name__)

    def _detach_index(self, root):
        # Only a full reset owns the shared manual overrides and all name
        # catalogues. Detach under the publisher lock; never queue a live path.
        retired = root.with_name('.retired-' + uuid4().hex)
        try:
            root.rename(retired)
        except FileNotFoundError:
            return True
        except OSError:
            # Windows can deny a rename while a guest holds a file open.
            journal.emit('translation', 'presentation.index_detach_failed', level='WARNING')
            return False
        self._legacy_scope_cache = None
        self._reclaimer.submit(self._reclaim_index, retired)
        return True

    def remove_translations(self, games, language, *, machine, manual, names=False):
        with self.lock:
            if machine or manual:
                self._legacy_revision += 1
            for game in games:
                root = Path(guest_io_path(str(self.directory / 'render' / digest(game)[:32])))
                if names:
                    self._name_revisions[game] = self._name_revisions.get(game, 0) + 1
                detached = machine and manual and names and language is None and self._detach_index(root)
                if machine:
                    marker = self.index((game, language or '', '', '')).epoch_paths[int(bool(language))]
                    atomic_record(marker, dict(generation=uuid4().hex))
                if detached:
                    continue
                if names:
                    for path in root.glob('*/names.json'):
                        path.unlink(missing_ok=True)
                if not (machine or manual):
                    continue
                for scope in root.glob('*/scope.json'):
                    identity = (read_record(str(scope)) or {}).get('scope', ())
                    if len(identity) != 4 or identity[0] != game or (language and identity[1] != language):
                        continue
                    if manual:
                        for entry in Path(guest_io_path(self.index(identity).manual_directory)).glob('*/*.json'):
                            entry.unlink(missing_ok=True)
                    for entry in scope.parent.glob('[0-9a-f][0-9a-f]/*.json'):
                        if not (machine and manual):
                            row = read_record(str(entry))
                            if not row or not (manual if row.get('is_manual') else machine):
                                continue
                        entry.unlink(missing_ok=True)

    @staticmethod
    def _projection_record(path):
        # Recovery must distinguish an absent file from an unreadable one.
        # Propagate sharing violations and malformed data to the outbox owner.
        try:
            return json.loads(Path(guest_io_path(str(path))).read_bytes())
        except FileNotFoundError:
            return None

    def _project_interface_edit(self, game, language, row, config, *, remove):
        from core.interface_names import interface_usage
        if interface_usage(row):
            return
        identity = digest(['interface',[row['source'],row['number_structure']]])
        active = self.scope(config)
        scopes = {active} if active[:2] == (game,language) else set()
        # On recovery there is no live session. Only touch matching persisted
        # namespaces, rechecking the originating row and version in each.
        root = Path(guest_io_path(str(self.directory / 'render' / digest(game)[:32])))
        for marker in root.glob('*/scope.json'):
            scope = tuple((self._projection_record(marker) or {}).get('scope', ()))
            if (len(scope) == 4 and scope[:2] == (game,language)
                    and marker.parent == Path(guest_io_path(self.index(scope).directory))):
                scopes.add(scope)
        for scope in scopes:
            if remove or 'ui_name_ref' in row:
                with self.lock:
                    path = self.index(scope).path(identity)
                    previous = self._projection_record(path)
                    if (previous and previous.get('entry_id') == row['id']
                            and int(previous['version']) <= int(row['version'])):
                        Path(guest_io_path(path)).unlink(missing_ok=True)
            else:
                self.publish_ui(scope,[row])

    def edit(self, game, language, row, config):
        scope = tuple(row.get('story_scope') or ())
        if (scope[:2] == (game,language) and len(scope)==4 and row.get('story_key')):
            from core.visible_dialogue import VisibleDialogue
            record = VisibleDialogue.render_record(dict(row,who=row['speaker']),row)
            keys = self._indexed_edit_keys(scope, row, config)
            self.publish(scope,[dict(record, story_key=key) for key in keys],
                         replace_manual=not row.get('is_manual'))
        elif row.get('entry_type')=='interface' and row.get('number_structure') is not None:
            self._project_interface_edit(game, language, row, config, remove=False)

    def remove_edit(self, game, language, row, config):
        scope = tuple(row.get('story_scope') or ())
        if scope[:2] == (game,language) and len(scope)==4 and row.get('story_key'):
            index = self.index(scope)
            active = self.scope(config)
            keys = self._indexed_edit_keys(scope, row, config)
            with self.lock:
                self._legacy_revision += 1
                for key in keys:
                    path = index.path(key, manual=True)
                    previous = self._projection_record(path)
                    if previous and previous['entry_id']==row['id'] and int(previous['version']) <= int(row['version']):
                        Path(guest_io_path(path)).unlink(missing_ok=True)
                        self._remove_legacy_file(previous)
                machine = index.get(row['id'], read=self._projection_record)
                if machine and int(machine['version']) <= int(row['version']):
                    Path(guest_io_path(index.path(row['id']))).unlink(missing_ok=True)
                if active[:3] == scope[:3] and active != scope:
                    directory = Path(guest_io_path(self.index(active).directory))
                    for path in directory.glob('[0-9a-f][0-9a-f]/*.json'):
                        record = read_record(str(path)) or {}
                        if record.get('entry_id') == row['id'] and int(record['version']) <= int(row['version']):
                            path.unlink(missing_ok=True)
        elif row.get('entry_type')=='interface' and row.get('number_structure') is not None:
            self._project_interface_edit(game, language, row, config, remove=True)

    def _indexed_edit_keys(self, scope, row, config):
        keys = [row['story_key']]
        if scope[3] != translation_policy(config):
            directory = Path(guest_io_path(self.index(scope).manual_directory))
            for path in directory.glob('*/*.json'):
                record = read_record(str(path)) or {}
                if record.get('entry_id') == row['id'] and record.get('story_key'):
                    keys.append(record['story_key'])
        return tuple(dict.fromkeys(keys))
