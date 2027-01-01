"""Request admission, cancellation and transport retries, independent of providers."""
from collections import deque
from concurrent.futures import CancelledError
from contextlib import contextmanager, nullcontext
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from enum import IntEnum
import math
import re
import socket
import threading
from contextvars import ContextVar, copy_context
import time
import uuid
import httpx
from i18n import tr
from core import logging as journal
from core.game_submission import check_game_submission

def parse_retry_after(value):
    try:
        seconds = float(value)
    except (TypeError, ValueError):
        try:
            seconds = (parsedate_to_datetime(value) - datetime.now(timezone.utc)).total_seconds()
        except (ValueError, TypeError, OverflowError):
            return None
    return max(0, seconds) if math.isfinite(seconds) else None


class KeyExpiredError(Exception):
    """试用 Key 已过期"""
    pass


class RateLimitError(Exception):
    """内置通道请求受限，并提供适合直接展示给用户的中文提示。"""

    def __init__(self, limit_type="", current_limit=None, retry_after=None, *, reset_at='', local_block=False):
        self.limit_type = str(limit_type or "").strip().lower()
        self.current_limit = current_limit
        self.retry_after = retry_after
        self.reset_at, self.local_block = reset_at, local_block
        self.pause = self.limit_type == "daily_tokens"
        super().__init__(self._build_user_message())

    @classmethod
    def from_details(cls, details):
        details = details or {}
        error = cls(**{key:details[key] for key in
                      ('limit_type','current_limit','retry_after','reset_at','local_block') if key in details})
        error.status_code = details.get('status',429)
        return error

    def as_details(self):
        return {key:getattr(self,key) for key in
                ('limit_type','current_limit','retry_after','reset_at','local_block','pause')}

    def _retry_hint(self):
        if self.retry_after is not None:
            return tr("rate.wait_seconds", seconds=max(1,math.ceil(self.retry_after)))
        return tr("rate.wait_later")

    def _build_user_message(self):
        if self.limit_type == 'daily_tokens':
            return tr('rate.daily_tokens')
        retry_hint = self._retry_hint()
        if self.limit_type == "tokens":
            limit = self.current_limit or 5000
            return tr("rate.tokens", limit=limit, retry=retry_hint)
        if self.limit_type == "requests":
            limit = self.current_limit or 60
            return tr("rate.requests", limit=limit, retry=retry_hint)
        if self.limit_type == "max_parallel_requests":
            limit = self.current_limit or 3
            return tr("rate.parallel", limit=limit, retry=retry_hint)
        return tr("rate.generic", retry=retry_hint)


class AdmissionState:
    """Coordinates request start times across foreground/background clients."""

    def __init__(self):
        self.lock = threading.RLock()
        self.condition = threading.Condition(self.lock)
        self.last_call_time = 0.0
        self.foreground_waiting = 0
        self.cooldown_until = 0.0
        self.cooldown_limit_type = ""
        self.cooldown_listeners = []
        self.active_requests = 0
        self.background_requests = 0
        self.reported_parallel_limit = None
        self.preemptible = {}
        self.waiters = {}

    def add_cooldown_listener(self, listener):
        with self.lock:
            if listener not in self.cooldown_listeners:
                self.cooldown_listeners.append(listener)

    def remove_cooldown_listener(self, listener):
        with self.lock:
            if listener in self.cooldown_listeners:
                self.cooldown_listeners.remove(listener)

    def set_cooldown(self, delay, limit_type=""):
        try:
            delay_val = float(delay)
        except (TypeError, ValueError, OverflowError):
            return
        if not math.isfinite(delay_val) or delay_val <= 0:
            return
        with self.lock:
            target = time.time() + delay_val
            if target > self.cooldown_until:
                self.cooldown_until = target
                self.cooldown_limit_type = str(limit_type or "")
            remaining = max(0.0, self.cooldown_until - time.time())
            listeners = list(self.cooldown_listeners)
            self.condition.notify_all()
        for listener in listeners:
            try:
                listener(remaining, self.cooldown_limit_type)
            except Exception:
                pass

    def notify_cooldown_tick(self, remaining=None, limit_type=None):
        listeners = []
        with self.lock:
            if remaining is None:
                remaining = max(0.0, self.cooldown_until - time.time())
            if limit_type is None:
                limit_type = self.cooldown_limit_type
            listeners = list(self.cooldown_listeners)
        for listener in listeners:
            try:
                listener(remaining, limit_type)
            except Exception:
                pass

    def cooldown_info(self):
        with self.lock:
            remaining = max(0.0, self.cooldown_until - time.time())
            if remaining <= 0:
                return None
            return {
                "remaining": remaining,
                "delay_seconds": max(1, int(math.ceil(remaining))),
                "limit_type": self.cooldown_limit_type,
                "active": True,
                "is_cooldown": True,
            }


class RequestQuota:
    """One task budget shared by clients across independent provider connections."""

    def __init__(self, rpm, foreground_pending):
        self.lock = threading.RLock()
        self.id = uuid.uuid4().hex
        self.interval = 60 / max(1, rpm)
        self.last_call_time = 0.0
        self.foreground_pending = foreground_pending
        self.stopped = threading.Event()
        self.requests = 0
        self.plugin_requests = 0
        self.splits = 0
        self.recoveries = 0


def translation_error_kind(error):
    from renpylens_sdk.contracts import ServiceError
    if isinstance(error, ServiceError): return error.code
    if isinstance(error, RateLimitError):
        return "daily_quota" if error.limit_type == 'daily_tokens' else "rate_limit"
    if isinstance(error, httpx.HTTPStatusError):
        status = error.response.status_code
        if status == 429:
            return "rate_limit"
        if status == 413:
            return "too_large"
        if status in (400, 422):
            try:
                detail = error.response.json().get("error", {})
                if isinstance(detail, dict) and any(detail.get(key) in (
                    "context_length_exceeded", "max_tokens_exceeded", "prompt_too_long",
                ) for key in ("code", "type")):
                    return "too_large"
            except (ValueError, AttributeError):
                pass
        return "transient" if status in (408, 504) or status >= 500 else "permanent"
    if isinstance(error, (httpx.InvalidURL, httpx.UnsupportedProtocol)):
        return "permanent"
    if isinstance(error, (httpx.RequestError, ConnectionError, TimeoutError)):
        return "transient"
    return "permanent"


def retry_delay(error, default=0):
    from renpylens_sdk.contracts import ServiceError
    value = (error.details or {}).get('retry_after') if isinstance(error,ServiceError) else getattr(error,'retry_after',None)
    if value is not None: return value
    if isinstance(error, httpx.HTTPStatusError):
        delay = parse_retry_after(error.response.headers.get("Retry-After", ""))
        if delay is not None:
            return delay
    return default


def _shares_background_cooldown(error, retry_after):
    limit_type = getattr(error, 'limit_type', '')
    if limit_type == 'max_parallel_requests':
        return False
    if limit_type in ('tokens', 'requests', 'daily_tokens'):
        return True
    if isinstance(error, httpx.HTTPStatusError) and error.response.status_code == 429:
        scope = error.response.headers.get('x-ratelimit-scope')
        if scope is not None:
            return scope.strip().lower() in ('account', 'global')
        return retry_after is not None and retry_after > 0
    return False


def pause_on_error(error):
    from renpylens_sdk.contracts import ServiceError
    return bool(getattr(error,'pause',False) or isinstance(error,KeyExpiredError)
        or isinstance(error,httpx.HTTPStatusError) and error.response.status_code in (401,403)
        or isinstance(error,ServiceError) and (error.code == 'key_expired' or (error.details or {}).get('pause',False)))


_BULK_PURPOSES = frozenset(('bulk', 'offline_bulk'))
_PREFETCH_PURPOSES = frozenset(('prefetch', 'linear_prefetch', 'branch_prefetch'))


class RequestPriority(IntEnum):
    CURRENT_DIALOGUE = 0
    CURRENT_INTERFACE = 1
    REUSABLE_INFLIGHT = 2
    PREFETCH = 3
    OFFLINE_BULK = 4


class RequestPreempted(CancelledError):
    """A sent request yielded its destination slot to a current page."""


def request_preempted(error):
    while error is not None:
        if isinstance(error, RequestPreempted):
            return True
        error = error.__cause__
    return False


def request_priority(purpose, priority):
    if purpose in _BULK_PURPOSES:
        return RequestPriority.OFFLINE_BULK
    if purpose == 'reusable_inflight':
        return RequestPriority.REUSABLE_INFLIGHT
    if purpose in _PREFETCH_PURPOSES or priority == 'background':
        return RequestPriority.PREFETCH
    if purpose in ('realtime', 'retranslate', 'current_dialogue', 'choices'):
        return RequestPriority.CURRENT_DIALOGUE
    return RequestPriority.CURRENT_INTERFACE


@dataclass
class RequestOptions:
    admission: AdmissionState = field(default_factory=AdmissionState)
    priority: str = "foreground"
    quota: RequestQuota | None = None
    cancel_event: threading.Event | None = None
    purpose: str = "realtime"
    provider_id: str = ""
    plugin_registry: object | None = None
    batch_service: object | None = None
    delegation_batch_service: object | None = None
    builtin_key_resolver: object | None = None
    builtin_credential_resolver: object | None = None
    builtin_credential_revision: object | None = None
    builtin_quota_probe: str = ''
    builtin_channel: object | None = None
    names_policy: object | None = None

    def __post_init__(self):
        if self.purpose in _PREFETCH_PURPOSES or self.purpose in _BULK_PURPOSES:
            self.priority = 'background'


admission_relevant = ContextVar('admission_relevant', default=None)
admission_priority = ContextVar('admission_priority', default=None)
request_reasoning = ContextVar('request_reasoning', default=None)


DEFAULT_REASONING_MIN_AHEAD = 4


@contextmanager
def recovery_reasoning(recovery):
    reasoning = request_reasoning.get()
    if not recovery or reasoning is None:
        yield
        return

    def select():
        state = reasoning()  # Read the current buffer at request admission.
        if state.get('effort') == 'off':
            return {**state, 'effort': 'low', 'reason': 'recovery_escalation'}
        return state

    token = request_reasoning.set(select)
    try:
        yield
    finally:
        request_reasoning.reset(token)


def buffered_reasoning(routes, ready, *, min_ahead=DEFAULT_REASONING_MIN_AHEAD):
    """Count only contiguous completed dialogue on each possible route."""
    counts = []
    for route in routes:
        count = 0
        for row in route:
            if row.get('draft') or not ready(row):
                break
            if row.get('entry_type', 'dialogue') == 'dialogue':
                count += 1
            if count >= min_ahead:
                break
        counts.append(count)
    ahead = min(counts, default=0)
    ready_ahead = bool(routes) and ahead >= min_ahead
    return dict(effort='low' if ready_ahead else 'off', cached_ahead=ahead,
                reason='buffer_ready' if ready_ahead else 'buffer_low')


class ReasoningPaceTracker:
    """Downgrade speculative low-thinking requests during fast clicking or cancel cooldown."""

    FAST_PACE_MIN_INTERVALS = 2
    FAST_PACE_WINDOW = 3
    FAST_PACE_AVG_SECONDS = 1.8
    FAST_PACE_DWELL_SECONDS = 2.0
    CANCEL_COOLDOWN_SECONDS = 20.0

    def __init__(self, *, clock=time.monotonic):
        self._clock = clock
        self._lock = threading.RLock()
        self._stream_key = None
        self._last_page = None
        self._turn_times = deque(maxlen=self.FAST_PACE_WINDOW + 1)
        self._cancel_backoff_until = None

    def _now(self, now=None):
        return float(self._clock() if now is None else now)

    def reset(self):
        with self._lock:
            self._stream_key = None
            self._last_page = None
            self._turn_times.clear()
            self._cancel_backoff_until = None

    def record_page_turn(self, session_id, graph_id, state_version, *, now=None):
        page = (session_id, graph_id, state_version)
        stream = (session_id, graph_id)
        with self._lock:
            if page == self._last_page:
                return False
            current = self._now(now)
            if stream != self._stream_key:
                self._stream_key = stream
                self._turn_times.clear()
            self._last_page = page
            self._turn_times.append(current)
            return True

    def record_thinking_cancelled(self, *, now=None, cooldown_seconds=CANCEL_COOLDOWN_SECONDS):
        duration = float(cooldown_seconds)
        if not math.isfinite(duration) or duration <= 0:
            return
        with self._lock:
            until = self._now(now) + duration
            if self._cancel_backoff_until is None or until > self._cancel_backoff_until:
                self._cancel_backoff_until = until

    def _cancel_backoff_locked(self, current):
        return self._cancel_backoff_until is not None and current < self._cancel_backoff_until

    def _fast_pace_locked(self, current):
        if len(self._turn_times) < self.FAST_PACE_MIN_INTERVALS + 1:
            return False
        if current - self._turn_times[-1] >= self.FAST_PACE_DWELL_SECONDS:
            return False
        times = tuple(self._turn_times)
        intervals = [max(0.0, b - a) for a, b in zip(times, times[1:])]
        return (sum(intervals) / len(intervals)) < self.FAST_PACE_AVG_SECONDS

    def cancel_backoff_active(self, *, now=None):
        with self._lock:
            return self._cancel_backoff_locked(self._now(now))

    def fast_pace_active(self, *, now=None):
        with self._lock:
            return self._fast_pace_locked(self._now(now))

    def apply(self, state, *, now=None):
        if state.get('effort') != 'low':
            return state
        with self._lock:
            current = self._now(now)
            if self._cancel_backoff_locked(current):
                return {**state, 'effort': 'off', 'reason': 'cancel_backoff'}
            if self._fast_pace_locked(current):
                return {**state, 'effort': 'off', 'reason': 'fast_pace'}
        return state

    def evaluate(self, routes, ready, *, now=None, min_ahead=DEFAULT_REASONING_MIN_AHEAD):
        return self.apply(buffered_reasoning(routes, ready, min_ahead=min_ahead), now=now)
transport_admitted = ContextVar('transport_admitted', default=None)
admission_cooldown = ContextVar('admission_cooldown', default=None)
retry_visible_rate_limit = ContextVar('retry_visible_rate_limit', default=False)
retranslation_transport = ContextVar('retranslation_transport', default=False)


@dataclass
class _AttemptTiming:
    stage: str = 'queued'
    admission: float | None = None
    dispatched: float | None = None
    first_content_ms: int | None = None

    def waiting(self):
        if self.admission is None or self.stage != 'admit':
            self.admission = time.perf_counter()
        self.stage = 'admit'

    def admitted(self):
        self.dispatched = time.perf_counter()
        self.stage = 'headers'
        self.first_content_ms = None
        return round((self.dispatched - self.admission) * 1000)


_attempt = ContextVar('host_request_timing', default=None)


@contextmanager
def _observe_attempt():
    timing = _AttemptTiming()
    token = _attempt.set(timing)
    try:
        yield timing
    except CancelledError as error:
        error.cancel_stage = timing.stage
        details = {'cancel_stage': timing.stage}
        if timing.stage == 'admit':
            details['admit_wait_ms'] = round((time.perf_counter()-timing.admission)*1000)
        journal.emit('translation', 'translation.transport_cancelled', **details)
        raise
    finally:
        _attempt.reset(token)


class RequestPolicy:
    def __init__(self, options=None):
        self.options = options or RequestOptions()

    def _priority(self):
        return admission_priority.get() or (lambda: request_priority(self.options.purpose, self.options.priority))

    @staticmethod
    def received_headers():
        timing = _attempt.get()
        if timing:
            timing.stage = 'stream'

    @staticmethod
    def received_content(content):
        timing = _attempt.get()
        if timing and timing.dispatched is not None and timing.first_content_ms is None and isinstance(content, str) and content:
            timing.stage = 'stream'
            timing.first_content_ms = round((time.perf_counter()-timing.dispatched)*1000)
            journal.emit('translation', 'translation.first_content', first_content_ms=timing.first_content_ms,
                         monotonic_ms=round(time.perf_counter()*1000))

    def check_cancelled(self):
        from renpylens_sdk.contracts import call_cancelled
        request = call_cancelled.get()
        if ((self.options.cancel_event is not None and self.options.cancel_event.is_set()) or
                (request is not None and request.is_set()) or
                (self.options.quota is not None and self.options.quota.stopped.is_set())):
            raise CancelledError("Translation cancelled")

    def pause(self, seconds):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            self.check_cancelled()
            check_game_submission()
            remaining = min(.05, deadline - time.monotonic())
            if self.options.cancel_event is None:
                time.sleep(max(0, remaining))
            else:
                self.options.cancel_event.wait(max(0, remaining))
        self.check_cancelled()
        check_game_submission()

    async def await_transport(self, operation):
        import asyncio
        task = asyncio.create_task(operation())
        try:
            while not task.done():
                await asyncio.wait((task,), timeout=.05)
                self.check_cancelled()
            return task.result()
        finally:
            if not task.done():
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)

    @contextmanager
    def cancel_stream(self, response):
        """Interrupt a cancelled HTTP response once its connection is available."""
        from renpylens_sdk.contracts import call_cancelled, CancellationSignal
        request = call_cancelled.get()
        if request is None:
            yield
            return
        cancel = CancellationSignal(request, self.options.cancel_event)
        finished = threading.Event()
        def watch():
            while not finished.wait(.05):
                if cancel.is_set() and not response.is_closed:
                    stream = response.extensions.get('network_stream')
                    connection = stream.get_extra_info('socket') if stream else None
                    if connection:
                        try:
                            connection.shutdown(socket.SHUT_RDWR)
                        except OSError:
                            pass
                    response.close()
                    return
        thread = threading.Thread(target=copy_context().run, args=(watch,), daemon=True,
                                  name='translation-stream-cancel')
        thread.start()
        try:
            yield
        finally:
            finished.set()
            thread.join()
            self.check_cancelled()

    def check_admission(self):
        self.check_cancelled()
        check_game_submission()
        relevant = admission_relevant.get()
        if relevant is not None and not relevant():
            raise CancelledError("Page changed before transport admission")

    @contextmanager
    def inflight(self, maximum, *, use_reported_limit=False, min_interval=0):
        """Reserve capacity at the instant the destination can accept the request."""
        state = self.options.admission
        priority = self._priority()
        from renpylens_sdk.contracts import CancellationSignal, call_cancelled
        interrupt = threading.Event()
        acquired = False
        background = False

        def limit_for_destination():
            return min(maximum, state.reported_parallel_limit or maximum) if use_reported_limit else maximum

        def has_capacity(rank):
            limit = limit_for_destination()
            if state.active_requests >= limit:
                return False
            return (rank <= RequestPriority.CURRENT_INTERFACE
                    or sum(active() > RequestPriority.CURRENT_INTERFACE for active in state.preemptible.values())
                    < max(1, limit - 1))

        def preempt(rank):
            limit = limit_for_destination()
            if rank > RequestPriority.CURRENT_INTERFACE or state.active_requests < limit:
                return
            victims = [(active(), event) for event, active in state.preemptible.items()]
            for active_rank, event in sorted(victims, key=lambda pair: pair[0], reverse=True):
                if active_rank >= RequestPriority.REUSABLE_INFLIGHT and (
                        limit == 1 or active_rank == RequestPriority.REUSABLE_INFLIGHT):
                    event.set()
                    break

        def take_slot():
            nonlocal acquired, background
            background = priority() >= RequestPriority.PREFETCH
            state.active_requests += 1
            state.background_requests += int(background)
            state.preemptible[interrupt] = priority
            acquired = True

        try:
            self._admit(min_interval, 'http', priority, has_capacity, take_slot, preempt)
            owner = call_cancelled.get()
            token = call_cancelled.set(CancellationSignal(owner, interrupt))
            try:
                yield
            except CancelledError as error:
                if interrupt.is_set() and not CancellationSignal(owner, self.options.cancel_event).is_set():
                    raise RequestPreempted('Translation yielded to the current page') from error
                raise
            finally:
                call_cancelled.reset(token)
        finally:
            if acquired:
                with state.condition:
                    state.preemptible.pop(interrupt)
                    state.active_requests -= 1
                    state.background_requests -= int(background)
                    state.condition.notify_all()

    def admit(self, min_interval=None, *, request_kind="http"):
        if min_interval is None:
            min_interval = .5 if self.options.priority == 'background' else 0
        self._admit(min_interval, request_kind, self._priority())

    def _admit(self, min_interval, request_kind, priority, has_capacity=None, take_slot=None, preempt=None):
        state = self.options.admission
        foreground = priority() <= RequestPriority.CURRENT_INTERFACE
        bulk = self.options.quota
        timing = _attempt.get()
        if timing:
            timing.waiting()
        waiting = ''
        wait_feedback = admission_cooldown.get()
        reported_seconds = 0
        queued = time.monotonic()
        ticket = object()

        def delay_for(now):
            interval = min_interval() if callable(min_interval) else min_interval
            return max(interval - (now - state.last_call_time), state.cooldown_until - now)

        def turn(now, age_now):
            rank = priority()
            remaining = delay_for(now)
            if bulk is not None:
                remaining = max(remaining, bulk.interval - (now - bulk.last_call_time))
            if remaining > 0 or (has_capacity and not has_capacity(rank)):
                return None
            if bulk is not None and bulk.foreground_pending.is_set() and age_now - queued < 2:
                return None
            # Give a ready request eventual service under a sustained load.
            return max(0, rank - int((age_now - queued) / 2)), queued

        with state.condition:
            state.waiters[ticket] = turn
            state.foreground_waiting += int(foreground)
        try:
            while True:
                with state.condition:
                    self.check_admission()
                    now, age_now = time.time(), time.monotonic()
                    remaining = delay_for(now)
                    with bulk.lock if bulk is not None else nullcontext():
                        if bulk is not None:
                            remaining = max(remaining, bulk.interval - (now - bulk.last_call_time))
                        reason = 'rate_limit' if remaining > 0 else ''
                        if not reason and has_capacity and not has_capacity(priority()):
                            preempt(priority())
                            reason = 'parallel_limit'
                        if not reason:
                            order = turn(now, age_now)
                            if order is None or any((other := ready(now, age_now)) is not None and other < order
                                    for key, ready in state.waiters.items() if key is not ticket):
                                reason = 'foreground_priority'
                        if not reason:
                            claim = transport_admitted.get()
                            if claim is not None and not claim():
                                raise CancelledError('Translation request ownership changed')
                            check_game_submission()
                            if take_slot is not None:
                                take_slot()
                            del state.waiters[ticket]
                            state.last_call_time = time.time()
                            if bulk is not None:
                                bulk.last_call_time = state.last_call_time
                                if request_kind == "http": bulk.requests += 1
                                else: bulk.plugin_requests += 1
                    if not reason:
                        admit_ms = timing.admitted() if timing else None
                        if request_kind == "plugin" and timing:
                            journal.emit('translation', 'translation.plugin_admitted', admit_wait_ms=admit_ms)
                        if request_kind == "http":
                            journal.stage('http', event="translation.http_attempt",
                                          **({'admit_wait_ms': admit_ms} if admit_ms is not None else {}))
                    elif waiting != reason:
                        journal.stage('admission', event='translation.waiting', reason=reason,
                                      delay_seconds=round(max(remaining, 0), 2), active_requests=state.active_requests)
                        waiting = reason
                    cooldown = state.cooldown_until - time.time()
                    seconds = max(0, math.ceil(cooldown))
                    update_feedback = wait_feedback is not None and seconds != reported_seconds
                    if reason and not update_feedback:
                        state.condition.wait(timeout=min(remaining, .05) if remaining > 0 else .05)
                if update_feedback:
                    reported_seconds = seconds
                    wait_feedback(seconds)
                    if reason and seconds:
                        with state.condition:
                            until = max(0.0, state.cooldown_until - time.time())
                            state.condition.wait(timeout=min(until, .05))
                if seconds or not reason and waiting:
                    state.notify_cooldown_tick()
                if not reason:
                    return
        finally:
            with state.condition:
                state.waiters.pop(ticket, None)
                state.foreground_waiting -= int(foreground)
                state.condition.notify_all()

    def run(self, operation, *, attempts=3, timing=None):
        """Only this boundary retries transport errors; format recovery is separate."""
        parent = journal.context_fields().get("request_id", "")
        for attempt in range(attempts):
            with journal.scope(request_id=uuid.uuid4().hex, parent_request_id=parent, attempt=attempt+1), _observe_attempt():
                self.check_cancelled()
                check_game_submission()
                started = time.monotonic()
                try:
                    result = operation()
                    self.received_content(result)
                    journal.stage('http_returned', event="translation.http_completed", attempt=attempt + 1,
                                 duration_ms=round((time.monotonic() - started) * 1000), timing=timing() if timing else {})
                    return result
                except CancelledError:
                    raise
                except Exception as error:
                    self.check_cancelled()
                    kind = translation_error_kind(error)
                    local_delay = None
                    if kind == "rate_limit":
                        retry_after = retry_delay(error, None)
                        delay = retry_after if retry_after is not None else 2 ** attempt
                        if (getattr(error,'limit_type','') == 'max_parallel_requests'
                                and type(error.current_limit) is int and error.current_limit > 0):
                            state = self.options.admission
                            with state.condition:
                                state.reported_parallel_limit = error.current_limit
                                state.condition.notify_all()
                        journal.emit("translation", "translation.rate_limited", level="WARNING", delay_seconds=delay,
                                     limit_type=getattr(error,'limit_type',''), current_limit=getattr(error,'current_limit',None))
                        limit_type = getattr(error, 'limit_type', '')
                        if self.options.priority == 'background' and not _shares_background_cooldown(error, retry_after):
                            local_delay = delay
                        else:
                            self.options.admission.set_cooldown(delay, limit_type)
                        if isinstance(error, RateLimitError) and self.options.quota is None:
                            if not (retry_visible_rate_limit.get() and self.options.purpose == 'realtime'
                                    and self.options.priority == 'foreground' and error.limit_type in ('tokens', 'requests')):
                                raise
                    if kind not in ("transient", "rate_limit") or attempt + 1 >= attempts:
                        raise
                    journal.stage('retry',event="translation.retry", level="WARNING", attempt=attempt + 1, reason=kind)
                    if local_delay is not None:
                        self.pause(local_delay)
                    elif kind != "rate_limit":
                        self.pause(2 ** attempt)
