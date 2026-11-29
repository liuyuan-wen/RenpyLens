# -*- coding: utf-8 -*-
"""Small native Ren'Py toolbar. No game-store variables or browser runtime."""
from math import ceil

from renpylens_semantics.game_sdk import GameToolsUI
from renpylens_semantics.game_sdk import create_overlay
from renpylens_semantics.game_sdk import THEME

SCREEN = '_renpylens_tools'


class ToolsPanel(object):
    def __init__(self, tools):
        self.tools, self.renpy = tools, tools.renpy
        self.open = self.registered = False
        self.labels = {}
        self.pending_opacity = None
        self.pending_auto_speed = None
        self.error = ''
        self.appearance = GameToolsUI(self.renpy)
        self.overlay = create_overlay(self.renpy, self.appearance, self.toggle, self.close_menu)
        self.opacity_open = False
        self.auto_open = False
        self.visibility_size = None
        self.adjustment = self.renpy.display.behavior.Adjustment(
            range=100, value=100, step=1, changed=self.change_opacity, adjustable=True)
        self.auto_adjustment = self.renpy.display.behavior.Adjustment(
            range=100, value=50, step=5, changed=self.change_auto_speed, adjustable=True)

    def configure(self, labels):
        self.labels = labels
        self.appearance.configure(self.tools.configuration['locale'])
        active = self.tools.configuration['enabled'] and any(self.tools.configuration['features'].values())
        names = self.renpy.config.always_shown_screens
        if active:
            if not self.registered:
                self.renpy.display.screen.define_screen(SCREEN, self.render, modal='False', zorder='1900', predict=False)
                self.registered = True
            if SCREEN not in names:
                names.append(SCREEN)
            if self.renpy.exports.get_screen(SCREEN) is None:
                self.renpy.exports.show_screen(SCREEN)
        else:
            self.flush_settings()
            self.open = self.opacity_open = self.auto_open = False
            self.overlay.dismiss()
            if SCREEN in names:
                names.remove(SCREEN)
            self.renpy.exports.hide_screen(SCREEN)
        self.adjustment.value = self.tools.configuration['opacity']
        self.auto_adjustment.value = self.tools.configuration['auto_advance_speed']
        if not self.tools.configuration['features']['auto_advance']:
            self.auto_open = False
        self.renpy.exports.restart_interaction()

    def text(self, name):
        return self.labels[name]

    def close(self):
        self.configure(self.labels)
        screen = self.renpy.display.screen
        registry = getattr(screen, 'screens', None) or getattr(screen, 'screens_by_name', {})
        for key, value in list(registry.items()):
            if getattr(value, 'function', None) == self.render:
                del registry[key]

    def toggle(self):
        if self.open:
            self.close_menu()
            return
        self.open = True
        if self.open and self.tools.configuration['features']['gallery']:
            try:
                self.tools.gallery.discover()
            except Exception as error:
                self.fail(error)
        self.renpy.exports.restart_interaction()

    def close_menu(self):
        if self.open or self.opacity_open or self.auto_open:
            self.open = self.opacity_open = self.auto_open = False
            self.flush_settings()
            self.renpy.exports.restart_interaction()

    def toggle_opacity(self):
        self.opacity_open = not self.opacity_open
        if not self.opacity_open:
            self.flush_opacity()
        self.renpy.exports.restart_interaction()

    def fail(self, error):
        self.error = self.text('failed')
        self.overlay.notify(self.error)
        self.tools.send('renpy_tools_state', state=self.tools.snapshot(), error_type=type(error).__name__)

    def toggle_gallery(self):
        try:
            self.tools.gallery.set_enabled(not self.tools.gallery.enabled)
            self.error = ''
            self.overlay.notify(self.text('gallery_unlocked' if self.tools.gallery.enabled else 'gallery_restored'))
            self.tools.send('renpy_tools_action', operation='gallery', state=self.tools.snapshot())
        except Exception as error:
            self.fail(error)
        self.renpy.exports.restart_interaction()

    def toggle_visibility(self, field):
        options = self.tools.configuration
        options[field] = not options.get(field, False)
        self.tools.visibility.configure(options.get('hide_name', False), options.get('hide_dialogue', False))
        self.tools.send('renpy_tools_visibility', field=field, value=options[field], state=self.tools.snapshot())

    def change_opacity(self, value):
        value = max(0, min(100, int(round(value))))
        self.pending_opacity = value
        self.tools.configuration['opacity'] = value
        self.tools.opacity.set_value(value)
        self.overlay.notify(self.text('opacity_unsupported') if self.tools.opacity.state == 'unsupported'
                            else self.text('opacity_button') + ': ' + str(value) + '%')
        self.renpy.exports.restart_interaction()

    def flush_opacity(self):
        if self.pending_opacity is not None:
            value, self.pending_opacity = self.pending_opacity, None
            self.tools.send('renpy_tools_setting', value=value, state=self.tools.snapshot())

    def reset_opacity(self):
        self.adjustment.value = 100
        self.change_opacity(100)

    def toggle_auto_advance(self):
        auto = self.tools.auto_advance
        try:
            if auto.enabled and not self.auto_open:
                self.auto_open = True
                auto.apply_speed()
            else:
                auto.set_enabled(not auto.enabled)
                self.auto_open = auto.enabled
            self.overlay.notify(self.text('auto_advance_on' if auto.enabled else 'auto_advance_off'))
            self.tools.send('renpy_tools_action', operation='auto_advance', state=self.tools.snapshot())
        except Exception as error:
            self.fail(error)
        self.renpy.exports.restart_interaction()

    def close_auto_panel(self):
        if self.auto_open:
            self.auto_open = False
            self.flush_auto_speed()
            self.renpy.exports.restart_interaction()

    def change_auto_speed(self, value):
        value = max(0, min(100, int(round(value))))
        self.pending_auto_speed = value
        self.tools.configuration['auto_advance_speed'] = value
        self.tools.auto_advance.set_speed(value)
        self.overlay.notify(self.text('auto_advance_speed') + ': ' + str(value) + '%')
        self.renpy.exports.restart_interaction()

    def flush_auto_speed(self):
        if self.pending_auto_speed is not None:
            value, self.pending_auto_speed = self.pending_auto_speed, None
            self.tools.send('renpy_tools_auto_speed', value=value, state=self.tools.snapshot())

    def flush_settings(self):
        self.flush_opacity()
        self.flush_auto_speed()

    def render(self, **scope):
        ui = self.renpy.ui
        appearance = self.appearance
        appearance.layout()
        gap, padding, inset = (appearance.metric(name) for name in ('row_gap', 'panel_padding', 'inset'))
        minimum = appearance.metric('panel_min_width')
        if self.tools.configuration['features']['text_visibility']:
            size_key = (appearance.scale, self.text('hide_name'), self.text('hide_dialogue'))
            # Screen prediction may run before the renderer is initialized.
            if self.renpy.display.draw is not None and (self.visibility_size is None or self.visibility_size[0] != size_key):
                labels = [self.renpy.store.Text(label, style=appearance.style, font=appearance.button_font,
                          size=appearance.metric('font_size'), bold=False, outlines=[],
                          language='unicode', layout='tex', substitute=False) for label in size_key[1:]]
                label_width = max(self.renpy.display.render.render(label, self.renpy.config.screen_width,
                                 self.renpy.config.screen_height, 0, 0).width for label in labels)
                self.visibility_size = (size_key, int(ceil(label_width)) + appearance.metric('button_padding') * 2)
            if self.visibility_size is not None:
                minimum = max(minimum, self.visibility_size[1] * 2 + gap)
        width = min(minimum + padding * 2,
                    self.renpy.config.screen_width - inset * 2)
        inner = width - padding * 2
        header = ui.detached()
        disclosure = THEME['disclosure']['open' if self.open else 'closed']
        appearance.button(self.text('title') + ' ' + disclosure, self.toggle,
                          menu=True, id='renpylens-tools-toggle',
                          text_xmaximum=inner)
        panel = None
        if self.open:
            panel = ui.detached()
            appearance.panel(width)
            ui.vbox(spacing=gap, style=appearance.style)
            if self.tools.configuration['features']['text_visibility']:
                ui.hbox(spacing=gap, style=appearance.style)
                half = (inner - gap) // 2
                for field in ('hide_name', 'hide_dialogue'):
                    appearance.button(self.text(field), lambda field=field:self.toggle_visibility(field),
                                      active=self.tools.configuration.get(field, False),
                                      id='renpylens-tools-' + field.replace('_', '-'), xsize=half,
                                      text_xmaximum=half - appearance.metric('button_padding') * 2)
                ui.close()
            if self.tools.configuration['features']['gallery']:
                state = self.tools.gallery.snapshot()
                appearance.button(self.text('restore' if state['enabled'] else 'unlock'), self.toggle_gallery,
                                  active=state['enabled'], sensitive=state['support'] != 'unsupported',
                                  id='renpylens-tools-gallery', xsize=inner,
                                  text_xmaximum=inner - appearance.metric('button_padding') * 2)
                if state['support'] in ('partial', 'unsupported'):
                    appearance.label(self.text('gallery_' + state['support']), inner)
            if self.tools.configuration['features']['dialogue_opacity']:
                value = self.tools.configuration['opacity']
                appearance.button(self.text('opacity_button') + ': ' + str(value) + '%', self.toggle_opacity,
                                  active=value != 100, id='renpylens-tools-opacity-toggle', xsize=inner,
                                  text_xmaximum=inner - appearance.metric('button_padding') * 2)
                if self.opacity_open:
                    appearance.panel(inner, slider=True)
                    ui.vbox(spacing=gap, style=appearance.style)
                    available = inner - padding * 2
                    appearance.slider(self.adjustment, available,
                                      unhovered=self.flush_opacity, id='renpylens-tools-opacity')
                    appearance.button(self.text('reset'), self.reset_opacity, id='renpylens-tools-reset',
                                      xsize=available, text_xmaximum=available - padding * 2)
                    ui.close()
                if self.tools.opacity.state == 'unsupported':
                    appearance.label(self.text('opacity_unsupported'), inner)
            if self.tools.configuration['features']['auto_advance']:
                enabled = self.tools.auto_advance.enabled
                if not enabled:
                    self.auto_open = False
                appearance.button(self.text('auto_advance_button'), self.toggle_auto_advance,
                                  active=enabled, id='renpylens-tools-auto-toggle', xsize=inner,
                                  text_xmaximum=inner - appearance.metric('button_padding') * 2)
                if self.auto_open:
                    appearance.panel(inner, slider=True)
                    ui.vbox(spacing=gap, style=appearance.style)
                    appearance.slider(self.auto_adjustment, inner - padding * 2,
                                      unhovered=self.close_auto_panel, id='renpylens-tools-auto-speed')
                    ui.close()
            if self.error:
                appearance.label(self.error, inner, error=True)
            ui.close()
        self.overlay.set_children(header.child, panel.child if panel else None)
        ui.add(self.overlay)
        if self.pending_opacity is not None or self.pending_auto_speed is not None:
            ui.timer(0.12, action=self.flush_settings, id='renpylens-tools-flush')
