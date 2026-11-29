"""AIN data reader. No VM, native libraries or game code are executed.

Versioned wire layouts: https://github.com/nunuhara/libsys4 (src/ain.c).
"""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
import random
import struct
import zlib


# Operand counts of the AIN instruction set (v11+ layout). These are wire
# format facts; unspecified opcodes below 0x111 have no immediate operands.
OPERANDS = {
    0x00:1, 0x2c:1, 0x2d:1, 0x2e:1, 0x30:1, 0x40:1, 0x41:1, 0x4f:1,
    0x59:1, 0x5a:3, 0x5c:1, 0x5d:1, 0x5e:1, 0x5f:1, 0x60:1, 0x61:1,
    0x62:1, 0x63:1, 0x67:1, 0x76:2, 0x7e:1, 0x81:2, 0x82:1, 0x8a:1,
    0x8b:1, 0x8c:2, 0x94:1, 0x96:1, 0x98:1, 0xb2:2, 0xb3:1, 0xb4:1,
    0xb5:2, 0xb6:1, 0xb7:2, 0xb8:3, 0xb9:3, 0xba:2, 0xbb:1, 0xbc:2,
    0xbd:2, 0xbe:2, 0xbf:2, 0xc0:3, 0xc1:3, 0xc2:2, 0xc3:2, 0xc4:2,
    0xc5:3, 0xc6:3, 0xc7:2, 0xc8:2, 0xc9:3, 0xca:3, 0xcb:1, 0xcc:3,
    0xcd:3, 0xce:2, 0xcf:3, 0xd0:2, 0xd1:2, 0xd2:2, 0xd3:2, 0xd7:2,
    0xd8:2, 0xd9:2, 0xda:2, 0xdb:2, 0xdc:1, 0xdd:1, 0xde:3, 0xdf:1,
    0xe0:1, 0xe1:2, 0xe2:2, 0xe4:1, 0xe5:1, 0xe6:2, 0xe7:1, 0xe8:2,
    0xe9:2, 0xea:1, 0xeb:1, 0xec:1, 0xed:1, 0xee:2, 0xef:2, 0xf0:3,
    0xf4:2, 0xff:1, 0x101:1, 0x105:1, 0x106:1, 0x10a:1, 0x10b:2,
    0x10c:1, 0x10d:1, 0x10e:1, 0x110:1,
}


def normalize(text):
    text = text.replace('\r\n', '\n').replace('\r', '\n')
    # System4's ${...} blocks are rendering instructions, not dialogue.
    text = re.sub(r'\$\{[^}]*\}', '', text)
    # Message layout adds indentation after line breaks, while AIN fragments
    # are indexed without it. Keep word spacing and blank lines intact.
    return '\n'.join(line.strip() for line in text.split('\n')).strip()


def text_codec(blobs):
    nonascii = [b for b in blobs if any(c >= 128 for c in b)]
    if not nonascii:
        return 'cp932'
    scores = {}
    for codec in ('utf-8', 'cp932', 'gbk'):
        errors, halfwidth, characters = 0, 0, 0
        for value in nonascii:
            try:
                decoded = value.decode(codec)
                characters += len(decoded)
                halfwidth += sum('\uff61' <= c <= '\uff9f' for c in decoded)
            except UnicodeDecodeError:
                errors += 1
        # GBK bytes can also be legal CP932 but turn mostly into halfwidth
        # kana. Break strict-decoding ties using this corpus-level signal.
        scores[codec] = (errors, halfwidth / max(1, characters))
    if scores['utf-8'][0] == 0:
        return 'utf-8'
    return min(scores, key=scores.get)


def decrypt(data, check=lambda: None):
    # AIN uses the original MT19937 initialization, not Python's seed hashing.
    state = [0x5d3e3]
    for _ in range(623):
        state.append((69069 * state[-1]) & 0xffffffff)
    generator = random.Random()
    generator.setstate((3, tuple(state + [624]), None))
    result = bytearray(data)
    for start in range(0, len(result), 65536):
        check()
        for i in range(start, min(start + 65536, len(result))):
            result[i] ^= generator.getrandbits(32) & 255
    return bytes(result)


class Reader:
    def __init__(self, data, check=lambda: None, version=14):
        self.data, self.pos, self.check, self.version = data, 0, check, version

    def take(self, count):
        if count < 0 or self.pos + count > len(self.data):
            raise ValueError(f'Truncated AIN data at {self.pos}')
        result = self.data[self.pos:self.pos + count]
        self.pos += count
        return result

    def integer(self):
        return struct.unpack('<i', self.take(4))[0]

    def count(self):
        self.check()
        n = self.integer()
        if n < 0 or n > len(self.data) - self.pos:
            raise ValueError(f'Invalid AIN count at {self.pos - 4}')
        return n

    def string(self):
        end = self.data.find(b'\0', self.pos)
        if end < 0:
            raise ValueError('Unterminated AIN string')
        result = self.take(end - self.pos + 1)
        return result[:-1]

    def type(self, depth=0):
        if depth > 32:
            raise ValueError('Invalid recursive AIN type')
        kind, _, nested = struct.unpack('<iii', self.take(12))
        if self.version >= 11 and nested not in (0, 1):
            raise ValueError('Invalid AIN recursive type rank')
        if self.version >= 11 and nested:
            self.type(depth + 1)
        return kind

    def return_type(self):
        if self.version >= 11:
            return self.type()
        kind = self.integer()
        self.integer()
        return kind

    def variable(self, global_=False):
        name = self.string()
        if self.version >= 12:
            self.string()  # secondary debug name
        kind = self.type()
        if global_:
            if self.version >= 5:
                self.integer()  # group index
        elif self.version >= 8 and self.integer():
            if kind == 12:  # string initializer
                self.string()
            elif kind not in (13, 63, 79, 80):
                self.integer()
        return name, kind


@dataclass
class Function:
    address: int
    name: str | bytes
    arguments: list
    variables: list


class AinFile:
    def __init__(self, path, check=lambda: None):
        packed = Path(path).read_bytes() if not isinstance(path, bytes) else path
        if packed[:4] == b'AI2\0':
            if len(packed) < 16:
                raise ValueError('Truncated AI2 container')
            expected, length = struct.unpack_from('<II', packed, 8)
            if length != len(packed) - 16:
                raise ValueError('Truncated AI2 container')
            try:
                data = zlib.decompress(packed[16:])
            except zlib.error as exc:
                raise ValueError('Invalid AI2 compressed data') from exc
            if len(data) != expected:
                raise ValueError('Invalid AI2 decompressed size')
        elif packed[:4] == b'VERS':
            data = packed
        else:
            if decrypt(packed[:8])[:4] != b'VERS':
                raise ValueError('Unrecognized AIN container')
            data = decrypt(packed, check)
        if len(data) < 8 or data[:4] != b'VERS':
            raise ValueError('Missing AIN version header')
        self.check = check
        self.version = struct.unpack_from('<i', data, 4)[0]
        if not 4 <= self.version <= 14:
            raise ValueError(f'Unsupported AIN version {self.version}')
        # v14.0 and v14.1 differ in structure vtables. Select by a complete,
        # structurally valid parse, without game-name-specific exceptions.
        errors = []
        for minor in ((1, 0) if self.version == 14 else (0,)):
            try:
                self._parse(data, minor)
                self.minor_version = minor
                break
            except (ValueError, struct.error) as exc:
                errors.append(exc)
        else:
            raise ValueError(f'Cannot parse AIN v{self.version}: {errors[0]}') from errors[0]
        self.codec = text_codec(self.message_bytes)
        for function in self.functions:
            function.name = function.name.decode(self.codec, errors='replace')
        self.messages = [b.decode(self.codec) for b in self.message_bytes]
        self.strings = [b.decode(self.codec, errors='replace') for b in self.string_bytes]

    def _parse(self, data, minor):
        r = Reader(data, self.check, self.version)
        self.functions, self.message_bytes, self.string_bytes, self.libraries = [], [], [], []
        self.code = b''
        sections = set()
        while r.pos < len(data):
            r.check()
            tag = r.take(4)
            sections.add(tag)
            if tag in {b'VERS', b'KEYC', b'MAIN', b'MSGF', b'GVER', b'OJMP'}:
                r.integer()
            elif tag == b'CODE':
                self.code = r.take(r.count())
            elif tag == b'FUNC':
                for _ in range(r.count()):
                    r.check()
                    addr = r.integer()
                    # Some localized AIN writers pad identifiers with 0xff.
                    # It cannot start a valid Shift-JIS/GBK identifier.
                    while r.data[r.pos:r.pos + 1] == b'\xff':
                        r.take(1)
                    name = r.string()
                    if 1 < self.version < 7:
                        r.integer()  # label flag
                    r.return_type()
                    nargs, nvars = r.count(), r.count()
                    if nargs > nvars:
                        raise ValueError('AIN function has more arguments than variables')
                    if self.version >= 11:
                        r.integer()  # lambda flag
                    r.integer()  # CRC
                    variables = [r.variable() for _ in range(nvars)]
                    self.functions.append(Function(addr, name, variables[:nargs], variables))
            elif tag == b'GLOB':
                for _ in range(r.count()):
                    r.variable(global_=True)
            elif tag == b'GSET':
                for _ in range(r.count()):
                    r.integer()
                    if r.integer() == 12:
                        r.string()
                    else:
                        r.integer()
            elif tag == b'STRT':
                for _ in range(r.count()):
                    r.check(); r.string()
                    if self.version >= 11:
                        r.take(r.count() * 8)  # implemented interfaces
                    r.integer(); r.integer()  # constructor, destructor
                    for _ in range(r.count()):
                        r.variable()
                    if self.version == 14 and minor:
                        r.take(r.count() * 4)
            elif tag in {b'MSG0', b'STR0', b'FNAM', b'OBJG', b'ENUM'}:
                strings = [r.string() for _ in range(r.count())]
                if tag == b'MSG0':
                    self.message_bytes = strings
                elif tag == b'STR0':
                    self.string_bytes = strings
            elif tag == b'MSG1':
                count = r.count(); r.integer()
                for _ in range(count):
                    r.check()
                    raw = r.take(r.count())
                    self.message_bytes.append(bytes((c - i - 0x60) & 255 for i, c in enumerate(raw)))
            elif tag == b'HLL0':
                for _ in range(r.count()):
                    name = r.string().decode('ascii', errors='replace')
                    functions = []
                    for _ in range(r.count()):
                        fname = r.string().decode('ascii', errors='replace')
                        r.type() if self.version >= 14 else r.integer()
                        args = []
                        for _ in range(r.count()):
                            args.append((r.string(), r.type() if self.version >= 14 else r.integer()))
                        functions.append((fname, args))
                    self.libraries.append((name, functions))
            elif tag == b'SWI0':
                for _ in range(r.count()):
                    r.integer(); r.integer()
                    r.take(r.count() * 8)
            elif tag == b'SLBL':
                for _ in range(r.count()):
                    r.string(); r.integer()
            elif tag in {b'FNCT', b'DELG'}:
                size = r.integer()
                end = r.pos - 4 + size
                if size < 8 or end > len(data):
                    raise ValueError(f'Invalid AIN {tag!r} section size')
                for _ in range(r.count()):
                    r.string(); r.return_type(); r.integer()
                    for _ in range(r.count()):
                        r.variable()
                if r.pos != end:
                    raise ValueError(f'Invalid AIN {tag!r} section size')
            else:
                raise ValueError(f'Unknown AIN section {tag!r} at {r.pos - 4}')
        if not {b'CODE', b'FUNC'} <= sections or not ({b'MSG0', b'MSG1'} & sections):
            raise ValueError('AIN is missing code, functions or messages')

    def instructions(self):
        offset = 0
        while offset < len(self.code):
            if offset % 4096 < 8:
                self.check()
            if offset + 2 > len(self.code):
                raise ValueError('Truncated AIN instruction')
            opcode = struct.unpack_from('<H', self.code, offset)[0] & 0x3fff
            if opcode > 0x110:
                raise ValueError(f'Unsupported AIN instruction {opcode:#x} at {offset:#x}')
            n = OPERANDS.get(opcode, 0)
            if self.version < 11:
                n = {0x5a:2, 0x76:0, 0x94:0, 0x96:0, 0x101:0}.get(opcode, n)
            if offset + 2 + n * 4 > len(self.code):
                raise ValueError('Truncated AIN instruction operands')
            args = struct.unpack_from('<' + 'i' * n, self.code, offset + 2)
            yield offset, opcode, args
            offset += 2 + n * 4
        if offset != len(self.code):
            raise ValueError('Truncated AIN instruction')
