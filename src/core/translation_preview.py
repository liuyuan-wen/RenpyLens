"""Request-owned previews shared by foreground, lookahead and retranslation."""
from collections import OrderedDict
from copy import deepcopy
from dataclasses import asdict, replace
from contextlib import nullcontext
from concurrent.futures import CancelledError
import threading
import time
import uuid
import weakref

from i18n import tr
from translation_stream import visible_stream_text


from renpylens_sdk.translation_types import BatchRequest, BatchResult, TranslationProgress
from renpylens_sdk.names import checked_batch_name_updates
from renpylens_sdk.contracts import CancellationSignal, call_cancelled
from core import logging as journal
from renpylens_semantics.story_identity import digest


def prefetch_input(row):
    source = row.get('source') or row.get('what')
    return digest([source, row.get('display_text') or source, row.get('token_values') or {},
                   row.get('story_scope') or (), row.get('typography') or {},
                   row.get('who') or row.get('speaker') or '', row.get('character_id') or ''])


class PrefetchBudget:
    """Share active occurrence claims across both wire formats and page advances."""
    def __init__(self):
        self.lock = threading.Lock()
        self.active = {}
        self.attempts = OrderedDict()
        self.selection = ()

    def open_menu(self, session, graph, menu):
        with self.lock:
            if self.selection[:3] == (session, graph, menu):
                self.selection = ()

    def select(self, session, graph, menu, index):
        with self.lock:
            self.selection = (session, graph, menu, index)

    def reserve(self, host, page, rows, *, route=(), clear_epoch=(), storage_token=None, inputs=None):
        limit = max(0, min(20, host.config.get('prefetch_count', 10)))
        scope = (host.cache.scope_token() if storage_token is None else storage_token,
                 host.branch_cache_epoch, host.prefetch_policy.generation, page[:2])
        owner, keys, picked = object(), {}, []
        with self.lock:
            remaining = limit - sum(key[0] == scope for key in self.active)
            selected = self.selection if self.selection[:2] == page[:2] else ()
            for row in rows:
                if remaining <= 0:
                    break
                identity = row['id']
                path = tuple(map(tuple, row.get('choice_path') or route)) or selected
                compatible = inputs[identity] if inputs is not None else prefetch_input(row)
                key = (scope, path, identity, compatible, tuple(clear_epoch or ()))
                attempts, retry_at, failed_page = self.attempts.get(key, (0, 0, None))
                if identity in keys or key in self.active:
                    continue
                # Bound automatic retries on a stationary page. A real page
                # advance brings the gap closer and earns one new attempt.
                if attempts >= 2:
                    if time.monotonic() >= retry_at:
                        attempts = 0
                    elif page[2] <= failed_page:
                        continue
                    else:
                        attempts = 1
                keys[identity] = (key, attempts)
                picked.append(row)
                remaining -= 1
            self.active.update((key, owner) for key, _ in keys.values())
        return (owner, keys, page[2]), picked

    def finish(self, claim, ids, completed=(), *, refund=False):
        if claim is None:
            return False
        owner, keys, page_version = claim
        retryable = False
        with self.lock:
            for identity in ids:
                key, previous = keys[identity]
                if self.active.get(key) is not owner:
                    continue
                del self.active[key]
                if refund:
                    continue
                if identity in completed:
                    self.attempts.pop(key, None)
                    continue
                attempts = previous + 1
                self.attempts[key] = attempts, time.monotonic() + 30, page_version
                self.attempts.move_to_end(key)
                retryable |= attempts < 2
            while len(self.attempts) > 4096:
                self.attempts.popitem(last=False)
        return retryable


class StoryRequestCancellation:
    """Keep requests valid across pages until their translation scope expires."""
    def __init__(self, host, epoch, branch_revision=None, *, advanced=False, policy_generation=None, lease=None):
        self.host, self.epoch = host, epoch
        self.policy_generation = (host.prefetch_policy.generation
            if advanced and policy_generation is None else policy_generation)
        self.advanced = advanced
        self.event = None
        if advanced:
            identity, self.event = lease or host.prefetch_policy.lease(branch_revision, host.prefetch_branch_state())
            weakref.finalize(self, host.prefetch_policy.release, identity)

    def is_set(self):
        host = self.host
        if host.closing or self.epoch != host.branch_cache_epoch:
            return True
        if self.advanced:
            return self.policy_generation != host.prefetch_policy.generation or self.event.is_set()
        return False


def _check_cancelled():
    signal = call_cancelled.get()
    if signal is not None and signal.is_set():
        raise CancelledError('Translation request is no longer needed')


def _menu_choice_groups(groups, items, histories, contexts):
    """Same-menu alternatives share a prefix; they do not precede one another."""
    if items is None:
        return groups

    def menu(index):
        item = items[index]
        path = item.get('choice_path') or []
        node = item.get('node_id') or (path[-1][0] if path else None)
        if item.get('entry_type') != 'choice' or not node or (path and path[-1][0] != node):
            return None
        return node, tuple(tuple(step) for step in path[:-1])

    def same_prefix(left, right):
        return ((contexts is None or contexts[left] == contexts[right]) and
                (histories is None or histories[left] == histories[right]))

    siblings = set()
    for index in range(1, len(items)):
        if menu(index) is not None and menu(index) == menu(index-1) and same_prefix(index-1, index):
            siblings.update((index-1, index))
    if not siblings:
        return groups
    runs = []
    for group in groups:
        for index in group:
            previous = runs[-1][-1] if runs else None
            key = menu(index) if index in siblings else None
            # Retain native route groups for dialogue, and isolate choices from
            # their predicted consequences before joining sibling alternatives.
            continuous = previous is not None and index == previous + 1
            sibling = continuous and key is not None and previous in siblings and key == menu(previous) and same_prefix(previous, index)
            native_run = continuous and key is None and previous not in siblings and previous in group
            if not (sibling or native_run):
                runs.append([])
            runs[-1].append(index)
    return runs


def translate_groups(translator, request, choice_paths, on_progress, histories=None, contexts=None, on_result=None, policy=None, items=None):
    """Keep route prefixes separate, while batching same-menu alternatives."""
    groups = policy.try_call('groups', dict(entries=[asdict(entry) for entry in request.entries],
        paths=choice_paths, contexts=contexts,
        histories=[[asdict(entry) for entry in rows] for rows in histories] if histories is not None else None)) if policy and policy.available else None
    if groups is None:
        groups = [[index] for index in range(len(request.entries))]
    groups = _menu_choice_groups(groups, items, histories, contexts)
    combined = BatchResult([''] * len(request.entries), pending=set(range(len(request.entries))))
    for indices in groups:
        _check_cancelled()
        progress = lambda event: on_progress(replace(event, index=indices[event.index]))
        result = translator.translate_batch(
            replace(request, entries=tuple(request.entries[index] for index in indices),
                    history=histories[indices[0]] if histories is not None else request.history,
                    histories=tuple(histories[i] for i in indices) if histories is not None else None), on_progress=progress)
        if on_result is not None:
            on_result(indices, result)
        for position, index in enumerate(indices):
            combined.translations[index] = result.translations[position]
            combined.style_spans[index] = result.style_spans.get(position,[])
            if position in result.speaker_translations:
                combined.speaker_translations[index] = result.speaker_translations[position]
            if position not in result.pending:
                combined.pending.discard(index)
            if position in result.failures:
                combined.failures[index] = result.failures[position]
        combined.name_updates.extend(replace(update, index=indices[update.index]) for update in result.name_updates)
        if result.error:
            combined.error = result.error
            break
    return combined


def preview_scope(host):
    return (host.cache.game_id, host.config["target_lang"], host.branch_cache_epoch)


def content_revision(row):
    return tuple((row or {}).get(key) for key in ("translation", "is_manual", "updated_at"))


def names_for_archive(request, updates):
    entries = [asdict(entry) for entry in request.entries]
    records = []
    for update in updates:
        if update.history_index is not None:
            history = request.histories[update.index] if request.histories else request.history
            entry = history[update.history_index]
            update = replace(update, index=len(entries), history_index=None)
            flags = {} if request.entity_protocol=='source-v1' else dict(fill_missing_gender=True,
                fill_missing_name=request.collect_name_translations or
                update.entity_type in ('place','organization','object','term'))
            entries.append({'source':entry.source,'character':{**entry.character,**flags}})
        records.append(asdict(update))
    return entries, records


def stream_batch(host, translator, texts, *, force=False, preview_request=None, expected_epoch=None,
                 history_snapshot=(), history_snapshots=None, choice_paths=None, entry_ids=None,
                 expected_versions=None, cancel=None, on_result=None, story_items=None, defer_names=None,
                 claim_owner=None, write_scope=None, **kwargs):
    from core import logging as journal
    preparation_started=time.perf_counter()
    scope = preview_scope(host)
    if ((expected_epoch is not None and scope[2] != expected_epoch)
            or kwargs.get("target_lang", scope[1]) != scope[1]):
        raise CancelledError("Translation scope changed before the request started")
    if history_snapshot:
        kwargs['history'] = host.history_entries(history_snapshot)
    context_ms=history_ms=None
    histories = None
    if history_snapshots is not None:
        if story_items and 'characters' not in kwargs:
            count = host.config.get('history_count',8)
            snapshots = [snapshot[-count:] if count else () for snapshot in history_snapshots]
            history_rows = [row for rows in snapshots for row in rows]
            began=time.perf_counter()
            profiles = host.cache.translation_context(scope[0],[*story_items,*history_rows])
            context_ms=round((time.perf_counter()-began)*1000)
            began=time.perf_counter()
            translations = host.cache.get_many(ids=list(dict.fromkeys(
                row['id'] for row in history_rows if row.get('id')))) if history_rows else {}
            history_ms=round((time.perf_counter()-began)*1000)
            offset = len(story_items)
            kwargs['characters'] = profiles[:offset]
            histories = []
            for snapshot in snapshots:
                end = offset + len(snapshot)
                histories.append(host.history_entries(snapshot,profiles=profiles[offset:end],translations=translations))
                offset = end
        else:
            histories = [host.history_entries(snapshot) for snapshot in history_snapshots]
    histories_finished=time.perf_counter()
    if histories is not None:
        kwargs['history']=histories[0] if histories else ()
        kwargs['histories']=histories
    keys=list(entry_ids) if entry_ids is not None else list(texts)
    entry_versions = expected_versions if expected_versions is not None else (
        {key:host.cache.entry_version(key) for key in keys} if entry_ids is not None else {})
    if entry_ids is not None:kwargs['ids']=keys
    extract_names = host.config.get('auto_collect_names', True) and bool(scope[0])
    source_entities=host.config.get('entity_protocol')=='source-v1'
    kwargs['entity_protocol']='source-v1' if source_entities else 'legacy'
    kwargs['extract_names'] = extract_names or source_entities
    kwargs['collect_name_translations'] = source_entities or not host.config.get('keep_original_names', False)
    versions_finished=time.perf_counter()
    name_snapshot = host.cache.characters.snapshot(scope[0]) if extract_names else None
    if extract_names and write_scope is None:
        write_scope=host.cache.scope_token()
    names_finished=time.perf_counter()
    journal.emit('translation','translation.request_context_timing',
        scope_and_history_ms=round((histories_finished-preparation_started)*1000),
        character_context_ms=context_ms,history_lookup_ms=history_ms,
        entry_setup_ms=round((versions_finished-histories_finished)*1000),
        name_snapshot_ms=round((names_finished-versions_finished)*1000),count=len(texts))
    request = preview_request or uuid.uuid4().hex
    with host.inflight_lock:
        host.inflight_revision += 1
        claims = {text: host.inflight_meta.get(text) for text in keys}
        if claim_owner is not None and any(not claim or claim.get('owner')!=claim_owner for claim in claims.values()):
            raise CancelledError('Previous lookahead claim was promoted to the visible page')
        for claim in claims.values():
            if claim is not None:
                claim.update(stream_request=request, stream_running=True, activity=time.monotonic())
    records = {}
    published = {}
    job_id = journal.context_fields().get('job_id')
    with host.preview_lock:
        for text in keys:
            row = host.cache.get_entry(text)
            records[text] = {"request": request, "scope": scope, "text": "", "force": force and row is not None,
                             "version": content_revision(row), 'diagnostic':journal.context_fields()}
            host.translation_previews[text] = records[text]

    def publish(indices, result):
        changed, texts, styles, speakers = [], [], {}, {}
        for position,(index,value) in enumerate(zip(indices, result.translations)):
            if not value or position in result.pending or position in result.failures:
                continue
            style = result.style_spans.get(position, [])
            speaker = result.speaker_translations.get(position, '')
            candidate = (value, style, speaker)
            if published.get(index) == candidate:
                continue
            styles[len(changed)] = style
            if speaker:
                speakers[len(changed)] = speaker
            changed.append(index)
            texts.append(value)
            published[index] = candidate
        if changed:
            on_result(changed, BatchResult(texts, style_spans=styles, speaker_translations=speakers))

    def progress(event: TranslationProgress):
        _check_cancelled()
        if preview_scope(host) != scope:
            return
        now = time.monotonic()
        records[keys[event.index]]['diagnostic'].update(journal.context_fields())
        if job_id:host.translation_jobs.progress(job_id, 'streaming')
        with host.inflight_lock:
            host.inflight_revision += 1
            for text, claim in claims.items():
                if claim is not None and host.inflight_meta.get(text) is claim:
                    claim["activity"] = now
            text = keys[event.index]
            claim = claims[text]
            if claim is not None and host.inflight_meta.get(text) is not claim:
                return
        with host.preview_lock:
            if host.translation_previews.get(text) is not records[text]:
                return
            first_text = not records[text]["text"] and bool(event.text)
            records[text]["text"] = "" if event.state == "reset" else visible_stream_text(
                event.text, pending=event.state == "partial")
            records[text]['style_spans'] = deepcopy(event.style_spans)
        if event.state == 'validated' and on_result is not None:
            publish([event.index], BatchResult([event.text], style_spans={0:event.style_spans},
                                               speaker_translations={0:event.speaker_translation}))
            return
        if text == (host.current_dialogue_item or {}).get("id") or text in {row.get("id") for row in host.current_choice_items}:
            host.queue_provider_preview(immediate=first_text or event.state != "partial")

    try:
        batch = BatchRequest.from_texts(texts, **kwargs)
        token = call_cancelled.set(CancellationSignal(call_cancelled.get(), cancel))
        try:
            _check_cancelled()
            journal.emit('translation','translation.provider_dispatched',
                         preview_and_batch_ms=round((time.perf_counter()-names_finished)*1000))
            if choice_paths and len(batch.entries)>1:
                outcome = translate_groups(translator, batch, choice_paths, progress, histories, history_snapshots,
                                           publish if on_result else None, host.prefetch_policy, story_items)
            else:
                outcome = translator.translate_batch(batch, on_progress=progress)
                if on_result is not None:
                    publish(range(len(batch.entries)), outcome)
            _check_cancelled()
        finally:
            call_cancelled.reset(token)
        accepted = {index for index, value in enumerate(outcome.translations)
                    if value and index not in outcome.failures and index not in outcome.pending
                    and (entry_ids is None or (entry_versions[keys[index]] is not None
                         and host.cache.entry_version(keys[index]) == entry_versions[keys[index]]))}
        outcome.name_updates = checked_batch_name_updates(outcome.name_updates, batch, accepted)
        if extract_names and outcome.name_updates and preview_scope(host) == scope and not host.closing:
            entries, updates = names_for_archive(batch,outcome.name_updates)
            def apply_names():
                if host.closing or preview_scope(host)!=scope:return
                changed = host.cache.commit_names(entries, updates,
                    name_snapshot, scope=write_scope,
                    collect_name_translations=batch.collect_name_translations,
                    valid=lambda: preview_scope(host) == scope and not host.closing)
                if changed:
                    host.interface_names_changed(scope[0])
                    host.queue_stream_preview(immediate=True)
            if defer_names is not None:
                def observe():
                    try:apply_names()
                    except Exception as error:journal.exception('translation','translation.names_observation_failed',error)
                defer_names(observe)
            else:apply_names()
        return outcome
    except Exception:
        clear_previews(host, keys, request=request)
        with host.inflight_lock:
            host.inflight_revision += 1
            for claim in claims.values():
                if claim is not None and claim.get("stream_request") == request:
                    claim["stream_running"] = False
        raise


def clear_previews(host, texts, *, request=None, notify=True):
    removed = False
    with host.preview_lock:
        for text in texts:
            record = host.translation_previews.get(text)
            if record and (request is None or record["request"] == request):
                host.translation_previews.pop(text, None)
                removed = True
    if removed and notify:
        host.queue_stream_preview(immediate=True)
