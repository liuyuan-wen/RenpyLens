"""Thin optional embedded guest factory. No rendering or page policy fallback."""
import os
from .native_embedded import load_embedded


def method_function(method):
    return getattr(method,'__func__',method)


def Presentation(renpy, send):
    archive = getattr(renpy,'_renpylens_kernel_path',None) or os.path.join(renpy.config.gamedir,'_renpylens_semantics.zip')
    factory,status = load_embedded(archive)
    if factory is None:
        raise ImportError(status.get('reason','Embedded presentation guest unavailable'))
    return factory(renpy,send)
