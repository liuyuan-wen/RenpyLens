"""Bounded reads of local Ren'Py archive members, without extracting files."""
from dataclasses import dataclass
from io import BytesIO
from pathlib import Path
import zlib


MAX_ARCHIVE_RESOURCE = 32 * 1024 * 1024
_MAX_ARCHIVE_INDEX = 32 * 1024 * 1024


@dataclass(frozen=True)
class RpaResource:
    archive: Path
    name: str
    segments: object
    key: int
    archive_size: int

    def __str__(self):
        return f"{self.archive}::{self.name}"

    def open(self, mode="rb"):
        from renpy_character_extractor import _entry_prefix
        chunks, size = [], 0
        if not isinstance(self.segments, (list, tuple)) or not self.segments:
            raise ValueError("Invalid RPA resource entry")
        with self.archive.open("rb") as handle:
            for segment in self.segments:
                if not isinstance(segment, (list, tuple)) or len(segment) < 2:
                    raise ValueError("Invalid RPA resource segment")
                offset, length = int(segment[0]) ^ self.key, int(segment[1]) ^ self.key
                if len(segment) >= 3 and segment[2] and not isinstance(segment[2], (bytes, str)):
                    raise ValueError("Invalid RPA resource prefix")
                prefix = _entry_prefix(segment[2]) if len(segment) >= 3 else b""
                size += length + len(prefix)
                if offset < 0 or length < 0 or offset + length > self.archive_size or size > MAX_ARCHIVE_RESOURCE:
                    raise ValueError("Invalid or oversized RPA resource")
                handle.seek(offset)
                data = handle.read(length)
                if len(data) != length:
                    raise ValueError("Incomplete RPA resource")
                chunks.append(prefix + data)
        return BytesIO(b"".join(chunks))


def iter_rpa_resources(path, extensions):
    from renpy_character_extractor import _archive_name, _safe_unpickle
    archive_size = path.stat().st_size
    with path.open("rb") as handle:
        header = handle.read(40)
        if header.startswith(b"RPA-3.0 "):
            index_offset, key = int(header[8:24], 16), int(header[25:33], 16)
        elif header.startswith(b"RPA-2.0 "):
            index_offset, key = int(header[8:24], 16), 0
        else:
            raise ValueError("Unsupported RPA archive")
        if index_offset < 25 or not 0 < archive_size - index_offset <= _MAX_ARCHIVE_INDEX:
            raise ValueError("Invalid or oversized RPA index")
        handle.seek(index_offset)
        decoder = zlib.decompressobj()
        data = decoder.decompress(handle.read(), _MAX_ARCHIVE_INDEX)
        if not decoder.eof:
            raise ValueError("Invalid or oversized RPA index")
        index = _safe_unpickle(data)
    if not isinstance(index, dict):
        raise ValueError("Invalid RPA index")
    for raw_name, segments in index.items():
        name = _archive_name(raw_name).replace("\\", "/")
        if Path(name).suffix.lower() in extensions:
            yield RpaResource(path, name, segments, key, archive_size)
