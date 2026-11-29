"""Request admission, cancellation and transport retries, independent of providers."""
from concurrent.futures import CancelledError
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import math
import re
import threading
from contextvars import ContextVar
import time
import uuid
import httpx
from i18n import tr
from core import logging as journal
from core.game_submission import check_game_submission, game_submission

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

    def __init__(self, limit_type="", current_limit=None, retry_after=None):
        self.limit_type = str(limit_type or "").strip().lower()
        self.current_limit = current_limit
        self.retry_after = retry_after
        self.pause = self.limit_type == "daily_tokens"
        super().__init__(self._build_user_message())

    @classmethod
    def from_response(cls, response):
        message = ""
        error = {}
        try:
            body = response.json()
            error = body.get("error", body.get("detail", {}))
            if isinstance(error, dict):
                message = str(error.get("message", "") or "")
            else:
                message = str(error)
        except Exception:
            pass

        limit_type_match = re.search(r"Limit type:\s*([A-Za-z0-9_]+)", message, re.IGNORECASE)
        current_limit_match = re.search(r"Current limit:\s*(\d+)", message, re.IGNORECASE)
        limit_type = limit_type_match.group(1) if limit_type_match else ""
        current_limit = int(current_limit_match.group(1)) if current_limit_match else None
        if ((isinstance(error, dict) and (error.get('code') == 'daily_token_quota_exceeded'
                                         or error.get('type') == 'daily_tokens'))
                or 'daily_token_quota_exceeded' in message):
            limit_type, current_limit = 'daily_tokens', 100_000

        delay = parse_retry_after(response.headers.get("Retry-After", ""))
        retry_after = max(1, int(math.ceil(delay))) if delay is not None else None

        error = cls(limit_type, current_limit, retry_after)
        error.status_code = response.status_code
        return error

    def _retry_hint(self):
        if self.retry_after is not None:
            return tr("rate.wait_seconds", seconds=self.retry_after)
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

    def add_cooldown_listener(self, listener):
        with self.lock:
            if listener not in self.cooldown_listeners:
                self.cooldown_listeners.append(listener)

    def remove_cooldown_listener(self, listener):
        with self.lock:
            if listener in self.cooldown_listeners:
                self.cooldown_listeners.remove(listener)

    def set_cooldown(self, delay, limit_type=""):
        listeners = []
        with self.lock:
            delay_val = float(delay or 0.0)
            if delay_val <= 0:
                self.cooldown_until = 0.0
                self.cooldown_limit_type = ""
            else:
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


def pause_on_error(error):
    from renpylens_sdk.contracts import ServiceError
    return bool(getattr(error,'pause',False) or isinstance(error,KeyExpiredError)
        or isinstance(error,httpx.HTTPStatusError) and error.response.status_code in (401,403)
        or isinstance(error,ServiceError) and (error.code == 'key_expired' or (error.details or {}).get('pause',False)))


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
    builtin_channel: object | None = None
    names_policy: object | None = None


admission_relevant = ContextVar('admission_relevant', default=None)
transport_admitted = ContextVar('transport_admitted', default=None)
admission_cooldown = ContextVar('admission_cooldown', default=None)
retry_visible_rate_limit = ContextVar('retry_visible_rate_limit', default=False)


class RequestPolicy:
    def __init__(self, options=None):
        self.options = options or RequestOptions()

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

    def check_admission(self):
        self.check_cancelled()
        check_game_submission()
        relevant = admission_relevant.get()
        if relevant is not None and not relevant():
            raise CancelledError("Page changed before transport admission")

    @contextmanager
    def inflight(self, maximum, *, use_reported_limit=False):
        """Bound transport work for a shared connection, reserving foreground capacity."""
        state = self.options.admission
        foreground = self.options.priority != 'background'
        acquired = waiting = False
        with state.condition:
            if foreground:
                state.foreground_waiting += 1
            try:
                while True:
                    self.check_admission()
                    limit = min(maximum, state.reported_parallel_limit or maximum) if use_reported_limit else maximum
                    available = state.active_requests < limit
                    if not foreground:
                        available = (available and not state.foreground_waiting
                            and state.background_requests < max(1, limit-1))
                    if available:
                        state.active_requests += 1
                        state.background_requests += int(not foreground)
                        acquired = True
                        break
                    if not waiting:
                        journal.stage('admission', event='translation.waiting', reason='parallel_limit',
                                      active_requests=state.active_requests, maximum=limit)
                        waiting = True
                    state.condition.wait(timeout=.05)
            finally:
                if foreground:
                    state.foreground_waiting -= 1
                    state.condition.notify_all()
        try:
            yield
        finally:
            if acquired:
                with state.condition:
                    state.active_requests -= 1
                    state.background_requests -= int(not foreground)
                    state.condition.notify_all()

    def admit(self, min_interval=None, *, request_kind="http"):
        """Honor explicit provider limits and shared cooldowns before admission."""
        state = self.options.admission
        foreground = self.options.priority != "background"
        if min_interval is None:min_interval=0 if foreground else .5
        waiting = False
        wait_feedback = admission_cooldown.get()
        wait_slice = .05 if self.options.cancel_event is not None or game_submission.get() is not None else 1.0
        reported_seconds = 0
        if foreground:
            with state.condition:
                state.foreground_waiting += 1
        try:
            while True:
                with state.condition:
                    self.check_admission()
                    bulk = self.options.quota
                    if not foreground and (state.foreground_waiting or
                            (bulk is not None and bulk.foreground_pending.is_set())):
                        if not waiting:
                            journal.stage('admission',event='translation.waiting',reason='foreground_priority')
                            waiting = True
                        state.condition.wait(timeout=0.05)
                        continue
                    remaining = min_interval - (time.time() - state.last_call_time)
                    remaining = max(remaining, state.cooldown_until - time.time())
                    from contextlib import nullcontext
                    with bulk.lock if bulk is not None else nullcontext():
                        if bulk is not None:
                            remaining = max(remaining, bulk.interval - (time.time() - bulk.last_call_time))
                        if remaining <= 0:
                            claim = transport_admitted.get()
                            if claim is not None and not claim():
                                raise CancelledError('Translation request ownership changed')
                            check_game_submission()
                            state.last_call_time = time.time()
                            if bulk is not None:
                                bulk.last_call_time = state.last_call_time
                                if request_kind == "http": bulk.requests += 1
                                else: bulk.plugin_requests += 1
                    if remaining <= 0:
                        if request_kind == "http":
                            journal.stage('http', event="translation.http_attempt")
                    elif not waiting:
                        journal.stage('admission',event='translation.waiting',reason='rate_limit',delay_seconds=round(remaining,2))
                        waiting = True
                    cooldown = state.cooldown_until - time.time()
                    seconds = max(0, math.ceil(cooldown))
                    update_feedback = wait_feedback is not None and seconds != reported_seconds
                    if remaining > 0 and not update_feedback:
                        state.condition.wait(timeout=min(remaining, wait_slice))
                if update_feedback:
                    reported_seconds = seconds
                    wait_feedback(seconds)
                    if remaining > 0 and seconds:
                        with state.condition:
                            until = max(0.0, state.cooldown_until - time.time())
                            state.condition.wait(timeout=min(until, wait_slice))
                if seconds or remaining <= 0 and waiting:
                    state.notify_cooldown_tick()
                if remaining <= 0:
                    return
        finally:
            if foreground:
                with state.condition:
                    state.foreground_waiting -= 1
                    state.condition.notify_all()

    def run(self, operation, *, attempts=3, timing=None):
        """Only this boundary retries transport errors; format recovery is separate."""
        parent = journal.context_fields().get("request_id", "")
        for attempt in range(attempts):
            self.check_cancelled()
            check_game_submission()
            with journal.scope(request_id=uuid.uuid4().hex, parent_request_id=parent, attempt=attempt+1):
                started = time.monotonic()
                try:
                    result = operation()
                    journal.stage('http_returned', event="translation.http_completed", attempt=attempt + 1,
                                 duration_ms=round((time.monotonic() - started) * 1000), timing=timing() if timing else {})
                    return result
                except CancelledError:
                    raise
                except Exception as error:
                    kind = translation_error_kind(error)
                    if kind == "rate_limit":
                        delay = retry_delay(error, 2 ** attempt)
                        if (getattr(error,'limit_type','') == 'max_parallel_requests'
                                and type(error.current_limit) is int and error.current_limit > 0):
                            state = self.options.admission
                            with state.condition:
                                state.reported_parallel_limit = error.current_limit
                                state.condition.notify_all()
                        journal.emit("translation", "translation.rate_limited", level="WARNING", delay_seconds=delay,
                                     limit_type=getattr(error,'limit_type',''), current_limit=getattr(error,'current_limit',None))
                        self.options.admission.set_cooldown(delay, getattr(error, 'limit_type', ''))
                        if isinstance(error, RateLimitError) and self.options.quota is None:
                            if not (retry_visible_rate_limit.get() and self.options.purpose == 'realtime'
                                    and self.options.priority == 'foreground' and error.limit_type in ('tokens', 'requests')):
                                raise
                    if kind not in ("transient", "rate_limit") or attempt + 1 >= attempts:
                        raise
                    journal.stage('retry',event="translation.retry", level="WARNING", attempt=attempt + 1, reason=kind)
                    if kind != "rate_limit":
                        self.pause(2 ** attempt)
