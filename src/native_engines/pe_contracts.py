"""PE entry fingerprints that respect the loader's declared relocations."""
import struct


def entry_contract(pe, rva, size=16):
    value = pe.get_data(rva, size)
    if len(value) != size:
        raise ValueError("The selected renderer entry is truncated")
    mask = bytearray(b"\xff" * size)
    directory = pe.OPTIONAL_HEADER.DATA_DIRECTORY[5]
    if directory.VirtualAddress and directory.Size:
        data = pe.get_data(directory.VirtualAddress, directory.Size)
        position = 0
        while position < len(data):
            # Linkers can include zero alignment padding in the directory size.
            if not any(data[position:]):
                break
            if position + 8 > len(data):
                raise ValueError("Invalid PE relocation block")
            page, length = struct.unpack_from("<II", data, position)
            if length < 8 or length % 2 or position + length > len(data):
                raise ValueError("Invalid PE relocation block")
            if page < rva + size and page + 4096 > rva:
                for offset in range(position + 8, position + length, 2):
                    item = struct.unpack_from("<H", data, offset)[0]
                    address, kind = page + (item & 0xFFF), item >> 12
                    count = {3: 4, 10: 8}.get(kind, 0)
                    for byte in range(max(rva, address), min(rva + size, address + count)):
                        mask[byte - rva] = 0
            position += length
    return {"entry_bytes": value.hex(), "entry_mask": mask.hex()}
