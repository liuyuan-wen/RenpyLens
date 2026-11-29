"""Read native Menu argument sources."""
from .static_values import constant_value


def argument_sources(arguments):
    positional, keywords, errors = [], {}, []
    if arguments is None:
        return positional, keywords, errors
    starred = set(getattr(arguments, 'starred_indexes', ()) or ())
    double = set(getattr(arguments, 'doublestarred_indexes', ()) or ())
    for index, (key, expression) in enumerate(getattr(arguments, 'arguments', ()) or ()):
        if index in starred:
            value, known = constant_value(expression)
            if known and isinstance(value, (tuple, list)):
                positional.extend(repr(item) for item in value)
            else:
                errors.append('dynamic-menu-argument-unpacking')
        elif index in double:
            value, known = constant_value(expression)
            if known and isinstance(value, dict):
                keywords.update((name, repr(item)) for name, item in value.items())
            else:
                errors.append('dynamic-menu-keyword-unpacking')
        elif key is None:
            positional.append(str(expression))
        else:
            keywords[str(key)] = str(expression)
    return positional, keywords, errors
