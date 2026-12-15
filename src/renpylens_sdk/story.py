"""Basic occurrence matching shared by live history and optional route policy."""


def choice_path(item):
    return tuple(tuple(step) for step in item.get('choice_path', ()))


def same_position(left, right):
    if (left.get('source') or left.get('what', '')) != (right.get('source') or right.get('what', '')):
        return False
    for key in ('who', 'character_id', 'entry_type'):
        default = 'dialogue' if key == 'entry_type' else ''
        if left.get(key, default) != right.get(key, default):
            return False
    for key in ('node_id', 'position'):
        if key in left and key in right and left[key] != right[key]:
            return False
    return choice_path(left) == choice_path(right)


def canonical_line(item):
    source = item.get('source') or item.get('what', '')
    values = item.get('token_values') or {}
    displayed = item.get('display_text') or source
    for token, value in values.items():
        displayed = displayed.replace(token, str(value))
    return [source, displayed, item.get('character_id', ''),
            ' '.join((item.get('who') or item.get('speaker') or '').split()), item.get('entry_type', 'dialogue'),
            sorted(values.items()), bool(item.get('screen_text'))]


def context_line(item):
    line = canonical_line(item)
    return [line[1], line[3], line[4], line[2]]
