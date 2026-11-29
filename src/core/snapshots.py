"""Temporary disk snapshots with bounded batch reads and ID lookups."""
import json
import sqlite3
import tempfile
import uuid
from pathlib import Path
from threading import RLock


class JsonSnapshot:
    def __init__(self, rows=()):
        self._directory = tempfile.TemporaryDirectory(prefix="renpylens-snapshot-")
        self._db = sqlite3.connect(str(Path(self._directory.name)/"texts.db"), check_same_thread=False)
        self._db.execute("PRAGMA journal_mode=MEMORY")
        self._db.execute("PRAGMA synchronous=OFF")
        self._db.execute("CREATE TABLE texts(position INTEGER PRIMARY KEY, id TEXT UNIQUE, source TEXT, payload TEXT)")
        self._lock = RLock()
        self.extend(rows)

    def extend(self, rows):
        batch = []
        for row in rows:
            identity, source = self.keys(row)
            batch.append((identity, source, json.dumps(row, ensure_ascii=False)))
            if len(batch) == 2000:
                self._insert(batch)
                batch.clear()
        self._insert(batch)

    def keys(self, row):
        return None, None

    def _insert(self, batch):
        with self._lock, self._db:
            self._db.executemany("INSERT OR IGNORE INTO texts(id,source,payload) VALUES(?,?,?)", batch)

    def __len__(self):
        with self._lock:
            return self._db.execute("SELECT COUNT(*) FROM texts").fetchone()[0]

    def read(self, offset=0, limit=2000):
        if offset < 0 or not 1 <= limit <= 2000:
            raise ValueError("Invalid text page")
        with self._lock:
            rows = self._db.execute("SELECT payload FROM texts ORDER BY position LIMIT ? OFFSET ?", (limit, offset)).fetchall()
        return [json.loads(row[0]) for row in rows]

    def get(self, identity):
        with self._lock:
            row = self._db.execute("SELECT payload FROM texts WHERE id=?", (identity,)).fetchone()
        return json.loads(row[0]) if row else None

    def __contains__(self, source):
        with self._lock:
            return self._db.execute("SELECT 1 FROM texts WHERE source=?",(source,)).fetchone() is not None

    def __setitem__(self, source, row):
        self.extend([row])

    def __iter__(self):
        for offset in range(0, len(self), 2000):
            yield from self.read(offset)

    def __getitem__(self, key):
        if isinstance(key, slice):
            return self.read(key.start or 0, (key.stop or len(self))-(key.start or 0))
        return self.read(key, 1)[0]

    def close(self):
        self._db.close()
        self._directory.cleanup()


class TextSnapshot(JsonSnapshot):
    def keys(self, row):
        row.setdefault('id', uuid.uuid4().hex)
        return row['id'], row['source']
