"""Identify native engines from PE metadata and engine/resource signatures."""
from pathlib import Path
import re
import sys

from .scripts import decode_script


NATIVE_ENGINES = {'artemis', 'catsystem2'}


def detect_native(executable):
    path = Path(executable)
    if path.suffix.lower() != '.exe':
        return None
    # Avoid parsing unrelated executables during large library scans.
    archives = list(path.parent.glob('*.pfs*'))
    ints = list(path.parent.glob('*.int'))
    if not archives and not ints:
        return None
    data = path.read_bytes()
    if not data.startswith(b'MZ'):
        return None
    artemis = bool(archives) and b'Lua 5.1' in data and b'Artemis' in data
    catsystem2 = bool(ints) and b'CatScene\0' in data
    if not (artemis or catsystem2):
        return None
    import pefile
    try:
        pe = pefile.PE(data=data, fast_load=True)
    except pefile.PEFormatError:
        return None
    try:
        if pe.FILE_HEADER.Machine in (0x14c, 0x8664) and artemis:
            engine = 'artemis'
        elif pe.FILE_HEADER.Machine == 0x14c and catsystem2:
            engine = 'catsystem2'
        else:
            return None
        pe.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY['IMAGE_DIRECTORY_ENTRY_RESOURCE']])
        fields = {}
        for group in getattr(pe, 'FileInfo', []) or []:
            for info in group:
                for table in getattr(info, 'StringTable', []):
                    fields.update({k.decode('ascii'):v.decode('utf8', errors='replace') for k,v in table.entries.items()})
        title = path.stem
        if engine == 'catsystem2':
            settings = path.parent / 'config' / 'startup.xml'
            if settings.is_file():
                match = re.search(r'<title>(.*?)</title>', decode_script(settings.read_bytes()), re.S)
                if match: title = match[1].strip()
        return engine, fields.get('FileVersion',''), title
    except pefile.PEFormatError:
        return None
    finally:
        pe.close()


def check_backend(engine):
    if sys.platform != 'win32': return False, f'{engine} capture requires Windows'
    try:
        import frida
        import pefile
        if engine == 'catsystem2':
            from Crypto.Cipher import Blowfish
    except ImportError as exc:
        return False, f'{engine}: missing dependency {exc.name}'
    return True, f'{engine} bridge ready'
