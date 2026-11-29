"""Encoding for full render candidate batches on the repository service."""
import base64
import json
import zlib

from .contracts import ServiceError


def encode_render_rows(rows):
    contents = json.dumps(rows, ensure_ascii=False, allow_nan=False, separators=(',', ':')).encode('utf-8')
    return base64.b64encode(zlib.compress(contents, level=1)).decode('ascii')


def _reject_json_constant(value):
    raise ValueError('Nonfinite render candidate value: '+value)


def decode_render_rows(payload):
    try:
        contents = zlib.decompress(base64.b64decode(payload, validate=True))
        rows = json.loads(contents, parse_constant=_reject_json_constant)
    except (TypeError, ValueError, zlib.error) as error:
        raise ServiceError('INVALID_VALUE', 'Malformed render candidates') from error
    if not isinstance(rows, list) or any(not isinstance(row, dict) for row in rows):
        raise ServiceError('INVALID_VALUE', 'Render candidates must be a JSON array of objects')
    return rows
