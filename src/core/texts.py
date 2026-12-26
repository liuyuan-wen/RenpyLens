"""Database paging and optimistic manual edits over the existing repository."""
from contextlib import closing, contextmanager
from collections import OrderedDict
import sqlite3
import threading
import json
import time
from cache import matches_translation_policy, TranslationCache, normalize_speaker_name, TEXT_FIELDS
from core import logging as journal
from core.dialogue_identity import rpgmaker_reuse_slot
from core.interface_names import InterfaceNames, entity_evidence, interface_usage, project_interface_name, usable_name_text
from renpylens_semantics.render_pack import VARIABLE_TOKEN
from renpylens_sdk import entry_id
from renpylens_sdk.translation_quality import validate_translation
from config import DEFAULT_CONFIG
from renpylens_sdk.contracts import EditConflictError, ServiceError, call_cancelled, check_cancelled

FIELDS = TEXT_FIELDS


class BatchConflictError(EditConflictError):
    def __init__(self, conflicts):
        super().__init__('The batch cannot be committed')
        self.conflicts = conflicts


def machine_conflict(current, quality, *, shared, replace_machine, replace_manual=False, policy=None):
    if not quality.valid:
        return 'INVALID_TRANSLATION'
    if shared:
        return 'SHARED_NAME_PROTECTED'
    if current and not replace_manual:
        if current['is_manual']:
            return 'MANUAL_PROTECTED'
        if current['translation'] and not replace_machine and matches_translation_policy(current, policy):
            return 'VERSION_CONFLICT'
    return None


class TextRepository(TranslationCache):
    def render_source_stamp(self):
        """Return a reusable disk stamp when this scope has no pending semantic writes."""
        scope = self.game_id, self.target_lang
        writer = self._library_writer
        with writer.ready:
            if writer.has_render_writes(scope):
                return None
            generation = writer.render_generations.get(scope, 0)
        stamp = self.render_scope_revision(*scope)
        with writer.ready:
            if scope == (self.game_id, self.target_lang) and generation == writer.render_generations.get(scope, 0):
                return stamp

    def set_runtime_policy(self, policy):
        with self.locked():
            if getattr(self,'_runtime_policy',None)!=policy:
                self._runtime_policy=policy
                self._write_epoch+=1

    def runtime_revision(self):
        return (self._mem_entries.revision << 32) + self._write_epoch

    def invalidate_render_names(self, scope):
        with self.locked():
            if scope==self.scope_token():self._mem_entries.invalidate_render_index()

    def runtime_view(self, ids):
        entries=self._mem_entries
        revision=self.runtime_revision()
        rows=[{'id':identity,'version':row['version']} for identity in ids
              if (row:=entries.published.get(identity)) is not None]
        return dict(game_id=self.game_id,target_lang=self.target_lang,
            revision=revision if entries is self._mem_entries and revision==self.runtime_revision() else -1,entries=rows)

    def render_changes_since(self, revision):
        if revision is None or (revision & 0xffffffff)!=self._write_epoch:
            return None
        changes=self._mem_entries.changes_since(revision >> 32)
        return sorted(changes) if changes is not None else None

    def render_rows(self, graph_id, ids=None, *, local_worker=False, encoded=False):
        """Read exact bindings and eligible legacy candidates for the mirror."""
        from core.render_candidates import collect_render_rows
        game,language=self.game_id,self.target_lang
        published=self._mem_entries.published
        scope=(game,language)
        if ids is None:
            hot=published.copy()
            deleted={identity for source_game,source_language,identity in self._deleted.copy()
                     if (source_game,source_language)==scope}
        else:
            ids=set(ids)
            hot={identity:row for identity in ids if (row:=published.get(identity)) is not None}
            deleted={identity for identity in ids if (*scope,identity) in self._deleted}
        policy=getattr(self,'name_policy',None)
        if local_worker and ids is None and game and graph_id:
            from core.render_pack_compiler import run_render_worker
            started=time.perf_counter()
            operation='collect_public' if encoded else 'collect'
            rows=run_render_worker(operation,[str(self.database_path),game,language,graph_id,policy,hot,list(deleted)],
                                   encoded=encoded)
            measure=dict(payload_bytes=len(rows)) if encoded else dict(row_count=len(rows))
            journal.emit('translation','presentation.pack_candidates_read',isolated=True,**measure,
                         duration_ms=round((time.perf_counter()-started)*1000,2))
            return rows
        rows=collect_render_rows(self._connect,game,language,graph_id,policy,hot,deleted,ids)
        if encoded:
            from core.serialization import public_value
            from renpylens_sdk.render_payload import encode_render_rows
            return encode_render_rows(public_value(rows))
        return rows

    def __init__(self, target_lang=DEFAULT_CONFIG['target_lang'], **kwargs):
        super().__init__(target_lang, hot_limit=4096, **kwargs)
        self._write_epoch = 0
        self._query_lock = threading.Lock()
        self._query_connection = None
        self._query_counts = OrderedDict()
        self._query_ui_aliases = OrderedDict()

    def close(self):
        try:
            super().close()
        finally:
            with self._query_lock:
                if self._query_connection is not None:
                    self._query_connection.close()
                    self._query_connection = None

    @contextmanager
    def query_connection(self):
        with self._query_lock:
            check_cancelled()
            if self._query_connection is None:
                self._query_connection = (self._connection_factory() if self._connection_factory else
                    sqlite3.connect(self.database_path, timeout=30, check_same_thread=False))
            connection = self._query_connection
            # Remote storage checks the propagated signal at its own boundary.
            cancelled = call_cancelled.get() if not self._connection_factory else None
            if cancelled is not None:
                connection.set_progress_handler(lambda: int(cancelled.is_set()), 1000)
            try:
                try:
                    connection.execute('BEGIN')
                    yield connection
                finally:
                    connection.rollback()
            except sqlite3.OperationalError as error:
                if cancelled is not None and cancelled.is_set():
                    raise ServiceError('CANCELLED', 'Text query cancelled') from error
                raise
            finally:
                if cancelled is not None: connection.set_progress_handler(None, 0)

    def invalidate(self):
        with self.locked(): self._write_epoch += 1

    def commit_names(self, entries, updates, snapshot, *, scope, valid=lambda: True, collect_name_translations=True, guard=None):
        base = self._character_guard(outer=guard)
        @contextmanager
        def protected():
            with base() as active:
                yield active and scope == self.scope_token() and valid()
        with protected() as active:
            if not active: return False
            game_id, language = self.game_id, self.target_lang
        return self.characters.apply_machine(game_id, language, entries, updates, snapshot,
            collect_name_translations=collect_name_translations, guard=protected)

    def _scope_snapshot(self):
        return (*super()._scope_snapshot(), self._write_epoch)

    def observe_sources(self, items, *, scope, preserve_metadata=False, check=lambda: None):
        items = list(items)
        started = time.perf_counter()
        memory_wait = 0.0
        while True:
            waiting = time.perf_counter()
            with self.locked():
                memory_wait += time.perf_counter() - waiting
                if scope != self._scope_snapshot():
                    return
                entries = self._mem_entries
                revision = entries.revision
                hot = {item['id']: entries.published.get(item['id']) for item in items if item.get('id')}

            reading = time.perf_counter()
            exact, reusable, query_timing = self._read_observation_candidates(items, hot, scope, check)
            queried = time.perf_counter()
            candidate_ids = set(hot)
            candidate_ids.update(row['id'] for rows in reusable.values() for row in rows)

            with self.locked():
                acquired = time.perf_counter()
                memory_wait += acquired - queried
                if scope != self._scope_snapshot():
                    return
                changes = entries.changes_since(revision)
                if entries is not self._mem_entries or changes is None or any(
                    identity not in entries for identity in candidate_ids.intersection(changes)
                ):
                    # A sibling edit may have invalidated a candidate while the
                    # detached SQL read was running. Read again without the lock.
                    continue
                for identity, row in exact.items():
                    if identity not in entries and (*scope[:2], identity) not in self._deleted:
                        entries[identity] = row
                for fingerprint, rows in reusable.items():
                    reusable[fingerprint] = [
                        entries.get(row['id'], row) for row in rows if (*scope[:2], row['id']) not in self._deleted
                        and (row['id'] not in entries or entries[row['id']].get('fingerprint') == row['fingerprint'])
                    ]
                for item in items:
                    check()
                    if preserve_metadata and item.get('id') in entries:
                        continue
                    self.mark_seen(item['source'], entry_type=item.get('entry_type', 'dialogue'),
                        speaker=item.get('speaker', item.get('who', '')), character_id=item.get('character_id', ''),
                        id=item.get('id', ''), fingerprint=item.get('fingerprint', ''), context=item.get('context', ()),
                        metadata={k:v for k,v in item.items()
                                  if k in ('_observation_version','_render_only') or not k.startswith('_') and k not in
                                  ('id','source','what','speaker','who','entry_type','character_id','fingerprint','context',
                                   'translation','version','is_manual','style_spans','speaker_translation',
                                   'created_at','updated_at','last_seen_at','seen_count')},
                        _loaded=bool(item.get('id')), _reuse=reusable)
                break
        finished = time.perf_counter()
        if finished - started >= .05:
            journal.emit('storage', 'storage.source_observation_delayed', count=len(items),
                         memory_lock_wait_ms=round(memory_wait*1000),
                         reuse_lookup_ms=round((queried-reading)*1000),
                         publish_ms=round((finished-acquired)*1000), **query_timing)

    def _read_observation_candidates(self, items, hot, scope, check):
        """Fetch candidates using a captured scope, independent of publication."""
        exact = {}
        reusable = {}
        missing = [identity for identity, row in hot.items() if row is None]
        def needs_reuse(item, row):
            return bool(item.get('fingerprint')) and (
                not row or (not row['translation'] and not row['is_manual']) or
                self._observation_changed(row, item['source'], item.get('speaker', item.get('who', '')),
                                          item.get('character_id', ''), item, entry_type=item.get('entry_type'),
                                          context=item.get('context', ())))
        if not missing and not any(needs_reuse(item, hot.get(item.get('id'))) for item in items):
            return exact, reusable, {}

        def fetch(conn, column, values, condition=''):
            values = list(values)
            for offset in range(0, len(values), 500):
                check()
                batch = values[offset:offset+500]
                marks = ','.join('?' for _ in batch)
                rows = conn.execute(f'SELECT {TEXT_FIELDS} FROM text_entries '
                                    f'WHERE game_id=? AND target_lang=? AND {column} IN ({marks}){condition}',
                                    (*scope[:2], *batch)).fetchall()
                yield from map(self._normalize_entry, rows)

        opening = time.perf_counter()
        with closing(self._connect()) as conn:
            connected = time.perf_counter()
            exact.update((row['id'], row) for row in fetch(conn, 'id', missing))
            exact_read = time.perf_counter()
            fingerprints = {item['fingerprint'] for item in items
                            if needs_reuse(item, hot.get(item.get('id')) or exact.get(item.get('id')))}
            for row in fetch(conn, 'fingerprint', fingerprints, " AND translation<>''"):
                reusable.setdefault(row['fingerprint'], []).append(row)
            # Search via the scoped source index only for proven RPGM slots.
            # Never rewrite or delete the old manual entry, notes or draft.
            slots = {slot: item['fingerprint'] for item in items
                     if item.get('fingerprint') in fingerprints
                     and not any(row['is_manual'] for row in reusable.get(item['fingerprint'], ()))
                     and (slot := rpgmaker_reuse_slot(item))}
            if slots:
                for row in fetch(conn, 'source', {slot[3] for slot in slots}, " AND translation<>''"):
                    fp = slots.get(rpgmaker_reuse_slot(row))
                    if fp and row['fingerprint'] != fp and (row['is_manual'] or fp not in reusable):
                        reusable.setdefault(fp, []).append(row)
            fingerprint_read = time.perf_counter()
        return exact, reusable, dict(
            connection_ms=round((connected-opening)*1000), exact_read_ms=round((exact_read-connected)*1000),
            fingerprint_read_ms=round((fingerprint_read-exact_read)*1000),
            close_ms=round((time.perf_counter()-fingerprint_read)*1000),
            exact_ids=len(missing), fingerprints=len(fingerprints),
            reused_rows=sum(map(len,reusable.values())))

    def _machine_current(self, item, identity):
        if item.get('id'):
            published = self._mem_entries.published.get(identity)
            current = self._with_pending_entry(identity, self._entry_by_id(identity))
            if published is not None and self._mem_entries.published.get(identity) is not published:
                # A sibling may have committed its queued observation
                # between our hot read and the pending-write lookup.
                current = self._with_pending_entry(identity, self._entry_by_id(identity))
        else:
            current=self.get_entry(identity)
        return current

    def _validate_machine_batch(self, items, expected_versions, create_missing, replace_machine, replace_manual):
        checked = {}
        conflicts = []
        for item in items:
            identity = item.get('id') or item['source']
            key = (self.game_id, self.target_lang, identity)
            observed = item.get('_observation_version')
            current = self._machine_current(item, identity)
            expected = (expected_versions or {}).get(identity, item.get('version'))
            creating = (not current and create_missing and item.get('id') and expected is None
                        and (key not in self._deleted or observed is not None))
            source = current['source'] if current else item.get('source', '').strip()
            quality = validate_translation(source, item.get('translation', ''))
            if identity in checked:
                code = 'INVALID_ARGUMENT'
            elif (observed is not None and observed <= self._deleted_versions.get(key, -1)
                  or not current and not creating
                  or replace_manual and expected is None
                  or current and (expected is not None or identity in (expected_versions or {}))
                  and str(current['_write_version']) != str(expected)):
                code = 'VERSION_CONFLICT'
            elif not source:
                code = 'INVALID_TRANSLATION'
            elif creating and (self.get_entry(identity) or {}).get('is_manual'):
                code = 'MANUAL_PROTECTED'
            else:
                code = machine_conflict(current, quality, shared=current and self._current_interface_name(current),
                    replace_machine=replace_machine, replace_manual=replace_manual, policy=getattr(self, 'name_policy', None))
            if code:
                conflicts.append({'id': identity, 'code': code})
            checked[identity] = (current, source, quality, creating)
        if conflicts:
            raise BatchConflictError(conflicts)
        return checked

    def commit_machine(self, items, *, scope, replace_machine=False, replace_manual=False,
                       expected_versions=None, strict_versions=False, preserve_metadata=False, valid=lambda: True,
                       create_missing=False, on_progress=None, _background=False, require_all=False):
        with self.locked():
            if require_all:
                items = list(items)
                if scope != self.scope_token() or not valid():
                    raise BatchConflictError([{'id': item.get('id') or item['source'], 'code': 'STALE_SCOPE'}
                                              for item in items])
                checked = self._validate_machine_batch(items, expected_versions, create_missing,
                                                       replace_machine, replace_manual)
            elif scope != self.scope_token() or not valid():
                raise EditConflictError('The text scope has changed')
            if strict_versions and not require_all:
                for identity, expected in (expected_versions or {}).items():
                    if self.entry_version(identity) != (None if expected is None else str(expected)):
                        raise EditConflictError('This entry has changed; reload before saving')
            rows=[]
            shared_names = {}
            for item in items:
                identity=item.get('id') or item['source']
                key = (self.game_id, self.target_lang, identity)
                if require_all:
                    current, source, quality, creating = checked[identity]
                else:
                    observed = item.get('_observation_version')
                    if observed is not None and observed <= self._deleted_versions.get(key,-1):
                        continue
                    current = self._machine_current(item, identity)
                    source=current['source'] if current else item['source'].strip()
                    quality=validate_translation(source,item.get('translation',''))
                    if not source or not quality.valid:continue
                    # Captured tasks can only update the registered record and version.
                    expected=(expected_versions or {}).get(identity)
                    creating = (create_missing and item.get('id') and expected_versions is not None
                        and identity in expected_versions and expected is None and current is None
                        and (key not in self._deleted or observed is not None))
                    if creating:
                        # The legacy manual API accepts either an ID or source.
                        # An edit arriving before registration can therefore be
                        # stored under this ID as its source; retain its priority.
                        manual = self.get_entry(identity)
                        if manual and manual['is_manual']:
                            continue
                    if replace_manual and expected is None:
                        raise EditConflictError('Explicit retranslation requires the selected entry version')
                    if expected_versions is not None and identity in expected_versions:
                        if not creating and (current is None or str(current['_write_version'])!=str(expected)):
                            if replace_manual:
                                raise EditConflictError('This entry has changed; reload before saving')
                            continue
                    if item.get('id') and current is None and not creating:
                        continue
                    if not _background and current and (name := self._current_interface_name(current)):
                        if replace_manual and item.get('expected_name_revision') is None:
                            raise EditConflictError('Retranslating a shared name requires its revision')
                        if (item.get('expected_name_revision') == name['revision'] and not name['is_manual']
                                and (replace_machine or not name['translation'])):
                            try:
                                saved = self._save_interface_spelling(current, quality.text, name['revision'], True)
                            except EditConflictError:
                                if strict_versions or replace_manual:
                                    raise
                            else:
                                shared_names[identity] = saved['translation']
                        continue
                    if current and current['is_manual'] and not replace_manual:continue
                    if current and current['translation'] and self.translation_matches_policy(current) and not replace_machine and not replace_manual:continue
                row=current or self._build_entry(source,entry_type=item.get('entry_type','dialogue'),
                    speaker=item.get('speaker',''),character_id=item.get('character_id',''),
                    **{key:value for key,value in item.items() if key not in
                       ('source','translation','entry_type','speaker','character_id','version')})
                if creating and key in self._deleted:
                    row['_write_version'] = max(row['_write_version'],self._deleted.pop(key))
                row.update(translation=quality.text,is_manual=False,updated_at=self._now(),
                    _write_version=self._next_entry_version(row),_replace_manual=replace_manual)
                if getattr(self,'name_policy',None):row['name_policy']=self.name_policy
                if row['entry_type']=='interface':
                    for key in ('interface_names_checked','render_example'):
                        if key in item:row[key]=item[key]
                    # The captured request may have verified content after
                    # the source-only observation created this row.
                    if item.get('content_graph') and item.get('translation_policy'):
                        row.update(content_graph=item['content_graph'],translation_policy=item['translation_policy'])
                from renpylens_sdk.typography import checked_spans
                row['style_spans'] = checked_spans(quality.text,item.get('style_spans',[]))
                speaker = item.get('speaker_translation')
                if row['entry_type'] == 'dialogue' and isinstance(speaker, str) and speaker:
                    row['speaker_translation'] = speaker
                else:
                    row.pop('speaker_translation', None)
                row['version']=str(row['_write_version'])
                rows.append(row)
            if _background and not require_all:
                accepted = {}
                try:
                    for row in rows:
                        self._persist_async(row)
                        self._mem_entries[row['id']] = row
                        accepted[row['id']] = row['translation']
                finally:
                    if on_progress and accepted:
                        on_progress({'accepted':accepted})
                return set(accepted)
            # These are complete, quality-checked values whose optimistic
            # versions and SQL write have succeeded. Publish before the durable
            # commit; the ordinary method result still waits and reports errors.
            persist_options = {'raise_errors':True}
            if require_all or on_progress:
                # The acceptance hook runs inside the SQLite transaction, before COMMIT.
                accepted_any = False

                def check_accepted(accepted):
                    nonlocal accepted_any
                    accepted_any = True
                    if require_all:
                        missing = [{'id': row['id'], 'code': 'VERSION_CONFLICT'}
                                   for row in rows if row['id'] not in accepted]
                        if missing:
                            raise BatchConflictError(missing)
                    if on_progress:
                        on_progress({'accepted': {**shared_names, **{row['id']: row['translation']
                                                                   for row in rows if row['id'] in accepted}}})

                persist_options['on_accepted'] = check_accepted
            if rows:
                self._persist_entries(rows, **persist_options)
                # The writer skips the hook when SQLite accepted no rows.
                if require_all and not accepted_any:
                    raise BatchConflictError([{'id': row['id'], 'code': 'VERSION_CONFLICT'} for row in rows])
            elif shared_names and on_progress:
                on_progress({'accepted': shared_names})
            self._mem_entries.update({row['id']:row for row in rows})
            return {row['id'] for row in rows} | shared_names.keys()

    def accept_machine(self, items, **options):
        """Accept automatic results into memory; persistence completes later."""
        if options.get('replace_manual'):
            raise ValueError('Background acceptance cannot replace manual translations')
        return self.commit_machine(items, _background=True, **options)

    @staticmethod
    def _has_manual_story_overrides(conn, game_id, target_lang):
        return bool(conn.execute("""SELECT 1 FROM text_entries INDEXED BY text_manual_story
            WHERE game_id=? AND target_lang=? AND is_manual=1
            AND json_extract(metadata,'$.story_scope[2]') IS NOT NULL
            AND json_extract(metadata,'$.story_key') IS NOT NULL
            AND json_extract(metadata,'$.story_key')<>'' LIMIT 1""", (game_id, target_lang)).fetchone())

    def has_manual_story_overrides(self, game_id, target_lang):
        with self.query_connection() as conn:
            return self._has_manual_story_overrides(conn, game_id, target_lang)

    def query(self, game_id, target_lang, *, offset=0, limit=200, search="", status="all",
              entry_type=None, association="all"):
        if offset < 0 or not 1 <= limit <= 2000:
            raise ValueError("Invalid page")
        if (game_id, target_lang) == (self.game_id, self.target_lang):
            self._library_writer.wait_for_local_rows(self, (game_id, target_lang))
        condition = "game_id=? AND target_lang=?"
        args = [game_id, target_lang]
        if entry_type == 'story':
            condition += " AND entry_type<>'interface'"
        elif entry_type is not None:
            condition += " AND entry_type=?"
            args.append(entry_type)
        with self.query_connection() as conn:
            if entry_type != 'interface' and self._has_manual_story_overrides(conn, game_id, target_lang):
                # Keep the editable row's own id and revision in every workbench filter.
                condition += """ AND (COALESCE(json_extract(metadata,'$.story_key'),'')='' OR NOT EXISTS (
                    SELECT 1 FROM text_entries m WHERE m.game_id=text_entries.game_id
                    AND m.target_lang=text_entries.target_lang AND m.is_manual=1
                    AND json_extract(m.metadata,'$.story_key')=json_extract(text_entries.metadata,'$.story_key')
                    AND json_extract(m.metadata,'$.story_scope[2]')=json_extract(text_entries.metadata,'$.story_scope[2]')
                    AND (text_entries.is_manual=0 OR m.row_version>text_entries.row_version)))"""
            use_aliases = entry_type != 'story' and bool(target_lang)
            version = tuple(conn.execute("""SELECT
                (SELECT revision FROM text_list_revision WHERE game_id=? AND target_lang=?),
                (SELECT revision FROM render_pack_source WHERE game_id=? AND target_lang=':' AND ?)""",
                (game_id, target_lang, game_id, use_aliases)).fetchone())
            hidden, interface_names = self._query_interface_state(conn, game_id, target_lang, version) if use_aliases else ("", {})
            if hidden:
                condition += " AND id NOT IN (SELECT value FROM json_each(?))"
                args.append(hidden)
            table, prefix = "text_entries", ""
            translation, manual = "translation", "is_manual"
            linked = {identity: name['linked'] for identity, name in interface_names.items() if 'linked' in name}
            if linked and (search or status != 'all' or association != 'all'):
                table += " LEFT JOIN ui_names ON id=ui_names.text_id"
                prefix = ("WITH ui_names AS MATERIALIZED (SELECT key AS text_id, "
                          "json_extract(value,'$.translation') AS name_translation, "
                          "json_extract(value,'$.is_manual') AS name_manual FROM json_each(?)) ")
                args.insert(0, json.dumps(linked, ensure_ascii=False))
                translation = "COALESCE(name_translation,translation)"
                manual = "COALESCE(name_manual,is_manual)"
            if association == 'linked':
                condition += " AND text_id IS NOT NULL" if linked else " AND 0"
            elif association == 'unlinked' and linked:
                condition += " AND text_id IS NULL"
            if search:
                condition += f" AND (instr(source,?)>0 OR instr({translation},?)>0)"
                args.extend((search, search))
            if status == 'missing':
                condition += f" AND {translation}=''"
            elif status == 'manual':
                condition += f" AND {manual}=1"
            key = (game_id, target_lang, version, search, status, entry_type, association)
            count = self._query_counts.get(key)
            if count is None:
                count = conn.execute(prefix + f"SELECT COUNT(*) FROM {table} WHERE {condition}", args).fetchone()[0]
                self._query_counts[key] = count
                if len(self._query_counts) > 32:
                    self._query_counts.popitem(last=False)
            rows = conn.execute(prefix + f"SELECT {FIELDS} FROM {table} WHERE {condition}"
                                " ORDER BY last_seen_at DESC LIMIT ? OFFSET ?", [*args,limit,offset]).fetchall()
            legacy_available = bool(entry_type == 'story' and target_lang and conn.execute(
                "SELECT 1 FROM text_entries WHERE game_id=? AND target_lang='' LIMIT 1", (game_id,)
            ).fetchone())
        entries = [self._normalize_entry(row) for row in rows]
        for index, entry in enumerate(entries):
            for key in list(entry):
                if key.startswith('_'):entry.pop(key)
            if info := interface_names.get(entry['id']):
                entries[index] = project_interface_name(entry, info)
        result = {"entries": entries, "total": count, "offset": offset}
        if legacy_available:
            result["legacy_available"] = True
        return result

    def _interface_names(self, conn, game_id, target_lang):
        return InterfaceNames(self.characters._profile_rows(
            self.characters._rows(conn, game_id), target_lang,
            self.characters._bindings(conn, game_id), internal=True))

    def _query_interface_state(self, conn, game_id, target_lang, version):
        scope = game_id,target_lang
        key = (*scope, version)
        if key in self._query_ui_aliases:
            return self._query_ui_aliases[key]
        from core.interface_translation import shared_ui_record, shared_ui_rows
        rows = [self._normalize_entry(row) for row in conn.execute(
            f"SELECT {FIELDS} FROM text_entries WHERE game_id=? AND target_lang=? AND entry_type='interface'",
            scope)]
        selected,_ = shared_ui_rows(game_id,rows,dict(target_lang=target_lang,auto_collect_names=False))
        hidden_ids = []
        names = self._interface_names(conn, game_id, target_lang) if rows else None
        associations = {}
        for row in rows:
            source = row['source']
            if (VARIABLE_TOKEN.search(source) and not VARIABLE_TOKEN.sub('', source).strip()
                    and row['translation'] in ('', source) and not row['is_manual']
                    and 'ui_name_ref' not in row):
                hidden_ids.append(row['id'])
                continue
            info = names.association(row)
            if info['candidates'] or info['local'] or info.get('linked'):
                associations[row['id']] = info
            shared = shared_ui_record(game_id,row)
            winner = selected.get(shared['id']) if shared else None
            if winner and winner['legacy_id']!=row['id'] and 'ui_name_ref' not in row:
                hidden_ids.append(row['id'])
        hidden = json.dumps(hidden_ids) if hidden_ids else ''
        result = (hidden, associations)
        self._query_ui_aliases[key] = result
        if len(self._query_ui_aliases)>32:
            self._query_ui_aliases.popitem(last=False)
        return result

    def iter_scope(self, game_id, target_lang):
        self._library_writer.flush(scope=(game_id, target_lang))
        with closing(self._connect()) as conn:
            cursor = conn.execute("SELECT "+FIELDS+" FROM text_entries WHERE game_id=? AND target_lang=? ORDER BY rowid",
                                  (game_id,target_lang))
            while rows := cursor.fetchmany(2000):
                for row in rows:
                    yield self._normalize_entry(row)

    def story_edits(self):
        with closing(self._connect()) as conn:
            for row in conn.execute(f"""SELECT {FIELDS} FROM text_entries WHERE is_manual=1
                    AND json_extract(metadata,'$.story_key') IS NOT NULL AND json_extract(metadata,'$.story_key')<>''"""):
                yield self._normalize_entry(row)

    def lookup(self, game_id, target_lang, source='', id='', *, for_edit=False):
        with closing(self._connect()) as conn:
            row = self._lookup_on(conn, game_id, target_lang, source, id)
            if for_edit and row and row['entry_type'] == 'interface':
                return self._interface_names(conn, game_id, target_lang).project(row)
            return row

    def _current_interface_name(self, row):
        if row['entry_type'] == 'interface' and ('ui_name_ref' in row or interface_usage(row)):
            names = InterfaceNames(self.characters.render_profiles(game_id=row['game_id']))
            return names.association(row).get('linked')
        return None

    def has_translation_or_manual(self, text):
        row = self.get_entry(text)
        if row and (name := self._current_interface_name(row)):
            return bool(name['translation'] or name['is_manual'])
        return bool(row and self.translation_matches_policy(row) and (row['translation'].strip() or row['is_manual']))

    def _lookup_on(self, conn, game_id, target_lang, source='', id=''):
        rows=conn.execute(f'SELECT {FIELDS} FROM text_entries WHERE game_id=? AND target_lang=? AND '+('id=?' if id else 'source=?'),
            (game_id,target_lang,id or source)).fetchall()
        if len(rows)>1:raise ValueError('Multiple dialogue entries match this source; provide an entry ID')
        return self._normalize_entry(rows[0]) if rows else None

    def save_edit(self, game_id, target_lang, source, translation, expected_version, id='',
                  expected_name_revision=None, machine=False):
        # A visible automatic version may still be queued. Complete its prior
        # writes before comparing the durable version for a manual edit.
        self._flush_scope(game_id, target_lang, id or None)
        with self._game_lock(game_id), self._write_lock:
            current=self.lookup(game_id,target_lang,source,id)
            if current is None or current['version']!=str(expected_version):
                raise EditConflictError('This entry has changed; reload before saving')
            if current['entry_type']=='interface':
                saved = self._save_interface_spelling(current, translation, expected_name_revision, machine)
                if saved is not None:
                    return saved
                from core.interface_translation import shared_ui_record
                shared=shared_ui_record(game_id,dict(current,translation=translation))
                if shared and shared['id']!=current['id'] and 'ui_name_ref' not in current:
                    return self._save_shared_ui_alias(game_id,target_lang,current,shared)
            with closing(self._connect()) as conn, conn:
                cursor=conn.execute("UPDATE text_entries SET translation=?,is_manual=?,updated_at=strftime('%s','now'),row_version=?,metadata=json_remove(metadata,'$.style_spans') "
                    "WHERE game_id=? AND target_lang=? AND id=? AND row_version=?",
                    (translation,not machine,self._next_entry_version(current),game_id,target_lang,current['id'],int(expected_version)))
                if cursor.rowcount!=1:raise EditConflictError('This entry has changed; reload before saving')
            saved=self.lookup(game_id,target_lang,id=current['id'])
            if (game_id,target_lang)==(self.game_id,self.target_lang):self._mem_entries[current['id']]=saved
            self._invalidate_other_caches(game_id,target_lang,[current['id']])
            return saved

    def _finish_interface_edit(self, game_id, language, identity):
        with closing(self._connect()) as conn:
            current = self._lookup_on(conn, game_id, language, id=identity)
            result = self._interface_names(conn, game_id, language).project(current)
        if (game_id, language) == (self.game_id, self.target_lang):
            self._mem_entries[identity] = current
        self._invalidate_other_caches(game_id, language, [identity])
        return result

    def _save_interface_spelling(self, entry, translation, expected_name_revision, machine):
        game, language, identity = entry['game_id'], entry['target_lang'], entry['id']
        with self._write_lock, closing(self._connect()) as conn, self.characters._profile_write(conn, game):
            conn.execute('BEGIN IMMEDIATE')
            current = self._lookup_on(conn, game, language, id=identity)
            if not current or current['version'] != entry['version']:
                raise EditConflictError('This entry has changed; reload before saving')
            name = self._interface_names(conn, game, language).association(current).get('linked')
            if not name and expected_name_revision is None:
                return None
            if not name or name['revision'] != expected_name_revision:
                raise EditConflictError('The shared name has changed; reload before saving')
            self.characters.set_spelling(conn, game, language, name, translation, manual=not machine)
            self._write_interface_edit(conn, current, current['translation'], current['is_manual'], name['character_id'])
        return self._finish_interface_edit(game, language, identity)

    def _write_interface_edit(self, conn, current, translation, manual, reference):
        conn.execute("UPDATE text_entries SET translation=?,is_manual=?,updated_at=?,row_version=?,"
                     "metadata=json_remove(json_set(metadata,'$.ui_name_ref',?),'$.style_spans') "
                     "WHERE game_id=? AND target_lang=? AND id=?",
                     (translation, manual, self._now(), self._next_entry_version(current), reference,
                      current['game_id'], current['target_lang'], current['id']))

    def set_interface_name(self, game_id, target_lang, id, expected_version, character_id,
                           expected_name_revision=None, prefer=None):
        self._flush_scope(game_id, target_lang, id)
        with self._game_lock(game_id):
            with self._write_lock, closing(self._connect()) as conn, self.characters._profile_write(conn, game_id):
                conn.execute('BEGIN IMMEDIATE')
                row = self._lookup_on(conn, game_id, target_lang, id=id)
                if not row or row['entry_type'] != 'interface' or row['version'] != expected_version:
                    raise EditConflictError('This entry has changed; reload before saving')
                info = self._interface_names(conn, game_id, target_lang).association(row)
                existing = info.get('linked')
                if not character_id:
                    if existing and existing['revision'] != expected_name_revision:
                        raise EditConflictError('The shared name has changed; reload before saving')
                    value = existing or row
                    self._write_interface_edit(conn, row, value['translation'], value['is_manual'], '')
                else:
                    selected = next((name for name in info['candidates'] if name['character_id'] == character_id), None)
                    if not selected or selected['revision'] != expected_name_revision:
                        raise EditConflictError('The shared name has changed; reload before saving')
                    value = existing or row
                    differs = value['translation'] != selected['translation']
                    if differs and value['is_manual'] and selected['is_manual'] and not prefer:
                        raise EditConflictError('Choose which manual translation to share')
                    use_local = prefer == 'interface' or (not prefer and not selected['is_manual'] and
                        (value['is_manual'] or not selected['translation']))
                    if use_local and differs:
                        self.characters.set_spelling(conn, game_id, target_lang, selected,
                                                     value['translation'], manual=value['is_manual'] or prefer == 'interface')
                    self._write_interface_edit(conn, row, row['translation'], row['is_manual'], character_id)
            return self._finish_interface_edit(game_id, target_lang, id)

    def move_to_names(self, game_id, target_lang, id, expected_version):
        self._flush_scope(game_id, target_lang, id)
        with self._game_lock(game_id):
            with self._write_lock, closing(self._connect()) as conn, self.characters._profile_write(conn, game_id):
                conn.execute('BEGIN IMMEDIATE')
                row = self._lookup_on(conn, game_id, target_lang, id=id)
                if not row or row['entry_type'] != 'interface' or row['version'] != expected_version:
                    raise EditConflictError('This entry has changed; reload before moving it')
                source = row['source']
                if row.get('number_structure') or not usable_name_text(source):
                    from i18n import tr
                    raise ValueError(str(tr('workbench.move_name_invalid')))
                catalog = self._interface_names(conn, game_id, target_lang)
                candidates = catalog.candidates(row, explicit=True)
                name = catalog.association(row).get('linked')
                if name is None:
                    if len(candidates) == 1:
                        name = candidates[0]
                    else:
                        evidence = entity_evidence(row)
                        category = evidence[0] if evidence else 'unknown'
                        identity = 'name:interface:' + id
                        self.characters.register_interface_profile(conn, game_id, identity, source, category,
                                                                   manual=True)
                        name = self._interface_names(conn, game_id, target_lang).association(
                            {**row, 'ui_name_ref': identity})['linked']
                translation = row['translation']
                if (translation != name['translation'] and usable_name_text(translation) and not name['is_manual']
                        and (row['is_manual'] or not name['translation'])):
                    self.characters.set_spelling(conn, game_id, target_lang, name, translation, manual=row['is_manual'])
                self._write_interface_edit(conn, row, translation, row['is_manual'], name['character_id'])
            return self._finish_interface_edit(game_id, target_lang, id)

    def register_interfaces(self, items, *, scope, collect_names, valid=lambda: True):
        """Archive actual visible labels, including values resolved without a model request."""
        if not items or not valid() or scope != self.scope_token():
            return {'texts': False, 'names': False}
        game, language = scope[:2]
        records = [{key: value for key, value in row.items() if key not in
                   ('expected_name_revision', 'keep_source_name')} for row in items]
        self.observe_sources(records, scope=scope, preserve_metadata=True)
        self._flush_scope(game, language)
        seen, changed_names = [], False
        with self.locked(), self._write_lock, closing(self._connect()) as conn, self.characters._profile_write(conn, game):
            if not valid() or scope != self.scope_token():
                return {'texts': False, 'names': False}
            conn.execute('BEGIN IMMEDIATE')
            catalog = self._interface_names(conn, game, language)
            for item in items:
                current = self._lookup_on(conn, game, language, id=item['id'])
                if not current or current['entry_type'] != 'interface':
                    continue
                seen.append(current['id'])
                evidence = entity_evidence(current)
                info = catalog.association(current)
                created_profile = False
                if (collect_names and evidence and 'ui_name_ref' not in current and not info['candidates']):
                    category, identity, distinct = evidence
                    if category == 'place' and not distinct:
                        identity = 'name:place:' + current['source']
                    created_profile = self.characters.register_interface_profile(conn, game, identity, current['source'], category)
                    if created_profile:
                        changed_names = True
                        catalog = self._interface_names(conn, game, language)
                        info = catalog.association(current)
                if info['conflict'] and not info['candidates'][0]['is_manual']:
                    candidate = info['candidates'][0]
                    self.characters.set_spelling(conn, game, language, candidate, current['translation'], manual=True)
                    self._write_interface_edit(conn, current, current['translation'], True, candidate['character_id'])
                    changed_names = True
                    catalog = self._interface_names(conn, game, language)
                    continue
                translation = item.get('translation') or current['translation']
                if not translation or not validate_translation(current['source'], translation).valid:
                    continue
                name = info.get('linked')
                if name:
                    if (not name['translation'] and not name['is_manual'] and
                            translation != current['source'] and not item.get('keep_source_name') and
                            (item.get('expected_name_revision') == name['revision'] or created_profile)):
                        self.characters.set_spelling(conn, game, language, name, translation, manual=False)
                        changed_names = True
                        catalog = self._interface_names(conn, game, language)
                elif not current['translation'] and not current['is_manual']:
                    conn.execute('UPDATE text_entries SET translation=?,updated_at=?,row_version=? '
                                 'WHERE game_id=? AND target_lang=? AND id=?',
                                 (translation, self._now(), self._next_entry_version(current), game, language, current['id']))
        with self.locked():
            if (game, language) == (self.game_id, self.target_lang):
                for identity in seen:
                    self._mem_entries.pop(identity, None)
                    self._mem_entries.touch(identity)
        self._invalidate_other_caches(game, language, seen)
        return {'texts': bool(seen), 'names': changed_names}

    def _save_shared_ui_alias(self, game_id, target_lang, current, shared):
        identity=shared['id']
        with closing(self._connect()) as conn, conn:
            conn.execute('BEGIN IMMEDIATE')
            version=conn.execute(
                'SELECT row_version FROM text_entries WHERE game_id=? AND target_lang=? AND id=?',
                (game_id,target_lang,current['id'])).fetchone()
            if not version or str(version[0])!=current['version']:
                raise EditConflictError('This entry has changed; reload before saving')
            params=(game_id,target_lang,identity)
            canonical=conn.execute(
                'SELECT row_version FROM text_entries WHERE game_id=? AND target_lang=? AND id=?',params).fetchone()
            if canonical and int(canonical[0])>int(current['version']):
                raise EditConflictError('This entry has changed; reload before saving')
            metadata={'screen_text':True,'number_structure':shared['number_structure']}
            conn.execute(
                "INSERT INTO text_entries (game_id,target_lang,id,source,translation,fingerprint,entry_type,is_manual,"
                "created_at,updated_at,last_seen_at,row_version,metadata) "
                "VALUES (?,?,?,?,?,?,'interface',1,strftime('%s','now'),strftime('%s','now'),"
                "strftime('%s','now'),?,?) ON CONFLICT(game_id,target_lang,id) DO UPDATE SET "
                "translation=excluded.translation,is_manual=1,updated_at=excluded.updated_at,"
                "last_seen_at=excluded.last_seen_at,row_version=excluded.row_version,metadata=excluded.metadata",
                (*params,shared['source'],shared['translation'],identity,self._next_entry_version(current),
                 json.dumps(metadata,ensure_ascii=False)))
        saved=self.lookup(game_id,target_lang,id=identity)
        if (game_id,target_lang)==(self.game_id,self.target_lang):
            self._mem_entries[identity]=saved
        self._invalidate_other_caches(game_id,target_lang,[identity])
        return saved

    def delete_entry(self, game_id, target_lang, id, expected_version):
        with self._game_lock(game_id), self._write_lock:
            current = self._entry_by_id(id) if (game_id, target_lang) == (self.game_id, self.target_lang) else self.lookup(game_id, target_lang, id=id)
            if current is None or current['version'] != str(expected_version):
                raise EditConflictError('This entry has changed; reload before deleting')
            # Block both queued observations and requests that still carry this ID.
            with closing(self._connect()) as conn, conn:
                ids = [id]
                scope = current.get('story_scope') or ()
                if current.get('is_manual') and current.get('story_key') and len(scope)==4:
                    ids.extend(row[0] for row in conn.execute("""SELECT id FROM text_entries
                        WHERE game_id=? AND target_lang=? AND is_manual=1 AND row_version<=?
                        AND id<>?
                        AND json_extract(metadata,'$.story_scope[2]')=? AND json_extract(metadata,'$.story_key')=?""",
                        (game_id,target_lang,int(expected_version),id,scope[2],current['story_key'])))
                conn.executemany('DELETE FROM text_entries WHERE game_id=? AND target_lang=? AND id=?',
                                 [(game_id,target_lang,identity) for identity in ids])
            barrier = max(time.time_ns(),int(expected_version))
            for identity in ids:
                self._deleted[game_id,target_lang,identity] = barrier
                self._deleted_versions[game_id,target_lang,identity] = barrier
            for cache in list(self._siblings):
                if (cache.game_id, cache.target_lang) == (game_id, target_lang):
                    for identity in ids:
                        revision=cache._mem_entries.revision
                        cache._mem_entries.pop(identity, None)
                        if revision==cache._mem_entries.revision:cache._mem_entries.touch(identity)
