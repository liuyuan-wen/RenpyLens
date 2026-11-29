"""Read-only Artemis PF8 and CatSystem2 KIF resources."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
from pathlib import Path
import re
import struct
from functools import lru_cache


def u32(data, offset=0):
    return struct.unpack_from("<I", data, offset)[0]


def decode_name(data):
    try:
        return data.decode("utf-8")
    except UnicodeDecodeError:
        return data.decode("cp932")


def resource_name(name):
    return name.replace("\\", "/").lstrip("/").lower()


def _blowfish(data, key):
    from Crypto.Cipher import Blowfish
    length = len(data) // 8 * 8
    # CatSystem stores each Blowfish word in little endian order.
    words = b"".join(data[i:i + 4][::-1] for i in range(0, length, 4))
    plain = Blowfish.new(key, Blowfish.MODE_ECB).decrypt(words)
    return b"".join(plain[i:i + 4][::-1] for i in range(0, length, 4)) + data[length:]


@lru_cache(maxsize=65536)
def _mt_first(seed):
    """First output of the original, 69069-seeded MT used by CatSystem."""
    state = []
    for _ in range(398):
        upper = seed & 0xffff0000
        seed = (69069 * seed + 1) & 0xffffffff
        state.append(upper | (seed >> 16))
        seed = (69069 * seed + 1) & 0xffffffff
    y = (state[0] & 0x80000000) | (state[1] & 0x7fffffff)
    y = state[397] ^ (y >> 1) ^ (0x9908b0df if y & 1 else 0)
    y ^= y >> 11
    y ^= (y << 7) & 0x9d2c5680
    y ^= (y << 15) & 0xefc60000
    return (y ^ (y >> 18)) & 0xffffffff


def _pass_key(data):
    value = 0xffffffff
    for char in data:
        term = ((value >> 24) ^ char) << 24
        for _ in range(8):
            term = ((term << 1) ^ (0x04c11db7 if term & 0x80000000 else 0)) & 0xffffffff
        value = (~term ^ (value << 8)) & 0xffffffff
    return value


def cat_executable_key(executable):
    import pefile
    pe = pefile.PE(str(executable))
    resources = {}
    try:
        for group in getattr(pe, 'DIRECTORY_ENTRY_RESOURCE', ()).entries if hasattr(pe, 'DIRECTORY_ENTRY_RESOURCE') else ():
            for item in group.directory.entries:
                if str(group.name) not in {"KEY_CODE", "V_CODE2"}:
                    continue
                entry = item.directory.entries[0].data.struct
                resources[str(group.name)] = pe.get_data(entry.OffsetToData, entry.Size)
        key = bytes(c ^ 0xcd for c in resources.get("KEY_CODE", b"")) or b"windmill"
        if 'V_CODE2' not in resources:
            return None
        password = _blowfish(resources["V_CODE2"], key).split(b"\0", 1)[0]
        return _pass_key(password)
    finally:
        pe.close()


@dataclass(frozen=True)
class Resource:
    path: Path
    name: str
    offset: int
    size: int
    key: bytes = b""
    cipher: str = ""

    def read(self):
        with self.path.open("rb") as stream:
            stream.seek(self.offset)
            data = stream.read(self.size)
        if len(data) != self.size:
            raise ValueError(f"Truncated resource: {self.path.name}/{self.name}")
        if self.cipher == "xor":
            return bytes(c ^ self.key[i % len(self.key)] for i, c in enumerate(data))
        if self.cipher == "blowfish":
            return _blowfish(data, self.key)
        return data


def pfs_resources(path):
    path = Path(path)
    with path.open("rb") as stream:
        header = stream.read(7)
        if header[:3] not in (b"pf8", b"pf6"):
            raise ValueError(f"Unsupported PFS archive: {path.name}")
        size = u32(header, 3)
        if size > path.stat().st_size - 7:
            raise ValueError(f"Invalid PFS index: {path.name}")
        index = stream.read(size)
    key = hashlib.sha1(index).digest() if header[:3] == b"pf8" else b""
    cursor = 4
    file_size = path.stat().st_size
    for _ in range(u32(index)):
        length = u32(index, cursor)
        name = decode_name(index[cursor + 4:cursor + 4 + length])
        cursor += length + 8
        offset, size = struct.unpack_from("<II", index, cursor)
        cursor += 8
        if offset + size > file_size:
            raise ValueError(f"Invalid PFS entry: {name}")
        yield Resource(path, name, offset, size, key, "xor" if key else "")


def int_resources(path, main_key=None):
    path = Path(path)
    file_size = path.stat().st_size
    with path.open("rb") as stream:
        header = stream.read(8)
        if len(header) != 8 or header[:4] != b"KIF\0":
            raise ValueError(f"Invalid INT archive: {path.name}")
        count = u32(header, 4)
        if count > (file_size - 8) // 72:
            raise ValueError(f"Truncated INT index: {path.name}")
        index = stream.read(count * 72)
    if len(index) != count * 72:
        raise ValueError(f"Truncated INT index: {path.name}")
    encrypted = index.startswith(b"__key__.dat\0")
    if encrypted and main_key is None:
        raise ValueError("Encrypted INT resources require the game's executable key")
    key = struct.pack("<I", _mt_first(u32(index, 68))) if encrypted else b""
    alphabet = b"zyxwvutsrqponmlkjihgfedcbaZYXWVUTSRQPONMLKJIHGFEDCBA"
    for i in range(int(encrypted), count):
        row = index[i * 72:(i + 1) * 72]
        name = bytearray(row[:64].split(b"\0", 1)[0])
        offset, size = struct.unpack_from("<II", row, 64)
        if encrypted:
            offset, size = struct.unpack("<II", _blowfish(struct.pack("<II", (offset + i) & 0xffffffff, size), key))
            value = _mt_first((main_key + i) & 0xffffffff)
            k = sum(value.to_bytes(4, "little")) & 255
            for j, char in enumerate(name):
                if char in alphabet:
                    name[j] = alphabet[51 - ((alphabet.index(char) - k % 52) % 52)]
                k += 1
        name = decode_name(name)
        if offset + size > file_size:
            raise ValueError(f"Invalid INT entry: {path.name}/{name}")
        yield Resource(path, name, offset, size, key, "blowfish" if encrypted else "")


def int_archive_order(path):
    update = re.fullmatch(r"update(\d+)", path.stem, re.I)
    return bool(update), int(update[1]) if update else 0, path.name.casefold()


class ResourceStore:
    def __init__(self, executable, engine, check=lambda: None):
        self.executable = Path(executable)
        self.root = self.executable.parent
        self.entries = {}
        self.files = []
        self.check = check
        if engine == "artemis":
            archives = sorted(self.root.glob("*.pfs*"))
            for path in archives:
                check()
                with path.open("rb") as stream:
                    if stream.read(3) not in (b"pf8", b"pf6"):
                        continue
                self._add(pfs_resources(path))
                self.files.append(path)
        else:
            key = cat_executable_key(executable)
            archives = sorted(self.root.glob("*.int"), key=int_archive_order)
            for path in archives:
                check()
                self._add(int_resources(path, key))
                self.files.append(path)
        for folder in (self.root, self.root / "script", self.root / "scene", self.root / "system", self.root / "fes"):
            if not folder.is_dir():
                continue
            candidates = folder.iterdir() if folder == self.root else folder.rglob("*")
            for path in candidates:
                check()
                if path.is_file() and path.suffix.lower() in {".ast", ".lua", ".cst", ".kcs", ".fes"}:
                    name = str(path.relative_to(self.root))
                    self.entries[resource_name(name)] = Resource(path, name, 0, path.stat().st_size)
                    self.files.append(path)
        self.fingerprint = self.current_revision()

    def current_revision(self):
        stamp = "\n".join(f"{p.relative_to(self.root)}:{p.stat().st_size}:{p.stat().st_mtime_ns}:{p.stat().st_ctime_ns}" for p in self.files)
        return hashlib.sha256(stamp.encode()).hexdigest()

    def validate_revision(self):
        from renpylens_sdk.contracts import ServiceError
        if self.current_revision() != self.fingerprint:
            raise ServiceError('RESOURCE_EXPIRED', 'Game script resources changed; reconnect to reload them')

    def _add(self, entries):
        for entry in entries:
            self.check()
            self.entries[resource_name(entry.name)] = entry

    def read(self, name):
        return self.entries[resource_name(name)].read()
