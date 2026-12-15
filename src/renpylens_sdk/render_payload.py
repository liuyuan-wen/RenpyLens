"""Encoding for full render candidate batches on the repository service."""
import base64
import json
import zlib

from .contracts import ServiceError


SCOPE_SELECTOR = 'rpgmaker-render-scope/v1:'


def render_scope_selector(graph_id, content_graph='', translation_policy=''):
    """Internal repository selector; the public graph parameter stays a string."""
    if not content_graph:
        return graph_id
    return SCOPE_SELECTOR + json.dumps([graph_id, content_graph, translation_policy],
                                      ensure_ascii=True, separators=(',', ':'))


def read_render_scope(selector):
    if not selector.startswith(SCOPE_SELECTOR):
        return selector, '', ''
    try:
        scope = json.loads(selector[len(SCOPE_SELECTOR):])
        if (not isinstance(scope, list) or len(scope) != 3
                or not all(isinstance(part, str) for part in scope) or not scope[1] or not scope[2]
                or not scope[1].startswith('rpgmaker-content-v1:')
                or len(scope[1].split(':')[-1]) != 64
                or any(char not in '0123456789abcdef' for char in scope[1].split(':')[-1])):
            raise ValueError('Invalid content scope')
        return tuple(scope)
    except (TypeError, ValueError) as error:
        raise ServiceError('INVALID_VALUE', 'Malformed render scope') from error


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
