"""Player-record queries use explicit installation identities, never library tables."""
from datetime import date, timedelta
from core import logging as journal
from core.player_records import READING_BATCH_SIZE


class RecordQueries:
    def __init__(self, cache):
        self.cache = cache

    def delete(self, game_ids):
        with self.cache.transaction() as conn:
            for game_id in game_ids:
                with journal.cleanup_stage('records.play_days', game_id=game_id):
                    conn.execute('DELETE FROM play_days WHERE session_id IN (SELECT id FROM play_sessions WHERE game_id=?)', (game_id,))
                for table in ('play_sessions', 'reading_state', 'reading_catalog_size'):
                    with journal.cleanup_stage('records.' + table, game_id=game_id):
                        conn.execute('DELETE FROM ' + table + ' WHERE game_id=?', (game_id,))
        for game_id in game_ids:
            for table in ('reading_blocks', 'reading_seen'):
                with journal.cleanup_stage('records.' + table, game_id=game_id):
                    while True:
                        with self.cache.transaction() as conn:
                            removed = conn.execute(f'DELETE FROM {table} WHERE rowid IN '
                                f'(SELECT rowid FROM {table} WHERE game_id=? LIMIT ?)',
                                (game_id, READING_BATCH_SIZE)).rowcount
                        if removed < READING_BATCH_SIZE:
                            break

    def mark_stale(self, game_id):
        with self.cache.transaction() as conn:
            conn.execute("UPDATE reading_state SET status='pending' WHERE game_id=?", (game_id,))

    def playtime_summary(self, game_ids):
        if not game_ids:
            return []
        placeholders = ','.join('?' for _ in game_ids)
        with self.cache.connection() as conn:
            rows = conn.execute('SELECT game_id,SUM(seconds),MAX(last_at) FROM play_sessions '
                                'WHERE game_id IN (' + placeholders + ') GROUP BY game_id', game_ids).fetchall()
        return [dict(zip(('game_id', 'total_seconds', 'last_at'), row)) for row in rows]

    def playtime(self, versions, game_id='', *, offset=0, limit=50):
        ids = [v['game_id'] for v in versions]
        placeholders = ','.join('?' for _ in ids) or 'NULL'
        today = date.today()
        first_day = today - timedelta(days=29)
        with self.cache.connection() as conn:
            base = ' FROM play_sessions s WHERE s.game_id IN ('+placeholders+')'
            total, first, last, count = conn.execute('SELECT COALESCE(SUM(seconds),0),COALESCE(MIN(started_at),0),COALESCE(MAX(last_at),0),COUNT(*)'+base, ids).fetchone()
            selected = conn.execute('SELECT COALESCE(SUM(seconds),0)'+base+' AND s.game_id=?', [*ids, game_id]).fetchone()[0]
            rows = conn.execute('SELECT s.id,s.game_id,s.started_at,s.last_at,s.seconds,s.ended,s.version'+base+' ORDER BY started_at DESC LIMIT ? OFFSET ?', [*ids, limit, offset]).fetchall()
            days = conn.execute('SELECT day,SUM(d.seconds) FROM play_days d JOIN play_sessions s ON d.session_id=s.id '
                                'WHERE s.game_id IN ('+placeholders+') AND d.day>=? AND d.day<=? '
                                'GROUP BY day ORDER BY day', [*ids, first_day.isoformat(), today.isoformat()]).fetchall()
        removed = {v['game_id']:v['removed'] for v in versions}
        return {'total_seconds':total,'version_seconds':selected,'first_at':first,'last_at':last,'session_count':count,
                'sessions':[{**dict(zip(('id','game_id','started_at','last_at','seconds','ended','version'),row)),
                             'removed':removed[row[1]]} for row in rows],
                'days':[{'day':day,'seconds':seconds} for day,seconds in days]}

    def reading(self, versions, game_id):
        ids = [v['game_id'] for v in versions]
        placeholders = ','.join('?' for _ in ids) or 'NULL'
        with self.cache.connection() as conn:
            state = conn.execute('SELECT revision,status,updated_at FROM reading_state WHERE game_id=?', (game_id,)).fetchone()
            if not state:
                version = next(v for v in versions if v['game_id'] == game_id)
                return {'status':'pending' if version['engine'] == 'renpy' else 'unsupported',
                        'read':0,'total':0,'percent':0.0,'inherited':0,'updated_at':0}
            revision,status,updated = state
            if status == 'pending':
                return {'status':status,'read':0,'total':0,'percent':0.0,'inherited':0,'updated_at':updated}
            # Aggregate before crossing the storage service boundary. A detail
            # page needs counts, not every dialogue block in a large game.
            # Deduplicate donors across installations and old content revisions;
            # directly read blocks must not also count as inherited.
            total, direct, read = conn.execute('''
                WITH direct AS (
                    SELECT DISTINCT b.block_id
                    FROM reading_blocks b JOIN reading_seen s USING(game_id,revision,block_id)
                    WHERE b.game_id=? AND b.revision=?
                ), covered AS (
                    SELECT block_id FROM direct
                    UNION
                    SELECT target.block_id
                    FROM reading_blocks b JOIN reading_seen s USING(game_id,revision,block_id)
                    JOIN reading_blocks target ON target.block_id=b.block_id
                        AND target.speaker=b.speaker AND target.signature=b.signature
                    WHERE b.game_id IN (''' + placeholders + ''') AND (b.game_id<>? OR b.revision<>?)
                        AND target.game_id=? AND target.revision=?
                )
                SELECT (SELECT COUNT(*) FROM reading_blocks WHERE game_id=? AND revision=?),
                       (SELECT COUNT(*) FROM direct), (SELECT COUNT(*) FROM covered)
            ''', [game_id,revision,*ids,game_id,revision,game_id,revision,game_id,revision]).fetchone()
        inherited = read - direct
        return {'status':status if total or status != 'ready' else 'unsupported','read':read,'total':total,
                'percent':read*100.0/total if total else 0.0,'inherited':inherited,'updated_at':updated}
