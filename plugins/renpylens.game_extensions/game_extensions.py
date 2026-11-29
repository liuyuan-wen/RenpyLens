"""Provide restricted native transport; game behavior lives in external plugins."""
from .extension_session import GameExtensions


def activate(context, host):
    extensions = GameExtensions(context, host.registry, host.config)
    host.components['game_extensions'] = extensions
    context.defer(extensions.close)
    context.subscribe('session.message', extensions.receive)
    context.subscribe('session.invalidating', extensions.invalidate)
    context.subscribe('session.exited', extensions.invalidate)
    context.provide('game.extensions', extensions.handlers())
