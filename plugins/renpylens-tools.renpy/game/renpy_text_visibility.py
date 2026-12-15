# -*- coding: utf-8 -*-
"""Hide dialogue text at render time, preserving native text and timing."""
import weakref


class DialogueVisibility(object):
    def __init__(self, renpy, screen_names):
        self.renpy, self.screen_names = renpy, screen_names
        self.hidden_name = self.hidden_dialogue = False
        self.names, self.dialogue = weakref.WeakSet(), weakref.WeakSet()
        self.active = True
        self.original_interact = self.interact_wrapper = None
        self.original_render = self.render_wrapper = None

    def collect(self, screen):
        if screen.screen_name[0] not in self.screen_names():
            return
        widgets = getattr(screen, 'widgets', {})
        targets = [('who', self.names), ('what', self.dialogue)]
        # NVL supplies the widget IDs with each dialogue entry.
        for entry in (getattr(screen, 'scope', {}).get('dialogue') or []):
            for field, group in (('who_id', self.names), ('what_id', self.dialogue)):
                key = getattr(entry, field, None)
                if key:
                    targets.append((key, group))
        for key, group in targets:
            widget = widgets.get(key)
            if widget is not None:
                def visit(node):
                    if isinstance(node, self.renpy.text.text.Text):
                        if node not in group:
                            self.renpy.display.render.redraw(node, 0)
                        group.add(node)
                widget.visit_all(visit)

    def configure(self, hidden_name, hidden_dialogue):
        self.hidden_name, self.hidden_dialogue = hidden_name, hidden_dialogue
        if (hidden_name or hidden_dialogue) and self.render_wrapper is None:
            self.install()
        for name in self.screen_names():
            screen = self.renpy.exports.get_screen(name)
            if screen is not None:
                self.collect(screen)
        self.redraw()

    def install(self):
        tools = self
        screen_class = self.renpy.display.screen.ScreenDisplayable
        self.original_interact = original_interact = screen_class.per_interact

        def interact(screen, *args, **kwargs):
            result = original_interact(screen, *args, **kwargs)
            if tools.active:
                tools.collect(screen)
            return result

        self.interact_wrapper = screen_class.per_interact = interact
        text_class = self.renpy.text.text.Text
        self.original_render = original_render = text_class.render

        def render(text, *args, **kwargs):
            original = original_render(text, *args, **kwargs)
            translated = getattr(tools.renpy,'_renpylens_translated_widget',None)
            if translated and translated(text):
                return original
            if tools.active and ((tools.hidden_name and text in tools.names) or
                                 (tools.hidden_dialogue and text in tools.dialogue)):
                empty = tools.renpy.display.render.Render(original.width, original.height)
                empty.depends_on(original)
                return empty
            return original

        self.render_wrapper = text_class.render = render

    def redraw(self):
        for widget in list(self.names) + list(self.dialogue):
            self.renpy.display.render.redraw(widget, 0)
        self.renpy.exports.restart_interaction()

    def close(self):
        self.active = False
        screen_class, text_class = self.renpy.display.screen.ScreenDisplayable, self.renpy.text.text.Text
        if self.interact_wrapper is not None and screen_class.per_interact is self.interact_wrapper:
            screen_class.per_interact = self.original_interact
        if self.render_wrapper is not None and text_class.render is self.render_wrapper:
            text_class.render = self.original_render
        self.redraw()
        self.names.clear()
        self.dialogue.clear()
