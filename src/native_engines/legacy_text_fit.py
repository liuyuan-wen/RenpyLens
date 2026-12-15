# SPDX-License-Identifier: GPL-3.0-only
"""Conservative text preparation for legacy embedded renderers.

An empty preparation result means leave the game text untouched and use overlay.
"""
from collections import Counter
from functools import lru_cache
import json
from pathlib import Path
import re
import unicodedata

TAG = re.compile(r'\[[^\[\]\n]*\]|\{[^{}\n]*\}|\\[A-Za-z]+(?:\[[^\]\n]*\])?')
NO_LINE_START = frozenset('，。！？、；：）》」』】％…—―～·・,.!?;:%)]}')
NO_LINE_END = frozenset('（《「『【￥([{')
PUNCTUATION = {'—': '―', '·': '・', '～': '〜', '«': '《', '»': '》', '\u00a0': ' '}


def tags_preserved(source, translation):
    return Counter(TAG.findall(source)) == Counter(TAG.findall(translation))


def _cp932(codepage):
    return str(codepage).lower().replace('-', '_') in ('932', 'cp932', 'shift_jis', 'sjis', 'ms932')


def _encodable(char):
    try:
        char.encode('cp932', errors='strict')
        return True
    except UnicodeEncodeError:
        return False


@lru_cache(maxsize=1)
def _kanji_table():
    return json.loads(Path(__file__).with_name('cp932_kanji_fallback.json').read_text(encoding='utf-8'))['mappings']


def adapt_for_codepage(text, codepage=932):
    if not _cp932(codepage):
        return text, ()
    result, remaining = [], []
    for char in text:
        replacement = char if _encodable(char) else PUNCTUATION.get(char, _kanji_table().get(char, char))
        result.append(replacement)
        if not _encodable(replacement) and char not in remaining:
            remaining.append(char)
    return ''.join(result), tuple(remaining)


def legal_line_break(left, right):
    """Shared punctuation rule; callers retain their own column/pixel limits."""
    return not (left and left[-1] in NO_LINE_END or right and right[0] in NO_LINE_START)


def display_columns(text):
    return sum(0 if unicodedata.combining(c) else 2 if unicodedata.east_asian_width(c) in 'WF' else 1
               for c in text)


def _atoms(text, preserve_tags):
    if not preserve_tags:
        return [(c, c) for c in text]
    result, start = [], 0
    for match in TAG.finditer(text):
        result.extend((c, c) for c in text[start:match.start()])
        result.append((match[0], ''))
        start = match.end()
    result.extend((c, c) for c in text[start:])
    return result


def wrap_legacy_lines(text, max_columns, *, preserve_tags=True):
    if max_columns <= 0:
        return text
    paragraphs = []
    for paragraph in text.split('\n'):
        atoms = _atoms(paragraph, preserve_tags)
        lines = []
        while atoms:
            width, fit = 0, 0
            for i, (_, visible) in enumerate(atoms):
                width += display_columns(visible)
                if width > max_columns:
                    break
                fit = i + 1
            if fit == len(atoms):
                lines.append(''.join(a for a, _ in atoms))
                break
            choices, words = [], []
            for cut in range(1, fit + 1):
                left = ''.join(v for _, v in atoms[:cut])
                right = ''.join(v for _, v in atoms[cut:])
                if left.strip() and legal_line_break(left.rstrip(), right.lstrip()):
                    choices.append(cut)
                    if not (left[-1:].isascii() and left[-1:].isalnum() and
                            right[:1].isascii() and right[:1].isalnum()):
                        words.append(cut)
            if not choices:
                raise ValueError('No legal line break fits the legacy surface')
            cut = (words or choices)[-1]
            lines.append(''.join(a for a, _ in atoms[:cut]).rstrip(' '))
            atoms = atoms[cut:]
            while atoms and atoms[0][0] == ' ':
                atoms.pop(0)
        paragraphs.append('\n'.join(lines))
    return '\n'.join(paragraphs)


def prepare_embedded_text(source, translation, *, codepage=932, kanji_fallback='auto',
                          max_line_columns=0, safe_tags=True):
    if not isinstance(translation, str) or not translation.strip() or '\x00' in translation:
        return ''
    if safe_tags and not tags_preserved(source, translation):
        return ''
    target_cp932 = _cp932(codepage)
    if kanji_fallback == 'cp932' or target_cp932 and kanji_fallback == 'auto':
        translation, remaining = adapt_for_codepage(translation, 932)
        if remaining:
            return ''
    elif target_cp932 and any(not _encodable(c) for c in translation):
        return ''
    # Control bytes are a contract, including any characters inside their tags.
    if safe_tags and not tags_preserved(source, translation):
        return ''
    try:
        return wrap_legacy_lines(translation, max_line_columns)
    except ValueError:
        return ''
