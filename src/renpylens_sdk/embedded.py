"""Optional native presenter client; host callers never coordinate game text."""
import threading
import uuid
from copy import deepcopy
from .contracts import CancellationSignal, ServiceError, call_cancelled
from .feature_access import feature_cleanup


class EmbeddedClient:
    def __init__(self, service, ordinary):
        self.service,self.ordinary = service,ordinary
        self.revision = uuid.uuid4().hex
        self.stopped = threading.Event()
        self.state_lock = threading.Lock()
        self.last_state = None

    @classmethod
    def from_context(cls, context, ordinary):
        client = cls(context.require('presentation.embedded'),ordinary)
        context.subscribe('services.providers_changed',lambda event:
            client.invalidate() if event['service']=='presentation.embedded' else None)
        context.defer(client.invalidate)
        return client

    @property
    def available(self): return bool(self.service.providers())

    def invalidate(self):
        self.stopped.set()
        self.stopped = threading.Event()
        self.revision = uuid.uuid4().hex

    def snapshot(self):
        try: return self.public_state(self.service.call('snapshot',{}))
        except ServiceError as error:
            if error.code in ('SERVICE_UNAVAILABLE','PLUGIN_STOPPED','CANCELLED'):
                return self.fallback(error)
            raise

    def observe(self, state):
        if isinstance(state,dict) and 'mode' in state:
            with self.state_lock:
                self.last_state = deepcopy(state)

    def public_state(self, state):
        self.observe(state)
        if isinstance(state,dict) and 'available' in state:
            return {**state,'available':state['available'] and self.available}
        return state

    def fallback(self, error=None):
        ordinary = self.ordinary()
        with self.state_lock:
            state = deepcopy(self.last_state) if self.last_state and self.last_state['game_id'] == ordinary['game_id'] else dict(ordinary)
        state['available'] = False
        if 'preferred_mode' in ordinary:state['preferred_mode'] = ordinary['preferred_mode']
        if error is not None and state['mode'] != 'overlay':
            state['error'] = state.get('error') or str(error)
            state['overlay_fallback'] = True
        return state

    def lease_fallback(self):
        """Expose fallback without waiting on the presentation worker."""
        return {**self.fallback(), 'switching':False, 'error':'lease-unconfirmed', 'overlay_fallback':True}

    def notify(self, method, params=None):
        params = params or {}
        cleanup = feature_cleanup('presentation.embedded',method,params)
        if not cleanup and not self.available:return
        stopped = self.stopped
        try:
            if method == 'refresh':
                self.service.call(method, params, cancel=CancellationSignal(stopped, call_cancelled.get()))
            else:
                self.service.call(method, params)
        except ServiceError as error:
            cancelled=call_cancelled.get()
            if error.code in ('SERVICE_UNAVAILABLE','PLUGIN_STOPPED','CANCELLED') and (
                    cleanup or cancelled is not None and cancelled.is_set()):
                return
            raise

    def operation(self, action, **params):
        cleanup = feature_cleanup('presentation.embedded','operation.start',dict(action=action,**params))
        if not cleanup and not self.available:
            raise ServiceError('PRESENTATION_UNAVAILABLE','Embedded translation is unavailable')
        revision,stopped = self.revision,self.stopped
        cancellation = CancellationSignal() if cleanup else CancellationSignal(stopped,call_cancelled.get())
        try:opened = self.service.call('operation.start',dict(action=action,**params),cancel=cancellation)
        except ServiceError as error:
            if (action == 'invalidate' and error.code in ('SERVICE_UNAVAILABLE','PLUGIN_STOPPED','CANCELLED')
                    and not (params.get('restore',True) and self.fallback()['mode'] == 'embedded')):
                return None
            raise
        finished = False
        try:
            while True:
                result = self.service.call('operation.poll',opened,cancel=cancellation)
                if result['done']:
                    finished = True
                    if result['error']:
                        error = result['error']
                        raise ServiceError(error['code'],error['message'],error.get('details'))
                    return self.public_state(result['result'])
                if cancellation.is_set(): raise ServiceError('CANCELLED','Presentation operation cancelled')
                stopped.wait(.01)
        finally:
            if not finished and revision == self.revision and not stopped.is_set():
                try: self.service.call('operation.cancel',opened)
                except ServiceError: pass
