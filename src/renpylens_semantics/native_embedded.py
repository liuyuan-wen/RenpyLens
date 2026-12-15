"""Load only the optional owned embedded guest; never execute source policy."""
import inspect
from .native_prediction import load_guest


def begin_page(presentation, version, node_id, source, visit='', **context):
    """Pass optional page context supported by the loaded guest's actual API.

    New guests declare their extensions; older inspectable callables retain
    their actual signature. TypeError from the operation itself remains visible.
    """
    method = presentation.begin_page
    names=getattr(presentation,'page_context_fields',None)
    if names is None:
        try:argspec = (getattr(inspect, 'getfullargspec', None) or inspect.getargspec)(method)
        except TypeError:
            # Old Cython/Python 2 methods expose no signature. They retain the
            # four positional baseline arguments, without optional extensions.
            names=()
        else:
            names=None if (getattr(argspec,'varkw',None) or getattr(argspec,'keywords',None)) else (
                argspec.args + getattr(argspec,'kwonlyargs',[]))
    if names is not None:
        context = dict((key, value) for key, value in context.items() if key in names)
    result = method(version, node_id, source, visit, **context)
    if source and context.get('menu_active'):
        # begin_page saves the outgoing say for menus without their own body.
        # A narrated menu can adopt that very same widget. Give it the new
        # page before snapshot assigns widget versions or the first paint.
        _adopt_menu_body(presentation, source)
    return result


def _adopt_menu_body(presentation, source):
    retained = getattr(presentation, 'retained_say', None)
    if not retained:
        return
    screen_api = presentation.renpy.display.screen
    for owner, record in list(retained.items()):
        if record['page'][2] != source:
            continue
        key = record['widget_id']
        body = owner if key is None else getattr(owner, 'widgets', {}).get(key)
        if body is None:
            continue
        # Both legacy direct Text and current screen-owned Text can have
        # receipts. Do not transfer a fading screen with the same source.
        for name in ('say', 'multiple_say', 'nvl'):
            screen = screen_api.get_screen(name)
            if screen is None or (key is not None and owner is not screen):
                continue
            if getattr(screen, 'widgets', {}).get(key or 'what') is body:
                retained.pop(owner, None)
                break


def load_embedded(kernel_archive):
    module,status = load_guest(kernel_archive,'rl_renpy_embedded','renpylens-embedded.renpy-guest','embedded')
    return (module.Presentation if module is not None else None),status
