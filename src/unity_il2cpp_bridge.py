"""Unity IL2CPP detection and transport using the public native runtime API."""
from __future__ import annotations

from pathlib import Path
import re
import struct

from unity_bridge import UnityBridge
from native_engines.detection import check_backend as _native_backend


def check_backend():
    return _native_backend("Unity IL2CPP")


def detect_unity_il2cpp(exe_path: str) -> tuple[Path, str] | None:
    executable = Path(exe_path)
    if executable.suffix.lower() != ".exe":
        return None
    root = executable.parent
    data = root / (executable.stem + "_Data")
    metadata = data / "il2cpp_data/Metadata/global-metadata.dat"
    if not all(path.is_file() for path in (
        root / "UnityPlayer.dll", root / "GameAssembly.dll", metadata,
    )):
        return None
    try:
        with executable.open("rb") as stream:
            header = stream.read(64)
            if len(header) != 64 or header[:2] != b"MZ":
                return None
            stream.seek(struct.unpack_from("<I", header, 60)[0])
            signature = stream.read(6)
            if signature not in (b"PE\0\0\x64\x86", b"PE\0\0\x4c\x01"):
                return None
        with metadata.open("rb") as stream:
            if stream.read(4) != b"\xaf\x1b\xb1\xfa":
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


class UnityIl2CppBridge(UnityBridge):
    engine_label = "Unity (IL2CPP)"

    def _detect_player(self, exe_path):
        return detect_unity_il2cpp(exe_path)

    def _spawn_guard(self, exe_path):
        from native_engines.fixed_image import reserve_fixed_image
        return reserve_fixed_image(self.pid, Path(exe_path).parent / 'GameAssembly.dll')

    def _packet(self, payload):
        packet = super()._packet(payload)
        if packet is not None:
            packet["engine"] = "unity_il2cpp"
        return packet
