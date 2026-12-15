"""Shared durable WAL lifetime for direct repositories and the SQLite service."""
from pathlib import Path
import sqlite3
import threading
import time

from core import logging as journal


class _RepositoryConnection(sqlite3.Connection):
    """A direct repository holds its writer lock through commit and close."""
    owner = None

    def close(self):
        owner, self.owner = self.owner, None
        changed = owner is not None and self.total_changes
        super().close()
        if changed:
            owner._request_checkpoint()


class SQLiteJournal:
    MAX_WAL_BYTES = 64 * 1024 * 1024

    def __init__(self, path, *, write_lock=None):
        self.path = str(path)
        Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.lock = threading.RLock()
        self._checkpoint_lock = write_lock if write_lock is not None else threading.RLock()
        self._write_transactions = set()
        self.open_journal()

    def _connect_sqlite(self, *, anchor=False, direct=False):
        connection = sqlite3.connect(self.path, timeout=30, check_same_thread=direct,
                                     factory=_RepositoryConnection if direct else sqlite3.Connection)
        try:
            if anchor:
                connection.execute('PRAGMA journal_mode=WAL').close()
            # These settings are connection-local. Let the maintenance worker
            # checkpoint instead of blocking COMMIT inside the writer lock.
            connection.execute('PRAGMA synchronous=FULL').close()
            connection.execute('PRAGMA wal_autocheckpoint=0').close()
            # The scheduler observes file length. Trim recycled space on WAL
            # reset so crossing the high-water mark once does not schedule
            # another checkpoint on every subsequent commit.
            connection.execute(f'PRAGMA journal_size_limit={self.MAX_WAL_BYTES // 2}').close()
            if anchor:
                # A journal-mode pragma alone does not attach this handle to WAL.
                connection.execute('SELECT name FROM sqlite_master LIMIT 1').fetchall()
                self._page_size = connection.execute('PRAGMA page_size').fetchone()[0]
            if direct:
                connection.owner = self
            return connection
        except BaseException:
            connection.close()
            raise

    def repository_connection(self):
        return self._connect_sqlite(direct=True)

    def open_journal(self):
        # Keep WAL open across short public connections. FULL retains durable
        # commits while readers can continue during an unrelated catalog write.
        self.journal = self._connect_sqlite(anchor=True)
        with self.lock:
            self._checkpoint_stop = threading.Event()
            self._checkpoint_due = threading.Event()
            self._checkpoint_thread = None
            self._checkpoint_blocked = False
            self._maintenance_open = True

    def close_journal(self):
        with self.lock:
            self._maintenance_open = False
            self._checkpoint_stop.set()
            self._checkpoint_due.set()
            thread = self._checkpoint_thread
        if thread is not None:
            thread.join()
        with self._checkpoint_lock:
            self.journal.close()

    def _request_checkpoint(self, *, force=False):
        # Old SQLite requires an application lock around PASSIVE to avoid a
        # WAL reset race. Taking it after every commit made ordinary writes
        # wait for a complete catalog checkpoint (seconds on Windows).
        # FULL commits are already durable in the WAL. Checkpoint only at the
        # high-water mark and let SQLite checkpoint on the last clean close.
        below_limit = False
        if not force:
            try:
                below_limit = Path(self.path + '-wal').stat().st_size < self.MAX_WAL_BYTES
            except FileNotFoundError:
                below_limit = True
        with self.lock:
            if not self._maintenance_open or below_limit and not self._checkpoint_blocked:
                return
            self._checkpoint_due.set()
            if self._checkpoint_thread is None:
                self._checkpoint_thread = threading.Thread(target=self._maintain_wal,
                    name='sqlite-checkpoint', daemon=True)
                self._checkpoint_thread.start()

    def _maintain_wal(self):
        retry = .25
        while not self._checkpoint_stop.is_set():
            self._checkpoint_due.wait()
            self._checkpoint_due.clear()
            # Coalesce adjacent commits, outside the foreground request.
            if self._checkpoint_stop.wait(.05):
                return
            started = time.perf_counter_ns()
            try:
                with self._checkpoint_lock:
                    if self._checkpoint_stop.is_set():
                        return
                    with self.lock:
                        writing = bool(self._write_transactions)
                    if not writing:
                        busy, pages, checkpointed = self.journal.execute('PRAGMA wal_checkpoint(PASSIVE)').fetchone()
                if writing:
                    if self._checkpoint_stop.wait(retry):
                        return
                    self._checkpoint_due.set()
                    continue
                remaining = max(0, pages-checkpointed)
                with self.lock:
                    self._checkpoint_blocked = remaining > 0 and pages*self._page_size >= self.MAX_WAL_BYTES
                    blocked = self._checkpoint_blocked
                journal.emit('storage', 'storage.checkpoint_timing', mode='passive',
                    busy=busy, log_pages=pages, checkpointed_pages=checkpointed,
                    backpressure=blocked, duration_ms=round((time.perf_counter_ns()-started)/1e6, 3))
                if not remaining:
                    retry = .25
                    continue
            except sqlite3.Error as error:
                journal.emit('storage', 'storage.checkpoint_timing', level='WARNING',
                    mode='passive', status='failed', error_code=type(error).__name__,
                    duration_ms=round((time.perf_counter_ns()-started)/1e6, 3))
            # Long readers are never interrupted. Bound new write transactions
            # at the high-water mark and retry without a busy loop.
            if self._checkpoint_stop.wait(retry):
                return
            retry = min(retry*2, 5)
            self._checkpoint_due.set()
