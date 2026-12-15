# -*- coding: utf-8 -*-
"""Stable story references shared by the live engine, exporter, and host."""
from __future__ import unicode_literals

from .runtime_compat import normalize_speaker_name
import hashlib
from itertools import chain
import json
import re


def digest(value):
    encoded = json.dumps(value, ensure_ascii=True, sort_keys=True, separators=(',', ':'))
    return hashlib.sha256(encoded.encode('ascii')).hexdigest()


def engine_node_id(name):
    """The exporter records the same engine name as the live AST."""
    return 'N_' + digest(['renpy-statement', str(name)])[:32] if name else ''


def native_node_id(renpy, node):
    name = getattr(node, 'name', None)
    if not isinstance(name, (str, tuple)) and type(name).__name__ != 'unicode':
        return ''
    try:
        registered = renpy.game.script.namemap.get(name)
    except (AttributeError, TypeError):
        return ''
    return engine_node_id(name) if registered is node else ''


def story_key(node, role, source, speaker='', character='', index=None, values=None):
    """The visible source and active speaker check the runtime variant.

    Context and visit order belong to the request and history. Placeholder
    values already represented in a template are substituted at display.
    """
    if not re.match(r'^N_[0-9a-f]{32}$', node or '') or not source:
        return ''
    if role not in ('dialogue', 'choice') or (role == 'choice' and type(index) is not int):
        return ''
    # A value not represented in the source cannot be safely reapplied to a
    # different visit. Engine adapters may give it a separate identity.
    semantic_values = dict((key, value) for key, value in (values or {}).items() if key not in source)
    return digest([role, node, index, source, normalize_speaker_name(speaker), character, semantic_values])


def translation_id(scope, key):
    return digest(['story-translation-v1', list(scope), key])


def compatible_story_record(row, recorded, current, legacy_policy=None):
    """Check the saved occurrence and the evidence available for its policy."""
    key = row.get('story_key')
    return bool(key and len(recorded) == len(current) == 4
                and tuple(recorded[:3]) == tuple(current[:3])
                and row.get('id') == translation_id(recorded, key)
                and (recorded[3] == current[3] or row.get('is_manual')
                     or (recorded[3] == legacy_policy and row.get('story_machine_policy') == current[3])))


def story_context(history, preceding=(), choices=()):
    """Reuse story translations directly by script node, slot, speaker and source."""
    return ''


def contextual_key(key, context):
    return digest(['prefix', key, context]) if key and context else key


def speaker_slot(key):
    return digest(['story-slot', key, 'speaker'])
