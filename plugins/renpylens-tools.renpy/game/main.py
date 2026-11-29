# -*- coding: utf-8 -*-
"""Ren'Py tools entry, loaded only while this external plugin is enabled."""
from .renpy_tools import RenpyTools
from . import renpy_gallery_tools
from renpylens_semantics.game_sdk import register_predicate, remove_predicate


class Extension(object):
    def __init__(self, context):
        register_predicate(renpy_gallery_tools.__name__, renpy_gallery_tools.gallery_enabled)
        context.defer(lambda:remove_predicate(renpy_gallery_tools.__name__))
        self.tools = RenpyTools(context.renpy, lambda name, **payload:context.emit(name, payload))

    def call(self, method, params):
        tools = self.tools
        if method == 'configure':
            tools.configure(params['options'], params['labels'])
        elif method == 'gallery':
            tools.gallery.set_enabled(params['enabled'])
        elif method == 'opacity':
            tools.opacity.set_value(params['value'])
        elif method == 'status':
            if tools.configuration['enabled'] and tools.configuration['features']['gallery']:
                tools.gallery.discover()
        else:
            raise ValueError('Unknown Ren\u2019Py tool method')
        return tools.snapshot()

    def close(self):
        tools = self.tools
        if tools.panel is not None:
            tools.panel.flush_settings()
        result = tools.snapshot()
        tools.configuration = dict(tools.configuration, enabled=False)
        if tools.panel is not None:
            tools.panel.close()
        tools.gallery.set_enabled(False)
        tools.opacity.close()
        tools.auto_advance.close()
        tools.visibility.close()
        return result


def activate(context):
    return Extension(context)
