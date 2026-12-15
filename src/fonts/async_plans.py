"""Qt-side asynchronous execution of native font plans, without font policy."""
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor, CancelledError
from concurrent.futures.process import BrokenProcessPool
from copy import deepcopy
import json
from time import monotonic
from PyQt5.QtCore import QObject, pyqtSignal


class FontPlans(QObject):
    completed = pyqtSignal(object)
    MAX_PROFILES = 128
    MAX_WARM_PENDING = 4

    def __init__(self, fonts, request, redraw):
        super().__init__()
        self.fonts, self.request, self.redraw = fonts, request, redraw
        self.pool = ThreadPoolExecutor(max_workers=2,thread_name_prefix='font-plans')
        self.warming = ThreadPoolExecutor(max_workers=1,thread_name_prefix='font-prepare')
        self.revision = 0
        self.cache, self.pending, self.failed = {}, {}, set()
        self.profiles = OrderedDict()
        self.reusable = True
        self._tracked = None
        self.waiting = []
        self.unavailable = None
        self.completed.connect(self._complete)

    def invalidate(self):
        self.revision += 1
        for job in self.pending.values():
            job['future'].cancel()
        self.cache.clear()
        self.pending.clear()
        self.failed.clear()
        self.profiles.clear()
        self.reusable = True
        self.unavailable = None
        self._retry()

    def close(self, *, wait=False):
        self.revision += 1
        self.pool.shutdown(wait=wait,cancel_futures=True)
        self.warming.shutdown(wait=wait,cancel_futures=True)
        for _,future,_ in self.waiting:
            if not future.done(): future.set_exception(RuntimeError('Font renderer closed'))
        self.waiting.clear()

    def __call__(self, params):
        if self.unavailable is not None: return None
        if self.reusable:
            key = self._profile_key(params)
            if key in self.failed:
                return None
            resolve = self._profile(key, params)
            if resolve is None:
                return None
            text = params['text']
            key = (*key,resolve,text)
            if key in self.cache:
                return self.cache[key]
            if key not in self.failed and key not in self.pending:
                self.pending[key] = dict(phase='ranges')
                self._background(key,'ranges',lambda:resolve(text))
            self._track(key)
            return None
        key = (self.revision,json.dumps(params,sort_keys=True,ensure_ascii=False))
        if key in self.cache:
            return self.cache[key]
        if key not in self.pending and key not in self.failed:
            self.pending[key] = dict(params=deepcopy(params),phase='candidates')
            self._send(key,'candidates',params)
        self._track(key)
        return None

    def _track(self, key):
        if self._tracked is not None and key in self.pending:
            self._tracked.add(key)

    def _profile_key(self, params):
        scope = {key:value for key,value in params.items() if key != 'text'}
        return self.revision,'profile:'+json.dumps(scope,sort_keys=True,ensure_ascii=False)

    def _profile(self, key, params, *, warm=False):
        if key in self.profiles:
            deadline, resolve = self.profiles[key]
            if deadline is None or monotonic() < deadline:
                self.profiles.move_to_end(key)
                return resolve
            del self.profiles[key]
        current = self.pending.get(key)
        if current is None or (not warm and current.get('warm') and current['future'].cancel()):
            request = dict(deepcopy(params),text='',reusable=True)
            self.pending[key] = dict(params=request,phase='profile',warm=warm)
            self._send(key,'profile',request)
        self._track(key)
        return None

    def warm(self, params):
        if not self.reusable or self.unavailable is not None:
            return
        if sum(bool(job.get('warm')) for job in self.pending.values()) >= self.MAX_WARM_PENDING:
            return
        key = self._profile_key(params)
        if key not in self.failed:
            self._profile(key, params, warm=True)

    def pending_for(self, prepare):
        """Collect only the unfinished plans used by this caption."""
        return self._collect(prepare)[1]

    def _collect(self, operation):
        keys = set()
        previous = self._tracked
        self._tracked = keys
        try:
            return operation(), keys
        finally:
            self._tracked = previous

    def check(self, params):
        if self.unavailable is not None: raise self.unavailable
        key = (self.revision,'check:'+json.dumps(params,sort_keys=True,ensure_ascii=False))
        if key in self.cache:
            return self.cache[key]
        if key in self.failed:
            from renpylens_sdk.contracts import ServiceError
            raise ServiceError('FONT_ADAPTATION_UNAVAILABLE','Font adaptation is unavailable')
        if key not in self.pending:
            self.pending[key] = dict(params=deepcopy(params),phase='check_candidates')
            self._send(key,'check_candidates',params)
        self._track(key)
        return None

    def local_font(self, descriptor, game):
        key = (self.revision, 'local-font', game, json.dumps(descriptor, sort_keys=True))
        if key in self.cache:
            return self.cache[key]
        if key not in self.pending and key not in self.failed:
            self.pending[key] = dict(phase='local-font')
            self._background(key, 'local-font', lambda: (
                descriptor, self.fonts.prepare_materials([descriptor], game)))
        self._track(key)
        return None

    def _send(self, key, phase, params):
        def request():
            method = 'candidates' if phase == 'profile' else phase
            result = self.request('fonts.plan.'+method,params)
            if phase in ('profile','candidates','check_candidates') and (phase!='profile' or 'expires_at' in result):
                result = dict(result,materials=self.fonts.prepare_materials(result['candidates'],params.get('game_id','')))
            return result
        self._background(key,phase,request)

    def _background(self, key, phase, operation):
        def run():
            try:
                result = operation()
            except Exception as error:
                result = error
            self.completed.emit((key,phase,result))
        job = self.pending[key]
        pool = self.warming if job.get('warm') else self.pool
        job['future'] = pool.submit(run)

    def _complete(self, message):
        key,phase,result = message
        current = self.pending.get(key)
        if key[0] != self.revision or current is None or current['phase'] != phase:
            return
        if isinstance(result,Exception):
            self.pending.pop(key)
            if not isinstance(result, (BrokenProcessPool, TimeoutError, CancelledError)):
                self.failed.add(key)
            if getattr(result,'code',None) in ('SERVICE_UNAVAILABLE','FONT_ADAPTATION_UNAVAILABLE','PLUGIN_STOPPED'):
                self.unavailable = result
        elif phase == 'profile':
            self.pending.pop(key)
            if 'expires_at' not in result:
                self.reusable = False
            else:
                deadline = result['expires_at']
                try:
                    resolve = self.fonts.bind(self.fonts.registered_fonts(result['candidates'],result['materials']),
                                              result['candidates'],result['materials'])
                    if deadline is not None and monotonic() >= deadline:
                        self.failed.add(key)
                    else:
                        self.profiles[key] = deadline, resolve
                        if len(self.profiles) > self.MAX_PROFILES:
                            self.profiles.popitem(last=False)
                except Exception:
                    self.failed.add(key)
        elif phase in ('candidates','check_candidates'):
            try:
                fonts = self.fonts.registered_fonts(result['candidates'],result['materials'])
                candidates = result['candidates']
                def finish():
                    if phase == 'check_candidates':
                        chars = result['text']
                        facts = dict(text=chars,candidates=candidates,available=fonts[0] is not None,
                            coverage=self.fonts.material_coverage(result['materials'], list(chars)))
                        method = 'check'
                    else:
                        _,facts = self.fonts.facts(current['params'],candidates,fonts,result['materials'])
                        method = 'segments'
                    return self.request('fonts.plan.'+method,dict(stamp=result['stamp'],facts=facts))
                next_phase = 'check' if phase == 'check_candidates' else 'segments'
                current.update(fonts=fonts,phase=next_phase)
                self._background(key,next_phase,finish)
                return
            except Exception:
                self.pending.pop(key)
                self.failed.add(key)
        elif phase == 'segments':
            self.cache[key] = [dict(start=row['start'],end=row['end'],identity=row['identity'],
                font=current['fonts'][row['candidate']]) for row in result]
            self.pending.pop(key)
        else:
            if phase == 'local-font':
                descriptor, materials = result
                try:
                    result, = self.fonts.registered_fonts([descriptor], materials)
                except Exception:
                    self.pending.pop(key)
                    self.failed.add(key)
                    self._retry()
                    return
            if len(self.cache)>=512:
                self.cache.pop(next(iter(self.cache)))
            self.cache[key] = result
            self.pending.pop(key)
        self.redraw()
        self._retry()

    def run(self, operation, future):
        try:
            result, keys = self._collect(operation)
            if keys:
                self.waiting.append((operation,future,keys))
            else:
                future.set_result(result)
        except Exception as error:
            future.set_exception(error)

    def _retry(self):
        waiting,self.waiting = self.waiting,[]
        for operation,future,keys in waiting:
            if future.done():
                continue
            if keys.isdisjoint(self.pending):
                self.run(operation,future)
            else:
                self.waiting.append((operation,future,keys))
