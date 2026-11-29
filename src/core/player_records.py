"""Process runtime accounting and atomic, versioned reading snapshots."""
from contextlib import closing
from datetime import datetime, timedelta
import threading
import time
import uuid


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
    def __init__(self, details, *, clock=time.monotonic, known_game=None):
        self.details, self.cache = details, details.cache
        self.clock = clock
        self.lock = threading.RLock()
        self.known_game = known_game
        self.staging = {}
        self.snapshots = {}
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

    def receive(self, game_id, message):
        """Called only after the host validates the active game and hook session."""
        kind, revision = message['type'], str(message.get('revision') or '')
        if not self.details.work_for(game_id):
            self.details.sync()
        with self.lock:
            if self.known_game:
                known = self.known_game(game_id)
            else:
                with self.cache.connection() as conn:
                    known = conn.execute('SELECT 1 FROM library_versions v JOIN library_works w USING(work_id) WHERE v.game_id=? AND v.removed=0', (game_id,)).fetchone()
            if not known:
                return
            if kind in ('reading_catalog', 'reading_complete', 'reading_unavailable'):
                session_key = (game_id, str(message.get('session_id') or ''))
                order = int(message.get('snapshot_order', 0))
                if order < self.snapshots.get(session_key, 0):
                    return
                self.snapshots[session_key] = order
            if kind in ('reading_catalog', 'reading_complete') and revision:
                key = (game_id, str(message.get('session_id') or ''), revision)
                self.staging = {k: v for k, v in self.staging.items() if k[:2] != key[:2] or k[2] == revision}
                stage = self.staging.setdefault(key, {'blocks': {}, 'complete': False, 'total': 0, 'direct': set()})
                if kind == 'reading_catalog':
                    for row in message.get('items', []):
                        if not isinstance(row, dict) or not all(isinstance(row.get(field), str) for field in ('id', 'speaker', 'signature')):
                            raise ValueError('Invalid reading catalog')
                        previous = stage['blocks'].get(row['id'])
                        if previous and any(previous[field] != row[field] for field in ('speaker', 'signature')):
                            raise ValueError('Conflicting dialogue block identifier')
                        stage['blocks'][row['id']] = {**row, 'seen': bool(row.get('seen') or (previous or {}).get('seen'))}
                else:
                    stage['complete'], stage['total'] = True, int(message.get('total', 0))
                if not stage['complete'] or len(stage['blocks']) != stage['total']:
                    return
            elif kind not in ('reading_seen','reading_unavailable'):
                return
            # Reading tables have their own owner lock. A large atomic import
            # must not take the process-wide translation repository lock.
            with self.cache.transaction() as conn:
                if kind == 'reading_unavailable':
                    conn.execute("INSERT INTO reading_state VALUES(?,'','unsupported',?) ON CONFLICT(game_id) DO UPDATE SET status='unsupported',updated_at=excluded.updated_at", (game_id, time.time()))
                elif kind == 'reading_seen':
                    block_ids=message.get('block_ids') or [message.get('block_id') or '']
                    if not isinstance(block_ids,list) or any(not isinstance(value,str) for value in block_ids):
                        raise ValueError('Invalid reading block identifiers')
                    state = conn.execute('SELECT revision FROM reading_state WHERE game_id=?', (game_id,)).fetchone()
                    if not state or state[0] != revision:
                        key = (game_id, str(message.get('session_id') or ''), revision)
                        stage = self.staging.setdefault(key, {'blocks': {}, 'complete': False, 'total': 0, 'direct': set()})
                        stage['direct'].update(block_ids)
                        return
                    known=[]
                    for offset in range(0,len(block_ids),500):
                        batch=block_ids[offset:offset+500]
                        existing={row[0] for row in conn.execute('SELECT block_id FROM reading_blocks WHERE game_id=? AND revision=? AND block_id IN ('+
                            ','.join('?' for _ in batch)+')',[game_id,revision,*batch]).fetchall()}
                        known.extend(value for value in batch if value in existing)
                    if not known:
                        return
                    conn.executemany("INSERT OR IGNORE INTO reading_seen VALUES(?,?,?,'direct')",
                                     [(game_id,revision,value) for value in known])
                    conn.execute('UPDATE reading_state SET updated_at=? WHERE game_id=?', (time.time(), game_id))
                else:
                    conn.execute('DELETE FROM reading_blocks WHERE game_id=? AND revision=?', (game_id, revision))
                    rows = list(stage['blocks'].values())
                    for offset in range(0, len(rows), 500):
                        batch = rows[offset:offset + 500]
                        conn.executemany('INSERT INTO reading_blocks VALUES(?,?,?,?,?)', [
                            (game_id, revision, row['id'], row['speaker'], row['signature']) for row in batch])
                        seen = [(game_id, revision, row['id'], game_id, row['id'], row['signature'])
                                for row in batch if row.get('seen')]
                        if seen:
                            conn.executemany("""INSERT OR IGNORE INTO reading_seen
                                SELECT ?,?,?,'engine' WHERE NOT EXISTS (
                                    SELECT 1 FROM reading_blocks
                                    WHERE game_id=? AND block_id=? AND signature<>?)""", seen)
                        direct = [(game_id, revision, row['id']) for row in batch if row['id'] in stage['direct']]
                        if direct:
                            conn.executemany("INSERT OR IGNORE INTO reading_seen VALUES(?,?,?,'direct')", direct)
                    status = 'ready' if stage['total'] else 'unsupported'
                    conn.execute('INSERT INTO reading_state VALUES(?,?,?,?) ON CONFLICT(game_id) DO UPDATE SET revision=excluded.revision,status=excluded.status,updated_at=excluded.updated_at',
                                 (game_id, revision, status, time.time()))
                    self.staging.pop(key)
        with self.lock:
            self.pending.add(game_id)
        self.flush()
