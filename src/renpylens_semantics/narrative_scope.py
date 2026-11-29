"""Shared overlap rules for semantic targets."""


def symbol_key(symbol):
    if symbol.kind == 'unknown':
        return '*'
    if symbol.kind == 'local':
        return 'local:' + symbol.owner + ':' + symbol.name
    if symbol.base is not None:
        return symbol_key(symbol.base) + ('.' + symbol.member if symbol.kind == 'attribute' else '[*]')
    return symbol.display()


def overlaps(left, right):
    if '*' in (left, right):
        return True
    return left == right or left.startswith(right + '.') or right.startswith(left + '.') or left.startswith(right + '[') or right.startswith(left + '[')
