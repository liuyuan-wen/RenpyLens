"""Legacy Alice display observers on the shared live-text protocol."""
import json
import sys

from native_engines.alice_legacy import system3_contract, system3_disk_pages, xsystem35_contract
from native_engines.captured_text import CapturedTextBridge, single_typeface
from native_engines.frida_bridge import FridaBridge


def check_backend():
    if sys.platform != "win32":
        return False, "Legacy Alice capture currently requires Windows"
    try:
        import frida  # noqa: F401
    except ImportError:
        return False, "Legacy Alice capture requires frida"
    return True, "Legacy Alice text bridge ready"


class AliceLegacyBridge(CapturedTextBridge):
    def __init__(self, session_id, source_path, receive, engine, prefetch_count=0):
        super().__init__(session_id, source_path, receive, prefetch_count)
        self.engine = engine
        self.contract = {}
        self.disk_pages = None
        self.engine_label = {"xsystem35": "AliceSoft xsystem35", "system3_sdl": "AliceSoft System3 SDL"}[engine]

    def start(self, exe_path, **options):
        self.contract = (xsystem35_contract if self.engine == "xsystem35" else system3_contract)(exe_path)
        self.contract['prefetch_count'] = self.prefetch_count
        if self.engine == 'system3_sdl' and self.contract.get('route'):
            self.disk_pages = system3_disk_pages(exe_path)
            if self.disk_pages:
                self.contract['route']['pages'] = self.disk_pages.runtime()
        return super().start(exe_path, **options)

    def _source(self):
        presenter = ''
        if self.contract.get('presentation'):
            asset = 'XSystem35Presentation.js' if self.engine == 'xsystem35' else 'System3Presentation.js'
            presenter = self.source_path.with_name(asset).read_text('utf-8') + '\n'
        return ("globalThis.RENPYLENS_ALICE_LEGACY=" + json.dumps(self.contract) + ";\n" +
                self.source_path.with_name("NativeTextRuntime.js").read_text("utf-8") + "\n" +
                presenter + FridaBridge._source(self))

    def presentation(self, message):
        if self.contract.get('presentation') and message.get('action') == 'apply':
            from native_engines.alice_presentation import page_mask
            units = []
            for unit in message.get('units', []):
                text = unit.get('translation')
                if isinstance(text, str) and unit.get('prompt') == '▼':
                    text = text.rstrip().removesuffix('\n▼').rstrip()
                units.append({**unit, 'native_mask': page_mask(text, unit.get('width'), unit.get('height'),
                    unit.get('size'), unit.get('fallback_fonts', []))})
            message = {**message, 'units': units}
        return super().presentation(message)

    def _packet(self, payload):
        if payload.get("type") == "render_page":
            text = []
            rows = payload.get("rows", [])
            typography = single_typeface((row.get('font_family') for row in rows), 'sdl_ttf')
            if rows and all("x" in row and "y" in row for row in rows):
                lines = {}
                for row in sorted(rows, key=lambda item: (item.get("layer", 0), item["y"], item["x"])):
                    lines.setdefault((row.get("layer", 0), row["y"]), []).append(row["text"])
                rows = [{"text": "".join(parts)} for parts in lines.values()]
            for row in rows:
                value = row.get("text")
                if value is None:
                    value = bytes(row["bytes"]).decode(row.get("encoding", "cp932"), errors="strict")
                if value.strip():
                    text.append(value)
            route = payload.get('route') if self.contract.get('route') else None
            payload = {"type": "dialogue", "text": "\n".join(text), "screen_text": True,
                       "visit": payload["visit"], "speaker": "", "choices": [], "clear": not text,
                       "typography": typography}
            if route and text:
                location = route['location']
                if not self.disk_pages:
                    payload.update(screen_route=True, prefetch=route.get('items', []), location=location)
                elif self.disk_pages.matches_current(location['page'], location['position'], text):
                    following = self.disk_pages.successors(location['page'], location['position'],
                                                           self.prefetch_count, len(text))
                    payload.update(screen_route=True, prefetch=following, location=location)
            packet = super()._packet(payload)
            if self.contract.get('presentation'):
                self._presentation_page = payload['visit'], packet['state_version']
            return packet
        return super()._packet(payload)
