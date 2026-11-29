"""Own live translation, prefetch, stream previews and ordered hook text state."""
from __future__ import annotations
from copy import deepcopy
from collections import OrderedDict
from contextlib import closing, contextmanager, nullcontext
from contextvars import copy_context
from concurrent.futures import CancelledError, ThreadPoolExecutor
import re
import threading
import time
import uuid
from cache import ENTRY_TYPE_DIALOGUE, ENTRY_TYPE_CHOICE, matches_translation_policy, normalize_speaker_name
from characters import character_key
from core import logging as journal
from core.events import Signal
from core.game_submission import GameSubmission, submission_paused
from core.dialogue_history import DialogueHistory
from core.interface_translation import InterfaceTranslations, interface_record
from core.presentation_text import interface_template
from core.dialogue_identity import (canonical_line, context_line, context_matches, prediction_id,
                                    cache_item, history_row, reuse_fingerprint, rpgmaker_dialogue_site)
from renpylens_sdk.story import same_position
from core.prefetch_policy import PrefetchPolicy
from core.scheduler import TranslationScheduler
from core.hook_protocol import HookProtocol
from core.logging import _console_print
from core.translation_preview import stream_batch, clear_previews, preview_scope, content_revision, StoryRequestCancellation
from i18n import tr
from request_policy import (RequestOptions, AdmissionState, RateLimitError, KeyExpiredError,
                            admission_cooldown, admission_relevant, retry_visible_rate_limit)
from translator import create_translator
from renpylens_sdk.translation_quality import validate_translation
from translation_errors import describe_translation_error
from translation_stream import visible_stream_text
from renpylens_semantics.protocol import EventOrderTracker
from renpylens_sdk.contracts import ServiceError, EditConflictError
from renpylens_sdk.translation_types import TranslationHistoryEntry


class TranslationService:
    def __init__(self, *, config, cache, session, state_lock, publish, display, refresh_texts,
                 set_status, task_active, jobs, reading_progress, plugin_registry=None, engines=None, batch_service=None,
                 session_controls=None, current_text_event=lambda _:None, prefetch_service=None, basic_prefetch=False):
        self.prefetch_policy = PrefetchPolicy(prefetch_service, self.prefetch_session_settings if basic_prefetch else None)
        self.prefetch_wire_modes = False
        self.prefetch_wire_generation = 0
        self.prefetch_wire_settings = None
        self._renpy_prefetch_ready_session = ''
        self.prefetch_plan_lock = threading.Lock()
        self.inflight_revision = 0
        self.story_revision = 0
        self.session_controls = session_controls
        self.batch_service = batch_service
        from engine_adapters import engine_adapter
        self.engine_adapter = engines.adapter if engines else engine_adapter
        self.plugin_registry = plugin_registry
        self.config, self.cache, self.session = config, cache, session
        from renpylens_sdk.entities import name_policy_stamp
        self.cache.name_policy=name_policy_stamp(config)
        self.interface_translations = InterfaceTranslations(cache,
            names_changed=lambda:self.interface_names_changed(self.cache.game_id),
            texts_changed=lambda:self.refresh_texts())
        from core.visible_interfaces import VisibleInterfaces
        self.visible_interfaces=VisibleInterfaces(self)
        self.state_lock = state_lock
        from core.current_text import CurrentText
        self.visible_text=CurrentText(current_text_event)
        self.publish, self.display = publish, display
        self.refresh_texts, self.set_status = refresh_texts, set_status
        self.task_active, self._jobs = task_active, jobs
        self.reading_progress = reading_progress
        self.closing = False
        self._name_observations=ThreadPoolExecutor(max_workers=1,thread_name_prefix='name-observations')
        self._history_observations=ThreadPoolExecutor(max_workers=1,thread_name_prefix='history-observations')
        self._followup_lock = threading.Lock()
        self._followup_pending = None
        self._followup_working = False
        self.game_submission = GameSubmission()
        self._submission_refresh_pending = None
        self._publication_lock=threading.RLock()
        self._published_page=None
        self._publication_ready=threading.Event()
        self._pending_publication=None
        self._publication_thread=threading.Thread(target=self._publish_pending_pages,
                                                  name='visible-page',daemon=True)
        self._publication_thread.start()
        self._render_pages=None
        self._render_projection_lock=threading.Lock()
        self._render_mirror_indexes=OrderedDict()
        self._render_export_revision=time.time_ns()//1000
        self._fast_lock=self._publication_lock
        self._fast_current=None
        self._fast_running=False
        self._fast_seen=None
        self._fast_jobs=ThreadPoolExecutor(max_workers=1,thread_name_prefix='cached-page-display')
        from core.visible_dialogue import VisibleDialogue
        self.visible_dialogue=VisibleDialogue(self)
        self.runtime_story = None
        self.cancel = threading.Event()
        self.admission = AdmissionState()
        self._last_cooldown_reported = 0
        self._legacy_cooldown = (None, 0)
        if hasattr(self.admission, 'add_cooldown_listener'):
            self.admission.add_cooldown_listener(self._on_rate_limit_cooldown)
        self.translation_jobs = TranslationScheduler(realtime_workers=2)
        self.last_displayed_data = {}
        self.formatted_overlay_runs = ('', [])
        self.screen_text_active = False
        self.dialogue_history = DialogueHistory()
        self.branch_client_generation = -1
        self.translator = None
        self._realtime_spare = None
        self._realtime_slots = threading.Condition()
        self._realtime_busy = set()
        self.prefetch_translator = None
        # Client construction/retirement is separate from locks held during I/O.
        self.client_lock = threading.RLock()
        self.prefetch_lock = threading.RLock()
        self.prefetch_running = False
        self.latest_prefetch_items = []
        self._ready_prefetch = None
        self.hook_prefetch_control = False
        self.hook_control_session = ''
        self.current_dialogue_item = None
        self.current_choice_items = []
        self._speaker_display = None
        self._speaker_display_revision = object()
        self.predicted_items = {}
        self.current_history_snapshot = ()
        self.retranslation_token = 0
        self.retranslation_running = False
        self.latest_prefetch_menu_id = ""
        self.latest_branch_prefetch = {}
        self._pending_branch_prediction = None
        self.inflight_texts = set()
        self.inflight_meta = {}
        self._script_dialogue_owners = OrderedDict()
        self.inflight_lock = threading.Lock()
        self.text_generation = 0
        self.foreground_translation_pending = threading.Event()
        self.foreground_translation_count = 0
        self.branch_prefetch_condition = threading.Condition()
        self.branch_prefetch_queue = []
        self.branch_prefetch_queued_texts = set()
        self.branch_prefetch_session = ""
        self.branch_prefetch_graph = ""
        self.branch_prefetch_menu = ""
        self.branch_prefetch_version = -1
        self.branch_prefetch_selected = None
        self.branch_selection_tombstones = {}
        self.latest_hook_state_session = ""
        self.latest_hook_graph = ""
        self.latest_hook_state_version = -1
        self.latest_hook_event_seq = -1
        self.hook_event_order = EventOrderTracker()
        self.current_hook_state = None
        self.prefetch_hook_state = None
        self.screen_prefetch_hook_state = None
        self.latest_hook_node_id = ""
        self.pending_font_update = None
        self.latest_hook_edge_id = ""
        self.latest_hook_block_id = ""
        self.branch_prefetch_epoch = 0
        self.branch_cache_epoch = 0
        self.branch_translator = None
        self.branch_translator_generation = 0
        self.branch_worker_stop = False
        self.runtime_token_values = {}
        self.runtime_display_texts = {}
        self.runtime_text_affixes = {}
        self.translator_lock = threading.RLock() # 保护翻译器实例的切换与访问
        self.hook_ready_event = threading.Event()
        self.hook_runtime_ready_event = threading.Event()
        self.hook_session_ready = False
        self.hook_runtime_ready = False
        self.preview_lock = threading.RLock()
        self.preview_display_lock = threading.RLock()
        self.translation_previews = {}
        self.preview_timer = None
        self.preview_last_emit = 0.0
        self._provider_preview_ready = threading.Event()
        self._provider_preview_urgent = False
        self._diagnostic_stop = threading.Event()
        self._diagnostic_wait_started = None
        self._diagnostic_reported = set()
        self.translation_ready = Signal()
        self.translation_ready.connect(self.deliver_display)
        self.translation_progress = Signal()
        self.translation_progress.connect(self.on_stream_progress)
        self._provider_preview_thread = threading.Thread(target=self._publish_provider_previews,
            daemon=True,name='translation-stream-preview')
        self._provider_preview_thread.start()
        self.status_signal = Signal()
        self.status_signal.connect(lambda value: publish('status', {'message': str(value)}))
        self.key_expired_signal = Signal()
        self.key_expired_signal.connect(lambda: publish('error', {'code':'KEY_EXPIRED','message':str(tr('translation.error_key_expired'))}))
        self.retranslation_finished = Signal()
        self.retranslation_finished.connect(self.on_retranslation_finished)
        self.rebuild_translator()
        self.branch_thread = threading.Thread(target=self.branch_prefetch_worker, daemon=True, name='branch-prefetch')
        self.branch_thread.start()
        self._diagnostic_thread = threading.Thread(target=self._diagnostic_loop, daemon=True, name='translation-diagnostics')
        self._diagnostic_thread.start()

    def diagnostics_snapshot(self):
        scheduler = self.translation_jobs.snapshot()
        current = self.current_entry_id
        entries = [row['id'] for row in self.page_items() if row.get('id')]
        state = (self.current_text or {}).get('state', '')
        page = self._published_page
        if (page and page['data'].get('live_page_protocol') == 2
                and (page['game_id'], page['target_lang']) == (self.cache.game_id, self.config['target_lang'])):
            story = page['story']
            if not self._page_was_left((story['session_id'], story['state_version']), story['graph_id']):
                current = page['data'].get('id') or next(iter(page['data'].get('choice_ids', ())), '')
                entries = [identity for identity in
                           (page['data'].get('id'), *page['data'].get('choice_ids', ())) if identity]
                state = 'pending' if page['is_partial'] else 'complete'
        owners = []
        busy = not self.inflight_lock.acquire(blocking=False)
        if not busy:
            try:
                owners = [{'entry_id': key, 'owner': row.get('owner', ''), 'generation': row.get('gen'),
                           'job_id':row.get('job_id',''),
                           'running': bool(row.get('stream_running')),
                           'age_seconds':round(max(0, time.perf_counter()-row.get('started', time.perf_counter())), 2)}
                          for key, row in self.inflight_meta.items()][:100]
            finally:self.inflight_lock.release()
        return {'sampled_at':time.time(), 'game_id':self.cache.game_id,
                'subtitle_connected':getattr(self,'subtitle_connected',False),
                'last_progress_at':max([job['progress_at'] for job in scheduler['jobs']] or
                                       [getattr(self,'_diagnostic_observed_at',None) or 0]),
                'target_lang':self.config['target_lang'], 'generation':self.text_generation,
                'session_id':getattr(self.session, 'session_id', ''), 'entry_id':current,
                'entry_ids':entries,
                'text_state':state,
                'foreground_pending':self.foreground_translation_pending.is_set(),
                'cache_complete':state == 'complete',
                'owners':owners, 'owners_busy':busy, **scheduler}

    def check_diagnostics(self, now=None):
        now = time.time() if now is None else now
        snapshot = self.diagnostics_snapshot()
        identity = (tuple(snapshot['entry_ids']), snapshot['generation'])
        if snapshot['text_state'] != 'pending':
            self._diagnostic_wait_started = None
            self._diagnostic_reported.clear()
            return
        if self._diagnostic_wait_started is None or self._diagnostic_wait_started[0] != identity:
            self._diagnostic_wait_started = identity, now
            self._diagnostic_reported.clear()
        age = now-self._diagnostic_wait_started[1]
        entries = set(snapshot['entry_ids'])
        owned = snapshot['owners_busy'] or any(row['entry_id'] in entries for row in snapshot['owners'])
        jobs = [job for job in snapshot['jobs'] if entries.intersection(job.get('entry_ids', []))]
        reason = ('no_task' if not owned and not jobs and age >= 5 else
                  'no_progress' if age >= self.config.get('api_timeout_seconds',120) and
                  now-max([job['progress_at'] for job in jobs] or [self._diagnostic_wait_started[1]]) >=
                  self.config.get('api_timeout_seconds',120) else '')
        if reason and reason not in self._diagnostic_reported:
            self._diagnostic_reported.add(reason)
            journal.emit('translation','translation.waiting_abnormal',level='WARNING',reason=reason,
                         entry_id=snapshot['entry_id'],generation=snapshot['generation'],
                         waiting_seconds=round(age), snapshot=snapshot)

    def _diagnostic_loop(self):
        while not self._diagnostic_stop.wait(1):
            if ((self.current_text or {}).get('state') == 'pending'
                    or (self._published_page or {}).get('is_partial') or self._diagnostic_wait_started):
                try:self.check_diagnostics()
                except Exception as error:journal.exception('translation','translation.diagnostics_failed',error)

    @property
    def game_title(self):
        game = self.session.target
        return game.title if game else 'Unknown Game'

    @property
    def current_text(self):return self.visible_text.value

    @property
    def current_entry_id(self):
        return (self.current_dialogue_item or {}).get('id', '')

    def page_translation(self, row):
        origin=row.get('resolved_entry')
        if origin:
            return self.cache.get(origin) or row.get('resolved_translation') or self.cache.get(row['id'])
        return row.get('resolved_translation') or self.cache.get(row['id'])

    def text_state(self, **changes):
        previous=self.visible_text.value
        fields={key:previous[key] for key in ('source','translation','speaker','kind','state','choices') if key in previous}
        self.visible_text.update(game_id=self.cache.game_id,session_id=getattr(self.session,'session_id',''),
            target_lang=self.config['target_lang'],**{**fields,**changes})

    def clear_current_text(self):
        with self._publication_lock:
            self.visible_dialogue.cancel_pending_translation()
            self.visible_dialogue.current=None
            self.visible_dialogue.deferred_forecast=None
            self.visible_dialogue.results.clear()
            self.visible_dialogue.profile_catalog=None
            self.visible_dialogue.name_snapshots.clear()
            self._published_page=None
            self._pending_publication=None
            self._render_pages=None
            self._render_cache_export=None
            self._render_projection=None
            self._verified_render=None
            self.visible_interfaces.view=None
            self._fast_current=None
            self._fast_seen=None
        if self.current_text:self.text_state(source='',translation='',speaker='',choices=[],state='cleared',reason='clear',origin='game')

    def deliver_display(self, text, *, is_partial=None, text_reason='update', rate_limited=False, **flags):
        if self._page_was_left(self.current_hook_state, self.latest_hook_graph):
            return
        data=self.last_displayed_data
        # Interface templates replace changing numbers, while visible source
        # keeps the original text. The entry ID still owns the same page.
        if text_reason is not None and self.current_text and (data.get('what','')==self.current_text['source'] or
                data.get('id') and data['id']==self.current_entry_id):
            source=data.get('what','')
            identity=(self.current_dialogue_item or {}).get('id')
            cached=self.page_translation(self.current_dialogue_item) if identity else ''
            preview=self.stream_preview_text(identity, cached) if is_partial else ''
            value=preview or cached or ''
            state='partial' if preview else 'complete' if cached or not source else 'pending' if is_partial else 'failed'
            if text_reason=='queue_busy':
                state='failed'
            elif not source and self.current_choice_items:
                state='pending' if any(not self.choice_translation(row) for row in self.current_choice_items) else 'complete'
            origin='refresh' if text_reason=='refresh' else 'stream' if preview else 'cache' if getattr(self,'_initial_display',False) and cached else 'translation'
            self.text_state(translation=value,state=state,reason=text_reason,origin=origin)
        identity=self.current_entry_id
        record=self.translation_previews.get(identity,{})
        state='partial' if is_partial else ('complete' if (self.current_text or {}).get('state') == 'complete' else 'status')
        diagnostic={**record.get('diagnostic', {}), **journal.context_fields(), 'entry_id':identity,
                    'generation':self.text_generation,'state':state}
        marker=(identity,self.text_generation,state)
        if marker != getattr(self,'_last_display_diagnostic',None):
            self._last_display_diagnostic=marker
            flags['diagnostic']=diagnostic
        from core.page_snapshot import freeze_page
        page=freeze_page(self,text,is_partial,packed=self._packed_runtime())
        if rate_limited:
            page['data']['rate_limited'] = True
        self.publish_page(page,**({'is_partial':is_partial} if is_partial is not None else {}),**flags)

    def _page_was_left(self, state, graph):
        received=getattr(self,'visible_watermark',lambda:None)()
        return any(state and latest and latest[0]==(state[0],graph)
                   and type(state[1]) is int and state[1]<latest[1]
                   for latest in (received,self._fast_seen))

    def _packed_runtime(self):
        page=getattr(self,'visible_watermark',lambda:None)()
        return bool(page and page[0]==(self.latest_hook_state_session,self.latest_hook_graph))

    def _current_job_relevant(self, generation):
        return generation==self.text_generation and not self._page_was_left(self.current_hook_state,self.latest_hook_graph)

    def publish_page(self, page, _guard=lambda:True, _provisional=False, _visible_owner=False, **flags):
        with self._publication_lock:
            if not _guard():return
            previous=getattr(self,'_published_page',None)
            before=previous['story'] if previous else {}
            after=page['story']
            active=self.visible_dialogue.current
            if (not _visible_owner and active and active[0]==self.visible_dialogue.scope()
                    and self.visible_dialogue.page_key(active[1])==(
                        after['session_id'],after['graph_id'],after['state_version'])):return
            if self._page_was_left((after['session_id'],after['state_version']),after['graph_id']):return
            if (before.get('session_id')==after['session_id'] and before.get('graph_id')==after['graph_id']
                    and (before.get('state_version',-1)>after['state_version'] or
                         _provisional and before.get('state_version')==after['state_version'])):return
            self._page_sequence=getattr(self,'_page_sequence',0)+1
            page['sequence']=self._page_sequence
            self._published_page=page
            current=getattr(self,'visible_watermark',lambda:None)()
            if current and current[0]==(after['session_id'],after['graph_id']):
                self._pending_publication=(page,flags)
                self._publication_ready.set()
                return
            self.display(page['text'],page=page,**flags)

    def _publish_pending_pages(self):
        while not self.closing:
            self._publication_ready.wait()
            with self._publication_lock:
                pending=self._pending_publication
                self._pending_publication=None
                self._publication_ready.clear()
            if not pending or self.closing:
                continue
            page,flags=pending
            story=page['story']
            if page is not self._published_page or self._page_was_left(
                    (story['session_id'],story['state_version']),story['graph_id']):
                continue
            try:
                self.display(page['text'],page=page,**flags)
            except Exception as error:
                if not self.closing:
                    journal.exception('translation','translation.page_publication_failed',error)

    def page_snapshot(self):
        return deepcopy(getattr(self,'_published_page',None))

    def names_edited(self, game_id):
        if game_id!=self.cache.game_id:return
        self.invalidate_speaker_display()
        self.cache.invalidate()
        self.reset_branch_prefetch(discard_results=True,reset_event_order=False)
        self._render_cache_export=None
        scope=(game_id,self.config['target_lang'])
        policy=self.render_policy()
        catalog=self.cache.characters.render_profiles(game_id=game_id)
        name_snapshot=self.cache.characters.snapshot(game_id) if self.config.get('auto_collect_names',True) else None
        if scope==(self.cache.game_id,self.config['target_lang']) and policy==self.render_policy():
            self.visible_dialogue.publish_catalog(scope,catalog,name_snapshot)
            self.visible_interfaces.refresh_profiles((*scope,policy),catalog,name_snapshot)
            if self.runtime_story:
                story_scope = self.runtime_story.scope(self.config)
                if story_scope[:2] == scope:
                    self.refresh_story_names(story_scope, catalog)
        self.refresh_current_display_from_cache()
        self.submit_current_page()

    def interface_names_changed(self, game_id):
        if not game_id or game_id != self.cache.game_id or self.closing:
            return
        self.invalidate_speaker_display()
        token = self.cache.scope_token()
        self.cache.invalidate_render_names(scope=list(token))
        self._render_cache_export = None
        self._render_projection = None
        scope = (game_id, self.config['target_lang'], self.render_policy())
        profiles = self.cache.characters.render_profiles(game_id=game_id)
        names = self.cache.characters.snapshot(game_id) if self.config.get('auto_collect_names', True) else None
        if self.cache.scope_token() == token:
            self.visible_interfaces.refresh_profiles(scope, profiles, names)
            self.visible_dialogue.publish_catalog(scope[:2], profiles, names)
            if self.runtime_story:
                story_scope = self.runtime_story.scope(self.config)
                if story_scope[:2] == scope[:2]:
                    self.refresh_story_names(story_scope, profiles)
            self.visible_dialogue.refresh_speaker(scope[:2])
            self.publish('characters', {'game_id': game_id})
            self.refresh_texts(invalidate_ui={'game_ids': [game_id], 'target_lang': scope[1]})

    def refresh_story_names(self, scope, profiles=None):
        labels = self.runtime_story.refresh_names(scope, self.config, self.cache.characters, profiles=profiles)
        if labels is not None and tuple(scope[:2]) == self.visible_dialogue.scope()[:2]:
            self.visible_dialogue.speaker_labels = tuple(scope[:2]), labels

    def render_cache_snapshot(self, *, graph_id=None, known_revision=None, rebuild=False, copy_result=True):
        """Build a compact background mirror; current-page reads never call it."""
        started=time.perf_counter()
        with self._render_projection_lock:
            snapshot=self._build_render_cache(graph_id,known_revision,rebuild=rebuild)
            ready_at=time.perf_counter()
            if not snapshot['ready'] or snapshot.get('delta'):
                return snapshot
            from renpylens_semantics.render_pack import mirror_units
            scope=(snapshot['game_id'],snapshot['target_lang'],snapshot['graph_id'])
            indexes=self._render_mirror_indexes
            key=(*scope,snapshot['revision'])
            previous=indexes.get((*scope,known_revision))
            if key not in indexes:
                indexes[key]=mirror_units(snapshot['units'],True)
                if len(indexes)>3:
                    if previous is not None:
                        indexes.move_to_end((*scope,known_revision))
                    indexes.popitem(last=False)
            if previous is None:
                indexed_at=time.perf_counter()
                result=deepcopy(snapshot) if copy_result else snapshot
                if len(snapshot['units'])>128:
                    journal.emit('translation','presentation.full_pack_export',unit_count=len(snapshot['units']),
                        projection_ms=round((ready_at-started)*1000,2),
                        index_ms=round((indexed_at-ready_at)*1000,2),
                        copy_ms=round((time.perf_counter()-indexed_at)*1000,2))
                return result
            entries=indexes[key]
            changed=[row for key,row in entries.items() if previous.get(key)!=row]
            return dict(ready=True,game_id=scope[0],target_lang=scope[1],graph_id=scope[2],
                revision=snapshot['revision'],delta=True,labels=snapshot['labels'],
                units=deepcopy(changed) if copy_result else changed,
                removed=[list(key) for key in previous if key not in entries])

    def render_policy(self):
        from renpylens_sdk.entities import name_policy_stamp
        return (name_policy_stamp(self.config),self.config.get('source_lang',''),
                self.config.get('batch_prompt',''),self.config.get('history_count',8),
                self.config.get('auto_collect_names',True))

    def render_projection_current(self, pack, storage_revision, policy):
        current=self._render_cache_export
        return (current is not None and current[0][1:]==(pack['graph_id'],storage_revision,policy)
                and current[1]['revision']==pack['revision'])

    def startup_projection(self, pack):
        with self._render_projection_lock:
            if (self._render_projection and self._render_cache_export
                    and self._render_cache_export[1]['revision']==pack['revision']):
                return self._render_projection[1:]

    @staticmethod
    def _render_history_index(rows):
        pages={}
        for row in rows:
            if row['entry_type']=='interface':
                continue
            pages.setdefault(row['render_visit'],[]).append(row)
            if row.get('render_context'):
                pages.setdefault(row['render_context'],[]).append(row)
        return pages

    def restore_render_cache(self, pack, projection, source, revision, policy):
        """Rebase a verified disk pack onto this process's mirror versions."""
        from renpylens_semantics.render_pack import STABLE, binding_key, mirror_units
        with self._render_projection_lock:
            scope=self.cache.scope_token()
            graph=pack['graph_id']
            if scope[:2]!=(pack['game_id'],pack['target_lang']):
                return None
            speakers=sorted({(speaker['source'],speaker.get('character_id','')) for row in pack['units']
                             if (speaker:=row.get('speaker')) and speaker.get('source')})
            profiles=self.cache.translation_context(
                scope[0],[dict(who=who,character_id=identity) for who,identity in speakers]) if speakers else []
            names=self.cache.characters.snapshot(scope[0]) if self.config.get('auto_collect_names',True) else None
            interface_profiles=self.cache.characters.render_profiles(game_id=scope[0])
            verified={(row['role'],binding_key(row['binding']),row['source']) for row in pack['units']
                      if row['visit']==STABLE and row['role'] in ('dialogue','choice')}
            index=mirror_units(pack['units'],True)
            pages=self._render_history_index(projection[0].values())
            if (scope!=self.cache.scope_token() or policy!=self.render_policy()
                    or revision!=self.cache.runtime_revision() or source!=self.cache.render_source_stamp()):
                return None
            self._render_export_revision+=1
            snapshot=dict(pack,ready=True,revision=self._render_export_revision)
            self.visible_dialogue.profiles={scope[:2]:dict(zip(speakers,profiles))}
            self.visible_dialogue.publish_catalog(scope[:2],interface_profiles,names)
            self.visible_interfaces.publish((*scope[:2],policy),projection[0],interface_profiles,names,snapshot['units'])
            stamp=(scope,graph,revision,policy)
            self._render_pages=(stamp,pages)
            self._render_projection=(stamp,*projection)
            self._render_cache_export=(stamp,snapshot)
            self._verified_render=(scope[:2],graph,verified)
            self._render_mirror_indexes[(*scope[:2],graph,snapshot['revision'])]=index
            if len(self._render_mirror_indexes)>3:
                self._render_mirror_indexes.popitem(last=False)
            return snapshot

    def _build_render_cache(self, graph_id, known_revision=None, *, rebuild=False):
        from core.render_pack_compiler import compile_pack, compile_in_worker, pack_settings
        config=pack_settings(self.config)
        policy=self.render_policy()
        scope=self.cache.scope_token()
        graph=self.latest_hook_graph if graph_id is None else graph_id
        revision=self.cache.runtime_revision()
        stamp=(scope,graph,revision,policy)
        previous=getattr(self,'_render_cache_export',None)
        if not rebuild and previous and previous[0]==stamp:
            exported_revision=previous[1]['revision']
            if known_revision==exported_revision:
                return dict(ready=True,revision=exported_revision,game_id=scope[0],target_lang=scope[1],
                            graph_id=graph,units=[],delta=True,removed=[])
            return previous[1]
        projection=getattr(self,'_render_projection',None)
        changes=(self.cache.render_changes_since(revision=projection[0][2])
                 if not rebuild and projection and projection[0][:2]==stamp[:2] and projection[0][3]==policy else None)
        reading=time.perf_counter()
        rows=self.cache.render_rows(graph_id=graph,**({'ids':changes} if changes is not None else {}))
        story_scope = self.runtime_story.scope(self.config) if self.runtime_story else ()
        if story_scope and story_scope[2]==graph:
            rows = [row for row in rows if not row.get('story_scope') or tuple(row['story_scope'])==story_scope]
        rows_ready=time.perf_counter()
        speakers={(row.get('speaker',''),row.get('character_id','')) for row in rows if row.get('speaker')}
        speakers=sorted(speakers)
        profiles=self.cache.translation_context(scope[0],[dict(who=who,character_id=identity) for who,identity in speakers]) if speakers else []
        names={key:self._display_speaker(key[0],profile,config) for key,profile in zip(speakers,profiles)}
        interface_profiles=self.cache.characters.render_profiles(game_id=scope[0]) if scope[0] else []
        isolated=changes is None and bool(graph and rows)
        compiling=time.perf_counter()
        if isolated:
            compiled=compile_in_worker(scope[0],config,rows,names,interface_profiles)
        else:
            compiled=compile_pack(scope[0],config,rows,names,projection[1:] if changes is not None else None,
                                  changes or (),profiles=interface_profiles)
        by_id,units_by_id,pack_by_id,units,coverage,verified=compiled
        units=self.visible_interfaces.export_alignments((*scope[:2],policy),units)
        name_snapshot=self.cache.characters.snapshot(scope[0]) if scope[0] and config.get('auto_collect_names',True) else None
        ready=(scope==self.cache.scope_token() and (graph_id is not None or graph==self.latest_hook_graph)
               and revision==self.cache.runtime_revision() and policy==self.render_policy())
        if ready:
            self._render_export_revision+=1
        from core.interface_localization import presentation_labels
        value=dict(ready=ready,revision=self._render_export_revision,game_id=scope[0],target_lang=scope[1],graph_id=graph,units=units,
                   coverage=coverage,labels=presentation_labels(config,interface_profiles))
        if ready:
            conflicts=coverage['conflicts']
            journal.emit('translation','presentation.pack_compiled',conflicts=len(conflicts),
                         binding_count=coverage['binding_count'], isolated=isolated,
                         row_count=len(rows), read_ms=round((rows_ready-reading)*1000,2),
                         profile_ms=round((compiling-rows_ready)*1000,2),
                         compile_and_validate_ms=round((time.perf_counter()-compiling)*1000,2))
            if conflicts and graph_id is not None:
                journal.emit('translation','presentation.pack_conflicts',level='DEBUG',conflicts=conflicts)
            self._render_pages=(stamp,self._render_history_index(by_id.values()))
            self._render_projection=(stamp,by_id,units_by_id,pack_by_id)
            self._render_cache_export=(stamp,value)
            self._verified_render=(scope[:2],graph,{tuple(key) for key in verified})
            scope_key=scope[:2]
            saved=self.visible_dialogue.profiles.get(scope_key,{}) if changes is not None else {}
            self.visible_dialogue.profiles={scope_key:{**saved,**dict(zip(speakers,profiles))}}
            self.visible_dialogue.publish_catalog(scope_key,interface_profiles,name_snapshot)
            self.visible_interfaces.publish((*scope_key,policy),by_id,interface_profiles,name_snapshot,units)
        return value

    def has_verified_render(self, row):
        """Reuse a unique, graph-scoped binding when planning future text."""
        from renpylens_semantics.render_pack import binding_key, story_binding
        index=getattr(self,'_verified_render',None)
        current=getattr(self,'visible_watermark',lambda:None)()
        scope=(self.cache.game_id,self.cache.target_lang)
        if (not current or not index or index[:2]!=(scope,current[0][1]) or row.get('screen_text')):
            return False
        role=row.get('entry_type',ENTRY_TYPE_DIALOGUE)
        if role==ENTRY_TYPE_DIALOGUE and row.get('node_id'):
            binding=story_binding('dialogue',{'node_id':row['node_id']},
                {'source':row.get('who',''),'character_id':row.get('character_id','')})
        elif role==ENTRY_TYPE_CHOICE and len((row.get('choice_path') or [()])[-1])==2:
            menu,number=row['choice_path'][-1]
            binding={'menu_id':menu,'choice_index':number}
        else:
            return False
        source=self.resolve_runtime_tokens(row['what'],row['id'],item=row).strip()
        return (role,binding_key(binding),source) in index[2]

    def on_fast_current_received(self, event):
        from core.hook_backlog import _current
        state=self.current_hook_state
        session=state[0] if state else self.latest_hook_state_session
        if (not _current(event) or not session or event['session_id']!=session
                or event['graph_id']!=self.latest_hook_graph):return
        with self._fast_lock:
            key=(event['session_id'],event['graph_id'])
            if (event['state_version']<0 or event['event_seq']<0 or
                    self._fast_seen and self._fast_seen[0]==key and self._fast_seen[1]>=event['state_version']):return
            self._fast_seen=(key,event['state_version'])
            self._fast_current=event
            if self._fast_running or self.closing:return
            self._fast_running=True
        self._fast_jobs.submit(self._run_fast_current)

    def _run_fast_current(self):
        while True:
            with self._fast_lock:
                event=self._fast_current
                if self.closing or event is None:
                    self._fast_running=False
                    return
            try:
                self._render_fast_current(event)
            except Exception as error:
                journal.exception('translation','translation.cached_page_failed',error)
            with self._fast_lock:
                if self._fast_current is event:self._fast_current=None

    def _render_fast_current(self, event):
        """Publish the engine's latest visible page independently of history work."""
        from core.hook_backlog import _current
        from core.page_snapshot import cached_page
        started=time.perf_counter()
        if not _current(event):return
        if event.get('story_scope') and not self.visible_dialogue.story_scope(event):
            return
        pages=self._render_pages
        state=self.current_hook_state
        session=state[0] if state else self.latest_hook_state_session
        if (not session or event['session_id']!=session
                or event['graph_id']!=self.latest_hook_graph):return
        if event.get('render_pack')==1:
            if event.get('pack_target_lang') and event['pack_target_lang']!=self.config['target_lang']:
                return
            if self.visible_dialogue.owns_wire(event):
                self.visible_dialogue.receive(event)
                return
            page=cached_page(self,event,{})
            self.publish_page(page,_provisional=True,is_partial=page['is_partial'],
                diagnostic={'state_version':event['state_version'],'runtime_session':event['session_id'],
                            'state':'pending' if page['is_partial'] else 'complete','origin':'visible_page'})
            return
        stamp,rows=pages or (None,{})
        scope=(self.cache.game_id,self.cache.target_lang)
        if stamp and (stamp[0][:2]!=scope or stamp[1]!=event['graph_id'] or stamp[2]!=self.cache.runtime_revision()):
            stamp,rows=None,{}
        page=cached_page(self,event,rows)
        formatted=time.perf_counter()
        if stamp:
            runtime=self.cache.runtime_view(ids=list(page['data']['entry_versions']))
            if (runtime['game_id'],runtime['target_lang'],runtime['revision'])!=(scope[0],scope[1],stamp[2]):
                stamp=None
                page=cached_page(self,event,{})
            else:
                page['data']['entry_versions']={row['id']:row['version'] for row in runtime['entries']}
        checked=time.perf_counter()
        with self._fast_lock:
            if (self.closing or self._fast_current is not event or (self.cache.game_id,self.cache.target_lang)!=scope
                    or self.latest_hook_graph!=event['graph_id']):return
            if stamp and stamp[2]!=self.cache.runtime_revision():
                page=cached_page(self,event,{})
            # A missing binding can mean the mirror is warming or an index
            # revision changed. Only the ordered cache read decides to translate.
            verified=any(page['visible_translations'].values())
            if verified:
                self.publish_page(page,_provisional=True,is_partial=page['is_partial'])
            journal.emit('translation','translation.cached_page_timing',state_version=event['state_version'],
                verified=verified,partial=page['is_partial'],
                format_ms=round((formatted-started)*1000),runtime_view_ms=round((checked-formatted)*1000),
                publish_ms=round((time.perf_counter()-checked)*1000))

    def start_translation_job(self, target, args, *, purpose, background=False, entry_ids=None):
        submission = self.game_submission.capture()
        job_id = uuid.uuid4().hex
        entries = entry_ids
        if entries is None:
            entries = [row['id'] for row in self.page_items() if row.get('id')] if purpose == 'realtime' else []
            if args and isinstance(args[0], list):
                entries = [row['id'] for row in args[0] if isinstance(row, dict) and row.get('id')]
        metadata = {'game_id':self.cache.game_id, 'purpose':purpose, 'entry_ids':entries,
                    'generation':self.text_generation, 'target_lang':self.config['target_lang']}
        with journal.scope(job_id=job_id, **metadata), journal.activity(lambda stage:self.translation_jobs.progress(job_id, stage)):
            context = copy_context()
        def run():
            try:
                context.run(submission.run, target, *args)
            finally:
                self._resume_after_game_job(submission)

        return self.translation_jobs.submit(run, (), background=background,
                                            job_id=job_id, metadata=metadata)

    def set_game_translation_paused(self, paused):
        with self.branch_prefetch_condition:
            submission = self.game_submission.set_paused(paused)
            if submission and paused:
                self.branch_prefetch_queue.clear()
                self.branch_prefetch_queued_texts.clear()
                self.story_revision += 1
                self.branch_prefetch_condition.notify_all()
        if submission:
            self._queue_submission_refresh(submission)
        return self.game_submission.paused

    def _resume_after_game_job(self, previous):
        current = self.game_submission.current()
        if current.allowed and current.state != previous.state:
            self._queue_submission_refresh(current)

    def _queue_submission_refresh(self, submission):
        with self._followup_lock:
            if (self.closing or submission.state != self.game_submission.state
                    or self._submission_refresh_pending == submission.state):
                return
            self._submission_refresh_pending = submission.state
        self._jobs.submit(self._refresh_game_submission, submission)

    def _refresh_game_submission(self, submission):
        with self._followup_lock:
            if self._submission_refresh_pending != submission.state:
                return
            self._submission_refresh_pending = None
        if not self.closing and submission.state == self.game_submission.state:
            submission.run(self.resume_current_page)
            forecast = self.visible_dialogue.latest_forecast
            if submission.allowed and forecast:
                submission.run(self.visible_dialogue.forecast, forecast)

    def rebuild_translator(self):
        from renpylens_sdk.entities import name_policy_stamp
        self.cache.name_policy=name_policy_stamp(self.config)
        with self.client_lock:
            if self.closing: return
            old = (self.translator, self._realtime_spare, self.prefetch_translator)
            self._realtime_spare = None
            self.prefetch_translator = None
            self.cancel.set()
            self.cancel = threading.Event()
            self.text_generation += 1
            # Translator settings invalidate results, not the game's current
            # page identity or its already observed linear lookahead.
            self.reset_branch_prefetch(discard_results=True, rebuild_translator=True, reset_event_order=False)
            options = RequestOptions(batch_service=self.batch_service, plugin_registry=self.plugin_registry, admission=self.admission, cancel_event=self.cancel)
            self.translator = create_translator(self.config['translation_engine'], deepcopy(self.config), options=options)
        for client in old:
            if client:
                self._jobs.submit(client.close)
        self.resume_current_page()

    def resume_current_page(self):
        """Replace invalidated tasks without observing another game display."""
        visible = self.visible_dialogue
        current_page = visible.current
        if current_page:
            event = current_page[1]
            if not event.get('story_scope') or visible.story_scope(event):
                visible.receive(event)
            return
        with self.state_lock, self.preview_display_lock:
            if self.closing or not self.page_items():
                return
            if not self.game_submission.capture().allowed:
                if self.game_submission.paused:
                    self.render_cached_page()
                return
            task_fields = {'_prepared_scope', '_request_epoch', '_expected_version'}

            def renew(items, histories):
                return self.prepare_items(
                    [{key:value for key,value in row.items() if key not in task_fields} for row in items], histories)

            current = self.current_dialogue_item
            if current:
                self.current_dialogue_item = renew([current], [current['history_snapshot']])[0]
            self.current_choice_items = renew(self.current_choice_items,
                [row['history_snapshot'] for row in self.current_choice_items])
            generation = self.text_generation
            missing = any(not self.cache.get(row['id']) for row in self.page_items())
            if missing:
                data = self.last_displayed_data
                cached = self.page_translation(self.current_dialogue_item) if current else ''
                preview = self.stream_preview_text(current['id'], cached) if current else ''
                choices = [self.choice_translation(row) for row in self.current_choice_items]
                choice_waiting = str(tr('status.choice_translating'))
                self.deliver_display(self.format_display(data.get('who',''), data.get('what',''),
                    (preview or cached or str(tr('status.translating'))) if current else '',
                    data.get('italic',False), choices=data.get('choices',[]),
                    choice_translations=[self.stream_preview_text(row['id'], value) or value or choice_waiting
                                         for row,value in zip(self.current_choice_items,choices)]), is_partial=True)
                self.submit_current_page()
            else:
                self.refresh_current_display_from_cache()
        self.queue_display_followup(generation)

    def submit_current_page(self, data=None):
        if not self.game_submission.capture().allowed:
            return False
        active = self.visible_dialogue.current
        if (active and active[0] == self.visible_dialogue.scope() and
                self.current_hook_state == (active[1]['session_id'],active[1]['state_version'])):
            return True
        if not self._current_job_relevant(self.text_generation):
            return False
        prepared_data=data
        data = self.last_displayed_data if data is None else data
        with self.branch_prefetch_condition:
            self.foreground_translation_count += 1
            self.foreground_translation_pending.set()
        if not self.start_translation_job(self.run_current_translation,
                (data.get('who',''), data.get('what',''), data.get('choices',[]), bool(self.current_choice_items),
                 self.text_generation, data.get('italic',False),
                 (self.current_dialogue_item or {}).get('character_id',''), self.current_page_history(), self.page_items()),
                purpose='realtime'):
            self.release_foreground_job()
            self.set_status('desktop.queue_busy')
            if prepared_data is None:self.render_cached_page(str(tr('desktop.queue_busy')))
            return False
        return True

    def close(self):
        if hasattr(self.admission, 'remove_cooldown_listener'):
            self.admission.remove_cooldown_listener(self._on_rate_limit_cooldown)
        self._diagnostic_stop.set()
        with self.client_lock:
            self.closing=True
            self.cancel.set()
        self.visible_dialogue.cancel_pending_translation()
        self._publication_ready.set()
        self._publication_thread.join(timeout=2)
        self._provider_preview_ready.set()
        self._provider_preview_thread.join(timeout=2)
        self._fast_jobs.shutdown(wait=True,cancel_futures=True)
        self._history_observations.shutdown(wait=True)
        if hasattr(self,'_diagnostic_thread'):self._diagnostic_thread.join(timeout=1)
        with self.client_lock:
            self.closing = True
            self.cancel.set()
            clients = (self.translator, self._realtime_spare, self.prefetch_translator, self.branch_translator)
            self._realtime_spare = None
            self.translator = self.prefetch_translator = self.branch_translator = None
        self.foreground_translation_count = 0
        self.foreground_translation_pending.clear()
        self.text_generation += 1
        self.reset_branch_prefetch(discard_results=True)
        self.branch_worker_stop = True
        with self.branch_prefetch_condition:
            self.branch_prefetch_condition.notify_all()
        with self.preview_lock:
            if self.preview_timer is not None:
                self.preview_timer.cancel()
        for client in clients:
            if client:
                client.close()
        self.translation_jobs.close()
        self.branch_thread.join(timeout=3)
        self.visible_interfaces.close()
        self._name_observations.shutdown(wait=True,cancel_futures=True)

    def get_prefetch_translator(self):
        with self.client_lock:
            if self.closing: raise CancelledError("Translation closed")
            if self.prefetch_translator is None:
                options = RequestOptions(batch_service=self.batch_service, plugin_registry=self.plugin_registry,
                    admission=self.admission, priority="background", purpose="prefetch", cancel_event=self.cancel)
                self.prefetch_translator = create_translator(self.config['translation_engine'], deepcopy(self.config), options=options)
            return self.prefetch_translator

    def commit_batch_results(self, records, items, scope, cache_epoch, *, replace_machine=False, exclude=(), cancel=None):
        payload = [{"id":item['id'], "source":record['source'], "translation":record['translation'],
                    "entry_type":item.get('entry_type', ENTRY_TYPE_DIALOGUE),
                    "speaker":item.get('who',''), "character_id":item.get('character_id',''),
                    "speaker_translation":record.get('speaker_translation',''),
                    "style_spans":record.get("style_spans",[])}
                   for record,item in zip(records,items)
                   if item['id'] not in exclude and record['translation'] and not record.get('truncated')]
        if not payload: return set()
        journal.stage('commit',event='translation.commit_started',count=len(payload))
        saved = self.cache.accept_machine(payload, scope=scope,
            valid=lambda:cache_epoch == self.branch_cache_epoch and not self.closing and not (cancel and cancel.is_set()),
            replace_machine=replace_machine,
            expected_versions={item['id']:item['_expected_version'] for item in items})
        if saved: self.refresh_texts()
        journal.stage('saved',event='translation.saved',count=len(saved),requested=len(payload))
        return saved

    def release_foreground_job(self):
        with self.branch_prefetch_condition:
            self.foreground_translation_count = max(0, self.foreground_translation_count - 1)
            if not self.foreground_translation_count:
                self.foreground_translation_pending.clear()
            self.branch_prefetch_condition.notify_all()
        if self.batch_service and not self.closing:
            self.batch_service.call('priority', {'waiting':self.foreground_translation_pending.is_set()})

    def acquire_foreground_job(self):
        with self.branch_prefetch_condition:
            self.foreground_translation_count += 1
            self.foreground_translation_pending.set()
        if self.batch_service: self.batch_service.call('priority', {'waiting':True})


    def reset_hook_session_state(self):
        self.prefetch_policy.invalidate()
        self.prefetch_wire_settings = None
        self.prefetch_wire_modes = False
        self._renpy_prefetch_ready_session = ''
        self.reset_dialogue_history()
        self.reset_branch_prefetch(discard_results=True)
        self.current_dialogue_item = None
        self.latest_prefetch_items = []
        self.hook_prefetch_control = False
        self.hook_control_session = ''
        self.retranslation_token += 1
        self.retranslation_running = False
        self.hook_session_ready = False
        self.hook_ready_event.clear()
        self.hook_runtime_ready = False
        self.hook_runtime_ready_event.clear()

        self.publish('game_connection', {'connected': False})

    def reset_runtime_text(self):
        self.reset_dialogue_history()
        self.runtime_token_values.clear()
        self.runtime_display_texts.clear()
        self.runtime_text_affixes.clear()

    def reset_dialogue_history(self):
        self.dialogue_history.clear()
        self.current_history_snapshot = ()
        self.current_choice_items = []
        self.predicted_items.clear()
        with self.inflight_lock:
            self._script_dialogue_owners.clear()

    def current_page_history(self):
        count = max(8, self.config.get('history_count', 8))
        return self.current_history_snapshot[-count:] if count else ()

    def history_snapshot(self, *, include_current=False):
        return self.dialogue_history.snapshot(max(8, self.config.get('history_count', 8)),
                                             include_current=include_current)

    def history_entries(self, snapshot, *, profiles=None, translations=None):
        count = self.config.get('history_count', 8)
        if not count: return ()
        snapshot = snapshot[-count:]
        if profiles is None:
            profiles = self.cache.translation_context(self.cache.game_id, list(snapshot))
        if translations is None:
            translations=self.cache.get_many(ids=[item['id'] for item in snapshot if item.get('id')])
        entries = []
        for item, character in zip(snapshot, profiles):
            def resolve(value):
                for token, replacement in item.get('token_values', {}).items():
                    value = value.replace(token, str(replacement))
                return value
            translation = translations.get(item.get('id'),'')
            entries.append(TranslationHistoryEntry(resolve(item.get('what') or item['source']),
                resolve(translation or ''), character))
        return tuple(entries)

    def prepare_items(self, items, histories=None):
        if not items:
            return []
        histories = histories if histories is not None else self.story_histories(items)
        prepared = []
        records = []
        pending = []
        scope = self.cache.scope_token()
        window = max(8, self.config.get('history_count', 8))
        known = list(self.predicted_items.values())
        if any(rpgmaker_dialogue_site(row) for row in items if isinstance(row, dict)):
            observed = self.dialogue_history.observed_ids()
        else:
            observed = ()
        for original, history in zip(items, histories):
            item = self.story_item(original)
            if item.get('entry_type') == 'interface':
                prepared_interface = interface_record(self.cache,item['what'],item.get('token_values'))
                item.update(id=prepared_interface['id'],what=prepared_interface['source'],token_values=prepared_interface['token_values'])
                item['history_snapshot'] = ()
                if self.cache.get_entry(item['id']) is None:
                    self.cache.observe_sources([{**item,'source':item['what']}],scope=scope)
                item.update(_prepared_scope=scope, _request_epoch=self.branch_cache_epoch,
                            _expected_version=self.cache.entry_version(item['id']))
                prepared.append(item)
                continue
            prefix = [history_row(row) for row in history]
            parent = self.dialogue_history.epoch
            for index, row in enumerate(prefix):
                if not row.get('id'):
                    # A sliding window omits part of a preceding prediction's
                    # own prefix. Link to its prepared occurrence rather than
                    # deriving a different ID from that shortened prefix.
                    matches = [prior for prior in prepared if same_position(prior, row)
                               and canonical_line(prior) == canonical_line(row)]
                    if not matches:
                        # Branch prefixes also include the common linear buffer
                        # and an option prepared in an earlier call. Their known
                        # parent identifies the same occurrence across windows.
                        matches = [prior for prior in known if prior.get('parent_id') == parent
                            and same_position(prior, row) and canonical_line(prior) == canonical_line(row)
                            and [context_line(value) for value in prior.get('history_snapshot', ())[-index:]] ==
                                [context_line(value) for value in prefix[:index]]]
                    row['id'] = matches[0]['id'] if len(matches) == 1 else prediction_id(parent, row, prefix[:index])
                parent = row['id']
            if not item.get('_actual'):
                path = item.get('choice_path')
                if (item.get('entry_type') == ENTRY_TYPE_CHOICE and path
                        and path[-1][0].startswith('rpgmaker-menu/site/')):
                    prompt = item.get('_choice_prompt')
                    item['id'] = prediction_id('rpgmaker-menu', item, (prompt,) if prompt else ())
                else:
                    identity = self.dialogue_history.continuation_id(parent, item)
                    if identity:
                        recorded = self.cache.get_entry(identity)
                        if recorded and not context_matches(recorded['context'][-window:], prefix[-window:]):
                            identity = None
                    site = rpgmaker_dialogue_site(item)
                    if site and not identity:
                        identity = next((row['id'] for row in known
                                         if not row.get('_actual') and row['id'] not in observed
                                         and rpgmaker_dialogue_site(row) == site
                                         and canonical_line(row) == canonical_line(item)), None)
                    item['id'] = identity or prediction_id(parent, item, prefix)
            item['parent_id'] = parent
            item['history_snapshot'] = tuple(prefix)
            if not item.get('_layout_choice') and (item.get('_prepared_scope') != scope
                    or item.get('_request_epoch') != self.branch_cache_epoch or item.get('id') != original.get('id')):
                records.append(cache_item(item, prefix, self.config, complete=self.dialogue_history.complete))
                pending.append(item)
                item['_prepared_scope'] = scope
                item['_request_epoch'] = self.branch_cache_epoch
            prepared.append(item)
        if records:
            self.cache.observe_sources(records, scope=scope)
            for item in pending:
                item['_expected_version'] = self.cache.entry_version(item['id'])
        for item in prepared:
            stored = deepcopy(item)
            if (rpgmaker_dialogue_site(item)
                    and self.predicted_items.get(item['id'], {}).get('_actual')):
                stored['_actual'] = True
            self.predicted_items[item['id']] = stored
        if len(self.predicted_items) > 1024:
            for identity in list(self.predicted_items)[:-1024]:self.predicted_items.pop(identity)
        return prepared

    def prepared_prefetch_items(self):
        """Keep one prepared snapshot while incoming predictions replace the list."""
        original = self.latest_prefetch_items
        state = self.prefetch_hook_state
        scope = self.cache.scope_token()
        epoch = self.branch_cache_epoch
        prepared = self.prepare_items(original)
        if self.latest_prefetch_items is original and state==self.prefetch_hook_state and epoch==self.branch_cache_epoch:
            self.latest_prefetch_items = prepared
            self._ready_prefetch=(scope,state,epoch,prepared)
        return prepared

    def page_items(self):
        return ([deepcopy(self.current_dialogue_item)] if self.current_dialogue_item else []) + [
            deepcopy(row) for row in self.current_choice_items if not row.get('_layout_choice')]

    def choice_translation(self, row, default=''):
        return row['what'] if row.get('_layout_choice') else self.page_translation(row) or default

    def visible_translations(self):
        """Completed values and pending identities, resolved for native display."""
        values = {}
        with self.state_lock:
            for item in self.page_items():
                identity, source = item['id'], item['what']
                translation = self.cache.get(identity) or ''
                value = self.resolve_runtime_tokens(translation,identity,item=item)
                original = self.resolve_runtime_tokens(source,identity,item=item)
                for alias in (source, original, item.get('display_text','')):
                    if alias: values[alias.strip()] = value
                # Generic engine capture may expose an entire foreground page.
                # Reuse its aligned lines, including pending ones, for controls.
                lines, translated = original.splitlines(), value.splitlines()
                if item.get('screen_text') and (not value or len(lines)==len(translated)):
                    for index,line in enumerate(lines):
                        if line.strip(): values[line.strip()] = translated[index] if value else ''
        return values

    def bound_translations(self):
        """Current story values with the producer's actual node/menu identity."""
        with self.state_lock:
            state = self.current_hook_state
            units = []
            current = self.current_dialogue_item
            if current and current.get('node_id'):
                identity = current['id']
                units.append(dict(role='dialogue', binding={'node_id':current['node_id']},
                    source=self.resolve_runtime_tokens(current['what'], identity, item=current),
                    translation=self.resolve_runtime_tokens(self.cache.get(identity) or '', identity, item=current)))
            for row in self.current_choice_items:
                path = row.get('choice_path') or []
                menu = row.get('menu_id') or (path[-1][0] if path else '')
                index = row.get('choice_index')
                if menu and type(index) is int:
                    units.append(dict(role='choice', binding={'menu_id':menu,'choice_index':index},
                        source=self.resolve_runtime_tokens(row['what'], row['id'], item=row),
                        translation=self.resolve_runtime_tokens(self.choice_translation(row), row['id'], item=row)))
            return dict(session_id=str(state[0]) if state else '', graph_id=self.latest_hook_graph,
                        state_version=int(state[1]) if state else -1, units=units)

    def prepared_translations(self):
        """Freeze the current linear route with completed occurrence values.

        Empty values stay in the sequence: skipping a pending occurrence would
        let a later visit of the same script node consume the wrong context.
        """
        from core.interface_localization import translated_speaker
        route=self._ready_prefetch
        if self._packed_runtime() and not (route and route[3]):
            return {'state_version':-1, 'units':[]}
        scope=self.cache.scope_token()
        with self.state_lock:
            state = self.current_hook_state
            epoch = self.branch_cache_epoch
            current = self.current_dialogue_item
            if not current or not state or current.get('entry_type') != ENTRY_TYPE_DIALOGUE:
                return {'state_version':-1, 'units':[]}
            items = [deepcopy(current)]
            if route and route[:3]==(scope,state,epoch):
                items.extend(route[3])
            if len(items)==1 and self._packed_runtime():
                return {'state_version':-1, 'units':[]}
        units = []
        profiles=self.cache.translation_context(scope[0],items)
        for item, profile in zip(items,profiles):
            if (item.get('entry_type', ENTRY_TYPE_DIALOGUE) != ENTRY_TYPE_DIALOGUE
                    or not (item.get('node_id') or item.get('location'))):
                break
            identity = item['id']
            cached = self.cache.get_entry(identity)
            if cached and not matches_translation_policy(cached, self.cache.name_policy):
                cached = None
            value = (cached or {}).get('translation','')
            speaker = (cached or {}).get('speaker_translation','') if value else ''
            row = dict(node_id=item.get('node_id',''),
                source=self.resolve_runtime_tokens(item['what'], identity,item=item).strip(),
                translation=self.resolve_runtime_tokens(value, identity,item=item))
            if item.get('location'):
                row['location'] = deepcopy(item['location'])
            who = item.get('who','')
            if speaker or who:
                character_id = item.get('character_id','')
                row['speaker'] = dict(source=who,character_id=character_id,
                                      translation=translated_speaker(speaker,who,character_id) or self._display_speaker(who,profile))
            units.append(row)
        if self.current_hook_state!=state or self.cache.scope_token()!=scope or self.branch_cache_epoch!=epoch:
            return {'state_version':-1, 'units':[]}
        return {'state_version':int(state[1]), 'units':units}

    def render_cached_page(self, default='', *, generation=None):
        with self.state_lock,self.preview_display_lock:
            if not self._current_job_relevant(self.text_generation if generation is None else generation):return
            data=self.last_displayed_data
            current=self.current_dialogue_item
            if self.game_submission.paused:
                cached = self.page_translation(current) if current else ''
                value = (self.stream_preview_text(current['id'], cached) or cached or data.get('what','')) if current else ''
                choices = [self.choice_translation(row) for row in self.current_choice_items]
                choice_values = [self.stream_preview_text(row['id'], ready) or ready or row['what']
                                 for row,ready in zip(self.current_choice_items,choices)]
                self.deliver_display(self.format_display(data.get('who',''),data.get('what',''),value,
                    data.get('italic',False),choices=data.get('choices',[]),choice_translations=choice_values),
                    is_partial=bool((current and not cached) or any(not value for value in choices)))
                return
            value=(self.page_translation(current) or default) if current else ''
            choices=[self.choice_translation(row,default) for row in self.current_choice_items]
            self.translation_ready.emit(self.format_display(data.get('who',''),data.get('what',''),value,
                data.get('italic',False),choices=data.get('choices',[]),choice_translations=choices))

    def translate_interfaces(self, game_id, sources, *, token_values=None, resolve=True, entries=None):
        submission = self.game_submission.capture()
        with self.state_lock:
            if game_id != self.cache.game_id or self.closing:
                return {}
            game = dict(cache_id=game_id, exe_path=self.session.executable or '', title=self.game_title)
            config = deepcopy(self.config)
            scope = self.cache.scope_token()
            session = (self.session.session_id, self.session.graph_id)

        def valid():
            # A story route reset does not invalidate a renderer's interface text.
            return (not self.closing and config['target_lang'] == self.config['target_lang']
                    and scope == self.cache.scope_token()
                    and session == (self.session.session_id, self.session.graph_id))

        inputs=entries if entries is not None else [dict(id=source,source=source,
            token_values=(token_values or {}).get(source,{})) for source in sources]
        cached_only = not submission.allowed
        shared = submission.run(self.visible_interfaces.translate_lines, game, config, inputs, valid,
                                resolve=resolve, cached_only=cached_only)
        if shared is not None:
            return shared
        return submission.run(self.interface_translations.translate, game, config, sources, valid,
            self.batch_service, token_values=token_values, resolve=resolve, entries=entries, cached_only=cached_only)

    def translate_interfaces_typed(self, game_id, entries, *, cached_only=False, visible=False):
        from renpylens_sdk.contracts import call_progress
        submission = self.game_submission.capture()
        cached_only = cached_only or not submission.allowed
        progress=call_progress.get()
        session = (self.session.session_id, self.session.graph_id)
        scope = self.cache.scope_token()
        cancellation = self.cancel
        if game_id != self.cache.game_id or self.closing:
            return {}
        game = dict(cache_id=game_id, exe_path=self.session.executable or '', title=self.game_title)
        config = deepcopy(self.config)
        if self.cache.target_lang != config['target_lang']:
            return {}
        def valid():
            # Menu labels belong to the text scope, independently of the
            # current story route and its prefetch invalidations.
            return (not self.closing and not cancellation.is_set() and scope == self.cache.scope_token() and
                config['target_lang'] == self.config['target_lang'] and
                session == (self.session.session_id, self.session.graph_id))
        def foreground_pages():
            current = self.current_dialogue_item
            if not self.screen_text_active or not current or not current.get('screen_text'):
                return ()
            page = dict(source=current['what'],token_values=deepcopy(current.get('token_values',{})))
            if current is self.current_dialogue_item and self.screen_text_active:
                return (page,)
            return ()
        def ready(values):
            if progress and valid():
                progress({'ready':values})
        def ready_formatted(values, spans):
            if progress and valid():
                progress({'ready':values,'style_spans':spans})
        values=submission.run(self.visible_interfaces.translate,game,config,entries,valid,cached_only=cached_only,
                                                foreground_pages=foreground_pages(),
                                                on_format=ready_formatted if progress else None)
        if visible or values is not None:
            return values if values is not None else {}
        return submission.run(self.interface_translations.translate_typed, game, config, entries, valid, self.batch_service,
            cached_only=cached_only, foreground_pages=foreground_pages,on_ready=ready if progress and not cached_only else None)

    def story_histories(self, items, history_snapshot=None):
        return self.prefetch_policy.histories(items=deepcopy(items),
            history=list(self.current_page_history() if history_snapshot is None else history_snapshot),
            current=[deepcopy(self.current_dialogue_item)] if self.current_dialogue_item else [],
            linear=deepcopy(self.latest_prefetch_items), branches=deepcopy(self.latest_branch_prefetch),
            selected=self.branch_prefetch_selected, count=max(8, self.config.get('history_count', 8)))

    def story_item(self, row):
        row = row if isinstance(row, dict) else {'what':row}
        raw = str(row.get('source') or row.get('what') or row.get('display_text') or '')
        layout = bool(row.get('_layout_choice') and raw and not raw.strip())
        text = raw if layout else raw.strip()
        return {**row, 'what':text, 'who':self.normalize_speaker(row.get('who', '')),
                '_layout_choice':layout,
                'character_id':str(row.get('character_id') or ''),
                'display_text':row.get('display_text') or text,
                'token_values':deepcopy(row.get('token_values') or {})}


    def mark_hook_runtime_ready(self, *, restored=True):
        if restored:
            self._renpy_prefetch_ready_session = self.hook_control_session
        self.hook_runtime_ready = True
        self.hook_runtime_ready_event.set()


    def reset_branch_prefetch(self, discard_results: bool = False,
                               rebuild_translator: bool = False, reset_event_order: bool = True):
        with self.branch_prefetch_condition:
            self.story_revision += 1
            self.branch_prefetch_queue.clear()
            self.branch_prefetch_queued_texts.clear()
            self.branch_prefetch_session = ""
            self.branch_prefetch_graph = ""
            self.branch_prefetch_menu = ""
            self.branch_prefetch_version = -1
            self.branch_prefetch_selected = None
            self.latest_branch_prefetch = {}
            self._pending_branch_prediction = None
            self.latest_prefetch_menu_id = ""
            self.branch_selection_tombstones.clear()
            if reset_event_order:
                self.current_hook_state = None
                self.prefetch_hook_state = None
                self.screen_prefetch_hook_state = None
                self.pending_font_update = None
                self.latest_hook_state_session = ""
                self.latest_hook_graph = ""
                self.latest_hook_state_version = -1
                self.latest_hook_event_seq = -1
                self.hook_event_order.reset()
            self.latest_hook_node_id = ""
            self.latest_hook_edge_id = ""
            self.latest_hook_block_id = ""
            self.branch_prefetch_epoch += 1
            if discard_results:
                self.branch_cache_epoch += 1
                self.retranslation_token += 1
                self.retranslation_running = False
                with self.preview_lock:
                    self.translation_previews.clear()
            if rebuild_translator:
                self.branch_translator_generation += 1
            self.branch_prefetch_condition.notify_all()


    def branch_job_relevant(self, job: dict) -> bool:
        return self.prefetch_policy.available and self.prefetch_policy.try_call('job.relevant',
            dict(job=job, state=self.prefetch_branch_state()))

    def get_branch_translator(self):
        with self.client_lock:
            if self.closing: raise CancelledError("Translation closed")
            generation = self.branch_translator_generation
            translator = self.branch_translator
            if translator is not None and self.branch_client_generation == generation:
                return translator
            if translator is not None:
                try:
                    translator.close()
                except Exception:
                    pass
            branch_config = dict(self.config)
            options = RequestOptions(batch_service=self.batch_service, plugin_registry=self.plugin_registry, admission=self.admission,
                                     priority="background", purpose="branch_prefetch", cancel_event=self.cancel)
            translator = create_translator(branch_config["translation_engine"], branch_config, options=options)
            self.branch_client_generation = generation
            self.branch_translator = translator
            return translator


    def prefetch_branch_state(self):
        return dict(session_id=self.branch_prefetch_session, graph_id=self.branch_prefetch_graph,
            menu_id=self.branch_prefetch_menu, version=self.branch_prefetch_version,
            selected=self.branch_prefetch_selected, epoch=self.branch_prefetch_epoch,
            snapshot=deepcopy(self.latest_branch_prefetch), queue=deepcopy(self.branch_prefetch_queue),
            tombstones=[dict(key=list(key), selection=list(value)) for key, value in self.branch_selection_tombstones.items()],
            latest_session=self.latest_hook_state_session, latest_graph=self.latest_hook_graph,
            latest_version=self.latest_hook_state_version)

    def apply_branch_event(self, operation, message, *, valid=lambda:True):
        if not self.prefetch_policy.available:
            return None
        submission = self.game_submission.capture()
        for _ in range(3):
            if not valid():return None
            revision = self.story_revision
            state = self.prefetch_branch_state()
            result = self.prefetch_policy.try_call('branch.event',
                dict(operation=operation, state=state, message=deepcopy(message)))
            if result is None:
                return None
            with self.branch_prefetch_condition:
                if not valid():return None
                if revision != self.story_revision:
                    continue
                if not result['accepted']:
                    return None
                state = result['state']
                self.branch_prefetch_session = state['session_id']
                self.branch_prefetch_graph = state['graph_id']
                self.branch_prefetch_menu = state['menu_id']
                self.branch_prefetch_version = state['version']
                self.branch_prefetch_selected = state['selected']
                self.branch_prefetch_epoch = state['epoch']
                self.latest_branch_prefetch = state['snapshot']
                self.branch_prefetch_queue = state['queue'] if submission.allowed else self.branch_prefetch_queue
                self.branch_prefetch_queued_texts = {key for job in self.branch_prefetch_queue for key in job.get('keys', [])}
                self.branch_selection_tombstones = {tuple(row['key']):tuple(row['selection']) for row in state['tombstones']}
                self.story_revision += 1
                self.branch_prefetch_condition.notify_all()
            self.prefetch_policy.refresh_leases(self.prefetch_branch_state())
            return result
        raise CancelledError('Branch state changed while planning')

    def on_branch_prefetch_received(self, message: dict, *, already_observed=False):
        if not self.accept_prefetch_packet(message):
            return
        if not already_observed and not self.observe_hook_state(message):
            return
        received = message

        def valid():
            return not self.closing and (not already_observed or self._pending_branch_prediction is received)

        if not valid():
            return
        message = deepcopy(message)
        for branch in message.get('branches', []) or []:
            if isinstance(branch, dict):
                for row in branch.get('items', []) or []:
                    if isinstance(row, dict):
                        row['who'] = self.normalize_speaker(row.get('who', ''))
        if not self.apply_branch_event('prediction', message, valid=valid):
            return
        scope=self.cache.scope_token()
        for branch in self.latest_branch_prefetch.get('branches', []):
            self.observe_names(branch['items'],scope,current=False)
        state = (message['session_id'], int(message['state_version']))
        if valid() and (self.prefetch_hook_state != state or self.current_hook_state == state):
            self.queue_display_followup(self.text_generation)

    def on_menu_selected(self, message: dict):
        if not self.observe_hook_state(message):
            return
        session_id = str(message.get('session_id') or '')
        menu_id = str(message.get('node_id') or message.get('menu_id') or '')
        try:
            choice_index = int(message.get('choice_index'))
            version = int(message.get('state_version', -1))
        except (TypeError, ValueError):
            return
        if not session_id or not menu_id or version < 0:
            return
        result = self.apply_branch_event('selection', message)
        if self.prefetch_policy.available and result is None:
            return
        choice = result['choice'] if result else str((message.get('choice_segment') or {}).get('source') or message.get('choice') or '').strip()
        with self.state_lock:
            choice_segment = message.get('choice_segment') or {}
            if choice and not self.screen_text_active:
                selected = {'what': choice, 'who': '', 'character_id': '', 'entry_type': ENTRY_TYPE_CHOICE,
                            'node_id': menu_id + '/choice/' + str(choice_index),
                            'choice_path': [[menu_id, choice_index]],
                            'display_text': choice_segment.get('display_text') or choice,
                            'token_values': dict(choice_segment.get('token_values') or {})}
                candidates = [row for row in self.current_choice_items
                              if row.get('choice_path') == selected['choice_path']
                              and canonical_line(row) == canonical_line(selected)]
                if len(candidates) == 1:
                    selected['id'] = candidates[0]['id']
                prefix = self.history_snapshot(include_current=True)
                selected['id'] = self.dialogue_history.observe(selected,
                    position=message.get('history_position'),
                    event_id=('choice', session_id, menu_id, version, choice_index))
                record=cache_item(selected, prefix, self.config,complete=self.dialogue_history.complete)
                self._history_observations.submit(self.cache.observe_sources,[record],scope=self.cache.scope_token())
        self.queue_display_followup(self.text_generation)

    def observe_hook_state(self, message: dict):
        """Track Ren'Py message order so late branch packets cannot revive an old route."""
        tracker = self.hook_event_order
        if not tracker.accept(message):
            if message.get('type')=='current':
                journal.emit('game','hook.current_rejected',level='WARNING',
                    runtime_session=message.get('session_id'),graph_id=message.get('graph_id'),
                    expected_runtime_session=tracker.session_id,expected_graph_id=tracker.graph_id,
                    state_version=message.get('state_version'),event_seq=message.get('event_seq'),
                    latest_state_version=tracker.state_version,latest_event_seq=tracker.event_seq,
                    menu_active=bool(message.get('menu_active')))
            return False
        session_id = str(message.get("session_id") or "")
        if not session_id:
            return True
        try:
            version = int(message.get("state_version", -1))
        except (TypeError, ValueError):
            return True
        if version < 0:
            return True
        graph_id = str(message.get("graph_id") or "")
        try:
            event_seq = int(message.get("event_seq", -1))
        except (TypeError, ValueError):
            event_seq = -1
        with self.branch_prefetch_condition:
            latest_graph = self.latest_hook_graph
            latest_event_seq = self.latest_hook_event_seq
            if self.latest_hook_state_session and session_id != self.latest_hook_state_session:
                return False
            if latest_graph and graph_id and graph_id != latest_graph:
                return False
            # EventOrderTracker has already checked v3 sequence ordering.
            # Keep this legacy field for existing UI state and v1/v2 events.
            self.latest_hook_state_session = session_id
            if graph_id:
                self.latest_hook_graph = graph_id
            self.latest_hook_state_version = max(self.latest_hook_state_version, version)
            if event_seq >= 0:
                self.latest_hook_event_seq = max(latest_event_seq, event_seq)
        return True


    def branch_identity_key(self, graph_id: str, session_id: str, node_id: str):
        """Return the canonical in-memory key for one menu visit."""
        graph = str(graph_id or self.latest_hook_graph or
                    self.branch_prefetch_graph)
        return graph, str(session_id or ""), str(node_id or "")


    def branch_prefetch_worker(self):
        while True:
            with self.branch_prefetch_condition:
                while not self.branch_prefetch_queue and not self.branch_worker_stop:
                    self.branch_prefetch_condition.wait()
                if self.branch_worker_stop:
                    return
                job = self.branch_prefetch_queue.pop(0)
                submission = self.game_submission.capture()
                for key in job.get("keys", []):
                    self.branch_prefetch_queued_texts.discard(key)
            if not submission.allowed or not self.branch_job_relevant(job):
                continue
            with journal.scope(job_id=job.setdefault('job_id',uuid.uuid4().hex), purpose='branch_prefetch',
                               game_id=self.cache.game_id, target_lang=self.config['target_lang']):
                owner, claimed = '', []
                try:
                    prepared = self.prepare_items(job.get('items', []), job.get('history_snapshots'))
                    revision = self.prefetch_state_revision()
                    with self.inflight_lock:
                        ledger = self.inflight_revision
                        inflight = list(self.inflight_texts)
                    cached = [row['id'] for row in prepared
                              if self.cache.get(row['id']) is not None or self.has_verified_render(row)]
                    linear = job.get('linear', [])
                    cached_linear = [row['id'] if isinstance(row, dict) else row for row in linear
                                     if self.cache.get(row['id'] if isinstance(row, dict) else row) is not None]
                    plan = self.prefetch_policy.call('job.plan', dict(job=job, items=prepared, cached=cached,
                        cached_linear=cached_linear, inflight=inflight, relevant=self.branch_job_relevant(job),
                        foreground_pending=self.foreground_translation_pending.is_set(), now=time.monotonic()))
                    if plan['action'] == 'skip':
                        continue
                    if plan['action'] == 'wait':
                        with self.branch_prefetch_condition:
                            if submission.allowed:
                                self.branch_prefetch_queue.insert(0, job)
                                self.branch_prefetch_condition.wait(timeout=plan['wait_seconds'])
                        continue
                    claimed_indices = plan['indices']
                    claimed_items = [prepared[index] for index in claimed_indices]
                    claimed = [row['id'] for row in claimed_items]
                    owner = plan['owner']
                    with self.inflight_lock:
                        changed = ledger != self.inflight_revision or revision != self.prefetch_state_revision()
                        if not changed:
                            self.mark_inflight(claimed, owner=owner, gen=job['state_version'])
                    if changed:
                        with self.branch_prefetch_condition:
                            if submission.allowed:
                                self.branch_prefetch_queue.insert(0, job)
                        continue
                    write_scope = self.cache.scope_token()
                    cancellation = StoryRequestCancellation(self,job.get('cache_epoch',self.branch_cache_epoch),
                        self.prefetch_branch_revision(claimed_items),advanced=True)
                    t_started = time.perf_counter()
                    translator = self.get_branch_translator()
                    target_lang = self.config["target_lang"]
                    t_api_start = time.perf_counter()
                    versions = {row['id']:row['_expected_version'] for row in claimed_items}
                    saved = set()

                    def save_result(indices, result):
                        rows = [{**claimed_items[index], '_expected_version':versions[claimed_items[index]['id']]}
                                for index in indices]
                        guard = self.guard_batch_translation_results([row['what'] for row in rows],
                                                                     result.translations, "BranchPrefetchGuard")
                        records = guard['accepted_results']
                        for index,record in enumerate(records):
                            record['style_spans'] = result.style_spans.get(index, [])
                            record['speaker_translation'] = result.speaker_translations.get(index, '')
                        accepted = self.commit_batch_results(records, rows, write_scope, job.get('cache_epoch'),
                                                             replace_machine=True, cancel=cancellation)
                        if accepted:
                            saved.update(accepted)
                            versions.update((identity, self.cache.entry_version(identity)) for identity in accepted)
                            self.queue_stream_preview(immediate=True)
                            self.queue_display_followup(self.text_generation)
                        for row,record in zip(rows, records):
                            if row['id'] in accepted:
                                _console_print(f"[Prefetch] ✅ {record['source'][:30]} -> {record['translation'][:30]} "
                                               f"(branch choice={job['choice_index']})")

                    outcome = submission.run(stream_batch, self, translator,
                        [row['what'] for row in claimed_items],
                        entry_ids=claimed,
                        token_values=[deepcopy(row.get('token_values',{})) for row in claimed_items],
                        typographies=[deepcopy(row.get('typography',{})) for row in claimed_items]
                            if self.config.get('font_adaptation',{}).get('enabled') else None,
                        expected_versions=versions, on_result=save_result,
                        expected_epoch=job.get("cache_epoch"),
                        cancel=cancellation,
                        source_lang=self.config["source_lang"],
                        target_lang=target_lang,
                        game_title=self.game_title,
                        characters=self.cache.translation_context(self.cache.game_id, claimed_items),
                        history_snapshot=job.get('history_snapshot', ()),
                        history_snapshots=([job['history_snapshots'][index] for index in claimed_indices]
                                           if job.get('history_snapshots') is not None
                                           else [row['history_snapshot'] for row in claimed_items]),
                        choice_paths=[item.get('choice_path', []) for item in claimed_items], story_items=claimed_items,
                    )
                    t_api_end = time.perf_counter()
                    if submission_paused(outcome.error):
                        continue
                    if outcome.error is not None:
                        raise outcome.error
                    result='completed' if len(saved)==len(claimed) else 'partial' if saved else 'failed'
                    journal.stage(result,event={'completed':'translation.task_completed','partial':'translation.task_partial','failed':'translation.task_failed'}[result],
                                  count=len(saved),requested=len(claimed),duration_ms=round((time.perf_counter()-t_started)*1000))
                except CancelledError:
                    journal.stage('cancelled',event='translation.task_cancelled',reason='branch_changed')
                except RateLimitError as error:
                    journal.exception("translation","translation.branchprefetch.failed",error,snapshot=self.diagnostics_snapshot())
                    journal.stage("failed",event="translation.task_failed",reason="rate_limit")
                    self.status_signal.emit(tr("status.prefetch_paused", detail=error))
                except KeyExpiredError as error:
                    journal.exception("translation","translation.branchprefetch.failed",error,snapshot=self.diagnostics_snapshot())
                    journal.stage("failed",event="translation.task_failed",reason="key_expired")
                    self.key_expired_signal.emit()
                except Exception as error:
                    if submission_paused(error):
                        continue
                    journal.exception('translation', 'translation.branchprefetch.failed', error, snapshot=self.diagnostics_snapshot())
                    journal.stage('failed',event='translation.task_failed')
                    self.status_signal.emit(tr(
                        "status.prefetch_failed", detail=describe_translation_error(error)
                    ))
                finally:
                    with self.inflight_lock:
                        self.clear_inflight(claimed, owner=owner)
                    self.queue_stream_preview(immediate=True)
                    self._resume_after_game_job(submission)

    def is_source_covered(self, source: str) -> bool:
        return self.cache.has_translation_or_manual(source)


    def guard_translation_result(self, source_text: str, raw_translation: str) -> dict:
        quality = validate_translation(source_text, raw_translation)
        return {"source": source_text, "translation": quality.text if quality.valid else "",
                "truncated": not quality.valid, "reason": quality.reason,
                "source_length": quality.source_length, "translation_length": quality.translation_length}


    def guard_batch_translation_results(
        self,
        source_texts: list[str],
        raw_results: list[str],
        log_prefix: str,
    ) -> dict:
        source_texts = [str(text or "") for text in (source_texts or [])]
        raw_results = list(raw_results or [])

        accepted_results = []
        result_map: dict[str, str] = {}
        truncation_index = None
        deferred_sources: list[str] = []

        for index, source_text in enumerate(source_texts):
            raw = raw_results[index] if index < len(raw_results) else ""
            record = self.guard_translation_result(source_text, raw)
            accepted_results.append(record)
            result_map[record["source"]] = record["translation"]
            if record["truncated"]:
                journal.emit("translation", "translation.quality_rejected", level="WARNING",
                             reason=record["reason"], count=len(source_texts), index=index)
                if truncation_index is None:
                    truncation_index = index
                deferred_sources.append(source_text)

        return {
            "accepted_results": accepted_results,
            "accepted_count": len(accepted_results),
            "result_map": result_map,
            "truncation_index": truncation_index,
            "deferred_sources": deferred_sources,
        }


    def get_cached_or_batch_translation(
        self,
        text: str,
        batch_result_map: dict[str, str] | None,
        default: str = "",
    ) -> str:
        if not text:
            return default
        cached = self.cache.get(text)
        if cached is not None:
            return cached
        if batch_result_map and text in batch_result_map:
            return batch_result_map[text]
        return default


    def configure_flash_prefetch(self):
        if self.session_controls:
            return self.session_controls.configure_prefetch()
        from engine_adapters import engine_adapter
        target = self.session.target
        factory = self.engine_adapter(target.engine).prefetch_provider if target else None
        self.session.server.protocol.flash_prefetch_provider = (
            factory(target, lambda: self.config.get('prefetch_count', 10), policy=self.prefetch_policy) if factory else None)


    def prefetch_session_settings(self):
        target = self.session.target
        return target.engine if target else '', self.config.get('prefetch_count', 10)

    def sync_prefetch_settings(self, provider_changed=False):
        if provider_changed:
            self.prefetch_policy.invalidate()
        limits = self.prefetch_policy.sizes(self.config.get("prefetch_count", 10))
        count = limits['batch']
        bridge = None if self.session_controls else self.session.bridge
        if self.session_controls: self.session_controls.sync_prefetch()
        from engine_adapters import engine_adapter
        if bridge is not None and self.engine_adapter(self.session.target.engine).bridge_prefetch:
            bridge.prefetch_count = count
        target,host_session = self.session.target,self.session.session_id
        renpy = target is not None and target.engine == 'renpy'
        with self.state_lock:
            wire_session = self.hook_control_session if renpy else host_session
            send = self.hook_prefetch_control and (not renpy or (
                self.hook_session_ready and bool(wire_session) and wire_session == self._renpy_prefetch_ready_session
            ))
            mode = self.prefetch_policy.mode
            settings = (wire_session, mode, count, limits['lookahead'])
            if provider_changed or settings != self.prefetch_wire_settings:
                if not provider_changed:
                    self.prefetch_policy.invalidate()
                self.latest_prefetch_items = []
                self.reset_branch_prefetch(reset_event_order=False)
                self.prefetch_wire_generation += 1
                self.prefetch_wire_settings = settings
            flags = dict(prefetch_mode=mode, prefetch_generation=self.prefetch_wire_generation) if self.prefetch_wire_modes else {}
        if send:
            self.send_hook_control_command("set_prefetch_count", {
                "count": count,
                "lookahead_limit": limits['lookahead'],
                "session_id": wire_session,
                **flags,
            })

    def accept_prefetch_packet(self, message):
        if not self.prefetch_wire_modes:
            return True
        settings = self.prefetch_wire_settings
        if settings and settings[1] != self.prefetch_policy.mode:
            self.sync_prefetch_settings(provider_changed=True)
            return False
        return (message.get('prefetch_generation') == self.prefetch_wire_generation
                and self.prefetch_policy.available)


    def send_hook_control_command(self, command: str, payload: dict | None = None) -> tuple[bool, str | None]:
        if self.session_controls is not None:
            return tuple(self.session_controls.send_control(command,payload or {}))
        from core.hook_transport import send_control
        return tuple(send_control(self.session.server.port,command,payload or {}))


    def on_text_event_received(self, event: dict):
        """Handle text with protocol metadata from supported game bridges."""
        event = event or {}
        if event.get('story_scope') and not self.visible_dialogue.story_scope(event):
            return
        if event.get('render_pack')==1:
            self.screen_text_active=False
        archival=self.visible_dialogue.owns_wire(event)
        queued=event.get('_queued_currents') or ()
        suppressed=archival or bool(event.get('_display_suppressed')) or (event.get('render_pack')==1 and not event.get('menu_active')
            and self._page_was_left((event.get('session_id'),event.get('state_version')),event.get('graph_id')))
        if queued or suppressed:
            started=time.perf_counter()
            records=[]
            with self.state_lock,self.preview_display_lock:
                acquired=time.perf_counter()
                game_id,target_lang,epoch=self.cache.game_id,self.cache.target_lang,self.branch_cache_epoch
                runtime_scope=(game_id,target_lang,epoch)
                history_config=dict(self.config)
                invalidated=False
                for prior in (*queued,event) if suppressed else queued:
                    if (not isinstance(prior,dict) or prior.get('session_id')!=event.get('session_id')
                            or prior.get('graph_id')!=event.get('graph_id')
                            or (prior.get('current') or {}).get('screen_text')):
                        continue
                    is_live=self.visible_dialogue.owns_wire(prior)
                    if prior.get('menu_active') and not is_live:
                        continue
                    if is_live:
                        items,history=self.visible_dialogue.capture(prior,runtime_scope)
                        window=max(8,history_config.get('history_count',8))
                        records.extend(cache_item(row,history['entries'][-window:],history_config,
                                                 complete=bool(history.get('complete'))) for row in items
                                       if not row.get('resolved_entry'))
                        body=next((row for row in items if row['entry_type']=='dialogue'),None)
                        if body:
                            prior={**prior,'runtime_identity':body.get('resolved_entry') or body['id']}
                    if not self.observe_hook_state(prior):
                        continue
                    if not invalidated:
                        # Results for the previously painted page must become
                        # stale before replaying any pending history facts.
                        self.story_revision+=1
                        self.text_generation+=1
                        invalidated=True
                    segment=prior.get('current') or {}
                    what=str(segment.get('source') or segment.get('display_text') or '').strip()
                    item,identity,_,_=self._observe_dialogue(prior,
                        self.normalize_speaker(segment.get('who') or ''),what,bool(segment.get('italic')),
                        str(segment.get('character_id') or ''),capture_prefix=False)
                    if (is_live and prior['state_version']==event['state_version']
                            and not self._page_was_left((prior['session_id'],prior['state_version']),prior['graph_id'])):
                        self.current_hook_state=(prior['session_id'],prior['state_version'])
                        self.latest_hook_node_id=prior['node_id']
                        self.current_history_snapshot=self.dialogue_history.snapshot(50,include_current=not bool(what))
                        self.current_dialogue_item=(dict(item,id=identity,_actual=True,
                                                         history_snapshot=self.current_page_history()) if identity else None)
                        self.current_choice_items=[dict(row,choice_index=row['choice_path'][-1][1],
                                                        menu_id=prior['node_id'],history_snapshot=self.current_page_history())
                                                   for row in items if row['entry_type']=='choice']
                    if identity and not is_live:
                        prefix=self.dialogue_history.snapshot(max(8,self.config.get('history_count',8)))
                        records.append(dict(cache_item(dict(item,id=identity),prefix,self.config,
                            complete=self.dialogue_history.complete),_observation_version=time.time_ns()))
                observed=time.perf_counter()
            if records:
                def register():
                    scope=self.cache.scope_token()
                    if scope[:2]!=(game_id,target_lang) or epoch!=self.branch_cache_epoch:return
                    self.observe_names(records,scope)
                    self.cache.observe_sources(records,scope=scope,preserve_metadata=archival)
                self._history_observations.submit(register)
            journal.emit('translation','translation.history_batch',count=len(records),
                state_version=event.get('state_version'),display_suppressed=suppressed,
                duration_ms=round((time.perf_counter()-started)*1000),
                phases=dict(lock_wait_ms=round((acquired-started)*1000),
                    history_identity_ms=round((observed-acquired)*1000)))
            if suppressed:
                if archival and not self._page_was_left(
                        (event['session_id'],event['state_version']),event['graph_id']):
                    self.queue_display_followup(self.text_generation)
                return
        if not self.observe_hook_state(event):
            return
        if 'prefetch_generation' in event:
            with self.state_lock:
                if self.accept_prefetch_packet(event):
                    self.on_prefetch_received(event.get('prefetch', []))
                else:
                    event = {**event, 'prefetch': [], 'prefetch_menu_id': '', 'prefetch_pending': True}
        hook_state = (event.get('session_id'), event.get('state_version'))
        self.screen_prefetch_hook_state = hook_state if event.get('verified_screen_prefetch') else None
        if self.screen_prefetch_hook_state:
            self.on_prefetch_received(event['prefetch'])
        if event.get('prefetch_pending'):
            if self.prefetch_hook_state != hook_state:
                self.latest_prefetch_items = []
                self.latest_prefetch_menu_id = ''
            if (self.branch_prefetch_session, self.branch_prefetch_version) != hook_state:
                self.latest_branch_prefetch = {}
        else:
            # Inline lookahead is delivered immediately before this current
            # event by HookProtocol; it belongs to this same page revision.
            self.prefetch_hook_state = hook_state if event.get('state_version') is not None else None
            self.latest_prefetch_menu_id = str(event.get("prefetch_menu_id") or "")
        self.latest_hook_node_id = str(
            event.get("node_id") or (event.get("current") or {}).get("node_id") or ""
        )
        self.latest_hook_edge_id = str(
            event.get("edge_id") or (event.get("current") or {}).get("edge_id") or ""
        )
        self.latest_hook_block_id = str(event.get("block_id") or "")
        current = dict(event.get("current") or {})
        source = str(current.get("source") or current.get("display_text") or "").strip()
        choice_sources = []
        for choice in event.get("choices", []) or []:
            if not isinstance(choice, dict):
                continue
            choice_source = self.story_item({**choice,'_layout_choice':True})['what']
            if not choice_source:
                continue
            choice_sources.append(choice_source)

        self.on_text_received(
            str(current.get("who") or ""),
            source,
            bool(current.get("italic", False)),
            choice_sources,
            bool(event.get("menu_active", False)),
            character_id=str(current.get("character_id") or ""),
            history_event=event,
        )
        with self.state_lock:
            pending = self.pending_font_update
            if pending and pending['state_version'] <= self.latest_hook_state_version:
                self.pending_font_update = None
                self.on_font_update(pending)


    def queue_display_followup(self, generation):
        """Optional discovery cannot keep the Hook reader behind the game."""
        with self._followup_lock:
            self._followup_pending=generation
            if self._followup_working or self.closing:return
            self._followup_working=True
        self._jobs.submit(self._run_display_followup)

    def observe_names(self, items, scope=None, *, current=True):
        if not items:
            return
        rows=deepcopy(items)
        context=(self.cache.game_id,self.cache.target_lang,self.branch_cache_epoch)
        def record():
            if self.closing:return
            active=self.cache.scope_token()
            if (self.closing or (scope is not None and scope!=active)
                    or context!=(*active[:2],self.branch_cache_epoch)):return
            try:
                if self.cache.characters.observe(active[0],rows,current=current):
                    self.invalidate_speaker_display()
            except Exception as error:journal.exception('translation','translation.names_observation_failed',error)
        if not self.closing:self._name_observations.submit(record)

    def _run_display_followup(self):
        try:
            while not self.closing:
                with self._followup_lock:
                    generation=self._followup_pending
                    self._followup_pending=None
                if generation is None:return
                if generation!=self.text_generation:continue
                packed=self._packed_runtime()
                if self.latest_prefetch_items and (not packed or not self.foreground_translation_pending.is_set()):
                    self.prepared_prefetch_items()
                self.refresh_texts()
                if (generation==self.text_generation and not self.foreground_translation_pending.is_set()
                        and not self.task_active()):
                    self.ensure_prefetch_buffer(generation)
                # Packed embedded presentation owns mirror delivery and asks
                # for its projection. Ordinary advances don't rebuild it twice.
                if generation==self.text_generation and not packed:
                    self.render_cache_snapshot()
        except Exception as error:
            journal.exception('translation','translation.display_followup_failed',error)
        finally:
            with self._followup_lock:
                self._followup_working=False
                pending=self._followup_pending
            if pending is not None and not self.closing:self.queue_display_followup(pending)

    def resolve_runtime_tokens(self, text: str, source: str, decorate: bool = True, *, item=None) -> str:
        value = str(text or "")
        current=self.current_dialogue_item or {}
        if source==current.get("what"):source=current["id"]
        values = item.get('token_values', {}) if item is not None else self.runtime_token_values.get(str(source or ""), {})
        for token, replacement in values.items():
            value = value.replace(str(token), str(replacement if replacement is not None else ""))
        prefix, suffix = ((item.get("display_prefix", ""),item.get("display_suffix", "")) if item is not None else
                          self.runtime_text_affixes.get(str(source or ""), ("", ""))) if decorate else ("", "")
        return prefix + value + suffix if value else value


    def on_text_received(
        self,
        who: str,
        what: str,
        italic: bool = False,
        choices: list = None,
        menu_active: bool = False,
        character_id: str = "",
        history_event: dict | None = None,
    ):
        """收到游戏内当前显示的文本"""
        started=time.perf_counter()
        # 更新页面代次，使旧页面的显示回调和未发出的任务过时。
        with self.state_lock:
            with self.preview_display_lock:
                acquired=time.perf_counter()
                if history_event is not None:
                    self.current_hook_state=(history_event.get('session_id'),history_event.get('state_version'))
                self.story_revision += 1
                self.text_generation += 1
                generation=self.text_generation
                resolved=self._packed_dialogue(history_event,menu_active)
                self.text_state(source=what or '',translation=resolved,speaker=self.normalize_speaker(who or ''),
                    kind='screen' if self.screen_text_active else 'dialogue',
                    state='complete' if resolved else 'pending' if what or choices else 'cleared',
                    reason='advance',choices=list(choices or []),origin='game')
                self._initial_display=True
                try:timings=self.process_text(who, what, italic, choices or [], menu_active, character_id, history_event)
                finally:self._initial_display=False
                historical,complete=(timings or {}).pop('_native_sources',((),False))
                history_config=dict(self.config)
                captured=(timings or {}).pop('_captured_sources',[])
                scope=(self.cache.game_id,self.cache.target_lang,self.branch_cache_epoch)
        processed=time.perf_counter()
        # The current binding is already readable by embedded presentation.
        # Backlog registration is independent of that page's state locks and
        # must not overwrite a newer observation or an intervening manual edit.
        if historical or captured:
            def register_history():
                active=self.cache.scope_token()
                if scope!=(*active[:2],self.branch_cache_epoch):return
                if captured:self.observe_names(captured,active)
                if not historical:return
                missing=set(self.cache.missing_entry_ids([row['id'] for row in historical]))
                window=max(8,history_config.get('history_count',8))
                rows=[cache_item(row,historical[max(0,index-window):index],history_config,complete=complete)
                      for index,row in enumerate(historical) if row['id'] in missing]
                if rows:self.cache.observe_sources(rows,scope=active,preserve_metadata=True)
            self._history_observations.submit(register_history)
        history_registered=time.perf_counter()
        # The current request is already queued. Optional text-list/native
        # listeners may call other services; never wait for them while holding
        # the locks needed to apply stream previews and completed translations.
        self.queue_display_followup(generation)
        elapsed=time.perf_counter()-started
        if elapsed>=.05 or menu_active:
            journal.emit('translation','translation.current_timing',generation=generation,
                state_version=(history_event or {}).get('state_version'),menu_active=bool(menu_active),
                lock_wait_ms=round((acquired-started)*1000),process_ms=round((processed-acquired)*1000),
                history_registration_ms=round((history_registered-processed)*1000),
                followup_ms=round((time.perf_counter()-history_registered)*1000),total_ms=round(elapsed*1000),
                phases=timings or {})


    def _observe_dialogue(self,event,who,what,italic,character_id,*,screen_text=False,capture_prefix=True):
        from renpylens_semantics.ui_bindings import context_visit, page_visit
        from renpylens_semantics.render_pack import context_key
        segment = event.get('current') or {}
        event_id = ((event.get('session_id'), event.get('state_version'), event.get('event_seq'), event.get('node_id'))
                    if event.get('state_version') is not None else None)
        if not screen_text:
            self.dialogue_history.ingest_native(event.get('native_history'))
        native_history=event.get('native_history')
        item={'what':what,'who':who,'character_id':character_id,'entry_type':ENTRY_TYPE_DIALOGUE,
            'render_visit':page_visit(native_history),'render_context':context_visit(native_history),
            'pack_context':context_key(native_history),
            'render_graph':event.get('graph_id',''),
            'node_id':segment.get('node_id') or event.get('node_id',''),
            'location':segment.get('location') or event.get('location'),
            'display_text':segment.get('display_text') or what,
            'token_values':deepcopy(segment.get('token_values') or {}),
            'display_prefix':segment.get('display_prefix',''),'display_suffix':segment.get('display_suffix',''),
            'typography':deepcopy(segment.get('typography') or {}),
            'screen_text':screen_text,'italic':italic,'position':-1}
        before=self.dialogue_history.snapshot(50,include_current=True)
        native_prefix = (self.dialogue_history.snapshot(256, include_current=True)
                         if capture_prefix and (event.get('native_history') or {}).get('aligned') else ())
        parent=before[-1]['id'] if before else self.dialogue_history.epoch
        site = rpgmaker_dialogue_site(item)
        observed = self.dialogue_history.observed_ids() if site else ()
        for predicted in self.predicted_items.values():
            same_location = bool(item.get('node_id') and item['node_id']==predicted.get('node_id')) or bool(
                item.get('location') and item['location']==predicted.get('location'))
            prefix = predicted.get('history_snapshot', ())
            if not same_location or canonical_line(item) != canonical_line(predicted):
                continue
            if site:
                matches = (rpgmaker_dialogue_site(predicted) == site and not predicted.get('_actual')
                           and predicted['id'] not in observed)
            else:
                matches = (predicted.get('parent_id') == parent and
                           [context_line(row) for row in before[-len(prefix):]] == [context_line(row) for row in prefix])
            if matches:
                item['id'] = predicted['id']
                break
        if event.get('runtime_identity'):
            item['id']=event['runtime_identity']
        if screen_text:
            prepared_interface = interface_record(self.cache,what,item['token_values'])
            what = item['what'] = prepared_interface['source']
            item['entry_type'] = 'interface'
            item['token_values'] = prepared_interface['token_values']
            identity = prepared_interface['id']
            native_prefix = ()
        else:
            identity=self.dialogue_history.observe(item,position=event.get('history_position'),event_id=event_id)
            if site and identity in self.predicted_items:
                self.predicted_items[identity]['_actual'] = True
        return item,identity,native_prefix,parent

    def _packed_dialogue(self, event, menu_active):
        event=event or {}
        if (not menu_active and not self.screen_text_active and event.get('render_pack')==1
                and event.get('pack_target_lang','') in ('',self.config['target_lang'])):
            return event.get('resolved_body') or ''
        return ''

    def _publish_resolved_dialogue(self, event, record, item):
        from core.page_snapshot import cached_page
        generation=self.text_generation
        scope=(self.cache.game_id,self.cache.target_lang,self.branch_cache_epoch)
        wire={key:event[key] for key in ('render_pack','session_id','state_version','node_id',
                                         'resolved_body','resolved_entry','resolved_speaker') if key in event}
        wire['node_id']=wire.get('node_id') or item.get('node_id','')
        wire['current_segment']=event.get('current') or item
        identity=item['id']
        page=cached_page(self,wire,{},body_identity=identity)
        self.last_displayed_data=deepcopy(page['data'])
        self.formatted_overlay_runs=deepcopy(page['runs'])
        self.publish_page(page,is_partial=False,
            diagnostic={'state_version':event['state_version'],'runtime_session':event['session_id'],
                        'state':'complete','origin':'visible_page'})

        def register():
            active=self.cache.scope_token()
            if scope!=(*active[:2],self.branch_cache_epoch):return
            self.cache.observe_sources([record],scope=active)
            self.observe_names([item],active)
            if not self._current_job_relevant(generation):return
            version=self.cache.entry_version(identity)
            value=self.page_translation(item)
            with self.state_lock,self.preview_display_lock:
                if (not self._current_job_relevant(generation) or self._published_page is not page
                        or scope!=(self.cache.game_id,self.cache.target_lang,self.branch_cache_epoch)):return
                updated=cached_page(self,{**wire,'resolved_body':value},{},
                                    body_identity=identity,body_version=version)
                self.last_displayed_data=deepcopy(updated['data'])
                self.formatted_overlay_runs=deepcopy(updated['runs'])
                if value!=wire['resolved_body']:
                    self.text_state(translation=value,state='complete',reason='update',origin='cache')
                self.publish_page(updated,is_partial=False)
        self._history_observations.submit(register)

    def waiting_text(self, queued=True, *, is_choice=False) -> str:
        if self.game_submission.paused:
            return ''
        if not queued:
            return str(tr('desktop.queue_busy'))
        waiting_label = 'status.choice_rate_limited_waiting' if is_choice else 'status.rate_limited_waiting'
        generation, seconds = self._legacy_cooldown
        if generation == self.text_generation and seconds:
            return str(tr(waiting_label, seconds=seconds))
        cooldown = getattr(self.admission, 'cooldown_info', lambda: None)()
        if cooldown and cooldown.get('active'):
            import math
            sec = max(1, int(math.ceil(cooldown.get('delay_seconds') or cooldown.get('remaining') or 1)))
            if cooldown.get('limit_type') == 'max_parallel_requests' and self.admission.reported_parallel_limit:
                return str(tr('rate.parallel',limit=self.admission.reported_parallel_limit,
                              retry=tr('rate.wait_seconds',seconds=sec)))
            return str(tr(waiting_label, seconds=sec))
        return str(tr('status.choice_translating' if is_choice else 'status.translating'))

    def _on_rate_limit_cooldown(self, remaining, limit_type=""):
        if self.closing or self.game_submission.paused:
            return
        import math
        seconds = max(0, int(math.ceil(remaining)))
        if self._last_cooldown_reported == seconds:
            return
        if seconds > 0:
            self._last_cooldown_reported = seconds
            retry_hint = tr('rate.wait_seconds', seconds=seconds)
            if limit_type == 'tokens':
                self.set_status('rate.tokens', limit=5000, retry=retry_hint)
            elif limit_type == 'requests':
                self.set_status('rate.requests', limit=60, retry=retry_hint)
            elif limit_type == 'max_parallel_requests' and self.admission.reported_parallel_limit:
                self.set_status('rate.parallel',limit=self.admission.reported_parallel_limit,retry=retry_hint)
            else:
                self.set_status('rate.generic', retry=retry_hint)
        else:
            self._last_cooldown_reported = 0

        with self._publication_lock:
            current = self.visible_dialogue.current
            if current and self.visible_dialogue.matches(current[0], {(current[0],row['id']) for row in current[2]}):
                if any((current[0],row['id']) in self.visible_dialogue.inflight
                       and not row.get('resolved_translation') for row in current[2]):
                    self.visible_dialogue.paint()
                return

        self._paint_legacy_cooldown(seconds)

    def _paint_legacy_cooldown(self, seconds, *, generation=None):
        with self.state_lock, self.preview_display_lock:
            if self.game_submission.paused:
                return
            if generation is not None:
                if self.closing or not self._current_job_relevant(generation):
                    return
                self._legacy_cooldown = (generation, seconds)
            data = self.last_displayed_data
            if not data or not (data.get('what') or data.get('choices')):
                return
            identity = (self.current_dialogue_item or {}).get('id')
            cached = self.page_translation(self.current_dialogue_item) if identity else ''
            choices = data.get('choices', [])
            choice_values = [self.choice_translation(row) for row in self.current_choice_items]
            if (data.get('what') and not cached) or any(not value for value in choice_values):
                waiting = self.waiting_text(True, is_choice=False)
                choice_waiting = self.waiting_text(True, is_choice=True)
                choice_translations = [val or choice_waiting for val in choice_values]
                display = self.format_display(
                    data.get('who', ''), data.get('what', ''), cached or waiting, data.get('italic', False),
                    choices=choices, choice_translations=choice_translations,
                )
                self.deliver_display(display, is_partial=True, rate_limited=seconds > 0)

    def process_text(
        self,
        who: str,
        what: str,
        italic: bool = False,
        choices: list = None,
        menu_active: bool = False,
        character_id: str = "",
        history_event: dict | None = None,
    ):
        """实际处理文本：查缓存 / 触发翻译 / 触发预取（含菜单选项）"""
        submission = self.game_submission.capture()
        import time as _time
        started=_time.perf_counter()
        what = what or ""
        who = self.normalize_speaker(who or "")
        event = history_event or {}
        packed=event.get('render_pack')==1 and event.get('pack_target_lang',self.config['target_lang']) in (
            '',self.config['target_lang'])
        item,identity,native_prefix,parent=self._observe_dialogue(event,who,what,italic,character_id,
            screen_text=self.screen_text_active)
        what=item['what']
        if not self.screen_text_active:
            self.current_history_snapshot=self.dialogue_history.snapshot(50,include_current=not bool(what))
        identified=_time.perf_counter()
        self.current_dialogue_item={**item,'id':identity,'_actual':True,
            'history_snapshot':() if self.screen_text_active else self.current_page_history()} if what else None
        if self.current_dialogue_item and packed:
            self.current_dialogue_item['resolved_translation']=event.get('resolved_body','')
            self.current_dialogue_item['resolved_entry']=event.get('resolved_entry','')
        self.current_choice_items=[]
        captured=[row for row in (event.get('native_history') or {}).get('entries',())
                  if row.get('_captured_current')]
        name_observation=None
        source_registration_ms=0
        source_scope_ms=0
        if what:
            self.runtime_token_values[identity]=item['token_values']
            self.runtime_display_texts[identity]=item['display_text']
            self.runtime_text_affixes[identity]=(item['display_prefix'],item['display_suffix'])
            if self._packed_dialogue(event,menu_active):
                record=cache_item({**item,'id':identity},self.current_page_history(),self.config,
                                  complete=self.dialogue_history.complete)
                record['_observation_version']=time.time_ns()
                self._publish_resolved_dialogue(event,record,self.current_dialogue_item)
                return dict(_native_sources=(native_prefix,self.dialogue_history.complete),_captured_sources=captured)
            registration_started=_time.perf_counter()
            scope=self.cache.scope_token()
            source_scope_ms=round((_time.perf_counter()-registration_started)*1000)
            if self.screen_text_active:
                record = {**item,'id':identity,'source':what,'context':[]}
                if self.cache.get_entry(identity) is None:
                    self.cache.observe_sources([record],scope=scope)
            else:
                name_observation=(item,scope)
                record=cache_item(self.current_dialogue_item,self.current_page_history(),self.config,complete=self.dialogue_history.complete)
                record['_observation_version']=time.time_ns()
                if self.current_dialogue_item.get('resolved_translation'):
                    for key in ('resolved_entry','resolved_translation'):
                        record.pop(key,None)
                    self._history_observations.submit(self.cache.observe_sources,[record],scope=scope)
                else:
                    self.cache.observe_sources([record],scope=scope)
            self.current_dialogue_item.update(_prepared_scope=scope,
                _request_epoch=self.branch_cache_epoch,_expected_version=self.cache.entry_version(identity))
            source_registration_ms=round((_time.perf_counter()-registration_started)*1000)
        if menu_active:
            raw_choices=event.get('choices') or [{'source':choice} for choice in choices or []]
            for index, raw in enumerate(raw_choices):
                choice=self.story_item({**raw,'entry_type':ENTRY_TYPE_CHOICE,'position':index,
                    'render_visit':item.get('render_visit',''),'render_graph':item.get('render_graph',''),
                    'pack_context':item.get('pack_context',''),
                    '_layout_choice':bool(event.get('choices')),
                    'choice_path':[[event.get('node_id') or event.get('menu_id') or parent,raw.get('choice_index',index)]]})
                if not choice['what']:
                    continue
                if self.current_dialogue_item and choice['choice_path'][0][0].startswith('rpgmaker-menu/site/'):
                    choice['_choice_prompt'] = history_row(self.current_dialogue_item)
                if self.screen_text_active and not choice.get('_layout_choice'):
                    choice['what'], values = interface_template(choice['what'])
                    choice.update(entry_type='interface',screen_text=True,choice_path=[],token_values=values)
                prefix=(*self.current_page_history(),self.current_dialogue_item) if self.current_dialogue_item else self.current_page_history()
                rows=self.prepare_items([choice],[prefix])
                if packed and raw.get('resolved_translation'):
                    for row in rows:
                        row['resolved_translation']=raw['resolved_translation']
                        row['resolved_entry']=raw.get('resolved_entry','')
                self.current_choice_items.extend(rows)
                for row in rows:self.runtime_token_values[row['id']]=row.get('token_values',{})
        current_cached=self.page_translation(self.current_dialogue_item) if what else ''
        self._diagnostic_observed_at=time.time()
        journal.emit('translation','translation.observed',entry_id=identity,generation=self.text_generation,
                     cache_hit=bool(current_cached),history_count=len(self.current_page_history()),
                     game_id=self.cache.game_id,target_lang=self.config['target_lang'])
        choices=[row['what'] for row in self.current_choice_items]
        choice_values=[self.choice_translation(row) for row in self.current_choice_items]
        need_async=bool(what and not current_cached) or any(not value for value in choice_values)
        current_preview = self.stream_preview_text(identity, current_cached) if what else None
        choice_previews = [self.stream_preview_text(row['id'], value)
                           for row, value in zip(self.current_choice_items, choice_values)]
        registered=_time.perf_counter()
        # The request owns a frozen occurrence already. Start it before names,
        # typography and native display publication prepare the pending frame.
        queued = not need_async or not submission.allowed or submission.run(self.submit_current_page,
            data=dict(who=who,what=what,choices=choices,italic=italic))
        paused = not submission.allowed
        waiting = what if paused else self.waiting_text(queued, is_choice=False)
        choice_waiting = '' if paused else self.waiting_text(queued, is_choice=True)
        self.deliver_display(self.format_display(who,what,current_preview or current_cached or (waiting if what else ''),
            italic,choices=choices,choice_translations=[preview or value or (source if paused else choice_waiting)
                for source, preview, value in zip(choices, choice_previews, choice_values)]),
            text_reason='update' if queued or paused else 'queue_busy',
            rate_limited=bool(not paused and queued and need_async and self.admission.cooldown_info()),
            is_partial=(queued or paused) and (need_async or current_preview is not None or any(value is not None for value in choice_previews)))
        if paused and need_async:
            self._resume_after_game_job(submission)
        displayed=_time.perf_counter()
        if name_observation:
            observed, scope=name_observation
            self.observe_names([observed],scope)
        # Freeze historical facts here; register them after releasing the page
        # locks so the presenter can read an already completed current page.
        return dict({name:round((stop-start)*1000) for name,start,stop in (
            ('history_identity_ms',started,identified),('before_submit_ms',identified,registered),
            ('display_ms',registered,displayed),('history_store_schedule_ms',displayed,_time.perf_counter()))},
            source_registration_ms=source_registration_ms,
            source_scope_ms=source_scope_ms,
            _native_sources=(native_prefix,self.dialogue_history.complete),_captured_sources=captured)


    def first_batch_prefetch_items(self, count=None, excluded_texts=(), *, occupied=None) -> list[dict]:
        if not self.prefetch_policy.available:
            return []
        items = self.prepared_prefetch_items()
        if not items:
            return []
        scope, epoch = self.cache.scope_token(), self.branch_cache_epoch
        valid = [row for row in items if row.get('_request_epoch', epoch) == epoch
                 and tuple(row.get('_prepared_scope', scope)) == scope]
        params = dict(items=valid, excluded=list(excluded_texts),
                      cached=[row['id'] for row in valid if self.cache.get(row['id']) or self.has_verified_render(row)])
        params.update(occupied=occupied) if occupied is not None else params.update(count=count)
        return self.prefetch_policy.try_call('first_batch', params, [])


    def build_retranslation_batch(self) -> tuple[list[dict], int]:
        current = self.current_dialogue_item
        if not current:
            return [], -1
        prepared = self.prepare_items([current], [current.get('history_snapshot', self.current_page_history())])
        self.current_dialogue_item = prepared[0]
        return prepared + self.first_batch_prefetch_items(occupied=len(prepared), excluded_texts=[row['id'] for row in prepared]), 0


    def display_retranslation_state(self, translation: str):
        data = self.last_displayed_data
        choices = data.get("choices", [])
        choice_translations = list(data.get("choice_translations", []))
        if choices and choices[0].strip() == data["what"].strip():
            choice_translations[:1] = [translation]
        self.deliver_display(
            self.format_display(
                data.get("who", ""), data["what"], translation, data.get("italic", False),
                choices=choices, choice_translations=choice_translations,
            ),
            is_status=True,
        )


    def on_retranslate_requested(self):
        submission = self.game_submission.capture()
        if not submission.allowed or submission.run(self.visible_dialogue.retranslate_current):
            return
        if self.retranslation_running:
            return
        page=self.page_snapshot()
        if page:
            story=page['story']
            state=self.current_hook_state
            if state and type(state[1]) is int and story['session_id']==state[0] and story['state_version']>state[1]:
                self.set_status('desktop.queue_busy')
                return
        items, current_index = self.build_retranslation_batch()
        if not items or not self.session.executable:
            return
        self.cache.flush()
        self.text_generation += 1
        self.retranslation_token += 1
        token = self.retranslation_token
        game_id = self.cache.game_id
        with self.branch_prefetch_condition:
            self.branch_prefetch_queue.clear()
            self.branch_prefetch_queued_texts.clear()
            self.branch_prefetch_epoch += 1
            self.branch_cache_epoch += 1
            self.branch_translator_generation += 1
            self.foreground_translation_count += 1
            self.foreground_translation_pending.set()
            self.branch_prefetch_condition.notify_all()
        for row in items:
            row['retranslation_version'] = self.cache.entry_version(row['id'])
            row['_request_epoch'] = self.branch_cache_epoch
            row['_prepared_scope'] = self.cache.scope_token()
        self.retranslation_running = True
        self.set_status("status.retranslating", count=len(items))
        self.display_retranslation_state(tr("status.translating"))
        if not submission.run(self.start_translation_job, self.retranslate_batch_async,
                (items, current_index, game_id, token, self.current_page_history(), self.story_histories(items)), purpose="retranslate"):
            self.retranslation_running = False
            self.release_foreground_job()
            self.set_status("desktop.queue_busy")
            self.display_retranslation_state(tr("desktop.queue_busy"))


    def retranslate_batch_async(self, items, current_index, game_id, token, history_snapshot=(), history_snapshots=None):
        current=items[current_index]
        keys=[row['id'] for row in items]
        request=f'retranslation:{token}'
        scope=tuple(current.get('_prepared_scope', self.cache.scope_token()))
        epoch=current.get('_request_epoch', self.branch_cache_epoch)
        original_versions={row['id']:row.get('retranslation_version', self.cache.entry_version(row['id'])) for row in items}
        histories=history_snapshots if history_snapshots is not None else self.story_histories(items)
        saved=set()
        def current_scope():
            return (not self.closing and token==self.retranslation_token and game_id==self.cache.game_id
                    and scope==self.cache.scope_token() and epoch==self.branch_cache_epoch)
        def retry_current():
            return (current_scope() and self.current_entry_id==current['id']
                    and self.cache.entry_version(current['id'])==original_versions[current['id']])
        try:
            attempt_items, attempt_histories = items, histories
            for attempt in range(2):
                generation=self.prefetch_policy.generation
                advanced=len(attempt_items)>1
                try:
                    cancel=StoryRequestCancellation(self,epoch,
                        self.prefetch_branch_revision(attempt_items) if advanced else None,
                        advanced=advanced,policy_generation=generation)
                    if not current_scope() or cancel.is_set():
                        raise CancelledError('Retranslation scope changed')
                    state=self.prefetch_branch_state()
                    revisions=self.prefetch_policy.call('route.revisions',dict(items=attempt_items,state=state)) if advanced else []
                    leases=self.prefetch_policy.lease_many(revisions,state) if advanced else [None]
                    guards={row['id']:StoryRequestCancellation(self,epoch,advanced=advanced,
                        policy_generation=generation,lease=lease) for row,lease in zip(attempt_items,leases)}
                    versions={row['id']:original_versions[row['id']] for row in attempt_items}
                    def save_result(indices,result):
                        local_guards=[guards[attempt_items[index]['id']] for index in indices]
                        def valid():
                            return current_scope() and not any(guard.is_set() for guard in local_guards)
                        if not valid():raise CancelledError('Retranslation result expired')
                        records=[dict(id=attempt_items[index]['id'],source=attempt_items[index]['what'],
                            translation=value,style_spans=result.style_spans.get(position,[]),
                            speaker_translation=result.speaker_translations.get(position,''))
                            for position,(index,value) in enumerate(zip(indices,result.translations))
                            if value and position not in result.pending and position not in result.failures]
                        try:
                            committed=self.cache.commit_machine(records,scope=scope,replace_machine=True,replace_manual=True,
                                expected_versions=versions,valid=valid)
                        except EditConflictError:
                            if not valid():raise CancelledError('Retranslation result expired during commit')
                            raise
                        saved.update(committed)
                        versions.update({key:self.cache.entry_version(key) for key in committed})
                    if not current_scope() or cancel.is_set():raise CancelledError('Retranslation scope changed')
                    options=RequestOptions(batch_service=self.batch_service,plugin_registry=self.plugin_registry,
                        admission=self.admission,cancel_event=self.cancel,purpose='retranslate')
                    with closing(create_translator(self.config['translation_engine'],deepcopy(self.config),options=options)) as client:
                        outcome=stream_batch(self,client,[row['what'] for row in attempt_items],
                            entry_ids=[row['id'] for row in attempt_items],cancel=cancel,on_result=save_result,
                            token_values=[deepcopy(row.get('token_values',{})) for row in attempt_items],
                            typographies=[deepcopy(row.get('typography',{})) for row in attempt_items]
                                if self.config.get('font_adaptation',{}).get('enabled') else None,
                            expected_versions=versions,
                            force=True,preview_request=request,expected_epoch=epoch,source_lang=self.config['source_lang'],
                            target_lang=self.config['target_lang'],game_title=self.game_title,
                            characters=self.cache.translation_context(game_id,attempt_items),
                            history_snapshots=attempt_histories,choice_paths=[row.get('choice_path',[]) for row in attempt_items],
                            story_items=attempt_items)
                    if submission_paused(outcome.error):
                        if current['id'] not in saved:
                            return
                    elif outcome.error:
                        journal.exception('translation','translation.retranslate.failed',outcome.error,snapshot=self.diagnostics_snapshot())
                    break
                except (CancelledError,ServiceError) as error:
                    if isinstance(error,ServiceError) and error.code!='PREFETCH_UNAVAILABLE':raise
                    if current['id'] in saved and current_scope():break
                    if attempt==0 and advanced and (generation!=self.prefetch_policy.generation or not self.prefetch_policy.available) and retry_current():
                        clear_previews(self,keys,request=request)
                        attempt_items,attempt_histories=[current],[histories[current_index]]
                        continue
                    raise CancelledError('Retranslation cancelled') from error
            journal.stage('saved',event='translation.saved',count=len(saved),requested=len(items),entry_ids=sorted(saved))
            if current['id'] not in saved:raise ValueError(str(tr('translation.error_output')))
            journal.stage('completed' if len(saved)==len(items) else 'partial' if saved else 'failed',
                event='translation.task_completed' if len(saved)==len(items) else 'translation.task_partial' if saved else 'translation.task_failed',
                count=len(saved),requested=len(items))
            self.retranslation_finished.emit({'token':token,'game_id':game_id,'source':current['what'],'id':current['id'],
                'saved_count':len(saved),'total':len(items)})
        except CancelledError:
            journal.stage('cancelled',event='translation.task_cancelled',reason='session_changed')
            if current_scope():
                self.retranslation_finished.emit({'token':token,'game_id':game_id,'source':current['what'],'id':current['id'],
                    'error':str(tr('sdk.cancelled'))})
        except Exception as error:
            journal.exception('translation','translation.retranslate.failed',error,snapshot=self.diagnostics_snapshot())
            journal.stage('failed',event='translation.task_failed')
            self.retranslation_finished.emit({'token':token,'game_id':game_id,'source':current['what'],'id':current['id'],
                'error':describe_translation_error(error)})
        finally:
            clear_previews(self,keys,request=request)
            if token==self.retranslation_token:self.retranslation_running=False
            self.release_foreground_job()

    def on_retranslation_finished(self, result: dict):
        if (result.get("token") != self.retranslation_token
                or result.get("game_id") != self.cache.game_id):
            return
        self.retranslation_running = False
        if result.get("error"):
            if (self.current_dialogue_item or {}).get("id") == result.get("id"):
                self.display_retranslation_state(
                    tr("translation.failed_detail", detail=result["error"])
                )
            self.set_status("status.retranslate_failed", detail=result["error"])
            return
        self.refresh_texts()
        self.refresh_texts(selected_source=result["source"])
        if (self.current_dialogue_item or {}).get("id") == result.get("id"):
            self.refresh_current_display_from_cache()
        self.set_status(
            "status.retranslate_done",
            done=result["saved_count"], total=result["total"],
        )


    def preview_text(self, text: str, limit: int = 60) -> str:
        text = str(text or "").replace("\n", " ").strip()
        return text[:limit]


    def run_current_translation(
        self,
        who: str,
        what: str,
        choices: list,
        menu_active: bool,
        gen: int,
        italic: bool = False,
        character_id: str = "",
        history_snapshot=(),
        page_items=None,
    ):
        try:
            self.translate_batch_with_current(
                who, what, choices, menu_active, gen, italic, character_id, history_snapshot, page_items
            )
        except Exception as error:
            journal.exception('translation', 'translation.batch.failed', error, snapshot=self.diagnostics_snapshot())
            journal.stage('failed',event='translation.task_failed',reason='preparation_failed')
            if gen == self.text_generation and not self.closing:
                self.render_cached_page(str(tr('translation.failed_detail', detail=describe_translation_error(error))),generation=gen)
        finally:
            with self.branch_prefetch_condition:
                self.foreground_translation_count = max(0, self.foreground_translation_count - 1)
                if not self.foreground_translation_count:
                    self.foreground_translation_pending.clear()
                self.branch_prefetch_condition.notify_all()
            # Start the linear lookahead only after the foreground worker has
            # released its inflight texts. Otherwise an overlapping prediction
            # frontier can make the one scheduling attempt look fully occupied,
            # leaving no worker to retry until the next visible line.
            if self.text_generation == gen:
                self.queue_display_followup(gen)


    def mark_inflight(self, texts: list[str], owner: str, gen: int, *, reuse_keys=None):
        self.inflight_revision += 1
        now = time.perf_counter()
        for text in texts:
            if not text:
                continue
            self.inflight_texts.add(text)
            self.inflight_meta[text] = {
                "owner": owner,
                "gen": gen,
                "started": now,
                "job_id": journal.context_fields().get('job_id',''),
            }
            if reuse_keys and text in reuse_keys:
                fingerprint = reuse_keys[text]
                self.inflight_meta[text]['reuse_key'] = fingerprint
                self._script_dialogue_owners[fingerprint] = text
                self._script_dialogue_owners.move_to_end(fingerprint)
        while len(self._script_dialogue_owners) > 1024:
            self._script_dialogue_owners.popitem(last=False)


    def clear_inflight(self, texts: list[str], owner=None):
        self.inflight_revision += 1
        now = time.perf_counter()
        cleared = []
        for text in texts:
            if not text:
                continue
            meta = self.inflight_meta.get(text, {})
            if owner and not meta:
                continue
            if owner and meta and meta.get("owner") != owner:
                continue
            self.inflight_texts.discard(text)
            self.inflight_meta.pop(text, None)
            if meta.get("stream_request"):
                cleared.append((text, meta["stream_request"]))
            if meta:
                age = now - float(meta.get("started", now))
                journal.diagnostic('translation', 'translation.inflight', '[Inflight] clear owner=… gen=… age=…s text=…', age=age)
        for text, request in cleared:
            clear_previews(self, [text], request=request, notify=False)


    def inflight_snapshot(self, text: str) -> str:
        meta = self.inflight_meta.get(text)
        if not meta:
            return "owner=?, gen=?, age=?"
        age = time.perf_counter() - float(meta.get("started", time.perf_counter()))
        return f"owner={meta.get('owner', '?')}, gen={meta.get('gen', '?')}, age={age:.1f}s"


    def translate_batch_with_current(self, who, what, choices, menu_active, gen, italic=False,
                                     character_id='', history_snapshot=(), page_items=None):
        if not self._current_job_relevant(gen):
            journal.stage('cancelled',event='translation.task_cancelled',reason='page_changed')
            return
        preparation_started=time.perf_counter()
        page=deepcopy(page_items) if page_items is not None else self.page_items()
        if not page and not (self.current_dialogue_item or self.current_choice_items):
            raw=([{'what':what,'who':who,'character_id':character_id}] if what else [])
            raw += [{'what':choice,'entry_type':ENTRY_TYPE_CHOICE} for choice in choices]
            page=self.prepare_items(raw)
        missing=[row for row in page if not self.page_translation(row)]
        lookup_finished=time.perf_counter()
        if missing:
            with self.inflight_lock:
                inflight=set(self.inflight_meta)
            owned=[row for row in missing if row['id'] in inflight]
            # A running owner can supply its own entries independently; don't
            # put a new menu option behind a previous visit's overlapping work.
            unowned=[row for row in missing if row['id'] not in inflight]
            prepared_at=time.perf_counter()
            journal.emit('translation','translation.current_preparation_timing',generation=gen,
                page_and_cache_ms=round((lookup_finished-preparation_started)*1000),
                ownership_partition_ms=round((prepared_at-lookup_finished)*1000),prefetch_selection_ms=0,
                current_count=len(missing),prefetch_count=0)
            feedback = admission_cooldown.set(lambda seconds: self._paint_legacy_cooldown(seconds, generation=gen))
            relevant = admission_relevant.set(lambda: not self.closing and self._current_job_relevant(gen))
            retry = retry_visible_rate_limit.set(True)
            try:
                self.translate_story_items(unowned or missing,gen,foreground=True)
                if unowned and owned and self._current_job_relevant(gen):
                    self.translate_story_items(owned,gen,foreground=True)
            except CancelledError:
                journal.stage('cancelled',event='translation.task_cancelled',reason='current_task_cancelled' if gen==self.text_generation else 'page_changed')
                if gen == self.text_generation and not self.closing:
                    self.render_cached_page(str(tr('translation.failed_detail', detail=tr('sdk.cancelled'))),generation=gen)
                return
            except KeyExpiredError as error:
                journal.exception('translation','translation.batch.failed',error,snapshot=self.diagnostics_snapshot())
                journal.stage('failed',event='translation.task_failed',reason='key_expired')
                self.key_expired_signal.emit()
                if gen == self.text_generation:
                    self.render_cached_page(str(tr('translation.failed_detail', detail=describe_translation_error(error))),generation=gen)
                return
            except Exception as error:
                if submission_paused(error):
                    if self.game_submission.paused:
                        self.render_cached_page(generation=gen)
                    return
                journal.exception('translation','translation.batch.failed',error,snapshot=self.diagnostics_snapshot())
                available=sum(bool(self.cache.get(row['id'])) for row in page)
                journal.stage('partial' if available else 'failed',event='translation.task_partial' if available else 'translation.task_failed',
                              count=available,requested=len(page))
                if gen==self.text_generation:self.render_cached_page(str(tr('translation.failed_detail',detail=describe_translation_error(error))),generation=gen)
                return
            finally:
                retry_visible_rate_limit.reset(retry)
                admission_relevant.reset(relevant)
                admission_cooldown.reset(feedback)
                with self.state_lock:
                    if self._legacy_cooldown[0] == gen:
                        self._legacy_cooldown = (None, 0)
        if gen==self.text_generation:
            self.render_cached_page(generation=gen)
        available=sum(bool(self.cache.get(row['id'])) for row in page)
        if available==len(page):
            journal.stage('completed',event='translation.task_completed',count=available,requested=len(page))
        else:
            journal.stage('partial' if available else 'failed',event='translation.task_partial' if available else 'translation.task_failed',
                          reason='invalid_output',count=available,requested=len(page),snapshot=self.diagnostics_snapshot())

    def prefetch_branch_revision(self, items):
        if not self.prefetch_policy.available:
            return None
        return self.prefetch_policy.try_call('route.revision', dict(items=items, state=self.prefetch_branch_state()))

    @contextmanager
    def _story_client(self, foreground, generation, cancel, *, relevant=None):
        if not foreground:
            with self.prefetch_lock:
                yield self.get_prefetch_translator()
            return
        # Two independent clients preserve provider-local state. One old
        # request can finish into its cache without monopolizing the new page.
        relevant = relevant or (lambda:self._current_job_relevant(generation))
        with self._realtime_slots:
            while True:
                if cancel.is_set() or not relevant():
                    raise CancelledError('Page changed before client admission')
                slot=next((name for name in ('translator','_realtime_spare') if name not in self._realtime_busy),None)
                if slot is not None:
                    self._realtime_busy.add(slot)
                    break
                self._realtime_slots.wait(.05)
        try:
            with (self.translator_lock if slot=='translator' else nullcontext()):
                with self.client_lock:
                    if cancel.is_set() or not relevant():
                        raise CancelledError('Page changed before client admission')
                    client=getattr(self,slot)
                    if client is None:
                        client=create_translator(self.config['translation_engine'],deepcopy(self.config),
                            options=RequestOptions(batch_service=self.batch_service,plugin_registry=self.plugin_registry,
                                admission=self.admission,cancel_event=self.cancel,purpose='realtime'))
                        setattr(self,slot,client)
                yield client
        finally:
            with self._realtime_slots:
                self._realtime_busy.remove(slot)
                self._realtime_slots.notify_all()

    def _reuse_recent_script_dialogue(self, rows, reuse_keys, owners, blocked, scope, valid):
        values = []
        versions = {}
        for row in rows:
            identity = row['id']
            fingerprint = reuse_keys.get(identity)
            owner_id = owners.get(fingerprint)
            if not owner_id or owner_id == identity or identity in blocked:
                continue
            record = self.cache.get_entry(owner_id)
            if (not record or record.get('fingerprint') != fingerprint or not record.get('translation')
                    or self.cache.get(owner_id) != record['translation']):
                continue
            value = dict(id=identity, source=row['what'], translation=record['translation'],
                         speaker_translation=record.get('speaker_translation', ''))
            if record.get('typography') == row.get('typography'):
                value['style_spans'] = record.get('style_spans', [])
            values.append(value)
            versions[identity] = row['_expected_version']
        if values:
            try:
                return self.cache.accept_machine(values, scope=scope, expected_versions=versions, valid=valid)
            except EditConflictError:
                if not valid() or scope != self.cache.scope_token():
                    raise CancelledError('Scope changed before reusing a script dialogue')
                raise

    def translate_story_items(self, items, gen, *, foreground=False, cache_epoch=None, histories=None,
                              branch_revision=None, policy_generation=None):
        if histories is not None:
            pairs=[(row,history) for row,history in zip(items,histories) if row['what'].strip()]
            items=[row for row,_ in pairs];histories=[history for _,history in pairs]
        else:
            items=[row for row in items if row['what'].strip()]
        if not items:
            return False
        epoch=self.branch_cache_epoch if cache_epoch is None else cache_epoch
        # Generation checks below discard obsolete work before it is sent.
        # Once sent, retain the frozen entries so revisiting a page can reuse
        # its active stream or completed cache without another provider call.
        cancel=StoryRequestCancellation(self, epoch, None if foreground else (
            branch_revision if branch_revision is not None else self.prefetch_branch_revision(items)),
            advanced=not foreground,
            policy_generation=policy_generation)
        if cancel.is_set() or (foreground and not self._current_job_relevant(gen)):
            raise CancelledError('Story scope changed')
        task_scope=self.cache.scope_token()
        if any(row.get('_request_epoch', epoch) != epoch or
               tuple(row.get('_prepared_scope', task_scope)) != task_scope for row in items):
            raise CancelledError('Translation task belongs to an earlier scope')
        interfaces = [row for row in items if row.get('entry_type') == 'interface']
        if interfaces:
            # Generic captures concatenate foreground controls. Translate each
            # line through the same owner used by native control snapshots.
            scope = self.cache.scope_token()
            entries = [dict(id=row['id'],source=row['what'],token_values=row.get('token_values',{})) for row in interfaces]
            values = self.translate_interfaces(self.cache.game_id, [], entries=entries, resolve=False)
            records = [dict(id=row['id'],source=row['what'],translation=values[row['id']])
                       for row in interfaces if values.get(row['id'])]
            if records:
                self.cache.accept_machine(records,scope=scope,
                    expected_versions={row['id']:row['_expected_version'] for row in interfaces},
                    valid=lambda:epoch==self.branch_cache_epoch and not self.closing)
                self.queue_display_followup(self.text_generation)
            items = [row for row in items if row.get('entry_type') != 'interface']
            if not items:
                return bool(records)
        preparation_started=time.perf_counter()
        if not (foreground and histories is None and all(
                tuple(row.get('_prepared_scope',()))==task_scope and '_expected_version' in row for row in items)):
            histories=histories if histories is not None else [row.get('history_snapshot',()) for row in items]
            items=self.prepare_items(items,histories)
        items_prepared=time.perf_counter()
        owner=('batch-current:' if foreground else 'prefetch:') + uuid.uuid4().hex
        started = time.monotonic()
        reuse_keys = {row['id']:reuse_fingerprint(row, (), self.config) for row in items
                      if rpgmaker_dialogue_site(row)}
        reused = False
        def relevant():
            return not cancel.is_set() and (not foreground or self._current_job_relevant(gen))

        while True:
            if not relevant():
                raise CancelledError('Story scope changed before claim')
            with self.inflight_lock:
                ledger = self.inflight_revision
                inflight = deepcopy(self.inflight_meta)
                owners = {key:self._script_dialogue_owners.get(key) for key in reuse_keys.values()}
            if foreground:
                for meta in inflight.values():
                    if meta.get('owner','').startswith('batch-current:'):
                        meta.setdefault('activity',meta['started'])
                        meta['stream_running']=True
            cache_state = [(row['id'], self.cache.entry_version(row['id']),
                            self.cache.has_translation_or_manual(row['id'])) for row in items]
            blocked = [key for key,version,ready in cache_state if ready or version is None or
                       version != next(row['_expected_version'] for row in items if row['id'] == key)]
            if reuse_keys:
                if self._reuse_recent_script_dialogue(items, reuse_keys, owners, blocked, task_scope, relevant):
                    reused = True
                    continue
                now = time.monotonic()
                timeout = float(self.config.get('api_timeout_seconds', 120))
                active = {meta['reuse_key']:key for key,meta in inflight.items()
                          if meta.get('reuse_key') and now - meta.get('activity', meta['started']) < timeout}
                aliases = {key:active[fingerprint] for key,fingerprint in reuse_keys.items()
                           if key not in blocked and fingerprint in active and active[fingerprint] != key}
                if aliases and foreground:
                    for _ in self.inflight_wait(aliases.values(), .05, extend_live=False):
                        if not relevant():
                            raise CancelledError('Page changed while waiting for a script dialogue')
                        time.sleep(.05)
                    continue
                blocked.extend(aliases)
            if not (foreground and not cancel.advanced) and self.prefetch_policy.available:
                plan = self.prefetch_policy.try_call('execution.plan', dict(revision=str(ledger), items=items,
                    cached=blocked, inflight=inflight, foreground=foreground, generation=gen,
                    state=self.prefetch_branch_state(),
                    elapsed=time.monotonic()-started, now=time.monotonic(),
                    timeout=float(self.config.get('api_timeout_seconds',120))))
                if plan is None:
                    continue
            elif foreground and not cancel.advanced:
                now=time.monotonic()
                timeout=float(self.config.get('api_timeout_seconds',120))
                running={key for key,meta in inflight.items() if meta.get('stream_running') and
                         (now-started<10 or now-meta.get('activity',now)<timeout)}
                unowned=[index for index,row in enumerate(items) if row['id'] not in blocked and row['id'] not in running]
                owned=[row['id'] for row in items if row['id'] not in blocked and row['id'] in running]
                plan = dict(action='claim', revision=str(ledger),
                            indices=unowned,result_revisions=[None for row in items])
                if owned and not unowned:
                    plan.update(action='wait',ids=owned,seconds=.1,extend_live=False,live_timeout=None)
            else:
                raise CancelledError('Story plugin unavailable before claim')
            if plan['action'] == 'wait':
                journal.stage('prefetch_wait',event='translation.waiting',reason='prefetch_owner',entry_ids=plan['ids'])
                for _ in self.inflight_wait(plan['ids'], plan['seconds'], extend_live=plan['extend_live'],
                                            live_timeout=plan['live_timeout']):
                    if cancel.is_set() or (foreground and not self._current_job_relevant(gen)):
                        raise CancelledError('Story scope changed while waiting')
                    if all(self.cache.get(key) or key not in self.inflight_texts for key in plan['ids']):
                        break
                    time.sleep(.05)
                continue
            # Storage/SDK work must not hold the display/request ownership lock.
            changed=any(self.cache.entry_version(key) != version or
                        self.cache.has_translation_or_manual(key) != ready for key,version,ready in cache_state)
            with self.inflight_lock:
                if (str(self.inflight_revision) != plan['revision'] or cancel.is_set() or changed):
                    continue
                result_revisions = [plan['result_revisions'][index] for index in plan['indices']]
                items = [items[index] for index in plan['indices']]
                if not items:
                    journal.stage('skipped',event='translation.skipped',reason='cached_or_owned')
                    return reused
                keys = [row['id'] for row in items]
                self.mark_inflight(keys,owner=owner,gen=gen,reuse_keys=reuse_keys)
                break
        try:
            leases = self.prefetch_policy.lease_many(result_revisions, self.prefetch_branch_state()) if cancel.advanced else [None]*len(items)
            result_cancels = {row['id']:StoryRequestCancellation(self,epoch,advanced=cancel.advanced,
                policy_generation=cancel.policy_generation,lease=lease) for row,lease in zip(items,leases)}
            scope=self.cache.scope_token()
            versions={row['id']:row['_expected_version'] for row in items}
            committed=set()
            journal.stage('ownership',event='translation.claimed',owner=owner,entry_ids=keys)
            journal.emit('translation','translation.ownership_timing',generation=gen,foreground=foreground,
                prepare_items_ms=round((items_prepared-preparation_started)*1000),
                claim_and_lease_ms=round((time.perf_counter()-items_prepared)*1000),count=len(keys))
            debounce=self.config.get('debounce_ms',100)/1000
            if debounce:time.sleep(debounce)
            with self._story_client(foreground,gen,cancel) as translator:
                if cancel.is_set() or (foreground and not self._current_job_relevant(gen)):
                    raise CancelledError('Story scope changed while waiting for the translator')
                # Another worker may finish these entries while this request
                # waits for the client. Recheck before spending another call.
                items=[row for row in items if (foreground or not self.has_verified_render(row))
                       and not self.cache.has_translation_or_manual(row['id'])
                       and self.cache.entry_version(row['id']) == versions[row['id']]]
                if not items:
                    journal.stage('skipped',event='translation.skipped',reason='cached_or_changed')
                    return reused
                def save_result(indices, result):
                    guards = [result_cancels[items[index]['id']] for index in indices]
                    if any(guard.is_set() for guard in guards):
                        raise CancelledError('Story plugin generation changed before commit')
                    records=[{'id':items[index]['id'],'source':items[index]['what'],'translation':value,
                              'style_spans':result.style_spans.get(position,[]),
                              'speaker_translation':result.speaker_translations.get(position,'')}
                             for position,(index,value) in enumerate(zip(indices,result.translations))
                             if value and position not in result.pending and position not in result.failures]
                    journal.stage('commit',event='translation.commit_started',count=len(records))
                    try:
                        saved=self.cache.accept_machine(records,scope=scope,replace_machine=True,expected_versions=versions,
                            valid=lambda:epoch==self.branch_cache_epoch and not self.closing and not any(guard.is_set() for guard in guards))
                    except EditConflictError:
                        if any(guard.is_set() for guard in guards):
                            raise CancelledError('Story plugin generation changed during commit')
                        raise
                    committed.update(saved)
                    # Keep name updates tied to the versions this task saved.
                    versions.update({key:self.cache.entry_version(key) for key in saved})
                    journal.stage('saved',event='translation.saved',count=len(saved),requested=len(records),entry_ids=sorted(saved))
                    if len(saved)<len(records):
                        journal.emit('translation','translation.commit_rejected',level='WARNING',reason='entry_changed',
                                     entry_ids=[row['id'] for row in records if row['id'] not in saved])
                    # Both display consumers may read these committed values.
                    # Publish the current cache state before optional text-list
                    # listeners can occupy this worker with unrelated refreshes.
                    self.queue_stream_preview(immediate=True)
                    self.queue_display_followup(self.text_generation)
                outcome=stream_batch(self,translator,[row['what'] for row in items],entry_ids=[row['id'] for row in items],
                    cancel=cancel,on_result=save_result,defer_names=self._name_observations.submit,claim_owner=owner,
                    token_values=[deepcopy(row.get('token_values',{})) for row in items],
                    typographies=[deepcopy(row.get('typography',{})) for row in items]
                        if self.config.get('font_adaptation',{}).get('enabled') else None,
                    expected_versions=versions,
                    write_scope=scope,
                    expected_epoch=epoch,source_lang=self.config['source_lang'],target_lang=self.config['target_lang'],
                    game_title=self.game_title,
                    history_snapshots=[row['history_snapshot'] for row in items],
                    choice_paths=[row.get('choice_path',[]) for row in items], story_items=items)
            if outcome.error:raise outcome.error
            if not foreground:
                result='completed' if len(committed)==len(items) else 'partial' if committed else 'failed'
                journal.stage(result,event={'completed':'translation.task_completed','partial':'translation.task_partial','failed':'translation.task_failed'}[result],
                              count=len(committed),requested=len(items))
            return bool(committed) or reused
        finally:
            with self.inflight_lock:self.clear_inflight(keys,owner=owner)
            self.queue_stream_preview(immediate=True)

    def adaptive_prefetch_items(self) -> tuple[int, list[dict]]:
        cached, items, _guard = self.plan_prefetch_snapshot()
        return cached, items

    def prefetch_state_revision(self):
        # A value guard, not a policy decision. Never hold resource locks over IPC.
        return (self.cache.scope_token(), self.text_generation, self.branch_cache_epoch,
            self.branch_prefetch_epoch, self.prefetch_policy.generation,
            self.story_revision, self.branch_prefetch_menu, self.branch_prefetch_session,
            self.branch_prefetch_selected, self.latest_prefetch_menu_id,
            self.config.get('prefetch_count', 10))

    def prepared_branch_rows(self, capacity):
        rows = self.prefetch_policy.call('branch.rows', dict(snapshot=deepcopy(self.latest_branch_prefetch),
            capacity=capacity, menu_id=self.branch_prefetch_menu, session_id=self.branch_prefetch_session,
            selected=self.branch_prefetch_selected))
        choices = self.prepare_items([row for row in rows['choices'] if str(row.get('what') or row.get('source') or '').strip()])
        for branch in rows['branches']:
            branch['items'] = self.prepare_items(branch.get('items', []))
        return choices, rows['branches']

    def plan_prefetch_snapshot(self):
        if not self.prefetch_policy.available:
            return 0, [], None
        state = self.prefetch_state_revision()
        linear = self.prepared_prefetch_items()
        choices, branches = ([], []) if self.screen_text_active else self.prepared_branch_rows(
            self.config.get('prefetch_count', 10))
        if state != self.prefetch_state_revision():
            return 0, [], None
        candidates = linear + choices + [row for branch in branches for row in branch['items']]
        with self.inflight_lock:
            ledger = self.inflight_revision
            inflight = list(self.inflight_texts)
        cache_state = [(row['id'], self.cache.entry_version(row['id']), self.cache.get(row['id']) is not None)
                       for row in candidates]
        revision = uuid.uuid4().hex
        cached={key for key,_version,ready in cache_state if ready}
        cached.update(row['id'] for row in candidates if self.has_verified_render(row))
        result = self.prefetch_policy.call('plan', dict(revision=revision, items=linear, choices=choices,
            branches=branches, cached=sorted(cached), inflight=inflight,
            count=self.config.get('prefetch_count', 10), menu_id=self.latest_prefetch_menu_id,
            branch_menu_id=self.latest_branch_prefetch.get('menu_id', '')))
        if result['revision'] != revision:
            raise CancelledError('Prefetch plan revision differs')
        return result['cached_ahead'], result['items'], (state, ledger, cache_state)

    def plan_branch_prefetch_items(self, capacity: int) -> list[dict]:
        if not self.prefetch_policy.available:
            return []
        choices, branches = self.prepared_branch_rows(capacity)
        candidates = choices + [row for branch in branches for row in branch['items']]
        with self.inflight_lock:
            inflight = list(self.inflight_texts)
        return self.prefetch_policy.call('branch.plan', dict(choices=choices, branches=branches,
            capacity=capacity, count=self.config.get('prefetch_count', 10), inflight=inflight,
            cached=[row['id'] for row in candidates if self.cache.get(row['id']) is not None or self.has_verified_render(row)]))

    def ensure_prefetch_buffer(self, gen: int):
        submission = self.game_submission.capture()
        screen_route = (self.screen_prefetch_hook_state is not None
                        and self.current_hook_state == self.prefetch_hook_state == self.screen_prefetch_hook_state
                        and all(item.get('entry_type') == 'interface' for item in self.latest_prefetch_items))
        if (not submission.allowed or (self.screen_text_active and not screen_route) or self.closing or self.task_active()
                or not self.prefetch_policy.available):
            return
        if not self.prefetch_plan_lock.acquire(blocking=False):
            return
        try:
            if self.prefetch_running:
                return
            for attempt in range(3):
                try:
                    cached_ahead, batch_to_translate, guard = self.plan_prefetch_snapshot()
                except ServiceError as error:
                    if error.code == 'PREFETCH_UNAVAILABLE':
                        return
                    raise
                if guard is None:
                    continue
                state, ledger, cache_state = guard
                with self.inflight_lock:
                    if self.prefetch_running:
                        return
                    if (state != self.prefetch_state_revision() or ledger != self.inflight_revision
                            or any(self.cache.entry_version(key) != version or
                                   (self.cache.get(key) is not None) != ready for key, version, ready in cache_state)):
                        continue
                    if not batch_to_translate:
                        return
                    texts_to_translate = [row['id'] for row in batch_to_translate]
                    self.mark_inflight(texts_to_translate, owner='prefetch', gen=gen)
                    self.prefetch_running = True
                    break
            else:
                self._jobs.submit(submission.run, self.ensure_prefetch_buffer, self.text_generation)
                return
            journal.diagnostic('translation', 'translation.prefetch', '[Prefetch] Planned native buffer',
                               cached_ahead=cached_ahead, count1=len(texts_to_translate), gen=gen)
            branch_revision = self.prefetch_branch_revision(batch_to_translate)
            policy_generation = self.prefetch_policy.generation
            if not submission.run(self.start_translation_job,
                    lambda *args:self.prefetch_batch_async(*args,branch_revision=branch_revision,
                                                           policy_generation=policy_generation),
                    (batch_to_translate, gen, self.branch_cache_epoch, self.history_snapshot(include_current=True),
                     [row['history_snapshot'] for row in batch_to_translate]),
                    background=True, purpose='prefetch'):
                with self.inflight_lock:
                    self.clear_inflight(texts_to_translate, owner='prefetch')
                    self.prefetch_running = False
        finally:
            self.prefetch_plan_lock.release()

    def prefetch_batch_async(self, items, gen, cache_epoch=None, history_snapshot=(), history_snapshots=None,
                             branch_revision=None, policy_generation=None):
        outcome = 'empty'
        try:
            if self.task_active():
                journal.stage('cancelled',event='translation.task_cancelled',reason='other_task_active')
                return
            histories=history_snapshots if history_snapshots is not None else self.story_histories(items)
            committed=self.translate_story_items(items,gen,cache_epoch=cache_epoch,histories=histories,
                                              branch_revision=branch_revision,policy_generation=policy_generation)
            outcome = 'committed' if committed else 'empty'
        except CancelledError:
            outcome = 'cancelled'
            journal.stage('cancelled',event='translation.task_cancelled',reason='page_changed')
        except Exception as error:
            if submission_paused(error):
                outcome = 'cancelled'
                return
            outcome = 'failed'
            journal.exception('translation','translation.prefetch.failed',error,snapshot=self.diagnostics_snapshot())
            journal.stage('failed',event='translation.task_failed')
            self.status_signal.emit(tr('status.prefetch_failed',detail=describe_translation_error(error)))
        finally:
            with self.inflight_lock:
                self.clear_inflight([row.get('id','') for row in items],owner='prefetch')
                self.prefetch_running=False
            if self.prefetch_policy.available and self.prefetch_policy.try_call('completion', dict(
                    outcome=outcome, closing=self.closing, foreground_pending=self.foreground_translation_pending.is_set())):
                self.ensure_prefetch_buffer(self.text_generation)

    def on_prefetch_received(self, items: list):
        """存储预取列表（hook每次发来最新的后续对话）"""
        normalized_items = []
        for position, item in enumerate(items or []):
            if not isinstance(item, dict):
                item = {"what": item, "who": "", "italic": False}
            text = str(item.get("source") or item.get("what") or item.get("display_text") or "").strip()
            if not text:
                continue
            normalized_items.append(
                {
                    "who": self.normalize_speaker(item.get("who", "")),
                    "character_id": str(item.get("character_id") or ""),
                    "what": text,
                    "italic": bool(item.get("italic", False)),
                    "screen_text": bool(item.get("screen_text", self.screen_text_active)),
                    "node_id": str(item.get('node_id') or ''),
                    "location": item.get('location'),
                    "choice_path": list(item.get('choice_path') or []),
                    "position": position,
                    **({'entry_type':'interface'} if item.get('entry_type') == 'interface'
                       and item.get('screen_text') else {}),
                    'display_text':item.get('display_text') or text,
                    'token_values':deepcopy(item.get('token_values') or {}),
                }
            )
        self.observe_names(normalized_items,current=False)
        self.latest_prefetch_items = normalized_items
        self.story_revision += 1
        journal.diagnostic('translation', 'translation.prefetch', '[Prefetch] Received … upcoming dialogues', count0=len(normalized_items))


    def speaker_translations(self, items):
        """Resolve native labels and lookahead through the overlay's name policy."""
        scope = self.cache.game_id, self.cache.target_lang
        profiles = self.cache.translation_context(scope[0], [dict(item, screen_text=False) for item in items])
        if scope != (self.cache.game_id,self.cache.target_lang):
            return [self.normalize_speaker(item.get('who','')) for item in items]
        return [self._display_speaker(self.normalize_speaker(item.get('who','')), profile)
                for item,profile in zip(items,profiles)]

    def _display_speaker(self, who, profile, config=None):
        from core.interface_localization import localized_notice_heading
        settings = self.config if config is None else config
        if settings.get('keep_original_names', True) and profile.get('entity_type', 'person') == 'person':
            return who
        return (str(profile.get('translated_name') or '').strip()
                or localized_notice_heading(who,settings.get('target_lang'),profile) or who)

    def invalidate_speaker_display(self):
        self._speaker_display_revision = object()

    def display_speaker(self, who: str, source: str) -> str:
        """Apply the saved name only to presentation, preserving source metadata."""
        if not who:
            return ''
        item = self.current_dialogue_item or {}
        if item.get("what") != source or item.get("who") != who:
            return self.speaker_translations([{'who':who,'character_id':''}])[0]
        key = (self._speaker_display_revision, self.text_generation, self.cache.game_id, self.cache.target_lang,
               self.config.get('keep_original_names',True), who, item.get('character_id',''))
        cached = self._speaker_display
        if cached and cached[0] == key:
            return cached[1]
        label = self.speaker_translations([{'who':who,'character_id':key[-1]}])[0]
        self._speaker_display = (key,label)
        return label


    def format_display(
        self,
        who: str,
        original: str,
        translation: str,
        italic: bool = False,
        choices: list = None,
        choice_translations: list = None,
    ) -> str:
        from core.interface_localization import translated_speaker
        who = self.normalize_speaker(who)
        choices = choices or []
        choice_translations = choice_translations or []

        # 记录最后一次要被渲染的数据，以便设置变更时可以瞬间重绘
        self.last_displayed_data["who"] = who
        self.last_displayed_data["what"] = original
        current = self.current_dialogue_item or {}
        self.last_displayed_data["id"] = current.get('id', '') if current.get('what') == original else ''
        self.last_displayed_data["translation"] = translation
        self.last_displayed_data['typography'] = deepcopy(current.get('typography',{}))
        self.last_displayed_data['game_id'] = self.cache.game_id
        self.last_displayed_data["italic"] = italic
        self.last_displayed_data["choices"] = list(choices)
        self.last_displayed_data["choice_translations"] = list(choice_translations)
        self.last_displayed_data["choice_ids"] = [
            self.current_choice_items[i]['id']
            if i < len(self.current_choice_items) and self.current_choice_items[i]['what'] == source else ''
            for i, source in enumerate(choices)]
        identities = [self.last_displayed_data['id'], *self.last_displayed_data['choice_ids']]
        entries = {identity:self.cache.get_entry(identity) for identity in identities if identity}

        def _clean_line(text: str) -> str:
            # 最终清理 LLM 编号前缀: "1. ", "1) ", "1- ", "- " 等
            text = str(text or "")
            # 清理可能漏出的 Ren'Py 标签（含部分不完整标签）
            for _ in range(3):
                new_text = re.sub(r'\{[^{}]*\}', '', text)
                if new_text == text:
                    break
                text = new_text
            text = re.sub(
                r'\{/?(?:color|alpha|font|size|b|i|u|s|a|cps|w|p|nw|fast|k|rt|rb|space|vspace)\b[^}\n]*\}?',
                '',
                text,
                flags=re.IGNORECASE,
            ).strip()
            # 增强型清理：支持各种括号编号 [1] (1) 【1】 1. 等
            text = re.sub(r'^\s*[\[(（【]?\d+[\])）】]?\s*[.)\-:、\s]\s*', '', text)
            text = re.sub(r'^\s*[\-\*]\s+', '', text)
            return text.strip()

        # 记录处理逻辑：
        # 1. 检测第一个对话项或选项项是否为菜单说明（Caption）
        # 很多游戏会将说明文字作为 choices[0] 发送，或放在 original (what) 中
        first_is_caption = False
        if choices and original:
            choice_item = self.current_choice_items[0] if self.current_choice_items else None
            choice_id = choice_item['id'] if choice_item else choices[0]
            first_source = self.resolve_runtime_tokens(choices[0],choice_id,decorate=False,item=choice_item)
            current_source = self.resolve_runtime_tokens(original,current.get('id',original),decorate=False,item=current)
            first_is_caption = first_source.strip() == current_source.strip()

        language_row_pattern = re.compile(
            r'^\s*([A-Z]{2,3})\s+(\d+(?:\.\d+)+)\s+(.+?)\s*$'
        )
        language_row_count = sum(
            1 for choice in choices if language_row_pattern.match(str(choice or ""))
        )
        language_row_count += len(
            re.findall(r'(?m)\b[A-Z]{2,3}\s+\d+(?:\.\d+)+\b', str(original or ""))
        )
        language_selector = bool(
            self.screen_text_active and language_row_count >= 2
        )

        def _format_screen_choice(source: str, translated: str) -> str:
            if not language_selector:
                return translated
            source = str(source or "").strip()
            match = language_row_pattern.match(source)
            if match:
                language_code, version, detail = match.groups()
                if re.fullmatch(r'[A-Za-z][A-Za-z0-9_.-]*', detail):
                    rendered_detail = detail
                else:
                    rendered_detail = re.sub(
                        r'^\s*' + re.escape(language_code) + r'\s+' + re.escape(version) + r'\s+',
                        '',
                        translated,
                    ).strip() or detail
                return f"{language_code} {version} {rendered_detail}"
            if re.fullmatch(r'[A-Za-z][A-Za-z0-9_.-]*', source):
                return source
            return translated

        lines = []
        runs = []

        # 2. 提取说明文本 (Caption) 并显示
        if first_is_caption:
            # 如果 choices[0] 就是说明，则直接显示翻译后的它，且不带编号
            trans = choice_translations[0] if choice_translations else ""
            clean_c = _clean_line(self.resolve_runtime_tokens(trans, self.current_choice_items[0]["id"] if self.current_choice_items else choices[0], decorate=False,item=self.current_choice_items[0] if self.current_choice_items else None))
            if clean_c:
                lines.append(clean_c)
                runs.append({'text': clean_c, 'key': ['choice', 0]})
        else:
            # 否则，如果 original (what) 有翻译结果，将其作为说明/对话显示
            d_line = _clean_line(self.resolve_runtime_tokens(translation, original,item=current))
            if d_line:
                row = entries.get(self.last_displayed_data['id']) or {}
                speaker = row.get('speaker_translation','') if row.get('translation') == translation else ''
                speaker = translated_speaker(speaker,who,(current or {}).get('character_id','')) or self.display_speaker(who, original)
                runs.append({'text': d_line, 'italic': italic, 'speaker': speaker, 'key': ['dialogue', -1]})
                if italic:
                    d_line = f"<i>{d_line}</i>"
                if speaker and self.config.get("show_character_name", True):
                    d_line = f"【{speaker}】{d_line}"
                lines.append(d_line)

        # 3. 处理后续（真正的）选择项，从 [1] 开始编号
        choice_start_idx = 1 if first_is_caption else 0
        for i in range(choice_start_idx, len(choices)):
            trans = choice_translations[i] if i < len(choice_translations) else ""
            layout = i < len(self.current_choice_items) and self.current_choice_items[i].get('_layout_choice')
            clean_trans = choices[i] if layout else _clean_line(self.resolve_runtime_tokens(trans, self.current_choice_items[i]["id"] if i < len(self.current_choice_items) else choices[i], decorate=False,item=self.current_choice_items[i] if i < len(self.current_choice_items) else None))
            clean_trans = _format_screen_choice(choices[i], clean_trans)
            if clean_trans:
                idx_num = i + 1 - choice_start_idx
                lines.append(f"[{idx_num}] {clean_trans}")
                runs.append({'text': clean_trans, 'prefix': f'[{idx_num}] ', 'key': ['choice', i]})

        result = "\n".join(lines)
        self.last_displayed_data['entry_versions'] = {
            identity:row['version'] for identity,row in entries.items() if row and 'version' in row}
        if self.config.get('font_adaptation',{}).get('enabled'):
            from renpylens_sdk.typography import replace_tokens, checked_spans
            originals = []
            source_items = []
            if original:
                item = (self.current_choice_items[0] if first_is_caption and self.current_choice_items else current)
                source_items.append((item, original, '', who if not first_is_caption else ''))
            source_items.extend((self.current_choice_items[i] if i < len(self.current_choice_items) else {},
                choices[i], f'[{i + 1 - choice_start_idx}] ', '') for i in range(choice_start_idx,len(choices)))
            for item,source,prefix,speaker in source_items:
                typography = deepcopy(item.get('typography',{}))
                identity = item.get('id','')
                value,spans = replace_tokens(source,typography.get('spans',()),
                    item.get('token_values',self.runtime_token_values.get(identity,{})),
                    prefix=item.get('display_prefix',''),suffix=item.get('display_suffix',''))
                originals.append({'text':value,'style_spans':spans,'typography':typography,'speaker':speaker,
                                  'prefix':prefix,'game_id':self.cache.game_id})
            self.last_displayed_data['original_runs'] = originals
            for run in runs:
                kind, position = run['key']
                item = current if kind=='dialogue' else (self.current_choice_items[position] if position<len(self.current_choice_items) else {})
                identity = item.get('id','')
                row = entries.get(identity)
                preview = self.translation_previews.get(identity) or {}
                value = translation if kind=='dialogue' else (choice_translations[position] if position<len(choice_translations) else '')
                spans = (preview.get('style_spans',[]) if preview.get('text')==value else
                         (row or {}).get('style_spans',[]) if (row or {}).get('translation')==value else [])
                prefix,suffix = self.runtime_text_affixes.get(identity,('','')) if kind=='dialogue' else ('','')
                resolved,spans = replace_tokens(value,spans,item.get('token_values',self.runtime_token_values.get(identity,{})),prefix=prefix,suffix=suffix)
                run.update(typography=deepcopy(item.get('typography',{})),game_id=self.cache.game_id,
                           style_spans=checked_spans(run['text'],spans) if resolved==run['text'] else [])
        else:
            self.last_displayed_data.pop('original_runs',None)
        self.formatted_overlay_runs = (result, runs)
        return result


    def inflight_wait(self, texts, seconds, *, extend_live=True, live_timeout=None):
        deadline = time.monotonic() + seconds
        while True:
            with self.inflight_lock:
                now = time.monotonic()
                live = extend_live and any(meta.get("stream_running") and now - meta.get("activity", now)
                           < (float(self.config.get("api_timeout_seconds", 120)) if live_timeout is None else live_timeout)
                           for text in texts if (meta := self.inflight_meta.get(text)))
            if now >= deadline and not live:
                return
            yield


    def queue_stream_preview(self, *, immediate=False):
        with self.preview_lock:
            delay = .05 - (time.monotonic() - self.preview_last_emit)
            if not immediate and delay > 0:
                if self.preview_timer is None:
                    self.preview_timer = threading.Timer(delay, self.emit_stream_preview)
                    self.preview_timer.daemon = True
                    self.preview_timer.start()
                return
        self.emit_stream_preview()

    def queue_provider_preview(self, *, immediate=False):
        with self.preview_lock:
            self._provider_preview_urgent |= immediate
            self._provider_preview_ready.set()

    def _publish_provider_previews(self):
        while not self.closing:
            self._provider_preview_ready.wait()
            with self.preview_lock:
                immediate = self._provider_preview_urgent
                self._provider_preview_urgent = False
                self._provider_preview_ready.clear()
            if not self.closing:
                try:
                    self.queue_stream_preview(immediate=immediate)
                except Exception as error:
                    if not self.closing:
                        journal.exception('translation','translation.stream_preview_failed',error)


    def emit_stream_preview(self):
        with self.preview_lock:
            if self.preview_timer is not None:
                self.preview_timer.cancel()
                self.preview_timer = None
            self.preview_last_emit = time.monotonic()
            snapshot = {"scope": preview_scope(self), "generation": self.text_generation}
        self.translation_progress.emit(snapshot)


    def on_stream_progress(self, snapshot):
        with self.state_lock:
            with self.preview_display_lock:
                if (snapshot["scope"] != preview_scope(self) or snapshot["generation"] != self.text_generation
                        or not self.session.executable or self.closing):
                    return
                if self.game_submission.paused:
                    self.render_cached_page(generation=snapshot['generation'])
                    return
                data = deepcopy(self.last_displayed_data)
                items = [self.current_dialogue_item or {}, *self.current_choice_items]
                sources = [row.get('id','') for row in items]
                values, partial, relevant = [], False, False
                for index, (row, source) in enumerate(zip(items, sources)):
                    if row.get('_layout_choice'):
                        values.append(row['what'])
                        continue
                    cached = self.cache.get(source) if source else ""
                    preview = self.stream_preview_text(source, cached)
                    waiting = self.waiting_text(True, is_choice=index > 0)
                    if preview is not None:
                        values.append(preview or waiting)
                        partial = relevant = True
                        continue
                    values.append(cached or (waiting if source else ""))
                # Don't replace a failure/status with another waiting message.
                if not relevant and not all(row.get('_layout_choice') or not source or self.cache.get(source)
                                            for row,source in zip(items,sources)):
                    return
                if not any(sources):
                    return
                display = self.format_display(data.get("who", ""), data.get("what", ""), values[0],
                                               data.get("italic", False), choices=data.get("choices", []),
                                               choice_translations=values[1:])
                generation, seconds = self._legacy_cooldown
                self.deliver_display(display, is_partial=partial,
                                     rate_limited=bool(partial and generation == self.text_generation and seconds))


    def stream_preview_text(self, identity, cached):
        """Use the same preview when a page opens and when its stream advances."""
        with self.preview_lock:
            record = self.translation_previews.get(identity)
            snapshot = dict(record) if record else None
        if snapshot and snapshot['scope'] == preview_scope(self):
            row = self.cache.get_entry(identity)
            same_version = (content_revision(row) == snapshot['version'] if snapshot['force']
                            else not (row or {}).get('is_manual'))
            if same_version and (snapshot['force'] or not cached):
                with self.preview_lock:
                    if self.translation_previews.get(identity) is record:
                        return record['text']
        return None


    def on_font_update(self, message):
        """Enrich the visible page without advancing or replacing its text."""
        if not self.config.get('font_adaptation',{}).get('enabled'):
            return
        from renpylens_sdk.typography import normalize_typography
        with self.state_lock, self.preview_display_lock:
            version = message.get('state_version')
            if (not self.latest_hook_state_session or message.get('session_id') != self.latest_hook_state_session
                    or type(version) is not int):
                return
            if version > self.latest_hook_state_version:
                # Hook sends current text and runtime refinements on separate
                # sockets. The refinement can reach the host first.
                if not self.pending_font_update or version >= self.pending_font_update['state_version']:
                    self.pending_font_update = deepcopy(message)
                return
            current = self.current_dialogue_item
            if (not current or version != self.latest_hook_state_version
                    or message.get('node_id','') != self.latest_hook_node_id
                    or message.get('what','') != current.get('display_text',current['what'])
                    or message.get('who','') != current.get('who','')):
                return
            pairs = [(current,message.get('current_segment') or {})]
            pairs.extend(zip(self.current_choice_items,message.get('choice_segments') or []))
            changed = False
            for item, segment in pairs:
                if (segment.get('source') != item['what']
                        or segment.get('display_text',segment['source']) != item.get('display_text',item['what'])):
                    continue
                observed = segment.get('typography')
                if not isinstance(observed,dict):
                    continue
                typography = normalize_typography(item['what'],observed)
                if typography == item.get('typography',{}):
                    continue
                item['typography'] = typography
                row = self.cache.get_entry(item['id'])
                if row:
                    self.cache.observe_sources([{**row,'typography':typography}],scope=self.cache.scope_token())
                changed = True
            if changed:
                self.repaint_current_display()

    def repaint_current_display(self):
        """Reformat the existing text, including an uncached stream preview."""
        with self.state_lock, self.preview_display_lock:
            data = self.last_displayed_data
            if not data or data.get('what') != (self.current_dialogue_item or {}).get('what'):
                return
            display = self.format_display(data.get('who',''),data['what'],data.get('translation',''),
                data.get('italic',False),choices=data.get('choices',[]),
                choice_translations=data.get('choice_translations',[]))
            self.deliver_display(display,is_partial=(self.current_text or {}).get('state') in ('pending','partial'),
                                 text_reason=None)

    def on_hook_message_received(self, message: dict):
        msg_type = str((message or {}).get("type") or "").strip()
        if not msg_type:
            return
        if msg_type in ('prefetch', 'branch_prefetch', 'prefetch_status') and not self.accept_prefetch_packet(message):
            return
        if msg_type == 'prefetch_status':
            status = message.get('prediction_plugin') or {}
            journal.emit('game', 'hook.prefetch_status', mode=message.get('prefetch_mode'),
                         runtime_session=message.get('session_id'), prefetch_generation=message.get('prefetch_generation'),
                         prediction_guest_sha256=status.get('sha256'), reason=status.get('reason'))
            if message.get('prefetch_mode') == 'advanced' and not status.get('available'):
                self.set_status('status.prefetch_paused', detail=status.get('reason', ''))
            return

        if msg_type == 'font_update':
            self.on_font_update(message)
            return

        if msg_type in ('prefetch','branch_prefetch') and message.get('story_scope'):
            if msg_type=='prefetch':
                debug=message.get('prefetch_debug') or {}
                journal.emit('translation','translation.predicted',node_id=message.get('node_id'),
                    runtime_session=message.get('session_id'), state_version=message.get('state_version'),
                    count=len(message.get('prefetch') or ()), stop_reason=debug.get('stop_reason'),
                    stop_node=debug.get('stop_node'),
                    elapsed_ms=debug.get('elapsed_ms'), forecast_graph=debug.get('forecast_graph'),
                    graph_edges=debug.get('graph_edges',0), graph_calls=debug.get('graph_calls',0))
            self.visible_dialogue.forecast(message)
            return

        if msg_type == 'prefetch':
            if getattr(self,'visible_watermark',lambda:None)() and self._page_was_left(
                    (message.get('session_id'),message.get('state_version')),message.get('graph_id')):
                return
            with self.state_lock:
                page = (message.get('session_id'), message.get('state_version'))
                verified_screen = message.get('verified_screen_prefetch') is True
                if self.screen_text_active != verified_screen or (verified_screen and (
                        page != self.current_hook_state or message.get('graph_id') != self.latest_hook_graph)):
                    return
                if not self.accept_prefetch_packet(message) or not self.observe_hook_state(message):
                    return
                self.prefetch_hook_state = page
                if verified_screen:
                    self.screen_prefetch_hook_state = page
                self.latest_prefetch_menu_id = str(message.get('prefetch_menu_id') or '')
                self.on_prefetch_received(message.get('prefetch', []))
                debug = message.get('prefetch_debug') or {}
                journal.emit('translation', 'translation.predicted', generation=self.text_generation,
                    node_id=message.get('node_id'), count=len(self.latest_prefetch_items),
                    stop_reason=debug.get('stop_reason'), stop_node=debug.get('stop_node'),
                    speculative_count=debug.get('speculative_items', 0), elapsed_ms=debug.get('elapsed_ms'))
                if self.current_hook_state == self.prefetch_hook_state:
                    self.queue_display_followup(self.text_generation)
            return

        if msg_type.startswith('reading_'):
            target = self.session.target
            session_id = str(message.get('session_id') or '')
            if (target and target.engine == 'renpy' and self.hook_session_ready and session_id
                    and session_id == self.latest_hook_state_session):
                self.reading_progress.receive(target.cache_id, message)
            return

        if msg_type == "current":
            self.screen_text_active = bool(message.get("screen_text", False))

        if msg_type == "current":
            # Both segmented messages and flat Ren'Py dialogue carrying a
            # character ID reach text_event_received. Check their order there
            # once; text-only messages retain the check at this entry point.
            if not HookProtocol.uses_text_event(message):
                if not self.observe_hook_state(message):
                    return

        if msg_type == "hook_ready":
            hook_session = str(message.get("session_id") or "")
            hook_graph = str(message.get("graph_id") or "")
            native_reconnect = (message.get('engine') in {'artemis','catsystem2','rpgmaker_vx_ace','unity_mono','unity_il2cpp','kirikiri2','system4','godot'}
                                and hook_graph != self.session.graph_id)
            if native_reconnect:
                self.reset_dialogue_history()
                self.reset_branch_prefetch(discard_results=True)
                self.text_generation += 1
                self.current_dialogue_item = None
                self.latest_prefetch_items = []
                self.retranslation_token += 1
            if hook_graph:
                self.session.graph_id = hook_graph
                self.latest_hook_graph = hook_graph
            if hook_session and hook_session != self.latest_hook_state_session:
                self.reset_dialogue_history()
                self.reset_branch_prefetch(discard_results=False)
                with self.branch_prefetch_condition:
                    self.latest_hook_state_session = hook_session
            self.hook_event_order.establish(hook_graph, hook_session)
            target = self.session.target
            with self.state_lock:
                self.hook_control_session = hook_session
                self.hook_session_ready = True
                self.hook_prefetch_control = bool(message.get("branch_prefetch") or message.get("prefetch_control"))
                self.prefetch_wire_modes = bool(message.get('prefetch_modes'))
                # Ren'Py can open the control socket before main-thread dispatch is legal.
                sync_prefetch = (not target or target.engine != 'renpy'
                                 or (hook_session and hook_session == self._renpy_prefetch_ready_session))
            self.hook_ready_event.set()
            self.publish('game_connection', {'connected': True})
            journal.emit("game", "hook.ready", control_port=message.get("control_port"))
            if sync_prefetch:
                self.sync_prefetch_settings()
            return

        if msg_type in {"runtime_ready", "current"}:
            target = self.session.target
            if not self.hook_session_ready:
                self.hook_session_ready = True
                self.hook_ready_event.set()
                self.publish('game_connection', {'connected': True})
            if not self.hook_runtime_ready:
                self.mark_hook_runtime_ready(restored=False)
                journal.emit("game", "hook.runtime_ready",
                             startup_render_units=message.get('startup_render_units',0),
                             render_pack=message.get('render_pack',0),
                             story_version=message.get('story_version',''),
                             embedded_guest_sha256=(message.get('embedded_plugin') or {}).get('sha256',''),
                             prediction_guest_sha256=(message.get('prediction_plugin') or {}).get('sha256',''))
                if target and self.engine_adapter(target.engine).reading_snapshot:
                    # Runtime commands run on the game's main thread after its
                    # current-text callback, rather than during Hook startup.
                    self._jobs.submit(self.send_hook_control_command, 'reading_snapshot', {})
            if target and target.engine == 'renpy':
                runtime_session = str(message.get('session_id') or '')
                sync_prefetch = False
                with self.state_lock:
                    if (runtime_session and runtime_session != self._renpy_prefetch_ready_session
                            and self.hook_control_session in ('', runtime_session)):
                        self._renpy_prefetch_ready_session = runtime_session
                        sync_prefetch = self.hook_prefetch_control
                if sync_prefetch:
                    self.sync_prefetch_settings()
            if msg_type == "runtime_ready":
                return

        if msg_type == "branch_prefetch":
            if getattr(self,'visible_watermark',lambda:None)() and self._page_was_left(
                    (message.get('session_id'),message.get('state_version')),message.get('graph_id')):
                return
            if self.observe_hook_state(message):
                with self.branch_prefetch_condition:
                    self._pending_branch_prediction = message
                self._jobs.submit(self.game_submission.capture().run,
                                  self.on_branch_prefetch_received,message,already_observed=True)
            return

        if msg_type == "menu_selected":
            self.on_menu_selected(message)
            return

        if msg_type == "route_invalidated":
            if not self.observe_hook_state(message):
                return
            session_id = str(message.get("session_id") or "")
            try:
                version = int(message.get("state_version", -1))
            except (TypeError, ValueError):
                return
            with self.branch_prefetch_condition:
                if self.latest_hook_state_session and session_id != self.latest_hook_state_session:
                    return
                if version < self.latest_hook_state_version:
                    return
            if message.get('reason') == 'rollback':
                self.dialogue_history.rollback()
            else:
                self.reset_dialogue_history()
            reset_session = message.get('reason') != 'rollback'
            # Rollback changes the forecast route, not the scope of requests
            # already translating frozen dialogue occurrences.
            self.reset_branch_prefetch(discard_results=reset_session, reset_event_order=False)
            self.latest_prefetch_items = []
            if reset_session:
                self.text_generation += 1
                self.current_dialogue_item = None
                self.retranslation_token += 1
            with self.branch_prefetch_condition:
                self.latest_hook_state_session = session_id
                self.latest_hook_state_version = version
            return


    @staticmethod
    def normalize_speaker(value):
        return normalize_speaker_name(value)


    def refresh_current_display_from_cache(self):
        if self.visible_dialogue.refresh_edits():
            return
        with self.state_lock,self.preview_display_lock:
            if self._page_was_left(self.current_hook_state,self.latest_hook_graph):return
            data=self.last_displayed_data
            current=self.current_dialogue_item
            self.deliver_display(self.format_display(data.get('who',''),data.get('what',''),
                self.page_translation(current) or '' if current else '',data.get('italic',False),
                choices=data.get('choices',[]),choice_translations=[self.choice_translation(row) for row in self.current_choice_items]),
                text_reason='refresh')
