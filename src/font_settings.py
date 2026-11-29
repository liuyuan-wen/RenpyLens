"""Shared recent-font ordering for settings and native font pickers."""


def recent_fonts(selected, previous, history):
    return list(dict.fromkeys(font for font in [selected, previous, *history] if font))[:3]
