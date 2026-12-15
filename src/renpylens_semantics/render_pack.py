# -*- coding: utf-8 -*-
"""Identifiers shared by the pack compiler and guests, including Ren'Py 7."""
from __future__ import unicode_literals

import binascii
import hashlib
import json
import re
import unicodedata

from .runtime_compat import normalize_speaker_name
from renpylens_semantics.text_markup import plain_template


VERSION = 1
STABLE = 'render-pack-v1'
NUMBER = re.compile(r'\d+(?:[.,:/]\d+)*(?:[%％])?')
NUMBER_TOKEN = re.compile(r'⟦RL_NUMBER_\d+⟧')
UI_FIELD = re.compile(r'(?<!\[)\[([A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*)([^\[\]]*)\](?!\])')
VARIABLE_TOKEN = re.compile(r'⟦RL_V_\d+⟧')
try:
    _STRING = basestring
except NameError:
    _STRING = str


def ui_source(source):
    return unicodedata.normalize('NFC', source.replace('\r\n', '\n').replace('\r', '\n')).strip()


def shared_ui_key(source, template=None):
    source = ui_source(source)
    if template is not None:
        plain = ui_source(plain_template(template))
        if plain == source and not source.endswith(('.', '!', '?', '。', '！', '？', '…')):
            # Explicit short captions can use the number as their identity
            # (e.g. chapter buttons). Prose can also arrive as screen text.
            return source, (), []
        fields = list(UI_FIELD.finditer(plain))
        if fields:
            literals = [plain[0 if not index else fields[index-1].end():field.start()]
                        for index,field in enumerate(fields)]
            literals.append(plain[fields[-1].end():])
            if len(fields) == 1 and not any(c.isalnum() for part in literals for c in part):
                # A complete caption supplied by a screen argument is the
                # translatable text, e.g. the contents of a notification.
                return numeric_key(source)
            if all(literals[1:-1]):
                matcher = re.match('^'+'(.+?)'.join(re.escape(part) for part in literals)+r'\Z',
                                   source,re.DOTALL)
                if matcher:
                    values = list(matcher.groups())
                    if (all(NUMBER.match(value) and NUMBER.match(value).end()==len(value) for value in values)
                            and not any(NUMBER.search(part) for part in literals)):
                        return numeric_key(source)
                    protected = ''.join(literal+'⟦RL_V_%d⟧'%index
                                        for index,literal in enumerate(literals[:-1])) + literals[-1]
                    return protected, tuple('variable:'+field.group(2) for field in fields), values
    return numeric_key(source)


def shared_ui_id(game_id, source, structure=()):
    if not structure:
        name = 'interface:' + game_id + ':' + source
    else:
        name = 'interface-number-v2:' + json.dumps([game_id, source, structure], ensure_ascii=False)
    # Keep existing UUID5 cache IDs without importing uuid, which old Ren'Py
    # distributions omit. The URL namespace and version/variant bits are fixed.
    namespace = binascii.unhexlify(b'6ba7b8119dad11d180b400c04fd430c8')
    value = hashlib.sha1(namespace + name.encode('utf-8')).hexdigest()[:32]
    return value[:12] + '5' + value[13:16] + '%x' % ((int(value[16], 16) & 3) | 8) + value[17:]


def ui_pack_binding(structure):
    return {'numbers': list(structure)} if structure else {}


def ui_values(structure, values):
    token = '⟦RL_V_%d⟧' if structure and structure[0].startswith('variable:') else '⟦RL_NUMBER_%d⟧'
    return dict((token%index,value) for index,value in enumerate(values))


def ui_name_key(variable, value):
    return json.dumps([variable, normalize_speaker_name(ui_source(value))], ensure_ascii=True)


def localize_ui_values(template, structure, values, names):
    if not template or not names or not structure or not structure[0].startswith('variable:'):
        return values
    fields = list(UI_FIELD.finditer(plain_template(template)))
    if len(fields) != len(values):
        return values
    return [names.get(ui_name_key(field.group(1), value), names.get(ui_name_key('', value), value))
            if field.group(2) in ('', '!s') else value for field,value in zip(fields,values)]


def render_ui_values(translation, structure, values):
    resolved = ui_values(structure,values)
    pattern = VARIABLE_TOKEN if structure and structure[0].startswith('variable:') else NUMBER_TOKEN
    tokens = pattern.findall(translation)
    if sorted(tokens)!=sorted(resolved):
        return ''
    return pattern.sub(lambda match:resolved[match.group(0)],translation)


def numeric_key(source):
    values = []
    def replace(match):
        values.append(match.group(0))
        return '⟦RL_NUMBER_%d⟧' % (len(values)-1)
    template = NUMBER.sub(replace,source)
    return template, tuple(re.sub(r'\d+', 'n', value) for value in values), values


def render_numbers(template, values):
    if any(int(token.split('_')[-1][:-1]) >= len(values) for token in NUMBER_TOKEN.findall(template)):
        return ''
    return NUMBER_TOKEN.sub(lambda match:values[int(match.group(0).split('_')[-1][:-1])],template)


def valid_numeric_template(source, translation, structure):
    """All parameters must survive once, including format and literal signs."""
    expected = ['⟦RL_NUMBER_%d⟧' % index for index in range(len(structure))]
    return bool(expected and sorted(NUMBER_TOKEN.findall(source)) == sorted(expected)
                and sorted(NUMBER_TOKEN.findall(translation)) == sorted(expected)
                and not re.search(r'⟦RL_[^⟧]*⟧', NUMBER_TOKEN.sub('',translation))
                and all(isinstance(part,_STRING) and re.match(r'^n(?:[.,:/]n)*(?:[%％])?\Z',part) for part in structure))


def context_key(history):
    if not history or not history.get('aligned'):
        return ''
    rows = [(row.get('display_text') or row.get('what') or row.get('source', ''),
             normalize_speaker_name(row.get('who') or row.get('speaker', ''))) for row in history.get('entries', ())[-8:]]
    if len(rows) < 8 and not history.get('complete'):
        return ''
    encoded = json.dumps([rows, history.get('choice_context', '')], ensure_ascii=True, separators=(',', ':'))
    return STABLE + ':' + hashlib.sha256(encoded.encode('ascii')).hexdigest()


def binding_key(binding):
    return json.dumps(binding, sort_keys=True)


def story_binding(role, binding, speaker):
    if role != 'dialogue':
        return dict(binding)
    return dict(binding, character_id=speaker.get('character_id', ''), speaker=normalize_speaker_name(speaker.get('source', '')))


def mirror_units(units, include_entry_id):
    """Index the wire bindings once, retaining conflicting legacy candidates as misses."""
    entries = {}
    for row in units:
        key = (row['visit'],row['role'],binding_key(row['binding']),row['source'])
        prior = entries.get(key)
        value = {field:item for field,item in row.items() if include_entry_id or field!='entry_id'}
        if prior is not None and prior.get('ambiguous'):
            continue
        if prior is not None and prior['translation']!=row['translation']:
            value.update(translation='',ambiguous=True)
        entries[key] = value
    return entries
