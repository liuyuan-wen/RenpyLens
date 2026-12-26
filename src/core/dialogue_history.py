"""A bounded record of actual dialogue visits, independent of translation completion."""
from copy import deepcopy
from collections import defaultdict
from threading import RLock
import uuid
from renpylens_semantics.runtime_compat import normalize_speaker_name
from core.dialogue_identity import canonical_line, context_line


class DialogueHistory:
    def __init__(self, limit=256):
        self.limit = limit
        self.rows = []
        self._start = 0
        self._displayed = {}
        self._ids = defaultdict(set)
        self._anchors = defaultdict(set)
        self.cursor = -1
        self.rollback_pending = False
        self.complete = False
        self.epoch = uuid.uuid4().hex
        self._lock = RLock()

    def current_observation(self):
        with self._lock:
            if not self.rollback_pending and self.cursor >= 0:
                return self.rows[self.cursor]['_observation']

    def record_displayed_translation(self, *, observation, target_lang, translation, generation):
        # FailedPreview is a str subclass. Only plain, completed text qualifies.
        if type(translation) is not str or not translation.strip() or not target_lang:
            return
        with self._lock:
            if not observation or observation != self.current_observation():
                return
            previous = self._displayed.get(observation)
            if previous is None or generation >= previous[2]:
                self._displayed[observation] = (target_lang, translation, generation)

    def _align_cursor(self, index):
        # Replay retains route rows for prediction, never their future display evidence.
        for row in self.rows[index + 1:]:
            self._displayed.pop(row.pop('_observation', None), None)
        self.cursor = index

    def clear(self):
        with self._lock:
            self.rows.clear()
            self._reindex()
            self.cursor = -1
            self.rollback_pending = False
            self.complete = False
            self.epoch = uuid.uuid4().hex

    def rollback(self):
        with self._lock:
            self.rollback_pending = True

    @staticmethod
    def _anchor_keys(row):
        text = row.get('display_text') or row.get('what')
        who = row.get('who', '')
        if native := row.get('_native_id'):
            yield ('native', native, text, who)
        for checkpoint in row['_checkpoints']:
            yield ('checkpoint', checkpoint, text, who)

    def _index(self, index, row):
        self._ids[row['id']].add(index)
        for key in self._anchor_keys(row):
            self._anchors[key].add(index)

    def _unindex(self, index, row):
        for table, keys in ((self._ids, (row['id'],)), (self._anchors, self._anchor_keys(row))):
            for key in keys:
                table[key].discard(index)
                if not table[key]:
                    del table[key]

    def _reindex(self):
        self._start = 0
        retained = {row.get('_observation') for row in self.rows}
        self._displayed = {key: value for key, value in self._displayed.items() if key in retained}
        self._ids.clear()
        self._anchors.clear()
        for index, row in enumerate(self.rows):
            self._index(index, row)

    def confirm_story(self, rows):
        """Fill confirmed identities from the observed prefix, including ambiguous anchors."""
        with self._lock:
            if self.rollback_pending:
                return rows
            result = []
            for row in rows:
                native, checkpoint = row.get('native_id'), row.get('checkpoint')
                if row.get('story_key') or not (native or checkpoint):
                    result.append(row)
                    continue
                label = row.get('display_text') or row.get('what'), normalize_speaker_name(row.get('who', ''))
                candidates = self._anchors.get(('native', native, *label), ()) if native else ()
                positions = set(candidates)
                positions.update(index for index in self._anchors.get(('checkpoint', checkpoint, *label), ())
                                 if not native or not self.rows[index - self._start].get('_native_id'))
                matches = [self.rows[index - self._start] for index in positions
                           if index - self._start <= self.cursor]
                facts = {key: matches[0][key] for key in ('id', 'character_id', 'story_key', 'story_scope')
                         if len(matches) == 1 and not matches[0].get('_native_only') and matches[0].get(key)
                         and not row.get(key) and all(not row.get(k) or row[k] == matches[0].get(k)
                                                      for k in ('id', 'character_id'))}
                result.append({**row, **facts})
            return tuple(result)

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
        self._unindex(self._start + index, row)
        row.update(deepcopy({k:v for k,v in item.items() if k != 'id'}))
        row['_native_only'] = False
        self._remember(row, '_visits', visit)
        self._remember(row, '_checkpoints', checkpoint)
        self._index(self._start + index, row)
        if '_observation' not in row:
            row['_observation'] = uuid.uuid4().hex
        self._align_cursor(index)
        return row['id']

    def continuation_id(self, parent, item):
        """Link a forecast to the actual continuation already recorded on replay."""
        with self._lock:
            positions = self._ids.get(parent)
            index = min(positions) - self._start + 1 if positions else len(self.rows)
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
                    self._align_cursor(parent)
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
                    self._reindex()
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
        self._reindex()
        self.cursor = -1
        self.complete = False
        return self._append(item, visit, checkpoint)

    def _append(self, item, visit, checkpoint):
        for index in range(self.cursor + 1, len(self.rows)):
            self._displayed.pop(self.rows[index].get('_observation'), None)
            self._unindex(self._start + index, self.rows[index])
        del self.rows[self.cursor + 1:]
        self.rows.append({**item, '_observation':uuid.uuid4().hex, 'id':item.get('id') or uuid.uuid4().hex, '_visits': [visit] if visit else [],
                          '_checkpoints': [checkpoint] if checkpoint else []})
        self._index(self._start + len(self.rows) - 1, self.rows[-1])
        if len(self.rows) > self.limit:
            excess = len(self.rows) - self.limit
            for index in range(excess):
                self._displayed.pop(self.rows[index].get('_observation'), None)
                self._unindex(self._start + index, self.rows[index])
            self._start += excess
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
                item['who'] = normalize_speaker_name(item.get('who'))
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
            self._reindex()
            self._align_cursor(max(-1, prefix_length - 1 - max(0, len(rows + tail) - self.limit)))
            for row in self.rows[:self.cursor + 1]:
                if '_observation' not in row:
                    row['_observation'] = uuid.uuid4().hex
            self.rollback_pending = False
            self.complete = bool(snapshot.get('complete')) and len(rows + tail) <= self.limit

    def observed_ids(self):
        with self._lock:
            return set(self._ids)

    def observed_snapshot(self, count, *, include_current=True, kind="all", target_lang=None):
        """Project confirmed visits only; never expose identity or forecast data."""
        if type(count) is not int or not 0 <= count <= 100 or kind not in ('all', 'dialogue', 'choice'):
            raise ValueError('Invalid observation window')
        from renpylens_sdk.typography import replace_tokens
        with self._lock:
            if self.rollback_pending:
                return {'status': 'incomplete', 'complete': False, 'items': []}
            end = max(0, self.cursor + int(include_current))
            items, size, bounded = [], 0, False
            for row in reversed(self.rows[:end]):
                if len(items) >= count:
                    break
                role = row.get('entry_type', 'dialogue')
                if role not in ('dialogue', 'choice') or kind not in ('all', role):
                    continue
                # observe() records choices only after menu_selected, whereas
                # visible menus live in CurrentText, outside this visit ledger.
                source = row.get('display_text')
                if not isinstance(source, str):
                    source, _ = replace_tokens(row.get('what', ''), [], row.get('token_values') or {})
                if len(source) > 32768:
                    bounded = True
                    break
                item = {'kind': role, 'source': source,
                        'origin': 'confirmed_choice' if role == 'choice' else
                                  'native_history' if row.get('_native_only') or row.get('_native_id') else 'direct'}
                if role == 'dialogue' and isinstance(row.get('who'), str) and row['who']:
                    speaker, _ = replace_tokens(row['who'], [], row.get('token_values') or {})
                    if len(speaker) > 1024:
                        bounded = True
                        break
                    item['speaker'] = speaker
                displayed = self._displayed.get(row.get('_observation'))
                if displayed and displayed[0] == target_lang:
                    item['translation'] = displayed[1]
                size += 6 * (len(source) + len(item.get('speaker', '')) + len(item.get('translation', ''))) + 512
                if size > 220000:
                    bounded = True
                    break
                items.append(item)
            return {'status': 'incomplete' if bounded else 'available' if items else 'not_observed',
                    'complete': bool(self.complete) and not bounded, 'items': list(reversed(items))}

    def snapshot(self, count, *, include_current=False):
        with self._lock:
            if not count or self.rollback_pending:
                return ()
            end = self.cursor + int(include_current)
            return tuple(deepcopy({key: value for key, value in row.items() if not key.startswith('_')})
                         for row in self.rows[max(0, end - count):end])
