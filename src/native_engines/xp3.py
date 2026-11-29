"""Read-only XP3 storage and the standard KiriKiri text encodings."""
from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
import re
import struct
import zlib


SIGNATURE = b"XP3\r\n \n\x1a\x8bg\x01"


def storage_name(name):
    return name.replace('\\', '/').lstrip('/').casefold()


def decode_text(data):
    if data.startswith(b'\xfe\xfe'):
        if len(data) < 5 or data[3:5] != b'\xff\xfe':
            raise ValueError('Invalid KiriKiri encoded text header')
        mode = data[2]
        if mode in (0, 1):
            if (len(data) - 5) % 2:
                raise ValueError('Truncated KiriKiri encoded text')
            words = []
            for (value,) in struct.iter_unpack('<H', data[5:]):
                if mode == 1:
                    value = ((value & 0xaaaa) >> 1) | ((value & 0x5555) << 1)
                elif value >= 0x20:
                    value ^= ((value & 0xfe) << 8) ^ 1
                words.append(value)
            data = b'\xff\xfe' + struct.pack('<' + 'H' * len(words), *words)
        elif mode == 2:
            if len(data) < 21:
                raise ValueError('Truncated KiriKiri compressed text header')
            packed, expected = struct.unpack_from('<QQ', data, 5)
            if packed != len(data) - 21:
                raise ValueError('Invalid KiriKiri compressed text length')
            raw = zlib.decompress(data[21:21 + packed])
            if len(raw) != expected:
                raise ValueError('Invalid KiriKiri compressed text size')
            data = b'\xff\xfe' + raw
        else:
            raise ValueError(f'Unsupported KiriKiri text encoding {mode}')
    if data.startswith((b'\xff\xfe', b'\xfe\xff')):
        return data.decode('utf-16')
    try:
        return data.decode('utf-8-sig')
    except UnicodeDecodeError:
        return data.decode('cp932')


@dataclass(frozen=True)
class Xp3Entry:
    archive: Path
    name: str
    segments: tuple
    size: int

    def read(self):
        parts = []
        with self.archive.open('rb') as stream:
            for flags, offset, expected, packed in self.segments:
                stream.seek(offset)
                raw = stream.read(packed)
                if len(raw) != packed:
                    raise ValueError(f'Truncated XP3 resource: {self.name}')
                part = zlib.decompress(raw) if flags & 1 else raw
                if len(part) != expected:
                    raise ValueError(f'Invalid XP3 segment size: {self.name}')
                parts.append(part)
        data = b''.join(parts)
        if len(data) != self.size:
            raise ValueError(f'Invalid XP3 resource size: {self.name}')
        return data


def chunks(data):
    offset = 0
    while offset < len(data):
        if offset + 12 > len(data):
            raise ValueError('Truncated XP3 index chunk')
        tag = data[offset:offset + 4]
        size = struct.unpack_from('<Q', data, offset + 4)[0]
        end = offset + 12 + size
        if end > len(data):
            raise ValueError('Invalid XP3 index chunk size')
        yield tag, data[offset + 12:end]
        offset = end


def archive_entries(path, check=lambda: None):
    path = Path(path)
    length = path.stat().st_size
    with path.open('rb') as stream:
        if stream.read(11) != SIGNATURE:
            raise ValueError(f'Unsupported XP3 archive: {path.name}')
        def integer():
            raw = stream.read(8)
            if len(raw) != 8:
                raise ValueError(f'Truncated XP3 index: {path.name}')
            return struct.unpack('<Q', raw)[0]
        offset = integer()
        visited = set()
        while True:
            check()
            if offset in visited or offset + 9 > length:
                raise ValueError(f'Invalid XP3 index chain: {path.name}')
            visited.add(offset)
            stream.seek(offset)
            flags = stream.read(1)[0]
            if flags & ~129:
                raise ValueError(f'Unsupported XP3 index flags: {path.name}')
            packed = integer()
            expected = integer() if flags & 1 else packed
            if packed > length - stream.tell():
                raise ValueError(f'Truncated XP3 index: {path.name}')
            data = stream.read(packed)
            if flags & 1:
                data = zlib.decompress(data)
            if len(data) != expected:
                raise ValueError(f'Invalid XP3 index size: {path.name}')
            next_offset = integer() if flags & 128 else None
            for tag, chunk in chunks(data):
                check()
                if tag != b'File':
                    continue
                fields = dict(chunks(chunk))
                if b'info' not in fields or b'segm' not in fields or len(fields[b'info']) < 22:
                    raise ValueError(f'Incomplete XP3 file record: {path.name}')
                _, size, _, count = struct.unpack_from('<IQQH', fields[b'info'])
                if len(fields[b'info']) != 22 + count * 2 or len(fields[b'segm']) % 28:
                    raise ValueError(f'Invalid XP3 file record: {path.name}')
                name = fields[b'info'][22:22 + count * 2].decode('utf-16le')
                segments = tuple(struct.iter_unpack('<IQQQ', fields[b'segm']))
                if any(off + packed > length for _, off, _, packed in segments):
                    raise ValueError(f'Invalid XP3 resource offset: {name}')
                yield Xp3Entry(path, name, segments, size)
            if next_offset is None:
                break
            offset = next_offset


class KiriKiriStorage:
    def __init__(self, executable, check=lambda: None):
        self.root = Path(executable).parent
        self.entries = {}
        self.check = check
        archives = {p.name.casefold(): p for p in self.root.glob('*.xp3')}
        self.archives = archives
        # data.xp3 contains KAG's bootstrap and Initialize.tjs registration list.
        if 'data.xp3' in archives:
            self._add(archives['data.xp3'])
        local_init = self.root / 'Initialize.tjs'
        if local_init.is_file():
            self.entries['initialize.tjs'] = local_init
        init = self.get('Initialize.tjs')
        # Interpret registrations, not every archive present beside the game.
        # In particular standard KAG starts its patch loop at 2, not 1, and
        # stops at the first gap. Unregistered backup patches must stay unused.
        init = re.sub(r'/\*.*?\*/|//[^\r\n]*', '', init, flags=re.S)
        registrations = []
        for m in re.finditer(r'\buseArchiveIfExists\(\s*["\']([^"\']+\.xp3)["\']\s*\)|'
                             r'\bStorages\.addAutoPath\(\s*(?:System\.exePath\s*\+\s*)?["\']([^"\']+)["\']\s*\)', init):
            registrations.append((m.start(), m[1] or m[2]))
        for m in re.finditer(r'for\s*\(\s*var\s+(\w+)\s*=\s*(\d+)\s*;', init):
            body = init[m.end():init.find('delete useArchiveIfExists', m.end()) if 'delete useArchiveIfExists' in init[m.end():] else len(init)]
            if re.search(r'["\']patch["\']\s*\+\s*' + re.escape(m[1]) + r'\s*\+\s*["\']\.xp3', body):
                number = int(m[2])
                while f'patch{number}.xp3' in archives:
                    registrations.append((m.start(), f'patch{number}.xp3'))
                    number += 1
        if not init:
            registrations = list(enumerate(sorted(archives)))
            registrations += [(len(archives), n + '/') for n in ('scenario', 'src', 'system')]
        for _, name in sorted(registrations, key=lambda item: item[0]):
            key = name.rstrip('>').casefold()
            if key in archives:
                self._add(archives[key])
            elif name.endswith('/'):
                self._add_folder(self.root / name)
        # Explicit local filenames are also valid storage names.
        self._add_folder(self.root, recursive=False)

    def _add_folder(self, folder, recursive=True):
        if folder.resolve() != self.root.resolve() and self.root.resolve() not in folder.resolve().parents:
            raise ValueError('KAG storage path leaves the game directory')
        if folder.is_dir():
            candidates = folder.rglob('*') if recursive else folder.iterdir()
            for path in candidates:
                self.check()
                if path.is_file() and path.suffix.casefold() in {'.ks', '.tjs'}:
                    self.entries[storage_name(str(path.relative_to(folder)))] = path

    def _add(self, archive):
        for entry in archive_entries(archive, self.check):
            if Path(entry.name).suffix.casefold() in {'.ks', '.tjs'}:
                # KAG auto paths resolve bare storage names across subfolders.
                self.entries[storage_name(entry.name).rsplit('/', 1)[-1]] = entry

    def get(self, name):
        key = storage_name(name)
        entry = self.entries.get(key)
        if entry is None:
            matches = [v for k, v in self.entries.items() if k.rsplit('/', 1)[-1] == key]
            if len(matches) == 1:
                entry = matches[0]
        if entry is None:
            return ''
        return decode_text(entry.read_bytes() if isinstance(entry, Path) else entry.read())

    def scripts(self):
        for name in sorted(self.entries):
            self.check()
            if name.endswith('.ks'):
                try:
                    yield name, self.get(name)
                except (ValueError, UnicodeError, struct.error, zlib.error) as exc:
                    raise ValueError(f'Cannot read KAG script {name}: {exc}') from exc
