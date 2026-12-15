"""Paged, consistent database transfer used only while business writers are stopped."""
import base64
import hashlib
import json
import os
from pathlib import Path
import secrets
import threading
import sqlite3
from contextlib import closing

from renpylens_sdk.contracts import ServiceError, call_identity


def quote(name): return '"' + name.replace('"', '""') + '"'
def encode(value): return {'$bytes':base64.b64encode(value).decode()} if isinstance(value, bytes) else value
def decode(value): return base64.b64decode(value['$bytes'], validate=True) if isinstance(value, dict) else value
def digest(rows):
    result = hashlib.sha256()
    for row in rows:
        result.update(json.dumps(row, ensure_ascii=False, separators=(',',':'), allow_nan=False).encode('utf-8'))
        result.update(b'\n')
    return result.hexdigest()


class Snapshots:
    def __init__(self, backend):
        self.backend, self.exports, self.imports = backend, {}, {}
        self.lock = threading.RLock()

    def export_open(self, params):
        connection = sqlite3.connect(self.backend.path, check_same_thread=False)
        connection.execute('BEGIN')
        tables = []
        for name,sql in connection.execute("SELECT name,sql FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name"):
            columns = [{'name':row[1],'type':row[2],'nullable':not row[3],'default':row[4],'primary_key':row[5]}
                       for row in connection.execute('PRAGMA table_info('+quote(name)+')')]
            order = ','.join(quote(column['name']) for column in sorted(columns,key=lambda c:c['primary_key']) if column['primary_key']) or 'rowid'
            query = 'SELECT * FROM '+quote(name)+' ORDER BY '+order
            tables.append({'name':name,'columns':columns,'schema':sql,'order':order,
                'count':connection.execute('SELECT COUNT(*) FROM '+quote(name)).fetchone()[0],
                'digest':digest([encode(value) for value in row] for row in connection.execute(query))})
        schema = [sql for sql, in connection.execute("SELECT sql FROM sqlite_master WHERE type IN ('index','trigger','view') AND sql IS NOT NULL ORDER BY type,name")]
        handle = secrets.token_urlsafe(24)
        self.exports[handle] = (call_identity.get(), connection, tables)
        return {'snapshot':handle,'tables':tables,'schema':schema}

    def owned(self, values, handle):
        entry = values.get(handle)
        if entry is None: raise ServiceError('RESOURCE_EXPIRED', 'Storage transfer has ended')
        if entry[0] != call_identity.get(): raise ServiceError('RESOURCE_OWNER', 'Storage transfer belongs to another caller')
        return entry[1:]

    def export_read(self, params):
        connection,tables = self.owned(self.exports, params['snapshot'])
        table = next((table for table in tables if table['name'] == params['table']), None)
        if not table: raise ServiceError('INVALID_VALUE', 'Unknown snapshot table')
        rows = connection.execute('SELECT * FROM '+quote(table['name'])+' ORDER BY '+table['order']+' LIMIT ? OFFSET ?',
                                  (params['limit'],params['offset'])).fetchall()
        return [[encode(value) for value in row] for row in rows]

    def export_close(self, params):
        connection,_ = self.owned(self.exports, params['snapshot'])
        self.exports.pop(params['snapshot']); connection.close()

    def import_begin(self, params):
        if self.backend.connections: raise ServiceError('STORAGE_BUSY', 'Stop business writers before importing storage')
        handle = secrets.token_urlsafe(24)
        path = Path(self.backend.path + '.import-' + handle)
        connection = sqlite3.connect(path, check_same_thread=False)
        try:
            for table in params['tables']: connection.execute(table['schema'])
            self.imports[handle] = (call_identity.get(), connection, path, params)
            return {'transfer':handle}
        except Exception:
            connection.close(); path.unlink(missing_ok=True)
            raise

    def import_write(self, params):
        connection,_,metadata = self.owned(self.imports, params['transfer'])
        table = next((table for table in metadata['tables'] if table['name'] == params['table']), None)
        if not table: raise ServiceError('INVALID_VALUE', 'Unknown transfer table')
        rows = [[decode(value) for value in row] for row in params['rows']]
        connection.executemany('INSERT INTO '+quote(table['name'])+' VALUES('+','.join('?' for _ in table['columns'])+')', rows)

    def import_commit(self, params):
        connection,path,metadata = self.owned(self.imports, params['transfer'])
        for table in metadata['tables']:
            count = connection.execute('SELECT COUNT(*) FROM '+quote(table['name'])).fetchone()[0]
            rows = connection.execute('SELECT * FROM '+quote(table['name'])+' ORDER BY '+table['order'])
            if count != table['count'] or digest([encode(value) for value in row] for row in rows) != table['digest']:
                raise ServiceError('SNAPSHOT_MISMATCH', 'Imported storage does not match its source')
        for sql in metadata['schema']: connection.execute(sql)
        if connection.execute('PRAGMA integrity_check').fetchone()[0] != 'ok':
            raise ServiceError('SNAPSHOT_MISMATCH', 'Imported storage integrity check failed')
        connection.commit(); connection.close()
        self.backend.close_journal()
        try:
            if Path(self.backend.path).exists():
                with closing(sqlite3.connect(self.backend.path)) as original, closing(sqlite3.connect(self.backend.path + '.before-import')) as backup:
                    original.backup(backup)
                    original.execute('PRAGMA wal_checkpoint(TRUNCATE)')
                for suffix in ('-wal','-shm'): Path(self.backend.path + suffix).unlink(missing_ok=True)
            os.replace(path, self.backend.path)
        finally:
            self.backend.open_journal()
        self.imports.pop(params['transfer'])
        return {'verified':True}

    def import_abort(self, params):
        connection,path,_ = self.owned(self.imports, params['transfer'])
        self.imports.pop(params['transfer']); connection.close(); path.unlink(missing_ok=True)

    def close(self):
        for _,connection,_ in self.exports.values(): connection.close()
        for _,connection,path,_ in self.imports.values():
            connection.close(); path.unlink(missing_ok=True)
        self.exports.clear(); self.imports.clear()

    def revoke(self, identity):
        with self.lock:
            for handle,(owner,connection,_) in list(self.exports.items()):
                if owner == identity:
                    self.exports.pop(handle); connection.close()
            for handle,(owner,connection,path,_) in list(self.imports.items()):
                if owner == identity:
                    self.imports.pop(handle); connection.close(); path.unlink(missing_ok=True)

    def handlers(self):
        handlers = {'snapshot.open':self.export_open,'snapshot.read':self.export_read,'snapshot.close':self.export_close,
                'import.begin':self.import_begin,'import.write':self.import_write,
                'import.commit':self.import_commit,'import.abort':self.import_abort}
        def serialized(handler, params):
            with self.lock: return handler(params)
        return {name:(lambda params, handler=handler:serialized(handler, params)) for name,handler in handlers.items()}
