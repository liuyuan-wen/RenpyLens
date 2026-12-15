"""Privacy-aware structured events; persistence belongs to the desktop host."""
from collections import OrderedDict, deque
from itertools import count
from contextlib import contextmanager
from contextvars import ContextVar
from functools import wraps
import inspect
import json
import re
import threading
import time
import traceback
import sys
import uuid
from renpylens_sdk.diagnostics import exception_details

CATEGORIES = ("system", "settings", "library", "game", "services", "translation",
              "tasks", "workbench", "desktop", "plugins", "storage", "network")
LOG_SETTINGS = {"log_to_file", "log_retention_days", "log_diagnostics", "log_modules",
                "log_text_summary", "log_model_body", "enable_timing_log"}
SECRET = re.compile(r"api.?key|password|secret|token|authorization|cookie|credential", re.I)
BODY = re.compile(r"(?:^|_)(?:prompt|notes)$|^(?:source|translation|response|payload|body|content|stack|error_detail)$", re.I)
_context = ContextVar("log_context", default={})
_sink = None
_config = lambda: {}
_secrets = set()
_lock = threading.RLock()
_repeats = {}
_capture = {'expires_at': 0, 'capture_id': '', 'capture_version':0}
_activity = ContextVar('log_activity', default=None)
_emergency = sys.stderr
_transport_failed = False


def set_capture(state):
    global _capture
    if 'capture_version' in state and state['capture_version'] < _capture.get('capture_version',0): return
    _capture = {'expires_at': state.get('expires_at', 0), 'capture_id': state.get('capture_id', ''),
                'capture_version':state.get('capture_version',0)}


def capture_status():
    return {**_capture, 'active': _capture['expires_at'] > time.time(), 'transport_failed': _transport_failed}


# Host-local bridge between socket dispatch, deferred page publication and
# presentation diagnostics. Values contain no packet, page text or wire IDs.
_page_traces = OrderedDict()
_trace_numbers = count(1)
_page_lock = threading.Lock()


def forget_page_traces(session):
    with _page_lock:
        for key in tuple(_page_traces):
            if key[0] == session:
                del _page_traces[key]


def packet_trace(packet, kind, epoch):
    if kind in ('visible_page', 'current'):
        session, graph, version = packet.get('session_id'), packet.get('graph_id'), packet.get('state_version')
        if (type(version) is int and isinstance(session, str) and 0 < len(session) <= 256
                and isinstance(graph, str) and 0 < len(graph) <= 256):
            key = (session, graph, version)
            with _page_lock:
                previous = _page_traces.get(key)
                if previous and previous[0] is epoch:
                    return previous[1]
                number = next(_trace_numbers)
                _page_traces[key] = epoch, number
                if len(_page_traces) > 512:
                    _page_traces.popitem(last=False)
                return number
    return next(_trace_numbers)


def page_trace(page):
    with _page_lock:
        entry = _page_traces.get(page)
        return entry[1] if entry else None


def cancellation_fields():
    return {key: _context.get()[key] for key in ('cancel_reason', 'cancel_stage') if _context.get().get(key)}


def trace_fields():
    number = _context.get().get('trace_id')
    return {'trace_id': number} if number is not None else {}


def startup_step(phase, started):
    now = time.perf_counter()
    emit('system', 'core.startup_timing', phase=phase, duration_ms=round((now-started)*1000),
         monotonic_ms=round(now*1000))
    return now


def context_fields():
    return {key:value for key,value in _context.get().items() if key in
            ('job_id','request_id','parent_request_id','operation_id','entry_ids','game_id','target_lang','purpose','generation',
             'cleanup_id','cleanup_phase','span_id','parent_span_id')}


@contextmanager
def cleanup_stage(phase, **fields):
    """One content-free span across local work and service round trips."""
    started = time.perf_counter_ns()
    parent = _context.get().get('span_id', '')
    status = 'end'
    error_code = ''
    with scope(cleanup_phase=phase, span_id=uuid.uuid4().hex, parent_span_id=parent):
        emit('library', 'games.cleanup_stage', phase=phase, state='start', **fields)
        try:
            yield
        except BaseException as error:
            status = 'failed'
            error_code = getattr(error, 'code', type(error).__name__)
            raise
        finally:
            emit('library', 'games.cleanup_stage', phase=phase, state=status,
                 duration_ms=round((time.perf_counter_ns()-started)/1e6,3),
                 error_code=error_code, **fields)


def set_emergency_stream(stream):
    global _emergency
    _emergency = stream


def emergency(item):
    """Only structured, content-free diagnostics cross the stderr fallback."""
    if _emergency is None: return
    safe = {key: item[key] for key in ('time', 'level', 'module', 'event', 'details') if key in item}
    safe['message'] = ''
    try:
        _emergency.write('RENPYLENS_DIAGNOSTIC ' + json.dumps(safe, ensure_ascii=True) + '\n')
        _emergency.flush()
    except (OSError, ValueError):
        pass


def flush_repeats():
    with _lock:
        pending = list(_repeats.values())
        _repeats.clear()
    for _, count, item in pending:
        if count:
            item = {**item, 'time': time.time(), 'details': {**item['details'], 'repeated': count}}
            _deliver(item)


def _deliver(item):
    if _sink:
        try: _sink(item)
        except OSError: emergency(item)


@contextmanager
def activity(callback):
    token = _activity.set(callback)
    try: yield
    finally: _activity.reset(token)


def stage(name, *, event='translation.stage', level='INFO', **fields):
    callback = _activity.get()
    if callback:
        if name == 'cancelled':
            with scope(cancel_reason=fields.get('cancel_reason') or fields.get('reason') or 'cancelled',
                       cancel_stage=fields.get('cancel_stage')):
                callback(name)
        else:
            callback(name)
    if level == 'INFO' and name in ('failed','partial'):
        level = 'ERROR' if name == 'failed' else 'WARNING'
    return emit('translation', event, level=level, stage=name, **fields)


@contextmanager
def batch_scope(request):
    with scope(count=len(request.entries), history_count=len(request.history),
               entry_ids=[entry.id for entry in request.entries if entry.id],
               source_lang=request.source_lang, target_lang=request.target_lang):
        yield


def configure(config=None, sink=None):
    global _config, _sink
    if config is not None:
        _config = config if callable(config) else lambda: config
        register_secrets(_config())
    if sink is not None:
        _sink = sink


def register_secrets(values, sensitive=False):
    # Arbitrary plugin field names may be manifest-declared passwords.
    with _lock:
        if isinstance(values, dict):
            for key, value in values.items():
                if key == "plugins":
                    register_plugin_passwords(value)
                register_secrets(value, sensitive or bool(SECRET.search(key)))
        elif isinstance(values, (list, tuple)):
            for value in values:
                register_secrets(value, sensitive)
        elif sensitive and isinstance(values, str) and values:
            _secrets.add(values)


def register_plugin_passwords(plugins):
    from pathlib import Path
    from application_paths import application_data_dir
    if not isinstance(plugins, dict):
        return
    for path in (Path(application_data_dir()) / "plugins").glob("*/plugin.json"):
        try:
            manifest = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(manifest, dict) or not isinstance(manifest.get("settings", []), list):
                continue
            plugin = plugins.get(manifest.get("id", path.parent.name), {})
            values = plugin.get("settings", {}) if isinstance(plugin, dict) else {}
            if not isinstance(values, dict):
                values = {}
            for field in manifest.get("settings", []):
                if isinstance(field, dict) and field.get("type") == "password" and isinstance(field.get("id"), str):
                    register_secrets(values.get(field["id"], field.get("default", "")), True)
        except (OSError, ValueError, TypeError):
            continue  # Discovery reports invalid manifests separately.


def redact(text):
    text = str(text)
    with _lock:
        for secret in sorted(_secrets, key=len, reverse=True):
            text = text.replace(secret, "[redacted]")
    text = re.sub(r"(https?://)[^/\s@]+@", r"\1[redacted]@", text)
    text = re.sub(r"(?i)([?&](?:key|api[_-]?key|access_token|token|password|secret)=)[^&#\s]+", r"\1[redacted]", text)
    text = re.sub(r'''(?i)(cookie["\s]*[:=]\s*)["']?[^\r\n"']+''', r"\1[redacted]", text)
    text = re.sub(r'(?i)((?:authorization|cookie|api[_-]?key|password|secret|token)[\"\s]*[:=]\s*)(?:Bearer\s+)?[^\r\n,;}]+', r"\1[redacted]", text)
    return text


def _clean(value, key="", body=False):
    if SECRET.search(key) and not isinstance(value, (int, float, bool)):
        return "[modified]"
    if key == "plugins" and not body:
        return {"modified": True}
    if BODY.search(key) and not body:
        if isinstance(value, dict) and "before" in value and "after" in value:
            return {"before_length": len(str(value["before"] or "")), "after_length": len(str(value["after"] or ""))}
        return {"modified": True, "length": len(value) if isinstance(value, str) else len(json.dumps(value, default=str))}
    if isinstance(value, dict):
        return {str(k): _clean(v, str(k), body) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean(v, key, body) for v in value[:100]]
    if isinstance(value, str):
        if BODY.search(key) and not body:
            return {"modified": True, "length": len(value)}
        return redact(value)[:65536]
    if value is None or isinstance(value, (int, float, bool)):
        return value
    return type(value).__name__


def enabled(category, level="DEBUG", *, body=False, summary=False):
    active = _capture['expires_at'] > time.time()
    return active if body or summary or level == 'DEBUG' else True


def emit(category, event, message="", *, level="INFO", body=False, summary=False, **fields):
    if level in {"WARNING", "ERROR"} and ((body and not enabled(category, "INFO", body=True)) or
                                            (summary and not enabled(category, "INFO", summary=True))):
        message, body, summary = "", False, False
        fields["body_omitted"] = True
    if not enabled(category, level, body=body, summary=summary):
        return None
    if body or summary:
        # Bound serialized JSON too (control characters can expand sixfold).
        text = redact(message)
        # At most six JSON bytes per character, including escaped controls.
        parts = [text[index:index+5461] for index in range(0,len(text),5461)] or ['']
        result = None
        for index, part in enumerate(parts):
            if not enabled(category, body=True): break
            result = _emit_record(category, event, part, level, True, False,
                {**fields, 'capture_id': _capture['capture_id'], 'part': index, 'parts': len(parts),
                 'content_type': fields.get('content_type', event)})
        return result
    return _emit_record(category, event, message, level, body, summary, fields)


# Keep the guest transaction implementation independent of application imports.
# This internal module is excluded from the distributed authoring SDK.
from renpylens_sdk import native_guests as _native_guest_diagnostics
_native_guest_diagnostics._timing_sink = lambda fields: emit('game', 'hook.transaction_timing', **fields)


def _emit_record(category, event, message, level, body, summary, fields):
    produced_at = time.perf_counter()
    details = _clean({**_context.get(), **fields}, body=body or summary)
    text = redact(message)
    if summary:
        marker = "… [truncated]"
        text = text[:160-len(marker)] + marker if len(text) > 160 else text
    item = {"time": time.time(), "level": level, "module": category, "source": fields.get("process", "core"),
            "event": event, "message": text, "details": details, "body": body, "summary": summary,
            "monotonic_at": produced_at}
    raw = json.dumps(item, ensure_ascii=False).encode("utf-8")
    if len(raw) > 65536:
        # JSON control characters can take six bytes each after escaping.
        item["message"] = text[:8192] + "… [truncated]"
        item["details"] = {"truncated": True}
    if level in ('WARNING', 'ERROR'):
        key = (category, event, details.get('reason', details.get('error_code', '')),
               details.get('job_id', details.get('request_id', details.get('operation_id', details.get('entry_id', '')))),
               details.get('plugin_id', ''),details.get('event_name', ''),
               details.get('status_code'),details.get('errno'),details.get('winerror'))
        with _lock:
            previous, count, old = _repeats.get(key, (0, 0, item))
            if time.monotonic() - previous < 5:
                _repeats[key] = previous, count + 1, old
                return None
            if count: item['details']['repeated'] = count
            if len(_repeats) >= 256:
                _, (_, removed_count, removed) = _repeats.popitem()
                if removed_count: _deliver({**removed, 'details': {**removed['details'], 'repeated': removed_count}})
            _repeats[key] = time.monotonic(), 0, item
    _deliver(item)
    return item


def exception(category, event, error, **fields):
    from concurrent.futures import CancelledError
    if isinstance(error, CancelledError) or getattr(error, 'code', None) == 'CANCELLED':
        emit(category, event, level='INFO', reason=fields.pop('reason', 'cancelled'), **fields)
        return
    error_id = getattr(error, '_journal_error_id', None)
    cleanup_error = getattr(error, '_journal_cleanup_error', False)
    details = {} if error_id or cleanup_error else exception_details(error)
    if not error_id:
        error_id = uuid.uuid4().hex
        error._journal_error_id = error_id
    error._journal_recorded = True
    code = "EDIT_CONFLICT" if str(error).startswith("EDIT_CONFLICT:") else "TIMEOUT" if isinstance(error, TimeoutError) else type(error).__name__
    details.setdefault('error_code', code)
    emit(category, event, type(error).__name__, level="ERROR", **{**details, **fields, 'error_id': error_id})
    if not cleanup_error:
        emit(category, event + ".detail", "".join(traceback.format_exception(type(error), error, error.__traceback__)),
             level="DEBUG", body=True, **fields)


def install_exception_hooks(process='core'):
    previous, previous_thread = sys.excepthook, threading.excepthook
    def uncaught(kind, error, tb):
        exception('system', 'process.uncaught', error.with_traceback(tb), process=process)
    def thread_error(args):
        exception('system', 'thread.uncaught', args.exc_value.with_traceback(args.exc_traceback),
                  process=process, thread=args.thread.name if args.thread else '')
    sys.excepthook, threading.excepthook = uncaught, thread_error
    def restore():
        sys.excepthook, threading.excepthook = previous, previous_thread
    return restore


@contextmanager
def scope(**fields):
    token = _context.set({**_context.get(), **fields})
    try:
        yield
    finally:
        _context.reset(token)


def operation(category, event):
    """Audit service results, including calls made by non-RPC adapters."""
    def decorate(method):
        signature = inspect.signature(method)
        @wraps(method)
        def wrapped(*args, **kwargs):
            bound = signature.bind(*args, **kwargs).arguments
            params = dict(bound.get("params", {}))
            params.update({k: v for k, v in bound.items() if k not in {"self", "params"}})
            safe = {k: v for k, v in params.items() if k in {
                "game_id", "game_ids", "target_lang", "plugin_id", "provider_id", "command_id", "expected_version", "mode", "variable", "original_variable",
                "delete_translations", "delete_manual", "uninstall", "remove_from_library", "include_manual", "include_names"}}
            if "game_ids" in safe:
                safe["count"] = len(safe["game_ids"])
            started = time.monotonic()
            import uuid
            with scope(operation_id=_context.get().get("operation_id", uuid.uuid4().hex), **safe):
                try:
                    result = method(*args, **kwargs)
                except Exception as error:
                    exception(category, event + ".failed", error)
                    raise
                counts = {}
                level = "INFO"
                result_event = event
                if isinstance(result, dict):
                    counts = {k: v for k, v in result.items() if k in {"written", "count", "found", "milliseconds", "version", "available", "title", "engine", "cache_id", "id"}}
                    if isinstance(result.get("added"), list):
                        counts.update(added=len(result["added"]), failed=len(result.get("errors", [])), game_ids=result["added"])
                        if counts["failed"]:
                            level = "WARNING" if counts["added"] else "ERROR"
                            result_event += ".partial" if counts["added"] else ".failed"
                emit(category, result_event, level=level, duration_ms=round((time.monotonic() - started) * 1000), **counts)
                return result
        return wrapped
    return decorate


def purpose(name):
    def decorate(method):
        @wraps(method)
        def wrapped(*args, **kwargs):
            with scope(purpose=name):
                return method(*args, **kwargs)
        return wrapped
    return decorate


def diagnostic(category, event, message, **metrics):
    # Old diagnostic templates may interpolate arbitrary game text. Keep their
    # numeric state here and route text explicitly through summary/body events.
    allowed = {'reason', 'owner', 'menu_id', 'node_id', 'entry_id', 'job_id', 'request_id', 'session_id'}
    emit(category, event, level="DEBUG",
         **{key: value for key, value in metrics.items() if type(value) in (int, float, bool) or key in allowed})


def plugin_translation(method):
    @wraps(method)
    def wrapped(client, request, *args, **kwargs):
        import uuid
        texts = [entry.source for entry in request.entries]
        if not texts:
            return method(client, request, *args, **kwargs)
        with batch_scope(request), scope(request_id=_context.get().get('request_id') or uuid.uuid4().hex, provider_id=client.engine, count=len(texts),
                   purpose=_context.get().get("purpose", client.policy.options.purpose)):
            started = time.monotonic()
            emit("translation", "translation.started")
            emit("translation", "translation.request", "\n".join(texts), level="DEBUG", body=True)
            try:
                result = method(client, request, *args, **kwargs)
            except Exception as error:
                from concurrent.futures import CancelledError
                if isinstance(error, CancelledError):
                    emit("translation", "translation.cancelled")
                else:
                    exception("translation", "translation.failed", error)
                raise
            emit("translation", "translation.response", "\n".join(result.values()), level="DEBUG", body=True)
            stage('model_returned', event='translation.completed', duration_ms=round((time.monotonic()-started)*1000))
            return result
    return wrapped


def model_request(method):
    """Wrap the provider boundary, independent of its numbered-text protocol."""
    @wraps(method)
    def wrapped(client, system_prompt, user_content, *args, **kwargs):
        import uuid
        config = client.config
        provider = getattr(client, "engine", client.policy.options.provider_id or config.get("translation_engine", "builtin"))
        model = getattr(client, "model", "")
        count = _context.get().get('count', 1)
        purpose = _context.get().get("purpose", client.policy.options.purpose)
        with scope(request_id=_context.get().get('request_id') or uuid.uuid4().hex, provider_id=provider, model=model, purpose=purpose, count=count,
                   history_count=_context.get().get('history_count',0), source_lang=client.source_lang,target_lang=client.target_lang):
            started = time.monotonic()
            stage('model', event='translation.started')
            emit("translation", "translation.request", system_prompt + "\n" + user_content, level="DEBUG", body=True)
            try:
                result = method(client, system_prompt, user_content, *args, **kwargs)
            except Exception as error:
                from concurrent.futures import CancelledError
                if isinstance(error, CancelledError):
                    emit("translation", "translation.cancelled")
                else:
                    exception("translation", "translation.failed", error)
                raise
            emit("translation", "translation.response", result, level="DEBUG", body=True)
            stage('model_returned', event='translation.completed',
                  duration_ms=round((time.monotonic()-started)*1000), timing=getattr(client, 'last_timing', {}))
            return result
    return wrapped


class MemoryLogs:
    """Bounded compatibility buffer for headless service users."""
    def __init__(self):
        self.rows = deque()
        self.size = 0
        self.next = 0
        self.lock = threading.Lock()

    def append(self, item):
        with self.lock:
            self.next += 1
            item = {**item, "id": self.next}
            size = len(json.dumps(item, ensure_ascii=False).encode("utf-8"))
            self.rows.append((item, size))
            self.size += size
            while len(self.rows) > 2000 or self.size > 4 * 1024 * 1024:
                self.size -= self.rows.popleft()[1]
            return item

    def __iter__(self):
        with self.lock:
            return iter([item for item, _ in self.rows])


_ACTIVITY_EVENTS = frozenset("""
    hook.dispatch_delayed hook.visible_received hook.current_received hook.font_refinement_received
    hook.reading_batched hook.current_coalesced
    translation.subtitle_submitted translation.subtitle_applied translation.observed ocr.result_applied
    translation.history_batch translation.predicted translation.queued translation.worker_started
    translation.worker_finished translation.waiting translation.batch_entered translation.started
    translation.first_content translation.first_readable translation.plugin_admitted plugin.rpc_timing presentation.pack_worker_timing
    translation.names_prepared translation.http_attempt translation.http_completed
    translation.completed translation.validated translation.task_completed translation.claimed
    translation.ownership_timing translation.request_context_timing translation.provider_dispatched
    translation.commit_started translation.saved translation.visible_request translation.current_timing
    translation.current_preparation_timing translation.cached_page_timing translation.story_prefetch_request
    presentation.full_pack_export presentation.pack_compiled presentation.snapshot presentation.send
    presentation.acknowledged presentation.fonts_resolved presentation.pack_candidates_read
    presentation.pack_worker_input presentation.pack_worker_output
    storage.persist_delayed storage.source_observation_delayed translation.context_read_delayed
    media.cache_hit media.request media.completed
""".split())
_ACTIVITY_PEAK_FIELDS = frozenset("""
    duration_ms queue_ms read_ms compile_and_validate_ms profile_ms copy_ms index_ms projection_ms
    sql_ms commit_ms prepare_ms lock_wait_ms encode_ms rpc_lock_wait_ms rpc_exec_ms
    queue_wait_ms exec_ms admit_wait_ms first_content_ms conflicts
""".split())


class Forwarder:
    """Bounded asynchronous IPC; logging cannot hold translation on a socket."""
    def __init__(self, send):
        self.send = send
        self.pending = deque()
        self.bytes = 0
        self.dropped = 0
        self.closed = False
        self.failed = False
        self.total_dropped = 0
        self.activity_seen = set()
        self.activity = {}
        self.activity_started = 0.
        self.activity_due = None
        self.condition = threading.Condition()
        self.thread = threading.Thread(target=self._run, name="core-logs", daemon=True)
        self.thread.start()

    @staticmethod
    def _can_write_emergency(item):
        return item.get('level') in ('ERROR', 'WARNING') and not (item.get('body') or item.get('summary'))

    def append(self, item):
        with self.condition:
            if self.closed:
                return
            if self.failed:
                if self._can_write_emergency(item): emergency(item)
                return
            if self._collect_activity(item):
                return
            if self.activity and item.get('event') in ('game.exited', 'diagnostics.snapshot'):
                self.activity_due = time.monotonic()
            size = len(json.dumps(item, ensure_ascii=False).encode("utf-8"))
            while self.pending and (len(self.pending) >= 512 or self.bytes + size > 4 * 1024 * 1024):
                priority = {'DEBUG': 0, 'INFO': 1, 'WARNING': 2, 'ERROR': 3}
                index = min(range(len(self.pending)), key=lambda i: priority.get(self.pending[i][0]['level'], 1))
                if priority.get(self.pending[index][0]['level'], 1) > priority.get(item['level'], 1):
                    self.dropped += 1
                    self.total_dropped += 1
                    return
                _, removed = self.pending[index]
                del self.pending[index]
                self.bytes -= removed
                self.dropped += 1
                self.total_dropped += 1
            self.pending.append((item, size))
            self.bytes += size
            self.condition.notify()

    def _collect_activity(self, item):
        event = item.get('event')
        if (item.get('level') != 'INFO' or event not in _ACTIVITY_EVENTS or item.get('body')
                or item.get('summary') or _capture['expires_at'] > time.time()):
            return False
        details = item.get('details') or {}
        if (details.get('result') in ('failed', 'partial', 'cancelled') or details.get('rollback')
                or details.get('purpose') == 'retranslate'):
            return False
        if event in ('translation.completed', 'translation.task_completed', 'translation.saved') and details.get('purpose') not in (
                'realtime', 'prefetch', 'interface'):
            return False
        if event in ('translation.http_attempt', 'translation.http_completed', 'media.request', 'media.completed') and (
                (details.get('attempt') or details.get('attempts') or 1) > 1):
            return False
        if event == 'hook.dispatch_delayed' and details.get('lane') in (
                'display', 'text', 'records', 'foreground', 'presentation', 'presentation_ack', 'background'):
            event += '.' + details['lane']
        if event not in self.activity_seen:
            self.activity_seen.add(event)
            return False
        if self.activity_due is None:
            self.activity_started = time.monotonic()
            self.activity_due = self.activity_started + 30
            self.condition.notify()
        stats = self.activity.setdefault(item['module'], {}).setdefault(event, {'count': 0})
        stats['count'] += 1
        for name in _ACTIVITY_PEAK_FIELDS.intersection(details):
            value = details[name]
            if isinstance(value, (int, float)):
                key = 'max_' + name
                if name in ('rpc_exec_ms', 'rpc_lock_wait_ms') and value > stats.get(key, 0):
                    stats[key + '_source'] = {field:details.get(field) for field in ('plugin_id','rpc_method','rpc_lane')}
                stats[key] = max(value, stats.get(key, 0))
        if details.get('result') == 'cancelled':
            stats['cancelled'] = stats.get('cancelled', 0) + 1
        return True

    def _take_activity(self):
        seconds = round(time.monotonic() - self.activity_started, 1)
        rows = [{"level": "INFO", "module": module, "source": "core", "event": "logs.activity_summary",
                 "message": "", "details": {"count": sum(event['count'] for event in events.values()),
                                              "seconds": seconds, "events": events}}
                for module, events in self.activity.items()]
        self.activity = {}
        self.activity_due = None
        return rows

    def _run(self):
        while True:
            with self.condition:
                while not self.pending and not self.closed:
                    remaining = None if self.activity_due is None else self.activity_due - time.monotonic()
                    if remaining is not None and remaining <= 0:
                        break
                    self.condition.wait(remaining)
                batch = [row for row, _ in self.pending]
                self.pending.clear()
                self.bytes = 0
                if self.activity_due is not None and (self.closed or self.activity_due <= time.monotonic()):
                    batch.extend(self._take_activity())
                if not batch and self.closed:
                    return
                if self.dropped:
                    batch.append({"level":"WARNING", "module":"system", "source":"core", "event":"logs.dropped", "message":"", "details":{"count":self.dropped}})
                    self.dropped = 0
            try:
                self.send(batch)
            except OSError:
                global _transport_failed
                with self.condition:
                    self.failed = _transport_failed = True
                    pending, self.pending = self.pending, deque()
                    lost = len(batch) + len(pending)
                    self.total_dropped += lost
                    self.bytes = 0
                emergency({'level':'ERROR','module':'system','event':'logs.forward_failed', 'details':{'dropped':lost}})
                batch.extend(row for row, _ in pending)
                for item in batch:
                    if self._can_write_emergency(item): emergency(item)
                return

    def close(self):
        with self.condition:
            self.closed = True
            self.condition.notify_all()
        self.thread.join(timeout=1)


def _console_print(message):
    emit("translation", "translation.summary", str(message), level="DEBUG", summary=True)


class LogStream:
    encoding = "utf-8"
    def __init__(self, core=None):
        self.local = threading.local()

    def write(self, text):
        lines = (getattr(self.local, "buffer", "") + str(text)).split("\n")
        self.local.buffer = lines.pop()[-8192:]
        for line in lines:
            if line.strip():
                emit("system", "legacy.output", line[:8192], level="DEBUG", body=True)
        return len(text)

    def flush(self):
        if getattr(self.local,"buffer",""):
            self.write("\n")
