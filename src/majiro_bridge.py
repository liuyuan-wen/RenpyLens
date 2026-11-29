"""Majiro display observer transport; no extraction is treated as current text."""
import json
from pathlib import Path

from native_engines.captured_text import CapturedTextBridge, single_typeface
from native_engines.majiro import detect_majiro, renderer_contract
from native_engines.majiro_story import MajiroStory
from native_engines.detection import check_backend as _native_backend


def check_backend():
    return _native_backend("Majiro")


class MajiroBridge(CapturedTextBridge):
    engine = "majiro"
    engine_label = "Majiro"
    script_dependencies = (*CapturedTextBridge.script_dependencies, "NativeTextRuntime.js")
    _visible_render = None
    _story = None

    def start(self, exe_path, **options):
        self._visible_render = None
        self.contract = {**renderer_contract(exe_path), "module": Path(exe_path).name}
        self._story = MajiroStory.open(exe_path)
        if self._story:
            self.contract["story_assets"] = {name: size for name, (_, size) in self._story.assets.items()}
        return super().start(exe_path, **options)

    def _source(self):
        return "globalThis.RENPYLENS_MAJIRO=" + json.dumps(self.contract) + ";\n" + super()._source()

    def _packet(self, payload):
        kind = payload.get("type")
        if kind not in ("render_page", "render_typography", "render_lookahead"):
            if kind == "dialogue":
                self._visible_render = None
            return super()._packet(payload)

        lines = []
        typefaces = []
        for row in payload.get("lines", []):
            text = bytes(row["bytes"]).decode(row.get("encoding", "cp932"), errors="replace").strip()
            if text:
                lines.append(text)
                typefaces.append(row.get("font_family"))
        text = "\n".join(lines)
        visit = payload.get("visit", "")
        typography = single_typeface(typefaces, "gdi")
        visible = self._visible_render
        same_page = (visible and visible.get("history_position", {}).get("visit") == visit
                     and visible["current_segment"]["source"] == text)
        if kind == "render_lookahead":
            if not same_page or visible.get("verified_screen_prefetch") or not self._story:
                return None
            node, prefetch, _ = self._story.resolve_page(payload.get("story_position"), text, self.prefetch_count)
            if not node or not prefetch:
                return None
            self._visible_render = {**visible, "verified_screen_prefetch": True}
            self._sequence += 1
            return {"type": "prefetch", "engine": self.engine, "protocol_version": 3,
                    "session_id": self.session_id, "graph_id": self.graph_id, "event_seq": self._sequence,
                    "state_version": visible["state_version"], "history_position": visible["history_position"],
                    "node_id": visible.get("node_id", ""), "what": text, "who": "",
                    "screen_text": True, "verified_screen_prefetch": True,
                    "prefetch": [{**row, "screen_text": True} for row in prefetch]}
        if same_page:
            segment = visible["current_segment"]
            if segment.get("typography", {}) == typography:
                return None
            segment = {**segment, "typography": typography}
            self._visible_render = {**visible, "current_segment": segment}
            self._sequence += 1
            return {"type": "font_update", "engine": self.engine, "protocol_version": 3,
                    "session_id": self.session_id, "graph_id": self.graph_id, "event_seq": self._sequence,
                    "state_version": visible["state_version"], "node_id": visible.get("node_id", ""),
                    "what": text, "who": "", "current_segment": segment}
        if kind == "render_typography":
            return None
        node, prefetch, location = self._story.resolve_page(payload.get("story_position"), text, self.prefetch_count) \
            if self._story and text else ("", [], None)
        route = {"screen_route": True, "prefetch": prefetch, "location": location} if node else {}
        packet = super()._packet({"type": "dialogue", "text": text, "speaker": "", "choices": [],
                                  "typography": typography, "screen_text": True, "visit": visit,
                                  "clear": bool(payload.get("clear")), **route})
        if packet and node:
            packet["node_id"] = node
        self._visible_render = packet
        return packet
