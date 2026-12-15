"""Independent screen-text sessions, isolated from game hook semantics."""
from provider_registry import provider_connection_fields_changed
import base64
from concurrent.futures import ThreadPoolExecutor, CancelledError
from copy import deepcopy
import threading
import uuid
import time
from difflib import SequenceMatcher
from config import AUTO_SOURCE_LANGUAGE
from .ocr_preview import OcrPreview, thumbnail
from ocr import OcrError
from ocr.pipeline import read_image
from ocr.models import ModelStore
from ocr.providers import Recognizer
from translator import create_translator
from request_policy import RequestOptions, retry_delay, pause_on_error, translation_error_kind
from translation_errors import describe_translation_error
from renpylens_sdk.rpc import PluginError
from core import logging as journal
from i18n import tr


from renpylens_sdk.translation_types import BatchRequest


MAX_CAPTURE_BYTES = 20 * 1024 * 1024


class OcrService:
    def __init__(self, *, config, lock, overlay, publish,
                 admission, host_call, recognizer=None, models=None, plugin_registry=None, batch_service=None):
        self.batch_service = batch_service
        self.plugin_registry = plugin_registry
        self.config = config
        self.lock = lock
        self.overlay = overlay
        self.publish = publish
        self.admission = admission
        self.host_call = host_call
        self.models = models or ModelStore()
        self.recognizer = recognizer or Recognizer(self.models)
        self._owns_recognizer = recognizer is None
        self.pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix='ocr')
        self.model_pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix='ocr-model')
        self.model_cancel = threading.Event()
        self.model_state = {'running':False,'phase':'idle','kind':'','done':0,'total':0,'error':''}
        self.session = None
        self.pending = None
        self.busy = False
        self.closed = False
        self.retry_until = 0
        self.daily_quota = {}
        self.result_revision = 0
        self.previous_settings = deepcopy(config['ocr'])
        self.preview = OcrPreview(self)
        self._model_check_pending = False

    @property
    def owns_pane(self):
        """Compatibility property: OCR output is always drawn at source positions."""
        return False

    def quota_blocked(self):
        return self.config.get('translation_engine')=='builtin' and bool(self.daily_quota.get('blocked'))

    def set_daily_quota(self, state):
        with self.lock:
            self.daily_quota=dict(state)
            s=self.session
            if (not self.quota_blocked() and s and s['pause_reason']=='daily_quota'
                    and s.get('region') and 'selection' not in s and not self.closed):
                s.update(paused=False,pause_reason='',error='',error_phase='')
                if s['blocks']:
                    self._enqueue(s,s['frame'],s.get('result_png'),explicit=True,
                        blocks=deepcopy(s['blocks']),image_size=s.get('image_size',[1,1]))
                self.emit()

    def notify(self, method, params):
        overlay = self.overlay.process
        if overlay is None:
            return
        peer = getattr(overlay,'peer',None)
        if peer is not None and peer.closed.is_set():
            return
        try:
            overlay.notify(method,params)
        except (OSError,PluginError):
            # The overlay lifecycle watcher cancels the session on disconnect.
            return

    def disconnected(self, overlay):
        with self.lock:
            if self.overlay.process is overlay:
                self.stop()

    def snapshot(self):
        with self.lock:
            readiness = {kind:self.models.status(kind) for kind in ('det','rec')}
            if not self.closed and not self.model_state['running'] and not self._model_check_pending and None in readiness.values():
                self._model_check_pending = True
                def verify_status():
                    try:
                        for kind, state in readiness.items():
                            if state is None:
                                self.models.ready(kind)
                    finally:
                        with self.lock:
                            self._model_check_pending = False
                            self.emit()
                self.model_pool.submit(verify_status)
            s = self.session
            actions = ['stop'] if s or self.preview.capturing else []
            if s and s['stage'] != 'selecting':
                actions += ['reselect', 'adjust_region']
                if s.get('region'):
                    actions += ['capture_current', 'refresh', 'start_auto']
                if s['automatic']:
                    actions.append('resume' if s['paused'] else 'pause')
                if s['blocks']:
                    actions.append('retranslate')
            return {'active':bool(s), 'session_id':s['id'] if s else '',
                    'automatic':bool(s and s['automatic']), 'paused':bool(s and s['paused']),
                    'busy':bool(s and s.get('working')), 'error':s.get('error','') if s else '',
                    'error_phase':s.get('error_phase','') if s else '',
                    'retry_after':max(0, self.retry_until-time.monotonic()) if s else 0,
                    'result_revision':self.result_revision, 'actions':actions,
                    'region':s.get('region') if s else None,
                    'stage':s.get('stage','idle') if s else 'idle',
                    'elapsed_ms':s.get('elapsed_ms',0) if s else 0,
                    'models':{**self.model_state,'det_ready':bool(readiness['det']),
                              'rec_ready':bool(readiness['rec'])}}

    def result_snapshot(self, include_image=False):
        with self.lock:
            s = self.session
            rendered = s.get('rendered') if s else None
            blocks = rendered['blocks'] if rendered else s['blocks'] if s else []
            png = rendered['png'] if rendered else s.get('result_png') if s else None
            result = {'session_id':s['id'] if s else '', 'revision':self.result_revision,
                      'blocks':[b.payload() for b in blocks],
                      'image':'', 'width':0, 'height':0}
        if png and include_image:
            image = read_image(png)
            result.update(image=thumbnail(image),width=image.width,height=image.height)
        return result

    def capture_params(self):
        s = self.session
        rendered = s.get('rendered',{})
        return {'session_id':s['id'], 'automatic':s['automatic'], 'paused':s['paused'],
                'display':'position', 'interval_ms':s['settings']['interval_ms'],
                'automation':s['settings']['automation'], 'region':s['region'],
                'frame_id':s['frame'], '_capture_revision':s.get('capture_revision', 0),
                'blocks':[b.payload() for b in rendered.get('blocks',s['blocks'])],
                'passthrough':s['passthrough'],
                'exclude_windows':s.get('exclude_windows',[]),
                'image_size':rendered.get('image_size',s.get('image_size',[1,1]))}

    def restore_capture(self):
        if self.session:
            self.notify('ocr.start',self.capture_params())
        else:
            self.notify('ocr.stop',{})

    def emit(self):
        state = self.snapshot()
        if self.closed:
            return state
        self.publish('ocr', state)
        if self.overlay.process:
            self.notify('ocr.state', state)
        return state

    def start(self, automatic=False):
        with self.lock:
            if automatic and self.session and self.session.get('region'):
                return self.control('start_auto')
            self.stop(restore=False)
            self.overlay.ensure()
            self.preview.stop(restore_window=False)
            settings = self.recognition_settings()
            self.session = {'id':uuid.uuid4().hex,'automatic':automatic,'paused':False,
                'settings':settings, 'config':deepcopy(self.config),
                'stage':'selecting','region':None,'elapsed_ms':0,
                'frame':0,'cancel':threading.Event(),'last_sources':None,'blocks':[], 'error':'',
                'working':False, 'error_phase':'', 'force':False, 'pause_reason':'','passthrough':False,
                'capture_revision':0}
            exclusions = self.host_call('ocr.capture.begin',{})
            self.session['exclude_windows'] = exclusions if isinstance(exclusions,list) else []
            self.notify('ocr.start', {'session_id':self.session['id'],
                'automatic':automatic, 'display':'position', 'interval_ms':settings['interval_ms'],
                'automation':settings['automation'], '_capture_revision':0,
                'exclude_windows':exclusions if isinstance(exclusions,list) else []})
            return self.emit()

    def _cancel_work(self, s):
        s['cancel'].set()
        s['cancel'] = threading.Event()
        s['working'] = False
        s['force'] = False
        s.pop('refresh', None)
        self.pending = None

    def control(self, action, *, reason='user'):
        with self.lock:
            if action == 'stop':
                self.preview.stop(restore_window=False)
                self.notify('ocr.stop', {})
                return self.stop()
            if action == 'cancel_selection' and self.preview.capturing:
                return self.preview.cancel_capture()
            if action in ('capture_current','start_auto','reselect') and not self.session:
                return self.start(action == 'start_auto')
            if not self.session:
                return self.snapshot()
            s = self.session
            if action == 'toggle_pause':
                if not s['automatic']: return self.snapshot()
                action = 'resume' if s['paused'] else 'pause'
            if action in ('reselect','adjust_region'):
                if 'selection' not in s:
                    s['selection'] = {k:s[k] for k in ('paused','pause_reason','stage','error','error_phase')}
                    s['selection']['reselect'] = action == 'reselect'
                self._cancel_work(s)
                s.update(paused=True,stage='selecting')
                if action == 'reselect': self.host_call('ocr.capture.begin',{})
            elif action == 'cancel_selection':
                previous = s.pop('selection',None)
                if previous:
                    reselect = previous.pop('reselect')
                    s.update(previous)
                    if reselect: self.host_call('ocr.capture.finish',{'restore':False,'end':False})
                    if s['stage'] in ('recognition','translation'): s['stage'] = 'waiting'
                else:
                    return self.stop(restore_window=True)
            elif action in ('capture_current', 'refresh'):
                if action == 'refresh':
                    self._cancel_work(s)
                    s.pop('last_translations', None)
                    s.update(refresh=True, stage='waiting', error='', error_phase='')
                s['force'] = True  # Authorizes one incoming frame even while paused.
            elif action in ('pause','resume','start_auto'):
                self._cancel_work(s)
                if action == 'start_auto': s['automatic'] = True
                s.update(paused=action == 'pause',pause_reason=reason if action == 'pause' else '',error='',error_phase='')
                s['stage'] = 'ready' if s['blocks'] else 'waiting'
                if action != 'pause' and s.pop('translation_pending',False) and s['blocks']:
                    self._enqueue(s,s['frame'],s.get('result_png'),explicit=True,
                                  blocks=deepcopy(s['blocks']),image_size=s.get('image_size',[1,1]))
            elif action == 'retranslate' and s['blocks']:
                self._cancel_work(s)
                self._enqueue(s,s['frame'],s.get('result_png'),explicit=True,
                              blocks=deepcopy(s['blocks']), image_size=s.get('image_size',[1,1]))
                return self.emit()
            s['capture_revision'] = s.get('capture_revision', 0) + 1
            self.notify('ocr.control', {'action':action,'session_id':s['id'],
                                       'automatic':s['automatic'],'paused':s['paused'],
                                       '_capture_revision':s['capture_revision']})
            return self.emit()

    def stop(self, *, restore=True, restore_window=False):
        with self.lock:
            old, self.session = self.session, None
            self.pending = None
            self.retry_until = 0
            if old:
                self.result_revision += 1
                old['cancel'].set()
                if self.overlay.process:
                    self.notify('ocr.stop', {})
                self.host_call('ocr.capture.finish',{'restore':restore_window,'end':True})
            return self.emit() if old else self.snapshot()

    def set_region(self, params):
        with self.lock:
            s = self.session
            if not s or s['id'] != params['session_id']:
                return {'accepted':False}
            if params.get('phase') == 'interaction':
                s['passthrough'] = params['passthrough']
                return {'accepted':True}
            if params.get('phase') == 'begin':
                if 'selection' not in s:
                    s['selection'] = {k:s[k] for k in ('paused','pause_reason','stage','error','error_phase')}
                    s['selection']['reselect'] = False
                self._cancel_work(s)
                s.update(paused=True,stage='selecting')
                self.emit()
                return {'accepted':True}
            self._cancel_work(s)
            previous = s.pop('selection',None)
            if previous:
                s.update(paused=previous['paused'],pause_reason=previous['pause_reason'])
            s.update(region=params['region'],stage='waiting',blocks=[],error='',error_phase='',last_sources=None,last_translations={})
            for key in ('rendered','result_png','image_size','rendered_frame'): s.pop(key,None)
            s.pop('translation_pending',None)
            s['frame'] = max(s['frame'],params.get('frame_id',s['frame']))
            s['force'] = True
            self.host_call('ocr.capture.finish',{'restore':False,'end':False})
            self.result_revision += 1
            self.emit()
            return {'accepted':True}

    def capture_error(self, params):
        with self.lock:
            s = self.session
            if s and s['id'] == params['session_id']:
                s['cancel'].set()
                s.update(paused=True,pause_reason='capture',force=False,working=False,error=params['message'],error_phase='capture',stage='error')
                self.pending = None
                self.host_call('ocr.capture.finish',{'restore':True,'end':False})
                self.emit()
            elif self.preview.id == params['session_id']:
                if self.preview.capturing: self.preview.cancel_capture()
                self.preview.state.update(error=params['message'],stage='error',busy=False)
            else:
                return {'accepted':False}
            journal.emit('translation','ocr.failed',params['message'],level='ERROR',stage='capture',provider=self.config['ocr']['provider'])
            return {'accepted':True}

    def invalidate_frame(self, params):
        with self.lock:
            s = self.session
            if s and params['session_id'] == s['id'] and params['frame_id'] >= s['frame']:
                self._cancel_work(s)
                # Invalidate work, not the last visible result. The replacement
                # frame is committed only after recognition and translation.
                s.update(frame=params['frame_id'],stage='waiting')
                self.emit()

    def _enqueue(self, s, frame, png, *, explicit=False, blocks=None, image_size=None, refresh=False):
        self.pending = {'session':s, 'frame':frame, 'cancel':s['cancel'], 'png':png,
                        'explicit':explicit, 'blocks':blocks, 'size':image_size or [1,1], 'refresh':refresh,
                        'settings':deepcopy(s['settings']), 'config':deepcopy(s['config'])}
        s['working'] = True
        if not self.busy:
            self.busy = True
            self.pool.submit(self._drain)

    def _accepts_capture(self, session, params):
        if not session or params['session_id'] != session['id'] or params['frame_id'] < session['frame']:
            return False
        revision = session.get('capture_revision', 0)
        if params.get('_capture_revision', revision) != revision:
            return False
        explicit = session.get('force', False)
        if params.get('_automatic_capture') and (explicit or (self.pending and self.pending['explicit'])):
            return False
        return not session['paused'] or explicit

    def submit(self, params):
        preview = params.get('preview_id')
        with self.lock:
            s = self.session
            accepted = self.preview.id == preview if preview else self._accepts_capture(s, params)
            if not accepted:
                return {'accepted':False}
            cancel = s['cancel'] if not preview else None
        encoded = params['png']
        if len(encoded) > ((MAX_CAPTURE_BYTES + 2) // 3) * 4:
            raise ValueError('OCR image exceeds transport limit')
        png = base64.b64decode(encoded, validate=True)
        if len(png) > MAX_CAPTURE_BYTES:
            raise ValueError('OCR image exceeds transport limit')
        if preview:
            self.preview.receive(preview, png)
            return {'accepted':True}
        with self.lock:
            if s is not self.session or cancel is not s['cancel'] or not self._accepts_capture(s, params):
                return {'accepted':False}
            explicit = s.get('force',False)
            refresh = s.pop('refresh',False)
            if self.busy and png == s.get('png') and not explicit:
                return {'accepted':False}
            if explicit or not s['automatic']:
                self._cancel_work(s)
            s.update(frame=params['frame_id'],png=png,force=False)
            s['region'] = params.get('region',s.get('region'))
            self._enqueue(s,s['frame'],png,explicit=explicit,image_size=params.get('image_size'),refresh=refresh)
            self.emit()
            return {'accepted':True}

    def _valid(self, session, frame, cancel):
        # Automatic capture keeps one running job and the newest pending frame.
        # Pause/reselect/configuration changes cancel its token instead.
        return not self.closed and self.session is session and not cancel.is_set()

    def _drain(self):
        while True:
            with self.lock:
                job, self.pending = self.pending, None
                if job is None:
                    self.busy = False
                    self.emit()
                    return
            s,frame,cancel,png = (job[k] for k in ('session','frame','cancel','png'))
            settings, config = job['settings'],job['config']
            retranslate = job['blocks'] is not None
            stage = 'translation' if retranslate else 'recognition'
            started = time.monotonic()
            try:
                if not retranslate: self.wait_backoff(cancel)
                with self.lock:
                    if not self._valid(s,frame,cancel): continue
                    s.update(stage=stage,error='',error_phase='')
                    self.emit()
                blocks = job['blocks'] if retranslate else self.recognizer.recognize(png,settings,cancel,self.recognition_progress)
                sources = list(dict.fromkeys(b.source for b in blocks))
                with self.lock:
                    if not self._valid(s,frame,cancel): continue
                    s.update(blocks=blocks,result_png=png,image_size=job['size'])
                    s.pop('translation_pending',None)
                    if 'rendered' not in s: self.result_revision += 1
                    # Similar frames may reuse successful translations only by exact
                    # source. A changed/failed block still goes through translation.
                    previous = s.get('last_sources')
                    similar = previous is not None and SequenceMatcher(None,'\n'.join(sources),'\n'.join(previous)).ratio()*100 >= settings['automation']['text_similarity']
                    recent = s.get('last_translations',{}) if similar and not retranslate and not job['refresh'] else {}
                    if self.quota_blocked():recent=s.get('last_translations',{})
                    translations = {source:recent[source] for source in sources if recent.get(source)}
                    previous_output = {b.source:b.translation for b in s.get('rendered',{}).get('blocks',[])
                                       if b.translation}
                missing = [source for source in sources if source not in translations]
                outcome = None
                if missing:
                    stage = 'translation'
                    with self.lock:
                        if not self._valid(s,frame,cancel): continue
                        s['stage'] = stage
                        if self.quota_blocked():
                            for block in blocks:block.translation=translations.get(block.source,previous_output.get(block.source,''))
                            self._deliver(s,frame,blocks,completed=False)
                            from core.builtin_access import require_daily_quota
                            require_daily_quota(self.daily_quota)
                        self.emit()
                    options = RequestOptions(batch_service=self.batch_service, plugin_registry=self.plugin_registry,
                                             admission=self.admission,cancel_event=cancel,purpose='ocr')
                    client = create_translator(config['translation_engine'],config,options=options)
                    try:
                        outcome = client.translate_batch(BatchRequest.from_texts(missing,
                            source_lang=AUTO_SOURCE_LANGUAGE,target_lang=config['target_lang'],
                            game_title=''))
                        translations.update({source:value for i,(source,value) in enumerate(zip(missing,outcome.translations))
                                             if value and i not in outcome.failures and i not in outcome.pending})
                    finally:
                        client.close()
                with self.lock:
                    if not self._valid(s,frame,cancel): continue
                    s['elapsed_ms'] = round((time.monotonic()-started)*1000)
                    s['last_sources'] = sources
                    s['last_translations'] = translations
                    for block in blocks:
                        # Retain an exact-source display on partial failure, but
                        # do not count that fallback as success for dedup/retry.
                        block.translation = translations.get(block.source,previous_output.get(block.source,''))
                    incomplete = bool(outcome is not None and (outcome.error is not None or
                                      any(source not in translations for source in missing)))
                    if not incomplete or any(b.translation for b in blocks) or 'rendered' not in s:
                        self._deliver(s,frame,blocks,completed=not incomplete)
                    if outcome is not None:
                        if outcome.error is not None: raise outcome.error
                        if any(source not in translations for source in missing):
                            raise OcrError(next(iter(outcome.failures.values()),str(tr('ocr.translation_incomplete'))))
            except (InterruptedError, CancelledError):
                pass
            except Exception as error:
                with self.lock:
                    self.model_state['recognition_download'] = False
                    if self._valid(s,frame,cancel):
                        self.record_backoff(error)
                        missing_module = getattr(error,'name',None) if isinstance(error,ImportError) else None
                        journal.exception('translation','ocr.failed',error,provider=settings['provider'],stage=stage,missing_module=missing_module)
                        unavailable = stage == 'recognition' and isinstance(error,ImportError)
                        s['error'] = (str(tr('ocr.runtime_unavailable',module=missing_module or 'OCR')) if unavailable else
                                      str(error) if isinstance(error,OcrError) else str(describe_translation_error(error)))
                        s.update(error_phase=stage,stage='error')
                        if not s['paused'] and (unavailable or pause_on_error(error)):
                            self._cancel_work(s)
                            s.update(paused=True,pause_reason='daily_quota' if translation_error_kind(error)=='daily_quota' else stage)
                        self.notify('ocr.error',{'session_id':s['id'],'frame_id':frame,'message':s['error'],
                            'paused':s['paused'],'retry_after':0 if translation_error_kind(error)=='daily_quota' else max(2,retry_delay(error))})
                        self.emit()
            finally:
                with self.lock:
                    self.model_state['recognition_download'] = False
                    if self._valid(s,frame,cancel):
                        s['working'] = self.pending is not None
                        self.emit()

    def _deliver(self, s, frame, blocks, *, completed=True):
        if completed:
            s.update(stage='ready',error='',error_phase='')
        s['blocks'] = blocks
        s['rendered_frame'] = frame
        s['rendered'] = {'blocks':deepcopy(blocks),'png':s.get('result_png'),
                         'image_size':s.get('image_size',[1,1]),'frame':frame}
        self.result_revision += 1
        self._present(s,frame,blocks,s.get('image_size',[1,1]))
        self.emit()

    def _present(self, s, frame, blocks, image_size):
        if self.overlay.process:
            self.notify('ocr.result', {'session_id':s['id'],'frame_id':frame,
                'blocks':[b.payload() for b in blocks], 'image_size':image_size})

    def update_entry(self, row):
        """Compatibility endpoint: global OCR never reads Workbench edits."""
        return None

    def recognition_progress(self, kind, done, total):
        # On-demand preparation is separate from the explicit download job.
        with self.lock:
            self.model_state['recognition_download'] = bool(kind)
            if not self.model_state['running']:
                self.model_state.update(kind=kind,done=done,total=total)
            self.emit()

    def model_progress(self, kind, done, total):
        with self.lock:
            self.model_state.update(kind=kind,done=done,total=total,error='')
            self.emit()

    def prepare_models(self, cancel=False, verify=False):
        with self.lock:
            if cancel:
                self.model_cancel.set()
                return self.emit()
            if self.model_state['running']:
                return self.snapshot()
            self.model_cancel = threading.Event()
            kinds = ['det'] if self.config['ocr']['provider'] == 'openai' else ['det','rec']
            self.model_state.update(running=True,phase='verifying' if verify else 'preparing',
                                    kind='',done=0,total=0,error='')
            event = self.model_cancel
            def run():
                phase = 'verified' if verify else 'ready'
                try:
                    if verify:
                        states = self.models.verify(kinds)
                        if not all(states.values()): raise OcrError(str(tr('ocr.models_invalid')))
                    else:
                        self.models.ensure(kinds,event,self.model_progress)
                    if event.is_set(): raise InterruptedError()
                except InterruptedError:
                    phase = 'cancelled'
                except Exception as error:
                    phase = 'error'
                    with self.lock:
                        self.model_state['error'] = str(error)
                        journal.exception('translation','ocr.models_failed',error)
                finally:
                    with self.lock:
                        self.model_state.update(running=False,phase=phase,kind='',done=0,total=0)
                        self.emit()
            self.model_pool.submit(run)
            return self.emit()

    def recognition_settings(self):
        settings = deepcopy(self.config['ocr'])
        settings['source_lang'] = self.config['source_lang']
        settings['timeout_seconds'] = settings['timeout_seconds'] or self.config['api_timeout_seconds']
        return settings

    def record_backoff(self, error):
        if translation_error_kind(error)=='daily_quota':return
        with self.lock:
            self.retry_until = max(self.retry_until,time.monotonic()+retry_delay(error))

    def wait_backoff(self, cancel):
        if cancel.wait(max(0,self.retry_until-time.monotonic())): raise InterruptedError()

    def settings_changed(self, fields):
        with self.lock:
            translator_changed = (provider_connection_fields_changed(fields) or any(key in {
                'translation_engine','target_lang','custom_openai_channels','plugins',
                'batch_prompt','temperature','keep_original_names','api_timeout_seconds'} for key in fields))
            current = self.recognition_settings()
            old_settings = self.previous_settings
            recognition_changed = 'source_lang' in fields or ('ocr' in fields and any(
                self.config['ocr'][key] != old_settings[key]
                for key in old_settings.keys()-{'style','display','automation','interval_ms'}))
            capture_changed = recognition_changed or ('ocr' in fields and any(
                self.config['ocr'][key] != old_settings[key] for key in ('automation','interval_ms')))
            self.previous_settings = deepcopy(self.config['ocr'])
            if recognition_changed:
                self.preview.invalidate()
            if translator_changed:
                self.preview.invalidate_translation()
            s = self.session
            if not s: return
            appearance_changed = 'ocr' in fields or bool(set(fields) & {
                'font_family','font_size','font_bold','font_color','overlay_background_opacity',
                'overlay_opacity','overlay_border','overlay_theme','ui_theme','ui_language','overlay_show_original'})
            if not (capture_changed or translator_changed or appearance_changed): return
            s.update(settings=current,config=deepcopy(self.config))
            changed = capture_changed or translator_changed
            if changed:
                self._cancel_work(s)
                s['capture_revision'] = s.get('capture_revision', 0) + 1
                s['frame'] += 1  # Reject captures submitted before this configuration.
                self.retry_until = 0
                if ((s['pause_reason'] in ('translation','daily_quota') and translator_changed) or
                        (s['pause_reason'] == 'recognition' and recognition_changed)):
                    s.update(paused=False,pause_reason='')
                if 'selection' in s:
                    # Editing is temporary, so preserve the user's pause state.
                    s['selection'].update(stage='waiting',error='',error_phase='')
                s.update(last_sources=None,last_translations={},error='',error_phase='')
                if recognition_changed or translator_changed: s.pop('rendered',None)
                if recognition_changed:
                    s['blocks'] = []
                    s.pop('translation_pending',None)
                elif translator_changed:
                    for block in s['blocks']: block.translation = ''
                    s['translation_pending'] = bool(s['blocks'])
                s['stage'] = 'selecting' if not s['region'] or 'selection' in s else 'ready' if s['blocks'] else 'waiting'
                self.result_revision += 1
            rendered = s.get('rendered')
            output = rendered['blocks'] if rendered else s['blocks']
            image_size = rendered['image_size'] if rendered else s.get('image_size',[1,1])
            # Native views share these values with the preference save queue;
            # recognition-only overrides must stay in the worker's settings.
            self.notify('ocr.configure', {'session_id':s['id'],'settings':deepcopy(self.config['ocr']),
                'restart':capture_changed,'invalidate':changed,'frame_id':s['frame'],
                '_capture_revision':s.get('capture_revision', 0),
                'paused':s['paused'],'blocks':[block.payload() for block in output],
                'image_size':image_size})
            self.emit()
            if s.get('region') and 'selection' not in s:
                if rendered:
                    self._present(s,rendered['frame'],output,image_size)
                else:
                    self._deliver(s,s['frame'],s['blocks'],completed=False)
                if translator_changed and not recognition_changed and s['blocks'] and not s['paused']:
                    s.pop('translation_pending',None)
                    self._enqueue(s,s['frame'],s.get('result_png'),explicit=True,
                                  blocks=deepcopy(s['blocks']),image_size=s.get('image_size',[1,1]))
                    self.emit()

    def close(self):
        with self.lock:
            self.closed = True
            self.stop(restore=False)
            self.model_cancel.set()
            self.preview.stop(restore_window=False)
            self.preview.clear()
        self.pool.shutdown(wait=True,cancel_futures=True)
        self.model_pool.shutdown(wait=True,cancel_futures=True)

        if self._owns_recognizer:
            self.recognizer.close()
