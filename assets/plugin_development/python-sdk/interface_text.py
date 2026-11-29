"""Stable interface identities for labels containing changing numeric values."""
import re
import json
from .translation_quality import PLACEHOLDER_PATTERN

NUMBER = re.compile(r'\d+(?:[.,:/]\d+)*(?:[%％])?')
NUMBER_TOKEN = re.compile(r'⟦RL_NUMBER_\d+⟧')

INTERFACE_PURPOSES = ('button_label', 'message', 'tooltip', 'other_ui')


def normalize_interface_entry(entry):
    """Normalize typed UI identity without evaluating engine templates."""
    if entry.get('purpose') not in INTERFACE_PURPOSES:
        raise ValueError('Unknown interface purpose')
    if not isinstance(entry.get('key'), str) or not entry['key']:
        raise ValueError('Interface entries require a request key')
    if not isinstance(entry.get('source'), str) or not isinstance(entry.get('context_key'), str):
        raise ValueError('Interface source and context_key must be strings')
    source = entry['source']
    hints = re.findall(r'\{#([^{}]*)\}', source)
    result = {**entry, 'source':re.sub(r'\{#[^{}]*\}', '', source),
              'disambiguation':entry.get('disambiguation') or '|'.join(hints)}
    if isinstance(entry.get('official_translation'), dict):
        result['official_translation'] = {**entry['official_translation'],
            'text':re.sub(r'\{#[^{}]*\}', '', entry['official_translation'].get('text', ''))}
    return result


def interface_prompt_context(characters):
    """Numbered UI reference data; opaque cache/instance keys stay private."""
    rows = []
    for number, character in enumerate(characters, 1):
        if character.get('entry_type') != 'interface' or character.get('purpose') not in INTERFACE_PURPOSES:
            continue
        row = {'line':number, 'purpose':character['purpose']}
        if character.get('disambiguation'):
            row['disambiguation'] = character['disambiguation']
        rows.append(row)
    return ('UI context (reference only):\n' + json.dumps(rows, ensure_ascii=False)) if rows else ''


def has_interface_text(source):
    """Engine variable markers and changing numbers are not natural language."""
    return any(character.isalpha() for character in PLACEHOLDER_PATTERN.sub('',source))


def interface_template(source):
    values = {}
    def replace(match):
        token = '⟦RL_NUMBER_' + str(len(values)) + '⟧'
        values[token] = match[0]
        return token
    if NUMBER_TOKEN.search(source):
        return source,values
    if PLACEHOLDER_PATTERN.search(source):
        return source,values
    return NUMBER.sub(replace,source),values


def numeric_interface_parts(source, token_values=None):
    """Extract raw numbers once; prepared tokens require actual supplied values."""
    template, values = interface_template(source)
    supplied = token_values or {}
    for token in PLACEHOLDER_PATTERN.findall(template):
        if token in supplied and supplied[token] is not None:
            values[token] = supplied[token]
    structure = []
    for match in NUMBER_TOKEN.finditer(template):
        value = values.get(match[0])
        structure.append(re.sub(r'\d+', 'n', str(value)) if value is not None else '?')
    return template, values, tuple(structure)


def resolve_template(value, values):
    return PLACEHOLDER_PATTERN.sub(lambda match:str(values[match[0]]) if match[0] in values and values[match[0]] is not None else match[0],value)
