"""KAG tokenization, macro text semantics and static dialogue indexing."""
from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
import re
from pathlib import Path

from .xp3 import KiriKiriStorage, storage_name
from .expressions import expression, UnknownExpression


def normalize(text):
    return text.replace('\r\n', '\n').replace('\r', '\n').replace('\t', '').strip()


@dataclass
class Tag:
    name: str
    attrs: dict = field(default_factory=dict)
    line: int = 0
    text: str = ''


ATTR = re.compile(r'''([^\s=]+)\s*=\s*("(?:`.|\\.|[^"\\`])*"|'(?:`.|\\.|[^'\\`])*'|[^\s]+)''')


def tag(value, line):
    parts = value.strip().split(None, 1)
    attrs = {}
    for key, val in ATTR.findall(parts[1] if len(parts) > 1 else ''):
        attrs[key.casefold()] = re.sub(r'`(.)', r'\1', val[1:-1]) if val[:1] in ('"', "'") else val
    return Tag(parts[0].casefold() if parts else '', attrs, line)


def tokens(source, *, route_boundaries=False):
    source = source.replace('\r\n', '\n').replace('\r', '\n')
    pos, line = 0, 0
    while pos < len(source):
        if pos == 0 or source[pos - 1] == '\n':
            end = source.find('\n', pos)
            end = len(source) if end < 0 else end
            raw = source[pos:end].lstrip()
            if not raw or raw.startswith((';', '*')):
                if route_boundaries and raw.startswith('*'):
                    yield Tag('label', line=line, text=raw)
                pos = end + 1; line += 1
                continue
            if raw.startswith('@'):
                token = tag(raw[1:], line)
                pos = end + 1; line += 1
                if token.name != 'iscript':
                    if route_boundaries and token.name not in {'ch', 'r', 'p', 'l', 'wait'}:
                        yield Tag('line_command', line=token.line)
                    else:
                        yield token
                else:
                    if route_boundaries:
                        yield token
                    m = re.search(r'(?im)^\s*@endscript\b|\[endscript\]', source[pos:])
                    if not m:
                        raise ValueError('Unterminated KAG iscript block')
                    skip = source[pos:pos + m.end()]
                    pos += m.end(); line += skip.count('\n')
                continue
        if source[pos] == '\n':
            line += 1; pos += 1
            continue
        if source.startswith('[[', pos):
            yield Tag('text', line=line, text='['); pos += 2
            continue
        if source[pos] != '[':
            m = re.search(r'[\[\n]', source[pos:])
            end = pos + m.start() if m else len(source)
            yield Tag('text', line=line, text=source[pos:end])
            pos = end
            continue
        start, start_line, quote = pos + 1, line, ''
        pos += 1
        while pos < len(source):
            c = source[pos]
            if c in ('\\', '`') and quote:
                pos += 2
                continue
            if c == quote:
                quote = ''
            elif not quote and c in ('"', "'"):
                quote = c
            elif c == ']' and not quote:
                break
            if c == '\n':
                line += 1
            pos += 1
        if pos >= len(source):
            raise ValueError(f'Unterminated KAG tag at line {start_line + 1}')
        token = tag(source[start:pos], start_line)
        pos += 1
        if token.name == 'iscript':
            if route_boundaries:
                yield token
            m = re.search(r'\[endscript\]', source[pos:], re.I)
            if not m:
                raise ValueError('Unterminated KAG iscript block')
            skip = source[pos:pos + m.end()]
            pos += m.end(); line += skip.count('\n')
        else:
            yield token


def argument(value, params):
    if value.startswith('%'):
        key, _, default = value[1:].partition('|')
        return params.get(key, default)
    if value.startswith('&'):
        m = re.fullmatch(r'&?mp\.([\w]+)', value)
        return params.get(m[1], '') if m else ''
    return value


def condition(value, params):
    value = re.sub(r'\|\||&&|===|!==|\bvoid\b',
                   lambda m: {'||': ' or ', '&&': ' and ', '===': '==', '!==': '!=', 'void': 'nil'}[m[0]], value)
    try:
        return bool(expression(value, {'mp.' + k: v for k, v in params.items()}, lua=False))
    except UnknownExpression:
        return None


def active_tokens(stream, params, boundaries=False):
    """Prune proven parameter conditions; retain unknown branches for full scans."""
    stack = []
    active = True
    for token in stream:
        if token.name in {'if', 'ignore'}:
            if boundaries and active:
                yield token
            value = condition(token.attrs.get('exp', ''), params)
            if token.name == 'ignore' and value is not None:
                value = not value
            stack.append([active, value is True, value is None])
            active = active and value is not False
        elif token.name in {'elsif', 'else'} and stack:
            parent, taken, unknown = stack[-1]
            if boundaries and parent:
                yield token
            value = condition(token.attrs.get('exp', ''), params) if token.name == 'elsif' else True
            active = parent and (unknown or not taken) and value is not False
            stack[-1][1] = taken or value is True
            stack[-1][2] = unknown or value is None
        elif token.name in {'endif', 'endignore'} and stack:
            active = stack.pop()[0]
            if boundaries and active:
                yield token
        elif active:
            yield token


class KagIndex:
    def __init__(self, executable, check=lambda: None, progress=lambda *args: None, *, kiri_z=False):
        self.check = check
        self.kiri_z = kiri_z
        player = Path(executable)
        data = player.parent / 'data'
        start_from_data = (kiri_z and (data / 'startup.tjs').is_file() and
                           not any((player.parent / name).is_file() for name in ('data.xp3', 'data.exe')))
        self.storage = KiriKiriStorage(data / player.name if start_from_data else player, check)
        self.scripts = dict(self.storage.scripts())
        self.macros = {}
        self.script_tokens = {}
        for name, source in self.scripts.items():
            check()
            body, macro, macro_name = [], None, ''
            for token in tokens(source):
                if token.name == 'macro':
                    macro, macro_name = [], token.attrs.get('name', '').casefold()
                elif token.name == 'endmacro':
                    if macro is None:
                        raise ValueError(f'Unmatched KAG endmacro in {name}')
                    self.macros[macro_name] = macro
                    macro = None
                elif macro is not None:
                    macro.append(token)
                else:
                    body.append(token)
            if macro is not None:
                raise ValueError(f'Unterminated KAG macro in {name}')
            self.script_tokens[name] = body
        self.speaker_macros = {}
        self.boundary_macros = set()
        self.speaker_layers, self.dialogue_layers = set(), set()
        for name in self.macros:
            self._semantics(name, set())
        self._speaker_cache = {}
        self._text_macros = {}
        self._speaker_params = {name: sorted(set(re.findall(r'\bmp\.(\w+)', ' '.join(
            t.attrs.get('exp', '') for t in self.macros[name][:max(
                i for i,t in enumerate(self.macros[name]) if t.name in {'ch', 'emb'}) + 1]
            if t.name in {'if', 'elsif', 'ignore'})))) for name in self.speaker_macros}
        self.rows = []
        self.by_text = defaultdict(list)
        self._linear_routes = {}
        for number, (name, stream) in enumerate(self.script_tokens.items()):
            progress(number, len(self.script_tokens), name)
            self._scan_script(name, stream)
        for row in self.rows:
            self.by_text[row['source']].append(row)

    def _semantics(self, name, visited):
        if name in visited:
            return
        visited = visited | {name}
        body = self.macros[name]
        layer, name_layers, other_layers = '', set(), set()
        for token in body:
            if token.name in self.macros and token.name not in visited:
                self._semantics(token.name, visited)
            # Detect a name parameter actually rendered into a message/name
            # layer. Do not infer a role from the macro's spelling.
            expr = token.attrs.get('text', '') if token.name == 'ch' else token.attrs.get('exp', '') if token.name == 'emb' else ''
            if token.name == 'current':
                layer = token.attrs.get('layer', '')
                if layer and not layer.startswith(('%', '&')):
                    other_layers.add(layer)
            m = re.fullmatch(r'&?mp\.([\w]+)|%([\w]+)(?:\|.*)?', expr)
            if m and layer and token.name == 'ch':
                name_layers.add(layer)
                self.speaker_macros[name] = m[1] or m[2]
            if token.name in {'p', 'l', 's'} or token.name in self.boundary_macros:
                self.boundary_macros.add(name)
        if name in self.speaker_macros:
            if other_layers - name_layers:
                self.speaker_layers.update(name_layers)
                self.dialogue_layers.update(other_layers - name_layers)
            else:
                del self.speaker_macros[name]

    def _expanded(self, stream, params=None, visiting=()):
        params = params or {}
        for token in active_tokens(stream, params, boundaries=True):
            self.check()
            attrs = {k: argument(v, params) if v.startswith(('%', '&mp.')) else v
                     for k, v in token.attrs.items()}
            if token.name in self.speaker_macros:
                key = self.speaker_macros[token.name]
                value = attrs.get(key, '')
                # Only name arguments that can reach a rendering tag are names.
                cache_key = (token.name, tuple(attrs.get(k, '') for k in self._speaker_params[token.name]))
                if cache_key not in self._speaker_cache:
                    self._speaker_cache[cache_key] = any(t.name in {'ch', 'emb'} and re.fullmatch(
                        r'&?mp\.' + re.escape(key) + r'|%' + re.escape(key) + r'(?:\|.*)?',
                        t.attrs.get('text' if t.name == 'ch' else 'exp', ''))
                        for t in active_tokens(self.macros[token.name], attrs))
                displayed = self._speaker_cache[cache_key]
                yield Tag('speaker', {'name': value if displayed else ''}, token.line)
            elif token.name in self.macros:
                if not self._has_text(token.name):
                    if token.name in self.boundary_macros:
                        yield Tag('p', line=token.line)
                    elif any(t.name == 'r' for t in self.macros[token.name]):
                        yield Tag('r', line=token.line)
                    continue
                if token.name in visiting:
                    raise ValueError(f'Recursive KAG text macro: {token.name}')
                for expanded in self._expanded(self.macros[token.name], attrs, visiting + (token.name,)):
                    yield Tag(expanded.name, expanded.attrs, token.line, expanded.text)
            elif token.name == 'emb' or (token.name == 'ch' and attrs.get('text', '').startswith('&')):
                expr = attrs.get('exp', '') if token.name == 'emb' else attrs['text'][1:]
                try:
                    value = expression(expr, {'mp.' + k: v for k,v in params.items()}, lua=False)
                except UnknownExpression:
                    value = '⟦RL_KAG_' + expr + '⟧' if expr else ''
                yield Tag('ch', {'text': str(value)}, token.line)
            else:
                yield Tag(token.name, attrs, token.line, token.text)

    def _has_text(self, name, visiting=()):
        if name in visiting:
            return False
        if name not in self._text_macros:
            self._text_macros[name] = any(
                (t.name == 'text' and bool(t.text.strip())) or t.name in {'ch', 'emb', 'link'} or
                (t.name in {'button', 'glink'} and bool(t.attrs.get('text') or t.attrs.get('caption'))) or
                (t.name in self.macros and self._has_text(t.name, visiting + (name,)))
                for t in self.macros[name])
        return self._text_macros[name]

    def _scan_script(self, filename, stream):
        chunks, who, layer = [], '', ''
        chunk_layers = set()
        start = 0
        kind = 'dialogue'

        def flush():
            nonlocal chunks
            source = normalize(''.join(chunks))
            if source:
                if kind == 'dialogue':
                    self.dialogue_layers.update(value for value in chunk_layers
                                                if value and not value.startswith(('%', '&')))
                speaker = who if kind == 'dialogue' else ''
                row = dict(source=source, entry_type=kind, speaker=speaker,
                           character_id='kirikiri2:' + speaker if speaker else '',
                           file=filename, line=start)
                self.rows.append(row)
            chunks = []
            chunk_layers.clear()

        for token in self._expanded(stream):
            self.check()
            name, attrs = token.name, token.attrs
            if name == 'speaker':
                flush()
                who = attrs['name']
            elif name == 'current':
                layer = attrs.get('layer', layer)
                if layer in self.speaker_layers:
                    flush(); who = ''
            elif name in {'p', 'l', 's', 'cm', 'ct', 'er', 'jump', 'call', 'return'}:
                flush()
            elif name in {'if', 'elsif', 'else', 'endif', 'ignore', 'endignore'}:
                # Full scans include both branches, without executing TJS.
                flush()
            elif name == 'text' and token.text.strip():
                if layer in self.speaker_layers:
                    who += token.text
                    continue
                if not chunks:
                    start = token.line
                chunks.append(token.text)
                chunk_layers.add(layer)
            elif name == 'r':
                chunks.append('\n')
            elif name == 'ch':
                value = argument(attrs.get('text', ''), {})
                if value:
                    if layer in self.speaker_layers:
                        who += value
                        continue
                    if not chunks:
                        start = token.line
                    chunks.append(value)
                    chunk_layers.add(layer)
            elif name == 'link':
                flush(); kind = 'choice'; who = ''; start = token.line
            elif name == 'endlink':
                flush(); kind = 'dialogue'
            elif name in {'button', 'glink'}:
                flush()
                value = attrs.get('text', attrs.get('caption', ''))
                if value:
                    old = kind; kind = 'choice'; start = token.line
                    chunks.append(value); flush(); kind = old
        flush()

    def scan(self):
        from core.dialogue_identity import script_entry
        for index, row in enumerate(self.rows):
            self.check()
            yield script_entry(row, 'kirikiri2', {'file':row['file'], 'line':row['line'], 'ordinal':index})

    def runtime_config(self):
        config = dict(speaker_layers=sorted(self.speaker_layers), dialogue_layers=sorted(self.dialogue_layers))
        if self.kiri_z:
            config['kiri_z'] = True
        return config

    def _linear_route(self, storage):
        pages = []
        chunks = []
        unknown = False
        collecting_macro = False
        boundaries = defaultdict(int)
        for token in tokens(self.scripts[storage], route_boundaries=True):
            name = token.name
            if name == 'macro':
                collecting_macro = True
                pages.append(None)
                unknown = unknown or bool(chunks)
                chunks.clear()
            elif name == 'endmacro':
                collecting_macro = False
            elif collecting_macro:
                continue
            elif name in {'p', 'l'}:
                boundaries[token.line] += 1
                source = normalize(''.join(chunks))
                pages.append((token.line, source) if source and not unknown and not token.attrs
                             and name not in self.macros else None)
                chunks.clear()
                unknown = False
            elif name == 'text':
                chunks.append(token.text)
            elif name == 'r' and not token.attrs and name not in self.macros:
                chunks.append('\n')
            elif name == 'ch' and token.attrs.keys() == {'text'} and name not in self.macros and not token.attrs['text'].startswith(('%', '&')):
                chunks.append(token.attrs['text'])
            elif name == 'label' and '|' not in token.text and not chunks:
                # Bare labels update the read position. Captioned saving
                # labels can evaluate expressions and mark history boundaries.
                continue
            elif (name == 'wait' and name not in self.macros and token.attrs.keys() <= {'time', 'canskip'}
                  and re.fullmatch(r'[0-9]+', token.attrs.get('time', ''))
                  and token.attrs.get('canskip', 'true') in {'true', 'false', '0', '1'}):
                continue
            else:
                # Each run begins at a fresh, observed page. Layout changes
                # before it are allowed as anchors, and end the preceding run.
                pages.append(None)
                prefix = name in {'label', 'current', 'position', 'layopt', 'cm', 'ct', 'er'}
                unknown = unknown or bool(chunks) or not prefix or name in self.macros or 'cond' in token.attrs
                chunks.clear()
        return tuple(page if page and boundaries[page[0]] == 1 else None for page in pages)

    def prefetch(self, location, source, speaker, count):
        storage = location.get('storage', '')
        key = storage_name(storage)
        if not count or key not in self.scripts:
            return []
        if key not in self._linear_routes:
            self._linear_routes[key] = self._linear_route(key)
        pages = self._linear_routes[key]
        anchor = (location.get('position'), source)
        try:
            index = pages.index(anchor)
        except ValueError:
            return []
        rows = []
        for page in pages[index+1:index+1+count]:
            if page is None:
                break
            position, text = page
            rows.append(dict(source=text, display_text=text, who=speaker,
                character_id='kirikiri2:' + speaker if speaker else '',
                location={'storage':storage, 'position':position}))
        return rows
