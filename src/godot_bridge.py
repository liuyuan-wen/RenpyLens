"""Godot export detection and reversible, host-owned Autoload installation."""
from __future__ import annotations

import base64
import json
import os
from pathlib import Path
import re
import struct
import tempfile


AUTOLOAD = "RenpyLensGodotBridge"
BEGIN = b"; RENPYLENS_GODOT_BEGIN"
END = b"; RENPYLENS_GODOT_END"
MAGIC = b"GDPC"


def _pack_version(stream, offset):
    stream.seek(offset)
    header = stream.read(20)
    if len(header) != 20 or header[:4] != MAGIC:
        return None
    pack, major, minor, patch = struct.unpack("<4I", header[4:])
    if not (major == 4 and pack in (2, 3, 4) or (pack, major, minor) == (1, 3, 5)):
        return None
    return f"{major}.{minor}.{patch}"


def detect(executable):
    """Read the export's pack header, never execute an unknown executable."""
    path = Path(executable)
    if os.name != 'nt' or path.suffix.lower() != '.exe':
        return None
    try:
        with path.open('rb') as stream:
            if stream.read(2) != b'MZ':
                return None
            stream.seek(0x3c)
            pe_offset = struct.unpack('<I', stream.read(4))[0]
            stream.seek(pe_offset)
            pe = stream.read(24)
            if len(pe) != 24 or pe[:4] != b'PE\0\0':
                return None
            sections = struct.unpack_from('<H', pe, 6)[0]
            optional_size = struct.unpack_from('<H', pe, 20)[0]
            stream.seek(pe_offset + 24 + optional_size)
            section_data = stream.read(sections * 40)
            for index in range(sections):
                section = section_data[index * 40:(index + 1) * 40]
                if len(section) == 40 and section[:8].rstrip(b'\0') == b'pck':
                    version = _pack_version(stream, struct.unpack_from('<I', section, 20)[0])
                    if version:
                        return version
            size = path.stat().st_size
            if size >= 12:
                stream.seek(-12, 2)
                footer = stream.read(12)
                pack_size = struct.unpack('<Q', footer[:8])[0]
                if footer[8:] == MAGIC and 20 <= pack_size <= size - 12:
                    version = _pack_version(stream, size - 12 - pack_size)
                    if version:
                        return version
        pack_path = path.with_suffix('.pck')
        if pack_path.is_file():
            with pack_path.open('rb') as stream:
                return _pack_version(stream, 0)
    except (OSError, struct.error):
        pass
    return None


def _atomic_write(path, content):
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
            temporary = Path(stream.name)
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def _state(target):
    root = Path(target.root_dir)
    directory = root / '.renpylens' / 'godot'
    return root / 'override.cfg', directory, directory / 'install.json'


def _without_block(content, manifest):
    if manifest:
        block = base64.b64decode(manifest['block'])
        if content.count(block) == 1:
            return content.replace(block, b'', 1)
    if BEGIN in content or END in content:
        raise ValueError('The RenpyLens block in override.cfg has been edited. Restore or remove that block before continuing.')
    return content


def _check_name(content):
    section = ''
    heading = b''
    for line in content.decode('utf-8-sig').splitlines():
        stripped = line.strip()
        if stripped.startswith('[') and stripped.endswith(']'):
            section = stripped[1:-1].strip()
            heading = stripped.encode('utf-8')
        elif section == 'autoload' and re.match(rf'"?{AUTOLOAD}"?\s*=', stripped):
            raise ValueError(f'override.cfg already defines an Autoload named {AUTOLOAD}.')
    return heading


def install(target, options, *, source=None):
    override, directory, manifest_path = _state(target)
    try:
        manifest = json.loads(manifest_path.read_text('utf-8')) if manifest_path.exists() else None
        content = override.read_bytes() if override.exists() else b''
        base = _without_block(content, manifest)
        heading = _check_name(base)
        script_path = directory / 'GodotBridge.gd'
        config_path = directory / 'session.json'
        if not manifest and any(path.exists() for path in (script_path, config_path)):
            raise ValueError('The Godot bridge directory contains files not owned by this installation.')
        if source is None:
            from i18n import resource_path
            legacy = getattr(target, 'engine_version', '').startswith('3.5.')
            source = resource_path('assets', 'GodotBridge3.gd' if legacy else 'GodotBridge.gd')
        script = Path(source).read_bytes()
        newline = b'\r\n' if b'\r\n' in base else b'\n'
        prefix = newline if base and not base.endswith(b'\n') else b''
        script_literal = json.dumps('*' + script_path.resolve().as_posix(), ensure_ascii=False)
        lines = [BEGIN, b'[autoload]', f'{AUTOLOAD}={script_literal}'.encode('utf-8')]
        # Appended user settings must retain the section that preceded our block.
        if heading and heading != b'[autoload]':
            lines.append(heading)
        block = prefix + newline.join((*lines, END, b''))
        state = {'version': 1, 'block': base64.b64encode(block).decode('ascii'),
                 'override_existed': manifest['override_existed'] if manifest else override.exists(),
                 'port': options.port, 'session_id': options.session_id}
        changes = {
            script_path: script,
            config_path: json.dumps({'port': options.port, 'session_id': options.session_id,
                'prefetch_count': getattr(options, 'prefetch_count', 10)}, ensure_ascii=False).encode('utf-8'),
            override: base + block,
            manifest_path: json.dumps(state, ensure_ascii=False, indent=2).encode('utf-8'),
        }
        previous = {path: path.read_bytes() if path.exists() else None for path in changes}
        directory.mkdir(parents=True, exist_ok=True)
        try:
            for path, data in changes.items():
                _atomic_write(path, data)
        except OSError:
            for path, data in previous.items():
                if data is None:
                    path.unlink(missing_ok=True)
                else:
                    _atomic_write(path, data)
            _remove_empty(directory)
            raise
        return True, 'Godot bridge installed'
    except (OSError, ValueError, KeyError) as error:
        return False, str(error)


def _remove_empty(directory):
    for path in (directory, directory.parent):
        try:
            path.rmdir()
        except OSError:
            break


def uninstall(target):
    override, directory, manifest_path = _state(target)
    if not manifest_path.exists():
        return True, 'Godot bridge removed'
    try:
        manifest = json.loads(manifest_path.read_text('utf-8'))
        content = override.read_bytes() if override.exists() else b''
        base = _without_block(content, manifest)
        from core.hook_transport import send_control
        send_control(manifest['port'], 'shutdown', {'session_id': manifest['session_id']})
        if base or manifest['override_existed']:
            _atomic_write(override, base)
        else:
            override.unlink(missing_ok=True)
        for name in ('GodotBridge.gd', 'session.json', 'install.json'):
            (directory / name).unlink(missing_ok=True)
        _remove_empty(directory)
        return True, 'Godot bridge removed'
    except (OSError, ValueError, KeyError) as error:
        return False, str(error)
