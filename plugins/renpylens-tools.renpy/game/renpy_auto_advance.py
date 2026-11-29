# -*- coding: utf-8 -*-
"""Own native auto-forward preferences without replacing dialogue behavior."""


class AutoAdvance(object):
    def __init__(self, renpy):
        self.renpy = renpy
        self.speed = 50
        self.original, self.applied = {}, {}

    @property
    def enabled(self):
        preferences = self.renpy.game.preferences
        return bool(preferences.afm_enable and preferences.afm_time)

    def write(self, name, value):
        preferences = self.renpy.game.preferences
        if name not in self.original or getattr(preferences, name) != self.applied[name]:
            self.original[name] = getattr(preferences, name)
        self.apply(name, value)
        self.applied[name] = value

    def apply(self, name, value):
        if name == 'afm_time':
            # Preference('auto-forward time', value) accepts only integers in
            # Ren'Py 7/8. Its native slider uses SetField for fractional times.
            self.renpy.store.SetField(self.renpy.game.preferences, name, value)()
        else:
            self.renpy.store.Preference('auto-forward', 'enable' if value else 'disable')()

    def apply_speed(self):
        # Ren'Py uses seconds per 250 characters. Zero disables AFM, so the
        # fastest position stays positive; text/voice timing remains native.
        self.write('afm_time', max(0.1, 30.0 * (100 - self.speed) / 100.0))

    def set_enabled(self, enabled):
        if enabled:
            self.apply_speed()
        self.write('afm_enable', enabled)

    def set_speed(self, speed):
        self.speed = speed
        if self.enabled:
            self.apply_speed()

    def configure(self, speed, available):
        changed = self.speed != speed
        self.speed = speed
        if not available:
            self.close()
        elif changed and self.applied and self.enabled:
            self.apply_speed()

    def close(self):
        preferences = self.renpy.game.preferences
        for name in ('afm_enable', 'afm_time'):
            if name in self.applied and getattr(preferences, name) == self.applied[name]:
                self.apply(name, self.original[name])
        self.original.clear()
        self.applied.clear()
