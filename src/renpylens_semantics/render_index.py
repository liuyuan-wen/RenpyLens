"""Small independently published render records, also readable by Ren'Py 7."""
from collections import OrderedDict
from copy import deepcopy
import json
import os
import re
from threading import Condition, RLock, Thread

from .guest_cache import _open_binary_read, guest_io_path
from .story_identity import digest, speaker_slot, translation_id


def read_record(path):
    try:
        # The open resolves the filename itself. Walking the path first on
        # Windows is especially slow for future entries that do not exist yet.
        with _open_binary_read(guest_io_path(path, resolve=False)) as stream:
            value = json.loads(stream.read().decode('utf-8'))
    except (IOError, OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


class RenderIndex(object):
    def __init__(self, root, scope):
        self.scope = tuple(scope)
        game = os.path.join(root, digest(scope[0])[:32])
        self.directory = os.path.join(game, digest(list(scope[1:]))[:32])
        self.manual_directory = os.path.join(game, 'manual', digest(list(scope[1:3])))
        self.epoch_paths = [os.path.join(game, 'clear.json'),
                            os.path.join(game, 'clear-' + digest(scope[1]) + '.json')]
        self._records = OrderedDict()
        self._lock = RLock()

    @staticmethod
    def _stamp(path):
        try:
            stat = os.stat(guest_io_path(path, resolve=False))
        except OSError:
            return None
        return (stat.st_ino, stat.st_size, getattr(stat, 'st_mtime_ns', stat.st_mtime),
                getattr(stat, 'st_ctime_ns', stat.st_ctime))

    def _read_file(self, path):
        return read_record(path)

    def _read(self, path):
        # Record files are independently published. Do not make a current-page
        # hit wait for disk I/O on a different record in a background sweep.
        stamp = self._stamp(path)
        with self._lock:
            cached = self._records.get(path)
            if cached is not None and cached[0] == stamp:
                self._records.pop(path)
                self._records[path] = cached
                return cached[1]
        value = self._read_file(path) if stamp is not None else None
        stable = stamp == self._stamp(path) and (value is not None or stamp is None)
        with self._lock:
            # A concurrent reader may already have published a newer version.
            # An unstable read must never become a hit on the next lookup.
            if stable and self._records.get(path) is cached:
                self._records[path] = (stamp, value)
                if len(self._records) > 512:
                    self._records.popitem(last=False)
        return value

    def epoch(self):
        return [(self._read(path) or {}).get('generation', '') for path in self.epoch_paths]

    def path(self, identity, manual=False):
        if not re.match(r'^[0-9a-f]{64}$', identity):
            raise ValueError('Invalid render index identity')
        return os.path.join(self.manual_directory if manual else self.directory, identity[:2], identity[2:] + '.json')

    def get(self, identity, clear_epoch=None, read=None):
        row = (read or self._read)(self.path(identity))
        if row and row.get('id') == identity and (row.get('is_manual') or
                row.get('clear_epoch', ['', '']) == (self.epoch() if clear_epoch is None else clear_epoch)):
            return deepcopy(row)

    def manual(self, key, read=None):
        row = (read or self._read)(self.path(key, manual=True))
        if row and row.get('story_key') == key and row.get('is_manual'):
            return deepcopy(row)

    def story(self, key, clear_epoch=None, read=None):
        if key:
            row = self.manual(key, read) or self.get(translation_id(self.scope, key), clear_epoch, read)
            name = self.manual(speaker_slot(key), read) if row and row.get('speaker') else None
            if name:
                label = dict(row['speaker'], translation=name['translation'])
                return dict(row,speaker=label,speaker_translation=name['translation'])
            return row

    def interface(self, key, clear_epoch=None):
        return self.get(digest(['interface', key]), clear_epoch)

    def names_path(self):
        return os.path.join(self.directory, 'names.json')

    def names(self, read=None):
        row = (read or self._read)(self.names_path()) or {}
        return deepcopy(row.get('labels', {})) if tuple(row.get('scope', ())) == self.scope else {}


class RenderIndexReader(object):
    """Keep snapshots warm and allow a visible slot to read through once."""

    def __init__(self, index, epoch, interval=.2):
        self.index, self.scope, self.interval = index, index.scope, interval
        self._wake = Condition()
        self._queries = OrderedDict()
        self._generation = 0
        self._closed = False
        self._refresh = True
        self.snapshot = (0, tuple(epoch), {})
        self.worker = Thread(target=self._run, name='renpylens-render-index')
        self.worker.daemon = True
        self.worker.start()

    def close(self):
        with self._wake:
            self._closed = True
            self._wake.notify()

    def invalidate(self, epoch=None):
        with self._wake:
            revision, current_epoch, _ = self.snapshot
            self.snapshot = (revision + 1, tuple(epoch) if epoch is not None else current_epoch, {})
            self._generation += 1
            for key in self._queries:
                self._queries[key] = False
            self._refresh = True
            self._wake.notify()

    def prewarm(self, scope, epoch, keys):
        # The control socket only supplies hints. Read the already-published
        # slots on that thread, never accepting text or paths from the wire.
        if not isinstance(keys, list) or not 0 < len(keys) <= 64:
            return False
        epoch = tuple(epoch)
        with self._wake:
            if self._closed or tuple(scope) != self.scope or epoch != self.snapshot[1]:
                return False
            generation, before = self._generation, self.snapshot[2]
        hits = {}
        for key in keys:
            row = self.index.story(key, list(epoch))
            if row:
                hits[('story', key)] = row
        if not hits or tuple(self.index.epoch()) != epoch:
            return False
        with self._wake:
            revision, current, previous = self.snapshot
            if self._closed or generation != self._generation or current != epoch:
                return False
            merged = dict(previous)
            visible = False
            for slot, row in hits.items():
                if previous.get(slot) is not before.get(slot):
                    continue
                if slot in self._queries:
                    visible |= previous.get(slot) != row
                    self._queries.pop(slot)
                self._queries[slot] = True
                merged[slot] = row
                if len(self._queries) > 512:
                    merged.pop(self._queries.popitem(last=False)[0], None)
            # A newly prefetched future page doesn't invalidate visible widgets.
            self.snapshot = (revision + int(visible), epoch, merged)
            return True

    def _request(self, method, identity=None, immediate=False, once=True):
        key = (method, identity)
        with self._wake:
            if key in self._queries:
                self._queries[key] = self._queries.pop(key)
            else:
                self._queries[key] = False
                if len(self._queries) > 512:
                    self._queries.popitem(last=False)
                self._refresh = True
                self._wake.notify()
            _, epoch, rows = self.snapshot
            cached = rows.get(key)
            if cached is not None or not immediate or (once and self._queries[key]) or self._closed:
                return cached
            self._queries[key] = True
            generation = self._generation
        # Active slots can read their own records without waiting for a scan
        # of previous pages or checking either marker on the game thread.
        def read(path):
            return self.index._read_file(path) if self.index._stamp(path) is not None else None
        if method == 'story':
            row = self.index.story(identity, list(epoch), read)
        elif method == 'get':
            row = self.index.get(identity, list(epoch), read)
        elif method == 'names':
            row = self.index.names(read)
        else:
            row = self.index.manual(identity, read)
        with self._wake:
            revision, current_epoch, rows = self.snapshot
            if self._closed or generation != self._generation or current_epoch != epoch:
                return None
            if key in rows:
                return rows[key]
            if row and key in self._queries:
                merged = dict(rows)
                merged[key] = row
                self.snapshot = (revision, epoch, merged)
            return row

    def epoch(self):
        return list(self.snapshot[1])

    def story(self, key, immediate=False, once=False):
        return self._request('story', key, immediate, once)

    def interface(self, key, immediate=False):
        return self._request('get', digest(['interface', key]), immediate)

    def manual(self, key, immediate=False):
        return self._request('manual', key, immediate)

    def names(self, immediate=True):
        # One published catalogue, never a database or directory scan. The
        # same once-per-invalidation budget as an active record applies.
        return self._request('names', immediate=immediate) or {}

    def _run(self):
        index = self.index
        while True:
            with self._wake:
                if not self._refresh and not self._closed:
                    self._wake.wait(self.interval)
                if self._closed:
                    return
                self._refresh = False
                generation, queries = self._generation, tuple(self._queries)
            epoch = tuple(index.epoch())
            with self._wake:
                if self._closed or generation != self._generation:
                    continue
                revision, previous, _ = self.snapshot
                if epoch != previous:
                    self.snapshot = (revision + 1, epoch, {})
                    for key in self._queries:
                        self._queries[key] = False
                before = self.snapshot[2]
            rows = {}
            for method, key in queries:
                if self._closed or generation != self._generation:
                    break
                if method in ('get', 'story'):
                    row = getattr(index, method)(key, list(epoch))
                elif method == 'names':
                    row = index.names()
                else:
                    row = index.manual(key)
                if row:
                    rows[(method, key)] = row
            if tuple(index.epoch()) != epoch:
                with self._wake:
                    self._refresh = True
                continue
            with self._wake:
                if self._closed or generation != self._generation:
                    continue
                revision, _, previous = self.snapshot
                if previous is not before:
                    # A page may have read the same slot while this sweep
                    # was in progress. Keep that newer value for this sweep.
                    rows.update((key, row) for key, row in previous.items()
                                if key in self._queries and row is not before.get(key))
                if rows != previous:
                    self.snapshot = (revision + 1, epoch, rows)
