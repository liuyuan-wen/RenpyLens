"""Detect and reversibly instrument Windows AVM1 Flash projectors."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import struct
import uuid
import zlib

from flash_avm1 import CONTROL_LABEL_MARKER, probe_actions, snapshot_text_marker


PROJECTOR_MAGIC = b"\x56\x34\x12\xfa"


def projector_version(path: str) -> int | None:
    """Inspect only the EXE header, projector trailer and embedded SWF header."""
    try:
        with open(path, "rb") as handle:
            if handle.read(2) != b"MZ":
                return None
            handle.seek(0, os.SEEK_END)
            length = handle.tell()
            if length < 18:
                return None
            handle.seek(-8, os.SEEK_END)
            magic, size = struct.unpack("<4sI", handle.read(8))
            if magic != PROJECTOR_MAGIC or not 8 <= size <= length - 10:
                return None
            handle.seek(length - 8 - size)
            header = handle.read(8)
            return header[3] if header[:3] in (b"FWS", b"CWS") else None
    except OSError:
        return None


def decode_swf(data: bytes) -> bytes:
    if data[:3] == b"CWS":
        data = b"FWS" + data[3:8] + zlib.decompress(data[8:])
    if len(data) < 14 or data[:3] != b"FWS":
        raise ValueError("Only FWS/CWS Flash movies are supported")
    if struct.unpack_from("<I", data, 4)[0] != len(data):
        raise ValueError("Invalid SWF length")
    return data


def inject_probe(data: bytes, socket_port: int, session_id: str) -> bytes:
    data = decode_swf(data)
    if data[3] < 7:
        raise ValueError("Flash text capture requires SWF version 7 or later")
    rect_size = (5 + 4 * (data[8] >> 3) + 7) // 8
    pos = 8 + rect_size + 4
    first_frame = None
    while pos + 2 <= len(data):
        start = pos
        header = struct.unpack_from("<H", data, pos)[0]
        code, size = header >> 6, header & 63
        pos += 2
        if size == 63:
            size = struct.unpack_from("<I", data, pos)[0]
            pos += 4
        if pos + size > len(data):
            raise ValueError("Truncated SWF tag")
        if code == 82 or (code == 69 and size and data[pos] & 8):
            raise ValueError("AS3 movies are not supported; Flash capture requires AS1/AS2")
        if code == 1 and first_frame is None:
            first_frame = start
        if code == 0:
            break
        pos += size
    if first_frame is None:
        raise ValueError("Movie has no first frame")
    # Mark control captions and fields already covered by native text snapshots.
    from flash_text import _control_labels, _rect_end, _tags, _timeline, _timelines
    timelines = _timelines(data)
    labels = _control_labels(timelines)
    snapshot_fields = {
        struct.unpack_from("<H", payload)[0]
        for tags in timelines.values() for code, payload in tags
        if code == 37 and payload[_rect_end(payload, 2) + 1] & 4
    }
    if labels or snapshot_fields:

        def mark_tags(stream, offset, mark=False):
            frames = _timeline(_tags(stream, offset))
            frame = 0
            first_showframe = None
            result = bytearray()
            while offset + 2 <= len(stream):
                start = offset
                header = struct.unpack_from("<H", stream, offset)[0]
                code, length = header >> 6, header & 63
                offset += 2
                if length == 63:
                    length = struct.unpack_from("<I", stream, offset)[0]
                    offset += 4
                payload = stream[offset:offset + length]
                offset += length
                if code == 39:
                    symbol = struct.unpack_from("<H", payload)[0]
                    replacement = payload[:4] + mark_tags(payload, 4, symbol in labels)[0]
                    if replacement != payload:
                        result.extend(struct.pack("<HI", (code << 6) | 63, len(replacement)) + replacement)
                        continue
                if code == 1:
                    actions = CONTROL_LABEL_MARKER[:-1] if mark else b""
                    mark = False
                    for depth, item in frames[frame].items():
                        if item.symbol in snapshot_fields and item.first_frame == frame + 1:
                            actions += snapshot_text_marker(depth)
                    if actions:
                        actions += b"\0"
                        result.extend(struct.pack("<HI", (12 << 6) | 63, len(actions)) + actions)
                    if first_showframe is None:
                        first_showframe = len(result)
                    frame += 1
                result.extend(stream[start:offset])
            return bytes(result), first_showframe

        header_end = 8 + rect_size + 4
        # Retain the original tag encodings, including long tag headers.
        marked, first_showframe = mark_tags(data, header_end)
        data = data[:header_end] + marked
        first_frame = header_end + first_showframe
    payload = probe_actions(socket_port, session_id)
    tag = struct.pack("<HI", (12 << 6) | 63, len(payload)) + payload
    result = bytearray(data[:first_frame] + tag + data[first_frame:])
    struct.pack_into("<I", result, 4, len(result))
    return bytes(result)


def patch_projector(data: bytes, socket_port: int, session_id: str) -> bytes:
    if data[:2] != b"MZ" or data[-8:-4] != PROJECTOR_MAGIC:
        raise ValueError("Not a Flash projector EXE")
    size = struct.unpack_from("<I", data, len(data) - 4)[0]
    offset = len(data) - 8 - size
    if size < 8 or offset < 2:
        raise ValueError("Invalid Flash projector trailer")
    original = data[offset:-8]
    patched = inject_probe(original, socket_port, session_id)
    if original[:3] == b"CWS":
        patched = b"CWS" + patched[3:8] + zlib.compress(patched[8:])
    return data[:offset] + patched + PROJECTOR_MAGIC + struct.pack("<I", len(patched))


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _atomic_write(path: Path, data: bytes):
    temp = path.with_name(f".{path.name}.{uuid.uuid4().hex}.tmp")
    try:
        with temp.open("wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temp, path)
    finally:
        if temp.exists():
            temp.unlink()


def _state_paths(executable: Path):
    directory = executable.parent / ".renpylens"
    return directory / (executable.name + ".original"), directory / (executable.name + ".json")


def _load_original(executable: Path, backup: Path, manifest: Path) -> bytes:
    current = executable.read_bytes()
    if not backup.exists() and not manifest.exists():
        return current
    state = json.loads(manifest.read_text(encoding="utf-8"))
    original = backup.read_bytes()
    if _sha256(original) != state["original_sha256"]:
        raise ValueError(f"Flash backup has changed: {backup}")
    if _sha256(current) not in (state["original_sha256"], state["patched_sha256"]):
        raise ValueError(f"Game EXE has changed since hook installation; backup retained at {backup}")
    return original


def install_flash_hook(exe_path: str, socket_port: int, session_id: str) -> tuple[bool, str]:
    executable = Path(exe_path)
    backup, manifest = _state_paths(executable)
    try:
        original = _load_original(executable, backup, manifest)
        patched = patch_projector(original, socket_port, session_id)
        state = {
            "engine": "flash_avm1", "session_id": session_id,
            "original_sha256": _sha256(original), "patched_sha256": _sha256(patched),
        }
        backup.parent.mkdir(exist_ok=True)
        if not backup.exists():
            _atomic_write(backup, original)
        previous_manifest = manifest.read_bytes() if manifest.exists() else None
        _atomic_write(manifest, json.dumps(state, indent=2).encode("utf-8"))
        try:
            _atomic_write(executable, patched)
        except OSError:
            if previous_manifest is not None:
                _atomic_write(manifest, previous_manifest)
            raise
        return True, f"Injected Flash text bridge: {executable}"
    except (OSError, ValueError, KeyError, struct.error, zlib.error) as exc:
        return False, f"Failed to install Flash text bridge: {exc}"


def uninstall_flash_hook(exe_path: str) -> tuple[bool, str]:
    executable = Path(exe_path)
    backup, manifest = _state_paths(executable)
    if not backup.exists() and not manifest.exists():
        return True, "Flash text bridge is not installed"
    try:
        original = _load_original(executable, backup, manifest)
        _atomic_write(executable, original)
        manifest.unlink()
        backup.unlink()
        if not any(backup.parent.iterdir()):
            backup.parent.rmdir()
        return True, "Flash text bridge removed"
    except (OSError, ValueError, KeyError) as exc:
        return False, f"Failed to remove Flash text bridge: {exc}"
