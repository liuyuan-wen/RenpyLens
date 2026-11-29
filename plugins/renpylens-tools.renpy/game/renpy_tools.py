# -*- coding: utf-8 -*-
"""Game-side tools, compatible with Ren'Py's Python 2 and Python 3 runtimes."""

from .renpy_gallery_tools import GalleryTools
from .renpy_auto_advance import AutoAdvance
from .renpy_text_visibility import DialogueVisibility


class DialogueOpacity(object):
    def __init__(self, renpy, changed):
        self.renpy, self.changed = renpy, changed
        self.value, self.state = 100, 'original'
        self.original_update = self.wrapper = None
        self.error_type = None
        self.active = True

    def set_value(self, value):
        self.value = value
        self.error_type = None
        self.set_state('original' if value == 100 else 'pending')
        if value == 100 and self.wrapper is None:
            return self.state
        if self.wrapper is None:
            cls = self.renpy.display.screen.ScreenDisplayable
            self.original_update = original = cls.update
            tools = self
            def update(screen, *args, **kwargs):
                result = original(screen, *args, **kwargs)
                if tools.active:
                    tools.safe_apply(screen)
                return result
            self.wrapper = update
            cls.update = update
        for name in self.dialogue_screens():
            screen = self.renpy.exports.get_screen(name)
            if screen is not None:
                self.safe_apply(screen)
        self.renpy.exports.restart_interaction()
        return self.state

    def set_state(self, state):
        if state != self.state:
            self.state = state
            self.changed()

    def close(self):
        self.set_value(100)
        self.active = False
        cls = self.renpy.display.screen.ScreenDisplayable
        if self.wrapper is not None and cls.update is self.wrapper:
            cls.update = self.original_update

    def dialogue_screens(self):
        names = {'say', 'nvl'}
        context = getattr(self.renpy, '_renpylens_display_context', None)
        if context and context[2]:
            names.add(context[2])
        return names

    def apply(self, screen):
        name = screen.screen_name[0]
        if name not in self.dialogue_screens():
            return
        widgets = getattr(screen, 'widgets', {})
        window = widgets.get('window')
        if window is None:
            # Custom/NVL screens: use a background-bearing Window enclosing
            # the identified dialogue text, never an arbitrary background image.
            what = widgets.get('what')
            def find(node, ancestors):
                path = ancestors + [node]
                if node is what:
                    return next((item for item in reversed(ancestors) if
                                 isinstance(item, self.renpy.display.layout.Window) and item.style.background is not None), None)
                if name == 'nvl' and isinstance(node, self.renpy.display.layout.Window) and node.style.background is not None:
                    return node
                for child in node.visit():
                    result = find(child, path)
                    if result is not None:
                        return result
                return None
            if getattr(screen, 'child', None) is not None:
                window = find(screen.child, [])
        if window is None or window.style.background is None:
            if self.value != 100:
                self.set_state('unsupported')
            return
        background = window.style.background
        original = getattr(background, '_renpylens_background', background)
        if self.value == 100:
            replacement = original
        elif getattr(background, '_renpylens_opacity', None) == self.value:
            self.set_state('applied')
            return
        else:
            replacement = self.renpy.store.Transform(original, alpha=self.value / 100.0)
            replacement._unique()
            replacement._renpylens_background = original
            replacement._renpylens_opacity = self.value
        if replacement is not background:
            window.style = window.style.copy()
            window.style.background = replacement
            self.renpy.display.render.redraw(window, 0)
        self.set_state('original' if self.value == 100 else 'applied')

    def safe_apply(self, screen):
        try:
            self.apply(screen)
        except Exception as error:
            self.error_type = type(error).__name__
            self.set_state('unsupported')


class RenpyTools(object):
    def __init__(self, renpy, send):
        self.renpy, self.send = renpy, send
        self.gallery = GalleryTools(renpy)
        self.opacity = DialogueOpacity(renpy, self.changed)
        self.visibility = DialogueVisibility(renpy, self.opacity.dialogue_screens)
        self.auto_advance = AutoAdvance(renpy)
        self.configuration = dict(enabled=False, features=dict(gallery=True, dialogue_opacity=True, auto_advance=True, text_visibility=True),
                                  opacity=100, auto_advance_speed=50, hide_name=False, hide_dialogue=False, locale='en_US')
        self.panel = None

    def snapshot(self):
        return dict(gallery=self.gallery.snapshot(), opacity=self.opacity.value, opacity_state=self.opacity.state,
                    auto_advance=self.auto_advance.enabled,
                    configuration=dict(self.configuration))

    def changed(self):
        if self.panel is not None and self.panel.pending_opacity is not None:
            return
        self.send('renpy_tools_state', state=self.snapshot(), error_type=self.opacity.error_type)

    def configure(self, options, labels):
        if self.panel is not None:
            self.panel.flush_settings()
        self.configuration = options
        active = options['enabled']
        if self.gallery.enabled and not (active and options['features']['gallery']):
            self.gallery.set_enabled(False)
        self.opacity.set_value(options['opacity'] if active and options['features']['dialogue_opacity'] else 100)
        self.auto_advance.configure(options['auto_advance_speed'], active and options['features']['auto_advance'])
        visibility = active and options['features']['text_visibility']
        self.visibility.configure(visibility and options.get('hide_name', False), visibility and options.get('hide_dialogue', False))
        if self.panel is None and active:
            from .renpy_tools_ui import ToolsPanel
            self.panel = ToolsPanel(self)
        if self.panel is not None:
            self.panel.configure(labels)

