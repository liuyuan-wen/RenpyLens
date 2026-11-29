"""JSON storage client. Connections and cursors remain in the storage provider."""
from __future__ import annotations
from collections.abc import Mapping


class Record(Mapping):
    def __init__(self, columns, values):
        self.columns, self.values = columns, values
    def __getitem__(self, key):
        return self.values[key if isinstance(key, int) else self.columns.index(key)]
    def __iter__(self):
        return iter(self.columns)
    def __len__(self):
        return len(self.columns)


class StorageClient:
    def __init__(self, service):
        self.service = service
    def connect(self):
        return Connection(self.service, self.service.call('open')['connection'])


class Connection:
    def __init__(self, service, handle):
        self.service, self.handle, self.row_factory = service, handle, None
        self.closed = False
    def call(self, method, **params):
        if self.closed:
            raise RuntimeError('Storage connection is closed')
        return self.service.call(method, {'connection':self.handle, **params})
    def execute(self, statement, parameters=()):
        return Cursor(self, self.call('execute', statement=statement, parameters=list(parameters), many=False))
    def executemany(self, statement, parameters):
        return Cursor(self, self.call('execute', statement=statement, parameters=[list(row) for row in parameters], many=True))
    def commit(self):
        self.call('commit')
    def rollback(self):
        self.call('rollback')
    def close(self):
        if not self.closed:
            try: self.call('close')
            finally: self.closed = True
    def __enter__(self):
        return self
    def __exit__(self, kind, value, traceback):
        self.rollback() if kind else self.commit()


class Cursor:
    def __init__(self, connection, result):
        self.connection, self.handle = connection, result['cursor']
        self.rowcount, self.lastrowid = result['rowcount'], result['lastrowid']
        self.columns = result['columns']
        self.done = not bool(self.columns)
    def close(self):
        if not self.done:
            self.done = True
            if not self.connection.closed:
                self.connection.call('cursor.close', cursor=self.handle)
    def __del__(self):
        # Match sqlite3 cursor ownership: abandoned read cursors must not keep
        # database locks alive until the entire plugin generation is stopped.
        try: self.close()
        except Exception: pass
    def fetchmany(self, size=2000):
        if self.done: return []
        result = self.connection.call('fetch', cursor=self.handle, limit=size)
        self.done = result['done']
        return [Record(self.columns, row) if self.connection.row_factory else row for row in result['rows']]
    def fetchone(self):
        rows = self.fetchmany(1)
        return rows[0] if rows else None
    def fetchall(self):
        rows = []
        while not self.done: rows.extend(self.fetchmany())
        return rows
    def __iter__(self):
        while not self.done:
            yield from self.fetchmany()
