"""Read executable COFF function symbols, including relocated overlay tables."""
from __future__ import annotations

from pathlib import Path
import struct


def function_symbols(executable: str | Path, required=()) -> dict[str, dict]:
    """Return only defined functions in executable sections.

    Some PE packers preserve COFF debug data at EOF without updating the old
    pointer. A recovered table must satisfy the complete COFF/string-table
    structure and the caller's required symbols; byte substrings alone do not
    identify a function.
    """
    import pefile

    data = Path(executable).read_bytes()
    pe = pefile.PE(data=data, fast_load=True)
    try:
        count = pe.FILE_HEADER.NumberOfSymbols
        if not 0 < count <= 1_000_000:
            raise ValueError("The player has no COFF symbol table")
        declared = pe.FILE_HEADER.PointerToSymbolTable
        candidates = [declared] if declared else []
        # COFF names in these old linkers end at EOF. Limit recovery to the
        # string-table region, not a scan of arbitrary executable contents.
        for position in range(max(0, len(data) - 1_048_576), len(data) - 3):
            length = struct.unpack_from("<I", data, position)[0]
            start = position - count * 18
            if length >= 4 and length == len(data) - position and start >= 0:
                candidates.append(start)
        for start in dict.fromkeys(candidates):
            strings = start + count * 18
            if not 0 < start < strings <= len(data) - 4:
                continue
            length = struct.unpack_from("<I", data, strings)[0]
            if length < 4 or strings + length > len(data):
                continue
            symbols = {}
            index = 0
            try:
                while index < count:
                    name, value, section, kind, storage, auxiliary = struct.unpack_from(
                        "<8sIhHBB", data, start + index * 18)
                    if index + auxiliary >= count:
                        raise ValueError("Invalid COFF auxiliary count")
                    if name[:4] == b"\0" * 4:
                        offset = struct.unpack_from("<I", name, 4)[0]
                        if not 4 <= offset < length:
                            raise ValueError("Invalid COFF string offset")
                        end = data.index(b"\0", strings + offset, strings + length)
                        label = data[strings + offset:end].decode("ascii")
                    else:
                        label = name.rstrip(b"\0").decode("ascii")
                    if kind & 0x20 and storage in (2, 3) and 0 < section <= len(pe.sections):
                        owner = pe.sections[section - 1]
                        if owner.Characteristics & 0x20000000 and value < owner.Misc_VirtualSize:
                            rva = owner.VirtualAddress + value
                            symbols[label] = {"rva": rva}
                    index += 1 + auxiliary
                if set(required) <= symbols.keys():
                    return symbols
            except (ValueError, UnicodeError, struct.error):
                continue
        raise ValueError("A valid COFF function table containing the required symbols was not found")
    finally:
        pe.close()
