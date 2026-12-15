"""Shared bridge decoding; independent of transport and UI."""
from core import logging as journal
from core.events import Signal
from core.packet_queue import DecodedPacket
from collections import OrderedDict
from concurrent.futures import CancelledError
from threading import Event, Lock, RLock, Thread
from renpylens_sdk.contracts import call_cancelled
from renpylens_semantics.protocol import RouteInbox
import ast
import json
from urllib.parse import unquote

def normalize_legacy_renpy_text(value) -> str:
    """Unwrap the repr of Python 2 text sequences sent by old Ren'Py."""
    text = value if isinstance(value, str) else str(value or "")
    stripped = text.strip()
    if not stripped or stripped[0] not in "[(" or stripped[-1] not in ")]":
        return text

    try:
        parsed = ast.literal_eval(stripped)
    except (SyntaxError, ValueError):
        return text
    if not isinstance(parsed, (list, tuple)):
        return text

    parts = []

    def append_strings(item):
        if isinstance(item, str):
            parts.append(item)
            return True
        if isinstance(item, (list, tuple)):
            return all(append_strings(child) for child in item)
        return False

    if not append_strings(parsed):
        return text
    return "".join(parts)


class LatestForecast:
    """One running resource read and one replaceable page per bridge."""
    def __init__(self):
        self.lock = Lock()
        self.cancel = Event()
        self.pending = None
        self.running = False

    def invalidate(self):
        with self.lock:
            self.cancel.set()
            self.cancel = Event()
            self.pending = None
            return self.cancel

    def submit(self, predict, deliver, token):
        with self.lock:
            if self.cancel is not token:
                return
            self.pending = (token, predict, deliver)
            if not self.running:
                self.running = True
                Thread(target=self._run, name='resource-forecast', daemon=True).start()

    def _run(self):
        while True:
            with self.lock:
                if self.pending is None:
                    self.running = False
                    return
                cancel, predict, deliver = self.pending
                self.pending = None
            token = call_cancelled.set(cancel)
            try:
                result = predict()
                if not cancel.is_set():
                    deliver(result)
            except CancelledError:
                pass
            except Exception as error:
                if not cancel.is_set():
                    journal.emit('game', 'game.prefetch.unavailable', level='WARNING', error_code=type(error).__name__)
            finally:
                call_cancelled.reset(token)


class HookProtocol:
    _HISTORY_ROWS = 256
    _HISTORY_BYTES = 1024 * 1024
    _HISTORY_CURSORS = 8

    def __init__(self):
        self._visible_lock = RLock()
        self._seen_live_pages = OrderedDict()
        self.expected_session = ""
        self.rpgmaker_endpoint = None
        self.rpgmaker_routes = RouteInbox()
        self.visible_page = None
        self._ready_runtime = None
        self._archive_histories = OrderedDict()
        self._native_screen_current = None
        self.flash_prefetch_provider = None
        self._flash_forecast = LatestForecast()
        self.text_received = Signal()
        self.text_event_received = Signal()
        self.fast_current_received = Signal()
        self.prefetch_received = Signal()
        self.message_received = Signal()

    def invalidate_flash_forecast(self):
        self._flash_forecast.invalidate()

    def set_expected_session(self, session_id: str = ""):
        self._flash_forecast.invalidate()
        with self._visible_lock:
            self._seen_live_pages.clear()
            self.expected_session = str(session_id or "")
            self.rpgmaker_endpoint = None
            self.rpgmaker_routes = RouteInbox()
            self.visible_page = None
            self._ready_runtime = None
            self._archive_histories.clear()
        self._native_screen_current = None

    def runtime_ready_for(self, message):
        session = message.get('session_id')
        # The session owner commits expected_session after accepting the
        # connection. A later graph change does not reissue runtime_ready.
        return self._ready_runtime == (session, message.get('graph_id')) or bool(
            session and session == self.expected_session and message.get('engine') in (None, '', 'renpy'))

    def restore_archive_history(self, message, packet_size):
        """Expand a Ren'Py archive before either dispatch lane can merge it."""
        cursor = message.pop('history_cursor', None)
        delta = message.pop('history_delta', None)
        if cursor is None and delta is None:
            return None, packet_size
        history = message.get('native_history')
        entries = history.get('entries') if isinstance(history, dict) else None
        session, graph = message.get('session_id'), message.get('graph_id')
        legacy = (None, packet_size) if delta is None else (b'0', None)
        if (message.get('type') != 'current' or type(cursor) is not int or cursor < 0
                or cursor != message.get('event_seq') or not isinstance(session, str) or not session
                or not isinstance(graph, str) or not isinstance(entries, list)
                or len(entries) > self._HISTORY_ROWS or packet_size > self._HISTORY_BYTES):
            return legacy
        row_sizes = tuple(len(json.dumps(row, ensure_ascii=False).encode('utf-8')) for row in entries)
        key = (session, graph, cursor)
        with self._visible_lock:
            if self.expected_session and self.expected_session != session:
                return b'0', None
            if key in self._archive_histories:
                return b'1', None
            if delta is not None:
                if not isinstance(delta, dict):
                    return b'0', None
                base, drop = delta.get('base'), delta.get('drop')
                if type(base) is not int or type(drop) is not int or base >= cursor:
                    return b'0', None
                previous = self._archive_histories.get((session, graph, base))
                if previous is None or not 0 <= drop < len(previous[0]):
                    return b'0', None
                old_entries, old_sizes = previous
                prefix = old_entries[drop:]
                if len(prefix) + len(entries) > self._HISTORY_ROWS:
                    return b'0', None
                retained = old_sizes[drop:]
                entries = prefix + entries
                packet_size += sum(retained)
                row_sizes = retained + row_sizes
                if packet_size > self._HISTORY_BYTES:
                    return b'0', None
                message['native_history'] = dict(history, entries=entries)
            self._archive_histories[key] = (entries, row_sizes)
            if len(self._archive_histories) > self._HISTORY_CURSORS:
                self._archive_histories.popitem(last=False)
        return b'1', packet_size

    def has_seen_live_page(self, session_id, page_key):
        """Host-only receipt for (graph_id, state_version) in this session."""
        if not isinstance(page_key, tuple) or len(page_key) != 2:
            return False
        graph, version = page_key
        if not isinstance(session_id,str) or not isinstance(graph,str) or type(version) is not int:
            return False
        with self._visible_lock:
            return (session_id, graph, version) in self._seen_live_pages

    def _remember_live_page(self, key, live_protocol_ready):
        # The socket reader already holds _visible_lock across validation and enqueue.
        self._seen_live_pages[key] = live_protocol_ready
        self._seen_live_pages.move_to_end(key)
        if len(self._seen_live_pages) > 256:
            self._seen_live_pages.popitem(last=False)

    @staticmethod
    def _native_screen_position(msg, text, speaker):
        history = msg.get('history_position')
        return (msg.get('engine'), msg.get('session_id'), msg.get('graph_id'), msg.get('state_version'),
                history.get('visit') if isinstance(history, dict) else None,
                msg.get('node_id') or '', text, speaker)

    def _observe_native_screen(self, msg):
        kind = msg.get('type')
        if kind in ('hook_ready', 'route_invalidated'):
            self._native_screen_current = None
        elif kind == 'current':
            segment = msg.get('current_segment')
            segment = segment if isinstance(segment, dict) else {}
            text = segment.get('source')
            version = msg.get('state_version')
            if self._native_screen_current and type(version) is int:
                active = self._native_screen_current
                if (msg.get('session_id'), msg.get('graph_id')) == active[1:3] and version < active[3]:
                    return
            self._native_screen_current = None
            if (msg.get('screen_text') is True and not msg.get('menu_active') and type(version) is int
                    and isinstance(text, str) and text and msg.get('graph_id')):
                position = self._native_screen_position(msg, text, segment.get('who') or '')
                if position[4]:
                    self._native_screen_current = position

    def _accept_native_screen_lookahead(self, msg):
        route = self._native_screen_position(msg, msg.get('what'), msg.get('who') or '')
        items = msg.get('prefetch')
        if (route != self._native_screen_current or msg.get('screen_text') is not True
                or not isinstance(items, list) or not items
                or any(not isinstance(row, dict) or row.get('screen_text') is not True
                       or not isinstance(row.get('source'), str) or not row['source'].strip() for row in items)):
            return False
        msg['prefetch'] = [{**row, 'entry_type':'interface'} for row in items]
        return True


    @staticmethod
    def uses_text_event(msg: dict) -> bool:
        """Whether current text is delivered with protocol metadata."""
        return (
            isinstance(msg.get("current_segment"), dict)
            or isinstance(msg.get("choice_segments"), list)
            or "character_id" in msg
            or any(key in msg for key in ("history_position", "native_history", "location"))
        )


    def emit_current_text(self, msg: dict, *, notify=True):
        current_segment = msg.get("current_segment")
        choice_segments = msg.get("choice_segments")
        if isinstance(current_segment, dict) or isinstance(choice_segments, list):
            current_segment = dict(current_segment or {})
            # v3 producers may send only ``choice_segments`` for a menu while
            # retaining the legacy top-level current fields.  Preserve those
            # fields as the fallback segment so the caption/speaker is not
            # lost when normalizing the structured event.
            if 'source' in current_segment or 'display_text' in current_segment:
                # An explicit empty segment clears an animation's old page;
                # legacy fields can still contain the preceding dialogue.
                current_source = str(current_segment.get('source', current_segment.get('display_text')) or '')
                current_display = str(current_segment.get('display_text', current_source) or '')
            else:
                current_source = str(msg.get('source') or msg.get('display_text') or msg.get('what') or '')
                current_display = str(msg.get('display_text') or current_source)
            normalized_choices = []
            for item in choice_segments or []:
                if isinstance(item, dict):
                    normalized_choices.append(dict(item))
            normalized_prefetch = []
            screen = bool(current_segment.get('screen_text', msg.get('screen_text', False)))
            screen_route = screen and msg.get('verified_screen_prefetch') is True and not msg.get('menu_active')
            for item in msg.get("prefetch", []) or []:
                if not isinstance(item, dict):
                    continue
                normalized_prefetch.append(
                    {
                        "what": str(item.get("source") or item.get("what") or item.get("display_text") or ""),
                        "source": str(item.get("source") or item.get("what") or item.get("display_text") or ""),
                        "display_text": str(item.get("display_text") or item.get("source") or item.get("what") or ""),
                        "token_values": dict(item.get("token_values") or {}),
                        "who": str(item.get("who") or ""),
                        "character_id": str(item.get("character_id") or ""),
                        "italic": bool(item.get("italic", False)),
                        "typography": dict(item.get('typography') or {}),
                        "screen_text": bool(item.get("screen_text", msg.get("screen_text", False))),
                        "node_id": str(item.get("node_id") or item.get("menu_id") or ""),
                        "edge_id": str(item.get("edge_id") or ""),
                        "location": item.get("location"),
                        "choice_path": list(item.get("choice_path") or []),
                        **{key:item[key] for key in ('route_context','menu_location','prompt_identity',
                            'choice_source','choice_index','menu_id') if key in item},
                        **({'entry_type':'interface'} if screen_route else {}),
                    }
                )
            event = {
                "type": "current",
                **({'route_revision':msg['route_revision']} if 'route_revision' in msg else {}),
                **({'reveal_source_end':msg['reveal_source_end']} if 'reveal_source_end' in msg else {}),
                "engine": str(msg.get("engine") or ""),
                "session_id": str(msg.get("session_id") or ""),
                "protocol_version": int(msg.get("protocol_version", 1) or 1),
                "graph_id": str(msg.get("graph_id") or ""),
                "event_seq": msg.get("event_seq"),
                "state_version": msg.get("state_version"),
                "history_position": dict(msg.get("history_position") or {}),
                "native_history": dict(msg.get("native_history") or {}),
                "location": msg.get("location"),
                "node_id": str(msg.get("node_id") or msg.get("menu_id") or ""),
                "edge_id": str(msg.get("edge_id") or ""),
                "block_id": str(msg.get("block_id") or ""),
                "current": {
                    "source": current_source,
                    "display_text": current_display,
                    "token_values": dict(current_segment.get("token_values") or {}),
                    "display_prefix": str(current_segment.get("display_prefix") or ""),
                    "display_suffix": str(current_segment.get("display_suffix") or ""),
                    "who": str(current_segment.get("who") or msg.get("who") or ""),
                    "character_id": str(current_segment.get("character_id") or msg.get("character_id") or ""),
                    "italic": bool(current_segment.get("italic", msg.get("italic", False))),
                    "typography": dict(current_segment.get('typography') or {}),
                    "screen_text": bool(current_segment.get("screen_text", msg.get("screen_text", False))),
                    "node_id": str(current_segment.get("node_id") or msg.get("node_id") or ""),
                    "location": current_segment.get("location") or msg.get("location"),
                    "edge_id": str(current_segment.get("edge_id") or msg.get("edge_id") or ""),
                },
                "choices": normalized_choices,
                "menu_active": bool(msg.get("menu_active", False)),
                "prefetch": normalized_prefetch,
                "verified_screen_prefetch": screen_route and bool(normalized_prefetch),
                "prefetch_pending": bool(msg.get("prefetch_pending", False)),
                "prefetch_menu_id": str(msg.get("prefetch_menu_id") or ""),
                "render_pack": msg.get("render_pack"),
                "live_page_protocol": msg.get("live_page_protocol"),
                "story_scope": msg.get("story_scope") or [],
                "script_node": msg.get("script_node") or "",
                "display_identity": msg.get("display_identity"),
                "pack_game_id": msg.get("pack_game_id") or "",
                "render_visit": msg.get("render_visit") or "",
                "render_context": msg.get("render_context") or "",
                "pack_context": msg.get("pack_context") or "",
                "pack_target_lang": str(msg.get("pack_target_lang") or ""),
                "resolved_body": str(msg.get("resolved_body") or ""),
                "resolved_entry": str(msg.get("resolved_entry") or ""),
                "resolved_speaker": str(msg.get("resolved_speaker") or ""),
                **{key:msg[key] for key in ('route_context','menu_location','prompt_identity','choice_source') if key in msg},
            }
            if msg.get('_queued_currents'):
                event['_queued_currents']=[self.emit_current_text(row,notify=False) for row in msg['_queued_currents']]
            if msg.get('_display_suppressed'):
                event['_display_suppressed']=True
            if 'prefetch_generation' in msg:
                event['prefetch_generation'] = msg['prefetch_generation']
            if not notify:return event
            if (not event['prefetch_pending'] and 'prefetch_generation' not in event
                    and not event['verified_screen_prefetch']):
                self.prefetch_received.emit(normalized_prefetch)
            self.text_event_received.emit(event)
            return event

        who = str(msg.get("who", "") or "")
        what = normalize_legacy_renpy_text(msg.get("what", ""))
        prefetch_debug = msg.get("prefetch_debug")
        if isinstance(prefetch_debug, dict):
            journal.diagnostic('game', 'game.diagnostic', 'Bridge diagnostic')
        raw_choices = msg.get("choices", [])
        choices = []
        if isinstance(raw_choices, list):
            for item in raw_choices:
                text = normalize_legacy_renpy_text(item)
                text = text.strip()
                if text:
                    choices.append(text)

        prefetch = msg.get("prefetch", [])
        if prefetch:
            journal.diagnostic('game', 'game.hookserver', '[HookServer] Prefetch … items', count0=len(prefetch))
        if not msg.get('prefetch_pending'):
            self.prefetch_received.emit(prefetch)

        if what or choices:
            italic = bool(msg.get("italic", False))
            menu_active = bool(msg.get("menu_active", False))
            journal.diagnostic('game', 'game.hookserver', '[HookServer] Current text: who=…, what=…, italic=…, choices=…, menu_active=…', who=who, italic=italic, count2=len(choices), menu_active=menu_active)
            if self.uses_text_event(msg):
                self.text_event_received.emit({
                    "type": "current",
                    "screen_text": bool(msg.get("screen_text")),
                    **({'reveal_source_end':msg['reveal_source_end']} if 'reveal_source_end' in msg else {}),
                    "session_id": str(msg.get("session_id") or ""),
                    "protocol_version": int(msg.get("protocol_version", 1) or 1),
                    "graph_id": str(msg.get("graph_id") or ""),
                    "event_seq": msg.get("event_seq"),
                    "state_version": msg.get("state_version"),
                    "history_position": dict(msg.get("history_position") or {}),
                    "native_history": dict(msg.get("native_history") or {}),
                    "location": msg.get("location"),
                    "node_id": str(msg.get("node_id") or msg.get("menu_id") or ""),
                    "edge_id": str(msg.get("edge_id") or ""),
                    "block_id": str(msg.get("block_id") or ""),
                    "prefetch_pending": bool(msg.get("prefetch_pending", False)),
                    "current": {"source": what, "who": who, "italic": italic,
                                "character_id": str(msg.get("character_id") or ""),
                                "node_id": str(msg.get("node_id") or "")},
                    "choices": [{"source": choice} for choice in choices],
                    "menu_active": menu_active,
                    "prefetch_menu_id": str(msg.get("prefetch_menu_id") or ""),
                    **{key:msg[key] for key in ('route_context','menu_location','prompt_identity','choice_source') if key in msg},
                })
            else:
                self.text_received.emit(who, what, italic, choices, menu_active)


    @staticmethod
    def accept_wire_message(msg):
        if msg.pop('verified_screen_prefetch', None) is True:
            if msg.get('type') == 'prefetch':
                return False
            msg['prefetch'] = []
        return True

    def accept_rpgmaker_connection(self, message):
        if message.get('engine') not in ('rpgmaker_mv', 'rpgmaker_mz'):
            return True
        session, graph = message.get('session_id'), message.get('graph_id')
        port = message.get('control_port')
        with self._visible_lock:
            if not session or session != self.expected_session or not graph:
                return False
            endpoint = self.rpgmaker_endpoint
            if endpoint:
                return endpoint[:2] == (session, graph) and (port is None or endpoint[2] == port)
            if message.get('type') in ('hook_ready', 'presentation_ready'):
                if type(port) is not int or not 1 <= port <= 65535:
                    return False
                self.rpgmaker_endpoint = (session, graph, port)
            return True

    def prepare_flash_current(self, msg):
        source = unquote(str(msg.pop('text_uri', ''))).replace('\r\n', '\n').replace('\r', '\n').strip()
        msg['current_segment'] = {'source':source, 'display_text':source}
        if source and self.flash_prefetch_provider:
            msg.update(prefetch=[], prefetch_pending=True)

    def receive_packet(self, data, *, native_bridge=False):
        # Socket currents publish their structured event on the independent worker.
        archive_only = isinstance(data, DecodedPacket)
        if archive_only:
            msg = data.message
        else:
            if not data:
                return
            try:
                msg = json.loads(data.decode('utf-8'))
            except (ValueError, UnicodeError) as error:
                journal.emit('game', 'hook.packet_invalid', level='WARNING', error_code=type(error).__name__)
                return
            if not isinstance(msg, dict) or (not native_bridge and not self.accept_wire_message(msg)):
                return
        kind = msg.get('type')
        engine = str(msg.get("engine") or "")
        session_id = str(msg.get("session_id") or "")
        # Foreign hooks can omit engine (Ren'Py). Their ready/control messages
        # must not replace the selected game's session or protocol state.
        if (
            self.expected_session
            and session_id != self.expected_session
        ):
            journal.diagnostic('game', 'game.hookserver', '[HookServer] Ignoring stale game session')
            return

        if not archive_only:
            _, size = self.restore_archive_history(msg, len(data))
            if size is None:
                return

        if native_bridge:
            if kind == 'prefetch' and msg.get('verified_screen_prefetch') is True and not self._accept_native_screen_lookahead(msg):
                return
            self._observe_native_screen(msg)

        flash_provider = None
        if engine == 'flash_avm1' and kind in ('current', 'route_invalidated', 'hook_ready'):
            token = self._flash_forecast.invalidate()
        if engine == "flash_avm1" and msg.get('type') == 'current':
            # AVM1 has no JSON encoder. Its URI-encoded whole-screen text is
            # decoded here, then follows the ordinary translation pipeline.
            if not archive_only:
                self.prepare_flash_current(msg)
            if msg['current_segment']['source']:
                flash_provider = self.flash_prefetch_provider

        if engine == 'flash_avm1' and msg.get('type') == 'presentation_snapshot':
            for unit in msg.get('units',[]):
                unit['source'] = unquote(unit.pop('source_uri'))
                if 'markup_uri' in unit:
                    unit['markup'] = unquote(unit.pop('markup_uri'))
                family = unquote(unit.pop('font_uri', ''))
                generic = {'_serif':'serif', '_sans':'sans-serif'}.get(family)
                if family and family not in ('undefined', 'null'):
                    unit['typography'] = {'font':{'id':'css:'+generic if generic else 'flash:'+family,
                                                 'family':generic or family}}
        if engine == 'flash_avm1' and 'request_id_uri' in msg:
            msg['request_id'] = unquote(msg.pop('request_id_uri'))

        kind=msg.get('type')
        scope=(session_id,msg.get('graph_id'))
        current_first=(kind=='current' and msg.get('render_pack')==1 and self.runtime_ready_for(msg))
        if current_first and not archive_only:
            self.emit_current_text(msg)

        # Host-only queued observations belong to the structured text event.
        # Sending them through the general message bus as well repeats the
        # entire native history bundle through every subscriber/SDK boundary.
        self.message_received.emit({key:value for key,value in msg.items()
                                    if key not in ('_queued_currents','_display_suppressed')})

        if kind == 'runtime_ready':
            self._ready_runtime=scope
        if kind == 'capture_failed':
            journal.emit('game','hook.capture_failed',level='WARNING',
                stage=msg.get('stage'),error_code=msg.get('error_code'),frames=msg.get('frames'))

        if kind == 'current' and not current_first and not archive_only:
            self.emit_current_text(msg)
        if flash_provider is not None:
            def deliver(rows):
                if self.flash_prefetch_provider is flash_provider and self.expected_session in ('', session_id):
                    packet = {key: msg[key] for key in ('engine', 'session_id', 'graph_id', 'state_version', 'node_id', 'event_seq', 'protocol_version') if key in msg}
                    screen = bool(msg.get('screen_text'))
                    self.message_received.emit(dict(packet, type='prefetch', screen_text=screen,
                        verified_screen_prefetch=screen, prefetch=[dict(row, screen_text=screen,
                        entry_type='interface' if screen else 'dialogue') for row in rows]))
            self._flash_forecast.submit(lambda: flash_provider(msg), deliver, token)


