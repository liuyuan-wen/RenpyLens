"""Shared bridge decoding; independent of transport and UI."""
from core import logging as journal
from core.events import Signal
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


class HookProtocol:
    def __init__(self):
        self.expected_session = ""
        self.visible_page = None
        self._ready_runtime = None
        self._native_screen_current = None
        self.flash_prefetch_provider = None
        self.text_received = Signal()
        self.text_event_received = Signal()
        self.fast_current_received = Signal()
        self.prefetch_received = Signal()
        self.message_received = Signal()

    def set_expected_session(self, session_id: str = ""):
        self.expected_session = str(session_id or "")
        self.visible_page = None
        self._ready_runtime = None
        self._native_screen_current = None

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
                        **({'entry_type':'interface'} if screen_route else {}),
                    }
                )
            event = {
                "type": "current",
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
                })
            else:
                self.text_received.emit(who, what, italic, choices, menu_active)


    def receive_packet(self, data: bytes, *, native_bridge=False):
        if not data:
            return

        journal.diagnostic('game', 'game.hookserver', '[HookServer] Data received (… bytes): …', count0=len(data))
        try:
            msg = json.loads(data.decode("utf-8"))
        except Exception as e:
            journal.emit("game", "hook.packet_invalid", level="WARNING", error_code=type(e).__name__)
            return

        if not isinstance(msg, dict):
            journal.diagnostic('game', 'game.hookserver', '[HookServer] Ignoring non-dict payload')
            return
        kind = msg.get('type')
        if not native_bridge and msg.pop('verified_screen_prefetch', None) is True:
            if kind == 'prefetch':
                return
            msg['prefetch'] = []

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

        if native_bridge:
            if kind == 'prefetch' and msg.get('verified_screen_prefetch') is True and not self._accept_native_screen_lookahead(msg):
                return
            self._observe_native_screen(msg)

        if engine == "flash_avm1" and msg.get('type') == 'current':
            # AVM1 has no JSON encoder. Its URI-encoded whole-screen text is
            # decoded here, then follows the ordinary translation pipeline.
            source = unquote(str(msg.pop("text_uri", ""))).replace("\r\n", "\n").replace("\r", "\n").strip()
            msg["current_segment"] = {"source": source, "display_text": source}
            if self.flash_prefetch_provider is not None:
                try:
                    msg["prefetch"] = self.flash_prefetch_provider(msg)
                except Exception as exc:
                    journal.diagnostic('game', 'game.hookserver', '[HookServer] Flash lookahead unavailable: …', exc=exc)
                    self.flash_prefetch_provider = None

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
        current_first=(kind=='current' and msg.get('render_pack')==1 and self._ready_runtime==scope)
        if current_first:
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

        if kind == 'current' and not current_first:
            self.emit_current_text(msg)


