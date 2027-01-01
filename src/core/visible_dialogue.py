"""Render and translate visible Ren’Py pages independently of the ordered visit log."""
from collections import OrderedDict
from concurrent.futures import CancelledError
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from threading import Event, Timer
import time
import uuid

from core import logging as journal
from core.game_submission import submission_paused
from core.dialogue_identity import cache_item, visible_entry_id
from core.interface_localization import exact_speaker, speaker_label, translated_speaker, ui_name_labels
from core.page_snapshot import cached_page, FailedPreview
from core.prefetch_policy import prefetch_scope
from core.translation_preview import names_for_archive, prefetch_input
from characters import CharacterContextIndex, character_context
from renpylens_sdk.contracts import ServiceError
from renpylens_sdk.entities import localize_entity_names
from renpylens_sdk.names import checked_batch_name_updates
from renpylens_sdk.story import context_line
from renpylens_sdk.translation_quality import validate_translation
from renpylens_sdk.translation_types import BatchRequest, TranslationHistoryEntry
from renpylens_semantics.render_pack import context_key, ui_name_key
from renpylens_semantics.story_identity import contextual_key, digest, speaker_slot, story_context, story_key, translation_id
from request_policy import ReasoningPaceTracker
from translation_errors import describe_translation_error
from translation_stream import visible_stream_text


_DRAFT_WINDOW = 3
# Keep admitted effort='off' batches when fewer than 3 unfinished lines sit ahead;
# preempt deep-tail (>= 3), un-sent, or unpreviewed effort='low' batches.
_FAST_PREFETCH_HANDOFF_AHEAD = 3
_PREEMPT_TRANSPORT_GRACE_SECONDS = 0.25
_NAVIGATION_CANCEL_REASONS = ('superseded', 'route_changed', 'preempted')
admitted_reasoning = ContextVar('admitted_reasoning', default=None)


def _set_event():
    event = Event()
    event.set()
    return event


class _StatusPreview(str):
    """A queue status displayed in the preview slot."""


def history_translation(row):
    for key in ('translation', 'resolved_translation'):
        value = row.get(key)
        if isinstance(value, str) and value:
            return value
    return ''


def rolled_back(event):
    return bool(event.get('rollback') or (event.get('history_position') or {}).get('rollback'))


@dataclass(eq=False)
class StoryRequest:
    keys: tuple
    background: bool
    page: tuple
    budget_claim: tuple | None = None
    generation: tuple = ()
    route: tuple = ()
    cancelled: Event = field(default_factory=Event)
    queue_id: str = field(default_factory=lambda: uuid.uuid4().hex)
    sent: bool = False
    cooldown_seconds: int = 0
    replacement: tuple[str, str | None, tuple] | None = None
    storage_token: tuple = ()
    clear_epoch: list | None = None
    cancel_reason: str = ''
    trace_id: int | None = None
    # A confirmed occurrence subscribes to a matching speculative entry in this batch.
    confirmed: dict = field(default_factory=dict)
    inputs: dict = field(default_factory=dict)
    name_snapshot: dict | None = None
    admitted_effort: str = 'off'
    provider_revision: int = 0
    thinking_cancel_recorded: bool = False
    replenish_forecast: bool = False
    transport_idle: Event = field(default_factory=_set_event)
    preempted_transports: tuple = ()

    def confirmed_keys(self):
        return tuple((key[0], binding[0]['id']) for key, binding in self.confirmed.items())


class VisibleDialogue:
    def __init__(self, host):
        self.host = host
        self.current = None
        self.visible_since = 0.0
        self.readable_reported = False
        self.page_trace_id = None
        self.pending_translation = None
        self.results = OrderedDict()
        self.drafts = OrderedDict()
        self.inflight = set()
        self.requests = {}
        self.deferred_forecast = None
        self.planning_tail = None
        self.early_forecasts = {}
        self.latest_forecast = None
        self.reasoning_routes = None
        self.forecast_keys = (None, frozenset())
        self.selected_routes = {}
        # Latest native menu occurrence and its predecessor, per session.
        self.menu_visits = {}
        self.provider_revision = 0
        self.pace_tracker = ReasoningPaceTracker()
        self.previews = {}
        self.display_profiles = OrderedDict()
        self.profile_catalog = None
        self.speaker_labels = None, {}

    def publish_catalog(self, scope, profiles, *, index=None, labels=None):
        index = CharacterContextIndex(profiles) if index is None else index
        catalog = scope, index
        if catalog != self.profile_catalog:
            self.display_profiles.clear()
            self.profile_catalog = catalog
        self.speaker_labels = scope, ui_name_labels(self.host.config, profiles) if labels is None else labels

    def refresh_speaker(self, scope):
        with self.host._publication_lock:
            if not self.current or self.current[0] != self.scope() or self.current[0][:2] != scope:
                return
            _, event, _ = self.current
            page = self.host._published_page
            if not page or self.page_key(event) != self.page_key(page['story']):
                return
            self.paint(previous=page)

    def scope(self):
        host = self.host
        return host.cache.game_id, host.config['target_lang'], host.branch_cache_epoch

    @staticmethod
    def page_key(event):
        return event['session_id'], event['graph_id'], event['state_version']

    def draft_id(self, event, row):
        # A confirmed story node may be shared across routes. A speculative
        # translation must first prove the rendered prefix and selected route.
        history = event.get('native_history') or {}
        prefix = [context_line(item)[:3] for item in history.get('entries', ())[-_DRAFT_WINDOW:]]
        return digest(['forecast-draft', self.generation(), self.page_key(event)[:2],
                       row['id'], prefetch_input(row), prefix, history.get('choice_context')])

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

    def capture_item(self, event, scope, raw, index=None, *, prefix_context=None):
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
        base_key = key
        if key:
            if prefix_context is None:
                prefix_context = story_context(event.get('native_history') or {})
            key = contextual_key(key, prefix_context)
        if (raw.get('route_context') or event.get('route_context')):
            from core.dialogue_identity import rpgmaker_message_location
            rpg_route = raw.get('route_context',event.get('route_context'))
            rpg_location = raw.get('location') or event.get('location')
            rpg_menu = raw.get('menu_location',event.get('menu_location'))
            rpg_prompt = raw.get('prompt_identity',event.get('prompt_identity'))
            if rpgmaker_message_location(rpg_menu if is_choice else rpg_location):
                route = [rpg_route, rpg_location, rpg_menu, rpg_prompt]
            else:
                route = [route, rpg_route, rpg_location, rpg_menu, rpg_prompt]
        identity = (translation_id(scope_key,key) if key else visible_entry_id(
            *scope[:2], event['graph_id'], node, speaker, character, source,
            raw.get('display_text') or source, raw.get('token_values',{}), route,index))
        # Stamp the observation before work is queued. A completion or archive
        # running after deletion must not acquire a fresh observation time.
        item = dict(raw, id=identity, source=source, what=source, speaker=speaker, who=speaker,
                    _observation_version=time.time_ns(),
                    character_id=character, entry_type='choice' if is_choice else 'dialogue',
                    node_id=raw.get('node_id') or event['node_id'],display_text=raw.get('display_text') or source,
                    render_graph=event['graph_id'], render_visit=visit,
                    render_context=context, pack_context=pack,
                    script_node=script, story_key=key, story_scope=list(scope_key), story_context=prefix_context or '')
        item.update(getattr(self.host, 'render_content_metadata', lambda: {})())
        if item.get('content_graph'):
            item['render_confirmed'] = True
        item['location'] = raw.get('location') or event.get('location')
        for field in ('route_context','menu_location','prompt_identity','choice_source'):
            if field in raw or field in event:
                item[field] = raw.get(field,event.get(field))
        if base_key and base_key != key:
            item['base_story_key'] = base_key
        if is_choice:
            item['choice_path'] = raw.get('choice_path') or [[node,index]]
        return item

    def receive(self, event):
        host = self.host
        submission = host.game_submission.capture()
        received = time.monotonic()
        scope = self.scope()
        if event.get('story_scope') and not self.story_scope(event):
            return
        items, history = self.capture(event, scope)
        indexed = {}
        epochs = {}
        for item in items:
            if item['story_key']:
                index = host.runtime_story.index(item['story_scope'])
                address = tuple(item['story_scope'])
                if address not in epochs:
                    epochs[address] = index.epoch()
                epoch = epochs[address]
                saved = host.runtime_story.story_record(item, host.config, host.cache.lookup, epoch)
                if item['who']:
                    if name := index.manual(speaker_slot(item['story_key'])):
                        item['manual_speaker'] = name['translation']
                if saved:
                    indexed[item['id']] = saved
                    item.update(resolved_translation=saved['translation'], resolved_entry=saved.get('entry_id',saved['id']))
                elif (history.get('clear_epoch', ['', '']) != epoch
                      or item.get('resolved_entry') and item['resolved_entry'] != item['id']):
                    item.update(resolved_translation='', resolved_entry='')
        config = dict(host.config)
        count = config.get('history_count', 8)
        prefix = tuple(history['entries'][-max(8,count):])
        if event.get('story_scope'):
            prefix = host.confirmed_story_history(event,prefix)
        page = self.page_key(event)
        with host._publication_lock:
            if host.closing or scope != self.scope() or host._page_was_left(
                    (event['session_id'],event['state_version']),event['graph_id']):
                return
            page_changed = not self.current or self.page_key(self.current[1]) != page
            new_page = page_changed or self.current[0] != scope
            trace = getattr(event, '_host_trace_id', None) or journal.page_trace(page)
            if new_page or trace is not None and trace != self.page_trace_id:
                self.readable_reported = False
                self.page_trace_id = trace
            if new_page:
                if page_changed:
                    self.pace_tracker.record_page_turn(*page)
                self.visible_since = received
                previous_visit = None
                if not self.current or self.current[0] != scope or self.page_key(self.current[1])[:2] != page[:2]:
                    self.menu_visits.clear()
                if event.get('menu_active'):
                    menu_key = (*page[:2], event['node_id'])
                    previous_visit = self.menu_visits.get(menu_key, (None,))[0]
                    self.menu_visits[menu_key] = page[2], previous_visit
                    host.prefetch_budget.open_menu(*menu_key)
                    if previous_visit is not None:
                        # Fence even completed speculative drafts before promotion.
                        for key, (_, job) in tuple(self.drafts.items()):
                            if self.expired_route(job):
                                del self.drafts[key]
                old = self.latest_forecast
                self.latest_forecast = None
                if (old and (previous_visit is None or self.page_key(old)[2] > previous_visit)
                        and old['type'] == 'branch_prefetch' and event.get('menu_active')
                        and self.current[0] == scope and self.page_key(old)[:2] == page[:2]
                        and event['node_id'] == (old.get('menu_id') or old['node_id'])):
                    self.latest_forecast = dict(old, state_version=page[2], node_id=event['node_id'],
                                                menu_id=event['node_id'], linear=[])
                retained = {self.route_key(job.page, menu) for job in set(self.requests.values())
                            for menu, _ in job.route}
                retained.add(self.route_key(page, event.get('node_id')))
                self.selected_routes = {key: value for key, value in self.selected_routes.items()
                                        if key in retained and key[:2] == page[:2] and not rolled_back(event)}
                for key in tuple(self.previews):
                    if key not in self.requests:
                        self.previews.pop(key)
            if not self.current or self.page_key(self.current[1]) != page:
                self.deferred_forecast = None
            self.current = (scope, event, items)
            for item in items:
                key = scope, item['id']
                owner = self.requests.get(key)
                if owner and owner.background and key in owner.keys:
                    epoch = host.runtime_story.index(item['story_scope']).epoch() if item.get('story_scope') else None
                    self.reconcile_inputs(scope, (item,), host.cache.scope_token(), epoch)
                elif owner and owner.confirmed:
                    matching = scope, self.draft_id(event, item)
                    for pending, binding in tuple(owner.confirmed.items()):
                        if binding[0]['id'] == item['id'] and (pending != matching or rolled_back(event)
                                or not history.get('aligned') or 'choice_context' not in history
                                or owner.clear_epoch != host.runtime_story.index(item['story_scope']).epoch()
                                or owner.storage_token != host.cache.scope_token()):
                            del owner.confirmed[pending]
                            del self.requests[key]
                            self.inflight.discard(key)
                if (not item.get('story_key') or not history.get('aligned') or 'choice_context' not in history
                        or item['id'] in indexed or item.get('resolved_translation')
                        or (scope,item['id']) in self.results):
                    continue
                draft_key = scope, self.draft_id(event, item)
                draft = self.drafts.pop(draft_key, None)
                job = draft[1] if draft else self.requests.get(draft_key)
                if (not job or job.cancelled.is_set() or rolled_back(event)
                        or self.requests.get(key, job) is not job
                        or job.storage_token != host.cache.scope_token()
                        or job.clear_epoch != host.runtime_story.index(item['story_scope']).epoch()):
                    continue
                entry = host.cache.get_entry(item['id'])
                if entry and entry.get('is_manual') and entry.get('translation'):
                    self.results[key] = entry
                    continue
                binding = item, prefix, bool(history.get('complete')), config, entry['version'] if entry else None
                if draft:
                    self.promote_draft(scope, binding, draft[0], job)
                else:
                    job.confirmed.setdefault(draft_key, binding)
                    self.requests[key] = job
                    self.inflight.add(key)
            for identity, saved in indexed.items():
                if saved.get('is_manual') or (scope,identity) not in self.results:
                    self.results[scope,identity] = dict(saved, id=saved.get('entry_id',saved['id']))
            while len(self.results)>4096:
                self.results.popitem(last=False)
            self.prune_requests()
            early = []
            for kind, packet in tuple(self.early_forecasts.items()):
                packet_page = self.page_key(packet)
                if packet_page == page:
                    early.append(packet)
                if packet_page[:2] != page[:2] or packet_page[2] <= page[2]:
                    del self.early_forecasts[kind]
            # The forecast socket can finish before the dedicated page worker.
            # Resume it off this lane so model planning cannot delay the caption.
            for packet in early:
                host._jobs.submit(submission.run, self.forecast, packet)
            for row in items:
                key = scope, row['id']
                if key not in self.requests:
                    self.previews.pop(key, None)
            self.paint()
            self.cancel_pending_translation()
            if not submission.allowed:
                host._resume_after_game_job(submission)
                return
            complete = bool(history.get('complete'))
            deadline = self.visible_since + config.get('debounce_ms', 100) / 1000
            delay = deadline - time.monotonic()
            if delay > 0:
                def on_stable_page():
                    nonlocal timer
                    with host._publication_lock:
                        if self.pending_translation is not timer:
                            return
                        remaining = deadline - time.monotonic()
                        if remaining > 0:
                            timer = Timer(remaining,on_stable_page)
                            timer.daemon = True
                            self.pending_translation = timer
                            timer.start()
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

    def generation(self):
        host = self.host
        return (host.prefetch_policy.generation, host.prefetch_wire_generation,
                host.config.get('prefetch_count', 10), self.provider_revision)

    def lease_valid(self, job):
        if job.cancelled.is_set() or job.generation != self.generation() or not self.current or self.expired_route(job):
            return False
        scope, event, rows = self.current
        if job.keys[0][0] != scope or scope != self.scope():
            return False
        current_page = self.page_key(event)
        for menu, choice in job.route:
            selected = self.selected_routes.get(self.route_key(job.page, menu))
            if selected is not None and selected != choice:
                return False
        if job.page[:2] != current_page[:2]:
            return False
        # The socket watermark fences painting. It cannot revoke a model owner
        # before the display worker has even observed the successor's route.
        if job.page == current_page:
            return True
        if rolled_back(event) or current_page[2] < job.page[2]:
            return False
        if (event.get('menu_active')
                and any(menu == event['node_id'] for menu, _ in job.route)):
            return True
        if any(self.requests.get((scope, row['id'])) is job for row in rows):
            return True
        if self.forecast_keys[0] == current_page:
            return any(key in self.forecast_keys[1] and self.requests.get(key) is job for key in job.keys)
        if not job.route:
            return True
        menu, choice = job.route[0]
        return choice is not None and self.selected_routes.get(self.route_key(job.page, menu)) == choice

    def cancellation_reason(self, job, default):
        if job.cancel_reason:
            return job.cancel_reason
        if self.host.closing:
            return 'shutdown'
        if job.keys and job.keys[0][0] != self.scope():
            return 'scope_reset'
        if any(self.selected_routes.get(self.route_key(job.page, menu), choice) != choice for menu, choice in job.route):
            return 'route_changed'
        if default in ('preempted', 'scope_reset'):
            return default
        if self.current and job.page != self.page_key(self.current[1]):
            return 'superseded'
        return default

    def _note_thinking_cancelled(self, job, reason):
        tracker = getattr(self, 'pace_tracker', None)
        host = getattr(self, 'host', None)
        if (tracker is None or job.thinking_cancel_recorded or not job.sent
                or job.admitted_effort != 'low' or reason not in _NAVIGATION_CANCEL_REASONS):
            return
        if host is not None and (getattr(host, 'closing', False)
                or getattr(getattr(host, 'game_submission', None), 'paused', False)):
            return
        if job.provider_revision != getattr(self, 'provider_revision', 0):
            return
        job.thinking_cancel_recorded = True
        tracker.record_thinking_cancelled()

    def record_cancelled(self, job, error=None):
        from request_policy import request_preempted

        fields = {}
        stage = getattr(error, 'cancel_stage', None)
        if stage or not job.sent:
            fields['cancel_stage'] = stage or 'admit'
        default = 'preempted' if request_preempted(error) else 'cancelled'
        reason = 'paused' if submission_paused(error) else self.cancellation_reason(job, default)
        self._note_thinking_cancelled(job, reason)
        journal.stage('cancelled', event='translation.visible_cancelled', cancel_reason=reason, **fields)

    def cancel_request(self, job, reason=None):
        job.cancel_reason = self.cancellation_reason(job, reason or 'superseded')
        job.cancelled.set()
        self._note_thinking_cancelled(job, job.cancel_reason)
        # A withdrawn route is not a failed translation attempt.
        self.release(job, refund=True)
        self.host.translation_jobs.cancel_queued(job.queue_id, job.cancel_reason)

    def prune_requests(self, *, reset=False, retain_forecast=False):
        with self.host._publication_lock:
            if reset:
                self.provider_revision += 1
                self.pace_tracker.reset()
                self.reasoning_routes = None
                self.drafts.clear()
                self.deferred_forecast = None
                self.selected_routes.clear()
                self.early_forecasts.clear()
                self.forecast_keys = (None, frozenset())
                if not retain_forecast:
                    self.latest_forecast = None
            current = self.current
            readers = {self.requests.get((current[0], row['id'])) for row in current[2]} if current else set()
            expired = not current or (reset and (current[0] != self.scope() or self.host.game_submission.paused))
            reusable = False
            for job in reversed(tuple(dict.fromkeys(self.requests.values()))):
                if job.background:
                    if not self.lease_valid(job):
                        self.cancel_request(job, 'scope_reset' if reset else 'superseded')
                elif expired or job.keys[0][0] != current[0] or job.page[:2] != self.page_key(current[1])[:2]:
                    self.cancel_request(job, 'scope_reset')
                elif job not in readers:
                    if not job.sent or reusable:
                        self.cancel_request(job, 'superseded')
                    else:
                        # Leave a visible worker available for the next page.
                        reusable = True

    def route_key(self, page, menu):
        key = (*page[:2], menu)
        visit = self.menu_visits.get(key)
        # Forecast-only menus have no occurrence until the native page opens.
        return (*key, visit[0]) if visit else key

    def expired_route(self, job):
        for menu, _ in job.route:
            visit = self.menu_visits.get((*job.page[:2], menu))
            if visit and visit[1] is not None and job.page[2] <= visit[1]:
                return True
        return False

    def accepts_selection(self, session, graph, menu, version):
        visit = self.menu_visits.get((session, graph, menu))
        if not visit:
            return True
        # A prediction may precede the first real opening. An unversioned
        # selection can no longer be attributed after the menu was reopened.
        return visit[1] is None if version is None else version == visit[0]

    def select_route(self, session, graph, menu, selected, *, version=None):
        with self.host._publication_lock:
            if not self.accepts_selection(session, graph, menu, version):
                return False
            key = self.route_key((session, graph), menu)
            if self.selected_routes.get(key) == selected:
                return
            self.selected_routes[key] = selected
            self.host.prefetch_budget.select(session, graph, menu, selected)
            self.prune_requests()
            forecast = self.latest_forecast
            if forecast and self.page_key(forecast)[:2] == key[:2] and forecast.get('menu_id') == menu:
                self.host._jobs.submit(self.host.game_submission.capture().run, self.forecast, forecast)

    def release(self, job, *, preserve_status=False, refund=False):
        completed = {key for scope,key in job.keys if (scope,key) in self.results or (scope,key) in self.drafts}
        completed.update(key[1] for key, binding in job.confirmed.items()
                         if (key[0], binding[0]['id']) in self.results)
        retryable = self.host.prefetch_budget.finish(job.budget_claim, (key for _,key in job.keys),
                                                     completed, refund=refund)
        for key in (*job.keys, *job.confirmed_keys()):
            if self.requests.get(key) is job:
                self.requests.pop(key)
                self.inflight.discard(key)
                if not preserve_status:
                    self.previews.pop(key,None)
        return retryable

    def reconcile_inputs(self, scope, rows, token, epoch):
        """Retire only incompatible entries. Other entries in a sent batch may still finish."""
        for row in rows:
            key = scope, row['id']
            draft = self.drafts.get(key)
            if draft and (draft[1].storage_token != token or draft[1].clear_epoch != epoch):
                self.drafts.pop(key)
            job = self.requests.get(key)
            if not job or not job.background or row['id'] not in job.inputs:
                continue
            if (job.storage_token == token and job.clear_epoch == epoch
                    and job.inputs[row['id']] == prefetch_input(row)):
                continue
            self.host.prefetch_budget.finish(job.budget_claim, [key[1]], refund=True)
            stale_keys = [key]
            binding = job.confirmed.pop(key, None)
            if binding:
                stale_keys.append((scope, binding[0]['id']))
            for stale in stale_keys:
                if self.requests.get(stale) is job:
                    del self.requests[stale]
                    self.inflight.discard(stale)
                    self.previews.pop(stale, None)
            if not any(self.requests.get(other) is job for other in job.keys):
                self.cancel_request(job, 'superseded')

    @contextmanager
    def preparing(self, job):
        try:
            yield
        except Exception as error:
            with self.host._publication_lock:
                owned = self.rollback_submission(job)
                if job.replacement and owned and self.matches(owned[0][0], owned):
                    self.paint()
            if isinstance(error, CancelledError) or submission_paused(error):
                self.record_cancelled(job, error)
            else:
                journal.emit('translation', 'translation.prepare_failed', level='ERROR',
                             stage='failed', job_id=job.queue_id, error_code=type(error).__name__)
            raise

    def rollback_submission(self, job):
        owned = [key for key in (*job.keys, *job.confirmed_keys()) if self.requests.get(key) is job]
        self.release(job, refund=True)
        if owned and job.background and self.matches(owned[0][0], owned):
            self.host._jobs.submit(self.host.game_submission.capture().run, self.receive, self.current[1])
        return owned

    def _has_stream_preview(self, key):
        preview = self.previews.get(key)
        return isinstance(preview, str) and not isinstance(preview, _StatusPreview) and bool(preview)

    def _job_entry_completed(self, job, entry_key):
        if entry_key in self.results or entry_key in self.drafts:
            return True
        binding = job.confirmed.get(entry_key)
        return bool(binding and (entry_key[0], binding[0]['id']) in self.results)

    def _uncompleted_ahead(self, job, target_key, visible_keys):
        ahead = 0
        for entry_key in job.keys:
            resolved_key = entry_key
            binding = job.confirmed.get(entry_key)
            if binding is not None:
                resolved_key = (entry_key[0], binding[0]['id'])
            if resolved_key == target_key:
                return ahead
            if resolved_key not in visible_keys and not self._job_entry_completed(job, entry_key):
                ahead += 1
        return ahead

    def _should_preempt_prefetch(self, job, key, visible_keys):
        if not job.sent:
            return True
        if self._has_stream_preview(key):
            return False
        if getattr(job, 'admitted_effort', 'off') == 'low':
            return True
        return self._uncompleted_ahead(job, key, visible_keys) >= _FAST_PREFETCH_HANDOFF_AHEAD

    def schedule(self, scope, event, items, prefix, complete, config, *, background=False,
                 guard=None, prefixes=None, route=()):
        host = self.host
        submission = host.game_submission.capture()
        if not items or all(row.get('resolved_translation') for row in items):
            return True
        page = self.page_key(event)
        job = StoryRequest((), background, page, route=route)
        with self.preparing(job):
            job.storage_token = host.cache.scope_token()
            story = items[0].get('story_scope')
            job.clear_epoch = host.runtime_story.index(story).epoch() if story else None
            with host._publication_lock:
                if not submission.allowed or scope != self.scope() or (guard is not None and not guard()):
                    return False
                job.provider_revision = self.provider_revision
                self.reconcile_inputs(scope, items, job.storage_token, job.clear_epoch)
                unique_items = list({row['id']: row for row in items}.values())
                if not background:
                    visible_keys = {(scope, row['id']) for row in unique_items
                                    if not row.get('resolved_translation') and (scope, row['id']) not in self.results}
                    preempted_transports = []
                    for row in unique_items:
                        key = (scope, row['id'])
                        if key not in visible_keys:
                            continue
                        owner = self.requests.get(key)
                        if owner is not None and owner.background and self._should_preempt_prefetch(owner, key, visible_keys):
                            if not owner.transport_idle.is_set():
                                preempted_transports.append(owner.transport_idle)
                            self.cancel_request(owner, 'preempted')
                            job.replenish_forecast = True
                    if preempted_transports:
                        job.preempted_transports = tuple(preempted_transports)
                missing = [row for row in unique_items
                           if not row.get('resolved_translation') and (scope,row['id']) not in self.results
                           and (scope,row['id']) not in self.inflight]
                if background and missing:
                    job.generation = self.generation()
                    job.inputs = {row['id']:prefetch_input(row) for row in missing}
                    job.budget_claim, missing = host.prefetch_budget.reserve(host, page, missing,
                        route=route, clear_epoch=job.clear_epoch, storage_token=job.storage_token, inputs=job.inputs)
                if not missing:
                    return True
                job.keys = tuple((scope,row['id']) for row in missing)
                if self.current and self.page_key(self.current[1]) == page:
                    job.trace_id = self.page_trace_id
                self.requests.update((key,job) for key in job.keys)
                self.inflight.update(job.keys)
            count = config.get('history_count',8)
            return submission.run(self.submit,job,scope,missing,prefix,complete,config,count,prefixes=prefixes)

    def forecast(self, event, *, retry=False):
        if self.host.remote_quota_blocked():return
        """Use the same request ownership for predicted and visible occurrences."""
        host = self.host
        submission = host.game_submission.capture()
        story_scope = self.story_scope(event)
        if event.get('story_scope') and not story_scope:
            self.log_forecast(event, 'story_scope_changed')
            return
        with host._publication_lock:
            if retry and self.latest_forecast is not event:
                return
            active = self.current
            config = dict(host.config)
            limit = config.get('prefetch_count', 10)
            active_page = self.page_key(active[1]) if active else None
            event_page = self.page_key(event)
            if (not limit or host._page_was_left((event['session_id'],event['state_version']),event['graph_id'])
                    or active_page and active_page[:2] == event_page[:2] and active_page[2] > event_page[2]):
                self.log_forecast(event, 'disabled' if not limit else 'page_left')
                return
            if host.prefetch_wire_modes and event.get('prefetch_generation') != host.prefetch_wire_generation:
                self.log_forecast(event, 'prefetch_generation_changed')
                return
            if active_page != event_page or self.story_scope(active[1]) != story_scope:
                previous = self.early_forecasts.get(event['type'])
                if not previous or (self.page_key(previous)[:2] != self.page_key(event)[:2]
                                    or previous['state_version'] <= event['state_version']):
                    self.early_forecasts[event['type']] = event
                    self.log_forecast(event, 'waiting_for_visible_page')
                return
            previous = self.latest_forecast
            if previous and previous['type'] == 'branch_prefetch' and self.page_key(previous) == event_page:
                if event['type'] == 'prefetch':
                    event = dict(previous, linear=event.get('prefetch', ()))
                elif event.get('event_seq', 0) < previous.get('event_seq', 0):
                    return
            self.latest_forecast = event
            if not submission.allowed:
                return
        scope,current,shown = active
        policy = host.prefetch_policy
        generation = policy.generation
        menu = ''
        if event['type'] == 'branch_prefetch':
            menu = event.get('menu_id') or next((row['menu_id'] for row in event.get('branches', ())
                                                if row.get('menu_id')), event['node_id'])
        selection_key = self.route_key(event_page, menu)
        selected = self.selected_routes.get(selection_key)
        route = ((menu, selected),) if menu else ()
        request_scope = prefetch_scope(*event_page[:2], route)

        def current_forecast():
            return (submission.allowed and not host.closing and policy.mode_for(request_scope) != 'off'
                    and self.current and self.page_key(self.current[1]) == event_page and scope == self.scope()
                    and self.latest_forecast is event and policy.generation == generation
                    and (not menu or self.selected_routes.get(selection_key) == selected)
                    and limit == host.config.get('prefetch_count', 10)
                    and (not host.prefetch_wire_modes or event.get('prefetch_generation') == host.prefetch_wire_generation)
                    and story_scope == self.story_scope(event)
                    and not host._page_was_left((event['session_id'],event['state_version']),event['graph_id']))

        count = config.get('history_count',8)
        branch_limit = min(limit, 20)
        history = current.get('native_history') or {}
        prefix = tuple(history.get('entries',())[-max(8,count):])
        if story_scope:
            prefix = host.confirmed_story_history(current,prefix)
        complete = bool(history.get('complete'))
        index = host.runtime_story.index(story_scope) if story_scope else None
        token, epoch = host.cache.scope_token(), index.epoch() if index else None
        visible_ids = {row['id'] for row in shown}
        indexed = {}

        def candidates(raw_items, preceding=(), branch=(), max_items=None):
            result = []
            observations = []
            reaches_menu = False
            window = _DRAFT_WINDOW if story_scope else 8
            prefixes = {():tuple(preceding[-window:])}
            hints = False
            for raw in raw_items:
                if not isinstance(raw,dict):
                    break
                if raw.get('prediction_kind') == 'display' and not raw.get('speculative'):
                    continue
                if (raw.get('prediction_kind') or not raw.get('script_node' if story_scope else 'node_id')
                        or (hints and not raw.get('speculative'))):
                    break
                hints = bool(raw.get('speculative'))
                if hints and branch:
                    break
                if (hints or raw.get('prefix_incomplete')) and (
                        not history.get('aligned') or 'choice_context' not in history):
                    continue
                if not str(raw.get('source') or raw.get('what') or '').strip():
                    break
                route = tuple(map(tuple,raw.get('choice_path') or branch))
                parent = route
                while parent not in prefixes:
                    parent = parent[:-1]
                prior = prefixes[parent]
                if raw.get('prefix_incomplete'):
                    witness = raw.get('prefix_witness')
                    if (not isinstance(witness,(tuple,list)) or not 1 <= len(witness) <= _DRAFT_WINDOW or
                            not all(isinstance(pair,(tuple,list)) and len(pair)==2
                                    and all(isinstance(value,str) for value in pair) for pair in witness)):
                        break
                    prior = tuple(current_body) + tuple(dict(what=value,who=who) for value,who in witness)
                prefix_context = story_context(history, prior, route)
                frame = {**event,'who':'','character_id':''}
                draft = story_scope and (hints or raw.get('prefix_incomplete'))
                if not story_scope or draft:
                    native_history = dict(history, entries=tuple(history.get('entries', ())[-window:]) + prior)
                    if route:
                        from renpylens_semantics.ui_bindings import advance_choice_context
                        for menu_id, selection in route:
                            native_history['choice_context'] = advance_choice_context(
                                native_history.get('choice_context',''),menu_id,selection)
                    if draft:
                        frame['native_history'] = native_history
                    else:
                        frame['pack_context'] = context_key(native_history)
                        frame['render_visit'] = digest([event_page,route,len(result)])
                item = self.capture_item(frame, scope, raw, raw.get('choice_index'),
                                         prefix_context=prefix_context)
                if story_scope and not item['story_key']:
                    break
                if draft:
                    item['draft'] = True
                    item['id'] = self.draft_id(frame,item)
                key = item['id']
                if not item.get('draft') and key not in indexed:
                    if index:
                        indexed[key] = host.runtime_story.story_record(item, config, host.cache.lookup, epoch) or {}
                    else:
                        observations.append(cache_item(item,prefix+prior,config,complete=complete))
                result.append(item)
                if item['entry_type'] != 'choice':
                    prefixes[route] = (prior + (item,))[-window:]
                if len(result) == max_items:
                    break
            else:
                reaches_menu = not hints
            if observations:
                host.cache.observe_sources(observations,scope=token,preserve_metadata=True)
                saved = {row['id']:host.cache.get_entry(row['id']) or {} for row in observations}
                indexed.update(saved)
                with host._publication_lock:
                    if current_forecast():
                        self.results.update(((scope,key),value) for key,value in saved.items() if history_translation(value))
            return result, reaches_menu

        current_body = [row for row in shown if row['entry_type'] == 'dialogue']
        linear, reaches_menu = candidates(event.get('linear') or event.get('prefetch') or (), current_body)
        if event['type']=='prefetch' or not reaches_menu:
            with host._publication_lock:
                if current_forecast():
                    self.reconcile_inputs(scope, linear, token, epoch)
                    self.forecast_keys = (event_page, frozenset((scope, row['id']) for row in linear))
                    self.prune_requests()
            submission.run(self.plan_linear, scope, event, linear, shown, indexed, prefix, complete, config, current_forecast)
            return
        options, branches, contexts = [], [], {}
        for branch in event.get('branches', ()):
            choice = branch.get('choice_index')
            if type(choice) is not int or branch.get('speculative') or selected is not None and choice != selected:
                continue
            option, _ = candidates([dict(source=branch.get('choice', ''), script_node=branch.get('script_node', ''),
                                      prefix_incomplete=branch.get('prefix_incomplete'), prefix_witness=branch.get('prefix_witness'),
                                      node_id=menu, choice_index=choice)], current_body + linear)
            path = [[menu, choice]]
            rows = []
            distance = len(linear)
            preceding = current_body + linear + (option if not story_scope else [])
            candidates_in_branch, _ = candidates(branch.get('items', ()), preceding, path, branch_limit)
            for row in candidates_in_branch:
                lineage = row.get('choice_path') or path
                if lineage[:1] != path:
                    break
                if len(lineage) > 1 and selected is None and distance > 1:
                    continue
                if any(self.selected_routes.get(self.route_key(event_page, node), index) != index for node, index in lineage):
                    continue
                row['choice_path'] = lineage
                rows.append(row)
                if len(lineage) == 1:
                    distance += 1
            if selected is None:
                options.extend(row for row in option if row['id'] not in visible_ids)
            branches.append(dict(choice_index=choice, items=[row for row in rows if row['id'] not in visible_ids]))
            contexts[choice] = option
        with host._publication_lock:
            if not current_forecast() or self.selected_routes.get(selection_key) != selected:
                return
            all_rows = linear + options + [row for branch in branches for row in branch['items']]
            routes = []
            for branch in branches:
                for path in dict.fromkeys(tuple(map(tuple,row.get('choice_path', ()))) for row in branch['items']):
                    rows = [row for row in branch['items']
                            if path[:len(row.get('choice_path', ()))] == tuple(map(tuple,row.get('choice_path', ())))]
                    routes.append((tuple(linear + contexts[branch['choice_index']] + rows), path))
            self.reasoning_routes = scope, event_page, routes or [(tuple(linear + options), ())]
            self.reconcile_inputs(scope, all_rows, token, epoch)
            self.forecast_keys = (event_page, frozenset((scope, row['id']) for row in all_rows))
            self.prune_requests()
            for row in all_rows:
                self.resolve_forecast_row(scope, row, indexed)
            cached = [row['id'] for row in all_rows if row.get('resolved_translation')]
            inflight = [key for owner_scope, key in self.inflight if owner_scope == scope]
            before = prefix + self.visible_history(scope, shown)
            blockers = set(inflight).intersection(row['id'] for row in all_rows)
            if blockers:
                self.deferred_forecast = (event, scope, blockers, current_forecast)
        revision = uuid.uuid4().hex
        linear = [row for row in linear if row['id'] not in visible_ids]
        plan = policy.try_call('plan', dict(revision=revision, items=linear, choices=options, branches=branches,
            cached=cached, inflight=inflight, count=limit, menu_id=menu, branch_menu_id=menu, _scope=request_scope))
        if not plan or plan['revision'] != revision:
            return
        wanted = {row['id'] for row in plan['items']}
        def collect(rows, history, route=()):
            picked, prefixes = [], {}
            for row in rows:
                lineage = tuple(map(tuple, row.get('choice_path', ())))
                if route and route[:len(lineage)] != lineage:
                    continue
                if row['id'] in wanted and (not route or route == lineage):
                    picked.append(row)
                    prefixes[row['id']] = history
                history += (row,)
            def valid():
                return (current_forecast() and self.selected_routes.get(selection_key) == selected
                        and all(self.selected_routes.get(self.route_key(event_page, node), index) == index for node, index in route))
            self.schedule(scope, event, picked, before, complete, config, background=True,
                          guard=valid, prefixes=prefixes, route=route)
        collect(linear, before)
        branch_prefix = before + tuple(linear)
        picked_options = [row for row in options if row['id'] in wanted]
        if picked_options:
            self.schedule(scope, event, picked_options, branch_prefix, complete, config, background=True,
                          guard=lambda: current_forecast() and self.selected_routes.get(selection_key) is None,
                          route=((menu, None),))
        for branch in branches:
            choice = branch['choice_index']
            rows = branch['items']
            paths = dict.fromkeys(tuple(map(tuple, row['choice_path'])) for row in rows)
            for path in paths:
                collect(rows, branch_prefix + tuple(contexts[choice]), path)


    def visible_history(self, scope, shown):
        return tuple({**row, 'resolved_translation':history_translation(self.results.get((scope,row['id']), {}))
                     or history_translation(row)} for row in shown if row['entry_type'] == 'dialogue')

    def read_history(self, row, story_scope):
        """Use a translation only for a positively identified, actually read occurrence."""
        key = row.get('story_key')
        observed = tuple(row.get('story_scope') or ())
        if observed and observed[:3] != tuple(story_scope[:3]):
            return dict(row,translation='',resolved_translation='')
        if not key or len(observed) != 4:
            return row
        if observed != tuple(story_scope):
            runtime = self.host.runtime_story
            saved = runtime.story_record(dict(row, story_scope=story_scope, story_key=key,
                                              source=row.get('source') or row.get('what', '')),
                                         self.host.config, self.host.cache.lookup)
            return dict(row, translation=history_translation(saved or {}), resolved_translation='')
        identity = translation_id(observed, key)
        saved = self.host.runtime_story.index(observed).story(key)
        recent = self.results.get((self.scope(),identity), {})
        value = history_translation(saved or {}) or history_translation(recent)
        return dict(row, translation=value) if value else row

    def resolve_forecast_row(self, scope, row, indexed):
        if row.get('draft'):
            cached = self.drafts.get((scope,row['id']))
            row['resolved_translation'] = cached[0]['translation'] if cached else ''
            return
        saved = indexed.get(row['id'], {})
        recent = self.results.get((scope,row['id']), {})
        if saved.get('is_manual') and not recent.get('is_manual'):
            saved, recent = recent, saved
        row['resolved_translation'] = history_translation(recent) or history_translation(saved)

    @staticmethod
    def log_forecast(event, reason, **details):
        journal.emit('translation', 'translation.prefetch_page', level='DEBUG', reason=reason,
                     runtime_session=event.get('session_id'), state_version=event.get('state_version'),
                     node_id=event.get('node_id'), prefetch_generation=event.get('prefetch_generation'),
                     packet_type=event['type'], **details)

    def plan_linear(self, scope, event, linear, shown, indexed, prefix, complete, config, guard):
        host = self.host
        with host._publication_lock:
            if not guard():
                return
            self.reasoning_routes = scope, self.page_key(event), [(tuple(linear), ())]
        visible_ids = {row['id'] for row in shown}
        candidates = {}
        for row in linear:
            if row['id'] not in visible_ids:
                candidates.setdefault(row['id'], row)

        def state():
            return tuple((self.results.get((scope,key)) or self.drafts.get((scope,key)), (scope,key) in self.inflight)
                         for key in candidates)

        for _ in range(3):
            with host._publication_lock:
                if not guard():
                    self.log_forecast(event, 'plan_superseded')
                    return
                snapshot = state()
                before = prefix + self.visible_history(scope, shown)
                for row in linear:
                    self.resolve_forecast_row(scope, row, indexed)
            ready = {key for key, row in candidates.items() if row['resolved_translation']}
            inflight = [key for key, (_, owned) in zip(candidates, snapshot) if owned]
            projection = [{'id':key, 'what':row['what']} for key, row in candidates.items()]
            missing = [key for key in candidates if key not in ready]
            revision = uuid.uuid4().hex
            try:
                plan = host.prefetch_policy.try_call('plan', dict(revision=revision, items=projection,
                    choices=[], branches=[], cached=sorted(ready), inflight=inflight,
                    count=config['prefetch_count'], menu_id='', branch_menu_id='',
                    _scope=prefetch_scope(*self.page_key(event)[:2])))
            except CancelledError:
                return
            if plan is None:
                self.log_forecast(event, 'planner_unavailable')
                return
            if plan['revision'] != revision:
                raise ServiceError('INVALID_RESULT', 'Prefetch plan revision differs')

            def unchanged():
                return guard() and snapshot == state()

            selected = [candidates[row['id']] for row in plan['items']]
            with host._publication_lock:
                if not unchanged():
                    continue
                limit = config['prefetch_count']
                blockers = set(inflight).intersection(missing[:limit])
                self.deferred_forecast = ((event, scope, blockers, guard)
                                          if blockers and plan['cached_ahead'] < limit else None)
                if not selected:
                    self.log_forecast(event, 'waiting_for_inflight' if self.deferred_forecast else 'no_missing_candidates',
                                      count=len(candidates), entry_ids=list(candidates))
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
                self.log_forecast(event, 'planned', count=len(candidates),
                                  entry_ids=list(candidates), selected_entry_ids=[row['id'] for row in selected])
                return
            with host._publication_lock:
                if unchanged():
                    return

        with host._publication_lock:
            if guard():
                queued = self.planning_tail is not None
                self.planning_tail = event, guard, host.game_submission.capture()
                if not queued:
                    host._jobs.submit(self.resume_planning_tail)
        self.log_forecast(event, 'plan_superseded')

    def resume_planning_tail(self):
        with self.host._publication_lock:
            event, guard, submission = self.planning_tail
            self.planning_tail = None
            if not guard():
                return
        submission.run(self.forecast, event, retry=True)

    def reasoning_state(self):
        from request_policy import buffered_reasoning
        host = self.host
        with host._publication_lock:
            if not self.current:
                return dict(effort='off', cached_ahead=0, reason='no_current_page')
            scope, event, items = self.current
            def ready(row):
                return bool(history_translation(self.results.get((scope,row['id']), {}))
                            or row.get('resolved_translation'))
            if any(not ready(row) for row in items):
                return dict(effort='off', cached_ahead=0, reason='current_missing')
            forecast = self.reasoning_routes
            page = self.page_key(event)
            if not forecast or forecast[0] != scope or forecast[1][:2] != page[:2]:
                return dict(effort='off', cached_ahead=0, reason='no_forecast')
            current_ids = {row['id'] for row in items}
            routes = []
            for route, path in forecast[2]:
                if any(self.selected_routes.get(self.route_key(page, menu), choice) != choice
                       for menu,choice in path):
                    continue
                positions = [i for i,row in enumerate(route) if row['id'] in current_ids]
                if positions:
                    route = route[max(positions)+1:]
                elif forecast[1] != page:
                    continue
                routes.append([row for row in route if row['id'] not in current_ids])
            return self.pace_tracker.apply(buffered_reasoning(routes, ready))

    def submit(self, job, scope, missing, prefix, complete, config, count, *, prefixes=None):
        host = self.host
        # The request owns both its name context and the optimistic write fence.
        # A render projection can be absent or older than the character repository.
        if config.get('auto_collect_names', True):
            job.name_snapshot = host.cache.characters.snapshot(scope[0])
        profiles = host.cache.characters.render_profiles(game_id=scope[0])
        source_entities=config.get('entity_protocol')=='source-v1'
        entry_prefixes = [prefixes[row['id']] if prefixes is not None else prefix for row in missing]
        histories = [tuple(row for row in (rows[-count:] if count else ())
                           if row.get('what') or row.get('display_text') or row.get('source'))
                     for rows in (entry_prefixes if prefixes is not None else (prefix,))]
        story_scope = missing[0].get('story_scope')
        if story_scope and config.get('provide_history_translations'):
            translations = {}
            def resolve_history(row):
                address = tuple(row.get('story_scope') or ()), row.get('story_key')
                if not address[0] or not address[1] or address[0][:3] != tuple(story_scope[:3]):
                    return self.read_history(row, story_scope)
                if address not in translations:
                    translated = self.read_history(row, story_scope)
                    translations[address] = translated.get('translation') if translated is not row else None
                value = translations[address]
                return dict(row, translation=value) if value is not None else row
            histories = [tuple(resolve_history(row) for row in history) for history in histories]
        rows = {id(row):row for row in missing}
        rows.update((id(row),row) for history_rows in histories for row in history_rows)
        contexts = dict(zip(rows, character_context(profiles, list(rows.values()),
                                                   reference_texts=(host.game_title,))))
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
            collect_name_translations=source_entities or not config.get('keep_original_names',False),
            entity_protocol=config.get('entity_protocol','legacy'))
        worker = self.translate_replacement if job.replacement else self.translate
        purpose = 'retranslate' if job.replacement else 'prefetch' if job.background else 'realtime'
        with journal.scope(trace_id=job.trace_id):
            if job.cancelled.is_set():
                journal.emit('translation', 'translation.claim_cancelled', job_id=job.queue_id,
                             stage='cancelled', cancel_stage='queued', cancel_reason=job.cancel_reason)
                return
            accepted = host.start_translation_job(worker, (scope, missing, entry_prefixes, complete, config, request, job),
                                                  purpose=purpose, background=job.background,
                                                  entry_ids=[row['id'] for row in missing])
        if not accepted:
            with host._publication_lock:
                owned = self.rollback_submission(job)
                journal.emit('translation','translation.submission_rejected',job_id=job.queue_id,stage='failed')
                if self.matches(scope,owned):
                    from i18n import tr
                    if job.replacement:
                        host.set_status('desktop.queue_busy')
                    else:
                        self.previews.update({key:_StatusPreview(tr('desktop.queue_busy')) for key in owned})
                    self.paint()
        elif job.cancelled.is_set():
            host.translation_jobs.cancel_queued(job.queue_id, job.cancel_reason)
        return accepted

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
        job = StoryRequest((key,), False, self.page_key(event), trace_id=self.page_trace_id)
        with self.preparing(job):
            target = page['data']['id']
            cache_scope = host.cache.scope_token()
            entry = host.cache.get_entry(target)
            if target != item['id'] and (not entry or entry['id'] != target or entry['source'] != item['source']):
                target = item['id']
                entry = host.cache.get_entry(target)
            expected = entry['version'] if entry and entry['id'] == target else None
            epoch = host.runtime_story.index(item['story_scope']).epoch() if item.get('story_scope') else None
            job.storage_token, job.clear_epoch = cache_scope, epoch
            job.replacement = (target, expected, cache_scope)
            with host._publication_lock:
                latest = host._published_page
                if (not latest or latest['is_partial'] or latest['data'].get('id') != page['data']['id']
                        or self.page_key(latest['story']) != self.page_key(event)
                        or not self.matches(scope, (key,)) or key in self.requests or cache_scope[:2] != scope[:2]):
                    return True
                job.provider_revision = self.provider_revision
                self.requests[key] = job
                self.inflight.add(key)
                self.paint()
            history = event['native_history']
            config = dict(host.config)
            host.set_status('status.retranslating', count=1)
            self.submit(job, scope, [item], tuple(history['entries']), bool(history.get('complete')),
                        config, config.get('history_count', 8))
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
            return (not host.closing and not cancel.is_set() and not job.cancelled.is_set()
                    and self.requests.get(key) is job
                    and current_page())

        from request_policy import admission_relevant, retranslation_transport
        from renpylens_sdk.contracts import CancellationSignal, call_cancelled
        lease_token = call_cancelled.set(CancellationSignal(call_cancelled.get(), job.cancelled))
        admission = admission_relevant.set(relevant)
        transport = retranslation_transport.set(True)
        try:
            if not relevant():
                self.record_cancelled(job)
                return
            with host._story_client(True, None, cancel, relevant=relevant) as client:
                outcome = client.translate_batch(request)
            if not relevant():
                self.record_cancelled(job)
                return
            if submission_paused(outcome.error):
                self.record_cancelled(job, outcome.error)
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
            if job.name_snapshot is not None and outcome.name_updates:
                host._history_observations.submit(self.archive_names, scope, items, request,
                    outcome.name_updates, job.name_snapshot, {item['id']:saved['version']})
            if item['story_key']:
                self.publish_index(tuple(item['story_scope']),
                    [{**self.render_record(item, saved), 'entry_id':target, '_branch_epoch':scope[2],
                      'clear_epoch':job.clear_epoch}], replace_manual=True)
            with host._publication_lock:
                if scope == self.scope():
                    self.results[key] = {**saved, 'retranslated':True}
                if current_page():
                    host.set_status('status.retranslate_done', done=1, total=1)
            host.refresh_texts()
        except CancelledError as error:
            self.record_cancelled(job, error)
        except Exception as error:
            if submission_paused(error):
                self.record_cancelled(job, error)
                return
            journal.stage('failed', event='translation.retranslate_result')
            journal.exception('translation', 'translation.retranslate.failed', error, entry_id=target)
            if relevant():
                host.set_status('status.retranslate_failed', detail=describe_translation_error(error))
        finally:
            retranslation_transport.reset(transport)
            admission_relevant.reset(admission)
            call_cancelled.reset(lease_token)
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
        if current is None:
            return False
        scope, event, items = current
        changes = {}
        names = {}
        for item in items:
            if item.get('story_key'):
                index = self.host.runtime_story.index(item['story_scope'])
                row = self.host.runtime_story.story_record(item, self.host.config, self.host.cache.lookup)
                if item.get('who'):
                    name = index.manual(speaker_slot(item['story_key']))
                    names[item['id']] = name.get('translation') if name else None
            else:
                row = self.host.cache.get_entry(item.get('resolved_entry') or item['id'])
            if row and row.get('is_manual') and row.get('translation'):
                changes[(scope,item['id'])] = {field:row[field] for field in
                    ('id','translation','speaker_translation','style_spans','version','is_manual') if field in row}
        with self.host._publication_lock:
            if self.current is not current or not self.matches(scope, {(scope,item['id']) for item in items}):
                return False
            accepted = False
            for item in items:
                if item['id'] in names and names[item['id']] != item.get('manual_speaker'):
                    item['manual_speaker'] = names[item['id']]
                    accepted = True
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
        return accepted

    def paint(self, *, previous=None):
        from i18n import tr
        host = self.host
        scope,event,items = self.current
        body = None
        readable = False
        can_retranslate = False
        retranslating = False
        choices = []
        rate_limited = False
        failed = partial = False
        paused = host.game_submission.paused
        label_scope, labels = self.speaker_labels
        if label_scope != scope[:2] or host.config.get('keep_original_names', False):
            labels = {}
        localize_body = (host.config.get('entity_protocol') == 'source-v1'
                         and not host.config.get('keep_original_names', False))
        catalog = self.profile_catalog
        for row in items:
            key=(scope,row['id'])
            resolved = {'translation':row.get('resolved_translation','')}
            cached_result = self.results.get(key)
            result = cached_result or resolved
            use_resolved = (event.get('display_identity') is not None and bool(resolved['translation'])
                            and not (result.get('is_manual') or result.get('retranslated')))
            if use_resolved:
                entry_id = row.get('resolved_entry') or row['id']
                same_text = cached_result is not None and cached_result.get('translation') == resolved['translation']
                preserved = {'speaker_translation': ''}
                if same_text:
                    if 'speaker_translation' in cached_result:
                        preserved['speaker_translation'] = cached_result['speaker_translation']
                    if 'version' in cached_result and cached_result.get('id') in (None, entry_id):
                        preserved['version'] = cached_result['version']
                result = {**resolved, **preserved}
            owner = self.requests.get(key)
            preview = self.previews.get(key,'') if not paused or (owner and owner.sent) else ''
            if not result.get('translation'):
                failed |= isinstance(preview,FailedPreview)
                partial |= bool(preview)
            if result.get('translation') or (preview and type(preview) is str):
                readable = True
            projected={**row,**result,'preview':str(preview)}
            if not paused and owner and owner.cooldown_seconds and not projected['preview'] and not projected['translation']:
                label = ('status.choice_rate_limited_waiting' if row['entry_type']=='choice'
                         else 'status.rate_limited_waiting')
                projected['preview'] = str(tr(label, seconds=owner.cooldown_seconds))
                rate_limited = True
            if use_resolved:
                projected['render_cached'] = True
                if row.get('resolved_entry'):
                    projected['id'] = row['resolved_entry']
            if row['entry_type']=='choice':
                choices.append(projected)
            else:
                can_retranslate = owner is None and not paused
                retranslating = bool(owner and owner.replacement and owner.page == self.page_key(event))
                who, character = row['who'], row['character_id']
                source = row['source']
                project_body = localize_body and projected.get('translation') and not projected.get('is_manual')
                profile_key = scope[:2], who, character, source if project_body else ''
                profile = self.display_profiles.get(profile_key)
                if profile is None and catalog and catalog[0] == scope[:2]:
                    if who or project_body:
                        profile, = character_context(catalog[1], [row if project_body else dict(who=who, character_id=character)])
                        self.display_profiles[profile_key] = profile
                        if len(self.display_profiles) > 128:
                            self.display_profiles.popitem(last=False)
                guest_name = translated_speaker(event.get('resolved_speaker'), who, character)
                confirmed = '' if host.config.get('keep_original_names') else exact_speaker(profile, who)
                rendered_name = speaker_label(who, character, row.get('manual_speaker'), confirmed,
                                              result.get('speaker_translation'), guest_name)
                projected['display_speaker'] = (
                    rendered_name or labels.get(ui_name_key(character, who), '')
                    or host._display_speaker(who, profile or {}))
                if rendered_name:
                    projected['speaker_translation'] = rendered_name
                if profile and project_body:
                    projected['translation'], projected['style_spans'], _ = localize_entity_names(
                        projected['translation'], projected.get('style_spans', []), source, profile)
                    if projected.get('resolved_translation'):
                        projected['resolved_translation'] = projected['translation']
                if projected.get('render_cached') and (projected['translation'] != resolved['translation']
                        or translated_speaker(projected['display_speaker'], who, character) != guest_name):
                    projected.pop('render_cached')
                body=projected
        page = cached_page(host, event, {}, live_body=body, live_choices=choices)
        if failed:
            page['data']['page_progress'] = 'failed'
        elif partial and page['data']['page_progress'] != 'ready':
            page['data']['page_progress'] = 'partial'
        page['data']['live_page_protocol'] = 2
        page['data']['can_retranslate'] = can_retranslate
        page['data']['retranslating'] = retranslating
        if rate_limited:
            page['data']['rate_limited'] = True
        if event.get('display_identity') is not None:
            page['story']['display_identity'] = event['display_identity']
        if (previous and all(page[key] == previous[key] for key in ('text', 'speaker', 'runs'))
                and page['story']['units'] == previous['story']['units']
                and page['data'].get('retranslating') == previous['data'].get('retranslating')):
            return
        host.publish_page(page, _visible_owner=True, is_partial=page['is_partial'],
            diagnostic={'entry_id':items[0]['id'], 'runtime_session':event['session_id'],
                        'state_version':event['state_version'],'origin':'visible_page',
                        'state':'partial' if page['is_partial'] else 'complete'})

        if readable and not self.readable_reported and host._published_page is page:
            self.readable_reported = True
            journal.emit('translation', 'translation.first_readable', trace_id=self.page_trace_id,
                         duration_ms=round((time.monotonic()-self.visible_since)*1000),
                         monotonic_ms=round(time.perf_counter()*1000))

    def promote_draft(self, scope, binding, result, job):
        item, prefix, complete, config, version = binding
        key = scope, item['id']
        host = self.host
        index = host.runtime_story.index(item['story_scope'])
        if (job.cancelled.is_set() or scope != self.scope() or job.storage_token != host.cache.scope_token()
                or index.epoch() != job.clear_epoch or host.cache.entry_version(item['id']) != version
                or index.story(item['story_key']) or key in self.results):
            return False
        self.results[key] = result
        host._history_observations.submit(self.confirm_draft, scope, binding, result, job)
        return True

    def confirm_draft(self, scope, binding, result, job):
        item, prefix, complete, config, version = binding
        if (job.storage_token != self.host.cache.scope_token() or self.host.cache.entry_version(item['id']) != version
                or job.clear_epoch != self.host.runtime_story.index(item['story_scope']).epoch()):
            return
        record = dict(self.render_record(item,result), _branch_epoch=scope[2], clear_epoch=job.clear_epoch)
        self.publish_index(tuple(item['story_scope']),[record])
        self.archive(scope,[item],[prefix],complete,config,{0:result},{},job.storage_token)

    def translate(self, scope, items, prefixes, complete_prefix, config, request, job):
        host = self.host
        cancel = host.cancel
        keys = job.keys
        name_snapshot = job.name_snapshot
        last_paint = 0.0
        retrying = False
        restart_visible = None
        preempted = False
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
            if items[update.index].get('draft') or update.state not in ('partial', 'reset'):
                return
            with host._publication_lock:
                key=keys[update.index]
                if self.requests.get(key) is not job or not relevant():
                    return
                first = not self.previews.get(key)
                self.previews[key] = visible_stream_text(update.text) if update.state=='partial' else ''
                now = time.monotonic()
                if (first or update.state == 'reset' or now-last_paint >= .05) and self.matches(scope,(key,)):
                    last_paint = now
                    self.paint()

        def relevant():
            if scope != self.scope() or host.closing or not any(self.requests.get(key) is job for key in keys):
                return False
            if job.background:
                return self.lease_valid(job)
            if job.sent and not retrying:
                return True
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
                if cancel.is_set() or not relevant():
                    return
                fresh = {index:result for index,result in completed.items()
                         if self.requests.get(keys[index]) is job and result != committed.get(index)
                         and not self.results.get(keys[index], {}).get('is_manual')}
                if not fresh:
                    return
                committed.update(fresh)
                painted_keys = []
                for index,result in list(fresh.items()):
                    key = keys[index]
                    if items[index].get('draft'):
                        binding = job.confirmed.get(key)
                        if binding:
                            if self.promote_draft(scope, binding, result, job):
                                painted_keys.append((scope, binding[0]['id']))
                        else:
                            self.drafts[key] = result, job
                            self.drafts.move_to_end(key)
                        del fresh[index]
                        continue
                    self.results[key] = result
                    self.results.move_to_end(key)
                    self.previews.pop(key, None)
                while len(self.results) > 4096:
                    self.results.popitem(last=False)
                while len(self.drafts) > 80:
                    self.drafts.popitem(last=False)
                painted_keys.extend(keys[index] for index in fresh)
                if self.matches(scope, painted_keys):
                    self.paint()
                if not fresh:
                    return
                indexed = [dict(self.render_record(items[index], result), _branch_epoch=scope[2],
                                clear_epoch=job.clear_epoch) for index,result in fresh.items()
                           if items[index]['story_key']]
            if indexed:
                self.publish_index(tuple(items[0]['story_scope']), indexed)
            host._history_observations.submit(self.archive, scope, items, prefixes, complete_prefix,
                                               config, fresh, archived_versions, job.storage_token)

        from request_policy import (
            RequestPriority, admission_cooldown, admission_priority, admission_relevant, request_reasoning,
            transport_admitted, request_preempted, translation_error_kind,
        )
        from renpylens_sdk.contracts import CancellationSignal, call_cancelled

        def priority():
            current = self.current
            if (current and current[0] == scope
                    and any(self.requests.get((scope, row['id'])) is job for row in current[2])
                    and not host._page_was_left((current[1]['session_id'], current[1]['state_version']),
                                               current[1]['graph_id'])):
                return RequestPriority.CURRENT_DIALOGUE
            return RequestPriority.PREFETCH if job.background else RequestPriority.REUSABLE_INFLIGHT

        def note_reasoning(state):
            if isinstance(state, dict):
                with host._publication_lock:
                    job.admitted_effort = state.get('effort', 'off')

        lease_token = call_cancelled.set(CancellationSignal(call_cancelled.get(), job.cancelled))
        relevance = admission_relevant.set(relevant)
        rank = admission_priority.set(priority)
        admission = transport_admitted.set(admitted)
        feedback = admission_cooldown.set(cooldown)
        reasoning_observer = admitted_reasoning.set(note_reasoning)
        try:
            if config.get('translation_engine')=='builtin':
                from core.builtin_access import require_daily_quota
                require_daily_quota(getattr(host,'daily_quota',{}))
            if job.preempted_transports:
                grace_deadline = time.monotonic() + _PREEMPT_TRANSPORT_GRACE_SECONDS
                for idle in job.preempted_transports:
                    while True:
                        remaining = grace_deadline - time.monotonic()
                        if remaining <= 0 or idle.wait(min(0.02, remaining)):
                            break
                        if job.cancelled.is_set() or cancel.is_set() or host.closing or not relevant():
                            self.record_cancelled(job)
                            return
            with host._publication_lock:
                if job.cancelled.is_set() or cancel.is_set() or not relevant():
                    self.record_cancelled(job)
                    return
                job.transport_idle.clear()
            try:
                with host._story_client(not job.background,None,cancel,relevant=relevant) as client:
                    if not relevant():
                        self.record_cancelled(job)
                        return
                    base_reasoning = request_reasoning.get()
                    def job_reasoning():
                        state = base_reasoning()
                        if job.sent:
                            note_reasoning(state)
                        return state
                    job_reasoning_token = request_reasoning.set(job_reasoning) if base_reasoning is not None else None
                    try:
                        journal.emit('translation','translation.story_prefetch_request' if job.background else
                                     'translation.visible_request',entry_id=items[0]['id'],count=len(items))
                        outcome = client.translate_batch(request,on_progress=progress)
                        if (not job.background and outcome.error and translation_error_kind(outcome.error) == 'rate_limit'
                                and not any(outcome.translations) and self.matches(scope, keys)):
                            retrying = True
                            outcome = client.translate_batch(request,on_progress=progress)
                    finally:
                        if job_reasoning_token is not None:
                            request_reasoning.reset(job_reasoning_token)
            finally:
                job.transport_idle.set()
            completed = {}
            for index,value in enumerate(outcome.translations):
                if index not in outcome.pending and index not in outcome.failures:
                    result = validated_result(index, value, outcome.style_spans.get(index, []),
                                              outcome.speaker_translations.get(index, ''))
                    if result:
                        completed[index] = result
            publish_results(completed)
            if relevant() and name_snapshot and outcome.name_updates and config.get('auto_collect_names', True):
                host._history_observations.submit(self.archive_names, scope, items, request,
                                                   outcome.name_updates, name_snapshot, archived_versions)
            if submission_paused(outcome.error):
                self.record_cancelled(job, outcome.error)
                return
            if outcome.error:
                raise outcome.error
            if not completed and not committed:
                raise ValueError('Visible page translation did not validate')
            cancelled = job.cancelled.is_set() or cancel.is_set() or host.closing or scope != self.scope()
            if cancelled:
                self.record_cancelled(job)
            missing = [key for index,key in enumerate(keys) if index not in completed and index not in committed]
            if missing and not cancelled:
                journal.stage('partial', event='translation.visible_result')
            if missing and not job.background:
                with host._publication_lock:
                    if self.matches(scope, missing):
                        from i18n import tr
                        self.previews.update({key:FailedPreview(tr('translation.failed_detail', detail='Invalid result')) for key in missing})
                        preserve_status = True
                        self.paint()
        except CancelledError as error:
            preempted = request_preempted(error)
            self.record_cancelled(job, error)
        except Exception as error:
            preempted = request_preempted(error)
            # RPC cancellation arrives as a service error, not the local
            # CancelledError. It must never paint a failure on the successor.
            rpc_cancelled = isinstance(error, ServiceError) and error.code == 'CANCELLED'
            if rpc_cancelled and not preempted:
                job.cancelled.set()
            if preempted or submission_paused(error) or rpc_cancelled:
                self.record_cancelled(job, error)
                return
            if job.cancelled.is_set() or cancel.is_set() or host.closing or scope != self.scope():
                self.record_cancelled(job)
            else:
                journal.stage('partial' if committed else 'failed', event='translation.visible_result')
            journal.exception('translation','translation.visible_request_failed',error,entry_id=items[0]['id'])
            with host._publication_lock:
                missing = [key for index,key in enumerate(keys) if index not in committed]
                if self.matches(scope,missing):
                    if not job.background:
                        from i18n import tr
                        self.previews.update({key:FailedPreview(tr('translation.failed_detail',detail=str(error))) for key in missing})
                        self.paint()
                        preserve_status = True
        finally:
            admitted_reasoning.reset(reasoning_observer)
            admission_cooldown.reset(feedback)
            transport_admitted.reset(admission)
            admission_priority.reset(rank)
            admission_relevant.reset(relevance)
            call_cancelled.reset(lease_token)
            followup = None
            with host._publication_lock:
                confirmed = job.confirmed_keys()
                retryable = self.release(job, preserve_status=preserve_status,
                                         refund=preempted or job.cancelled.is_set() or cancel.is_set())
                page = host._published_page
                if (self.matches(scope, keys + confirmed) and (host.game_submission.paused or
                        (page and not page['is_partial'] and not page['data'].get('can_retranslate')))):
                    self.paint()
                if ((job.background or preempted) and not job.cancelled.is_set() and not cancel.is_set()
                        and not host.closing and not host.remote_quota_blocked() and host.game_submission.capture().allowed
                        and job.storage_token == host.cache.scope_token()):
                    missing = [key for index,key in enumerate(keys) if index not in committed
                               and key not in self.results and key not in self.requests]
                    missing.extend(key for key in confirmed if key not in self.results and key not in self.requests)
                    if missing and self.matches(scope, missing):
                        restart_visible = self.current[1]
                deferred = self.deferred_forecast
                if deferred:
                    forecast, forecast_scope, blockers, guard = deferred
                    if scope == forecast_scope and any(key in blockers for _, key in keys):
                        if not (job.cancel_reason == 'preempted' and any(
                                not other.background and other.replenish_forecast
                                for other in set(self.requests.values()))):
                            self.deferred_forecast = None
                            if guard():
                                followup = forecast
                if (followup is None and job.replenish_forecast and not job.cancelled.is_set()
                        and not cancel.is_set() and not host.closing and self.current
                        and self.current[0] == scope and self.latest_forecast
                        and self.page_key(self.latest_forecast) == self.page_key(self.current[1])):
                    self.deferred_forecast = None
                    followup = self.latest_forecast
                if retryable and job.background and self.lease_valid(job) and self.latest_forecast:
                    followup = self.latest_forecast
            if restart_visible and self.current and self.current[1] is restart_visible:
                self.receive(restart_visible)
            if followup is not None and not host.remote_quota_blocked():
                self.forecast(followup)

    @staticmethod
    def render_record(item, result):
        row = {key:result[key] for key in ('translation','speaker_translation','style_spans','is_manual') if key in result}
        row.update(id=item['id'], entry_id=item['id'], source=item['source'], story_key=item['story_key'],
                   version=result.get('version') or str(time.time_ns()))
        name = result.get('speaker_translation')
        if item.get('who'):
            row['speaker'] = dict(source=item['who'], character_id=item['character_id'], translation=name)
        else:
            row.pop('speaker',None)
        return row

    def publish_index(self, scope, rows, *, replace_manual=False):
        host = self.host
        if host.closing or not host.runtime_story.matches(scope,host.config):
            return
        try:
            if replace_manual:
                publication = host.runtime_story.publish(scope, rows, replace_manual=True)
            else:
                publication = host.runtime_story.publish(scope, rows)
            if publication and host.hook_control_session and host.latest_hook_graph == scope[2]:
                epoch, keys = publication
                # This is independent of pack compilation and SQLite archival.
                # The game can still read through the same index if disconnected.
                for start in range(0, len(keys), 64):
                    host.send_hook_control_command('story_warm', dict(
                        session_id=host.hook_control_session, graph_id=scope[2],
                        scope=list(scope), clear_epoch=epoch, keys=keys[start:start + 64]))
        except OSError as error:
            journal.exception('translation','presentation.index_write_failed',error)

    def warm_visits(self, scope, token, rows):
        """Legacy Ren'Py has no file index. Bridge only exact, accepted visits
        until the next authoritative mirror, without waiting for pack I/O."""
        from core.render_pack_compiler import compile_entries
        host = self.host
        session = host.hook_control_session
        graph = host.latest_hook_graph
        if not session or not graph or getattr(host.session.target, 'engine', '') != 'renpy':
            return
        rows = [row for row in rows if row and row.get('pack_context') and not row.get('story_key')
                and row.get('render_graph') == graph and row.get('translation') and not row.get('is_manual')]
        if not rows:
            return
        _, _, entries = compile_entries(scope[0], host.config, rows, {})
        revision = host._render_export_revision
        units = [dict(unit, visit=context) for key,(unit,context) in entries.items()
                 if unit['entry_version'] == host.cache.entry_version(key)]
        if (units and not host.closing and session == host.hook_control_session and graph == host.latest_hook_graph
                and scope == self.scope() and token == host.cache.scope_token() and token[:2] == scope[:2]):
            host.send_hook_control_command('story_warm', dict(session_id=session, graph_id=graph,
                scope=[*scope[:2], graph], through_revision=revision, units=units))

    def archive(self, scope, items, prefixes, complete_prefix, config, completed, archived_versions, token):
        host = self.host
        if scope != self.scope():
            return
        cache = host.cache
        if token != cache.scope_token() or token[:2] != scope[:2] or scope != self.scope():
            return
        rows = [cache_item(items[index],prefixes[index],config,complete=complete_prefix) for index in completed]
        names = []
        for index, row in zip(completed,rows):
            if row.get('story_key') and row.get('speaker'):
                key = speaker_slot(row['story_key'])
                names.append(dict(row, id=translation_id(row['story_scope'], key), story_key=key,
                                  story_slot='speaker', story_parent=row['story_key'], source=row['speaker'],
                                  what=row['speaker'], display_text=row['speaker'],
                                  translation=completed[index].get('speaker_translation') or ''))
        cache.observe_sources(rows + names,scope=token,preserve_metadata=True)
        translated_names = [name for name in names if name['translation']]
        if translated_names:
            cache.accept_machine(translated_names,scope=token,
                expected_versions={name['id']:cache.entry_version(name['id']) for name in translated_names},
                valid=lambda:scope==self.scope())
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
        published = set()
        for values, replace_machine in ((inserts, False), (revisions, True)):
            if values:
                accepted = cache.accept_machine(values, scope=token, expected_versions=versions,
                    replace_machine=replace_machine, valid=lambda:scope==self.scope())
                published.update(accepted)
                archived_versions.update((identity, cache.entry_version(identity)) for identity in accepted)
        archived = {row['id']:cache.get_entry(row['id']) for row in rows}
        if published and not items[0].get('story_scope'):
            self.warm_visits(scope, token, [archived[key] for key in published if key in archived])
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
        if scope != self.scope():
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
                    valid=lambda:scope==self.scope()):
                if items[0]['story_scope']:
                    story_scope = tuple(items[0]['story_scope'])
                    host.refresh_story_names(story_scope)
                host.interface_names_changed(scope[0])
        host._name_observations.submit(archive_names)
