"""Independent dialogue records and content/context based translation reuse."""
from __future__ import annotations
from core import logging as journal
from core.published_entries import PublishedEntries
from core.text_context import compact_context_json, expand_context_json
import json
import os
import re
import sqlite3
import threading
import time
import uuid
import weakref
from contextlib import closing, contextmanager
from copy import deepcopy
from typing import Any
from config import CONFIG_DIR, DEFAULT_CONFIG
from characters import CharacterRepository
from renpylens_sdk.translation_quality import validate_translation

DB_PATH = os.path.join(CONFIG_DIR, "translation_cache.db")
ENTRY_TYPE_DIALOGUE = "dialogue"
ENTRY_TYPE_CHOICE = "choice"
TEXT_FIELDS = "game_id,source,translation,entry_type,speaker,is_manual,created_at,updated_at,last_seen_at,seen_count,character_id,target_lang,id,fingerprint,context,metadata,row_version"

def normalize_speaker_name(value: Any) -> str:
    if value is None:
        return ""

    if isinstance(value, (list, tuple, set)):
        parts = []
        seen = set()
        for item in value:
            normalized = normalize_speaker_name(item)
            if normalized and normalized not in seen:
                seen.add(normalized)
                parts.append(normalized)
        if not parts:
            return ""
        if len(parts) == 1:
            return parts[0]
        return " / ".join(parts)

    if not isinstance(value, str):
        return ""

    text = value.strip()
    if not text or text in {"[]", "()", "{}", "None"}:
        return ""

    class_match = re.fullmatch(r"<(?:class|type) ['\"](?:[^'\"]*\.)?([^.'\"]+)['\"]>", text)
    if class_match:
        return ""

    if re.search(r"\bobject at 0x[0-9a-f]+\b", text, re.IGNORECASE):
        return ""
    if re.match(r"^<(?:function|bound method|renpy\.)", text, re.IGNORECASE):
        return ""
    if len(text) > 120:
        return ""

    text = re.sub(r"\s+", " ", text).strip()
    return text


def normalize_text_entry(row):
    item = dict(zip(TEXT_FIELDS.split(','), row))
    item['is_manual'] = bool(item['is_manual'])
    item['speaker'] = normalize_speaker_name(item['speaker'])
    item['context'] = json.loads(expand_context_json(item['context']))
    item.update(json.loads(item.pop('metadata')))
    item['version'] = str(item.pop('row_version'))
    return item


def matches_translation_policy(row, policy):
    return row.get('is_manual') or not policy or row.get('name_policy') in (None, policy)


class TranslationCache:
    _databases = {}
    _databases_lock = threading.Lock()
    _instances = {}
    _deleted_entries = {}
    _write_locks = {}
    _character_reads = {}

    @property
    def _mem_entries(self):
        return self._entries

    @_mem_entries.setter
    def _mem_entries(self, values):
        self._entries = PublishedEntries(values)

    def __init__(self, target_lang=DEFAULT_CONFIG["target_lang"], *, db_path=None, hot_limit=0, connection_factory=None, names_policy=None, _schema_ready=False):
        if not target_lang:
            raise ValueError("A translation session requires a target language")
        self._db_path = db_path or DB_PATH
        self._connection_factory = connection_factory
        self._hot_limit = hot_limit
        self._mem_entries = {}
        with self._databases_lock:
            self._write_lock = self._write_locks.setdefault(os.path.abspath(self._db_path), threading.RLock())
            self._lock, self._game_revisions, self._cache_revisions = self._databases.setdefault(
                os.path.abspath(self._db_path), (threading.RLock(), {}, {}))
            self._siblings = self._instances.setdefault(os.path.abspath(self._db_path), weakref.WeakSet())
            self._siblings.add(self)
            self._deleted = self._deleted_entries.setdefault(os.path.abspath(self._db_path), set())
            context_reads = self._character_reads.setdefault(os.path.abspath(self._db_path), {})
        self._game_id, self._target_lang = "", target_lang
        self._names_scope_revision, self._closed = 0, False
        os.makedirs(CONFIG_DIR, exist_ok=True)
        if not _schema_ready:
            self._init_db()
        self.characters = CharacterRepository(self._connect, lambda: self.target_lang, names_policy=names_policy,
            guard_factory=self._character_guard, initialize=not _schema_ready, context_reads=context_reads)
        # At most one waiting write per occurrence; a stalled durable store
        # cannot turn an automatic observation/acceptance into a synchronous write.
        self._pending_writes = {}
        self._write_ready = threading.Condition()
        self._writing = False
        self._writer_stopping = False
        self._write_error = None
        self._writer = threading.Thread(target=self._write_loop, daemon=True, name="cache-writer")
        self._writer.start()

    def _connect(self):
        return self._connection_factory() if self._connection_factory else sqlite3.connect(self._db_path, timeout=30)

    @contextmanager
    def connection(self):
        with closing(self._connect()) as connection: yield connection

    @contextmanager
    def transaction(self):
        with self._write_lock, self.connection() as connection, connection: yield connection

    @contextmanager
    def locked(self):
        with self._lock: yield

    @property
    def database_path(self): return self._db_path
    def fork(self, target_lang):
        fork=type(self)(target_lang, db_path=self._db_path, connection_factory=self._connection_factory,
                       names_policy=self.characters.names_policy, _schema_ready=True)
        fork.name_policy=getattr(self,'name_policy',None)
        return fork
    def _now(self): return int(time.time())

    def _init_db(self):
        from core import library_schema
        from core.legacy_texts import import_legacy_texts
        with closing(self._connect()) as conn, conn:
            tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
            columns = {row[1] for row in conn.execute("PRAGMA table_info(games)")}
            if 'games' in tables:
                migrations = {
                    'game-library-v1': not {'added_at', 'last_launched_at', 'launch_path', 'cover_version', 'cover_custom'} <= columns,
                    'game-names-v1': 'custom_title' not in columns,
                    'game-removal-v1': 'library_hidden' not in columns,
                    'game-media-v1': not {'game_media', 'game_media_state'} <= tables,
                    'library-performance-v1': not library_schema.ready(conn),
                }
                for name, needed in migrations.items():
                    if needed:
                        self._backup_before_migration(conn, '.before-' + name + '.bak')
            conn.execute("CREATE TABLE IF NOT EXISTS text_entries ("
                "game_id TEXT NOT NULL,source TEXT NOT NULL,translation TEXT NOT NULL DEFAULT '',"
                "entry_type TEXT NOT NULL DEFAULT 'dialogue',speaker TEXT NOT NULL DEFAULT '',"
                "is_manual INTEGER NOT NULL DEFAULT 0,created_at INTEGER NOT NULL DEFAULT 0,"
                "updated_at INTEGER NOT NULL DEFAULT 0,last_seen_at INTEGER NOT NULL DEFAULT 0,"
                "seen_count INTEGER NOT NULL DEFAULT 0,character_id TEXT NOT NULL DEFAULT '',"
                "target_lang TEXT NOT NULL,id TEXT NOT NULL,fingerprint TEXT NOT NULL DEFAULT '',"
                "context TEXT NOT NULL DEFAULT '[]',metadata TEXT NOT NULL DEFAULT '{}',"
                "row_version INTEGER NOT NULL DEFAULT 0,PRIMARY KEY(game_id,id,target_lang))")
            conn.execute("CREATE INDEX IF NOT EXISTS text_entries_recent ON text_entries(game_id,target_lang,last_seen_at DESC)")
            conn.execute("CREATE INDEX IF NOT EXISTS text_entries_source ON text_entries(game_id,target_lang,source)")
            conn.execute("CREATE INDEX IF NOT EXISTS text_entries_reuse ON text_entries(game_id,target_lang,fingerprint)")
            conn.execute("CREATE TABLE IF NOT EXISTS games(game_id TEXT PRIMARY KEY,title TEXT NOT NULL,target TEXT NOT NULL DEFAULT '')")
            previous_columns = columns
            columns = {row[1] for row in conn.execute("PRAGMA table_info(games)")}
            for name, definition in {
                'target':"TEXT NOT NULL DEFAULT ''",'added_at':'INTEGER NOT NULL DEFAULT 0',
                'last_launched_at':'INTEGER NOT NULL DEFAULT 0','launch_path':"TEXT NOT NULL DEFAULT ''",
                'cover_version':"TEXT NOT NULL DEFAULT ''",'cover_custom':'INTEGER NOT NULL DEFAULT 0',
                'custom_title':"TEXT NOT NULL DEFAULT ''",'library_hidden':'INTEGER NOT NULL DEFAULT 0'}.items():
                if name not in columns: conn.execute(f"ALTER TABLE games ADD COLUMN {name} {definition}")
            if previous_columns and 'added_at' not in previous_columns:
                conn.execute('UPDATE games SET added_at=?', (self._now(),))
            conn.execute("CREATE TABLE IF NOT EXISTS game_media(game_id TEXT NOT NULL,id TEXT NOT NULL,data TEXT NOT NULL,PRIMARY KEY(game_id,id))")
            conn.execute("CREATE TABLE IF NOT EXISTS game_media_state(game_id TEXT PRIMARY KEY,data TEXT NOT NULL)")
            library_schema.migrate(conn)
            import_legacy_texts(conn)

    def _backup_before_migration(self, connection, suffix):
        if self._connection_factory:
            connection.call('backup', suffix=suffix)
        elif not os.path.exists(self._db_path + suffix):
            with closing(sqlite3.connect(self._db_path + suffix)) as destination:
                connection.backup(destination)

    def _normalize_entry(self, row):
        item = normalize_text_entry(row)
        item['_revision'] = self._game_revisions.get(item['game_id'], 0)
        item['_cache_revision'] = self._cache_revisions.get((item['game_id'], item['target_lang']), 0)
        item['_write_version'] = int(item['version'])
        return item

    def _clone_entry(self, entry):
        return deepcopy(entry) if entry is not None else None

    @staticmethod
    def _next_entry_version(entry):
        # The Windows clock can return the same value for consecutive writes.
        # A delayed observation must always sort before a newer translation.
        return max(time.time_ns(), entry['_write_version'] + 1)

    def _build_entry(self, source, translation='', entry_type=ENTRY_TYPE_DIALOGUE, speaker='', is_manual=False, now=None, character_id='', **metadata):
        timestamp = self._now() if now is None else now
        return dict(game_id=self.game_id, target_lang=self.target_lang, source=source, translation=translation,
            entry_type=entry_type or ENTRY_TYPE_DIALOGUE, speaker=normalize_speaker_name(speaker),
            character_id=character_id, is_manual=bool(is_manual), created_at=timestamp, updated_at=timestamp,
            last_seen_at=timestamp,seen_count=1,id=metadata.pop('id', '') or uuid.uuid4().hex,
            fingerprint=metadata.pop('fingerprint', ''),context=deepcopy(metadata.pop('context', [])),
            _revision=self._game_revisions.get(self.game_id,0),
            _cache_revision=self._cache_revisions.get((self.game_id,self.target_lang),0),
            _write_version=time.time_ns(), **metadata)

    def _invalidate_other_caches(self, game_id, target_lang, ids, *, render_changed=True):
        for cache in list(self._siblings):
            if cache is not self and cache.game_id == game_id and cache.target_lang == target_lang:
                for identity in ids:
                    revision=cache._mem_entries.revision
                    cache._mem_entries.pop(identity, None)
                    if render_changed and revision==cache._mem_entries.revision:cache._mem_entries.touch(identity)

    def _persist_entries(self, entries, *, raise_errors=False, on_accepted=None):
        try:
            started=time.monotonic()
            # Encode before waiting for the write lock. The revision checks
            # below still decide which of these detached rows may be written.
            prepared = [(entry, compact_context_json(json.dumps(entry.get('context', []), ensure_ascii=False)))
                        for entry in entries]
            # Persist detached rows under a writer-only lock. Never acquire
            # the memory lock here: callers may publish or edit while SQLite
            # waits for a different writer. Destructive operations share this
            # lock and advance their revision before deleting stored rows.
            with self._write_lock, closing(self._connect()) as conn, conn:
                locked=time.monotonic()
                accepted = set()
                for entry, context in prepared:
                    if (entry['game_id'], entry['target_lang'], entry['id']) in self._deleted:
                        continue
                    if (entry.get('_revision',0) != self._game_revisions.get(entry['game_id'],0) or
                        entry.get('_cache_revision',0) != self._cache_revisions.get((entry['game_id'],entry['target_lang']),0)):
                        continue
                    metadata = {k:v for k,v in entry.items() if k not in TEXT_FIELDS.split(',') and not k.startswith('_') and k != 'version'}
                    values = {**entry,'context':context,
                        'metadata':json.dumps(metadata,ensure_ascii=False),'row_version':entry.get('_write_version',time.time_ns())}
                    cursor=conn.execute(f"INSERT INTO text_entries ({TEXT_FIELDS}) VALUES ({','.join('?' for _ in TEXT_FIELDS.split(','))}) "
                        "ON CONFLICT(game_id,id,target_lang) DO UPDATE SET " + ','.join(
                        f"{key}=excluded.{key}" for key in TEXT_FIELDS.split(',') if key not in ('game_id','id','target_lang','created_at')) +
                        " WHERE text_entries.row_version<=excluded.row_version AND (text_entries.is_manual=0 OR excluded.is_manual=1 OR ?)",
                        [values[k] for k in TEXT_FIELDS.split(',')] + [bool(entry.get('_replace_manual'))])
                    if cursor.rowcount:
                        accepted.add(entry['id'])
                if on_accepted and accepted:
                    on_accepted(accepted)
                committing=time.monotonic()
            for entry in entries:
                if entry['id'] in accepted:
                    self._invalidate_other_caches(entry['game_id'],entry['target_lang'],[entry['id']],
                        render_changed=PublishedEntries.renderable(entry))
            finished=time.monotonic()
            if finished-started>=.2:
                journal.emit('storage','storage.persist_delayed',count=len(entries),
                    prepare_ms=round((locked-started)*1000),sql_ms=round((committing-locked)*1000),
                    commit_ms=round((finished-committing)*1000))
        except Exception as error:
            if raise_errors: raise
            journal.exception('storage','storage.write_failed',error)

    def _persist_entry(self, entry): self._persist_entries([entry])
    def _persist_async(self, entry):
        key=(entry['game_id'],entry['target_lang'],entry['id'])
        with self._write_ready:
            previous=self._pending_writes.get(key)
            if previous is None or previous['_write_version']<=entry['_write_version']:
                self._pending_writes[key]=self._clone_entry(entry)
            self._write_ready.notify()

    def _write_loop(self):
        while True:
            with self._write_ready:
                self._write_ready.wait_for(lambda:self._pending_writes or self._writer_stopping)
                if not self._pending_writes:return
                from itertools import islice
                keys=list(islice(self._pending_writes,64))
                entries=[self._pending_writes.pop(key) for key in keys]
                self._writing=True
            try:
                self._persist_entries(entries,raise_errors=True)
            except Exception as error:
                self._write_error = error
                # Preserve the previous per-row failure behavior: a rejected
                # observation must not discard valid siblings in its batch.
                if len(entries) > 1:
                    for entry in entries:
                        try:self._persist_entries([entry],raise_errors=True)
                        except Exception as error:self._write_error = error
            finally:
                with self._write_ready:
                    self._writing=False
                    self._write_ready.notify_all()

    def flush(self):
        with self._write_ready:
            self._write_ready.wait_for(lambda:not self._pending_writes and not self._writing)
        if self._write_error:
            error,self._write_error=self._write_error,None
            raise error
    def close(self):
        with self._lock:
            self._closed = True
            self._names_scope_revision += 1
        if self._writer.is_alive():
            try: self.flush()
            finally:
                with self._write_ready:
                    self._writer_stopping=True
                    self._write_ready.notify()
                self._writer.join(timeout=5)

    def _resolve_entry_key(self, identity):
        identity = str(identity or '')
        if not identity: return None
        if identity in self._mem_entries: return identity
        with closing(self._connect()) as conn:
            row = conn.execute(f"SELECT {TEXT_FIELDS} FROM text_entries WHERE game_id=? AND target_lang=? AND id=?",
                               (self.game_id,self.target_lang,identity)).fetchone()
            if row:
                self._mem_entries[identity] = self._normalize_entry(row)
                return identity
            sources = [identity]
            unwrapped = identity.strip().strip('\"\'“”‘’').strip()
            if unwrapped and unwrapped != identity: sources.append(unwrapped)
            for source in sources:
                rows = conn.execute(f"SELECT {TEXT_FIELDS} FROM text_entries WHERE game_id=? AND target_lang=? AND source=?",
                                    (self.game_id,self.target_lang,source)).fetchall()
                candidates = {row[12]:self._normalize_entry(row) for row in rows}
                candidates.update({k:v for k,v in self._mem_entries.items() if v['source']==source})
                if len(candidates)>1: raise ValueError('Multiple dialogue entries match this source; provide an entry ID')
                if candidates:
                    key,entry = next(iter(candidates.items()))
                    self._mem_entries[key]=entry
                    return key
        return None

    def get_entry(self, text):
        # Exact hot IDs have already been resolved and published. The detached
        # record stays readable while a writer waits for SQLite or fsync.
        entries = self._mem_entries
        row = entries.published.get(str(text or ''))
        scope = (self.game_id, self.target_lang)
        if row is not None and (row['game_id'], row['target_lang']) == scope:
            frozen = self._clone_entry(row)
            if entries is self._mem_entries and scope == (self.game_id, self.target_lang):
                return frozen
        with self._lock:
            key=self._resolve_entry_key(text)
            return self._clone_entry(self._mem_entries.get(key)) if key else None

    def missing_entry_ids(self, identities):
        """Check exact occurrence IDs without copying their complete contexts."""
        with self._lock:
            scope = self._scope_snapshot()
            pending = list(set(identities).difference(self._mem_entries))
        if not pending:
            return []
        found = set()
        with closing(self._connect()) as conn:
            for offset in range(0, len(pending), 500):
                batch = pending[offset:offset+500]
                marks = ','.join('?' for _ in batch)
                rows = conn.execute(f'SELECT id FROM text_entries WHERE game_id=? AND target_lang=? AND id IN ({marks})',
                                    (*scope[:2], *batch)).fetchall()
                found.update(row[0] for row in rows)
        with self._lock:
            if scope != self._scope_snapshot():
                return []
            found.difference_update(identity for identity in pending if (*scope[:2], identity) in self._deleted)
            return sorted(set(pending).difference(found, self._mem_entries))

    def _entry_by_id(self, identity):
        with self._lock:
            if identity in self._mem_entries:
                return self._clone_entry(self._mem_entries[identity])
            with closing(self._connect()) as conn:
                row = conn.execute(f'SELECT {TEXT_FIELDS} FROM text_entries WHERE game_id=? AND target_lang=? AND id=?',
                                   (self.game_id, self.target_lang, identity)).fetchone()
            return self._normalize_entry(row) if row else None
    def get(self,text):
        row=self.get_entry(text)
        return (row['translation'].strip() or None) if row and self.translation_matches_policy(row) else None
    def get_many(self, ids):
        """Read exact history IDs with a single cold lookup per batch."""
        ids=list(dict.fromkeys(ids))
        scope=self._scope_snapshot()
        published=self._mem_entries.published
        missing=[identity for identity in ids if identity not in published]
        cold={}
        if missing:
            with closing(self._connect()) as conn:
                for offset in range(0,len(missing),500):
                    batch=missing[offset:offset+500]
                    marks=','.join('?' for _ in batch)
                    rows=conn.execute(f'SELECT {TEXT_FIELDS} FROM text_entries '
                        f'WHERE game_id=? AND target_lang=? AND id IN ({marks}) AND translation<>\'\'',
                        (*scope[:2],*batch)).fetchall()
                    cold.update((row['id'],row) for row in map(self._normalize_entry,rows))
        values={}
        published=self._mem_entries.published
        for identity in ids:
            row=published.get(identity) or cold.get(identity)
            if (row and (row['game_id'],row['target_lang'])==scope[:2]
                    and (*scope[:2],identity) not in self._deleted
                    and self.translation_matches_policy(row)):
                values[identity]=row['translation'].strip() or None
            else:
                values[identity]=None
        return values if scope==self._scope_snapshot() else {}
    def translation_matches_policy(self,row):
        return matches_translation_policy(row, getattr(self,'name_policy',None))
    def entry_version(self,text):
        row=self.get_entry(text)
        return str(row.get('version',row['_write_version'])) if row else None
    def has_translation_or_manual(self,text):
        row=self.get_entry(text)
        return bool(row and self.translation_matches_policy(row) and (row['translation'].strip() or row['is_manual']))
    def has_manual_translation(self,text):
        row=self.get_entry(text)
        return bool(row and row['is_manual'])
    def is_empty(self): return not self._mem_entries

    @staticmethod
    def _observation_changed(entry,source,speaker,character_id,values):
        return (entry['source'],entry['speaker'],entry['character_id'],
                entry.get('token_values',{}),entry.get('display_text',entry['source'])) != (
                source,normalize_speaker_name(speaker),character_id,
                values.get('token_values',entry.get('token_values',{})),values.get('display_text',source))

    def mark_seen(self,text,entry_type=ENTRY_TYPE_DIALOGUE,speaker='',character_id='',*,id='',fingerprint='',context=(),metadata=None,
                  _loaded=False,_reuse=None):
        source=str(text or '').strip()
        if not source or not self.game_id:return
        with self._lock:
            if id and (self.game_id, self.target_lang, id) in self._deleted:
                return
            current=(self._clone_entry(self._mem_entries[id]) if id in self._mem_entries else None) if _loaded else (
                self._entry_by_id(id) if id else self.get_entry(source))
            entry=current or self._build_entry(source,entry_type=entry_type,speaker=speaker,character_id=character_id,
                id=id,fingerprint=fingerprint,context=context,**(metadata or {}))
            if current:
                entry.update(last_seen_at=self._now(),seen_count=current['seen_count']+1)
                values = metadata or {}
                if (values.get('_observation_version',0) and
                        values['_observation_version']<current.get('_observation_version',0)):
                    self._mem_entries[entry['id']]=entry
                    self._persist_async(entry)
                    return self._clone_entry(entry)
                if 'typography' in values:
                    entry['typography'] = deepcopy(values['typography'])
                for key in ('render_visit','render_graph','render_context','pack_context'):
                    if key in values:entry[key]=values[key]
                observed_speaker = normalize_speaker_name(speaker)
                observed_character = character_id
                changed = self._observation_changed(current,source,speaker,character_id,values)
                if changed:
                    entry.pop('style_spans',None)
                    entry.pop('speaker_translation',None)
                    entry.update(source=source,speaker=observed_speaker,character_id=observed_character,
                                 entry_type=entry_type,context=deepcopy(context),fingerprint=fingerprint,
                                 _write_version=self._next_entry_version(entry),**values)
                    if id:
                        entry.update(translation='',is_manual=False,_replace_manual=True)
            if (fingerprint and entry.get('fingerprint') == fingerprint
                    and not entry['translation'] and not entry['is_manual']):
                if _reuse is None:
                    with closing(self._connect()) as conn:
                        reuse=conn.execute(f"SELECT {TEXT_FIELDS} FROM text_entries WHERE game_id=? AND target_lang=? AND fingerprint=? AND translation<>'' "
                            "ORDER BY is_manual DESC,updated_at DESC,row_version DESC",(self.game_id,self.target_lang,fingerprint)).fetchall()
                    candidates = {row[12]:self._normalize_entry(row) for row in reuse}
                else:
                    candidates = {row['id']:row for row in _reuse.get(fingerprint,())}
                candidates.update(self._mem_entries.matching_fingerprint(fingerprint))
                candidates = [row for row in candidates.values() if validate_translation(source,row['translation']).valid]
                if candidates:
                    value=max(candidates,key=lambda r:(r['is_manual'],r.get('_write_version',0)))
                    entry.update(translation=value['translation'],is_manual=value['is_manual'],reused_from=value['id'],
                                 updated_at=self._now(),_write_version=self._next_entry_version(entry))
                    if value.get('speaker_translation') and self.translation_matches_policy(value):
                        entry['speaker_translation'] = value['speaker_translation']
                    if value.get('typography')==entry.get('typography'):
                        entry['style_spans'] = deepcopy(value.get('style_spans',[]))
            if (metadata or {}).get('_observation_version'):
                entry['_observation_version']=metadata['_observation_version']
            entry['version']=str(entry['_write_version'])
            self._mem_entries[entry['id']]=entry
            self._persist_async(entry)
            return self._clone_entry(entry)

    def save_manual_translation(self,text,translation,entry_type=ENTRY_TYPE_DIALOGUE,speaker='',character_id=''):
        with self._lock:
            entry=self.get_entry(text)
            if entry is None:
                entry=self._build_entry(str(text).strip(),entry_type=entry_type,speaker=speaker,character_id=character_id)
            entry.update(translation=str(translation or '').strip(),is_manual=True,
                updated_at=self._now(),_write_version=self._next_entry_version(entry),_replace_manual=True)
            entry.pop('style_spans',None)
            entry['version']=str(entry['_write_version'])
            self._mem_entries[entry['id']]=entry
            self._persist_entries([entry],raise_errors=True)
            return self._clone_entry(entry)

    def set_game(self,game_exe,game_id=None,migrate_legacy=False,game_title='',game_target=None,launch_path='',register=True,preload=True):
        game_id=str(game_id or (os.path.basename(game_exe) if game_exe else ''))
        with self._lock:
            self._names_scope_revision += 1
            self._game_id=game_id
            self._mem_entries.clear()
            if register and game_id and game_exe:self.register_game(game_exe,game_id,game_title,game_target,launch_path)
            if preload:
                with closing(self._connect()) as conn:
                    rows=conn.execute(f"SELECT {TEXT_FIELDS} FROM text_entries WHERE game_id=? AND target_lang=? ORDER BY last_seen_at DESC LIMIT ?",
                        (game_id,self.target_lang,self._hot_limit or -1)).fetchall()
                self._mem_entries.update({row[12]:self._normalize_entry(row) for row in rows})
    @property
    def game_id(self):return self._game_id
    @property
    def target_lang(self):return self._target_lang
    def set_target_language(self,target_lang):
        if not target_lang:
            raise ValueError("A translation session requires a target language")
        self.flush()
        self._target_lang=target_lang
        self.set_game('',game_id=self.game_id,register=False)

    def register_game(self, game_exe: str, game_id: str, game_title: str = "",
                      game_target: dict | None = None, launch_path: str = ""):
        """Register a launch target without changing the active translation scope."""
        title = game_title or os.path.splitext(os.path.basename(game_exe))[0]
        with self._lock, closing(self._connect()) as conn, conn:
            conn.execute(
                "INSERT INTO games (game_id,title,target,added_at,launch_path) VALUES (?,?,?,?,?) "
                "ON CONFLICT(game_id) DO UPDATE SET title=excluded.title, "
                "target=CASE WHEN excluded.target<>'' THEN excluded.target ELSE games.target END, "
                "launch_path=CASE WHEN excluded.launch_path<>'' THEN excluded.launch_path ELSE games.launch_path END, "
                "added_at=CASE WHEN games.added_at=0 THEN excluded.added_at ELSE games.added_at END, "
                "library_hidden=0",
                (game_id, title, json.dumps(game_target) if game_target else "", self._now(), launch_path),
            )

    def list_saved_games(self, with_targets: bool = False) -> list[dict[str, Any]]:
        """List games represented in any local game, translation, or character data."""
        conn = self._connect()
        try:
            rows = conn.execute(
                "WITH saved_games AS ("
                "SELECT game_id FROM games WHERE library_hidden=0 UNION SELECT game_id FROM text_entries "
                "UNION SELECT game_id FROM characters) "
                "SELECT saved_games.game_id, COALESCE(NULLIF(games.custom_title,''),games.title,saved_games.game_id) AS title, "
                "COALESCE(games.target, '') "
                "FROM saved_games LEFT JOIN games ON games.game_id = saved_games.game_id "
                "WHERE saved_games.game_id <> '' "
                "ORDER BY title COLLATE NOCASE, saved_games.game_id"
            ).fetchall()
            return [
                {"game_id": game_id, "title": title,
                 **({"has_target": bool(target),
                     "capabilities": json.loads(target).get("capabilities") if target else None}
                    if with_targets else {})}
                for game_id, title, target in rows
            ]
        finally:
            conn.close()

    def get_game_target(self, game_id: str) -> dict | None:
        with closing(self._connect()) as conn:
            row = conn.execute("SELECT target,custom_title FROM games WHERE game_id=?", (game_id,)).fetchone()
        if not row or not row[0]:
            return None
        target = json.loads(row[0])
        if row[1]:
            target["title"] = row[1]
        return target

    def get_game_title(self, game_id: str) -> str:
        with closing(self._connect()) as conn:
            row = conn.execute("SELECT COALESCE(NULLIF(custom_title,''),title) FROM games WHERE game_id=?",
                               (game_id,)).fetchone()
        return row[0] if row else game_id or "Unknown Game"

    def translation_context(self, game_id: str, items: list) -> list[dict]:
        started = time.perf_counter()
        screen_text = False
        if any("screen_text" not in item for item in items):
            # Older entries rely on the saved target for the screen-text capability.
            target = self.get_game_target(game_id) or {}
            screen_text = target.get("capabilities", {}).get("screen_text", target.get("engine") == "flash_avm1")
        classified = time.perf_counter()
        context = self.characters.context(game_id, items)
        for character, item in zip(context, items):
            character["screen_text"] = bool(item.get("screen_text", screen_text))
        elapsed = time.perf_counter() - started
        if elapsed >= .05:
            journal.emit('translation', 'translation.context_read_delayed', count=len(items),
                         target_lookup_ms=round((classified-started)*1000),
                         profile_context_ms=round((time.perf_counter()-classified)*1000))
        return context

    def game_revision(self, game_id: str) -> int:
        with self._lock:
            return self._game_revisions.get(game_id, 0)

    def _character_guard(self, *, outer=None, game_id=None, revision=None):
        from contextlib import nullcontext
        with self._lock:
            scope = self._names_scope_revision
        @contextmanager
        def guard():
            with (outer() if outer else nullcontext(True)) as active, self._lock:
                yield (active and not self._closed and scope == self._names_scope_revision and
                    (game_id is None or revision == self._game_revisions.get(game_id, 0)))
        return guard

    def import_character_profiles(self, game_id: str, profiles: list, revision: int, *, guard=None):
        return self.characters.import_static(game_id, profiles,
            guard=self._character_guard(outer=guard, game_id=game_id, revision=revision))

    def delete_game(self,game_id,**options):self.delete_games([game_id],**options)
    def delete_games(self,game_ids,*,delete_translations=True,delete_manual=True,delete_characters=True,remove_from_library=True):
        self.flush()
        with self._lock, self._write_lock:
            selected = self.game_id
            with closing(self._connect()) as conn,conn:
                for game_id in game_ids:
                    if delete_translations or delete_manual:
                        suffix='' if delete_translations and delete_manual else ' AND is_manual=?'
                        conn.execute('DELETE FROM text_entries WHERE game_id=?'+suffix,
                            (game_id,) if not suffix else (game_id,int(delete_manual)))
                    if delete_characters:
                        self.characters._clear(conn, game_id, include_manual=delete_manual)
                    if remove_from_library:
                        if delete_translations and delete_manual and delete_characters:
                            conn.execute('DELETE FROM games WHERE game_id=?',(game_id,))
                        else:conn.execute('UPDATE games SET library_hidden=1 WHERE game_id=?',(game_id,))
            # Invalidate queued writes and every reader only after commit, while
            # the shared database lock still prevents an old write from landing.
            for game_id in game_ids:
                self.forget_game(game_id)
            if not remove_from_library:
                self._game_id = selected
    def forget_game(self,game_id):
        self.characters.invalidate_context(game_id)
        self._game_revisions[game_id]=self._game_revisions.get(game_id,0)+1
        for cache in list(self._siblings):
            if cache.game_id == game_id:
                cache._mem_entries.clear()
        if self.game_id==game_id:self._game_id=''
    def snapshot_entries(self,game_id,target_lang):
        if (game_id,target_lang)!=(self.game_id,self.target_lang):raise ValueError('The text scope has changed')
        self.flush()
        with closing(self._connect()) as conn:
            return [self._normalize_entry(r) for r in conn.execute(f'SELECT {TEXT_FIELDS} FROM text_entries WHERE game_id=? AND target_lang=?',(game_id,target_lang))]
    def _scope_snapshot(self):
        game,language=self.game_id,self.target_lang
        return game,language,self._game_revisions.get(game,0),self._cache_revisions.get((game,language),0)
    def scope_token(self):
        with self._lock:return self._scope_snapshot()
    def list_recent_entries(self,limit=100):
        return sorted(self.snapshot_entries(self.game_id,self.target_lang),key=lambda r:(r['last_seen_at'],r['updated_at']),reverse=True)[:limit]
    def clear(self,*,include_manual=False,include_names=False):
        with self._lock, self._write_lock,closing(self._connect()) as conn,conn:
            conn.execute('DELETE FROM text_entries WHERE game_id=? AND target_lang=?'+('' if include_manual else ' AND is_manual=0'),(self.game_id,self.target_lang))
            if include_names:
                self.characters._clear(conn, self.game_id, include_manual=include_manual)
            scope=(self.game_id,self.target_lang)
            self._cache_revisions[scope]=self._cache_revisions.get(scope,0)+1
            self._mem_entries={k:v for k,v in self._mem_entries.items() if not include_manual and v['is_manual']}
            for entry in self._mem_entries.values():entry['_cache_revision']=self._cache_revisions[scope]
        if include_names:
            self.characters.invalidate_context(scope[0])
