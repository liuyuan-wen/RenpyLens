"""Coalesce pages while keeping readable same-page prefixes for Qt."""
from threading import Lock
from typing import NamedTuple


def caption_page_key(page):
    return tuple(page[:3]) if page else None


def stale_caption(page, previous):
    return bool(page and previous and page[:2] == previous[:2] and page[2:] < previous[2:])


def caption_body_key(payload):
    context = payload.get('context') or {}
    return (caption_page_key(payload.get('visible_page')), payload.get('text'), payload.get('runs'),
            payload.get('is_status'), tuple(context.get(key) for key in
                ('who', 'what', 'choices', 'italic', 'original_runs', 'typography', 'game_id',
                 'page_progress', 'translation_paused', 'reveal_source_end')))


def caption_is_waiting(context):
    return context.get('page_progress') == 'waiting' and not context.get('translation_paused')


class CaptionFontScope(NamedTuple):
    session: str
    game_id: str
    source: str
    page: tuple | None


def caption_font_continues(previous, current):
    """Font ownership follows source content, independently of transport revisions."""
    if isinstance(previous, CaptionFontScope) and isinstance(current, CaptionFontScope):
        return (all(not before or not after or before == after for before, after in
                    ((previous.session, current.session), (previous.game_id, current.game_id)))
                and current.source.startswith(previous.source))
    return previous == current


def caption_font_scope(payload, previous=None):
    page = caption_page_key(payload.get('visible_page'))
    context = payload.get('context') or {}
    source = context.get('what') or '\n'.join(run.get('prefix', '') + run['text']
                                            for run in context.get('original_runs', ()))
    if source:
        scope = CaptionFontScope(page[0] if page else '', context.get('game_id', ''), source, page)
        if isinstance(previous, CaptionFontScope) and caption_font_continues(previous, scope):
            # A partial binding must not erase a session/game already known.
            scope = scope._replace(session=scope.session or previous.session,
                                   game_id=scope.game_id or previous.game_id)
        return scope
    if payload.get('is_status') or caption_is_waiting(context):
        return None
    if page and page[2] != -1:
        return page
    return caption_body_key(payload)


class LatestDisplay:
    event = '_latest_display'

    def __init__(self):
        self.lock = Lock()
        self.token = 0
        self.pending = None
        self.values = {}
        self.prefixes = {}

    def offer(self, method, value):
        with self.lock:
            if method != 'display':
                # Seal the preceding segment; config/font events must not
                # discard its latest page. Window binding can change during
                # the same session. Only a content reset invalidates old pages.
                self.pending = None
                if method == 'reset_content':
                    self.values.clear()
                    self.prefixes.clear()
                return method, value
            if self.pending is not None:
                queued = self.values[self.pending]
                if not stale_caption(value.get('visible_page'), queued.get('visible_page')):
                    key = self.pending
                    if (caption_page_key(queued.get('visible_page')) != caption_page_key(value.get('visible_page'))
                            or not value.get('text','').startswith(queued.get('text',''))):
                        self.prefixes.pop(key, None)
                    elif (queued.get('is_partial') and not queued.get('is_status')
                          and queued.get('text') and value.get('text') != queued['text']):
                        prefixes = self.prefixes.setdefault(key, [])
                        if len(prefixes) < 2 and all(row['text'] != queued['text'] for row in prefixes):
                            prefixes.append(queued)
                    self.values[self.pending] = value
                return None
            self.token += 1
            self.pending = self.token
            self.values[self.token] = value
            return self.event, self.token

    def take(self, token):
        return next(reversed(self.take_updates(token)), None)

    def take_updates(self, token, *, sleeping=False):
        with self.lock:
            prefixes = self.prefixes.pop(token, [])
            value = self.values.pop(token, None)
            if token == self.pending:
                self.pending = None
            if value is None:
                return []
            updates = [*prefixes, value]
            if sleeping and not any(row.get('rate_limited') for row in updates):
                # An automatic reveal still needs every readable prefix.
                return [value]
            return updates
