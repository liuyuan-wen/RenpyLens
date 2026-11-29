"""Transport for actual GDI text draw calls, using shared screen-text events."""
import json
import sys
from native_engines.captured_text import CapturedTextBridge, single_typeface
from native_engines.frida_bridge import FridaBridge
from native_engines.gdi_text import clickteam_dialogue_contract


def check_backend():
    if sys.platform != "win32":
        return False, "Native GDI text capture currently requires Windows"
    try:
        import frida  # noqa: F401
    except ImportError:
        return False, "Native GDI text capture requires frida"
    return True, "Native GDI text bridge ready"


class GdiTextBridge(CapturedTextBridge):
    def __init__(self, session_id, source_path, receive, engine):
        super().__init__(session_id, source_path, receive)
        self.engine = engine
        self.engine_label = {"system39": "AliceSoft System3.9", "clickteam": "Clickteam Fusion"}[engine]
        self.dialogue = None

    def start(self, exe_path, **options):
        if self.engine == 'clickteam':
            self.dialogue = clickteam_dialogue_contract(exe_path)
        return super().start(exe_path, **options)

    def _source(self):
        dependencies = [self.source_path.with_name('NativeTextRuntime.js').read_text('utf-8')]
        if self.dialogue:
            dependencies += [f'globalThis.RENPYLENS_CLICKTEAM_DIALOGUE = {json.dumps(self.dialogue)};',
                             self.source_path.with_name('ClickteamDialoguePresentation.js').read_text('utf-8')]
        return '\n'.join((*dependencies, FridaBridge._source(self)))

    def _packet(self, payload):
        if payload.get('type') == 'clickteam_dialogue' and self.dialogue:
            visit = payload.get('visit')
            packet = super()._packet({'type':'dialogue', 'text':payload.get('text'),
                                      'visit':visit, 'screen_text':True, 'clear':payload.get('clear') is True})
            if packet and visit:
                self._presentation_page = visit, packet['state_version']
            return packet
        if payload.get("type") == "clear":
            payload = {**payload, "type": "render_page", "rows": [], "clear": True}
        if payload.get("type") == "render_page":
            lines = {}
            families = []
            for item in payload.get("rows", []):
                text = item.get("text")
                if text is None:
                    charset = int(item.get("charset", 128))
                    codec = item.get("encoding") or {0: "cp1252", 128: "cp932", 129: "cp949", 134: "gbk", 136: "big5",
                             161: "cp1253", 162: "cp1254", 163: "cp1258", 177: "cp1255",
                             178: "cp1256", 186: "cp1257", 204: "cp1251", 222: "cp874",
                             238: "cp1250"}.get(charset)
                    if not codec:
                        raise ValueError(f"Unsupported displayed font charset: {charset}")
                    text = bytes(item["bytes"]).decode(codec, errors="strict")
                if text:
                    key = (item.get("dc", ""), int(item.get("y", 0)))
                    lines.setdefault(key, []).append((int(item.get("x", 0)), text))
                    if text.strip():
                        families.append(item.get('font_family'))
            text = "\n".join("".join(value for _, value in sorted(row))
                             for _, row in sorted(lines.items(), key=lambda item: item[0][1]))
            payload = {"type": "dialogue", "text": text, "screen_text": True,
                       "visit": payload.get("visit"), "speaker": "", "choices": [],
                       "typography": single_typeface(families, 'gdi'),
                       "clear": payload.get("clear") is True or payload.get("rows") == []}
        return super()._packet(payload)
