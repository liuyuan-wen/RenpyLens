"""Resolve the selected launcher and its actual RGSS3 configuration."""
import configparser
from dataclasses import dataclass
from pathlib import Path
import sys

EXPORTS = {'RGSSInitialize3', 'RGSSGameMain', 'RGSSEval'}


@dataclass(frozen=True)
class Settings:
    executable: Path
    library: Path
    scripts: str
    title: str


def settings(executable):
    exe = Path(executable).resolve()
    ini = exe.with_suffix('.ini')
    parser = configparser.ConfigParser(interpolation=None, strict=False)
    raw = ini.read_bytes()
    try:
        source = raw.decode('utf-8-sig')
    except UnicodeDecodeError:
        source = raw.decode('cp932')
    parser.read_string(source)
    return Settings(exe, exe.parent / parser.get('Game', 'Library').replace('\\', '/'),
                    parser.get('Game', 'Scripts').replace('\\', '/'),
                    parser.get('Game', 'Title', fallback=exe.stem))


def detect(executable):
    exe = Path(executable)
    if exe.suffix.lower() != '.exe' or not exe.with_suffix('.ini').is_file(): return None
    import pefile
    try:
        config = settings(executable)
        data = exe.read_bytes()
        if not all(name.encode() + b'\0' in data for name in EXPORTS): return None
        with pefile.PE(data=data, fast_load=True) as image:
            if image.FILE_HEADER.Machine != 0x14c: return None
        with pefile.PE(str(config.library), fast_load=True) as library:
            if library.FILE_HEADER.Machine != 0x14c: return None
            library.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY['IMAGE_DIRECTORY_ENTRY_EXPORT']])
            names = {s.name.decode('ascii') for s in library.DIRECTORY_ENTRY_EXPORT.symbols if s.name}
            if not EXPORTS <= names: return None
        return config
    except (OSError, ValueError, configparser.Error, pefile.PEFormatError, AttributeError):
        return None


def check_backend():
    if sys.platform != 'win32': return False, 'RGSS3 capture requires Windows'
    try:
        import frida
    except ImportError:
        return False, 'RGSS3 capture requires the frida dependency'
    return True, 'RGSS3 bridge ready'
