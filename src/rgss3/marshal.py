"""Passive Ruby Marshal 4.8 reader. Never resolves or executes Ruby classes."""
from dataclasses import dataclass, field
import struct


class MarshalError(ValueError):
    pass


class RubyString(bytes):
    def __new__(cls, data):
        obj = super().__new__(cls, data)
        obj.ivars = {}
        return obj

    def text(self):
        encoding = self.ivars.get('encoding')
        if isinstance(encoding, bytes):
            encoding = bytes(encoding).decode('ascii')
        if encoding is None:
            encoding = 'utf-8' if self.ivars.get('E', True) else 'ascii'
        encoding = {'windows-31j': 'cp932', 'ascii-8bit': 'utf-8'}.get(encoding.lower(), encoding)
        return self.decode(encoding, errors='replace')


@dataclass
class RubyObject:
    class_name: str
    fields: dict = field(default_factory=dict)
    data: object = None


def text(value):
    return value.text() if isinstance(value, RubyString) else str(value or '')


def plain(value):
    """Decode the primitive observer payload; game objects remain inert."""
    if isinstance(value, RubyString):
        return value.text()
    if isinstance(value, list):
        return [plain(v) for v in value]
    if isinstance(value, dict):
        return {plain(k): plain(v) for k, v in value.items()}
    return value


class Reader:
    def __init__(self, data, check=lambda: None):
        self.data = memoryview(data)
        self.pos = 0
        self.objects = []
        self.symbols = []
        self.check = check
        self.steps = 0

    def read(self, count):
        if count < 0 or self.pos + count > len(self.data):
            raise MarshalError('Truncated Ruby Marshal data')
        out = self.data[self.pos:self.pos + count].tobytes()
        self.pos += count
        return out

    def integer(self):
        n = struct.unpack('b', self.read(1))[0]
        if n == 0: return 0
        if n > 4: return n - 5
        if n < -4: return n + 5
        value = int.from_bytes(self.read(abs(n)), 'little')
        return value if n > 0 else value - (1 << (8 * -n))

    def count(self):
        count = self.integer()
        if count < 0 or count > len(self.data) - self.pos:
            raise MarshalError('Invalid Marshal collection length')
        return count

    def blob(self):
        return self.read(self.count())

    def remember(self, value):
        self.objects.append(value)
        return value

    def pairs(self, count):
        result = {}
        for _ in range(count):
            key = self.value()
            result[key] = self.value()
        return result

    def value(self):
        self.steps += 1
        if self.steps % 1024 == 0: self.check()
        tag = self.read(1)
        if tag == b'0': return None
        if tag == b'T': return True
        if tag == b'F': return False
        if tag == b'i': return self.integer()
        if tag == b':':
            name = self.blob().decode('utf-8', errors='replace')
            self.symbols.append(name)
            return name
        if tag in (b';', b'@'):
            table = self.symbols if tag == b';' else self.objects
            index = self.integer()
            if not 0 <= index < len(table): raise MarshalError('Invalid Marshal reference')
            return table[index]
        if tag == b'"': return self.remember(RubyString(self.blob()))
        if tag == b'[':
            result = self.remember([])
            for _ in range(self.count()): result.append(self.value())
            return result
        if tag in (b'{', b'}'):
            result = self.remember({})
            result.update(self.pairs(self.count()))
            if tag == b'}': self.value()  # Ruby hash default, irrelevant to RPG fields.
            return result
        if tag == b'I':
            result = self.value()
            ivars = self.pairs(self.count())
            if isinstance(result, RubyString): result.ivars.update(ivars)
            elif isinstance(result, RubyObject): result.fields.update(ivars)
            return result
        if tag == b'o':
            result = self.remember(RubyObject(self.value()))
            result.fields.update(self.pairs(self.count()))
            return result
        if tag in (b'u', b'U', b'd'):
            result = self.remember(RubyObject(self.value()))
            result.data = self.blob() if tag == b'u' else self.value()
            return result
        if tag == b'f':
            raw = self.blob().split(b'\0', 1)[0]
            return self.remember(float(raw))
        if tag == b'l':
            sign = self.read(1)
            result = int.from_bytes(self.read(2 * self.count()), 'little')
            return self.remember(-result if sign == b'-' else result)
        if tag in (b'c', b'm', b'M'):
            return self.remember(RubyObject(tag.decode(), data=self.blob()))
        if tag == b'/':
            result = self.remember(RubyObject('Regexp', data=self.blob()))
            result.fields['options'] = self.read(1)[0]
            return result
        if tag == b'S':
            result = self.remember(RubyObject(self.value()))
            result.fields.update(self.pairs(self.count()))
            return result
        raise MarshalError(f'Unsupported Ruby Marshal tag {tag!r}')

    def load(self):
        self.check()
        if self.read(2) != b'\x04\x08': raise MarshalError('Expected Ruby Marshal 4.8')
        try:
            value = self.value()
        except (IndexError, TypeError, RecursionError, UnicodeError) as exc:
            raise MarshalError(f'Invalid Ruby Marshal data: {exc}') from exc
        if self.pos != len(self.data): raise MarshalError('Trailing Ruby Marshal data')
        return value


def loads(data, check=lambda: None):
    return Reader(data, check).load()
