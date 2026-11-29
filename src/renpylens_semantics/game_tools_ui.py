# -*- coding: utf-8 -*-
"""Native adapter for the same game-tool controls used by the RPGM bridge."""
import base64

from .game_tools_theme import THEME, SKINS


class GameToolsUI(object):
    def __init__(self, renpy):
        self.renpy = renpy
        self.locale = None
        self.font = 'DejaVuSans.ttf'
        self.button_font = 'DejaVuSans-Bold.ttf'
        self.scale = 1.0
        self.frames = {}
        self.cursor_prefix = '_renpylens_ui_' + str(id(self)) + '_'
        self.cursors, self.cursor_images = {}, {}
        self.cursor_cache = self.software_cursors = None
        self.created_cursor_cache = False
        # Game styles (including state-specific outlines and padding) are not
        # part of the tools theme. Keep the adapter independent of them.
        self.style = renpy.store.style.empty

    def configure(self, locale):
        if locale == self.locale:
            return
        self.locale = locale
        families = {
            'zh_CN':'microsoftyahei,microsoftyaheiui,pingfangsc,notosanscjksc,wenquanyizenhei',
            'zh_TW':'microsoftjhenghei,pingfangtc,notosanscjktc,microsoftyahei',
            'ja_JP':'yugothic,meiryo,hiraginosans,notosanscjkjp,microsoftyahei',
            'ko_KR':'malgungothic,applegothic,notosanscjkkr',
        }.get(locale, 'arial,liberationsans,dejavusans')
        self.font = 'DejaVuSans.ttf'
        self.button_font = 'DejaVuSans-Bold.ttf'
        if families:
            fonts = self.renpy.text.font.pygame.sysfont
            found = fonts.match_font(families)
            bold = None
            names = fonts.get_fonts()
            # Collection families on Windows can have separate registry names
            # for regular and bold faces. Resolve the real bold face as well.
            for family in families.split(','):
                matches = sorted((name for name in names if name.startswith(family)), key=len)
                for name in matches:
                    if (True, False) in fonts.Sysfonts[name]:
                        bold = fonts.match_font(name, bold=True)
                        break
                if bold:
                    break
            if not found:
                # Windows collections may join multiple family names in the registry.
                for family in families.split(','):
                    matches = sorted((name for name in names if name.startswith(family)), key=len)
                    if matches:
                        found = fonts.match_font(matches[0])
                        break
            self.font = (found or self.renpy.store.style.default.font).replace('\\', '/')
            self.button_font = (bold or self.font).replace('\\', '/')
        if locale in ('zh_CN', 'zh_TW', 'ja_JP', 'ko_KR'):
            # CJK fonts often give Western apostrophes a full em. Keep their
            # proportional width without changing the plugin's translated text.
            group = self.renpy.store.FontGroup
            self.font = group().add('DejaVuSans.ttf', 0x2018, 0x2019).add(self.font, None, None)
            self.button_font = group().add('DejaVuSans-Bold.ttf', 0x2018, 0x2019).add(self.button_font, None, None)

    def layout(self):
        renpy = self.renpy
        virtual = (renpy.config.screen_width, renpy.config.screen_height)
        physical = renpy.exports.get_physical_size() if renpy.display.draw is not None else virtual
        # get_physical_size() already returns window coordinates before the
        # renderer's HiDPI scale. Multiplying by dpi_scale here applies it twice.
        scale = 1.0 / min(float(physical[0]) / virtual[0], float(physical[1]) / virtual[1])
        if scale != self.scale:
            self.scale = scale
            self.frames.clear()

    def units(self, value):
        return max(1, int(round(value * self.scale)))

    def metric(self, name):
        return self.units(THEME['metrics'][name])

    def skin(self, name):
        if name not in self.frames:
            if name in ('track', 'track_active', 'thumb'):
                radius = THEME['metrics']['slider_thumb_size' if name == 'thumb' else 'slider_track_height'] // 2
            else:
                radius = THEME['metrics']['panel_radius' if name == 'panel' else 'button_radius']
            size = self.units(radius * 2 if name == 'thumb' else radius * 2 + 4)
            image = self.renpy.display.im.Data(base64.b64decode(SKINS[name]), 'renpylens-' + name + '.png')
            # im.Scale uses an SDL surface blit that can multiply translucent
            # pixels twice, even at 1:1. Keep skin scaling in the renderer.
            if self.scale != 1.0:
                image = self.renpy.store.Transform(image, xysize=(size, size))
            self.frames[name] = image if name == 'thumb' else self.renpy.store.Frame(image, self.units(radius + 1), self.units(radius + 1))
        return self.frames[name]

    @staticmethod
    def consume():
        pass

    def cursor_name(self, name):
        return self.cursor_prefix + name

    def set_cursor(self, displayable, name):
        name = self.cursor_name(name)
        if displayable.style.mouse != name:
            # Ren'Py compiles style properties on first use. Copying gives
            # this widget a fresh cache without rebuilding the game's styles.
            displayable.style = displayable.style.copy()
            displayable.style.mouse = name

    def install_cursors(self):
        interface = self.renpy.display.interface
        if self.cursor_cache is interface.cursor_cache and self.cursor_cache is not None:
            return
        for name in ('pointer', 'grabbing'):
            if name not in self.cursors:
                image = self.renpy.display.im.Data(base64.b64decode(SKINS['cursor_' + name]), 'renpylens-cursor-' + name + '.png')
                self.cursor_images[name] = image
                self.cursors[name] = self.renpy.text.font.pygame.mouse.ColorCursor(
                    self.renpy.display.im.load_surface(image), 10, 3 if name == 'pointer' else 10)
        self.created_cursor_cache = interface.cursor_cache is None
        if self.created_cursor_cache:
            interface.cursor_cache = {}
        self.cursor_cache = interface.cursor_cache
        displayable = getattr(self.renpy.config, 'mouse_displayable', None)
        self.software_cursors = displayable.cursors if displayable is not None and isinstance(displayable, self.renpy.store.MouseDisplayable) else None
        for name, cursor in self.cursors.items():
            for prefix in ('', 'pressed_'):
                key = prefix + self.cursor_name(name)
                self.cursor_cache[key] = [cursor]
                if self.software_cursors is not None:
                    self.software_cursors[key] = (self.cursor_images[name], 10, 3 if name == 'pointer' else 10)

    def close(self):
        interface = self.renpy.display.interface
        for name, cursor in self.cursors.items():
            for prefix in ('', 'pressed_'):
                key = prefix + self.cursor_name(name)
                if self.cursor_cache is not None and self.cursor_cache.get(key) == [cursor]:
                    del self.cursor_cache[key]
                if self.software_cursors is not None:
                    self.software_cursors.pop(key, None)
            if interface.old_mouse is cursor:
                interface.set_mouse(True)
        if self.created_cursor_cache and interface.cursor_cache is self.cursor_cache and not self.cursor_cache:
            interface.cursor_cache = None
        self.cursor_cache = self.software_cursors = None

    def button(self, label, action, menu=False, active=False, **properties):
        background = self.skin('menu' if menu else 'active' if active else 'button')
        return self.renpy.ui.textbutton(label, action=action, style=self.style, text_style=self.style,
            text_font=self.button_font, text_size=self.metric('font_size'), text_bold=False,
            text_antialias=True, text_language='unicode', text_layout='tex',
            text_color=THEME['colors']['foreground'], text_hover_color=THEME['colors']['foreground'],
            text_insensitive_color='#ffffff73', text_outlines=[(0, '#0008', 0, self.units(1))],
            text_xalign=0.5, text_yalign=0.5, text_textalign=0.5,
            background=background,
            hover_background=self.skin('menu_hover' if menu else 'active_hover' if active else 'hover'),
            activate_background=self.skin('menu_pressed' if menu else 'active_pressed' if active else 'pressed'),
            insensitive_background=self.renpy.store.Transform(background, alpha=THEME['metrics']['disabled_opacity']),
            yminimum=self.metric('button_height'), padding=(self.metric('button_padding'), self.units(3)),
            mouse=self.cursor_name('pointer'),
            substitute=False, **properties)

    def panel(self, width, slider=False):
        return self.renpy.ui.button(clicked=self.consume, style=self.style,
            mouse='default',
            background=self.skin('slider_panel' if slider else 'panel'), xsize=width,
            padding=(self.metric('panel_padding'), self.metric('panel_padding')))

    def label(self, text, width, error=False):
        self.renpy.ui.text(text, style=self.style, font=self.font, size=self.metric('font_size'),
            antialias=True, language='unicode', layout='tex',
            color=THEME['colors']['error' if error else 'muted'], outlines=[],
            substitute=False, xmaximum=width)

    def notice(self, message, width):
        store = self.renpy.store
        padding = (self.metric('toast_padding_x'), self.metric('toast_padding_y'))
        text = store.Text(message, style=self.style, font=self.font,
            size=self.metric('toast_font_size'), color=THEME['colors']['foreground'],
            outlines=[], antialias=True, language='unicode', layout='tex',
            substitute=False, xmaximum=max(1, width - padding[0] * 2))
        return store.Window(text, style=self.style, background=self.skin('toast'),
            padding=padding, xmaximum=width)

    def slider(self, adjustment, width, **properties):
        store = self.renpy.store
        height, diameter = self.metric('slider_height'), self.metric('slider_thumb_size')
        def track(name):
            return store.Fixed(store.Transform(self.skin(name),
                ysize=self.metric('slider_track_height'), yalign=0.5),
                ysize=height, xfill=True, style=self.style)
        thumb = store.Fixed(store.Transform(self.skin('thumb'),
            xysize=(diameter, diameter), yalign=0.5),
            xsize=diameter, ysize=height, style=self.style)
        self.renpy.ui.bar(adjustment=adjustment, style=self.style, xsize=width,
            mouse=self.cursor_name('pointer'),
            ysize=height, left_bar=track('track_active'), right_bar=track('track'), thumb=thumb,
            thumb_shadow=None, thumb_offset=0, left_gutter=0, right_gutter=0,
            bar_resizing=False, **properties)
