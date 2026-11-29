"""Pure-text typography transport shared by providers and forwarding plugins.

Offsets are Unicode code points, never UTF-16 units. Font IDs are opaque host
resources; no paths or font binaries are sent to a translation model.
"""
from copy import deepcopy
import re
import unicodedata


STYLE_TOKEN = re.compile(r'⟦RL_([SE])_(\d+)⟧')
STYLE_FRAGMENT = re.compile(r'⟦RL_[SE]_[^⟧]*(?:⟧|$)')
STYLE_RULE = ('\nTranslate the text inside each ⟦RL_S_n⟧…⟦RL_E_n⟧ pair too, keeping the pair and its ID '
              'around the corresponding translated phrase. Markers have zero width; keep normal word spacing '
              '(e.g. a ⟦RL_S_1⟧strange⟦RL_E_1⟧ voice).')


def readable_letters(text):
    """Font-style Unicode letters carry presentation, not a different word."""
    return ''.join(unicodedata.normalize('NFKC',char)
        if unicodedata.decomposition(char).startswith('<font>') else char for char in text)


def strip_styles(text, *, pending=False):
    value = STYLE_FRAGMENT.sub('', str(text or ''))
    if pending:
        value = re.sub(r'⟦(?:R(?:L(?:_(?:[SE](?:_\d*)?)?)?)?)?$', '', value)
    return value


def checked_spans(text, spans):
    """Reject ambiguous/invalid metadata without invalidating the translation."""
    result = []
    for span in spans or ():
        if not isinstance(span, dict):
            return []
        start, end = span.get('start'), span.get('end')
        if type(start) is not int or type(end) is not int or not 0 <= start < end <= len(text):
            return []
        result.append(deepcopy(span))
    result.sort(key=lambda span: (span['start'], span['end']))
    if any(a['end'] > b['start'] for a, b in zip(result, result[1:])):
        return []
    return result


def encode_styles(text, typography):
    spans = checked_spans(text, (typography or {}).get('spans'))
    # A font covering the entire item is presentation metadata, not a range
    # alignment task for the model.
    spans = [span for span in spans if span['start'] or span['end'] != len(text)]
    parts, previous, lookup = [], 0, {}
    for number, span in enumerate(spans, 1):
        parts.extend((text[previous:span['start']], f'⟦RL_S_{number}⟧',
                      text[span['start']:span['end']], f'⟦RL_E_{number}⟧'))
        previous = span['end']
        lookup[number] = {key:deepcopy(value) for key, value in span.items() if key not in ('start', 'end')}
    parts.append(text[previous:])
    encoded = ''.join(parts)
    return readable_letters(encoded) if typography else encoded, lookup


def normalize_typography(text, typography):
    result = deepcopy(typography or {})
    spans = checked_spans(text, result.get('spans'))
    if len(spans) == 1 and spans[0]['start'] == 0 and spans[0]['end'] == len(text):
        if spans[0].get('font'):
            result['font'] = spans[0]['font']
        result['spans'] = []
    return result


def decode_styles(text, lookup, *, pending=False):
    parts, spans, opened, seen = [], [], None, set()
    previous, length, valid = 0, 0, True
    for token in STYLE_TOKEN.finditer(text):
        piece = text[previous:token.start()]
        parts.append(piece)
        length += len(piece)
        kind, number = token[1], int(token[2])
        if kind == 'S':
            if opened is not None or number in seen or number not in lookup:
                valid = False
            opened = (number, length)
            seen.add(number)
        elif opened is None or opened[0] != number:
            valid = False
        else:
            if opened[1] < length:
                spans.append({**lookup.get(number, {}), 'start':opened[1], 'end':length})
            opened = None
        previous = token.end()
    tail = text[previous:]
    if pending:
        tail = re.sub(r'⟦[^⟧]*$', '', tail)
    parts.append(tail)
    value = ''.join(parts)
    if STYLE_FRAGMENT.search(value):
        valid = False
        value = STYLE_FRAGMENT.sub('',value)
    if pending and opened is not None and opened[0] in lookup and opened[1] < len(value):
        spans.append({**lookup[opened[0]], 'start':opened[1], 'end':len(value)})
    if not pending and (opened is not None or seen != set(lookup)):
        valid = False
    return value, checked_spans(value, spans) if valid else []


def replace_tokens(text, spans, replacements, *, prefix='', suffix=''):
    """Restore dynamic values while moving style boundaries with each edit."""
    spans = checked_spans(text, spans)
    for token, replacement in replacements.items():
        replacement = str(replacement or '')
        start = 0
        while token and (position := text.find(token, start)) >= 0:
            stop, delta = position + len(token), len(replacement) - len(token)
            for span in spans:
                span['start'] = (span['start'] + delta if span['start'] >= stop else
                                 position if span['start'] > position else span['start'])
                span['end'] = (span['end'] + delta if span['end'] >= stop else
                               position + len(replacement) if span['end'] > position else span['end'])
            text = text[:position] + replacement + text[stop:]
            start = position + len(replacement)
    for span in spans:
        span['start'] += len(prefix)
        span['end'] += len(prefix)
    return prefix + text + suffix, spans


def slice_typography(typography, start, end):
    result = deepcopy(typography or {})
    result['spans'] = [{**span, 'start':max(start, span['start']) - start,
                       'end':min(end, span['end']) - start}
                      for span in result.get('spans', ())
                      if span['start'] < end and span['end'] > start]
    return result


def single_line(text, spans):
    value, spans = replace_tokens(text,spans,{'\r\n':' ','\n':' ','\r':' '})
    trim = len(value)-len(value.lstrip())
    value = value.strip()
    spans = [{**span,'start':span['start']-trim,'end':span['end']-trim} for span in spans]
    return value,checked_spans(value,spans)
