"""Render and translate visible Ren’Py pages independently of the ordered visit log."""
from collections import OrderedDict
from concurrent.futures import CancelledError
from dataclasses import dataclass
from threading import Timer
import time
import uuid

from core import logging as journal
from core.game_submission import submission_paused
from core.dialogue_identity import cache_item, visible_entry_id
from core.interface_localization import translated_speaker, ui_name_labels
from core.page_snapshot import cached_page
from core.translation_preview import names_for_archive
from characters import character_context
from renpylens_sdk.contracts import ServiceError
from renpylens_sdk.names import checked_batch_name_updates
from renpylens_sdk.translation_quality import validate_translation
from renpylens_sdk.translation_types import BatchRequest, TranslationHistoryEntry
from renpylens_semantics.render_pack import ui_name_key
from renpylens_semantics.story_identity import story_key, translation_id
from translation_errors import describe_translation_error
from translation_stream import visible_stream_text


def history_translation(row):
    for key in ('translation', 'resolved_translation'):
        value = row.get(key)
        if isinstance(value, str) and value:
            return value
    return ''


@dataclass(eq=False)
class StoryRequest:
    keys: tuple
    background: bool
    page: tuple
    sent: bool = False
    cooldown_seconds: int = 0
    replacement: tuple[str, str | None, tuple] | None = None


class VisibleDialogue:
    def __init__(self, host):
        self.host = host
        self.current = None
        self.visible_since = 0.0
        self.pending_translation = None
        self.results = OrderedDict()
        self.inflight = set()
        self.requests = {}
        self.deferred_forecast = None
        self.latest_forecast = None
        self.previews = {}
        self.profiles = {}
        self.profile_catalog = None
        self.speaker_labels = None, {}
        self.name_snapshots = {}

    def publish_catalog(self, scope, profiles, name_snapshot):
        self.profile_catalog = scope, profiles
        self.name_snapshots = {scope:name_snapshot} if name_snapshot is not None else {}
        self.speaker_labels = scope, ui_name_labels(self.host.config, profiles)

    def refresh_speaker(self, scope):
        with self.host._publication_lock:
            if not self.current or self.current[0] != self.scope() or self.current[0][:2] != scope:
                return
            _, event, items = self.current
            _, labels = self.speaker_labels
            page = self.host._published_page
            if not page or self.page_key(event) != self.page_key(page['story']):
                return
            for item in items:
                if item['entry_type'] != 'dialogue' or not item['who']:
                    continue
                label = labels.get(ui_name_key(item['character_id'], item['who']))
                if label and label != page['speaker']['translation']:
                    self.paint()
                break

    def scope(self):
        host = self.host
        return host.cache.game_id, host.config['target_lang'], host.branch_cache_epoch

    @staticmethod
    def page_key(event):
        return event['session_id'], event['graph_id'], event['state_version']

    def owns_wire(self,event):
        raw = event.get('current_segment',event.get('current')) or {}
        history = event.get('native_history') or {}
        return (event.get('live_page_protocol')==2 and not raw.get('screen_text')
                and bool(raw.get('source','').strip() or self.choices(event))
                and isinstance(history.get('entries'),list)
                and (not event.get('story_scope') or self.story_scope(event))
                and (event.get('pack_game_id'),event.get('pack_target_lang'))==self.scope()[:2])

    def story_scope(self, event):
        scope = event.get('story_scope')
        runtime = getattr(self.host, 'runtime_story', None)
        return tuple(scope) if scope and runtime and runtime.matches(scope, self.host.config) else ()

    @staticmethod
    def choices(event):
        if not event.get('menu_active'):
            return ()
        return [row for row in (event.get('choice_segments') or event.get('choices') or ())
                if isinstance(row,dict) and type(row.get('choice_index')) is int and row.get('source','').strip()]

    def capture(self, event, scope):
        raw = event.get('current_segment',event.get('current')) or {}
        if not raw and event.get('what'):
            raw = {'source':event['what'],'display_text':event['what']}
        rows = []
        if raw.get('source','').strip():
            row = self.capture_item(event,scope,raw)
            row.update(resolved_translation=event.get('resolved_body',''),resolved_entry=event.get('resolved_entry',''))
            rows.append(row)
        for choice in self.choices(event):
            rows.append(self.capture_item(event,scope,choice,choice['choice_index']))
        return rows,event['native_history']

    def capture_item(self, event, scope, raw, index=None):
        source = str(raw.get('source') or raw.get('what') or '').strip()
        is_choice = index is not None
        speaker = '' if is_choice else self.host.normalize_speaker(raw.get('who') or event.get('who',''))
        character = '' if is_choice else (raw.get('character_id') or event.get('character_id',''))
        visit = event.get('render_visit','')
        context = event.get('render_context','')
        pack = event.get('pack_context','')
        binding = pack or context or visit
        # Exact visit is the fallback when the engine cannot prove the prefix.
        route = binding or event.get('history_position',{}).get('visit') or self.page_key(event)
        node = raw.get('node_id') or event['node_id']
        script = raw.get('script_node',event.get('script_node',''))
        scope_key = self.story_scope(event)
        key = story_key(script, 'choice' if is_choice else 'dialogue', source, speaker, character,
                        index, raw.get('token_values')) if scope_key else ''
        identity = (translation_id(scope_key,key) if key else visible_entry_id(
            *scope[:2], event['graph_id'], node, speaker, character, source,
            raw.get('display_text') or source, raw.get('token_values',{}), route,index))
        item = dict(raw, id=identity, source=source, what=source, speaker=speaker, who=speaker,
                    character_id=character, entry_type='choice' if is_choice else 'dialogue',
                    node_id=raw.get('node_id') or event['node_id'],display_text=raw.get('display_text') or source,
                    render_graph=event['graph_id'], render_visit=visit,
                    render_context=context, pack_context=pack,
                    script_node=script, story_key=key, story_scope=list(scope_key))
        if is_choice:
            item['choice_path']=[[node,index]]
        return item

    def receive(self, event):
        host = self.host
        submission = host.game_submission.capture()
        received = time.monotonic()
        scope = self.scope()
        items, history = self.capture(event, scope)
        config = dict(host.config)
        count = config.get('history_count', 8)
        prefix = tuple(history['entries'][-max(8,count):])
        with host._publication_lock:
            if host.closing or scope != self.scope() or host._page_was_left(
                    (event['session_id'],event['state_version']),event['graph_id']):
                return
            if not self.current or self.current[0] != scope or self.page_key(self.current[1]) != self.page_key(event):
                self.visible_since = received
                self.latest_forecast = None
                for key in tuple(self.previews):
                    if key not in self.requests:
                        self.previews.pop(key)
            self.deferred_forecast = None
            self.current = (scope, event, items)
            for row in items:
                key = scope, row['id']
                owner = self.requests.get(key)
                if not row.get('resolved_translation') and owner and owner.background and not owner.sent:
                    self.release(owner)
                elif not owner:
                    self.previews.pop(key, None)
            self.paint()
            self.cancel_pending_translation()
            if not submission.allowed:
                host._resume_after_game_job(submission)
                return
            complete = bool(history.get('complete'))
            delay = config.get('debounce_ms', 100) / 1000 - (time.monotonic() - self.visible_since)
            if delay > 0:
                def on_stable_page():
                    with host._publication_lock:
                        if self.pending_translation is not timer:
                            return
                        self.pending_translation = None
                    submission.run(self.schedule_page, scope, event, items, prefix, complete, config)

                timer = Timer(delay, on_stable_page)
                timer.daemon = True
                self.pending_translation = timer
                timer.start()
                return
        submission.run(self.schedule_page, scope, event, items, prefix, complete, config)

    def cancel_pending_translation(self):
        with self.host._publication_lock:
            if self.pending_translation is not None:
                self.pending_translation.cancel()
                self.pending_translation = None

    def schedule_page(self, scope, event, items, prefix, complete, config):
        host = self.host
        session, graph, version = self.page_key(event)

        def still_visible():
            return (not host.closing and self.current is not None and self.current[0] == scope
                    and self.page_key(self.current[1]) == (session, graph, version)
                    and not host._page_was_left((session, version), graph))

        # A menu must not inherit the response time of dialogue behind it.
        for kind in ('choice', 'dialogue'):
            self.schedule(scope, event, [row for row in items if row['entry_type'] == kind],
                          prefix, complete, config, guard=still_visible)

    def release(self, job, *, preserve_status=False):
        for key in job.keys:
            if self.requests.get(key) is job:
                self.requests.pop(key)
                self.inflight.discard(key)
                if not preserve_status:
                    self.previews.pop(key,None)

    def schedule(self, scope, event, items, prefix, complete, config, *, background=False,
                 guard=None, prefixes=None):
        host = self.host
        submission = host.game_submission.capture()
        with host._publication_lock:
            if not submission.allowed or scope != self.scope() or (guard is not None and not guard()):
                return False
            missing = [row for row in {row['id']:row for row in items}.values()
                       if not row.get('resolved_translation') and (scope,row['id']) not in self.results
                       and (scope,row['id']) not in self.inflight]
            if not missing:
                return True
            keys = tuple((scope,row['id']) for row in missing)
            job = StoryRequest(keys, background, self.page_key(event))
            self.requests.update((key,job) for key in keys)
            self.inflight.update(keys)
        count = config.get('history_count',8)
        catalog = self.profile_catalog
        profiles = catalog[1] if catalog and catalog[0]==scope[:2] else ()
        submission.run(self.submit,job,scope,missing,prefix,complete,config,count,profiles,prefixes=prefixes)
        return True

    def forecast(self, event):
        """Use the same request ownership for predicted and visible occurrences."""
        host = self.host
        submission = host.game_submission.capture()
        story_scope = self.story_scope(event)
        if not story_scope:
            return
        with host._publication_lock:
            active = self.current
            config = dict(host.config)
            limit = config.get('prefetch_count', 0)
            if (not limit or not active or self.page_key(active[1]) != self.page_key(event)
                    or self.story_scope(active[1]) != story_scope
                    or host._page_was_left((event['session_id'],event['state_version']),event['graph_id'])):
                return
            self.latest_forecast = event
            if not submission.allowed:
                return
        scope,current,shown = active
        policy = host.prefetch_policy
        generation = policy.generation

        def current_forecast():
            return (submission.allowed and not host.closing and policy.available and self.current is active and scope == self.scope()
                    and policy.generation == generation and limit == host.config.get('prefetch_count')
                    and (not host.prefetch_wire_modes or event.get('prefetch_generation') == host.prefetch_wire_generation)
                    and story_scope == self.story_scope(event)
                    and not host._page_was_left((event['session_id'],event['state_version']),event['graph_id']))

        count = config.get('history_count',8)
        branch_limit = min(limit, 20) if policy.mode == 'basic' else limit
        history = current.get('native_history') or {}
        prefix = tuple(history.get('entries',())[-max(8,count):])
        complete = bool(history.get('complete'))
        index = host.runtime_story.index(story_scope)
        visible_ids = {row['id'] for row in shown}
        indexed = {}

        def candidates(raw_items):
            result = []
            for raw in raw_items:
                if not isinstance(raw,dict) or not raw.get('script_node') or raw.get('speculative'):
                    break
                if not str(raw.get('source') or raw.get('what') or '').strip():
                    break
                item = self.capture_item({**event,'who':'','character_id':''}, scope, raw, raw.get('choice_index'))
                key = item['id']
                if item['story_key'] and key not in indexed:
                    indexed[key] = index.get(key) or {}
                result.append(item)
            return result

        linear = candidates(event.get('linear') or event.get('prefetch') or ())
        if event['type']=='prefetch':
            submission.run(self.plan_linear, scope, event, linear, shown, indexed, prefix, complete, config, current_forecast)
            return
        options, continuations = [], []
        for branch in event.get('branches',()):
            if not isinstance(branch,dict) or type(branch.get('choice_index')) is not int:
                continue
            choice = dict(source=branch.get('choice',''), script_node=branch.get('script_node',''),
                          node_id=branch.get('menu_id'),choice_index=branch.get('choice_index'))
            path = [[branch.get('menu_id'),branch['choice_index']]]
            # Nested alternatives get their own context when reached. Their
            # results must not share one model batch with this branch's prefix.
            items = []
            for row in branch.get('items',()):
                if not isinstance(row,dict) or row.get('choice_path',path) != path:
                    break
                items.append(row)
            option = candidates([choice])
            options.extend(option)
            continuations.append((candidates(items[:max(0, branch_limit-1)]), option))
        with host._publication_lock:
            if not current_forecast():
                return
            for row in linear + options:
                self.resolve_forecast_row(scope, row, indexed)
            for items, _ in continuations:
                for row in items:
                    self.resolve_forecast_row(scope, row, indexed)
            branch_prefix = prefix + self.visible_history(scope, shown) + tuple(linear)
        submission.run(self.schedule,scope,event,[row for row in options if row['id'] not in visible_ids],
                      branch_prefix,complete,config,background=True,guard=current_forecast)
        for items, option in continuations:
            submission.run(self.schedule,scope,event,[row for row in items if row['id'] not in visible_ids],
                          branch_prefix + tuple(option),complete,config,background=True,guard=current_forecast)

    def visible_history(self, scope, shown):
        return tuple({**row, 'resolved_translation':history_translation(self.results.get((scope,row['id']), {}))
                     or history_translation(row)} for row in shown if row['entry_type'] == 'dialogue')

    def resolve_forecast_row(self, scope, row, indexed):
        saved = indexed.get(row['id'], {})
        recent = self.results.get((scope,row['id']), {})
        if saved.get('is_manual') and not recent.get('is_manual'):
            saved, recent = recent, saved
        row['resolved_translation'] = history_translation(recent) or history_translation(saved)

    def plan_linear(self, scope, event, linear, shown, indexed, prefix, complete, config, guard):
        host = self.host
        visible_ids = {row['id'] for row in shown}
        candidates = {}
        for row in linear:
            if row['id'] not in visible_ids:
                candidates.setdefault(row['id'], row)

        def state():
            return tuple((self.results.get((scope,key)), (scope,key) in self.inflight) for key in candidates)

        for _ in range(3):
            with host._publication_lock:
                if not guard():
                    return
                snapshot = state()
                before = prefix + self.visible_history(scope, shown)
                for row in linear:
                    self.resolve_forecast_row(scope, row, indexed)
            ready = {key for key, row in candidates.items() if row['resolved_translation']}
            inflight = [key for key, (_, owned) in zip(candidates, snapshot) if owned]
            # Keep the contiguous translated prefix for the planner's refill threshold.
            # Later cache hits are context, and do not take up space in a new batch.
            projection = []
            missing = []
            for key, row in candidates.items():
                if key not in ready:
                    missing.append(key)
                elif missing:
                    continue
                projection.append({'id':key,'what':row['what']})
            revision = uuid.uuid4().hex
            try:
                plan = host.prefetch_policy.try_call('plan', dict(revision=revision, items=projection,
                    choices=[], branches=[], cached=sorted(ready), inflight=inflight,
                    count=config['prefetch_count'], menu_id='', branch_menu_id=''))
            except CancelledError:
                return
            if plan is None:
                return
            if plan['revision'] != revision:
                raise ServiceError('INVALID_RESULT', 'Prefetch plan revision differs')

            def unchanged():
                return guard() and snapshot == state()

            selected = [candidates[row['id']] for row in plan['items']]
            if not selected:
                with host._publication_lock:
                    if not unchanged():
                        continue
                    limit = config['prefetch_count']
                    blockers = set(inflight).intersection(missing[:limit])
                    self.deferred_forecast = ((event,scope,blockers,guard)
                        if blockers and plan['cached_ahead'] < limit else None)
                    return
            route = before + tuple(linear)
            window = max(8,config.get('history_count',8))
            wanted = {row['id'] for row in selected}
            prefixes = {}
            for position, row in enumerate(linear, len(before)):
                if row['id'] in wanted:
                    prefixes.setdefault(row['id'], route[max(0,position-window):position])
            if self.schedule(scope,event,selected,before,complete,config,background=True,
                             guard=unchanged,prefixes=prefixes):
                return

    def submit(self, job, scope, missing, prefix, complete, config, count, profiles, *, prefixes=None):
        host = self.host
        source_entities=config.get('entity_protocol')=='source-v1'
        entry_prefixes = [prefixes[row['id']] if prefixes is not None else prefix for row in missing]
        histories = [tuple(row for row in (rows[-count:] if count else ())
                           if row.get('what') or row.get('display_text') or row.get('source'))
                     for rows in (entry_prefixes if prefixes is not None else (prefix,))]
        rows = {id(row):row for row in missing}
        rows.update((id(row),row) for history_rows in histories for row in history_rows)
        contexts = dict(zip(rows, character_context(profiles, list(rows.values()))))
        for context in contexts.values():
            context['screen_text'] = False

        def wire_history(history_rows):
            return [TranslationHistoryEntry(row.get('what') or row.get('display_text') or row['source'],
                        history_translation(row), character=contexts[id(row)]) for row in history_rows]

        typed_histories = [wire_history(history_rows) for history_rows in histories]

        request = BatchRequest.from_texts([row['source'] for row in missing], ids=[row['id'] for row in missing],
            source_lang=config['source_lang'], target_lang=scope[1], game_title=host.game_title,
            characters=[contexts[id(row)] for row in missing],
            token_values=[row.get('token_values',{}) for row in missing],
            typographies=[row.get('typography',{}) for row in missing],
            history=typed_histories[0], histories=typed_histories if prefixes is not None else None,
            extract_names=source_entities or bool(config.get('auto_collect_names',True)),
            collect_name_translations=source_entities or not config.get('keep_original_names',True),
            entity_protocol=config.get('entity_protocol','legacy'))
        worker = self.translate_replacement if job.replacement else self.translate
        purpose = 'retranslate' if job.replacement else 'prefetch' if job.background else 'realtime'
        if not host.start_translation_job(worker, (scope, missing, entry_prefixes, complete, config, request, job),
                                          purpose=purpose,
                                          background=job.background, entry_ids=[row['id'] for row in missing]):
            with host._publication_lock:
                self.release(job)
                if self.matches(scope,job.keys):
                    from i18n import tr
                    if job.replacement:
                        host.set_status('desktop.queue_busy')
                    else:
                        self.previews.update({key:str(tr('desktop.queue_busy')) for key in job.keys})
                    self.paint()

    def retranslate_current(self):
        """Handle an explicit retry from the published page, not the ordered visit cursor."""
        host = self.host
        if not host.game_submission.capture().allowed:
            return True
        with host._publication_lock:
            page = host._published_page
            if not page or page['data'].get('live_page_protocol') != 2:
                return False
            if not self.current or page['is_partial'] or not page['data'].get('can_retranslate'):
                return True
            scope, event, items = self.current
            if self.page_key(event) != self.page_key(page['story']):
                return True
            item = next((row for row in items if row['entry_type'] == 'dialogue'), None)
            if item is None:
                return True
            key = scope, item['id']
        target = page['data']['id']
        cache_scope = host.cache.scope_token()
        entry = host.cache.get_entry(target)
        if target != item['id'] and (not entry or entry['id'] != target or entry['source'] != item['source']):
            target = item['id']
            entry = host.cache.get_entry(target)
        expected = entry['version'] if entry and entry['id'] == target else None
        with host._publication_lock:
            latest = host._published_page
            if (not latest or latest['is_partial'] or latest['data'].get('id') != page['data']['id']
                    or self.page_key(latest['story']) != self.page_key(event)
                    or not self.matches(scope, (key,)) or key in self.requests or cache_scope[:2] != scope[:2]):
                return True
            job = StoryRequest((key,), False, self.page_key(event), replacement=(target, expected, cache_scope))
            self.requests[key] = job
            self.inflight.add(key)
            self.paint()
        history = event['native_history']
        config = dict(host.config)
        catalog = self.profile_catalog
        profiles = catalog[1] if catalog and catalog[0] == scope[:2] else ()
        host.set_status('status.retranslating', count=1)
        self.submit(job, scope, [item], tuple(history['entries']), bool(history.get('complete')),
                    config, config.get('history_count', 8), profiles)
        return True

    def translate_replacement(self, scope, items, prefixes, complete, config, request, job):
        host = self.host
        item, = items
        key, = job.keys
        target, expected, cache_scope = job.replacement
        cancel = host.cancel

        def current_page():
            current = self.current
            return (current is not None and self.page_key(current[1]) == job.page
                    and self.matches(scope, (key,)) and self.current is current
                    and (not item['story_scope'] or self.story_scope(current[1]) == tuple(item['story_scope'])))

        def relevant():
            return (not host.closing and not cancel.is_set() and self.requests.get(key) is job
                    and current_page())

        from request_policy import admission_relevant
        admission = admission_relevant.set(relevant)
        try:
            if not relevant():
                return
            with host._story_client(True, None, cancel, relevant=relevant) as client:
                outcome = client.translate_batch(request)
            if not relevant():
                return
            if submission_paused(outcome.error):
                return
            if outcome.error:
                raise outcome.error
            quality = validate_translation(item['source'], outcome.translations[0] if outcome.translations else '')
            if not quality.valid or 0 in outcome.pending or 0 in outcome.failures:
                from i18n import tr
                raise ValueError(str(tr('translation.error_output')))
            record = {**cache_item(item, prefixes[0], config, complete=complete), 'id':target,
                      'translation':quality.text, 'style_spans':outcome.style_spans.get(0, []),
                      'speaker_translation':translated_speaker(outcome.speaker_translations.get(0, ''),
                                                               item['who'], item['character_id'])}
            if not host.cache.commit_machine([record], scope=cache_scope, expected_versions={target:expected},
                    strict_versions=True, replace_machine=True, replace_manual=expected is not None,
                    create_missing=expected is None, valid=relevant):
                raise ServiceError('EDIT_CONFLICT', 'The selected dialogue has changed')
            saved = host.cache.get_entry(target)
            if not saved or saved['id'] != target or not saved.get('translation'):
                return
            if item['story_key']:
                self.publish_index(tuple(item['story_scope']),
                    [{**self.render_record(item, saved), 'entry_id':target}], replace_manual=True)
            with host._publication_lock:
                if scope == self.scope():
                    self.results[key] = {**saved, 'retranslated':True}
                if current_page():
                    host.set_status('status.retranslate_done', done=1, total=1)
            host.refresh_texts(selected_source=item['source'])
        except CancelledError:
            pass
        except Exception as error:
            if submission_paused(error):
                return
            journal.exception('translation', 'translation.retranslate.failed', error, entry_id=target)
            if relevant():
                host.set_status('status.retranslate_failed', detail=describe_translation_error(error))
        finally:
            admission_relevant.reset(admission)
            with host._publication_lock:
                self.release(job)
                # A later visit can share the cache identity. Refresh its
                # button after release even though the old job cannot save.
                if self.matches(scope, (key,)):
                    self.paint()

    def matches(self, scope, keys):
        current = self.current
        return (current is not None and scope == self.scope() == current[0]
                and any((scope,row['id']) in keys for row in current[2])
                and not self.host._page_was_left((current[1]['session_id'],current[1]['state_version']),current[1]['graph_id']))

    def refresh_edits(self):
        current = self.current
        if current is None or current[1].get('display_identity') is None:
            return False
        scope, event, items = current
        changes = {}
        for item in items:
            row = self.host.cache.get_entry(item.get('resolved_entry') or item['id'])
            if row and row.get('is_manual') and row.get('translation'):
                changes[(scope,item['id'])] = {field:row[field] for field in
                    ('id','translation','speaker_translation','style_spans','version','is_manual') if field in row}
        with self.host._publication_lock:
            if self.current is not current or not self.matches(scope, {(scope,item['id']) for item in items}):
                return False
            accepted = False
            for key, candidate in changes.items():
                previous = self.results.get(key, {})
                if (previous.get('id') == candidate.get('id') and previous.get('version')
                        and int(previous['version']) > int(candidate['version'])):
                    continue
                if previous != candidate:
                    self.results[key] = candidate
                    accepted = True
            if accepted:
                self.paint()
        return bool(changes)

    def paint(self):
        from i18n import tr
        host = self.host
        scope,event,items = self.current
        body = None
        can_retranslate = False
        choices = []
        rate_limited = False
        paused = host.game_submission.paused
        label_scope, labels = self.speaker_labels
        if label_scope != scope[:2] or host.config.get('keep_original_names', True):
            labels = {}
        profiles = self.profiles.get(scope[:2], {})
        for row in items:
            key=(scope,row['id'])
            resolved = {'translation':row.get('resolved_translation','')}
            result = self.results.get(key) or resolved
            if (event.get('display_identity') is not None and resolved['translation']
                    and not (result.get('is_manual') or result.get('retranslated'))):
                result = resolved
            owner = self.requests.get(key)
            preview = self.previews.get(key,'') if not paused or (owner and owner.sent) else ''
            projected={**row,**result,'preview':preview}
            if not paused and owner and owner.cooldown_seconds and not projected['preview'] and not projected['translation']:
                label = ('status.choice_rate_limited_waiting' if row['entry_type']=='choice'
                         else 'status.rate_limited_waiting')
                projected['preview'] = str(tr(label, seconds=owner.cooldown_seconds))
                rate_limited = True
            if event.get('display_identity') is not None and result is resolved and resolved['translation']:
                projected['render_cached'] = True
                if row.get('resolved_entry'):
                    projected['id'] = row['resolved_entry']
            if row['entry_type']=='choice':
                choices.append(projected)
            else:
                can_retranslate = owner is None and not paused
                who, character = row['who'], row['character_id']
                profile = profiles.get((who, character), {})
                rendered_name = translated_speaker(result.get('speaker_translation') or event.get('resolved_speaker'),
                                                    who, character)
                projected['display_speaker'] = (
                    rendered_name or labels.get(ui_name_key(character, who), '')
                    or host._display_speaker(who, profile))
                if projected.get('render_cached') and not rendered_name and translated_speaker(
                        projected['display_speaker'], who, character):
                    projected.pop('render_cached')
                body=projected
        page = cached_page(host, event, {}, live_body=body, live_choices=choices)
        page['data']['live_page_protocol'] = 2
        page['data']['can_retranslate'] = can_retranslate
        if rate_limited:
            page['data']['rate_limited'] = True
        if event.get('display_identity') is not None:
            page['story']['display_identity'] = event['display_identity']
        host.publish_page(page, _visible_owner=True, is_partial=page['is_partial'],
            diagnostic={'entry_id':items[0]['id'], 'runtime_session':event['session_id'],
                        'state_version':event['state_version'],'origin':'visible_page',
                        'state':'partial' if page['is_partial'] else 'complete'})

    def translate(self, scope, items, prefixes, complete_prefix, config, request, job):
        host = self.host
        cancel = host.cancel
        keys = job.keys
        name_snapshot = self.name_snapshots.get(scope[:2])
        last_paint = 0.0
        retrying = False
        restart_visible = None
        committed = {}
        archived_versions = {}
        preserve_status = False

        def cooldown(seconds):
            with host._publication_lock:
                job.cooldown_seconds = seconds
                for key in keys:
                    if self.requests.get(key) is job:
                        self.previews.pop(key, None)
                if self.matches(scope, keys):
                    self.paint()

        def progress(update):
            nonlocal last_paint
            if not 0 <= update.index < len(keys):
                return
            if update.state == 'validated':
                result = validated_result(update.index, update.text, update.style_spans, update.speaker_translation)
                if result:
                    publish_results({update.index: result})
                return
            if update.state not in ('partial', 'reset'):
                return
            with host._publication_lock:
                key=keys[update.index]
                if self.requests.get(key) is not job:
                    return
                self.previews[key] = visible_stream_text(update.text) if update.state=='partial' else ''
                now = time.monotonic()
                if (update.state == 'reset' or now-last_paint >= .05) and self.matches(scope,(key,)):
                    last_paint = now
                    self.paint()

        def relevant():
            if scope != self.scope() or host.closing or not all(self.requests.get(key) is job for key in keys):
                return False
            if job.sent and not retrying:
                return True
            if job.background:
                return not host._page_was_left((job.page[0],job.page[2]),job.page[1])
            return self.matches(scope,keys)

        def admitted():
            nonlocal retrying
            with host._publication_lock:
                if not relevant():
                    return False
                job.sent = True
                retrying = False
                return True

        def validated_result(index, value, spans, label):
            row = items[index]
            quality = validate_translation(row['source'], value)
            if quality.valid:
                return dict(translation=quality.text, style_spans=spans,
                            speaker_translation=translated_speaker(label, row['who'], row['character_id']))

        def publish_results(completed):
            if not completed or not relevant():
                return
            with host._publication_lock:
                if cancel.is_set() or scope != self.scope() or host.closing:
                    return
                fresh = {index:result for index,result in completed.items()
                         if result != committed.get(index) and not self.results.get(keys[index], {}).get('is_manual')}
                if not fresh:
                    return
                committed.update(fresh)
                for index,result in fresh.items():
                    key = keys[index]
                    self.results[key] = result
                    self.results.move_to_end(key)
                    self.previews.pop(key, None)
                while len(self.results) > 4096:
                    self.results.popitem(last=False)
                if self.matches(scope, {keys[index] for index in fresh}):
                    self.paint()
                indexed = [self.render_record(items[index], result) for index,result in fresh.items()
                           if items[index]['story_key']]
            if indexed:
                self.publish_index(tuple(items[0]['story_scope']), indexed)
            host._history_observations.submit(self.archive, scope, items, prefixes, complete_prefix,
                                               config, fresh, archived_versions)

        from request_policy import admission_cooldown, admission_relevant, transport_admitted, translation_error_kind
        relevance = admission_relevant.set(relevant)
        admission = transport_admitted.set(admitted)
        feedback = admission_cooldown.set(cooldown)
        try:
            with host._story_client(not job.background,None,cancel,relevant=relevant) as client:
                if not relevant():
                    return
                journal.emit('translation','translation.story_prefetch_request' if job.background else
                             'translation.visible_request',entry_id=items[0]['id'],count=len(items))
                outcome = client.translate_batch(request,on_progress=progress)
                if (not job.background and outcome.error and translation_error_kind(outcome.error) == 'rate_limit'
                        and not any(outcome.translations) and self.matches(scope, keys)):
                    retrying = True
                    outcome = client.translate_batch(request,on_progress=progress)
            completed = {}
            for index,value in enumerate(outcome.translations):
                if index not in outcome.pending and index not in outcome.failures:
                    result = validated_result(index, value, outcome.style_spans.get(index, []),
                                              outcome.speaker_translations.get(index, ''))
                    if result:
                        completed[index] = result
            publish_results(completed)
            if name_snapshot and outcome.name_updates and config.get('auto_collect_names', True):
                host._history_observations.submit(self.archive_names, scope, items, request,
                                                   outcome.name_updates, name_snapshot, archived_versions)
            if submission_paused(outcome.error):
                return
            if outcome.error:
                raise outcome.error
            if not completed and not committed:
                raise ValueError('Visible page translation did not validate')
            missing = [key for index,key in enumerate(keys) if index not in completed and index not in committed]
            if missing and not job.background:
                with host._publication_lock:
                    if self.matches(scope, missing):
                        from i18n import tr
                        self.previews.update({key:str(tr('translation.failed_detail', detail='Invalid result')) for key in missing})
                        preserve_status = True
                        self.paint()
        except CancelledError:
            pass
        except Exception as error:
            if submission_paused(error):
                return
            journal.exception('translation','translation.visible_request_failed',error,entry_id=items[0]['id'])
            with host._publication_lock:
                missing = [key for index,key in enumerate(keys) if index not in committed]
                if self.matches(scope,missing):
                    if not job.background:
                        from i18n import tr
                        self.previews.update({key:str(tr('translation.failed_detail',detail=str(error))) for key in missing})
                        self.paint()
                        preserve_status = True
        finally:
            admission_cooldown.reset(feedback)
            transport_admitted.reset(admission)
            admission_relevant.reset(relevance)
            followup = None
            with host._publication_lock:
                self.release(job, preserve_status=preserve_status)
                page = host._published_page
                if (self.matches(scope, keys) and (host.game_submission.paused or
                        (page and not page['is_partial'] and not page['data'].get('can_retranslate')))):
                    self.paint()
                if job.background:
                    missing = [key for index,key in enumerate(keys) if index not in committed
                               and key not in self.results and key not in self.requests]
                    if missing and self.matches(scope, missing):
                        restart_visible = self.current[1]
                deferred = self.deferred_forecast
                if deferred:
                    forecast, forecast_scope, blockers, guard = deferred
                    if scope == forecast_scope and any(keys[index][1] in blockers for index in committed):
                        self.deferred_forecast = None
                        if guard():
                            followup = forecast
            if restart_visible:
                self.receive(restart_visible)
            if followup is not None:
                self.forecast(followup)

    @staticmethod
    def render_record(item, result):
        row = dict(result, id=item['id'], entry_id=item['id'], source=item['source'],
                   version=result.get('version') or str(time.time_ns()))
        name = result.get('speaker_translation')
        if name:
            row['speaker'] = dict(source=item['who'], character_id=item['character_id'], translation=name)
        return row

    def publish_index(self, scope, rows, *, replace_manual=False):
        host = self.host
        if host.closing or not host.runtime_story.matches(scope,host.config):
            return
        try:
            if replace_manual:
                host.runtime_story.publish(scope, rows, replace_manual=True)
            else:
                host.runtime_story.publish(scope, rows)
        except OSError as error:
            journal.exception('translation','presentation.index_write_failed',error)

    def archive(self, scope, items, prefixes, complete_prefix, config, completed, archived_versions):
        host = self.host
        if scope != self.scope() or host.closing:
            return
        cache = host.cache
        token = cache.scope_token()
        if token[:2] != scope[:2] or scope != self.scope():
            return
        rows = [cache_item(items[index],prefixes[index],config,complete=complete_prefix) for index in completed]
        cache.observe_sources(rows,scope=token,preserve_metadata=True)
        versions = {row['id']:cache.entry_version(row['id']) for row in rows}
        inserts, revisions = [], []
        for index,row in zip(completed, rows):
            identity = row['id']
            if not versions[identity]:
                continue
            value = {**row, **completed[index]}
            if identity not in archived_versions:
                inserts.append(value)
            elif versions[identity] == archived_versions[identity]:
                # A later name projection may refine this request's own early result.
                revisions.append(value)
        for values, replace_machine in ((inserts, False), (revisions, True)):
            if values:
                accepted = cache.accept_machine(values, scope=token, expected_versions=versions,
                    replace_machine=replace_machine, valid=lambda:scope==self.scope())
                archived_versions.update((identity, cache.entry_version(identity)) for identity in accepted)
        archived = {row['id']:cache.get_entry(row['id']) for row in rows}
        with host._publication_lock:
            if scope != self.scope() or host.closing:
                return
            for index,result in completed.items():
                identity=items[index]['id']
                row=archived[identity]
                if row and row.get('translation') and self.results.get((scope,identity)) is result:
                    self.results[(scope,identity)]={field:row[field] for field in ('id','translation','speaker_translation','style_spans','version','is_manual')
                                                    if field in row}
            if self.matches(scope,{(scope,identity) for identity in archived}):
                self.paint()
        host.refresh_texts()
    def archive_names(self, scope, items, request, name_updates, name_snapshot, archived_versions):
        host = self.host
        if scope != self.scope() or host.closing:
            return
        cache = host.cache
        token = cache.scope_token()
        if token[:2] != scope[:2] or scope != self.scope():
            return
        updates=checked_batch_name_updates(name_updates, request,
            {index for index,item in enumerate(items) if item['id'] in archived_versions})
        if not updates:
            return
        entries, updates = names_for_archive(request,updates)
        def archive_names():
            if cache.commit_names(entries,updates,name_snapshot,scope=token,
                    collect_name_translations=request.collect_name_translations,
                    valid=lambda:scope==self.scope() and not host.closing):
                if items[0]['story_scope']:
                    story_scope = tuple(items[0]['story_scope'])
                    host.refresh_story_names(story_scope)
                host.interface_names_changed(scope[0])
        host._name_observations.submit(archive_names)
