"""Identity checks for native GDI text players and authored dialogue layouts."""
from hashlib import file_digest
from pathlib import Path
import struct


def _windows_overlay(stream, size):
    """Read only DOS/COFF headers and the bounded section table."""
    dos=stream.read(64)
    if len(dos)!=64 or dos[:2]!=b'MZ':
        return 0
    start=struct.unpack_from('<I',dos,60)[0]
    if not 64<=start<=size-24:
        return 0
    stream.seek(start)
    coff=stream.read(24)
    if len(coff)!=24 or coff[:4]!=b'PE\0\0':
        return 0
    machine, count=struct.unpack_from('<HH',coff,4)
    optional, characteristics=struct.unpack_from('<HH',coff,20)
    section_start=start+24+optional
    if (machine!=0x14c or not 1<=count<=96 or not 96<=optional<=4096 or characteristics&0x2000
            or section_start+count*40>size or stream.read(2)!=b'\x0b\x01'):
        return 0
    stream.seek(section_start)
    sections=stream.read(count*40)
    if len(sections)!=count*40:
        return 0
    ranges=[struct.unpack_from('<II',sections,index*40+16) for index in range(count)]
    return max((offset+length for length,offset in ranges if length),default=0)


def _embedded_fusion_package(path):
    """Recognize the Windows Fusion launcher and its attached Unicode project."""
    size=path.stat().st_size
    with path.open('rb') as stream:
        overlay=_windows_overlay(stream,size)
        if not 0<overlay<=size-64:
            return False
        stream.seek(overlay)
        header=stream.read(64)
        if len(header)!=64 or header[:4]!=b'wwww':
            return False
        header_size, project_end=struct.unpack_from('<II',header,8)
        if header_size!=32 or project_end<=header_size:
            return False
        name_length=struct.unpack_from('<H',header,32)[0]
        if name_length!=len('mmfs2.dll') or header[34:34+name_length*2]!='mmfs2.dll'.encode('utf-16le'):
            return False
        project=overlay+project_end-header_size
        if project<overlay+len(header) or project+24>size:
            return False
        stream.seek(project)
        header=stream.read(24)
        if len(header)!=24 or header[:4]!=b'PAMU':
            return False
        major=struct.unpack_from('<H',header,4)[0]
        kind, flags, chunk_size=struct.unpack_from('<HHI',header,16)
        return major==0x302 and kind==0x2223 and flags in (0,1) and 0<chunk_size<=size-project-24


def detect_clickteam(executable):
    path = Path(executable)
    if path.suffix.casefold() != ".exe":
        return None
    try:
        for archive in path.parent.glob("*.ccn"):
            with archive.open("rb") as source:
                if source.read(4) != b"PAMU":
                    continue
            player = path.read_bytes()
            if player.startswith(b"MZ") and b"clickteam.com" in player.lower():
                return path.parent.resolve(), ""
            break
        if _embedded_fusion_package(path):
            return path.parent.resolve(), ''
    except OSError:
        pass
    return None


def clickteam_dialogue_contract(executable):
    # The exported Cutscene demo assigns two String objects to the same dialogue.
    # A Fusion executable by itself does not identify those authored objects.
    try:
        path = Path(executable)
        if path.stat().st_size != 34106168:
            return None
        with path.open('rb') as source:
            if file_digest(source, 'sha256').hexdigest() != '58e042fc7a6c0f0a90b5c2c02fd516039cd0112e56761a5689cc8a4174dda7ed':
                return None
    except OSError:
        return None
    return {'module': path.name, 'objects': ['String', 'String 2'], 'dialogue_height': 72}
