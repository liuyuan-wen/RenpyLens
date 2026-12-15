"""Unity Mono player detection and runtime text transport."""
from __future__ import annotations

import mmap
import json
from pathlib import Path
import re
import struct
import sys

from native_engines.frida_bridge import FridaBridge
from settings_constraints import SETTING_CONSTRAINTS
from fonts.unity_tmp import discover_tmp_bundles


def _prefetch_limit(count):
    return max(0, min(int(count), SETTING_CONSTRAINTS['prefetch_count']['max']))


def detect_unity(exe_path: str) -> tuple[Path, str] | None:
    executable = Path(exe_path)
    if executable.suffix.lower() != ".exe":
        return None
    root = executable.parent
    data = root / (executable.stem + "_Data")
    # Match the player's own data folder; crash reporters and other tools in
    # the same installation must not become separate library entries.
    managed = data / 'Managed'
    if not any((managed / name).is_file() for name in ('UnityEngine.CoreModule.dll', 'UnityEngine.dll')):
        return None
    if (data / 'il2cpp_data/Metadata/global-metadata.dat').is_file():
        return None
    runtimes = (root / 'MonoBleedingEdge/EmbedRuntime/mono-2.0-bdwgc.dll',
                data / 'Mono/mono.dll', data / 'Mono/EmbedRuntime/mono.dll')
    if not any(runtime.is_file() for runtime in runtimes):
        return None
    try:
        with executable.open("rb") as stream:
            header = stream.read(64)
            if len(header) != 64 or header[:2] != b"MZ":
                return None
            stream.seek(struct.unpack_from("<I", header, 60)[0])
            if stream.read(6) not in (b"PE\0\0\x64\x86", b"PE\0\0\x4c\x01"):
                return None
        version = ""
        for name in ("globalgamemanagers", "data.unity3d"):
            asset = data / name
            if asset.is_file():
                with asset.open("rb") as stream:
                    match = re.search(rb"\b((?:6000|20\d\d|[3456])\.\d+\.\d+[abfp]\d+)\x00", stream.read(256))
                if match:
                    version = match[1].decode("ascii")
                    break
        return data.resolve(), version
    except OSError:
        return None


def has_adv_loader(managed: Path) -> bool:
    # Managed metadata names are NUL-terminated. The bridge validates the
    # class and reads the live loader before emitting any ADV packets.
    try:
        with (managed / 'Assembly-CSharp.dll').open('rb') as stream, \
                mmap.mmap(stream.fileno(), 0, access=mmap.ACCESS_READ) as assembly:
            return all(assembly.find(marker) >= 0 for marker in (
                b'#Strings\0', b'ADV_Loader\0', b'LineLoad\0', b'Comand\0', b'SQList\0'))
    except (OSError, ValueError):
        return False


def check_backend() -> tuple[bool, str]:
    if sys.platform != "win32":
        return False, "Unity Mono capture currently requires Windows"
    try:
        import frida  # noqa: F401
    except ImportError:
        return False, "Unity Mono capture requires the frida dependency"
    return True, "Unity Mono bridge ready"


class UnityBridge(FridaBridge):
    engine_label = "Unity (Mono)"
    script_dependencies = ('UnityTextEvents.js', 'UnityPresentation.js')

    def __init__(self, session_id, source_path, receive, prefetch_count=0):
        super().__init__(session_id, source_path, receive)
        self._prefetch_count = _prefetch_limit(prefetch_count)
        self._presentation_page = None
        self._unity_version = ''

    def _detect_player(self, exe_path):
        return detect_unity(exe_path)

    def start(self, exe_path, *, arguments="", working_directory=None, attach=False, pid=None):
        detected = self._detect_player(exe_path)
        self._unity_version = detected[1] if detected else ''
        return super().start(exe_path, arguments=arguments, working_directory=working_directory,
                             attach=attach, pid=pid)

    @property
    def prefetch_count(self):
        return self._prefetch_count

    @prefetch_count.setter
    def prefetch_count(self, count):
        self._prefetch_count = _prefetch_limit(count)
        if self.connected:
            self._script.exports_sync.configureprefetch(self._prefetch_count)

    def _source(self):
        dependencies = [self.source_path.with_name(name).read_text('utf-8') for name in self.script_dependencies]
        config = f'globalThis.RENPYLENS_UNITY_PREFETCH_LIMIT = {self._prefetch_count};'
        config += '\nglobalThis.RENPYLENS_UNITY_TMP_BUNDLES = ' + json.dumps(
            discover_tmp_bundles(self._unity_version), ensure_ascii=True) + ';'
        return '\n'.join((config, *dependencies, super()._source()))

    def _before_detach(self):
        if self._script:
            self._script.exports_sync.shutdown()

    def _packet(self, payload):
        kind = payload.get("type")
        if kind == "lookahead":
            page = self._presentation_page
            if not page or len(page) != 3 or (payload.get('visit'), payload.get('node_id')) != (page[0], page[2]):
                return None
            self._sequence += 1
            return dict(type='prefetch', engine='unity_mono', session_id=self.session_id, graph_id=self.graph_id,
                        protocol_version=3, state_version=page[1], event_seq=self._sequence, node_id=page[2],
                        prefetch=payload.get('prefetch', [])[:self.prefetch_count])
        if kind and kind.startswith('presentation_'):
            self._sequence += 1
            packet = {**payload, 'engine':'unity_mono', 'protocol_version':3,
                      'session_id':self.session_id, 'graph_id':self.graph_id,
                      'event_seq':self._sequence, 'state_version':self._sequence}
            if kind == 'presentation_snapshot' and (visit := packet.pop('visit', '')):
                page = self._presentation_page
                if not page or visit != page[0]:
                    return None
                packet['units'] = [
                    {**unit, 'state_version': page[1]} if unit.get('role') in ('dialogue', 'choice', 'speaker') else unit
                    for unit in packet['units']
                ]
            return packet
        if kind not in {"hook_ready", "dialogue", "bridge_error", "position_reset"}:
            return None
        packet = {"type": kind, "engine": "unity_mono", "protocol_version": 3,
                  "session_id": self.session_id, "graph_id": self.graph_id}
        if kind == "position_reset":
            self._presentation_page = None
            self._sequence += 1
            packet.update(type="route_invalidated", reason=payload.get("reason", "load"),
                          event_seq=self._sequence, state_version=self._sequence)
        if kind == "dialogue":
            text = str(payload.get("text") or "").strip()
            speaker = str(payload.get("speaker") or "").strip()
            choices = []
            for index, value in enumerate(payload.get("choices", [])):
                if value is None:
                    continue
                raw = str(value)
                caption = raw.strip() or raw
                if caption:
                    choices.append({"source": caption, "display_text": caption,
                                    "choice_index": index, "edge_id": f"{self._sequence + 1}:{index}"})
            if not text and not choices and payload.get("clear") is not True:
                return None
            self._sequence += 1
            screen = bool(payload.get("screen_text"))
            packet.update(type="current", event_seq=self._sequence, state_version=self._sequence,
                          screen_text=screen, menu_active=bool(choices), **self.dialogue_metadata(payload),
                          current_segment={"source": text, "display_text": text, "who": speaker,
                                           "character_id": str(payload.get('character_id') or f"unity:{speaker}") if speaker else "",
                                           "screen_text": screen},
                          choice_segments=choices,
                          prefetch=payload.get('prefetch', [])[:self._prefetch_count] if text and not choices and not screen else [])
            visit, node = payload.get('visit'), payload.get('node_id')
            if visit and node and not screen:
                packet['node_id'] = node
                packet['menu_id'] = payload.get('menu_id', '')
                self._presentation_page = visit, packet['state_version'], node
            else:
                self._presentation_page = None
        elif kind == "bridge_error":
            packet["message"] = payload["message"]
        return packet
