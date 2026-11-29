"""Read loose VX Ace data and standard RGSSAD version 3 archives."""
from pathlib import Path
import struct


class Resources:
    def __init__(self, executable, check=lambda: None):
        self.root = Path(executable).parent
        self.check = check
        self.entries = {}
        for path in sorted(self.root.glob('*.rgss3a')):
            self.check()
            with path.open('rb') as stream:
                if stream.read(8) != b'RGSSAD\0\x03': raise ValueError('Unsupported RGSS archive')
                def word():
                    raw = stream.read(4)
                    if len(raw) != 4: raise ValueError('Truncated RGSS3 archive index')
                    return struct.unpack('<I', raw)[0]
                key = (word() * 9 + 3) & 0xffffffff
                mask = struct.pack('<I', key)
                length = path.stat().st_size
                while True:
                    self.check()
                    offset = word() ^ key
                    if not offset: break
                    size, file_key, name_size = word() ^ key, word() ^ key, word() ^ key
                    if name_size > length - stream.tell() or offset + size > length:
                        raise ValueError('Invalid RGSS3 archive entry')
                    raw = stream.read(name_size)
                    name = bytes(b ^ mask[i % 4] for i, b in enumerate(raw)).decode('utf-8').replace('\\', '/')
                    self.entries[name.lower()] = (path, offset, size, file_key)
        for path in self.root.rglob('*.rvdata2'):
            self.check()
            self.entries[path.relative_to(self.root).as_posix().lower()] = path

    def read(self, name):
        self.check()
        entry = self.entries[name.replace('\\', '/').lower()]
        if isinstance(entry, Path): return entry.read_bytes()
        path, offset, size, key = entry
        result = bytearray()
        with path.open('rb') as stream:
            stream.seek(offset)
            while size:
                self.check()
                data = bytearray(stream.read(min(size, 65536)))
                if not data: raise ValueError('Truncated RGSS3 archive data')
                for i in range(0, len(data), 4):
                    mask = struct.pack('<I', key)
                    for j in range(min(4, len(data) - i)): data[i+j] ^= mask[j]
                    key = (key * 7 + 3) & 0xffffffff
                result.extend(data)
                size -= len(data)
        return bytes(result)
