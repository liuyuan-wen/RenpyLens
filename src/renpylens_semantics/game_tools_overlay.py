# -*- coding: utf-8 -*-
"""Event-driven native adapter for the shared in-game toolbar behavior."""
from .game_tools_theme import THEME


def create_overlay(renpy, appearance, toggle, close):
    pygame = renpy.text.font.pygame
    rendering = renpy.display.render
    focus = renpy.display.focus
    behavior = THEME['behavior']

    class ToolContent(renpy.display.core.Displayable):
        def __init__(self, overlay):
            super(ToolContent, self).__init__(style=appearance.style)
            self.overlay = overlay

        def visit(self):
            return self.overlay.children()

        def render(self, width, height, st, at):
            return self.overlay.render_content(width, height, st, at)

    class ToolOverlay(renpy.display.core.Displayable):
        def __init__(self):
            super(ToolOverlay, self).__init__(style=appearance.style, keyboard_focus=False,
                                               mouse=appearance.cursor_name('pointer'))
            self.focusable = True
            self.header = self.panel = self.viewport = None
            self.position = None
            self.header_rect = self.panel_rect = (0, 0, 0, 0)
            self.size = (0, 0)
            self.drag = None
            self.active = False
            self.hovered = False
            self.collapse_at = None
            self.clock = renpy.display.core.get_time
            self.fade_from = self.fade_to = behavior['idle_opacity']
            self.fade_start = self.clock()
            self.message = ''
            self.message_until = 0
            self.notice_cache = None
            self.notice_rect = (0, 0, 0, 0)
            self.scroll = renpy.display.behavior.Adjustment()
            self.content = ToolContent(self)
            # Transform applies alpha in both model-based GPU and software
            # renderers. Render.alpha only affects the older render path.
            self.visual = renpy.store.Transform(self.content, function=self.animate)

        def set_children(self, header, panel):
            self.header, self.panel = header, panel
            if panel is None:
                self.collapse_at = None
            if self.drag is not None:
                appearance.set_cursor(self.header, 'grabbing' if self.drag[4] else 'pointer')
                self.header.set_style_prefix('activate_', True)
            self.viewport = None
            rendering.redraw(self.content, 0)

        def visit(self):
            return [self.visual]

        def children(self):
            return [child for child in (self.header, self.viewport or self.panel) if child is not None]

        def per_interact(self):
            super(ToolOverlay, self).per_interact()
            appearance.set_cursor(self, 'grabbing' if self.drag is not None and self.drag[4] else 'pointer')
            if self.collapse_at is not None:
                renpy.game.interface.timeout(max(0, self.collapse_at - self.clock()))

        def opacity(self):
            elapsed = min(1.0, max(0.0, (self.clock() - self.fade_start) / behavior['fade_duration']))
            eased = elapsed * elapsed * (3 - 2 * elapsed)
            return self.fade_from + (self.fade_to - self.fade_from) * eased

        def animate(self, transform, st, at):
            transform.alpha = self.opacity()
            return 0 if self.clock() - self.fade_start < behavior['fade_duration'] else None

        def animate_notice(self, transform, st, at):
            remaining = self.message_until - self.clock()
            transform.alpha = max(0, min(1.0, remaining / behavior['fade_duration']))
            return max(0, remaining - behavior['fade_duration']) if remaining > 0 else None

        def set_active(self, active):
            if active != self.active:
                self.fade_from = self.opacity()
                self.fade_to = 1.0 if active else behavior['idle_opacity']
                self.fade_start, self.active = self.clock(), active
                rendering.redraw(self.visual, 0)

        def hover(self, inside, held=False, enter=False):
            entering = inside and not self.hovered
            self.hovered = inside
            self.set_active(inside or held)
            if inside or held:
                self.collapse_at = None
            elif self.panel is not None and self.collapse_at is None:
                self.collapse_at = self.clock() + behavior['collapse_delay']
                renpy.game.interface.timeout(behavior['collapse_delay'])
            if entering and enter and not held and self.panel is None:
                toggle()

        def collapse(self):
            if self.collapse_at is None:
                return
            if self.clock() < self.collapse_at:
                renpy.game.interface.timeout(self.collapse_at - self.clock())
            else:
                self.collapse_at = None
                close()

        def notify(self, message):
            self.message, self.message_until = message, self.clock() + behavior['toast_duration']
            self.notice_cache = None
            rendering.redraw(self.content, 0)

        def owns_grab(self):
            grabbed = focus.get_grab()
            if grabbed is self:
                return True
            children = []
            for child in self.children():
                child.visit_all(children.append)
            return grabbed is not None and grabbed in children

        def cancel(self):
            if self.owns_grab():
                focus.set_grab(None)
            if focus.get_focused() is self:
                focus.set_focused(None, None, None)
            self.drag = None
            self.hovered = False
            self.collapse_at = None
            appearance.set_cursor(self, 'pointer')
            if self.header is not None:
                appearance.set_cursor(self.header, 'pointer')
                self.header.set_style_prefix('idle_', True)
            self.set_active(False)

        def dismiss(self):
            self.cancel()
            appearance.close()
            self.message = ''
            rendering.redraw(self.content, 0)

        @staticmethod
        def contains(rect, x, y):
            left, top, width, height = rect
            return left <= x < left + width and top <= y < top + height

        def position_at(self, x, y):
            width, height = self.size
            hw, hh = self.header_rect[2:]
            pw, ph = self.panel_rect[2:]
            gap = appearance.metric('row_gap') if self.panel is not None else 0
            x = int(max(0, min(x, width - hw)))
            y = int(max(0, min(y, height - hh - gap - ph)))
            self.header_rect = (x, y, hw, hh)
            self.panel_rect = (int(max(0, min(x, width - pw))), y + hh + gap, pw, ph)
            if self.position is not None:
                self.position = (x / appearance.scale, y / appearance.scale)

        def render(self, width, height, st, at):
            appearance.install_cursors()
            return rendering.render(self.visual, width, height, st, at)

        def render_content(self, width, height, st, at):
            self.size = (width, height)
            header = rendering.render(self.header, width, height, st, at)
            hw, hh = header.get_size()
            panel = None
            if self.panel is not None:
                panel = rendering.render(self.panel, width, height, st, at)
                limit = int(max(1, height - hh - appearance.metric('row_gap')))
                if panel.height > limit:
                    if self.viewport is None:
                        self.viewport = renpy.display.viewport.Viewport(self.panel,
                            child_size=(int(panel.width), None), yadjustment=self.scroll,
                            mousewheel=True, xsize=int(panel.width), ysize=limit, style=appearance.style)
                    self.viewport.style.ysize = limit
                    panel = rendering.render(self.viewport, width, limit, st, at)
            self.header_rect = (0, 0, hw, hh)
            self.panel_rect = (0, 0, panel.width if panel else 0, panel.height if panel else 0)
            if self.position is None:
                x, y = width - hw - appearance.metric('inset'), appearance.metric('inset')
            else:
                x, y = (value * appearance.scale for value in self.position)
            self.position_at(x, y)
            content = rendering.Render(width, height)
            content.blit(header, self.header_rect[:2])
            if panel is not None:
                content.blit(panel, self.panel_rect[:2])
            if self.drag is not None:
                # Keep the native mouse grab across redraws, including outside
                # the header's old position while a drag is in progress.
                content.add_focus(self, None, *self.header_rect)
            remaining = self.message_until - self.clock()
            self.notice_rect = (0, 0, 0, 0)
            if self.message and remaining > 0:
                key = (self.message, width, appearance.scale)
                if self.notice_cache is None or self.notice_cache[0] != key:
                    self.notice_cache = (key, renpy.store.Transform(appearance.notice(self.message, width),
                                                                  function=self.animate_notice))
                notice = rendering.render(self.notice_cache[1], width, height, st, at)
                x, y = self.header_rect[:2]
                gap = appearance.metric('toast_gap')
                nx = x - gap - notice.width
                if nx < 0:
                    nx = min(width - notice.width, x + hw + gap)
                nx, ny = int(max(0, nx)), int(max(0, min(y, height - notice.height)))
                self.notice_rect = (nx, ny, notice.width, notice.height)
                content.blit(notice, (nx, ny), focus=False)
                rendering.redraw(self.content, remaining)
            return content

        def event(self, ev, x, y, st):
            if ev.type == pygame.ACTIVEEVENT and not ev.gain:
                if ev.state & 2:
                    self.cancel()
                    close()
                elif ev.state & 1 and self.drag is None:
                    self.hover(False, self.owns_grab())
                return None
            if ev.type == renpy.display.core.TIMEEVENT:
                self.collapse()
            pointer = ev.type in (pygame.MOUSEMOTION, pygame.MOUSEBUTTONDOWN, pygame.MOUSEBUTTONUP)
            inside_header = self.contains(self.header_rect, x, y)
            inside_panel = self.panel is not None and self.contains(self.panel_rect, x, y)
            # Crossing the small gap between the menu and its panel should
            # not start a fade in the middle of an ordinary pointer move.
            inside_gap = (self.panel is not None and
                max(self.header_rect[0], self.panel_rect[0]) <= x <
                min(self.header_rect[0] + self.header_rect[2], self.panel_rect[0] + self.panel_rect[2]) and
                self.header_rect[1] + self.header_rect[3] <= y < self.panel_rect[1])
            inside = inside_header or inside_panel or inside_gap
            if pointer:
                held_grab = self.owns_grab() and not (ev.type == pygame.MOUSEBUTTONUP and ev.button == 1)
                self.hover(inside, held_grab, ev.type == pygame.MOUSEMOTION and not any(ev.buttons))
            if self.drag is not None:
                if ev.type == pygame.MOUSEMOTION and not any(ev.buttons):
                    self.cancel()
                    self.hover(inside)
                    raise renpy.display.core.IgnoreEvent()
                if pointer:
                    sx, sy, hx, hy, moved = self.drag
                    dx, dy = x - sx, y - sy
                    moved = moved or dx * dx + dy * dy >= appearance.units(behavior['drag_threshold']) ** 2
                    if moved:
                        appearance.set_cursor(self, 'grabbing')
                        appearance.set_cursor(self.header, 'grabbing')
                        self.position = ((hx + dx) / appearance.scale, (hy + dy) / appearance.scale)
                        self.position_at(hx + dx, hy + dy)
                        rendering.redraw(self.content, 0)
                    self.drag = (sx, sy, hx, hy, moved)
                    if ev.type == pygame.MOUSEBUTTONUP and ev.button == 1:
                        self.drag = None
                        appearance.set_cursor(self, 'pointer')
                        appearance.set_cursor(self.header, 'pointer')
                        self.header.set_style_prefix('hover_' if inside_header else 'idle_', True)
                        focus.set_grab(None)
                        focus.mouse_handler(ev, x, y)
                        if not moved and inside_header:
                            toggle()
                        self.hover(self.contains(self.header_rect, x, y) or
                                   self.panel is not None and self.contains(self.panel_rect, x, y))
                    raise renpy.display.core.IgnoreEvent()
            if ev.type == pygame.MOUSEBUTTONDOWN and ev.button == 1 and inside_header:
                self.drag = (x, y, self.header_rect[0], self.header_rect[1], False)
                self.header.set_style_prefix('activate_', True)
                focus.set_focused(self, None, focus.screen_of_focused)
                focus.set_grab(self)
                rendering.redraw(self.content, 0)
                raise renpy.display.core.IgnoreEvent()
            if self.panel is not None and ((ev.type == pygame.MOUSEBUTTONDOWN and not inside)
                    or (ev.type == pygame.KEYDOWN and ev.key == pygame.K_ESCAPE)):
                close()
                if ev.type == pygame.KEYDOWN:
                    raise renpy.display.core.IgnoreEvent()
            for child, rect in ((self.header, self.header_rect), (self.viewport or self.panel, self.panel_rect)):
                if child is not None:
                    result = child.event(ev, x - rect[0], y - rect[1], st)
                    if result is not None:
                        return result
            if pointer and inside:
                raise renpy.display.core.IgnoreEvent()

    return ToolOverlay()
