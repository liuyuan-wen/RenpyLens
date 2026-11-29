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
    return method(version, node_id, source, visit, **context)


def load_embedded(kernel_archive):
    module,status = load_guest(kernel_archive,'rl_renpy_embedded','renpylens-embedded.renpy-guest','embedded')
    return (module.Presentation if module is not None else None),status
