"""Process runtime accounting and atomic, versioned reading snapshots."""
from contextlib import closing
from dataclasses import dataclass
from datetime import datetime, timedelta
import json
import threading
import time
import uuid

from core import logging as journal
from renpylens_semantics.reading import digest


READING_BATCH_SIZE = 1536
# Immutable catalog rows are bulk-loaded from a single JSON parameter. Keep
# smaller batches for live facts and interruptible cleanup.
CATALOG_BATCH_SIZE = 4096


@dataclass
class _VerifiedCatalog:
    game_id: str
    revision: str
    blocks: dict[str, tuple[str, str, str]]
    engine_seen: set[str]


class PlaytimeTracker:
    def __init__(self, details, *, clock=time.monotonic, wall=time.time, recover=True):
        self.details, self.cache = details, details.cache
        self.clock, self.wall = clock, wall
        self.lock = threading.RLock()
        self.active = None
        # A previous host can have stopped between heartbeats. Do not fill gaps.
        if recover:
            with self.cache.transaction() as conn:
                conn.execute('UPDATE play_sessions SET ended=1 WHERE ended=0')

    def start(self, game_id, version, running):
        with self.lock:
            if self.active and self.active['game_id'] == game_id:
                self.active['running'] = running
                return
            self.stop()
            now, mono = self.wall(), self.clock()
            identifier = uuid.uuid4().hex
            with self.cache.transaction() as conn:
                conn.execute('INSERT INTO play_sessions(id,game_id,started_at,last_at,version) VALUES(?,?,?,?,?)',
                             (identifier, game_id, now, now, version))
            self.active = {'id': identifier, 'game_id': game_id, 'mono': mono, 'wall': now,
                           'flush': mono, 'seconds': 0.0, 'days': {}, 'running': running}
            self.details.notify(self.details.work_for(game_id), game_id)

    def tick(self):
        with self.lock:
            if not self.active:
                return
            state = self.active
            now, mono = self.wall(), self.clock()
            if not state['running']():
                self.stop(account=False)
                return
            elapsed, wall_elapsed = mono - state['mono'], now - state['wall']
            # The session monitor runs every .5 seconds. A suspend/stall is not
            # evidence that the game remained running throughout the interval.
            if 0 <= elapsed <= 5 and 0 <= wall_elapsed <= 5:
                state['seconds'] += elapsed
                cursor = state['wall']
                while cursor < now and wall_elapsed:
                    date = datetime.fromtimestamp(cursor)
                    midnight = (date.replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)).timestamp()
                    end = min(now, midnight)
                    day = date.date().isoformat()
                    state['days'][day] = state['days'].get(day, 0.0) + elapsed * (end - cursor) / wall_elapsed
                    cursor = end
            state['mono'], state['wall'] = mono, now
            if mono - state['flush'] >= 10:
                self._save()

    def _save(self, ended=False):
        state = self.active
        if not state:
            return
        with self.cache.transaction() as conn:
            conn.execute('UPDATE play_sessions SET seconds=seconds+?,last_at=?,ended=? WHERE id=?',
                         (state['seconds'], state['wall'], int(ended), state['id']))
            for day, seconds in state['days'].items():
                conn.execute('INSERT INTO play_days VALUES(?,?,?) ON CONFLICT(session_id,day) DO UPDATE SET seconds=seconds+excluded.seconds',
                             (state['id'], day, seconds))
        state['seconds'], state['days'], state['flush'] = 0.0, {}, state['mono']
        self.details.notify(self.details.work_for(state['game_id']), state['game_id'])

    def stop(self, *, account=True):
        with self.lock:
            if self.active:
                if account:
                    self.tick()
                if self.active:
                    self._save(ended=True)
                    self.active = None


class ReadingProgress:
    def __init__(self, details, *, clock=time.monotonic, known_game=None, submit_import=None):
        self.details, self.cache = details, details.cache
        self.clock = clock
        self.lock = threading.RLock()
        self.known_game = known_game
        self.submit_import = submit_import
        self.staging = {}
        self.snapshots = {}
        self.import_lock = threading.Lock()
        self.verified_catalog = None
        self.pending = set()
        self.last_notify = {}

    def flush(self):
        # Dialogue events remain durable immediately; coalesce page refreshes.
        with self.lock:
            now = self.clock()
            ready = [game_id for game_id in self.pending if now - self.last_notify.get(game_id, -5) >= 5]
            for game_id in ready:
                self.pending.discard(game_id)
                self.last_notify[game_id] = now
        for game_id in ready:
            self.details.notify(self.details.work_for(game_id), game_id)

    def invalidate(self, game_id=''):
        with self.lock:
            self.staging = {key: value for key, value in self.staging.items() if game_id and key[0] != game_id}
            self.snapshots = {key: value for key, value in self.snapshots.items() if game_id and key[0] != game_id}
            self.pending = {key for key in self.pending if game_id and key != game_id}
            self.last_notify = {key: value for key, value in self.last_notify.items() if game_id and key != game_id}
            if game_id and self.verified_catalog and self.verified_catalog.game_id == game_id:
                self.verified_catalog = None

    def receive(self, game_id, message):
        """Called only after the host validates the active game and hook session."""
        from renpylens_sdk.contracts import call_cancelled
        cancelled = call_cancelled.get()
        def owned():
            return cancelled is None or not cancelled.is_set()

        kind, revision = message['type'], str(message.get('revision') or '')
        if not owned() or kind not in ('reading_catalog', 'reading_complete', 'reading_seen', 'reading_unavailable'):
            return
        # Catalog fragments are in-memory staging. Check the captured epoch
        # again under the shared write lock before persisting any batch.
        epoch = self.cache._game_revisions.get(game_id, 0)
        library_epoch = self.cache._library_revisions.get(game_id, 0)
        session_key = (game_id, str(message.get('session_id') or ''))
        if session_key not in self.snapshots:
            if not self.details.work_for(game_id):
                self.details.sync()
            if self.known_game:
                known = self.known_game(game_id)
            else:
                with self.cache.connection() as conn:
                    known = conn.execute('SELECT 1 FROM library_versions v JOIN library_works w USING(work_id) '
                                         'WHERE v.game_id=? AND v.removed=0', (game_id,)).fetchone()
            if not known or library_epoch != self.cache._library_revisions.get(game_id, 0):
                return
        key = (*session_key, revision)
        with self.lock:
            if not owned():
                return
            session = self.snapshots.setdefault(session_key, dict(epoch=epoch, library_epoch=library_epoch, order=0))
            if session['library_epoch'] != library_epoch:
                return
            if session['epoch'] != epoch:
                # Old catalog fragments must not restart an interrupted import.
                # Direct facts for a retained, ready catalog stay valid.
                if kind != 'reading_seen':
                    if int(message.get('snapshot_order', 0)) <= session['order']:
                        return
                    session['epoch'] = epoch
                    self.staging.pop(key, None)
            if kind != 'reading_seen':
                order = int(message.get('snapshot_order', 0))
                if order < session['order']:
                    return
                if order > session['order'] and key in self.staging:
                    stage = self.staging[key]
                    self.staging[key] = {**self._stage(), 'direct': stage['direct'].copy()}
                session['order'] = order
                for other in tuple(self.staging):
                    if other[:2] == session_key and other != key:
                        del self.staging[other]
            if kind in ('reading_catalog', 'reading_complete') and revision:
                stage = self.staging.setdefault(key, self._stage())
                if kind == 'reading_catalog':
                    for row in message.get('items', []):
                        if not isinstance(row, dict) or not all(isinstance(row.get(field), str) for field in ('id', 'speaker', 'signature')):
                            raise ValueError('Invalid reading catalog')
                        item = (row['id'], row['speaker'], row['signature'])
                        previous = stage['blocks'].get(row['id'])
                        if previous and previous != item:
                            raise ValueError('Conflicting dialogue block identifier')
                        if previous is None and stage['importing']:
                            raise ValueError('Reading catalog exceeds its completed total')
                        if row.get('seen'):
                            stage['engine'].add(row['id'])
                        if previous is None:
                            stage['blocks'][row['id']] = item
                else:
                    stage['complete'], stage['total'] = True, int(message.get('total', 0))
                if not stage['complete'] or len(stage['blocks']) != stage['total'] or stage['importing']:
                    return
                stage['importing'] = True
                total = stage['total']
                # All rows needed to validate this revision are now pinned.
                # Grouped seen facts can still arrive while the import waits.
                rows = stage['blocks'].values()
            elif kind not in ('reading_seen', 'reading_unavailable'):
                return

        def current():
            # Removing a work retires the reader. Translation-only cleanup
            # may cancel an import, never a direct observation of a ready block.
            return (owned() and self.cache._library_revisions.get(game_id, 0) == library_epoch
                    and (kind=='reading_seen' or self.cache._game_revisions.get(game_id, 0)==epoch)
                    and self.snapshots.get(session_key) is session)

        if kind in ('reading_catalog', 'reading_complete'):
            started = time.perf_counter()
            def active():
                return current() and self.staging.get(key) is stage
            def import_catalog():
                with self.import_lock:
                    return self._import(key, stage, total, rows, active, started)
            if self.submit_import and message.get('_background_catalog') is True:
                self.submit_import(self._background_import, game_id, import_catalog, journal.trace_fields())
                return
            changed = import_catalog()
        elif kind == 'reading_seen':
            block_ids = message.get('block_ids') or [message.get('block_id') or '']
            if not isinstance(block_ids, list) or any(not isinstance(value, str) for value in block_ids):
                raise ValueError('Invalid reading block identifiers')
            changed = self._record_direct(key, list(dict.fromkeys(block_ids)), current)
        else:
            with self.cache._write_lock, self.lock:
                if not current():
                    return
                with self.cache.connection() as conn, conn:
                    conn.execute("""INSERT INTO reading_state VALUES(?,'','unsupported',?)
                        ON CONFLICT(game_id) DO UPDATE SET status='unsupported',updated_at=excluded.updated_at""",
                        (game_id, time.time()))
                    conn.execute("DELETE FROM reading_catalog_size WHERE game_id=?", (game_id,))
                changed = True
        if changed:
            self._changed(game_id)

    def _changed(self, game_id):
        with self.lock:
            self.pending.add(game_id)
        self.flush()

    def _background_import(self, game_id, import_catalog, trace):
        with journal.scope(**trace):
            try:
                if import_catalog():
                    self._changed(game_id)
            except Exception as error:
                journal.emit('storage', 'reading.catalog_failed', level='ERROR', game_id=game_id,
                             error_code=getattr(error, 'code', type(error).__name__))

    @staticmethod
    def _stage():
        return {'blocks': {}, 'complete': False, 'total': 0, 'direct': set(), 'engine': set(), 'importing': False,
                'seen_written': 0, 'seen_ms': 0.0}

    def _verified(self, game_id, revision):
        catalog = self.verified_catalog
        if catalog and catalog.game_id == game_id and catalog.revision == revision:
            return catalog

    def _ready_engine_delta(self, key, stage):
        # A replay of an already published, content-addressed catalog can
        # contribute facts to the next live write. Never trust a revision
        # alone, a partial snapshot, or fragments from before cleanup.
        game_id, _, revision = key
        if not stage or stage['complete'] or not stage['engine']:
            return ()
        verified = self._verified(game_id, revision)
        if (not verified or self.snapshots[key[:2]]['epoch'] != self.cache._game_revisions.get(game_id, 0)
                or stage['blocks'] != verified.blocks):
            return ()
        delta = stage['engine'] - verified.engine_seen
        # Leave bulk imports to the cancellable importer.
        return list(delta) if len(delta) <= READING_BATCH_SIZE else ()

    def _record_direct(self, key, block_ids, current):
        game_id, _, revision = key
        inserted = 0
        with self.cache.connection() as conn:
            for offset in range(0, len(block_ids), READING_BATCH_SIZE):
                batch = block_ids[offset:offset + READING_BATCH_SIZE]
                with self.cache._write_lock, self.lock:
                    if not current():
                        break
                    state = conn.execute('SELECT revision,status FROM reading_state WHERE game_id=?', (game_id,)).fetchone()
                    if not state or tuple(state) != (revision, 'ready'):
                        stage = self.staging.setdefault(key, self._stage())
                        stage['direct'].update(block_ids[offset:])
                        break
                    stage = self.staging.get(key)
                    engine = self._ready_engine_delta(key, stage)
                    if engine:
                        started = time.perf_counter()
                    direct_count, engine_count = self._write_seen(conn, game_id, revision, batch, engine)
                    inserted += direct_count + engine_count
                    if engine:
                        # Publish the delta only after the shared FULL commit.
                        self.verified_catalog.engine_seen.update(engine)
                        stage['seen_written'] += engine_count
                        stage['seen_ms'] += (time.perf_counter() - started) * 1000
        return bool(inserted)

    def _write_seen(self, conn, game_id, revision, direct=(), engine=()):
        counts = tuple(self._insert_seen(conn, game_id, revision, ids, origin) if ids else 0
                       for origin, ids in (('direct', direct), ('engine', engine)))
        if any(counts):
            conn.execute('UPDATE reading_state SET updated_at=? WHERE game_id=?', (time.time(), game_id))
            conn.commit()
        return counts

    @staticmethod
    def _insert_seen(conn, game_id, revision, block_ids, origin):
        signatures = """AND NOT EXISTS (SELECT 1 FROM reading_blocks historical
            WHERE historical.game_id=b.game_id AND historical.block_id=b.block_id
            AND historical.signature<>b.signature)""" if origin == 'engine' else ''
        # Only send new IDs back across the storage service for insertion.
        # Drive indexed block lookups from the batch, not a catalog prefix scan.
        unseen = conn.execute(f"""SELECT b.block_id FROM json_each(?) ids CROSS JOIN reading_blocks b
            ON b.game_id=? AND b.revision=? AND b.block_id=ids.value
            WHERE NOT EXISTS (SELECT 1 FROM reading_seen s WHERE s.game_id=b.game_id
                AND s.revision=b.revision AND s.block_id=b.block_id AND s.origin=?) {signatures}""",
            (json.dumps(block_ids), game_id, revision, origin)).fetchall()
        if not unseen:
            return 0
        return conn.execute("""INSERT OR IGNORE INTO reading_seen
            SELECT ?,?,value,? FROM json_each(?)""",
            (game_id, revision, origin, json.dumps([row[0] for row in unseen]))).rowcount

    def _import(self, key, stage, total, rows, active, started):
        game_id, _, revision = key
        written = deleted = seen = 0
        catalog_finished = None
        outcome = 'cancelled'
        building = published = False
        try:
            # Ren'Py hashes the ordered immutable fields, excluding seen flags.
            # Legacy providers may still supply opaque revisions.
            hashed = len(revision) == 64 and all(c in '0123456789abcdef' for c in revision)
            verified = self._verified(game_id, revision)
            if verified and verified.blocks != stage['blocks']:
                raise ValueError('Reading catalog does not match its revision')
            catalog = None
            if hashed and not verified:
                catalog = sorted(rows)
                if digest(catalog) != revision:
                    raise ValueError('Reading catalog does not match its revision')
            # Check both durable witnesses in one read. An identical catalog
            # with no pending facts needs neither a writer nor its lock.
            state, cached_count = self.cache.read_one("""SELECT (SELECT status FROM reading_state
                WHERE game_id=? AND revision=?), (SELECT total FROM reading_catalog_size
                WHERE game_id=? AND revision=?)""", (game_id, revision, game_id, revision))
            if verified and state == 'ready' and cached_count == total and total:
                with self.lock:
                    if not active():
                        return False
                    if not stage['direct'] and stage['engine'] <= verified.engine_seen:
                        outcome = 'reused'
                        return False
            with self.cache.connection() as conn:
                # Older databases still need an indexed count once.
                count = cached_count
                if count is None:
                    count = conn.execute("SELECT count(*) FROM reading_blocks WHERE game_id=? AND revision=?",
                                         (game_id, revision)).fetchone()[0]
                reuse = state in ('ready', 'pending') and count == total and count > 0
                if reuse and not hashed:
                    # A legacy opaque revision does not prove content equality.
                    stored = conn.execute("""SELECT block_id,speaker,signature FROM reading_blocks
                        WHERE game_id=? AND revision=?""", (game_id, revision))
                    try:
                        reuse = all(stage['blocks'].get(row[0]) == tuple(row) for row in stored)
                    finally:
                        stored.close()
                if not reuse:
                    if catalog is None:
                        catalog = sorted(rows)
                    with self.cache._write_lock, self.lock:
                        if not active():
                            return False
                        if state == 'ready':
                            conn.execute("UPDATE reading_state SET status='pending' WHERE game_id=? AND revision=?",
                                         (game_id, revision))
                        if cached_count is not None:
                            conn.execute("DELETE FROM reading_catalog_size WHERE game_id=? AND revision=?",
                                         (game_id, revision))
                        if state == 'ready' or cached_count is not None:
                            conn.commit()
                        building = bool(count or catalog)
                    if count:
                        deleted = self._delete_blocks(conn, game_id, revision, active)
                    for offset in range(0, len(catalog), CATALOG_BATCH_SIZE):
                        encoded = json.dumps(catalog[offset:offset + CATALOG_BATCH_SIZE], ensure_ascii=False)
                        with self.cache._write_lock, self.lock:
                            if not active():
                                return False
                            cursor = conn.execute("""INSERT INTO reading_blocks
                                SELECT ?,?,json_extract(value,'$[0]'),json_extract(value,'$[1]'),json_extract(value,'$[2]')
                                FROM json_each(?)""", (game_id, revision, encoded))
                            written += cursor.rowcount
                            conn.commit()
                        time.sleep(0)
                if not reuse or state == 'pending' or cached_count is None:
                    with self.cache._write_lock, self.lock:
                        if not active():
                            return False
                        if not reuse or state == 'pending':
                            conn.execute("""INSERT INTO reading_state VALUES(?,?,?,?)
                                ON CONFLICT(game_id) DO UPDATE SET revision=excluded.revision,
                                status=excluded.status,updated_at=excluded.updated_at""",
                                (game_id, revision, 'ready' if total else 'unsupported', time.time()))
                        conn.execute("""INSERT INTO reading_catalog_size VALUES(?,?,?)
                            ON CONFLICT(game_id) DO UPDATE SET revision=excluded.revision,total=excluded.total""",
                            (game_id, revision, total))
                        conn.commit()
                        published = not reuse or state == 'pending'
                with self.lock:
                    if not active():
                        return False
                    if hashed and (not verified or not reuse or state != 'ready'):
                        verified = _VerifiedCatalog(game_id, revision, stage['blocks'], set())
                        self.verified_catalog = verified
                    catalog_finished = time.perf_counter()
                    direct = sorted(stage['direct'])
                    engine = sorted(stage['engine'] - verified.engine_seen if verified else stage['engine'])
                for offset in range(0, max(len(engine), len(direct)), READING_BATCH_SIZE):
                    end = offset + READING_BATCH_SIZE
                    with self.cache._write_lock, self.lock:
                        if not active():
                            return False
                        seen += sum(self._write_seen(conn, game_id, revision, direct[offset:end], engine[offset:end]))
                        if verified:
                            verified.engine_seen.update(engine[offset:end])
                    time.sleep(0)
                outcome = 'reused' if reuse else 'published'
                return published or bool(seen)
        finally:
            try:
                if building and not published:
                    with self.cache.connection() as conn:
                        self._delete_blocks(conn, game_id, revision)
                        with self.cache._write_lock, self.lock:
                            removed = conn.execute("DELETE FROM reading_state WHERE game_id=? "
                                "AND revision=? AND status='pending'", (game_id, revision)).rowcount
                            if removed:
                                conn.commit()
            finally:
                with self.lock:
                    if self.staging.get(key) is stage:
                        del self.staging[key]
                journal.emit('storage', 'reading.catalog_completed', outcome=outcome, game_id=game_id,
                             revision=revision, total=total, blocks_deleted=deleted,
                             blocks_written=written, seen_written=seen + stage['seen_written'],
                             duration_ms=round(((catalog_finished or time.perf_counter())-started)*1000, 3),
                             seen_ms=round(stage['seen_ms'] + (
                                 (time.perf_counter()-catalog_finished)*1000 if catalog_finished is not None else 0), 3))

    def _delete_blocks(self, conn, game_id, revision, active=lambda: True):
        deleted = 0
        while True:
            with self.cache._write_lock, self.lock:
                if not active():
                    return deleted
                removed = conn.execute("""DELETE FROM reading_blocks WHERE rowid IN
                    (SELECT rowid FROM reading_blocks WHERE game_id=? AND revision=? LIMIT ?)""",
                    (game_id, revision, READING_BATCH_SIZE)).rowcount
                conn.commit()
            deleted += removed
            if removed < READING_BATCH_SIZE:
                return deleted
            time.sleep(0)
