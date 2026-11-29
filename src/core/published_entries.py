"""Detached hot records: readers never enter a database transaction lock."""
from copy import deepcopy
from collections import deque
from itertools import count
from threading import RLock

_revisions=count(1)


class PublishedEntries(dict):
    def __init__(self, values=()):
        super().__init__()
        self.published = {}
        self._fingerprints = {}
        self._index_lock = RLock()
        self.revision=next(_revisions)
        self._floor=self.revision
        self._render_changes=deque()
        self.update(values)

    def touch(self, key):
        self.revision=next(_revisions)
        self._render_changes.append((self.revision,key))
        if len(self._render_changes)>4096:
            self._floor=self._render_changes.popleft()[0]

    def changes_since(self, revision):
        if revision<self._floor or revision>self.revision:return None
        return {key for version,key in tuple(self._render_changes) if version>revision}

    @staticmethod
    def renderable(row):
        return bool(row and row.get('translation') and (
            row.get('render_graph') and (row.get('render_visit') or row.get('pack_context')) or
            row.get('entry_type')=='interface' or
            not row.get('render_graph') and row.get('entry_type')=='dialogue' and row.get('fingerprint') and row.get('node_id')))

    def __setitem__(self, key, value):
        frozen = deepcopy(value)
        with self._index_lock:
            previous=self.published.get(key)
            fingerprint = frozen.get('fingerprint')
            old_fingerprint = (previous or {}).get('fingerprint')
            if fingerprint != old_fingerprint:
                self._remove_fingerprint(key, old_fingerprint)
                if fingerprint:
                    self._fingerprints.setdefault(fingerprint, set()).add(key)
            super().__setitem__(key, value)
            self.published[key] = frozen
        fields=('source','translation','is_manual','render_visit','render_graph','render_context','pack_context','typography','style_spans',
                'speaker','character_id','entry_type','node_id','choice_path','position','token_values',
                'display_prefix','display_suffix','version','_write_version','render_example','interface_names_checked')
        if (self.renderable(previous) or self.renderable(frozen)) and (
                previous is None or any(previous.get(name)!=frozen.get(name) for name in fields)):
            self.touch(key)

    def update(self, values=(), **kwargs):
        for key, value in dict(values, **kwargs).items():
            self[key] = value

    def matching_fingerprint(self, fingerprint):
        # A repository on another thread can invalidate a published entry.
        with self._index_lock:
            return {key: self[key] for key in self._fingerprints.get(fingerprint, ())}

    def _remove_fingerprint(self, key, fingerprint):
        if fingerprint:
            keys = self._fingerprints[fingerprint]
            keys.remove(key)
            if not keys:
                del self._fingerprints[fingerprint]

    def _unpublish(self, key):
        previous = self.published.pop(key, None)
        self._remove_fingerprint(key, (previous or {}).get('fingerprint'))
        if self.renderable(previous):
            self.touch(key)

    def pop(self, key, *default):
        with self._index_lock:
            self._unpublish(key)
            return super().pop(key, *default)

    def clear(self):
        with self._index_lock:
            self.published.clear()
            self._fingerprints.clear()
            self.invalidate_render_index()
            super().clear()

    def invalidate_render_index(self):
        self.revision=next(_revisions)
        self._floor=self.revision
        self._render_changes.clear()

    def __delitem__(self, key):
        with self._index_lock:
            self._unpublish(key)
            super().__delitem__(key)
