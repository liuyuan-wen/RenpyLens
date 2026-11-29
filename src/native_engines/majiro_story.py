"""Direct successors of verified plaintext Majiro message instructions."""
from functools import lru_cache
from hashlib import sha256
from pathlib import Path
import re
import struct

_ARCHIVE_V1 = b"MajiroArcV1.000\0"
_SCRIPT_V1 = b"MajiroObjV1.000\0"
_DIALOGUE_VM_IMAGE = "5b1b535f5cf3275996c5026b3f46b3679733a3115da81b7b85db5c2d45d6fcc7"
_PAUSE = b"\x42\x08\x02\x00p\x00"
_CLEAR = b"\x42\x08\x02\x00w\x00"
_NEWLINE = (b"\x42\x08\x02\x00n\x00", b"\x42\x08\x02\x00N\x00")
_ASSET = re.compile(rb"[a-z0-9_.-]{1,112}\.mjo", re.I)
_SPEAKER = re.compile(r"^【([^【】]+)】(.*)$")


class MajiroStory:
    """Read the stock v1 scenario index and only consider plain script members."""

    @classmethod
    def open(cls, executable):
        path = Path(executable)
        try:
            if sha256(path.read_bytes()).hexdigest() != _DIALOGUE_VM_IMAGE:
                return None
            story = cls(path.with_name("scenario.arc"))
        except (OSError, ValueError, struct.error):
            return None
        return story if story.assets else None

    def __init__(self, path):
        self.path = path
        self.assets = {}
        self.bytecode = lru_cache(maxsize=8)(self._bytecode)
        with path.open("rb") as stream:
            signature, count, names, data = struct.unpack("<16sIII", stream.read(28))
            archive_size = path.stat().st_size
            if (signature != _ARCHIVE_V1 or not 1 <= count <= 16384 or names != 28 + 8 * (count + 1)
                    or not names < data <= min(archive_size, names + 1_048_576)):
                raise ValueError("Invalid Majiro scenario index")
            offsets = [offset for _, offset in struct.iter_unpack("<II", stream.read(names - 28))]
            labels = stream.read(data - names).split(b"\0")
            if len(offsets) != count + 1 or len(labels) != count + 1:
                raise ValueError("Incomplete Majiro scenario index")
            for label, start, end in zip(labels, offsets, offsets[1:]):
                if _ASSET.fullmatch(label) and data <= start < end <= archive_size and end - start >= 32:
                    name = label.decode("ascii").lower()
                    if name in self.assets:
                        raise ValueError("Ambiguous Majiro scenario source")
                    stream.seek(start)
                    if stream.read(16) != _SCRIPT_V1:
                        continue
                    _, _, functions = struct.unpack("<III", stream.read(12))
                    bytecode_start = start + 32 + 8 * functions
                    if bytecode_start >= end or end - bytecode_start > 1_048_576:
                        continue
                    stream.seek(bytecode_start - 4)
                    size, = struct.unpack("<I", stream.read(4))
                    if size == end - bytecode_start:
                        self.assets[name] = bytecode_start, size

    def _bytecode(self, asset):
        offset, size = self.assets[asset]
        with self.path.open("rb") as stream:
            stream.seek(offset)
            data = stream.read(size)
        return data if len(data) == size else b""

    def resolve_page(self, observation, current, limit):
        if not isinstance(observation, dict):
            return "", [], None
        name, start, pause = (observation.get(key) for key in ("asset", "offset", "pause"))
        layout = self.assets.get(name) if isinstance(name, str) else None
        if (not layout or observation.get("size") != layout[1] or type(start) is not int
                or type(pause) is not int or not 0 <= start < pause < layout[1]):
            return "", [], None
        try:
            code = self.bytecode(name)
            page = _parse_page(code, start)
            if page != (current, pause + len(_PAUSE)):
                return "", [], None
            proof = observation.get("checksums", {})
            if not isinstance(proof, dict):
                return "", [], None
            cursor = page[1]
            if not _matches_checksum(code, start, cursor, proof):
                return "", [], None
            candidates = []
            for _ in range(limit):
                if not code.startswith(_CLEAR, cursor):
                    break
                cursor += len(_CLEAR)
                while code.startswith(b"\x3a\x08", cursor) and cursor + 4 <= start + 2048:
                    cursor += 4
                following = _parse_page(code, cursor)
                if following is None or not _matches_checksum(code, start, following[1], proof):
                    break
                text, end = following
                candidates.append({"source": text, "node_id": _node(name, cursor),
                                   "location": _location(name, cursor)})
                cursor = end
            return _node(name, start), candidates, _location(name, start)
        except (OSError, UnicodeDecodeError):
            return "", [], None


def _node(asset, offset):
    return f"majiro:{asset}:{offset}"


def _location(asset, offset):
    return {"file": asset, "offset": offset}


def _matches_checksum(code, start, end, proof):
    size = end - start
    return 0 < size <= 2048 and sha256(code[start:end]).hexdigest() == proof.get(str(size))


def _parse_page(code, start):
    cursor, display = start, []
    while cursor < start + 2048 and len(display) < 24:
        if not code.startswith(b"\x40\x08", cursor) or cursor + 4 > len(code):
            return None
        size, = struct.unpack_from("<H", code, cursor + 2)
        end = cursor + 4 + size
        if size < 2 or end + 2 > len(code) or end > start + 2048 or code[end - 1] != 0:
            return None
        raw = code[cursor + 4:end - 1]
        if any(value < 32 or value == 127 for value in raw) or code[end:end + 2] != b"\x41\x08":
            return None
        text = raw.decode("cp932").strip()
        if not display and (speaker := _SPEAKER.fullmatch(text)):
            name, text = speaker.groups()
            display.append(name.strip())
            text = text.strip()
        # Any other inline speaker marker or substitution is unproven.
        if not text or "【" in text or "】" in text or "\\" in text:
            return None
        display.append(text)
        cursor = end + 2
        if code.startswith(_PAUSE, cursor):
            return "\n".join(display), cursor + len(_PAUSE)
        if not code.startswith(_NEWLINE, cursor):
            return None
        cursor += len(_NEWLINE[0])
    return None

