"""Find the YU-RIS glyph compositor behind its imported Windows raster API."""
from hashlib import sha256
import re
import struct

from native_engines.pe_contracts import entry_contract


_REGISTER_ENTRY = bytes.fromhex("8b4424048b5424088b4c240c5756555383ec")
_YURIS_0495_D3D9_CODE = 'd714c39c254ef8db7aa990ca91b19c0946bb6c20f6a7f5f17742db6511c591a4'


def _preceding_entry(image, offset, frame_size, distance):
    opcode = _REGISTER_ENTRY + bytes([frame_size])
    start = image.rfind(opcode, max(0, offset - distance), offset)
    return start + 12 if start >= 0 else None


def yuris_glyph_compositor(executable, version):
    import pefile

    old = version == "0.263.0.0"
    latest = version == "0.495.0.0"
    # The two existing player ABIs differ in their register-entry frames and
    # destination object. Locate the functions and check what they access.
    if old:
        before_call = bytes.fromhex("8bd18d4c245c")
        after_call = bytes.fromhex("8bb424900000008b7c24188b8644020000c60001")
        extent_and_pixels = bytes.fromhex("8b8e800200008bae600200008b8664020000")
        frame = (0x4c, 0x64)
        layout = dict(x=0x10, y=0x14, owner=0x1c, width=0x260, height=0x264, pixels=0x280)
    else:
        before_call = bytes.fromhex("8bc38b4c2470")
        after_call = bytes.fromhex("0fbe44247883f8010f84")
        frame = (0x50, 0x44)
        layout = dict(x=0x2c, y=0x30, owner=0x38, surface=0x34, width=0x78, height=0x7c, pixels=0x90)
    code = re.compile(re.escape(before_call) + rb"\xe8(.{4})" + re.escape(after_call), re.S)
    try:
        pe = pefile.PE(str(executable), fast_load=True)
        try:
            pe.parse_data_directories(directories=[1])
            addresses = [entry.address for library in pe.DIRECTORY_ENTRY_IMPORT if library.dll.lower() == b"gdi32.dll"
                         for entry in library.imports if entry.name == b"TextOutA"]
            if len(addresses) != 1:
                return None
            text_out = b"\xff\x15" + struct.pack("<I", addresses[0])
            matches = []
            for section in pe.sections:
                if not section.Characteristics & 0x20000000:
                    continue
                image = section.get_data()
                raster_site = image.find(text_out)
                if raster_site < 0 or image.find(text_out, raster_site + 1) >= 0:
                    continue
                raster = _preceding_entry(image, raster_site, frame[0], 320 if latest else 256)
                if raster is None:
                    continue
                for match in code.finditer(image):
                    if match.end(1) + struct.unpack("<i", match[1])[0] != raster:
                        continue
                    compositor = _preceding_entry(image, match.start(), frame[1], 96)
                    if compositor is None:
                        continue
                    if old and not image.startswith(extent_and_pixels, match.end()):
                        continue
                    if not old and not _has_surface_store(image, compositor):
                        continue
                    base = section.VirtualAddress
                    scene = _window_layers(pe, image, base, old, latest)
                    if scene is None:
                        continue
                    contract = dict(
                        compositor=dict(rva=base+compositor, **entry_contract(pe, base+compositor)),
                        raster=dict(rva=base+raster_site, **entry_contract(pe, base+raster_site, 6)),
                        scene=scene, layout=layout, outline_radius=1 if old else 2, japanese_raster=not old,
                    )
                    if image_contract := _message_image(pe, image, base, old, latest):
                        contract["message_image"] = image_contract
                    if caption := _window_caption(pe, image, base, old, latest):
                        contract["caption"] = caption
                    if (latest and "message_image" in contract and sha256(image).hexdigest() == _YURIS_0495_D3D9_CODE):
                        # The 0.495 D3D9 VM uses a per-script table of already
                        # decoded commands, expressions and source line numbers.
                        contract["story_vm"] = {"scripts": 0x40172c, "script_count": 0x401748,
                                                "script_names": 0x401850, "operations": 0x3ace20,
                                                "caption_return": 0x5720c}
                    matches.append(contract)
            return matches[0] if len(matches) == 1 else None
        finally:
            pe.close()
    except (OSError, ValueError, pefile.PEFormatError, AttributeError):
        return None


def _has_surface_store(image, compositor):
    # The painter called by the compositor marks its image dirty and reads
    # pixel storage and extent from the same destination.
    call = re.compile(rb"\x8b\xc3\x8b\xd5\x8b\xce\xe8(.{4})", re.S)
    receiver = bytes.fromhex("8b8424380100008b7834c6878600000001")
    dimensions = bytes.fromhex("8b5f788b7f7c")
    for match in call.finditer(image, compositor, min(compositor+1536, len(image))):
        target = match.end() + struct.unpack("<i", match[1])[0]
        if target >= 0 and receiver in image[target:target+48] and dimensions in image[target:target+80]:
            return True
    return False


def _window_layers(pe, image, base, old, latest=False):
    # The onscreen window invokes this root compositor. It also has recursive
    # and offscreen callers, which must not authorize publishing hidden text.
    if old:
        root = rb"\x33\xc0\xa3.{4}\x50\x8b\xcb\x56\xe8(.{4})\x0f\xbe\xc0\x85\xc0\x74\x09\x6a\xff"
        entry = bytes.fromhex("5756555383ec74894c24648b8424880000008b5034")
        read = bytes.fromhex("8b8b80020000894c242885c90f84")
        size = 6
    else:
        if latest:
            # The official 0.495 DC and Direct3D players call the same
            # recursive layer compositor from different window backends.
            root = (rb"(?:\x8b\x86\x30\x04\x00\x00|\x0f\xbe\x53\x4a\x85\xd2\x74\x1b)"
                    rb"\x33\xd2\x33\xc9\xe8(.{4})\x0f\xbe\xc0\x85\xc0\x74[\x0b\x0c]\xb8")
        else:
            root = rb"\x8b\x86\x24\x01\x00\x00\x33\xd2\x33\xc9\xe8(.{4})\x0f\xbe\xc0\x85\xc0\x74\x0c\xb8"
        entry = bytes.fromhex("5756555383ec6c894c24648944246885c0")
        read = bytes.fromhex("83bb90000000000f84")
        size = 7
    matches = []
    for site in re.finditer(root, image, re.S):
        start = site.end(1) + struct.unpack("<i", site[1])[0]
        if start < 0 or not image.startswith(entry, start):
            continue
        first = image.find(read, start, start+4096)
        if first < 0 or image.find(read, first+1, start+4096) >= 0:
            continue
        matches.append(dict(
            entry={"rva":base+start, **entry_contract(pe, base+start)},
            window_return=base+site.end(1),
            read={"rva":base+first, **entry_contract(pe, base+first, size)},
        ))
    return matches[0] if len(matches) == 1 else None


def _message_image(pe, image, base, old, latest=False):
    # Only the native ERIS message image can receive translations. Its normal
    # lookup and dirty-rectangle propagation are independent renderer entries.
    lookup = ("5756555383ec18894c24148bc88954240c8bc28bd1" if old else
              "5756555381ec100100008bd98bfa8bf00fbe2f85ed7432")
    if latest:
        lookup = "5756555381ec100100008bd98bfa8be80fbe0785c0743333f6"
    dirty = ("8b4424045756555383ec508bf885ff750a33c083c4505b5d5e5fc38bd78b7f10" if old else
             "8b4424045756555383ec348bc885c90f84d20200008bd18b491085c9")
    positions = {}
    for key, signature in (("lookup", lookup), ("dirty", dirty)):
        marker = bytes.fromhex(signature)
        start = image.find(marker)
        if start < 0 or image.find(marker, start+1) >= 0:
            return None
        rva = base+start
        positions[key] = dict(rva=rva, **entry_contract(pe, rva, len(marker)))
    return dict(**positions, bottom_up=old, visible=0x270 if old else 0x89, alpha=0x268 if old else 0x80,
                changed=0x244 if old else 0x86,
                body_end="TX.MESW" if old else "TIP.MESW.TX",
                wait_names=r"^(W\d+)/TX\.ICON\.\d+$" if old else r"^(.+)(?:/|\.)TIP\.TX\.REPAGEICON$")


def _window_caption(pe, image, base, old, latest=False):
    exports = [entry.address for library in pe.DIRECTORY_ENTRY_IMPORT if library.dll.lower()==b"user32.dll"
               for entry in library.imports if entry.name==b"CreateWindowExA"]
    if len(exports)!=1:
        return None
    before, after = (("8b5c2470","89839802000085c0") if old else
                     ("8bbc24b0000000","8987a40200000fbe15"))
    if latest:
        before, after = "8bbc24c4000000", "8987b0050000"
    marker = bytes.fromhex(before)+b"\xff\x15"+struct.pack("<I",exports[0])+bytes.fromhex(after)
    index=image.find(marker)
    if index<0 or image.find(marker,index+1)>=0:
        return None
    rva=base+index+len(before)//2
    return dict(rva=rva,**entry_contract(pe,rva,12))
