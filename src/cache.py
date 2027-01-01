"""Independent dialogue records and content/context based translation reuse."""
from __future__ import annotations
from renpylens_semantics.runtime_compat import normalize_speaker_name
from core import logging as journal
from core.published_entries import PublishedEntries
from core.sqlite_journal import SQLiteJournal
from core.render_pack_source import initialize as initialize_scope_revisions, scope_revision, delete_texts
from core.text_context import compact_context_json, expand_context_json
import json
import os
import re
import sqlite3
import sys
import threading
import time
import uuid
import weakref
from collections import OrderedDict
from contextlib import ExitStack, closing, contextmanager
from contextvars import copy_context
from copy import deepcopy
from dataclasses import dataclass
from itertools import islice
from typing import Any
from config import CONFIG_DIR, DEFAULT_CONFIG
from characters import CharacterRepository
from renpylens_sdk.contracts import ServiceError
from core.dialogue_identity import reconciled_context
from renpylens_sdk.translation_quality import has_merged_batch_records, translation_structure_issue, validate_translation
from renpylens_sdk.typography import checked_spans, slice_typography
from translation_stream import leading_separator_width

DB_PATH = os.path.join(CONFIG_DIR, "translation_cache.db")
# Keep scattered table, overflow and index pages resident until the single commit.
CLEANUP_CACHE_KIB = 32768
ENTRY_TYPE_DIALOGUE = "dialogue"
ENTRY_TYPE_CHOICE = "choice"
TEXT_FIELDS = "game_id,source,translation,entry_type,speaker,is_manual,created_at,updated_at,last_seen_at,seen_count,character_id,target_lang,id,fingerprint,context,metadata,row_version"
_TEXT_COLUMNS = TEXT_FIELDS.split(',')
_TEXT_INSERT = f"INSERT INTO text_entries ({TEXT_FIELDS}) VALUES ({','.join('?' for _ in _TEXT_COLUMNS)}) "
_OBSERVE_INSERT = _TEXT_INSERT + "ON CONFLICT(game_id,id,target_lang) DO NOTHING"
_TEXT_UPSERT = (
    _TEXT_INSERT +
    "ON CONFLICT(game_id,id,target_lang) DO UPDATE SET " + ','.join(
        f"{column}=excluded.{column}" for column in _TEXT_COLUMNS if column not in
        ('game_id', 'id', 'target_lang', 'created_at', 'last_seen_at', 'seen_count')) +
    ",last_seen_at=max(text_entries.last_seen_at,excluded.last_seen_at),"
    "seen_count=text_entries.seen_count+? "
    "WHERE text_entries.row_version<=excluded.row_version "
    "AND (text_entries.is_manual=0 OR excluded.is_manual=1 OR ?)"
)
_VISIT_UPDATE = """UPDATE text_entries SET last_seen_at=max(last_seen_at,?),seen_count=seen_count+?
                   WHERE game_id=? AND target_lang=? AND id=?"""
_RENDER_OBSERVATIONS = ('typography', 'render_visit', 'render_graph', 'render_context', 'pack_context')


def _write_key(row):
    return row['game_id'], row['target_lang'], row['id']


def _translation_input(row):
    return (row['source'], row['speaker'], row['character_id'], row['entry_type'],
            row.get('token_values') or {}, row.get('display_text') or row['source'],
            row.get('story_key') or '', bool(row.get('screen_text')))


def _same_observed_input(current, incoming, *, patch=None):
    if _translation_input(current) != _translation_input(incoming):
        return False
    if (current.get('fingerprint') and current['fingerprint'] == incoming.get('fingerprint')
            or not current.get('context') or not incoming.get('context')):
        return True
    context = reconciled_context(current['context'], incoming['context'])
    if context is None:
        return False
    if patch is not None and context is not current['context']:
        # Retain the newly known ID so a later explicit change cannot be
        # mistaken for a second completion. Keep the translation version.
        patch.update(context=context, fingerprint=incoming.get('fingerprint', ''))
    return True


def _merge_observation(current, observation):
    patch = observation.get('_render_observation')
    if patch and _same_observed_input(current, observation):
        if any((current.get(key) or None) != (value or None) for key, value in patch.items()):
            return {**current, **patch}
    return current


def _merge_queued_write(current, incoming):
    if incoming.get('_seen_only'):
        row = current
    elif current.get('_seen_only'):
        row = incoming
    elif incoming.get('_observation'):
        row = _merge_observation(current, incoming)
        if row is not current:
            row['_render_observation'] = {**current.get('_render_observation', {}),
                                          **incoming['_render_observation']}
    elif (incoming['_write_version'] < current['_write_version']
          or current['is_manual'] and not (incoming['is_manual'] or incoming.get('_replace_manual'))):
        row = current
    else:
        row = incoming
        if current.get('_render_observation') and _same_observed_input(current, incoming):
            render = {**current['_render_observation'], **incoming.get('_render_observation', {})}
            row = {**incoming, **render, '_render_observation': render}
    return {**row, 'last_seen_at': max(current['last_seen_at'], incoming['last_seen_at']),
            '_seen_delta': current.get('_seen_delta', 0) + incoming.get('_seen_delta', 0)}


def _sqlite_write_locked(error):
    return (((getattr(error, 'sqlite_errorcode', 0) or 0) & 0xff) in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED)
            or isinstance(error, (sqlite3.OperationalError, ServiceError)) and
            str(error).lower() in ('database is locked', 'database table is locked', 'database schema is locked'))


def _estimated_bytes(value):
    # The estimate covers detached contexts and metadata as well as text.
    pending, seen, size = [value], set(), 0
    while pending:
        item = pending.pop()
        if id(item) in seen:
            continue
        seen.add(id(item))
        size += sys.getsizeof(item)
        if isinstance(item, dict):
            pending.extend(item.keys())
            pending.extend(item.values())
        elif isinstance(item, (list, tuple, set)):
            pending.extend(item)
    return size


class _InvalidTextRow(ValueError):
    pass


@dataclass(frozen=True)
class _QueuedWrite:
    owner: TranslationCache
    row: dict
    size: int
    since: float
    sequence: int


class _LibraryWriter:
    MAX_ROWS = 4096
    MAX_BYTES = 32 * 1024 * 1024
    SERVICE_BATCH_ROWS = 64
    LOCAL_BATCH_ROWS = 1024
    BATCH_BYTES = 2 * 1024 * 1024
    DRAIN_TIMEOUT = 5

    def __init__(self):
        self.ready = threading.Condition()
        self.waiting, self.inflight = OrderedDict(), OrderedDict()
        self.thread = None
        self.bytes = 0
        self.retry_error = None
        self.retry_requested = False
        self.rejections = weakref.WeakKeyDictionary()
        self.render_generations = {}
        self.closing_contexts = {}
        self.journal = None
        self.journal_users = 0
        self.id, self.sequence = uuid.uuid4().hex, 0

    def enqueue(self, owner, row):
        key = _write_key(row)
        deadline = time.monotonic() + 1
        with self.ready:
            while True:
                if owner._closed:
                    raise ServiceError('STORAGE_CLOSED', 'The text repository is closed')
                previous = self.waiting.get(key)
                merged = row
                if previous and all(row.get(field, 0) == previous.row.get(field, 0)
                                    for field in ('_revision', '_cache_revision')):
                    merged = _merge_queued_write(previous.row, row)
                size = _estimated_bytes(merged)
                if size > self.MAX_BYTES:
                    raise ServiceError('STORAGE_BACKPRESSURE', 'The text entry exceeds the write queue byte limit')
                added = size - (previous.size if previous else 0)
                count = len(self.waiting) + len(self.inflight)
                if (previous or count < self.MAX_ROWS) and self.bytes + added <= self.MAX_BYTES:
                    if previous is None:
                        self.sequence += 1
                    self.waiting[key] = _QueuedWrite(owner, deepcopy(merged), size,
                        previous.since if previous else time.perf_counter(),
                        previous.sequence if previous else self.sequence)
                    self.bytes += added
                    if not row.get('_seen_only'):
                        scope = key[:2]
                        self.render_generations[scope] = self.render_generations.get(scope, 0) + 1
                    if self.thread is None:
                        self.thread = threading.Thread(target=self._run, daemon=True, name='cache-writer')
                        self.thread.start()
                    self.ready.notify_all()
                    return
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    raise ServiceError('STORAGE_BACKPRESSURE', 'The library write queue is full')
                self.ready.wait(remaining)

    def snapshot(self):
        with self.ready:
            oldest = min((next(iter(queue.values())).since for queue in (self.waiting, self.inflight) if queue),
                         default=None)
            result = {'pending_count': len(self.waiting) + len(self.inflight),
                      'oldest_pending_ms': round((time.perf_counter() - oldest) * 1000) if oldest else 0}
            if oldest is not None:
                result['pending_bytes'] = self.bytes
            return result

    def has_render_writes(self, scope):
        # Called while ready is held.
        return (any(key[:2] == scope and not job.row.get('_seen_only')
                    for queue in (self.waiting, self.inflight) for key, job in queue.items())
                or any(key[:2] == scope and not seen_only for key, seen_only, _ in self.rejections.values()))

    def pending_row(self, key):
        with self.ready:
            jobs = [queue[key].row for queue in (self.inflight, self.waiting) if key in queue
                    and not queue[key].row.get('_seen_only')]
            if len(jobs) == 2:
                return _merge_queued_write(*jobs)
            return jobs[0] if jobs else None

    def wait_for_local_rows(self, owner, scope):
        """Give local publication a short chance to reach the committed snapshot."""
        deadline = time.monotonic() + .05
        with self.ready:
            while not self.retry_error:
                head = next(iter(self.inflight or self.waiting), ())
                remaining = deadline - time.monotonic()
                if remaining <= 0 or head[:2] != scope or not any(
                    key[:2] == scope and job.owner is owner and not job.row.get('_seen_only')
                    for queue in (self.inflight, self.waiting) for key, job in queue.items()
                ):
                    return
                self.ready.wait(remaining)

    def drain_owner(self, owner):
        # Plugin shutdown grants storage access to its cleanup context after
        # cancelling the ordinary caller generation. Finish with that context.
        with self.ready:
            self.closing_contexts[owner] = copy_context()
            self.ready.notify_all()
        try:
            self.flush(owner=owner, wait_for_recovery=True)
        finally:
            with self.ready:
                self.closing_contexts.pop(owner, None)

    def flush(self, *, owner=None, scope=None, identity=None, visits=True, wait_for_recovery=False):
        def matches(key, job_owner, seen_only):
            return ((owner is None or job_owner is owner) and (scope is None or key[:len(scope)] == scope)
                    and (identity is None or key[2] == identity) and (visits or not seen_only))

        deadline = time.monotonic() + self.DRAIN_TIMEOUT if wait_for_recovery else None
        expedited = False
        with self.ready:
            while any(matches(key, job.owner, job.row.get('_seen_only')) for queue in (self.inflight, self.waiting)
                      for key, job in queue.items()):
                now = time.monotonic()
                if self.retry_error:
                    locked = _sqlite_write_locked(self.retry_error)
                    if not (locked or wait_for_recovery) or deadline is not None and now >= deadline:
                        raise self.retry_error
                    if deadline is None:
                        deadline = now + self.DRAIN_TIMEOUT
                    # Wake the first scheduled retry promptly. Later failures
                    # keep their regular backoff for the rest of this flush.
                    if locked and not expedited:
                        expedited = self.retry_requested = True
                        self.ready.notify_all()
                if deadline is not None and now >= deadline:
                    raise TimeoutError('Timed out flushing pending text entries')
                self.ready.wait(None if deadline is None else deadline - now)
            for rejected_owner, (key, seen_only, error) in list(self.rejections.items()):
                if matches(key, rejected_owner, seen_only):
                    del self.rejections[rejected_owner]
                    raise error

    def _complete(self, keys):
        with self.ready:
            for key in keys:
                self.bytes -= self.inflight.pop(key).size
            self.ready.notify_all()

    def _persist(self, batch, retry):
        owner = batch[0][1].owner
        try:
            owner._persist_entries([job.row for _, job in batch], raise_errors=True,
                                   receipt=(self.id, batch[-1][1].sequence), retry=retry)
        except Exception as error:
            if not (isinstance(error, (sqlite3.IntegrityError, sqlite3.DataError, UnicodeError,
                                       OverflowError, _InvalidTextRow))
                    or getattr(error, 'code', None) == 'STORAGE_ROW_INVALID'):
                raise
            if len(batch) > 1:
                middle = len(batch) // 2
                self._persist(batch[:middle], retry)
                self._persist(batch[middle:], retry)
                return
            key, job = batch[0]
            journal.exception('storage', 'storage.row_rejected', error)
            with self.ready:
                self.rejections[owner] = (key, job.row.get('_seen_only'), error.with_traceback(None))
        self._complete(key for key, _ in batch)

    def _run(self):
        delay = .05
        while True:
            with self.ready:
                if not self.ready.wait_for(lambda: self.inflight or self.waiting, timeout=2):
                    self.thread = None
                    return
                if not self.inflight:
                    owner = next(iter(self.waiting.values())).owner
                    # Local statements share a cheap in-process transaction.
                    # Amortize the durable sync across a burst, without waiting
                    # for more rows or extending a series of service calls.
                    limit = self.SERVICE_BATCH_ROWS if owner._connection_factory else self.LOCAL_BATCH_ROWS
                    size = 0
                    for key in list(islice(self.waiting, limit)):
                        job = self.waiting[key]
                        if job.owner is not owner or (self.inflight and size + job.size > self.BATCH_BYTES):
                            break
                        size += job.size
                        self.inflight[key] = self.waiting.pop(key)
                batch = list(self.inflight.items())
                context = self.closing_contexts.get(batch[0][1].owner)
            try:
                if context is None:
                    self._persist(batch, retry=delay != .05)
                else:
                    context.run(self._persist, batch, retry=delay != .05)
            except Exception as error:
                if delay == .05:
                    journal.exception('storage', 'storage.writer_retry', error)
                with self.ready:
                    self.retry_error = error.with_traceback(None)
                    self.ready.notify_all()
                    self.ready.wait_for(lambda: self.retry_requested, timeout=delay)
                    self.retry_requested = False
                delay = min(2, delay * 2)
            else:
                with self.ready:
                    self.retry_error = None
                    self.ready.notify_all()
                delay = .05

def normalize_text_entry(row):
    item = dict(zip(TEXT_FIELDS.split(','), row))
    item['is_manual'] = bool(item['is_manual'])
    item['speaker'] = normalize_speaker_name(item['speaker'])
    raw_context = item['context']
    if isinstance(raw_context, (bytes, bytearray)):
        raw_context = raw_context.decode('utf-8')
    item['context'] = (raw_context if isinstance(raw_context, (dict, list))
                       else json.loads(expand_context_json(raw_context)))
    raw_metadata = item.pop('metadata')
    item.update(raw_metadata if isinstance(raw_metadata, dict)
                else json.loads(raw_metadata))
    item['version'] = str(item.pop('row_version'))
    if (not item['is_manual'] and item['translation']
            and (has_merged_batch_records(item['source'], item['translation'])
                 or translation_structure_issue(item['source'], item['translation']))):
        item['translation'] = ''
        item.pop('speaker_translation', None)
        item.pop('style_spans', None)
    if (item['entry_type'] == ENTRY_TYPE_DIALOGUE and not item['is_manual']
            and not item.get('screen_text') and item.get('story_slot') != 'speaker'):
        if not item['speaker'] and str(item.get('speaker_translation', '')).isdecimal():
            item.pop('speaker_translation')
        value = item['translation']
        if trim := leading_separator_width(item['source'], value):
            if 'style_spans' in item:
                spans = checked_spans(value, item['style_spans'])
                item['style_spans'] = slice_typography({'spans':spans}, trim, len(value))['spans']
            item['translation'] = value[trim:]
    return item


def matches_translation_policy(row, policy):
    return row.get('is_manual') or not policy or row.get('name_policy') in (None, policy)


class TranslationCache:
    _databases = {}
    _databases_lock = threading.Lock()
    _instances = {}
    _deleted_entries = {}
    _library_epochs = {}
    _deletion_versions = {}
    _write_locks = {}
    _character_reads = {}
    _writers = weakref.WeakValueDictionary()

    @property
    def _mem_entries(self):
        return self._entries

    @_mem_entries.setter
    def _mem_entries(self, values):
        self._entries = PublishedEntries(values)

    def __init__(self, target_lang=DEFAULT_CONFIG["target_lang"], *, db_path=None, hot_limit=0, connection_factory=None, names_policy=None, _schema_ready=False):
        if not target_lang:
            raise ValueError("A translation session requires a target language")
        self._db_path = os.fspath(db_path or DB_PATH)
        self._connection_factory = connection_factory
        self._local_journal = None
        self._point_reader = None
        self._point_lock = threading.Lock()
        self._hot_limit = hot_limit
        self._mem_entries = {}
        path_key = os.path.normcase(os.path.realpath(self._db_path))
        with self._databases_lock:
            self._write_lock = self._write_locks.setdefault(path_key, threading.RLock())
            self._lock, self._game_revisions, self._cache_revisions, self._game_locks = self._databases.setdefault(
                path_key, (threading.RLock(), {}, {}, {}))
            self._siblings = self._instances.setdefault(path_key, weakref.WeakSet())
            self._siblings.add(self)
            self._deleted = self._deleted_entries.setdefault(path_key, {})
            self._deleted_versions = self._deletion_versions.setdefault(path_key, {})
            self._library_revisions = self._library_epochs.setdefault(path_key, {})
            context_reads = self._character_reads.setdefault(path_key, {})
            writer = self._writers.get(path_key)
            if writer is None:
                writer = self._writers[path_key] = _LibraryWriter()
            self._library_writer = writer
        self._game_id, self._target_lang = "", target_lang
        self._names_scope_revision, self._closed = 0, False
        os.makedirs(CONFIG_DIR, exist_ok=True)
        self.enable_concurrent_reads()
        try:
            if not _schema_ready:
                self._init_db()
            self.characters = CharacterRepository(self._connect, lambda: self.target_lang, names_policy=names_policy,
                guard_factory=self._character_guard, initialize=not _schema_ready, context_reads=context_reads,
                write_guard=self._write_lock)
            if not _schema_ready:
                with self.transaction() as conn:
                    initialize_scope_revisions(conn)
        except BaseException:
            self._release_journal()
            raise

    @property
    def _writer(self):
        return self._library_writer.thread

    def enable_concurrent_reads(self):
        # The SQLite plugin owns the WAL for remote storage. Direct repositories
        # need the same lifetime: closing the last connection after each packet
        # otherwise checkpoints the WAL or fsyncs a new rollback journal.
        with self._write_lock:
            if self._closed or self._connection_factory or self._local_journal is not None:
                return
            writer = self._library_writer
            if writer.journal is None:
                writer.journal = SQLiteJournal(self._db_path, write_lock=self._write_lock)
            writer.journal_users += 1
            self._local_journal = writer.journal

    def _release_journal(self):
        with self._write_lock:
            if self._local_journal is None:
                return
            writer = self._library_writer
            self._local_journal = None
            writer.journal_users -= 1
            if writer.journal_users:
                return
            journal, writer.journal = writer.journal, None
        # The maintenance thread itself takes the database writer lock.
        journal.close_journal()

    def _connect(self):
        if self._connection_factory:
            return self._connection_factory()
        journal = self._local_journal
        if journal is None:
            raise ServiceError('STORAGE_CLOSED', 'The text repository is closed')
        return journal.repository_connection()

    @contextmanager
    def connection(self):
        with closing(self._connect()) as connection: yield connection

    def read_one(self, sql, parameters):
        # A burst of new occurrences performs one indexed lookup per ID. Reuse
        # the handle and compiled statement, never a snapshot or a cached row.
        with self._point_lock:
            if self._point_reader is None:
                if self._closed:
                    raise ServiceError('STORAGE_CLOSED', 'The text repository is closed')
                if self._connection_factory:
                    self._point_reader = self._connection_factory()
                else:
                    self._point_reader = sqlite3.connect(self._db_path, timeout=30, check_same_thread=False)
                    self._point_reader.execute('PRAGMA query_only=ON').close()
            with closing(self._point_reader.execute(sql, parameters)) as cursor:
                return cursor.fetchone()

    @contextmanager
    def transaction(self):
        with self._write_lock, self.connection() as connection, connection: yield connection

    def _game_lock(self, game_id):
        # The database-wide registry guard never spans a game lock or I/O.
        # All repositories and languages of one game share its revision fence.
        lock = self._game_locks.get(game_id)
        if lock is None:
            with self._lock:
                lock = self._game_locks.setdefault(game_id, threading.RLock())
        return lock

    @contextmanager
    def _locked_games(self, game_ids):
        # Selection changes and bulk deletion use the same order. The SQLite
        # writer comes last; the queue drainer never needs a game lock.
        with ExitStack() as locks:
            for game_id in sorted(set(game_ids)):
                locks.enter_context(self._game_lock(game_id))
            yield

    @contextmanager
    def locked(self, other_game=None):
        while True:
            game = self.game_id
            guard = (self._game_lock(game) if other_game is None or other_game == game
                     else self._locked_games((game, other_game)))
            with guard:
                # Selection may have moved while we were waiting for the lock.
                if game == self.game_id:
                    yield
                    return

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
            if not tables and not self._connection_factory:
                # SQLite otherwise commits each DDL separately. Publish a fresh
                # local library atomically, with one durable schema commit.
                conn.execute('BEGIN IMMEDIATE')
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

    @staticmethod
    def _text_parameters(entry, delta):
        try:
            context = compact_context_json(json.dumps(entry.get('context', []), ensure_ascii=False, allow_nan=False))
            metadata = {key: value for key, value in entry.items()
                        if key not in _TEXT_COLUMNS and not key.startswith('_') and key != 'version'}
            values = {**entry, 'context': context, 'metadata': json.dumps(metadata, ensure_ascii=False, allow_nan=False),
                      'row_version': entry['_write_version'],
                      'seen_count': delta or entry['seen_count']}
        except (TypeError, ValueError, OverflowError) as error:
            raise _InvalidTextRow('Invalid text context or metadata') from error
        return [values[key] for key in _TEXT_COLUMNS]

    def _persist_observation_patch(self, conn, key, entry, delta):
        if not entry.get('_render_observation'):
            return False
        raw = conn.execute(f'SELECT {TEXT_FIELDS} FROM text_entries WHERE game_id=? AND target_lang=? AND id=?', key).fetchone()
        if not raw:
            return False
        current = self._normalize_entry(raw)
        updated = _merge_observation(current, entry)
        if updated is current:
            return False
        updated['last_seen_at'] = entry['last_seen_at']
        return bool(conn.execute(_TEXT_UPSERT, self._text_parameters(updated, delta) + [delta, False]).rowcount)

    def _persist_entries(self, entries, *, raise_errors=False, on_accepted=None, receipt=None, retry=False):
        try:
            started = time.perf_counter()
            prepared = []
            for entry in entries:
                delta = entry.get('_seen_delta', 0)
                seed = entry
                if receipt is None and not delta:
                    # A synchronous translation can insert before its queued
                    # observation. Only that observation owns the visit count.
                    pending = self._library_writer.pending_row(_write_key(entry))
                    if (pending and pending.get('_seen_delta') and
                            (pending['_revision'], pending['_cache_revision']) ==
                            (entry['_revision'], entry['_cache_revision'])):
                        seed = dict(entry, seen_count=0)
                parameters = None if entry.get('_seen_only') else self._text_parameters(seed, delta)
                prepared.append((entry, parameters, delta))
            waiting = time.perf_counter()
            accepted = []
            with self._write_lock:
                locked = time.perf_counter()
                with closing(self._connect()) as conn:
                    if receipt:
                        conn.execute('PRAGMA busy_timeout=150').close()
                    # A service can lose the reply after committing. A receipt
                    # makes visit increments safe to repeat after reconnection.
                    if receipt and retry and conn.execute(
                            'SELECT 1 FROM text_writer_commit WHERE writer_id=? AND sequence>=?', receipt).fetchone():
                        for entry, parameters, _ in prepared:
                            if parameters is not None:
                                self._invalidate_other_caches(entry['game_id'], entry['target_lang'], [entry['id']],
                                    render_changed=bool(entry.get('_render_observation')) or PublishedEntries.renderable(entry))
                        return
                    sql_started = time.perf_counter()
                    with conn:
                        changed = False
                        for entry, parameters, delta in prepared:
                            key = _write_key(entry)
                            game, language, _ = key
                            if (key in self._deleted or entry['_write_version'] <= self._deleted_versions.get(key, -1)
                                    or entry.get('_revision', 0) != self._game_revisions.get(game, 0)
                                    or entry.get('_cache_revision', 0) != self._cache_revisions.get((game, language), 0)):
                                continue
                            if parameters is None:
                                written = False
                            elif entry.get('_observation'):
                                written = bool(conn.execute(_OBSERVE_INSERT, parameters).rowcount)
                            else:
                                written = bool(conn.execute(_TEXT_UPSERT, parameters + [delta, bool(entry.get('_replace_manual'))]).rowcount)
                            if written:
                                accepted.append(entry)
                                changed = True
                            elif self._persist_observation_patch(conn, key, entry, delta):
                                accepted.append(entry)
                                changed = True
                            elif delta:
                                changed |= bool(conn.execute(_VISIT_UPDATE, (entry['last_seen_at'], delta, *key)).rowcount)
                        if receipt and changed:
                            conn.execute('INSERT INTO text_writer_commit VALUES (?,?) ON CONFLICT(writer_id) '
                                         'DO UPDATE SET sequence=excluded.sequence', receipt)
                        if on_accepted and accepted:
                            on_accepted({entry['id'] for entry in accepted})
                        committing = time.perf_counter()
                    committed = time.perf_counter()
            for entry in accepted:
                self._invalidate_other_caches(entry['game_id'], entry['target_lang'], [entry['id']],
                                              render_changed=bool(entry.get('_render_observation')) or PublishedEntries.renderable(entry))
            if committed - started >= .2:
                journal.emit('storage', 'storage.persist_delayed', count=len(entries),
                    duration_ms=round((committed-started)*1000), encode_ms=round((waiting-started)*1000),
                    lock_wait_ms=round((locked-waiting)*1000), sql_ms=round((committing-sql_started)*1000),
                    commit_ms=round((committed-committing)*1000), **self.pending_snapshot())
        except Exception as error:
            if raise_errors:
                raise
            journal.exception('storage', 'storage.write_failed', error)

    def _persist_entry(self, entry):
        self._persist_entries([entry])

    def _persist_async(self, entry):
        self._library_writer.enqueue(self, entry)

    def pending_snapshot(self):
        return self._library_writer.snapshot()

    def flush(self):
        self._library_writer.flush()

    def _flush_scope(self, game_id, target_lang, identity=None):
        self._library_writer.flush(scope=(game_id, target_lang), identity=identity, visits=False)

    def render_scope_revision(self, game_id, target_lang):
        """Committed render stamp for a scope, independent of volatile writes."""
        if game_id:
            with self.connection() as conn:
                return scope_revision(conn, game_id, target_lang)

    def close(self):
        with self.locked():
            self._closed = True
            self._names_scope_revision += 1
        try:
            self._library_writer.drain_owner(self)
        finally:
            try:
                with self._point_lock:
                    if self._point_reader is not None:
                        self._point_reader.close()
                        self._point_reader = None
            finally:
                self._release_journal()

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
        identity = str(text or '')
        scope = (self.game_id, self.target_lang)
        pending = self._pending_result(scope, identity)
        row = entries.published.get(identity)
        if pending and (row is None or row['_write_version'] < pending['_write_version']):
            with self.locked():
                if scope != (self.game_id, self.target_lang):
                    return None
                return self._merge_pending_entry(identity, self._entry_by_id(identity), pending)
        if row is not None and (row['game_id'], row['target_lang']) == scope:
            frozen = self._clone_entry(row)
            if entries is self._mem_entries and scope == (self.game_id, self.target_lang):
                return frozen
        with self.locked():
            key=self._resolve_entry_key(text)
            return self._clone_entry(self._mem_entries.get(key)) if key else None

    def missing_entry_ids(self, identities):
        """Check exact occurrence IDs without copying their complete contexts."""
        with self.locked():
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
        with self.locked():
            if scope != self._scope_snapshot():
                return []
            found.difference_update(identity for identity in pending if (*scope[:2], identity) in self._deleted)
            return sorted(set(pending).difference(found, self._mem_entries))

    def _entry_by_id(self, identity):
        with self.locked():
            if identity in self._mem_entries:
                return self._clone_entry(self._mem_entries[identity])
            row = self.read_one(f'SELECT {TEXT_FIELDS} FROM text_entries WHERE game_id=? AND target_lang=? AND id=?',
                                (self.game_id, self.target_lang, identity))
            return self._normalize_entry(row) if row else None

    def _pending_result(self, scope, identity):
        # Snapshot accepted writes before reading SQL. A sibling may finish
        # committing and retire its queue entry during the read.
        writer = self._library_writer
        if not writer.bytes:
            return None
        row = writer.pending_row((*scope, identity))
        return row if row and not row.get('_observation') else None

    def _with_pending_entry(self, identity, current):
        pending = self._library_writer.pending_row((self.game_id, self.target_lang, identity))
        return self._merge_pending_entry(identity, current, pending)

    def _merge_pending_entry(self, identity, current, pending):
        if (not pending or (pending['_revision'],pending['_cache_revision']) != self._scope_snapshot()[2:4]
                or pending['_write_version'] <= self._deleted_versions.get((self.game_id,self.target_lang,identity),-1)):
            return current
        if current is not None and pending['_write_version'] < current['_write_version']:
            return current
        selected = _merge_queued_write(current, pending) if current else pending
        detached = deepcopy(selected)
        for key in ('_seen_delta','_observation','_render_observation','_replace_manual'):
            detached.pop(key, None)
        return detached
    def get(self,text):
        row=self.get_entry(text)
        return (row['translation'].strip() or None) if row and self.translation_matches_policy(row) else None
    def get_many(self, ids):
        """Read exact history IDs with a single cold lookup per batch."""
        ids=list(dict.fromkeys(ids))
        scope=self._scope_snapshot()
        pending = ({key:row for key in ids if (row := self._pending_result(scope[:2], key))}
                   if self._library_writer.bytes else {})
        published=self._mem_entries.published
        missing=[identity for identity in ids if identity not in published]
        cold={}
        if missing:
            with closing(self._connect()) as conn:
                for offset in range(0,len(missing),500):
                    batch=missing[offset:offset+500]
                    marks=','.join('?' for _ in batch)
                    # A newer empty edit must still fence an older queued result.
                    translated = '' if pending else " AND translation<>''"
                    rows=conn.execute(f'SELECT {TEXT_FIELDS} FROM text_entries '
                        f'WHERE game_id=? AND target_lang=? AND id IN ({marks}){translated}',
                        (*scope[:2],*batch)).fetchall()
                    cold.update((row['id'],row) for row in map(self._normalize_entry,rows))
        values={}
        published=self._mem_entries.published
        for identity in ids:
            row=published.get(identity) or cold.get(identity)
            if identity in pending:
                row = self._merge_pending_entry(identity, row, pending[identity])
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
    def _observation_changed(entry,source,speaker,character_id,values,*,entry_type=None,context=(),fingerprint='',patch=None):
        observed = {**entry, **values, 'source':source, 'speaker':normalize_speaker_name(speaker),
                    'character_id':character_id, 'entry_type':entry_type or entry['entry_type'],
                    'display_text':values.get('display_text') or source, 'context':context,'fingerprint':fingerprint}
        return not _same_observed_input(entry, observed, patch=patch)

    def _publish_visit(self, entry, *, semantic, render=None, birth=False):
        if semantic:
            queued = {**entry, '_seen_delta': 1}
        elif birth or render:
            queued = {**entry, '_observation': True, '_render_observation': render or {}, '_seen_delta': 1}
        else:
            queued = {key: entry[key] for key in ('game_id', 'target_lang', 'id', 'last_seen_at',
                                                 '_revision', '_cache_revision', '_write_version')}
            queued.update(_seen_only=True, _seen_delta=1)
        self._persist_async(queued)
        self._mem_entries[entry['id']] = entry
        return self._clone_entry(entry)

    def mark_seen(self,text,entry_type=ENTRY_TYPE_DIALOGUE,speaker='',character_id='',*,id='',fingerprint='',context=(),metadata=None,
                  _loaded=False,_reuse=None):
        source=str(text or '').strip()
        if not source or not self.game_id:return
        with self.locked():
            key = self.game_id, self.target_lang, id
            observed = (metadata or {}).get('_observation_version', 0)
            if id and key in self._deleted_versions:
                if observed <= self._deleted_versions[key] and (observed or key in self._deleted):
                    return
                self._deleted.pop(key,None)
            current=(self._clone_entry(self._mem_entries[id]) if id in self._mem_entries else None) if _loaded else (
                self._entry_by_id(id) if id else self.get_entry(source))
            values = metadata or {}
            if id:
                current = self._with_pending_entry(id, current)
            render_only = values.get('_render_only')
            if render_only and (not current or current['source'] != source):
                return
            entry=current or self._build_entry(source,entry_type=entry_type,speaker=speaker,character_id=character_id,
                id=id,fingerprint=fingerprint,context=context,**values)
            if not current and key in self._deleted_versions:
                entry['_write_version'] = max(entry['_write_version'],self._deleted_versions[key]+1)
            render = {key:deepcopy(values[key]) for key in _RENDER_OBSERVATIONS if key in values
                      and (not current or (entry.get(key) or None) != (values[key] or None))}
            semantic = False
            if current:
                entry.update(last_seen_at=self._now(),seen_count=current['seen_count']+1)
                if (values.get('_observation_version',0) and
                        values['_observation_version']<current.get('_observation_version',0)):
                    return self._publish_visit(entry, semantic=False)
                if render_only:
                    entry.update(render)
                    return self._publish_visit(entry, semantic=False, render=render)
                observed_speaker = normalize_speaker_name(speaker)
                observed_character = character_id
                changed = self._observation_changed(current,source,speaker,character_id,values,
                                                    entry_type=entry_type,context=context,fingerprint=fingerprint,patch=render)
                entry.update(render)
                if changed:
                    semantic = True
                    entry.pop('style_spans',None)
                    entry.pop('speaker_translation',None)
                    context_only = (entry['is_manual'] and not self._observation_changed(
                        current,source,speaker,character_id,values,entry_type=entry_type,fingerprint=fingerprint))
                    entry.update(source=source,speaker=observed_speaker,character_id=observed_character,
                                 entry_type=entry_type,context=deepcopy(context),fingerprint=fingerprint,
                                 _write_version=self._next_entry_version(entry),**values)
                    if id and not context_only:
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
                    semantic = True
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
            return self._publish_visit(entry, semantic=semantic, render=render, birth=current is None)

    def save_manual_translation(self,text,translation,entry_type=ENTRY_TYPE_DIALOGUE,speaker='',character_id=''):
        with self.locked():
            entry=self.get_entry(text)
            if entry is None:
                entry=self._build_entry(str(text).strip(),entry_type=entry_type,speaker=speaker,character_id=character_id)
            entry.update(translation=str(translation or '').strip(),is_manual=True,
                updated_at=self._now(),_write_version=self._next_entry_version(entry),_replace_manual=True)
            entry.pop('style_spans',None)
            entry['version']=str(entry['_write_version'])
            self._persist_entries([entry],raise_errors=True)
            self._mem_entries[entry['id']]=entry
            return self._clone_entry(entry)

    def set_game(self,game_exe,game_id=None,migrate_legacy=False,game_title='',game_target=None,launch_path='',register=True,preload=True):
        game_id=str(game_id or (os.path.basename(game_exe) if game_exe else ''))
        with ExitStack() as selected:
            with self.locked(game_id):
                # Keep the destination pinned through preload, but release the
                # previous game before registration can wait for SQLite.
                selected.enter_context(self._game_lock(game_id))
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
        with self.locked():
            self._library_writer.flush(scope=(self.game_id,self.target_lang))
            self._target_lang=target_lang
            self.set_game('',game_id=self.game_id,register=False)

    def register_game(self, game_exe: str, game_id: str, game_title: str = "",
                      game_target: dict | None = None, launch_path: str = ""):
        """Register a launch target without changing the active translation scope."""
        title = game_title or os.path.splitext(os.path.basename(game_exe))[0]
        with self._game_lock(game_id), self.transaction() as conn:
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
        context = self.characters.context(game_id, items, reference_texts=(self.get_game_title(game_id),))
        for character, item in zip(context, items):
            character["screen_text"] = bool(item.get("screen_text", screen_text))
        elapsed = time.perf_counter() - started
        if elapsed >= .05:
            journal.emit('translation', 'translation.context_read_delayed', count=len(items),
                         target_lookup_ms=round((classified-started)*1000),
                         profile_context_ms=round((time.perf_counter()-classified)*1000))
        return context

    def game_revision(self, game_id: str) -> int:
        with self._game_lock(game_id):
            return self._game_revisions.get(game_id, 0)

    def _character_guard(self, *, outer=None, game_id=None, revision=None):
        from contextlib import nullcontext
        with self.locked():
            scope = self._names_scope_revision
        @contextmanager
        def guard():
            with (outer() if outer else nullcontext(True)) as active, self.locked(game_id):
                yield (active and not self._closed and scope == self._names_scope_revision and
                    (game_id is None or revision == self._game_revisions.get(game_id, 0)))
        return guard

    def import_character_profiles(self, game_id: str, profiles: list, revision: int, *, guard=None):
        return self.characters.import_static(game_id, profiles,
            guard=self._character_guard(outer=guard, game_id=game_id, revision=revision))

    def delete_game(self,game_id,**options):self.delete_games([game_id],**options)
    def delete_games(self,game_ids,*,delete_translations=True,delete_manual=True,delete_characters=True,
                     remove_from_library=True, on_version=None):
        game_ids = tuple(game_ids)
        started = time.perf_counter_ns()
        timing, rows = {}, 0
        status = 'failed'
        @contextmanager
        def measured(phase):
            phase_started = time.perf_counter_ns()
            with journal.scope(cleanup_phase='db.' + phase):
                try: yield
                finally: timing[phase+'_ms'] = timing.get(phase+'_ms', 0) + (time.perf_counter_ns()-phase_started)/1e6
        pending = self._library_writer.snapshot()
        try:
            with measured('flush'):
                for game_id in game_ids:
                    self._library_writer.flush(scope=(game_id,))
            waiting = time.perf_counter_ns()
            with self._locked_games(game_ids), self._write_lock:
                timing['lock_wait_ms'] = (time.perf_counter_ns()-waiting)/1e6
                if any((delete_translations, delete_manual, delete_characters, remove_from_library)):
                    with measured('open'):
                        conn = self._connect()
                    try:
                        with measured('configure'):
                            conn.execute(f'PRAGMA cache_size=-{CLEANUP_CACHE_KIB}').close()
                            conn.execute('PRAGMA wal_autocheckpoint=0').close()
                        with measured('begin'):
                            conn.execute('BEGIN IMMEDIATE').close()
                        for position, game_id in enumerate(game_ids, 1):
                            if on_version:
                                on_version(position)
                            if delete_translations or delete_manual:
                                rows += delete_texts(conn, game_id, delete_translations=delete_translations,
                                    delete_manual=delete_manual, measured=measured)
                            if delete_characters:
                                with measured('characters'):
                                    self.characters._clear(conn, game_id, include_manual=delete_manual)
                            if remove_from_library:
                                with measured('library_metadata'):
                                    if delete_translations and delete_manual and delete_characters:
                                        conn.execute('DELETE FROM games WHERE game_id=?',(game_id,)).close()
                                    else:conn.execute('UPDATE games SET library_hidden=1 WHERE game_id=?',(game_id,)).close()
                        with measured('commit'):
                            conn.commit()
                    except BaseException:
                        with measured('rollback'):
                            conn.rollback()
                        raise
                    finally:
                        with measured('close'):
                            conn.close()
                # Invalidate only after the durable commit, while the shared
                # database lock still excludes old queued writes.
                with measured('invalidate'):
                    for game_id in game_ids:
                        self.forget_game(game_id, removed=remove_from_library)
            status = 'done'
        finally:
            journal.emit('storage', 'storage.cleanup_timing', status=status, count=len(game_ids),
                deleted_rows=rows, cache_kib=CLEANUP_CACHE_KIB,
                pending_count=pending['pending_count'], oldest_pending_ms=pending['oldest_pending_ms'],
                duration_ms=round((time.perf_counter_ns()-started)/1e6,3),
                **{key:round(value,3) for key,value in timing.items()})
    def forget_game(self,game_id,*,removed=True):
        if removed:
            self._library_revisions[game_id] = self._library_revisions.get(game_id, 0) + 1
        for table in (self._deleted, self._deleted_versions):
            for key in tuple(table):
                if key[0] == game_id:
                    del table[key]
        self.characters.invalidate_context(game_id)
        self._game_revisions[game_id]=self._game_revisions.get(game_id,0)+1
        for cache in list(self._siblings):
            if cache.game_id == game_id:
                cache._mem_entries.clear()
        if removed and self.game_id==game_id:self._game_id=''
    def snapshot_entries(self,game_id,target_lang):
        if (game_id,target_lang)!=(self.game_id,self.target_lang):raise ValueError('The text scope has changed')
        self._library_writer.flush(scope=(game_id,target_lang))
        with closing(self._connect()) as conn:
            return [self._normalize_entry(r) for r in conn.execute(f'SELECT {TEXT_FIELDS} FROM text_entries WHERE game_id=? AND target_lang=?',(game_id,target_lang))]
    def _scope_snapshot(self):
        game,language=self.game_id,self.target_lang
        return game,language,self._game_revisions.get(game,0),self._cache_revisions.get((game,language),0)
    def scope_token(self):
        with self.locked():return self._scope_snapshot()
    def list_recent_entries(self,limit=100):
        return sorted(self.snapshot_entries(self.game_id,self.target_lang),key=lambda r:(r['last_seen_at'],r['updated_at']),reverse=True)[:limit]
    def clear(self,*,include_manual=False,include_names=False):
        with self.locked():
            scope = self.game_id, self.target_lang
            if not include_manual:
                # Preserve outstanding visits to rows the user is keeping.
                self._library_writer.flush(scope=scope)
            with self._write_lock:
                with self.connection() as conn, conn:
                    conn.execute('DELETE FROM text_entries WHERE game_id=? AND target_lang=?'
                                 + ('' if include_manual else ' AND is_manual=0'), scope)
                    if include_names:
                        self.characters._clear(conn, scope[0], include_manual=include_manual)
                revision = self._cache_revisions[scope] = self._cache_revisions.get(scope, 0) + 1
                for cache in list(self._siblings):
                    if (cache.game_id, cache.target_lang) == scope:
                        cache._mem_entries = {
                            key: {**row, '_cache_revision': revision} for key, row in cache._mem_entries.items()
                            if not include_manual and row['is_manual']
                        }
        if include_names:
            self.characters.invalidate_context(scope[0])
