# -*- coding: utf-8 -*-
"""Static speaker discovery shared by the host and the Python 2/3 guest."""
from __future__ import unicode_literals

import re

from .text_markup import SCOPED, TAG

try:
    _unicode = unicode
except NameError:
    _unicode = str

_TEMPLATE = re.compile(r'[\[\]{}<>⟦⟧\\\r\n]|%(?:\d+\$)?[sdif]|%\([^)]+\)\w')
_LABEL = re.compile(r'(?:narrator|disclaimer|system|crowd|old lady|(?:guy|girl) [a-z])\Z', re.I)
_INTERNAL = frozenset(('adv', 'nvl', 'narrator', 'extend', 'centered', 'vcentered',
                       'name_only', 'nvl_narrator', 'adv_narrator'))


def _display_tag(match):
    tag = match.group(1)
    if tag and tag.lstrip('/').partition('=')[0] in SCOPED:
        return ''
    return match.group()


def _text(value):
    if type(value) is _unicode:
        return value
    if type(value) is str:  # Python 2 byte string
        return value.decode('utf-8', 'replace')
    return None


def _store_key(key):
    return key and not key.startswith('_') and key not in _INTERNAL


def static_name(value, renpy=False):
    value = _text(value)
    if not value:
        return ''
    if renpy and '{' in value:
        value = TAG.sub(_display_tag, value)
    value = value.strip()
    if not value or _TEMPLATE.search(value) or _LABEL.match(value):
        return ''
    return value if any(c.isalpha() for c in value) else ''


def static_profiles(rows, renpy=False, source_bindings=False):
    """Keep distinct actor IDs, rejecting ambiguous names for a single ID."""
    names = {}
    bindings = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        key = _text(row.get('character_id'))
        if not key or not key.strip():
            continue
        if renpy and not _store_key(key):
            continue
        name = static_name(row.get('who'), renpy)
        if name and names.setdefault(key, name) != name:
            names[key] = ''
        if source_bindings and row.get('profile_id'):
            bindings[key] = row['profile_id']
    result = []
    for key, name in names.items():
        if name:
            profile = dict(character_id=key, who=name)
            if key in bindings and names.get(bindings[key]) == name:
                profile['profile_id'] = bindings[key]
            result.append(profile)
    return result


def store_profiles(runtime):
    """Use only initialized instance fields. Never evaluate dynamic names or properties."""
    base = getattr(getattr(runtime, 'character', None), 'ADVCharacter', None)
    store = getattr(runtime, 'store', None)
    if base is None or store is None:
        return []
    result = []
    seen = set()
    for key, obj in vars(store).items():
        if not issubclass(type(obj), base) or id(obj) in seen:
            continue
        key = _text(key)
        if not _store_key(key):
            continue
        fields = object.__getattribute__(obj, '__dict__')
        if fields.get('dynamic', False) is not False:
            continue
        name = static_name(fields.get('name'), True)
        if not name:
            continue
        prefix, suffix = _text(fields.get('who_prefix', '')), _text(fields.get('who_suffix', ''))
        if prefix is None or suffix is None:
            continue
        if prefix or suffix:
            name = static_name(prefix + name + suffix, True)
        if name:
            seen.add(id(obj))
            result.append(dict(character_id=key, who=name))
    return result
