"""Static readers for Artemis AST 2 tables and CatSystem2 CatScene records.

AST is a data format written with Lua literals. This reader deliberately has no
Lua evaluator: function calls and expressions in a resource are rejected.
"""
from __future__ import annotations

from dataclasses import dataclass
import re
import struct
import zlib


def decode_script(data):
    try:
        return data.decode('utf-8-sig')
    except UnicodeDecodeError:
        return data.decode('cp932')


from renpylens_sdk.script_resources import values


_TOKEN = re.compile(
    r'\s+|--\[(=*)\[.*?\]\1\]|--[^\r\n]*|'
    r'(?P<string>"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\')|'
    r'(?P<long>\[(?P<eq>=*)\[.*?\](?P=eq)\])|'
    r'(?P<number>-?(?:0[xX][0-9a-fA-F]+|\d+(?:\.\d*)?(?:[eE][+-]?\d+)?))|'
    r'(?P<id>[^\W\d]\w*)|(?P<punct>[{}\[\]=,;])', re.S)


class LuaDataReader:
    def __init__(self, source):
        self.source = source
        self.offset = 0
        self.token = None
        self.advance()

    def advance(self):
        while self.offset < len(self.source):
            m = _TOKEN.match(self.source, self.offset)
            if not m:
                raise ValueError(f'Unsupported AST expression at character {self.offset}')
            self.offset = m.end()
            if m.lastgroup:
                self.token = (m.lastgroup, m.group())
                return
        self.token = ('eof', '')

    def take(self, value):
        if self.token[1] != value:
            raise ValueError(f'Expected {value!r}, found {self.token[1]!r}')
        self.advance()

    def literal(self):
        kind, token = self.token
        self.advance()
        if kind == 'string':
            escapes = {'a':'\a', 'b':'\b', 'f':'\f', 'n':'\n', 'r':'\r', 't':'\t', 'v':'\v'}
            return re.sub(r'\\(\d{1,3}|\r\n|.)', lambda m: (
                chr(int(m[1])) if m[1].isdigit() else escapes.get(m[1], m[1])), token[1:-1])
        if kind == 'long':
            eq = re.match(r'\[(=*)\[', token)[1]
            return token[len(eq)+2:-len(eq)-2].removeprefix('\r\n').removeprefix('\n')
        if kind == 'number':
            return float(token) if any(c in token.lower() for c in ('.', 'e')) and 'x' not in token.lower() else int(token, 0) if 'x' in token.lower() else int(token)
        if token in ('true', 'false', 'nil'):
            return {'true':True, 'false':False, 'nil':None}[token]
        if token != '{':
            raise ValueError(f'AST requires literal values, found {token!r}')
        result, index = {}, 1
        while self.token[1] != '}':
            if self.token[1] == '[':
                self.advance()
                key = self.literal()
                self.take(']')
                self.take('=')
                result[key] = self.literal()
            elif self.token[0] == 'id' and self.token[1] not in ('true', 'false', 'nil'):
                key = self.token[1]
                self.advance()
                self.take('=')
                result[key] = self.literal()
            else:
                result[index] = self.literal()
                index += 1
            if self.token[1] != '}':
                if self.token[1] not in (',', ';'):
                    raise ValueError('Missing AST table separator')
                self.advance()
        self.take('}')
        return result

    def assignments(self):
        result = {}
        while self.token[0] != 'eof':
            if self.token[0] != 'id':
                raise ValueError('Only AST data assignments are supported')
            name = self.token[1]
            self.advance()
            self.take('=')
            result[name] = self.literal()
            if self.token[1] == ';':
                self.advance()
        return result


def parse_ast(data):
    result = LuaDataReader(decode_script(data)).assignments()
    if result.get('astver') != 2 or not isinstance(result.get('ast'), dict):
        raise ValueError('Unsupported Artemis AST version (expected AST 2.0)')
    return result['ast']


def normalize_text(text, engine, names=None):
    text = text.replace('\r\n', '\n').replace('\r', '\n')
    if engine == 'catsystem2':
        # CatSystem brackets group words and ruby bases; the slash separates
        # the optional reading. English patches also use [word] groups.
        text = re.sub(r'\\r\[([^\]]*)\]', lambda m: m[1].split(',')[0], text)
        text = re.sub(r'\[([^\]/]*)(?:/[^\]]*)?\]', r'\1', text)
        text = re.sub(r'\\(?:[nNrR])', '\n', text)
        text = re.sub(r'\\+@', '', text)
        text = re.sub(r'\\(?:[cCfFsSwWpPvV]\[[^\]]*\]|[a-zA-Z@])', '', text)
        text = re.sub(r'\$str(\d+)', lambda m: '⟦RL_CST_STR_'+m[1]+'⟧', text)
    else:
        text = re.sub(r'\{/?(?:color|font|size|b|i|u)(?:=[^}]*)?\}', '', text)
    for key, value in (names or {}).items():
        text = text.replace('{'+key+'}', str(value))
        if engine == 'catsystem2':
            text = text.replace('⟦RL_CST_STR_'+str(key).removeprefix('str')+'⟧', str(value))
    return text.strip()


def artemis_text(parts, names=None):
    result = []
    for item in values(parts):
        if isinstance(item, str):
            result.append(item)
        elif isinstance(item, (dict, list)):
            tag = values(item)
            nm = tag[0] if tag else ''
            if nm in ('rt2', 'rt', 'br'):
                result.append('\n')
            elif nm == 'heroname':
                mode = item.get('mode', 'fn') if isinstance(item, dict) else 'fn'
                result.append('{'+mode+'}')
    return normalize_text(''.join(result), 'artemis', names)


@dataclass(frozen=True)
class CstRecord:
    index: int
    offset: int
    kind: int
    text: str
    block: int


@dataclass
class CatScene:
    records: list[CstRecord]
    inputs: list[tuple[int, int]]
    data: bytes


def parse_cst(data):
    if data[:8] != b'CatScene' or len(data) < 16:
        raise ValueError('Invalid CatScene header')
    packed, expected = struct.unpack_from('<II', data, 8)
    if packed > len(data)-16:
        raise ValueError('Truncated CatScene payload')
    raw = zlib.decompress(data[16:16+packed])
    if len(raw) != expected or len(raw) < 16:
        raise ValueError('Invalid CatScene decompressed size')
    length, count, offsets, strings = struct.unpack_from('<4I', raw)
    if length != len(raw)-16 or count*8 > offsets or offsets > strings or 16+strings > len(raw) or (strings-offsets)%4:
        raise ValueError('Invalid CatScene tables')
    inputs = [struct.unpack_from('<II', raw, 16+i*8) for i in range(count)]
    blocks = {}
    # Each input row is (number of lines, first line), relative to the offset table.
    for block, (size, first) in enumerate(inputs):
        for i in range(first, first+size):
            blocks[i] = block
    records = []
    for i in range((strings-offsets)//4):
        pos = 16+strings+struct.unpack_from('<I', raw, 16+offsets+i*4)[0]
        if pos+2 >= len(raw):
            raise ValueError('Invalid CatScene string offset')
        end = raw.find(b'\0', pos)
        if end < 0 or raw[pos] != 1:
            raise ValueError('Invalid CatScene record')
        records.append(CstRecord(i, pos, raw[pos+1], decode_script(raw[pos+2:end]), blocks.get(i, -1)))
    return CatScene(records, inputs, raw)
