"""Read-only Ren'Py dialogue coverage, compatible with Python 2 game runtimes."""
import hashlib
import json

from .renpy_adapter import node_kind, string_types


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(',', ':')).encode('utf-8')).hexdigest()


def catalog_steps(renpy):
    defaults = getattr(getattr(renpy.game.script, 'translator', None), 'default_translates', None)
    seen = getattr(renpy.game.persistent, '_seen_translates', None)
    if defaults is None or seen is None:
        return None
    return _catalog_steps(renpy, defaults, seen)


def _catalog_steps(renpy, defaults, seen):
    hasher = getattr(getattr(renpy, 'astsupport', None), 'hash64', None)
    iterator = defaults.iteritems() if hasattr(defaults, "iteritems") else defaults.items()
    for identifier, block in iterator:
        if not isinstance(identifier, string_types):
            yield None
            continue
        nodes = [block] if node_kind(block) in ('Say', 'TranslateSay') else getattr(block, 'block', ())
        contents = [(getattr(node, 'who', '') or '', getattr(node, 'what', '') or '')
                    for node in nodes if node_kind(node) in ('Say', 'TranslateSay')]
        if not contents or not any(value for _, value in contents):
            yield None
            continue
        filename = (getattr(block, 'filename', '') or '').replace('\\', '/')
        if '/renpy/common/' in filename or '_translator_hook' in filename or 'zz_renpylens_' in filename:
            yield None
            continue
        yield {'id': identifier, 'speaker': json.dumps([who for who, _ in contents], ensure_ascii=True),
                       'signature': digest(contents), 'seen': identifier in seen or bool(hasher and hasher(identifier) in seen)}



def reading_catalog(renpy):
    steps = catalog_steps(renpy)
    return None if steps is None else sorted((row for row in steps if row is not None), key=lambda row:row['id'])


def current_identifier(renpy):
    if getattr(getattr(renpy, 'warp', None), 'warping', False):
        return None
    getter = getattr(renpy, 'get_translation_identifier', None)
    if getter is None:
        getter = getattr(getattr(renpy, 'translation', None), 'get_translation_identifier', None)
    if getter:
        return getter()
    context = getattr(getattr(renpy, 'game', None), 'context', None)
    return getattr(context(), 'translate_identifier', None) if context else None


class ReadingReporter(object):
    def __init__(self):
        self.revision = ''
        self.blocks = {}
        self.sent = set()

    def snapshot(self, renpy):
        rows = reading_catalog(renpy)
        if rows is None:
            return None
        return self.finish(rows)

    def finish(self, rows):
        rows.sort(key=lambda row:row['id'])
        self.revision = digest([(r['id'], r['speaker'], r['signature']) for r in rows])
        self.blocks = dict((r['id'], r) for r in rows)
        # Observe each actually displayed block once even when the engine has a
        # historical seen flag. A reused ID can refer to rewritten content.
        self.sent = set()
        return rows

    def current(self, renpy):
        identifier = current_identifier(renpy)
        if identifier not in self.blocks or identifier in self.sent:
            return None
        self.sent.add(identifier)
        return identifier
