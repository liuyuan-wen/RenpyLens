"""Lossless storage for dialogue history through the JSON storage service."""
import base64
import zlib


_PREFIX = "z1:"
_MIN_BYTES = 256


def compact_context_json(value: str) -> str:
    if value.startswith(_PREFIX):
        return value
    data = value.encode("utf-8")
    if len(data) < _MIN_BYTES:
        return value
    packed = _PREFIX + base64.b64encode(zlib.compress(data, level=3)).decode("ascii")
    return packed if len(packed) < len(data) else value


def expand_context_json(value: str) -> str:
    if not value.startswith(_PREFIX):
        return value
    data = base64.b64decode(value[len(_PREFIX):], validate=True)
    return zlib.decompress(data).decode("utf-8")
