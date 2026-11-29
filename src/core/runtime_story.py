"""Prepare version and render data independently of the game launch and text database."""
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import re
from threading import Lock
import time
from uuid import uuid4

from core import logging as journal
from renpylens_semantics.guest_cache import guest_io_path
from renpylens_semantics.render_index import RenderIndex, read_record
from renpylens_semantics.story_identity import digest


def files_for_version(directory):
    """List effective loose scripts and archives without reading their payloads."""
    root = Path(directory)
    paths = {}
    for folder, dirs, names in os.walk(root):
        dirs[:] = [name for name in dirs if name.lower() not in {
            'cache', 'saves', 'save', 'tmp', 'temp', '.renpy', '__pycache__', '_renpylens_native',
        } and not name.lower().startswith(('zz_renpylens_', '.renpylens-'))]
        for name in names:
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
        stat = path.stat()
        entries.append([logical, path.relative_to(root).as_posix(), stat.st_size, stat.st_mtime_ns,
                        stat.st_ctime_ns, stat.st_ino])
    return entries


def content_revision(directory, entries, previous=None):
    """Fingerprint archives conservatively. Reuse hashes of unchanged files."""
    old = {tuple(row): checksum for row, checksum in (previous or {}).get('files', ())}
    hashed = []
    for row in entries:
        checksum = old.get(tuple(row))
        if not checksum:
            with open(Path(directory, row[1]), 'rb') as stream:
                checksum = hashlib.file_digest(stream, 'sha256').hexdigest()
        hashed.append([row, checksum])
    if files_for_version(directory) != entries:
        raise ValueError('Game scripts changed during version verification')
    version = 'C_' + digest([[row[0], checksum] for row, checksum in hashed])
    return dict(version=version, files=hashed)


def atomic_record(path, value):
    path = Path(guest_io_path(str(path)))
    path.parent.mkdir(parents=True, exist_ok=True)
    pending = path.with_name('.' + uuid4().hex + '.pending')
    try:
        pending.write_text(json.dumps(value, ensure_ascii=True, separators=(',', ':')), encoding='ascii')
        os.replace(pending, path)
    finally:
        pending.unlink(missing_ok=True)


POLICY_FIELDS = ('translation_engine', 'source_lang', 'batch_prompt', 'keep_original_names',
                 'entity_protocol', 'temperature', 'auto_collect_names', 'history_count')


def translation_policy(config):
    from config import batch_prompt_cache_key
    values = {key: config.get(key) for key in POLICY_FIELDS}
    values['batch_prompt'] = batch_prompt_cache_key(values['batch_prompt'])
    return digest(['story-policy-v1', list(values.values())])


class RuntimeStory:
    def __init__(self, directory):
        self.directory = Path(directory)
        self.active = None
        self.workers = ThreadPoolExecutor(max_workers=1, thread_name_prefix='game-content-version')
        self.lock = Lock()
        self.authorize = lambda: True

    def close(self):
        self.workers.shutdown(wait=False, cancel_futures=True)

    @staticmethod
    def supported(target):
        from engine_adapters import renpy_hook_directory
        from renpylens_sdk.native_guests import DIRECTORY

        root = Path(renpy_hook_directory(target)) / DIRECTORY
        index = read_record(str(root / 'index.json')) or {}
        embedded = index.get('capabilities',{}).get('embedded',{})
        # Windows Ren'Py ships the interpreter DLL next to its executable.
        # Old guest ABI entries stay on the existing startup path.
        library = Path(target.root_dir) / 'lib' / 'py3-windows-x86_64'
        for dll in library.glob('libpython*.dll'):
            version = re.fullmatch(r'libpython(\d+)\.(\d+)\.dll',dll.name)
            if version:
                guest = embedded.get('windows-x64-cp'+''.join(version.groups()),{})
                if guest.get('runtime',{}).get('protocols',{}).get('story_cache') == 1:
                    return True
        return False

    def launch(self, target, config):
        entries = files_for_version(target.content_dir)
        stamp = digest(entries)
        path = self.directory / 'versions' / (digest(target.cache_id) + '.json')
        previous = read_record(str(path))
        # Keep the same namespace throughout this launch, including results
        # published while the full content fingerprint is being prepared.
        version = 'V_' + stamp
        verified = self.directory / 'verified' / (stamp + '.json')
        if previous and previous.get('stamp') == stamp and read_record(str(verified)):
            version = previous['namespace']
        else:
            self.workers.submit(self.verify, target.content_dir, entries, stamp, version, path, verified, previous)
        self.active = target.cache_id, version, verified
        return self.bootstrap(config)

    def verify(self, directory, entries, stamp, namespace, path, verified, previous):
        try:
            result = content_revision(directory, entries, previous)
            atomic_record(verified, dict(content=result['version'], stamp=stamp))
            atomic_record(path, dict(result, stamp=stamp, namespace=namespace))
            journal.emit('game', 'story.content_verified', content=result['version'])
        except (OSError, ValueError) as error:
            journal.exception('game', 'story.content_verification_failed', error)

    def bootstrap(self, config, *, fonts=True):
        from core.interface_localization import presentation_labels
        from fonts.presentation import fallback_fonts
        game, version, verified = self.active
        scope = (game, config['target_lang'], version, translation_policy(config))
        labels = presentation_labels(config, ())
        sample = ''.join(sorted(set(''.join(text for table in labels.values() for text in table.values()))))
        return dict(scope=scope, root=str(self.directory / 'render'),
                    labels=labels, fonts=fallback_fonts(sample, config['font_family']) if fonts else [],
                    embedded=config.get('translation_presentation_modes',{}).get(game)=='embedded',
                    verified=str(verified), graphs=str(self.directory / 'graphs'))

    def matches(self, scope, config):
        return (self.active is not None and len(scope) == 4
                and tuple(scope) == (self.active[0], config['target_lang'], self.active[1], translation_policy(config)))

    def resume(self, target, scope):
        if len(scope)==4 and scope[0]==target.cache_id:
            stamp = digest(files_for_version(target.content_dir))
            if scope[2]=='V_'+stamp:
                self.active = target.cache_id, scope[2], self.directory / 'verified' / (stamp + '.json')

    def index(self, scope):
        return RenderIndex(str(self.directory / 'render'), scope)

    def scope(self, config):
        return (self.active[0], config['target_lang'], self.active[1], translation_policy(config)) if self.active else ()

    def publish(self, scope, rows, *, replace_manual=False):
        index = self.index(scope)
        with self.lock:
            scope_file = Path(index.directory) / 'scope.json'
            if not scope_file.is_file():
                atomic_record(scope_file, dict(scope=scope))
            for row in rows:
                path = index.path(row['id'])
                previous = index.get(row['id'])
                if previous and (int(previous['version']) >= int(row['version'])
                                 or previous.get('is_manual') and not (row.get('is_manual') or replace_manual)):
                    continue
                atomic_record(path, row)

    def publish_ui(self, scope, rows):
        from core.interface_names import interface_usage
        self.publish(scope, [
            dict(row, id=digest(['interface',[row['source'],row.get('number_structure',[])]]),
                 entry_id=row['id'], version=row.get('version') or str(time.time_ns()))
            for row in rows if not interface_usage(row) and 'ui_name_ref' not in row
        ])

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

    def refresh_names(self, scope, config, characters, *, profiles=None):
        from core.interface_localization import ui_name_labels
        if not self.matches(scope, config):
            return None
        settings = dict(config)
        try:
            if profiles is None:
                profiles = characters.render_profiles(game_id=scope[0])
            labels = ui_name_labels(settings, profiles)
            if not self.matches(scope, config):
                return None
            self.publish_names(scope, labels)
            return labels
        except (OSError, ValueError) as error:
            journal.exception('translation', 'presentation.name_index_write_failed', error)

    def remove(self, scope, identity):
        with self.lock:
            Path(guest_io_path(self.index(scope).path(identity))).unlink(missing_ok=True)

    def remove_translations(self, games, language, *, machine, manual):
        if not (machine or manual):
            return
        with self.lock:
            for game in games:
                root = Path(guest_io_path(str(self.directory / 'render' / digest(game)[:32])))
                for scope in root.glob('*/scope.json'):
                    identity = (read_record(str(scope)) or {}).get('scope', ())
                    if len(identity) != 4 or identity[0] != game or (language and identity[1] != language):
                        continue
                    for entry in scope.parent.glob('[0-9a-f][0-9a-f]/*.json'):
                        row = read_record(str(entry))
                        if row and (manual if row.get('is_manual') else machine):
                            entry.unlink(missing_ok=True)

    def edit(self, game, language, row, config):
        scope = tuple(row.get('story_scope') or ())
        if (scope[:2] == (game,language) and len(scope)==4 and row.get('story_key')):
            from core.visible_dialogue import VisibleDialogue
            record = VisibleDialogue.render_record(dict(row,who=row['speaker']),row)
            self.publish(scope,[record])
        elif row.get('entry_type')=='interface' and row.get('number_structure') is not None:
            scope = self.scope(config)
            if scope[:2] == (game,language):
                if 'ui_name_ref' in row:
                    self.remove(scope,digest(['interface',[row['source'],row['number_structure']]]))
                else:
                    self.publish_ui(scope,[row])

    def remove_edit(self, game, language, row, config):
        scope = tuple(row.get('story_scope') or ())
        if scope[:2] == (game,language) and len(scope)==4 and row.get('story_key'):
            self.remove(scope,row['id'])
        elif row.get('entry_type')=='interface' and row.get('number_structure') is not None:
            from core.interface_names import interface_usage
            scope = self.scope(config)
            if scope[:2] == (game,language) and not interface_usage(row):
                self.remove(scope,digest(['interface',[row['source'],row['number_structure']]]))
