"""ExHIBIT (Retouch) dialogue capture through the engine's named native API.

Frida owns the instrumentation, not the game. Detaching never terminates an
already running game or leaves bridge files in its installation directory.
"""
from __future__ import annotations

import configparser
from hashlib import file_digest
import os
from pathlib import Path
import struct
import sys

import psutil


PRINT_EXPORT = "?printEx@RetouchPrintManager@@QAEXHHPBD0KK0@Z"
CODECS = {"jp": "cp932", "cns": "gbk", "cnt": "cp950", "en": "cp1252"}
_INDEXED_HISTORY_IMAGE = "179813b6192689a8167deab25416365b6e247be015a0888c403a3a4f059a2195"


def _x86_image(data: bytes) -> bool:
    if data[:2] != b"MZ" or len(data) < 64:
        return False
    offset = struct.unpack_from("<I", data, 60)[0]
    return (data[offset:offset + 4] == b"PE\0\0"
            and data[offset + 4:offset + 6] == b"\x4c\x01")


def retouch_settings(exe_path: str) -> tuple[str, str]:
    """Read the engine's title and default text language, without executing it."""
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    path = Path(exe_path).parent / "ExHIBIT.ini"
    if path.is_file():
        parser.read_string(path.read_bytes().decode("cp932", errors="replace"))
    return (parser.get("setting", "TITLE", fallback=Path(exe_path).stem),
            parser.get("setting", "I18N", fallback="JP").lower())


def is_retouch_game(exe_path: str) -> bool:
    executable = Path(exe_path)
    resident = executable.parent / "resident.dll"
    if executable.suffix.lower() != ".exe" or not resident.is_file():
        return False
    try:
        image = executable.read_bytes()
        engine = resident.read_bytes()
        # The launcher must actually refer to resident.dll. Tools shipped next
        # to a game (e.g. archive utilities) are not alternative game launchers.
        return (_x86_image(image) and _x86_image(engine)
                and b"resident.dll" in image.lower()
                and (b"exhibit" in image.lower() or b"retouch" in image.lower())
                and PRINT_EXPORT.encode("ascii") + b"\0" in engine)
    except OSError:
        return False


def check_backend() -> tuple[bool, str]:
    if sys.platform != "win32":
        return False, "ExHIBIT (Retouch) capture requires Windows"
    try:
        import frida  # noqa: F401 -- loaded only for this native engine
    except ImportError:
        return False, "ExHIBIT (Retouch) capture requires the frida dependency"
    return True, "ExHIBIT (Retouch) bridge ready"


from native_engines.frida_bridge import FridaBridge, _launch_argv


class RetouchBridge(FridaBridge):
    engine_label = "ExHIBIT (Retouch)"

    def __init__(self, session_id, source_path, receive):
        super().__init__(session_id, source_path, receive)
        self._language = "jp"
        self._indexed_history = ""

    def start(self, exe_path, **options):
        _, self._language = retouch_settings(exe_path)
        resident = Path(exe_path).with_name('resident.dll')
        try:
            with resident.open('rb') as stream:
                matches = file_digest(stream, 'sha256').hexdigest() == _INDEXED_HISTORY_IMAGE
            self._indexed_history = str(resident.resolve()) if matches else ""
        except OSError:
            self._indexed_history = ""
        return super().start(exe_path, **options)

    def _source(self):
        import json
        codepage = {'jp':932, 'cns':936, 'cnt':950, 'en':1252}.get(self._language,932)
        presentation = self.source_path.with_name('RetouchPresentation.js').read_text(encoding='utf-8')
        history = ''
        if self._indexed_history:
            asset = self.source_path.with_name('RetouchHistoryPresentation.js')
            if asset.is_file():
                history = asset.read_text(encoding='utf-8')
        config = {'codepage':codepage, 'historyPath':self._indexed_history}
        return ('globalThis.RENPYLENS_RETOUCH=' + json.dumps(config) + ';\n'
                + super()._source() + '\n' + history + '\n' + presentation)

    def _before_detach(self):
        if self._script:
            self._script.exports_sync.shutdown()

    def _packet(self, payload):
        kind = payload.get("type")
        if kind in {'presentation_ready', 'presentation_snapshot', 'presentation_result'}:
            self._sequence += 1
            return {**payload, 'engine':'retouch', 'protocol_version':3,
                    'session_id':self.session_id, 'graph_id':self.graph_id,
                    'event_seq':self._sequence, 'state_version':self._sequence}
        if kind not in {"hook_ready", "dialogue", "bridge_error"}:
            return None
        packet = {"type": kind, "engine": "retouch", "protocol_version": 3,
                  "session_id": self.session_id, "graph_id": self.graph_id}
        if kind == "dialogue":
            codec = CODECS.get(payload.get("language") or self._language, "cp932")
            def decode(key):
                return bytes(payload.get(key, [])).decode(codec, errors="replace").replace("\r\n", "\n").replace("\r", "\n").strip()
            text, speaker = decode("text"), decode("speaker")
            if not text:
                return None
            self._sequence += 1
            packet.update(type="current", event_seq=self._sequence, state_version=self._sequence,
                          **self.dialogue_metadata(payload),
                          current_segment={"source": text, "display_text": text, "who": speaker,
                                           "character_id": f"retouch:{speaker}" if speaker else ""},
                          choice_segments=[], prefetch=[])
        elif kind == "bridge_error":
            packet["message"] = payload["message"]
        return packet

