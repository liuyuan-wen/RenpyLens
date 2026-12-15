# -*- coding: utf-8 -*-
"""Public, Python-2-compatible game extension context and read-only analysis."""
from __future__ import unicode_literals
import importlib
import os
import sys
import time
import types

from .game_tools_ui import GameToolsUI
from .game_tools_overlay import create_overlay
from .game_tools_theme import THEME
from .expressions import source
from .gallery import gallery_catalog
from .gallery_screens import screen_actions
from .gallery_static import CatalogReader, Unresolved
from .gallery_collections import filtered_images
from .function_effects import plain_container
from .function_registry import FunctionRegistry
from .function_source import function_syntax
from .renpy_adapter import screen_source_records
from .runtime_compat import string_types, static_attribute, SimpleNamespace
from .engine_contracts import native_function
from .static_values import constant_value

_predicates = {}

def register_predicate(name, callback):
    _predicates[name] = callback

def remove_predicate(name):
    _predicates.pop(name, None)

def predicate(name):
    callback = _predicates.get(name)
    return bool(callback and callback())


class GameContext(object):
    def __init__(self, renpy, emit):
        self.renpy, self.emit = renpy, emit
        self.releases = []

    def defer(self, release):
        self.releases.append(release)
        return release

    def close(self):
        releases, self.releases = self.releases[::-1], []
        errors = []
        for release in releases:
            try:
                release()
            except Exception as error:
                errors.append(str(error))
        if errors:
            raise RuntimeError('; '.join(errors))


class ExtensionLoader(object):
    def __init__(self, renpy, send):
        self.renpy, self.send = renpy, send
        self.entries, self.retired = {}, set()

    def unload(self, handle):
        entry = self.entries.get(handle)
        self.retired.add(handle)
        if entry is None:
            return None
        plugin = entry['plugin']
        try:
            result = plugin.close() if plugin is not None else None
        finally:
            entry['context'].close()
        del self.entries[handle]
        # Other mods may retain inert wrappers and their module globals.
        prefix = entry['namespace']
        for name in list(sys.modules):
            if name == prefix or name.startswith(prefix + '.'):
                del sys.modules[name]
        return result

    def close(self):
        errors = []
        for handle in list(self.entries):
            try:
                self.unload(handle)
            except Exception as error:
                errors.append(str(error))
        if errors:
            raise RuntimeError('; '.join(errors))

    def handle(self, message, session_id):
        if message.get('session_id') != session_id:
            return
        handle = message.get('handle', '')
        result, failure = None, None
        try:
            if time.time() > message.get('expires_at', 0):
                raise RuntimeError('Game extension request expired')
            operation = message.get('operation')
            if operation == 'load':
                if handle in self.retired:
                    raise RuntimeError('Game extension generation has stopped')
                if handle in self.entries:
                    raise RuntimeError('Game extension is already loaded')
                namespace = '_renpylens_game_' + handle.replace('-', '_')
                package = types.ModuleType(str(namespace))
                package.__path__ = [message['root']]
                sys.modules[namespace] = package
                def emit(name, payload):
                    entry['sequence'] += 1
                    self.send('game_extension_event', handle=handle, name=name, payload=payload, event_seq=entry['sequence'])
                context = GameContext(self.renpy, emit)
                entry = self.entries[handle] = dict(namespace=namespace, context=context, plugin=None, sequence=0)
                module_name = message['entry'][:-3].replace('\\', '.').replace('/', '.')
                old_bytecode = sys.dont_write_bytecode
                try:
                    sys.dont_write_bytecode = True
                    module = importlib.import_module(namespace + '.' + module_name)
                    entry['plugin'] = module.activate(context)
                finally:
                    sys.dont_write_bytecode = old_bytecode
            elif operation == 'call':
                entry = self.entries[handle]
                result = entry['plugin'].call(message['method'], message.get('params', {}))
            elif operation == 'unload':
                result = self.unload(handle)
            else:
                raise ValueError('Unknown game extension operation')
        except Exception as error:
            failure = dict(code='GAME_EXTENSION_ERROR', message=str(error), details=dict(type=type(error).__name__))
        entry = self.entries.get(handle)
        if entry is not None:
            entry['sequence'] += 1
        self.send('game_extension_result', handle=handle, request_id=message.get('request_id', ''),
                  result=result, error=failure, event_seq=entry['sequence'] if entry else 0)
