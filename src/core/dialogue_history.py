"""A bounded record of actual dialogue visits, independent of translation completion."""
from copy import deepcopy
from threading import RLock
import uuid
from core.dialogue_identity import canonical_line, context_line


class DialogueHistory:
    def __init__(self, limit=256):
        self.limit = limit
        self.rows = []
        self.cursor = -1
        self.rollback_pending = False
        self.complete = False
        self.epoch = uuid.uuid4().hex
        self._lock = RLock()

    def clear(self):
        with self._lock:
            self.rows.clear()
            self.cursor = -1
            self.rollback_pending = False
            self.complete = False
            self.epoch = uuid.uuid4().hex

    def rollback(self):
        with self._lock:
            self.rollback_pending = True

    @staticmethod
    def _signature(item):
        return tuple(item.get(key, '') for key in
                     ('node_id', 'what', 'who', 'character_id', 'display_text', 'entry_type'))

    @classmethod
    def _same_observation(cls, row, item):
        if cls._signature(row) == cls._signature(item):
            return True
        if not row.get('_native_only'):
            return False
        # A native backlog can supply an occurrence before its script metadata
        # is observed. The anchored visit keeps its ID when that metadata arrives.
        before, after = context_line(row), context_line(item)
        return (before[:3] == after[:3] and (not before[3] or before[3] == after[3])
                and bool(row.get('screen_text')) == bool(item.get('screen_text'))
                and all(not row.get(key) or row[key] == item.get(key) for key in ('node_id', 'location')))

    @staticmethod
    def _remember(row, key, value):
        if value and value not in row[key]:
            row[key].append(value)
            # Preserve the original identity and recent aliases created by replay.
            if len(row[key]) > 16:
                del row[key][1]

    def _select(self, index, item, visit, checkpoint):
        row = self.rows[index]
        row.update(deepcopy({k:v for k,v in item.items() if k != 'id'}))
        row['_native_only'] = False
        self._remember(row, '_visits', visit)
        self._remember(row, '_checkpoints', checkpoint)
        self.cursor = index
        return row['id']

    def continuation_id(self, parent, item):
        """Link a forecast to the actual continuation already recorded on replay."""
        with self._lock:
            index = next((i + 1 for i, row in enumerate(self.rows) if row['id'] == parent), len(self.rows))
            if index < len(self.rows):
                row = self.rows[index]
                if (row.get('node_id', '') == item.get('node_id', '')
                        and row.get('location') == item.get('location')
                        and canonical_line(row) == canonical_line(item)):
                    return row['id']

    def _parent_index(self, previous):
        if not previous or not previous.get('checkpoint'):
            return None
        return next((i for i in range(len(self.rows)-1,-1,-1)
            if previous['checkpoint'] in self.rows[i]['_checkpoints']
            and (not previous.get('native_id') or previous['native_id']==self.rows[i].get('_native_id'))
            and (not previous.get('text') or previous['text']==
                 self.rows[i].get('display_text',self.rows[i]['what']))),None)

    def observe(self, item, *, position=None, event_id=None):
        """Record a visible visit; native history anchors identify rollback/replay."""
        position = position or {}
        if not item.get('what'):
            # A captionless menu still has an exact native parent. Its earlier
            # selection belongs to the retained future, not the menu's prefix.
            with self._lock:
                parent=self._parent_index(position.get('previous'))
                if parent is not None:
                    self.cursor=parent
                    self.rollback_pending=False
            return
        item = deepcopy(item)
        visit = position.get('visit') or event_id
        checkpoint = position.get('checkpoint')
        with self._lock:
            rolling_back = self.rollback_pending or bool(position.get('rollback'))
            self.rollback_pending = False
            if visit:
                found = next((i for i, row in enumerate(self.rows) if visit in row['_visits']), None)
                if found is not None:
                    return self._select(found, item, visit, checkpoint)

            previous = position.get('previous')
            if previous and previous.get('checkpoint'):
                parent = self._parent_index(previous)
                if parent is not None:
                    following = parent + 1
                    while (following < len(self.rows) and following <= self.cursor
                           and self.rows[following].get('entry_type') == 'choice'):
                        following += 1
                    if following < len(self.rows) and self._same_observation(self.rows[following], item):
                        return self._select(following, item, visit, checkpoint)
                    self.cursor = following - 1
                elif rolling_back:
                    return self._restart_at(item, visit, checkpoint)
                elif self.rows:
                    self.rows.clear()
                    self.cursor = -1
                    self.complete = False
            elif rolling_back:
                return self._restart_at(item, visit, checkpoint)
            elif (item.get('entry_type') == 'choice' and self.cursor + 1 < len(self.rows)
                  and self._signature(self.rows[self.cursor + 1]) == self._signature(item)):
                return self._select(self.cursor + 1, item, visit, checkpoint)

            return self._append(item, visit, checkpoint)

    def _restart_at(self, item, visit, checkpoint):
        # Script nodes and text can repeat in loops. Without a known native
        # visit or parent anchor, they cannot identify a rollback destination.
        self.rows.clear()
        self.cursor = -1
        self.complete = False
        return self._append(item, visit, checkpoint)

    def _append(self, item, visit, checkpoint):
        del self.rows[self.cursor + 1:]
        self.rows.append({**item, 'id':item.get('id') or uuid.uuid4().hex, '_visits': [visit] if visit else [],
                          '_checkpoints': [checkpoint] if checkpoint else []})
        if len(self.rows) > self.limit:
            del self.rows[:-self.limit]
            self.complete = False
        self.cursor = len(self.rows) - 1
        return self.rows[-1]['id']

    def ingest_native(self, snapshot):
        """Replace the completed prefix using an engine-aligned, copied backlog."""
        if not snapshot or not snapshot.get('aligned'):
            return
        with self._lock:
            old = self.rows
            by_text={}
            for i,row in enumerate(old):
                by_text.setdefault((row.get('display_text') or row['what'],row.get('who','')),[]).append(i)
            used = set()
            rows = []
            match = None
            continuation = 0 if self.complete and snapshot.get('complete') else None
            for raw in snapshot.get('entries', ())[-self.limit:]:
                item = deepcopy(raw)
                checkpoint = item.pop('checkpoint', '')
                native = item.pop('native_id', '')
                candidates = [(i, old[i]) for i in by_text.get(
                    (item.get('display_text') or item['what'],item.get('who','')),()) if i not in used
                    and (not item.get('character_id') or not old[i].get('character_id')
                         or item['character_id'] == old[i]['character_id'])]
                match = next((i for i, row in candidates if native and native == row.get('_native_id')), None)
                if match is None:
                    # Replay can recreate HistoryEntry objects. Their checkpoint
                    # and ordered position after a known anchor still identify
                    # the occurrence, including repeated lines at one checkpoint.
                    match = next((i for i, row in candidates
                        if checkpoint and checkpoint in row['_checkpoints']
                        and (not row.get('_native_id') or not native or i == continuation)), None)
                if match is None:
                    # Ren'Py can finish the checkpoint after the say callback.
                    # Bind the newly completed row after its known native parent.
                    match = next((i for i, row in candidates
                                  if i == continuation and not row.get('_native_id')), None)
                if match is not None:
                    used.add(match)
                    row = deepcopy(old[match])
                    # Retain recorded templates and their historical dynamic values.
                    row['_native_id'] = native
                    self._remember(row, '_checkpoints', checkpoint)
                else:
                    row = {**item, 'id':uuid.uuid4().hex, '_native_id':native,
                           '_native_only':True, '_visits':[], '_checkpoints':[checkpoint] if checkpoint else []}
                row.setdefault('screen_text', False)
                rows.append(row)
                # Native backlogs often omit choices; insert confirmed selections
                # only after the exact native anchor already observed with them.
                if match is not None:
                    following = match + 1
                    while following < len(old) and old[following].get('entry_type') == 'choice':
                        rows.append(deepcopy(old[following]))
                        used.add(following)
                        following += 1
                    continuation = following
                else:
                    continuation = None
            # Keep a known continuation for redraw and rollback/forward replay.
            # The cursor stays at the completed prefix until observe() places
            # the current visit. A changed route will truncate this suffix.
            prefix_length = len(rows)
            tail = deepcopy(old[max(used) + 1:]) if used and match is not None else deepcopy(old) if not rows else []
            self.rows = (rows + tail)[-self.limit:]
            self.cursor = max(-1, prefix_length - 1 - max(0, len(rows + tail) - self.limit))
            self.rollback_pending = False
            self.complete = bool(snapshot.get('complete')) and len(rows + tail) <= self.limit

    def observed_ids(self):
        with self._lock:
            return {row['id'] for row in self.rows}

    def snapshot(self, count, *, include_current=False):
        with self._lock:
            if not count or self.rollback_pending:
                return ()
            end = self.cursor + int(include_current)
            return tuple(deepcopy({key: value for key, value in row.items() if not key.startswith('_')})
                         for row in self.rows[max(0, end - count):end])
