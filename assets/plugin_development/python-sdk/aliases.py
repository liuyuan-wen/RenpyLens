"""Shared alias validation and lookup; aliases retain their owning identity."""
from .names import name_key


def checked_aliases(values):
    if not isinstance(values, (list, tuple)):
        raise ValueError('Aliases must be a list')
    result = {}
    for row in values:
        if not isinstance(row, dict) or not isinstance(row.get('source'), str) or not isinstance(row.get('translation'), str):
            raise ValueError('An alias needs source and translation')
        source, translation = row['source'].strip(), row['translation'].strip()
        if not source or any(c in source + translation for c in ('\n', '\r', '⟦', '⟧')):
            raise ValueError('Invalid alias spelling')
        key = name_key(source)
        value = dict(source=source, translation=translation)
        if key in result:
            if result[key]['translation'] != translation:
                raise ValueError('Conflicting alias spellings')
            continue
        result[key] = value
    return list(result.values())


def spellings(profile):
    return [profile.get('display_name') or profile.get('speaker', ''), *[
        row if isinstance(row, str) else row.get('source', '') for row in profile.get('aliases', ())]]


def matches(profile, source):
    return bool(source) and any(name_key(value) == name_key(source) for value in spellings(profile))


def translated_spelling(profile, source):
    if name_key(source) == name_key(profile.get('display_name', profile.get('speaker', ''))):
        return profile.get('translated_name', '')
    values = [row.get('translation', '') for row in profile.get('aliases', ())
              if isinstance(row, dict) and name_key(row.get('source', '')) == name_key(source)]
    return values[0] if len(values) == 1 else ''
