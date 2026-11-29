"""Generation-bound client for optional native font plans. No font policy."""
import threading
import uuid
from .contracts import CancellationSignal, ServiceError, call_cancelled


def checked_font_facts(params, *, check=False):
    """Validate dimensions and a full ordered partition before native selection."""
    candidates,text,coverage = params['candidates'],params['text'],params['coverage']
    fragments = list(range(len(text))) if check else params['fragments']
    if not candidates or len(coverage) != len(fragments) or any(len(row) != len(candidates) for row in coverage):
        raise ServiceError('INVALID_ARGUMENT','Font coverage dimensions do not match')
    if not check:
        previous = 0
        for start,end in fragments:
            if start != previous or end <= start or end > len(text):
                raise ServiceError('INVALID_ARGUMENT','Font fragments must partition the text')
            previous = end
        if previous != len(text):
            raise ServiceError('INVALID_ARGUMENT','Font fragments must cover the text')
    return params


def checked_font_segments(rows, facts):
    """Reject invalid binary output before Qt dereferences a font index."""
    previous = 0
    boundaries = {point for fragment in facts['fragments'] for point in fragment}
    for row in rows:
        index,start,end = row['candidate'],row['start'],row['end']
        if (index < 0 or index >= len(facts['candidates']) or row['identity'] != facts['candidates'][index]['id']
                or start != previous or end <= start or end > len(facts['text'])
                or start not in boundaries or end not in boundaries):
            raise ServiceError('INVALID_ARGUMENT','Invalid native font range')
        previous = end
    if previous != len(facts['text']):
        raise ServiceError('INVALID_ARGUMENT','Native font ranges must cover the text')
    return rows


class FontPolicy:
    def __init__(self, service=None):
        self.service = service
        self.lock = threading.RLock()
        self.revision = uuid.uuid4().hex
        self.stopped = threading.Event()
        self.failure = None

    @classmethod
    def from_context(cls, context):
        policy = cls(context.require('fonts.adaptation'))
        context.subscribe('services.providers_changed', lambda event:
            policy.invalidate() if event['service'] == 'fonts.adaptation' else None)
        context.defer(policy.invalidate)
        return policy

    @property
    def available(self):
        return self.failure is None and self.service is not None and bool(self.service.providers())

    def capture(self):
        with self.lock:
            return self.revision,self.stopped

    def current(self, token):
        return token[0] == self.revision and not token[1].is_set()

    def invalidate(self):
        with self.lock:
            self.stopped.set()
            self.stopped = threading.Event()
            self.revision = uuid.uuid4().hex
            self.failure = None

    def call(self, method, params, *, token=None):
        token = token or self.capture()
        if not self.current(token) or not self.available:
            raise ServiceError('FONT_ADAPTATION_UNAVAILABLE','Font adaptation is unavailable')
        try:
            result = self.service.call(method,params,cancel=CancellationSignal(token[1],call_cancelled.get()))
        except ServiceError as error:
            if error.code != 'CANCELLED':
                with self.lock:
                    if self.current(token):
                        self.failure = error.code
                        self.stopped.set()
            raise
        if not self.current(token):
            raise ServiceError('CANCELLED','Font adaptation provider changed')
        return result
