"""Optional automatic-name policy client; no discovery or merge algorithms."""
from contextlib import contextmanager
from dataclasses import asdict
from contextvars import ContextVar
import threading
import uuid

from .contracts import CancellationSignal, ServiceError, call_cancelled
from .translation_types import NameUpdate


class NamesPolicy:
    def __init__(self, service=None):
        self.service = service
        self.lock = threading.RLock()
        self.revision = uuid.uuid4().hex
        self.stopped = threading.Event()
        self._resources_stopped = threading.Event()
        self.failure = None
        self._request = ContextVar('automatic_names_request', default=None)

    @classmethod
    def from_context(cls, context):
        policy = cls(context.require('translation.names'))
        context.subscribe('services.providers_changed', lambda event:
            policy.invalidate() if event['service'] == 'translation.names' else None)
        context.defer(policy.invalidate)
        return policy

    @property
    def available(self):
        return self.failure is None and self.service is not None and bool(self.service.providers())

    def invalidate(self):
        with self.lock:
            self.stopped.set()
            self._resources_stopped.set()
            self.stopped = threading.Event()
            self._resources_stopped = threading.Event()
            self.revision = uuid.uuid4().hex
            self.failure = None

    def capture(self):
        with self.lock:
            return self.revision, self.stopped

    @contextmanager
    def request(self):
        existing = self._request.get()
        token = self._request.set(existing or self.capture())
        try:
            yield self.current(self._request.get()) and self.available
        finally:
            self._request.reset(token)

    def current(self, token):
        return token[0] == self.revision and not token[1].is_set()

    @contextmanager
    def guard(self, token):
        with self.lock:
            yield self.current(token)

    def call(self, method, params, *, token=None):
        token = token or self._request.get() or self.capture()
        if not self.current(token) or not self.available:
            return None
        try:
            result = self.service.call(method, params,
                cancel=CancellationSignal(token[1], call_cancelled.get()))
        except ServiceError as error:
            if error.code == 'CANCELLED' and self.current(token):
                raise
            with self.lock:
                if self.current(token):
                    self.failure = error.code
                    self.stopped.set()
            return None
        return result if self.current(token) else None

    def normalize(self, updates, request, accepted, *, token=None):
        result = self.call('normalize', dict(updates=[asdict(row) if isinstance(row, NameUpdate) else row
            for row in updates], request=asdict(request), accepted=sorted(accepted)), token=token)
        return [NameUpdate(**row) for row in result] if result is not None else []

    def static_scan(self, sources, kind, *, check=lambda:None, token=None, page_bytes=1024*1024):
        """Stream frozen source text and result JSON within the SDK frame budget."""
        import hashlib
        import json
        from .json_chunks import text_chunk
        token = token or self.capture()
        with self.lock:
            resources_stopped = self._resources_stopped
        opened = self.call('static.scan.begin', {'files':len(sources)}, token=token)
        if opened is None:
            return []
        handle = opened['handle']
        try:
            for index, source in enumerate(sources):
                text = source['text']
                digest = hashlib.sha256(text.encode('utf-8')).hexdigest()
                offset, first = 0, True
                while first or offset < len(text):
                    first = False
                    check()
                    chunk, end = text_chunk(text, offset, page_bytes)
                    self.call('static.scan.append', dict(handle=handle,file=index,name=source['name'],
                        offset=offset,length=len(text),sha256=digest,text=chunk), token=token)
                    if not self.current(token): return []
                    offset = end
            check()
            final = self.call('static.scan.finish', dict(handle=handle,kind=kind), token=token)
            if final is None: return []
            parts, offset = [], 0
            while True:
                check()
                part = self.call('static.scan.read', dict(handle=handle,offset=offset,max_bytes=page_bytes), token=token)
                if part is None: return []
                parts.append(part['text'])
                if part['done']: break
                if part['next'] <= offset:
                    raise ServiceError('INVALID_VALUE','Static scan did not advance')
                offset = part['next']
            result = json.loads(''.join(parts))
            if len(result) != final['count']:
                raise ServiceError('INVALID_VALUE','Static scan result count changed')
            return result
        finally:
            cancellation = call_cancelled.set(None)
            try:
                # A local request failure stops policy work, but its resource still
                # belongs to this generation. Lifecycle invalidation remains final.
                if token[0] == self.revision:
                    try:
                        self.service.call('static.scan.close', dict(handle=handle),cancel=resources_stopped)
                    except ServiceError:
                        pass  # Cleanup cannot replace the original result/failure.
            finally: call_cancelled.reset(cancellation)
