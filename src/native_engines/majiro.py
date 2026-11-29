"""Majiro identity and validated text-renderer discovery from PE imports."""
from __future__ import annotations

from collections import defaultdict
from pathlib import Path
import struct
import re


def _message_page_contract(pe, image: bytes, renderer: int) -> dict:
    """Find the renderer's current-line/page append and paired clear contract.

    This compiler layout appends each displayed fragment to two live buffers.
    Line breaks clear the first; the page command clears both. Requiring that
    relationship prevents treating a script/archive or history buffer as live.
    """
    base = pe.OPTIONAL_HEADER.ImageBase
    code = [(s.VirtualAddress, s.VirtualAddress + s.Misc_VirtualSize)
            for s in pe.sections if s.Characteristics & 0x20000000]

    def writable(address):
        return any(s.Characteristics & 0x80000000 and
                   s.VirtualAddress <= address - base < s.VirtualAddress + s.Misc_VirtualSize
                   for s in pe.sections)

    append = re.compile(rb"\xbf(.{4})\x83\xc9\xff\xf2\xae\x8b\xca\x4f\xc1\xe9\x02"
                        rb"\xf3\xa5\x8b\xca\x83\xe1\x03\xf3\xa4", re.S)
    matches = []
    for begin, end in code:
        for call in range(begin + 5, end - 5):
            if image[call] != 0xE8 or image[call - 5] != 0x68:
                continue
            if call + 5 + struct.unpack_from('<i', image, call + 1)[0] != renderer:
                continue
            font = struct.unpack_from('<I', image, call - 4)[0]
            if not writable(font):
                continue
            buffers = [struct.unpack('<I', row[1])[0] for row in append.finditer(image[max(begin, call - 0x200):call - 5])]
            if len(buffers) != 2 or buffers[0] == buffers[1] or not all(map(writable, buffers)):
                continue
            clears = []
            for buffer in buffers:
                needle = b'\xc6\x05' + struct.pack('<I', buffer) + b'\x00'
                clears.append([pos for lo, hi in code for pos in range(lo, hi - len(needle) + 1)
                               if image.startswith(needle, pos)])
            if len(clears[0]) < 2 or len(clears[1]) != 1 or clears[1][0] + 7 not in clears[0]:
                continue
            clear = clears[1][0]
            matches.append({'page_buffer_rva': buffers[1] - base, 'line_buffer_rva': buffers[0] - base,
                            'body_font_rva': font - base,
                            'body_return_rva': call + 5, 'clear_rva': clear,
                            'clear_bytes': image[clear:clear + 14].hex()})
    if len(matches) != 1:
        raise ValueError('A unique Majiro current-page append/clear contract was not found')
    return matches[0]


def _dialog_argument_contract(pe, image) -> list[dict]:
    """Find short HWND accessors called after the future dialog args are pushed.

    These return before MessageBoxA starts waiting, so observing them does not
    retain a Frida interceptor across the modal call.
    """
    base = pe.OPTIONAL_HEADER.ImageBase
    iat = next((entry.address for library in getattr(pe, 'DIRECTORY_ENTRY_IMPORT', [])
                for entry in library.imports if entry.name == b'MessageBoxA'), None)
    if iat is None:
        return []
    result = {}
    for section in pe.sections:
        if not section.Characteristics & 0x20000000:
            continue
        begin, end = section.VirtualAddress, section.VirtualAddress + section.Misc_VirtualSize
        needle = b'\x50\xff\x15' + struct.pack('<I', iat)
        position = begin + 5
        while True:
            after = image.find(needle, position, end)
            if after < 0:
                break
            position = after + len(needle)
            call = after - 5
            if image[call] != 0xe8:
                continue
            getter = after + struct.unpack_from('<i', image, call + 1)[0]
            if not any(s.Characteristics & 0x20000000 and
                       s.VirtualAddress <= getter and getter + 6 <= s.VirtualAddress + s.Misc_VirtualSize
                       for s in pe.sections):
                continue
            if image[getter] != 0xa1 or image[getter + 5] != 0xc3:
                continue
            owner = struct.unpack_from('<I', image, getter + 1)[0] - base
            if not any(s.Characteristics & 0x80000000 and
                       s.VirtualAddress <= owner and owner + 4 <= s.VirtualAddress + s.Misc_VirtualSize
                       for s in pe.sections):
                continue
            result[getter] = {'rva': getter, 'owner_rva': owner, 'iat_rva': iat - base}
    return list(result.values())


def renderer_contract(executable: str | Path) -> dict:
    import pefile
    pe = pefile.PE(str(executable))
    try:
        if pe.FILE_HEADER.Machine != 0x14C:
            raise ValueError("The Majiro renderer requires a 32-bit player")
        iat = next((entry.address for library in getattr(pe, "DIRECTORY_ENTRY_IMPORT", [])
                    for entry in library.imports if entry.name == b"TextOutA"), None)
        if iat is None:
            raise ValueError("Majiro TextOutA import was not found")
        image = pe.get_memory_mapped_image()
        needle = b"\xff\x15" + struct.pack("<I", iat)
        candidates = defaultdict(list)
        styles = {}
        for section in pe.sections:
            if not section.Characteristics & 0x20000000:
                continue
            begin, end = section.VirtualAddress, section.VirtualAddress + section.Misc_VirtualSize
            position = begin
            while True:
                call = image.find(needle, position, end)
                if call < 0:
                    break
                position = call + len(needle)
                for start in range(call & ~15, max(begin - 1, call - 0x4000), -16):
                    # Actual old/new compiler prologues; an aligned immediate
                    # resembling an instruction is insufficient without callers.
                    head = image[start:start + 8]
                    old = head[:2] == b"\x81\xec" and 32 <= struct.unpack_from("<I", head, 2)[0] <= 65536
                    new = head[:5] == b"\x55\x8b\xec\x83\xec"
                    if old or new:
                        candidates[start].append(call)
                        styles[start] = "new" if new else "old"
                        break
        supported = [(address, calls) for address, calls in candidates.items() if len(calls) >= 6]
        if len(supported) != 1:
            raise ValueError("A unique Majiro multi-draw text renderer was not found")
        address, calls = supported[0]
        return {"rva": address, "style": styles[address], "text_argument": 2,
                "draw_call_count": len(calls), "entry_bytes": image[address:address + 16].hex(),
                "dialog_probes": _dialog_argument_contract(pe, image),
                **_message_page_contract(pe, image, address)}
    finally:
        pe.close()


def detect_majiro(executable: str) -> tuple[Path, str] | None:
    import pefile
    path = Path(executable)
    if path.suffix.lower() != ".exe":
        return None
    try:
        archives = False
        for archive in path.parent.glob("*.arc"):
            with archive.open("rb") as stream:
                if stream.read(16) in (b"MajiroArcV1.000\0", b"MajiroArcV2.000\0", b"MajiroArcV3.000\0"):
                    archives = True
                    break
        if not archives:
            return None
        with path.open("rb") as stream:
            data = stream.read()
        if data[:2] != b"MZ" or b"Majiro" not in data:
            return None
        renderer_contract(path)
        return path.parent.resolve(), ""
    except (OSError, ValueError, StopIteration, pefile.PEFormatError):
        return None
