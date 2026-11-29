"""Small independently published render records, also readable by Ren'Py 7."""
import io
import json
import os
import re

from .guest_cache import _open_binary_read, guest_io_path
from .story_identity import digest, translation_id


def read_record(path):
    try:
        # The open resolves the filename itself. Walking the path first on
        # Windows is especially slow for future entries that do not exist yet.
        with _open_binary_read(guest_io_path(path, resolve=False)) as stream:
            value = json.loads(stream.read().decode('utf-8'))
    except (IOError, OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


class RenderIndex(object):
    def __init__(self, root, scope):
        self.scope = tuple(scope)
        self.directory = os.path.join(root, digest(scope[0])[:32], digest(list(scope[1:]))[:32])

    def path(self, identity):
        if not re.match(r'^[0-9a-f]{64}$', identity):
            raise ValueError('Invalid render index identity')
        return os.path.join(self.directory, identity[:2], identity[2:] + '.json')

    def get(self, identity):
        row = read_record(self.path(identity))
        return row if row and row.get('id') == identity else None

    def story(self, key):
        return self.get(translation_id(self.scope, key)) if key else None

    def interface(self, key):
        return self.get(digest(['interface', key]))

    def names_path(self):
        return os.path.join(self.directory, 'names.json')

    def names(self):
        row = read_record(self.names_path()) or {}
        return row.get('labels', {}) if tuple(row.get('scope', ())) == self.scope else {}
