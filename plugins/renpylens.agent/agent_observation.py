"""Bounded in-process observation; publishers never run client or I/O work."""
from collections import deque
from copy import deepcopy
from threading import Condition, Thread
from time import monotonic
import secrets

from renpylens_sdk.contracts import ServiceError


TEXT_FIELDS = {'game_id': 256, 'display_id': 512, 'kind': 128, 'state': 128,
               'reason': 256, 'source': 32768, 'translation': 32768,
               'speaker': 1024, 'target_lang': 128, 'origin': 128}


def capture_text(event):
    """Small owned envelope: no metadata references, encoding, or serialization.

    A 32K character envelope bounds both ingress retention and response size.
    Oversize observations report a gap rather than silently truncating text.
    """
    if not isinstance(event, dict):
        return None
    size = 0
    result = {}
    for key, maximum in TEXT_FIELDS.items():
        value = event.get(key)
        if isinstance(value, str):
            size += len(value)
            if len(value) > maximum or size > 32768:
                return None
            result[key] = value
    sequence = event.get('sequence')
    if type(sequence) is int and 0 <= sequence <= 9007199254740991:
        result['sequence'] = sequence
    choices = event.get('choices', [])
    if not isinstance(choices, (tuple, list)) or len(choices) > 100:
        return None
    result['choices'] = []
    for choice in choices:
        if not isinstance(choice, dict) or not isinstance(choice.get('source'), str):
            return None
        row = {'source': choice['source']}
        if isinstance(choice.get('translation'), str):
            row['translation'] = choice['translation']
        size += sum(len(value) for value in row.values())
        if size > 32768:
            return None
        result['choices'].append(row)
    # Six bytes also covers JSON escaping of control characters. This bound
    # lets wait() respect the transport response limit without serializing.
    return result, 6 * size + 4096


def project_text(event):
    captured = capture_text(event)
    if captured is None:
        return {'status': 'incomplete'}
    result, _ = captured
    if not result.get('game_id'):
        result.pop('game_id', None)
    result['status'] = 'available' if result.get('source') or result['choices'] else 'not_observed'
    return result


class AgentObservation:
    MAX_EVENTS = 256
    MAX_BYTES = 2 * 1024 * 1024
    # The latest snapshot can outlive its ring slot during ingress overflow.
    # Reserve one maximum envelope, including it in both hard bounds.
    _QUEUE_EVENTS = MAX_EVENTS - 1
    _QUEUE_BYTES = MAX_BYTES - (6 * 32768 + 4096)

    def __init__(self):
        self.instance_id = secrets.token_urlsafe(18)
        self.generation = 0
        self.sequence = 0
        self._condition = Condition()
        self._pending = deque()
        self._ring = deque()
        self._bytes = 0
        self._lost = 0
        self._current = None
        self._inflight = False
        self._closed = False
        self._worker = Thread(target=self._consume, name='agent-observation', daemon=True)
        self._worker.start()

    def _cursor(self, sequence=None):
        return f'{self.instance_id}.{self.generation}.{self.sequence if sequence is None else sequence}'

    @property
    def session_ref(self):
        with self._condition:
            return f'{self.instance_id}.{self.generation}'

    def publish(self, event):
        with self._condition:
            generation = self.generation
        captured = capture_text(event)
        with self._condition:
            if self._closed or generation != self.generation:
                return
            self.sequence += 1
            if captured is None:
                self._lost = self.sequence
            else:
                payload, size = captured
                while (len(self._pending) + len(self._ring) + int(self._inflight) >= self._QUEUE_EVENTS or
                       self._bytes + size > self._QUEUE_BYTES):
                    if self._ring:
                        sequence, _, removed = self._ring.popleft()
                    else:
                        _, sequence, _, removed = self._pending.popleft()
                    self._bytes -= removed
                    self._lost = max(self._lost, sequence)
                self._pending.append((self.generation, self.sequence, payload, size))
                self._bytes += size
            self._condition.notify_all()

    def _consume(self):
        while True:
            with self._condition:
                self._condition.wait_for(lambda: self._closed or self._pending)
                if self._closed:
                    return
                generation, sequence, event, size = self._pending.popleft()
                self._inflight = True
            payload = project_text(event)
            with self._condition:
                if self._closed or generation != self.generation:
                    continue
                self._inflight = False
                payload.update(cursor=self._cursor(sequence), session_ref=self.session_ref)
                self._current = payload
                self._ring.append((sequence, payload, size))
                self._condition.notify_all()

    def current(self):
        with self._condition:
            # A processed boundary deliberately excludes pending observations:
            # wait(after=cursor) will subsequently deliver every pending change.
            result = self._current if self._current else {
                'status': 'not_observed', 'cursor': self._cursor(0), 'session_ref': self.session_ref}
        return deepcopy(result)

    def current_cursor(self):
        return self.current()['cursor']

    def reset(self, reason=None):
        with self._condition:
            self.generation += 1
            self.sequence = self._bytes = self._lost = 0
            self._ring.clear()
            self._pending.clear()
            self._current = None
            self._inflight = False
            self._condition.notify_all()

    def wait(self, after=None, timeout_ms=15000, limit=32, cancel_event=None):
        # Client-owned copies are made after releasing the publisher's lock.
        result = self._wait(after, timeout_ms, limit, cancel_event)
        return deepcopy(result)

    def _wait(self, after, timeout_ms, limit, cancel_event):
        if (type(timeout_ms) is not int or not 100 <= timeout_ms <= 30000 or
                type(limit) is not int or not 1 <= limit <= 64):
            raise ServiceError('INVALID_ARGUMENT', '')
        deadline = monotonic() + timeout_ms / 1000
        with self._condition:
            after = self._cursor() if after is None or after == '' else after
            try:
                instance, generation, sequence = after.split('.')
                generation, sequence = int(generation), int(sequence)
            except (ValueError, AttributeError):
                instance, generation, sequence = '', -1, -1
            while True:
                if cancel_event is not None and cancel_event.is_set():
                    raise ServiceError('CANCELLED', '')
                result = {'events': [], 'cursor': self._cursor(), 'gap': False, 'reset': False}
                if self._closed or instance != self.instance_id or generation != self.generation or sequence < 0 or sequence > self.sequence:
                    return dict(result, status='stale', gap=True, reset=True)
                if sequence < self._lost:
                    return dict(result, status='incomplete', gap=True)
                events, response_bytes = [], 0
                for seq, payload, size in self._ring:
                    if seq <= sequence:
                        continue
                    if len(events) == limit or response_bytes + size > 220000:
                        break
                    events.append(payload)
                    response_bytes += size
                if events:
                    return dict(result, status='available', events=events, cursor=events[-1]['cursor'])
                remaining = deadline - monotonic()
                if remaining <= 0:
                    # Do not skip accepted events still being projected.
                    return dict(result, status='timeout', cursor=after)
                self._condition.wait(min(remaining, .05))

    def close(self):
        with self._condition:
            self._closed = True
            self.reset('closed')
        self._worker.join(timeout=2)
