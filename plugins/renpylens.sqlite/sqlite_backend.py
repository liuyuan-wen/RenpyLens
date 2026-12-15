"""Default SQLite implementation of the public storage connection protocol."""
from __future__ import annotations
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import re
import secrets
import sqlite3
import threading
import time
from core import logging as journal
from core.sqlite_journal import SQLiteJournal
from contextlib import contextmanager, closing

from renpylens_sdk.contracts import ServiceError, call_identity, call_cancelled


# The authorizer reports only BEGIN, without its SQLite transaction mode.
_SQL_TRIVIA = r"(?:[ \t\r\n\f\ufeff]|--[^\n]*\n|/\*(?>.*?\*/))"
_WRITE_BEGIN = re.compile(
    rf"(?:{_SQL_TRIVIA}|;)*BEGIN{_SQL_TRIVIA}+(?:IMMEDIATE|EXCLUSIVE)\b",
    re.IGNORECASE | re.ASCII | re.DOTALL,
)
_LOCAL_PRAGMAS_WITH_ARGUMENT = frozenset({
    'table_info', 'table_xinfo', 'index_list', 'index_info', 'index_xinfo',
    'foreign_key_list', 'foreign_key_check', 'integrity_check', 'quick_check',
    'busy_timeout', 'cache_size', 'query_only',
})


class SQLiteBackend(SQLiteJournal):
    SLOW_OPERATION_MS = 50

    def __init__(self, path):
        super().__init__(path)
        self.connections, self.cursors = {}, {}
        self._syncing = 0
        self._closer = None
        self._retiring = set()
        self._stats = dict(operation_count=0, transaction_count=0, lock_wait_ms=0.0,
                           total_lock_wait_ms=0.0, max_lock_wait_ms=0.0)
        from .storage_snapshot import Snapshots
        self.snapshots = Snapshots(self)

    def open(self, params):
        handle = secrets.token_urlsafe(24)
        with self.lock:
            if not self._maintenance_open:
                raise ServiceError('STORAGE_UNAVAILABLE', 'Storage is closing or replacing its database')
        with self.storage_errors():
            connection = self._connect_sqlite()
        with self.lock:
            if not self._maintenance_open:
                connection.close()
                raise ServiceError('STORAGE_UNAVAILABLE', 'Storage is closing or replacing its database')
            self.connections[handle] = (call_identity.get(), connection, threading.RLock())
        return {'connection':handle}

    @contextmanager
    def connection(self, handle, operation='connection', *, details=None):
        with self.lock:
            entry = self.connections.get(handle)
        if entry is None:
            raise ServiceError('RESOURCE_EXPIRED', 'Storage connection has been closed')
        owner, connection, lock = entry
        if owner != call_identity.get():
            raise ServiceError('RESOURCE_OWNER', 'Storage connection belongs to another plugin generation')
        # Never hold the registry lock while waiting for SQLite or another connection.
        started = time.perf_counter()
        acquired = started
        try:
            with lock:
                acquired = time.perf_counter()
                yield connection
        finally:
            finished = time.perf_counter()
            wait = (acquired - started) * 1000
            with self.lock:
                stats = self._stats
                stats['operation_count'] += 1
                stats['lock_wait_ms'] = wait
                stats['total_lock_wait_ms'] += wait
                stats['max_lock_wait_ms'] = max(stats['max_lock_wait_ms'], wait)
            elapsed = (finished - started) * 1000
            if elapsed > self.SLOW_OPERATION_MS:
                journal.emit('storage', 'sqlite.operation_slow', operation=operation,
                             lock_wait_ms=round(wait, 3), duration_ms=round(elapsed, 3),
                             thread=threading.current_thread().name, **(details or {}))

    def statistics(self):
        """In-memory totals since backend creation; reading them never opens SQLite."""
        with self.lock:
            return dict(self._stats)

    def execute(self, params):
        timing = {}
        with self.connection(params['connection'], 'execute', details=timing) as connection, self.storage_errors(), self.cancellable(connection):
            execute = connection.executemany if params['many'] else connection.execute
            was_active = connection.in_transaction
            denied = False
            wal_guarded = False
            has_write = False
            transaction_end = None
            checkpoint_due = False
            with self.lock:
                continuing_write = params['connection'] in self._write_transactions
                limit = self._checkpoint_blocked and not continuing_write
            def authorize(action, first, second, *_):
                nonlocal denied, wal_guarded, has_write, transaction_end
                writing = action in (sqlite3.SQLITE_INSERT, sqlite3.SQLITE_UPDATE, sqlite3.SQLITE_DELETE)
                if action == sqlite3.SQLITE_TRANSACTION:
                    if first == 'BEGIN' and not was_active:
                        # These modes already own the SQLite writer lock before any DML.
                        writing = _WRITE_BEGIN.match(params['statement']) is not None
                    elif first in ('COMMIT', 'ROLLBACK'):
                        transaction_end = first
                has_write |= writing
                if writing and limit:
                    denied = True
                    return sqlite3.SQLITE_DENY
                # SQLite <=3.51.2 has a WAL-reset race between a writer and a
                # concurrent checkpoint. Admit new writers through this gate.
                # Existing write transactions exclude maintenance and must be
                # free to finish while another admitted writer waits in SQLite.
                pragma_write = False
                if action == sqlite3.SQLITE_PRAGMA:
                    name = first.lower()
                    pragma_write = name == 'wal_checkpoint' or (
                        second is not None and name not in _LOCAL_PRAGMAS_WITH_ARGUMENT)
                if (writing or pragma_write) and not (wal_guarded or continuing_write):
                    requested = time.perf_counter()
                    self._checkpoint_lock.acquire()
                    timing['checkpoint_wait_ms'] = round((time.perf_counter()-requested)*1000, 3)
                    wal_guarded = True
                return sqlite3.SQLITE_OK
            # Installing the authorizer also invalidates SQLite's cached plans,
            # so a reused prepared write cannot escape the gate/backpressure.
            connection.set_authorizer(authorize)
            try:
                cursor = execute(params['statement'], params['parameters'])
            except sqlite3.DatabaseError:
                if denied:
                    raise ServiceError('STORAGE_UNAVAILABLE', 'Storage checkpoint is waiting for an active reader') from None
                raise
            finally:
                timing['writes'] = has_write
                with self.lock:
                    if connection.in_transaction and has_write:
                        self._write_transactions.add(params['connection'])
                    elif not connection.in_transaction:
                        checkpoint_due = has_write or (transaction_end == 'COMMIT' and
                            params['connection'] in self._write_transactions)
                        self._write_transactions.discard(params['connection'])
                connection.set_authorizer(None)
                if wal_guarded:
                    self._checkpoint_lock.release()
                if checkpoint_due:
                    self._request_checkpoint()
                # Count real transaction starts, including explicit BEGIN and a
                # partially successful executemany. Empty commits count as zero.
                if not was_active and connection.in_transaction:
                    with self.lock:
                        self._stats['transaction_count'] += 1
            handle = secrets.token_urlsafe(24)
            result = {'cursor':handle,'rowcount':cursor.rowcount,'lastrowid':cursor.lastrowid,
                    'columns':[column[0] for column in cursor.description or []]}
            if cursor.description:
                with self.lock: self.cursors[handle] = (params['connection'], cursor)
            else:
                cursor.close()
            return result

    @contextmanager
    def storage_errors(self):
        # The public connection service transports ServiceError codes across
        # processes. Keep row failures distinguishable from database failures.
        try:
            yield
        except (sqlite3.IntegrityError, sqlite3.DataError, UnicodeError, OverflowError) as error:
            raise ServiceError('STORAGE_ROW_INVALID', str(error)) from error
        except sqlite3.OperationalError as error:
            raise ServiceError('STORAGE_UNAVAILABLE', str(error)) from error

    @contextmanager
    def cancellable(self, connection):
        cancelled = call_cancelled.get()
        if cancelled is not None:
            connection.set_progress_handler(lambda: int(cancelled.is_set()), 1000)
        try:
            yield
        except sqlite3.OperationalError as error:
            if cancelled is not None and cancelled.is_set():
                raise ServiceError('CANCELLED', 'Storage request cancelled') from error
            raise
        finally:
            if cancelled is not None: connection.set_progress_handler(None, 0)

    def close_cursor(self, params):
        with self.connection(params['connection'], 'close_cursor') as connection, self.cancellable(connection):
            with self.lock:
                entry = self.cursors.get(params['cursor'])
                if entry is None: return None
                if entry[0] != params['connection']:
                    raise ServiceError('RESOURCE_OWNER', 'Cursor belongs to a different connection')
                self.cursors.pop(params['cursor'])
            entry[1].close()

    def fetch(self, params):
        with self.connection(params['connection'], 'fetch') as connection, self.cancellable(connection):
            with self.lock:
                entry = self.cursors.get(params['cursor'])
            if entry is None:
                raise ServiceError('RESOURCE_EXPIRED', 'Storage cursor has been closed')
            owner, cursor = entry
            if owner != params['connection']:
                raise ServiceError('RESOURCE_OWNER', 'Cursor belongs to a different connection')
            rows = cursor.fetchmany(params['limit'])
            done = len(rows) < params['limit']
            if done:
                cursor.close()
                with self.lock: del self.cursors[params['cursor']]
            return {'rows':[list(row) for row in rows], 'done':done}

    def commit(self, params):
        started = time.perf_counter_ns()
        changed, status, commit_ms = False, 'failed', 0
        try:
            with self.connection(params['connection'], 'commit') as connection, self.storage_errors():
                with self.lock:
                    changed = params['connection'] in self._write_transactions
                    if changed:
                        self._syncing += 1
                committing = time.perf_counter_ns()
                try:
                    connection.commit()
                finally:
                    commit_ms = (time.perf_counter_ns()-committing)/1e6
                    if changed:
                        with self.lock:
                            self._syncing -= 1
                with self.lock:
                    self._write_transactions.discard(params['connection'])
            status = 'done'
        finally:
            journal.emit('storage', 'storage.commit_timing', changed=changed, status=status,
                checkpoint_wait_ms=0, commit_ms=round(commit_ms,3),
                duration_ms=round((time.perf_counter_ns()-started)/1e6, 3))
        if changed:
            self._request_checkpoint()

    def rollback(self, params):
        with self.connection(params['connection'], 'rollback') as connection:
            connection.rollback()
            with self.lock:
                self._write_transactions.discard(params['connection'])

    def backup(self, params):
        suffix = params['suffix']
        if not suffix.startswith('.') or '/' in suffix or '\\' in suffix:
            raise ValueError('Invalid backup suffix')
        if Path(self.path + suffix).exists():
            return
        with self.connection(params['connection'], 'backup') as connection, closing(sqlite3.connect(self.path + suffix)) as destination:
            connection.backup(destination)

    def close_connection(self, params):
        with self.connection(params['connection'], 'close_connection') as connection:
            with self.lock:
                self.connections.pop(params['connection'])
                cursors = [cursor for owner, cursor in self.cursors.values() if owner == params['connection']]
                self.cursors = {handle:entry for handle,entry in self.cursors.items() if entry[0] != params['connection']}
            for cursor in cursors: cursor.close()
            # A Windows file close can stall behind another handle's FULL
            # flush. Retire idle handles off the RPC lane only during that
            # overlap. Cursors and rollback must always finish synchronously.
            with self.lock:
                self._write_transactions.discard(params['connection'])
                defer = (self._syncing and self._maintenance_open
                         and len(self._retiring) < 32 and not connection.in_transaction)
                if defer:
                    if self._closer is None:
                        self._closer = ThreadPoolExecutor(1, thread_name_prefix='sqlite-retire')
                    task = self._closer.submit(connection.close)
                    self._retiring.add(task)
                    task.add_done_callback(self._retired)
            if not defer:
                connection.close()
        if self._checkpoint_blocked:
            self._request_checkpoint()

    def _retired(self, task):
        with self.lock:
            self._retiring.discard(task)
        if error := task.exception():
            journal.exception('storage', 'sqlite.close_failed', error)

    def close_journal(self):
        # Snapshot replacement must not race an outstanding file handle.
        with self.lock:
            self._maintenance_open = False
            closer, self._closer = self._closer, None
        if closer:
            closer.shutdown(wait=True)
        super().close_journal()

    def close(self):
        # Stop maintenance before closing snapshot readers or replacing storage.
        self.close_journal()
        self.snapshots.close()
        with self.lock:
            entries, self.connections = list(self.connections.values()), {}
            self.cursors.clear()
        for _, connection, lock in entries:
            with lock: connection.close()

    def revoke(self, identity):
        with self.lock:
            entries = {handle:entry for handle,entry in self.connections.items() if entry[0] == identity}
            for handle in entries: self.connections.pop(handle)
            self.cursors = {handle:entry for handle,entry in self.cursors.items() if entry[0] not in entries}
        for _,connection,lock in entries.values():
            with lock: connection.close()
        with self.lock:
            self._write_transactions.difference_update(entries)
        self.snapshots.revoke(identity)

    def handlers(self):
        return {'open':self.open,'execute':self.execute,'fetch':self.fetch,
                'commit':self.commit,'rollback':self.rollback,'backup':self.backup,'close':self.close_connection,
                'cursor.close':self.close_cursor,
                **self.snapshots.handlers()}
