"""Bound the wait for typography while tracking the latest visible caption."""
from PyQt5.QtCore import QTimer
from desktop_runtime.latest_display import caption_body_key, caption_font_scope, caption_font_continues, stale_caption


class CaptionFontGate:
    def __init__(self, planner, prepare, present, *, wait_ms=65):
        self.planner, self.prepare, self._present = planner, prepare, present
        self.wait_ms = wait_ms
        self.timer = QTimer()
        self.timer.setSingleShot(True)
        self.timer.setInterval(wait_ms)
        self.timer.timeout.connect(self._show_base)
        self.session = None
        self.clear()

    def bind_session(self, game):
        session = game.get('game_id', ''), game.get('session_id')
        if session == self.session:
            return False
        self.session = session
        self.clear()
        return True

    def submit(self, payload, *, refresh=False, replan=False):
        page = payload.get('visible_page')
        if stale_caption(page, self.latest_page):
            return
        if page:
            self.latest_page = page
        scope = caption_font_scope(payload, self.font_scope)
        if scope is not None and not caption_font_continues(self.font_scope, scope):
            self.use_base = False
            self.streaming = False
            self.presented_in_scope = False
        if scope is not None:
            self.font_scope = scope
        self.streaming |= bool(payload.get('is_partial') and not payload.get('is_status'))
        if self.streaming and self.use_base:
            payload['_caption_base_fonts'] = True
            self.present(payload, refresh)
            return
        payload['_caption_base_fonts'] = self.use_base
        key = self.planner.revision, caption_body_key(payload)
        if replan or key != self.plan_key:
            self.keys = self.planner.pending_for(lambda: self.prepare(payload))
            self.plan_key = key
        if self.use_base or self.keys and not refresh and (self.streaming or not self.wait_ms):
            # A pending font plan must never replace a readable streaming
            # revision with a later one before Qt can paint it.
            self.use_base = payload['_caption_base_fonts'] = True
            self.timer.stop()
            self.caption = None
            self.present(payload, refresh)
        elif self.keys:
            if refresh:
                self.timer.stop()
            self.caption = payload, refresh
            # A non-stream refinement may wait for its font when the
            # reader already has the preceding version on screen.
            if not (refresh or self.presented_in_scope or self.timer.isActive()):
                self.timer.start()
        else:
            self.timer.stop()
            self.caption = None
            self.present(payload, refresh)

    def _show_base(self):
        if self.caption:
            payload, refresh = self.caption
            # This page owns its fallback through all later stream revisions.
            self.use_base = True
            self.caption = None
            payload['_caption_base_fonts'] = True
            self.present(payload, refresh)

    def present(self, payload, refresh):
        self.presented_in_scope = True
        self._present(payload, refresh)

    def reset_style(self):
        """A deliberate settings change can replace the visible font."""
        self.use_base = False
        self.plan_key = None

    def plans_changed(self):
        if self.caption and self.keys.isdisjoint(self.planner.pending):
            self.replan()

    def replan(self):
        if self.caption:
            payload, refresh = self.caption
            self.submit(payload, refresh=refresh, replan=True)
            return True
        return False

    def clear(self):
        self.timer.stop()
        self.caption = self.plan_key = self.font_scope = None
        self.use_base = False
        self.streaming = False
        self.presented_in_scope = False
        self.keys = set()
        self.latest_page = None
