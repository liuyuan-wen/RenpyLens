# -*- coding: utf-8 -*-
"""Engine detection and installation adapters used by RenpyLens."""

from __future__ import annotations

import hashlib
import json
import os
import re
import uuid
from contextvars import ContextVar
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Callable
from managed_files import is_managed_file, managed_file

from renpylens_semantics.character_scan import static_name, static_profiles
from renpylens_sdk.native_guests import _game_transaction, _plan_guests, _plan_guest_removal
from injector import inject_hook as inject_renpy_hook
from injector import HookRemovalResult, remove_hook_result
from game_package import find_renpy_layout
from application_paths import application_data_dir
from flash_bridge import projector_version, install_flash_hook, uninstall_flash_hook
from rgss3.detection import detect as detect_rgss3, check_backend as check_rgss3_backend
from retouch_bridge import is_retouch_game, retouch_settings, check_backend as check_retouch_backend
from native_engines.detection import detect_native, check_backend as check_native_backend, NATIVE_ENGINES
from unity_bridge import detect_unity, has_adv_loader, check_backend as check_unity_backend
from unity_il2cpp_bridge import detect_unity_il2cpp
from majiro_bridge import detect_majiro, check_backend as check_majiro_backend
from native_engines.alice_legacy import detect_alice_legacy
from native_engines.gdi_text import detect_clickteam
from alice_legacy_bridge import check_backend as check_alice_legacy_backend
from gdi_text_bridge import check_backend as check_gdi_text_backend
from system39_bridge import check_backend as check_system39_backend
from native_engines.unreal import detect_unreal
from unreal_bridge import check_backend as check_unreal_backend
from native_engines.visual_novel import detect_visual_novel
from native_engines.onscripter import onscripter_pages
from native_engines import ENGINE_EXPERIMENTAL_CAPTURE, experimental_capture_enabled
from native_engines.script_engines import (detect as detect_script_engine, SCRIPT_ENGINES,
                                           check_backend as check_script_backend, has_system4_vm_cursor)
import yofu_bridge


ENGINE_RENPY = "renpy"
ENGINE_RPGMAKER_MV = "rpgmaker_mv"
ENGINE_RPGMAKER_MZ = "rpgmaker_mz"
ENGINE_RPGMAKER_VX_ACE = "rpgmaker_vx_ace"
ENGINE_FLASH = "flash_avm1"
ENGINE_RETOUCH = "retouch"
ENGINE_ARTEMIS = "artemis"
ENGINE_CATSYSTEM2 = "catsystem2"
ENGINE_UNITY_MONO = "unity_mono"
ENGINE_UNITY_IL2CPP = "unity_il2cpp"
ENGINE_MAJIRO = "majiro"
ENGINE_SYSTEM3_SDL = "system3_sdl"
ENGINE_XSYSTEM35 = "xsystem35"
ENGINE_SYSTEM39 = "system39"
ENGINE_CLICKTEAM = "clickteam"
ENGINE_UNREAL4 = "unreal4"
ENGINE_NSCRIPTER = "nscripter"
ENGINE_ONSCRIPTER = "onscripter"
ENGINE_YURIS = "yuris"
ENGINE_KIRIKIRI2 = "kirikiri2"
ENGINE_SYSTEM4 = "system4"
ENGINE_GODOT = "godot"

RPGMAKER_MARKER_BEGIN = "/* RENPYLENS_BRIDGE_BEGIN */"
RPGMAKER_MARKER_END = "/* RENPYLENS_BRIDGE_END */"
RPGMAKER_QOL_MARKER_BEGIN = "/* RPGMAKER_QOL_BEGIN */"
RPGMAKER_QOL_MARKER_END = "/* RPGMAKER_QOL_END */"
EDORIAM_QOL_MARKER_BEGIN = "/* EDORIAM_QOL_BEGIN */"
EDORIAM_QOL_MARKER_END = "/* EDORIAM_QOL_END */"
RPGMAKER_BRIDGE_NAME = "RenpyLensBridge"
RPGMAKER_STATE_DIR = ".renpylens"
RPGMAKER_MANIFEST = "install.json"


@dataclass(frozen=True)
class EngineCapabilities:
    realtime_text: bool = True
    speaker: bool = True
    choices: bool = True
    prefetch: bool = True
    offline_scan: bool = False
    runtime_scan: bool = False
    screen_text: bool = False
    native_history: bool = False


@dataclass(frozen=True)
class GameTarget:
    exe_path: str
    root_dir: str
    content_dir: str
    engine: str
    engine_version: str
    title: str
    cache_id: str
    capabilities: EngineCapabilities
    bundle_path: str = ""
    engine_name: str = ""

    @property
    def engine_label(self) -> str:
        label = self.engine_name or engine_adapter(self.engine).label
        return f"{label} {self.engine_version}".strip()


def _normalized_path(path: str) -> str:
    return os.path.normcase(os.path.normpath(os.path.abspath(path)))


def _cache_id(engine: str, exe_path: str, guest=()) -> str:
    identity = '\0'.join((engine, _normalized_path(exe_path), *guest)).encode('utf-8')
    return f"v2:{engine}:{hashlib.sha256(identity).hexdigest()[:24]}"


def _read_json(path: Path):
    with path.open("r", encoding="utf-8-sig") as handle:
        return json.load(handle)


def _rpgmaker_content_dir(exe_path: str) -> tuple[Path | None, str | None]:
    root = Path(exe_path).resolve().parent
    for content in (root, root / "www"):
        js_dir = content / "js"
        if (js_dir / "rmmz_core.js").is_file():
            return content, ENGINE_RPGMAKER_MZ
        if (js_dir / "rpg_core.js").is_file():
            return content, ENGINE_RPGMAKER_MV
    return None, None


def _engine_version(content_dir: Path, engine: str) -> str:
    core_name = "rmmz_core.js" if engine == ENGINE_RPGMAKER_MZ else "rpg_core.js"
    try:
        content = (content_dir / "js" / core_name).read_text(encoding="utf-8-sig", errors="ignore")
    except OSError:
        return ""
    match = re.search(r"RPGMAKER_VERSION(?:['\"]\]|\s*)\s*=\s*['\"]([^'\"]+)", content)
    return match.group(1).strip() if match else ""


def _game_title(content_dir: Path, exe_path: str) -> str:
    try:
        system = _read_json(content_dir / "data" / "System.json")
        title = str(system.get("gameTitle") or "").strip()
        if title:
            return title
    except (OSError, ValueError, TypeError):
        pass
    return Path(exe_path).stem or "Unknown Game"


def _target(exe_path, engine, *, content_dir=None, version="", title="", bundle_path=""):
    executable = Path(exe_path).resolve()
    return GameTarget(str(executable), str(executable.parent), str(content_dir or executable.parent),
                      engine, version, title or executable.stem, _cache_id(engine, str(executable)),
                      engine_adapter(engine).capabilities, bundle_path)


def _detect_renpy(path):
    layout = find_renpy_layout(path)
    if layout and os.path.isfile(layout.executable):
        return replace(_target(layout.executable, ENGINE_RENPY, content_dir=layout.content_dir,
                               title=layout.title, bundle_path=layout.bundle_path), root_dir=layout.root_dir)


def _detect_script(path):
    found = detect_script_engine(path)
    if found:
        engine, version, title = found
        target = _target(path, engine, version=version, title=title)
        if engine == ENGINE_KIRIKIRI2:
            return replace(target, engine_name='KiriKiri' if version.startswith('Z ') else 'KiriKiri 2')
        if engine == ENGINE_SYSTEM4 and has_system4_vm_cursor(path):
            return replace(target,capabilities=replace(target.capabilities,prefetch=True))
        if engine == ENGINE_CATSYSTEM2 and version == '2.6.1.74':
            return replace(target,capabilities=replace(target.capabilities,
                speaker=False,choices=False,prefetch=False,screen_text=True))
        return target


def _detect_unity(path):
    found = detect_unity(path)
    if found:
        data, version = found
        target = _target(path, ENGINE_UNITY_MONO, content_dir=data, version=version)
        managed = data / 'Managed'
        naninovel = any(assembly.name.casefold().endswith(('naninovel.runtime.dll', 'naninovel.dll'))
                        for assembly in managed.glob('*.dll'))
        return replace(target, capabilities=replace(target.capabilities, native_history=naninovel,
                                                    prefetch=naninovel or has_adv_loader(managed)))


def _detect_unity_il2cpp(path):
    found = detect_unity_il2cpp(path)
    if found:
        data, version = found
        target = _target(path, ENGINE_UNITY_IL2CPP, content_dir=data, version=version)
        return replace(target, capabilities=replace(target.capabilities, prefetch=False))


def _detect_majiro(path):
    found = detect_majiro(path)
    if found:
        root, version = found
        return _target(path, ENGINE_MAJIRO, content_dir=root, version=version)


def _detect_alice_legacy(path):
    found = detect_alice_legacy(path)
    if found:
        engine, root, version = found
        return _target(path, engine, content_dir=root, version=version)


def _detect_clickteam(path):
    found = detect_clickteam(path)
    if found:
        root, version = found
        return _target(path, ENGINE_CLICKTEAM, content_dir=root, version=version)


def _detect_unreal(path):
    found = detect_unreal(path)
    if found:
        player, project, version, title = found
        return _target(str(player), ENGINE_UNREAL4, content_dir=str(project), version=version, title=title)


def _detect_visual_novel(path):
    found = detect_visual_novel(path)
    if found:
        engine, version = found
        target = _target(path, engine, version=version)
        if engine == ENGINE_ONSCRIPTER and onscripter_pages(path):
            return replace(target,capabilities=replace(target.capabilities,prefetch=True))
        return target


def _detect_retouch(path):
    if is_retouch_game(path):
        title, _ = retouch_settings(str(Path(path).resolve()))
        return _target(path, ENGINE_RETOUCH, title=title)


def _detect_rgss3(path):
    found = detect_rgss3(path)
    if found:
        return _target(found.executable, ENGINE_RPGMAKER_VX_ACE, title=found.title)


def _detect_native(path):
    found = detect_native(path)
    if found:
        engine, version, title = found
        return _target(path, engine, version=version, title=title)


def _detect_rpgmaker(path):
    content, engine = _rpgmaker_content_dir(path)
    if content is not None and not _is_nwjs_helper(path):
        return _target(path, engine, content_dir=content, version=_engine_version(content, engine),
                       title=_game_title(content, path))


def _is_nwjs_helper(path):
    # The notification helper shares the game's resources but cannot launch it.
    # Use its embedded identity rather than its filename, which may be renamed.
    import pefile
    try:
        with pefile.PE(str(path), fast_load=True) as image:
            image.parse_data_directories(directories=[pefile.DIRECTORY_ENTRY['IMAGE_DIRECTORY_ENTRY_RESOURCE']])
            for group in getattr(image, 'FileInfo', []) or []:
                for info in group:
                    for table in getattr(info, 'StringTable', []):
                        fields = table.entries
                        if (fields.get(b'OriginalFilename', b'').lower() == b'notification_helper.exe'
                                or fields.get(b'InternalName', b'').lower() == b'notification_helper_exe'):
                            return True
    except (OSError, pefile.PEFormatError):
        pass
    return False


def _detect_flash(path):
    if projector_version(path) is not None:
        return _target(path, ENGINE_FLASH)


def _detect_godot(path):
    from godot_bridge import detect
    version = detect(path)
    if version:
        target = _target(path, ENGINE_GODOT, version=version)
        capabilities = replace(target.capabilities, prefetch=False)
        if version.startswith('3.5.'):
            capabilities = replace(capabilities, speaker=False, choices=False, runtime_scan=False)
        return replace(target, capabilities=capabilities)


def _detect_yofu(path):
    found = yofu_bridge.detect(path)
    if found:
        version, title = found
        return _target(path, yofu_bridge.ENGINE, version=version, title=title)


def detect_game(exe_path: str, disabled=()) -> GameTarget | None:
    if not exe_path:
        return None
    is_file = os.path.isfile(exe_path)
    known_engine = False
    for adapter in ENGINE_ADAPTERS.values():
        if adapter.detect is None or (not adapter.accepts_bundle and not is_file):
            continue
        target = adapter.detect(exe_path)
        if target:
            known_engine = True
            if target.engine not in disabled:
                return target
    if (is_file and not known_engine and ENGINE_EXPERIMENTAL_CAPTURE not in disabled
            and experimental_capture_enabled()):
        from native_engines.experimental_capture import profile_for

        if profile := profile_for(exe_path):
            return _experimental_target(exe_path, profile)
    return None


def is_supported_game(exe_path: str) -> bool:
    return detect_game(exe_path, disabled=(ENGINE_EXPERIMENTAL_CAPTURE,)) is not None


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _atomic_write(path, data):
    if isinstance(data, Path):
        # The game transaction already staged, verified and flushed this file.
        os.replace(data, path)
        return
    temporary = path.with_name(f'.{path.name}.renpylens-{uuid.uuid4().hex}.tmp')
    try:
        with temporary.open('xb') as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def _marked_blocks(text, begin, end, plugin):
    pattern = (r"^" + re.escape(begin) + r"\r?\n(\$plugins\.push\(([^\r\n]*)\);)\r?\n"
               + re.escape(end) + r"(?:\r?\n|$)")
    matches = list(re.finditer(pattern, text, re.MULTILINE))
    for match in matches:
        if json.loads(match[2]).get('name') != plugin:
            raise ValueError(f'Edited RPG Maker registration block: {begin}')
    # A malformed marker must never swallow neighbouring plugins.
    if len(matches) != len(re.findall('^' + re.escape(begin) + r'\r?$', text, re.MULTILINE)):
        raise ValueError(f'Incomplete RPG Maker registration block: {begin}')
    return matches


def _legacy_qol(text):
    matches = []
    for begin, end, plugin in ((RPGMAKER_QOL_MARKER_BEGIN, RPGMAKER_QOL_MARKER_END, 'RPGMakerQoL'),
                               (EDORIAM_QOL_MARKER_BEGIN, EDORIAM_QOL_MARKER_END, 'EdoriamQoL')):
        matches.extend(_marked_blocks(text, begin, end, plugin))
    return sorted(matches, key=lambda m: m.start(), reverse=True)


def _rpgmaker_parameters(
    socket_port: int,
    session_id: str,
    lookahead_limit: int = 0,
    native_root: str = '',
) -> dict[str, str]:
    return {
        "socketPort": str(int(socket_port)),
        "sessionId": str(session_id),
        "prefetchLimit": str(lookahead_limit),
        "protocolVersion": "2",
        "nativeRoot": native_root,
    }


def _render_plugin_registration(socket_port, session_id, lookahead_limit=0, native_root='') -> str:
    entry = {
        "name": RPGMAKER_BRIDGE_NAME,
        "status": True,
        "description": "RenpyLens runtime bridge.",
        "parameters": _rpgmaker_parameters(socket_port, session_id, lookahead_limit, native_root),
    }
    return (
        f"{RPGMAKER_MARKER_BEGIN}\n"
        f"$plugins.push({json.dumps(entry, ensure_ascii=False, separators=(',', ':'))});\n"
        f"{RPGMAKER_MARKER_END}\n"
    )


def _registry_clean(current, backup, manifest):
    # Decode without stripping the BOM so all unowned bytes round-trip.
    text = current.decode('utf-8')
    matches = _marked_blocks(text, RPGMAKER_MARKER_BEGIN, RPGMAKER_MARKER_END, RPGMAKER_BRIDGE_NAME)
    for match in reversed(matches):
        if manifest.get('registration_sha256') and _sha256(match[0].encode()) != manifest['registration_sha256']:
            raise ValueError('Edited RenpyLens registration in plugins.js')
        start = match.start()
        separator = manifest.get('separator', '')
        tail = text[match.end():]
        if separator and text[:start].endswith(separator) and (not tail or tail.startswith(('\r', '\n'))):
            start -= len(separator)
        text = text[:start] + text[match.end():]
    if backup is not None:
        # Legacy QoL entries were temporarily disabled during installation.
        # Restore them even if a mod edited the registry while we were active.
        original = backup.decode('utf-8')
        for block in reversed(_legacy_qol(original)):
            if block[0] not in text:
                anchor = original[:block.start()]
                if text.startswith(anchor):
                    text = anchor + block[0] + text[len(anchor):]
                else:
                    text += ('' if not text or text.endswith('\n') else '\n') + block[0]
    return text.encode('utf-8')


def _patch_registry(baseline, registration):
    text = baseline.decode('utf-8')
    for block in _legacy_qol(text):
        text = text[:block.start()] + text[block.end():]
    newline = '\r\n' if '\r\n' in text else '\n'
    separator = newline if text and not text.endswith(('\n', '\r')) else ''
    block = registration.replace('\n', newline)
    return (text + separator + block).encode(), dict(separator=separator, registration_sha256=_sha256(block.encode()))


def _package_without_startup(current, startup):
    text = current.decode('utf-8-sig')
    package = json.loads(text)
    if package.get('inject_js_end') != startup:
        return current
    # Locate the top-level member with the JSON decoder so strings and nested
    # objects with the same key retain their exact representation.
    decoder = json.JSONDecoder()
    cursor = text.index('{') + 1
    previous_comma = None
    while True:
        start = cursor + len(text[cursor:]) - len(text[cursor:].lstrip())
        key, end = decoder.raw_decode(text, start)
        value = text.index(':', end) + 1
        _, end = decoder.raw_decode(text, value + len(text[value:]) - len(text[value:].lstrip()))
        after = end + len(text[end:]) - len(text[end:].lstrip())
        if key == 'inject_js_end':
            if text[after] == ',':
                end = after + 1
            elif previous_comma is not None:
                start = previous_comma
            bom = b'\xef\xbb\xbf' if current.startswith(b'\xef\xbb\xbf') else b''
            return bom + (text[:start] + text[end:]).encode()
        previous_comma, cursor = after, after + 1


def _is_legacy_rpgmaker_bridge(data):
    """Whole-file ownership survives releases; registry edits remain separate."""
    if not data:
        return False
    if is_managed_file(data, 'rpgmaker-bridge'):
        return True
    normalized = data.replace(b'\r\n', b'\n')
    header = (
        b'/*:\n'
        b' * @plugindesc RenpyLens runtime text bridge for RPG Maker MV/MZ.\n'
        b' * @author RenpyLens\n'
    )
    if normalized.startswith(b'if (typeof window !== "undefined"'):
        prefix, separator, body = normalized.partition(header)
        if (separator and b'window.__renpyLensAttachParameters = ' in prefix
                and normalized.endswith(b'\n}\n')):
            normalized = header + body[:-3]
    return (normalized.startswith(header)
            and b'@help This file is installed and removed automatically by RenpyLens.' in normalized
            and normalized.rstrip(b'\n').endswith(b'})();'))


def _rpgmaker_files(tx, target, bridge, bridge_source):
    content = Path(target.content_dir)
    state = content / RPGMAKER_STATE_DIR
    manifest_path = state / RPGMAKER_MANIFEST
    raw = tx.read(manifest_path)
    manifest = json.loads(raw) if raw is not None else {}
    if raw is not None and not all(manifest.get(k) for k in ('bridge_sha256', 'original_sha256', 'patched_sha256')):
        raise ValueError(f'Unowned RPG Maker install manifest: {manifest_path}')
    registry = content/'js/plugins.js'
    if manifest.get('nwjs_startup') or (not registry.is_file() and (content/'js/plugins.bin').is_file()):
        registry = Path(target.root_dir)/'package.json'
    backup_path = state/(registry.name + '.original')
    backup = tx.read(backup_path)
    if not manifest and backup is not None and registry.name == 'plugins.js':
        # Releases before journaling could stop after the backup/bridge or
        # registration write. Reconstruct their exact patch before adopting it.
        current = tx.read(registry)
        official = Path(bridge_source).read_bytes()
        installed_bridge = tx.read(bridge)
        if current is not None and (installed_bridge == official or _is_legacy_rpgmaker_bridge(installed_bridge)):
            matches = _marked_blocks(current.decode('utf-8'), RPGMAKER_MARKER_BEGIN,
                                     RPGMAKER_MARKER_END, RPGMAKER_BRIDGE_NAME)
            candidate = backup
            if len(matches) == 1:
                registration = matches[0][0].replace('\r\n', '\n')
                candidate, _ = _patch_registry(backup, registration)
            if current == candidate:
                manifest = dict(original_sha256=_sha256(backup), patched_sha256=_sha256(current),
                                bridge_sha256=_sha256(installed_bridge))
    if backup is not None and _sha256(backup) != manifest.get('original_sha256'):
        raise ValueError(f'Unowned or edited registry backup: {backup_path}')
    return manifest_path, manifest, registry, backup_path, backup


def _registry_baseline(current, manifest, registry, backup):
    if backup is not None and _sha256(current) == manifest.get('patched_sha256'):
        if manifest.get('format') == 2 or current == backup:
            return backup
        # The old installer kept the first-ever backup even after merging a
        # subsequent mod edit on reinstall. Prove the original still generates
        # this registry before using the legacy backup verbatim.
        if registry.name == 'package.json':
            package = json.loads(backup.decode('utf-8-sig'))
            package['inject_js_end'] = manifest['nwjs_startup']
            legacy = (json.dumps(package, ensure_ascii=False, indent=4) + '\n').encode()
        else:
            blocks = _marked_blocks(current.decode('utf-8'), RPGMAKER_MARKER_BEGIN,
                                    RPGMAKER_MARKER_END, RPGMAKER_BRIDGE_NAME)
            legacy = _patch_registry(backup, blocks[0][0].replace('\r\n', '\n'))[0] if len(blocks) == 1 else None
        if legacy == current:
            return backup
    if registry.name == 'package.json':
        startup = manifest.get('nwjs_startup')
        return _package_without_startup(current, startup) if startup else current
    return _registry_clean(current, backup, manifest)


def _install_rpgmaker_bridge(target, bridge_source, socket_port, session_id, lookahead_limit=0, *, guest_sources=()):
    content = Path(target.content_dir)
    bridge = content/'js/plugins'/f'{RPGMAKER_BRIDGE_NAME}.js'
    try:
        with _game_transaction(content, 'install RPG Maker bridge') as tx:
            manifest_path, old, registry, backup_path, backup = _rpgmaker_files(tx, target, bridge, bridge_source)
            current = tx.read(registry)
            if current is None:
                raise ValueError(f'RPG Maker plugin registry not found: {registry}')
            baseline = _registry_baseline(current, old, registry, backup)
            bridge_bytes = Path(bridge_source).read_bytes()
            previous = tx.read(bridge)
            if (previous is not None and previous != bridge_bytes
                    and _sha256(previous) != old.get('bridge_sha256')
                    and not _is_legacy_rpgmaker_bridge(previous)):
                raise ValueError('RPG Maker bridge has unowned or edited content')
            if registry.name == 'package.json':
                package = json.loads(baseline.decode('utf-8-sig'))
                if (registry.parent/package.get('main', '')).resolve() != (content/'index.html').resolve():
                    raise ValueError('NW.js package does not start this RPG Maker entry page')
                if package.get('nodejs', True) is False:
                    raise ValueError('NW.js Node.js support is disabled')
                if 'inject_js_end' in package:
                    raise ValueError('NW.js startup script is already in use')
                startup = bridge.resolve().relative_to(registry.parent.resolve()).as_posix()
                end = baseline.rindex(b'}')
                patched = baseline[:end] + b',"inject_js_end":' + json.dumps(startup).encode() + baseline[end:]
                manifest = dict(nwjs_startup=startup)
                parameters = _rpgmaker_parameters(socket_port, session_id, lookahead_limit, str(content))
                start = ('if (typeof window !== "undefined" && typeof PluginManager !== "undefined" && '
                         'typeof Window_Message === "function") {\n'
                         f'window.__renpyLensAttachParameters = {json.dumps(parameters)};\n')
                bridge_bytes = start.encode() + bridge_bytes + b'\n}\n'
            else:
                registration = _render_plugin_registration(socket_port, session_id, lookahead_limit, str(content))
                patched, manifest = _patch_registry(baseline, registration)
            bridge_bytes = managed_file(bridge_bytes, 'rpgmaker-bridge', comment=b'//')
            # Backup is the latest pristine registry, including intervening mod
            # edits. Uninstall must never restore a stale first-install snapshot.
            tx.put(backup_path, baseline)
            _plan_guests(tx, guest_sources, content, 'nwjs-guest')
            tx.put(bridge, bridge_bytes)
            tx.entry(registry, patched, baseline)
            manifest.update(format=2, engine=target.engine, original_sha256=_sha256(baseline), patched_sha256=_sha256(patched),
                            bridge_sha256=_sha256(bridge_bytes), session_id=session_id)
            tx.put(manifest_path, json.dumps(manifest, ensure_ascii=False, indent=2).encode())
            tx.commit(_atomic_write)
        return True, f'Injected RPG Maker bridge: {bridge}'
    except Exception as exc:
        return False, f'Failed to install RPG Maker bridge: {exc}'


def _uninstall_rpgmaker_bridge(target: GameTarget) -> tuple[bool, str]:
    from application_paths import resource_path
    content = Path(target.content_dir)
    bridge = content/'js/plugins'/f'{RPGMAKER_BRIDGE_NAME}.js'
    try:
        with _game_transaction(content, 'remove RPG Maker bridge') as tx:
            manifest_path, manifest, registry, backup_path, backup = _rpgmaker_files(
                tx, target, bridge, resource_path('assets', 'RenpyLensBridge.js'))
            current = tx.read(registry)
            if current is not None:
                tx.put(registry, _registry_baseline(current, manifest, registry, backup))
            previous = tx.read(bridge)
            if previous is not None:
                if not (_is_legacy_rpgmaker_bridge(previous) or
                        _sha256(previous) == manifest.get('bridge_sha256')):
                    raise ValueError('RPG Maker bridge not fully removed: unowned file preserved: RenpyLensBridge.js')
                tx.put(bridge, None)
            _plan_guest_removal(tx, content)
            tx.put(backup_path, None)
            tx.put(manifest_path, None)
            tx.prune.add(tx.path(manifest_path.parent))
            tx.commit(_atomic_write)
        return True, 'RPG Maker bridge removed'
    except Exception as exc:
        return False, f'Failed to remove RPG Maker bridge: {exc}'


def _rpgmaker_launch_environment(target):
    with _game_transaction(target.content_dir, 'launch RPG Maker'):
        return None


def renpy_hook_directory(target: GameTarget) -> str:
    if target.bundle_path:
        identity = hashlib.sha256(target.cache_id.encode("utf-8")).hexdigest()[:24]
        return os.path.join(application_data_dir(), "bridges", identity)
    return target.content_dir


def _renpy_launch_environment(target: GameTarget) -> dict[str, str] | None:
    directory = renpy_hook_directory(target)
    with _game_transaction(directory, 'launch RenPy'):
        pass
    if not target.bundle_path:
        return None
    environment = os.environ.copy()
    previous = environment.get("RENPY_SEARCHPATH", "")
    environment["RENPY_SEARCHPATH"] = "::".join(filter(None, (previous, directory)))
    environment["RENPYLENS_KERNEL_PATH"] = os.path.join(directory, "_renpylens_semantics.zip")
    return environment


def install_hook(
    target: GameTarget,
    renpy_hook_source: str,
    rpgmaker_bridge_source: str,
    socket_port: int,
    session_id: str = "",
    prefetch_count: int = 10,
    lookahead_limit: int = 0,
    *, guest_sources=(),
) -> tuple[bool, str]:
    options = HookOptions(renpy_hook_source, rpgmaker_bridge_source, socket_port,
                          session_id or uuid.uuid4().hex, prefetch_count, lookahead_limit, tuple(guest_sources))
    return engine_adapter(target.engine).install(target, options)


def uninstall_hook(target: GameTarget) -> tuple[bool, str]:
    return engine_adapter(target.engine).uninstall(target)



_DYNAMIC_CODE_RE = re.compile(r"\\(V|N|P)\[(\d+)\]", re.IGNORECASE)
_FORMAT_CODE_RE = re.compile(
    r"\\(?:C|I|FS|PX|PY|OW|OC|SE|SP|SM|SA)\[[^\]]*\]",
    re.IGNORECASE,
)
_TIMING_CODE_RE = re.compile(r"\\[.\\|!><^{}]")


def normalize_rpgmaker_text(text: str) -> str:
    value = str(text or "").replace("\r\n", "\n").replace("\r", "\n")
    value = re.sub(r"<br\s*/?>", "\n", value, flags=re.IGNORECASE)
    value = _DYNAMIC_CODE_RE.sub(
        lambda match: f"⟦RL_{match.group(1).upper()}_{int(match.group(2))}⟧",
        value,
    )
    value = re.sub(r"\\G\b", "⟦RL_G⟧", value, flags=re.IGNORECASE)
    value = _FORMAT_CODE_RE.sub("", value)
    value = _TIMING_CODE_RE.sub("", value)
    value = re.sub(r"<\/?(?:WordWrap|CENTER|LEFT|RIGHT|TOP|MIDDLE|BOTTOM)>", "", value, flags=re.IGNORECASE)
    return re.sub(r"[ \t]+\n", "\n", value).strip()


_RPGMAKER_ACTOR = re.compile(r"\\N\[(\d+)\]", flags=re.IGNORECASE)


def _rpgmaker_actors(data_dir: Path, check=lambda: None) -> dict[int, str]:
    path = data_dir / "Actors.json"
    if not path.is_file():
        return {}
    result = {}
    for actor in _read_json(path) or []:
        check()
        if not isinstance(actor, dict):
            continue
        identity = actor.get("id")
        if isinstance(identity, str) and identity.strip().isdecimal():
            identity = int(identity)
        if type(identity) is int and identity > 0:
            name = actor.get("name")
            result[identity] = name.strip() if isinstance(name, str) else ""
    return result


def _rpgmaker_actor_identity(actor_id: int) -> str:
    return f"rpgmaker:actor:{actor_id}"


def _extract_speaker(text: str, actors: dict[int, str], native_speaker: str = "") -> tuple[str, str, str]:
    value = str(text or "")
    speaker = str(native_speaker or "").strip()
    actor = _RPGMAKER_ACTOR.fullmatch(speaker)
    bracket = re.match(r"^\s*【([^】\r\n]{1,80})】\s*", value)
    if not speaker and bracket:
        speaker = bracket.group(1).strip()
        value = value[bracket.end():]
    actor_prefix = re.match(r"^\s*\\N\[(\d+)\]\s*[:：]\s*", value, flags=re.IGNORECASE)
    if not speaker and actor_prefix:
        actor = actor_prefix
        speaker = f"Actor {actor_prefix.group(1)}"
        value = value[actor_prefix.end():]
    name_box = re.match(r"^\s*\\(?:N|N[1-5]|NC|NR)<([^>]+)>\s*", value, flags=re.IGNORECASE)
    if not speaker and name_box:
        speaker = name_box.group(1).strip()
        actor = _RPGMAKER_ACTOR.fullmatch(speaker)
        value = value[name_box.end():]
    actor_id = int(actor.group(1)) if actor else 0
    if actor_id in actors:
        name = actors[actor_id]
        return name, value, _rpgmaker_actor_identity(actor_id) if name else ""
    return speaker, value, ""


def _iter_event_lists(data_dir: Path):
    for path in sorted(data_dir.glob("Map*.json")):
        if not re.fullmatch(r"Map\d+\.json", path.name, flags=re.IGNORECASE):
            continue
        data = _read_json(path)
        if not isinstance(data, dict):
            continue
        for event in data.get("events", []) or []:
            if not event:
                continue
            for page in event.get("pages", []) or []:
                yield path.name, page.get("list", []) or []

    common_path = data_dir / "CommonEvents.json"
    if common_path.is_file():
        for event in _read_json(common_path) or []:
            if event:
                yield common_path.name, event.get("list", []) or []

    troops_path = data_dir / "Troops.json"
    if troops_path.is_file():
        for troop in _read_json(troops_path) or []:
            if not troop:
                continue
            for page in troop.get("pages", []) or []:
                yield troops_path.name, page.get("list", []) or []


def scan_rpgmaker_game(
    target: GameTarget,
    on_chunk: Callable[[list[dict]], None] | None = None,
    cancel_requested: Callable[[], bool] | None = None,
    collect: bool = True,
) -> list[dict]:
    data_dir = Path(target.content_dir) / "data"
    actors = _rpgmaker_actors(data_dir)

    if collect:
        results = {}
    else:
        from core.snapshots import TextSnapshot
        results = TextSnapshot()
    chunk: list[dict] = []

    def add(source: str, entry_type: str, speaker: str = "", character_id: str = ""):
        source = normalize_rpgmaker_text(source)
        if not source or source in results:
            return
        item = {"source": source, "entry_type": entry_type, "speaker": str(speaker or "").strip()}
        if character_id:
            item["character_id"] = character_id
        results[source] = item
        chunk.append(item)
        if on_chunk and len(chunk) >= 200:
            on_chunk(list(chunk))
            chunk.clear()

    try:
        for filename, commands in _iter_event_lists(data_dir):
            if cancel_requested and cancel_requested():
                return list(results.values()) if collect else []
            index = 0
            while index < len(commands):
                if cancel_requested and cancel_requested():
                    return list(results.values()) if collect else []
                command = commands[index] or {}
                code = int(command.get("code") or 0)
                params = command.get("parameters") or []
                if code == 101:
                    native_speaker = str(params[4] or "") if len(params) >= 5 else ""
                    lines = []
                    cursor = index + 1
                    while cursor < len(commands) and int((commands[cursor] or {}).get("code") or 0) == 401:
                        line_params = (commands[cursor] or {}).get("parameters") or []
                        lines.append(str(line_params[0] if line_params else ""))
                        cursor += 1
                    speaker, text, character_id = _extract_speaker("\n".join(lines), actors, native_speaker)
                    add(text, "dialogue", normalize_rpgmaker_text(speaker), character_id)
                    index = cursor
                    continue
                if code == 102 and params and isinstance(params[0], list):
                    for choice in params[0]:
                        add(str(choice or ""), "choice")
                if code == 105:
                    lines = []
                    cursor = index + 1
                    while cursor < len(commands) and int((commands[cursor] or {}).get("code") or 0) == 405:
                        line_params = (commands[cursor] or {}).get("parameters") or []
                        lines.append(str(line_params[0] if line_params else ""))
                        cursor += 1
                    add("\n".join(lines), "dialogue")
                    index = cursor
                    continue
                index += 1

        if on_chunk and chunk:
            on_chunk(list(chunk))
        if collect:
            return list(results.values())
        return []
    finally:
        if not collect:
            results.close()



@dataclass(frozen=True)
class HookOptions:
    renpy_source: str
    rpgmaker_source: str
    port: int
    session_id: str
    prefetch_count: int
    lookahead_limit: int = 0
    # Host-resolved resources never cross the engine service's public JSON API.
    guest_sources: tuple = ()


@dataclass(frozen=True)
class EngineAdapter:
    label: str
    capabilities: EngineCapabilities
    detect: Callable | None
    install: Callable
    uninstall: Callable
    scan: Callable | None = None
    bridge_factory: Callable | None = None
    attach: Callable | None = None
    launch_environment: Callable = lambda target: None
    accepts_bundle: bool = False
    legacy_cache: bool = False
    character_scan: Callable | None = None
    session_identity: bool = True
    reading_snapshot: bool = False
    attach_requires_restart: bool = False
    install_before_attach: bool = False
    pending_launch_is_attached: bool = False
    bridge_prefetch: bool = False
    prefetch_provider: Callable | None = None
    hook_startup_timeout: float = 0


# The synchronous engines service serializes only (ok, message). Keep the
# richer result local to this call without changing that wire contract.
_removal_result_sink = ContextVar('hook_removal_result_sink', default=None)


def uninstall_hook_result(adapter, target) -> HookRemovalResult:
    results = []
    token = _removal_result_sink.set(results.append)
    try:
        ok, message = adapter.uninstall(target)
    finally:
        _removal_result_sink.reset(token)
    if results:
        return results[0]
    return HookRemovalResult('removed' if ok else 'failed', message)


def _uninstall_renpy(target):
    result = remove_hook_result(target.exe_path, install_dir=renpy_hook_directory(target))
    sink = _removal_result_sink.get()
    if sink is not None:
        sink(result)
    return result.as_tuple()


def _install_renpy(target, options):
    kwargs = {'install_dir': renpy_hook_directory(target)} if target.bundle_path else {}
    if options.guest_sources: kwargs['guest_sources'] = options.guest_sources
    return inject_renpy_hook(target.exe_path, options.renpy_source, options.port, **kwargs)


def _install_rpgmaker(target, options):
    return _install_rpgmaker_bridge(target, options.rpgmaker_source, options.port, options.session_id,
                                   options.lookahead_limit, guest_sources=options.guest_sources)


def _install_godot(target, options):
    from godot_bridge import install
    return install(target, options)


def _uninstall_godot(target):
    from godot_bridge import uninstall
    return uninstall(target)


def _remove_runtime_bridge(target):
    return True, f"{target.engine_label} bridge removed"


def _attach_renpy(target, options, pid):
    from renpy_attach import attach_running_game
    return attach_running_game(target, options.port, **({'pid': pid} if pid is not None else {}))


def _attach_rpgmaker(target, options, pid):
    from rpgmaker_attach import attach_running_game
    return attach_running_game(target, {
        'socketPort': str(options.port), 'sessionId': options.session_id,
        'prefetchLimit': str(options.lookahead_limit),
    }, guest_sources=options.guest_sources, **({'pid': pid} if pid is not None else {}))


def _character_scan_check():
    from renpylens_sdk.contracts import call_cancelled, ServiceError
    cancelled = call_cancelled.get()
    if cancelled and cancelled.is_set():
        raise ServiceError("CANCELLED", "Character scan cancelled")


def _scan_characters(target, *, names_policy=None):
    from renpy_character_extractor import scan_character_profiles
    plans = scan_character_profiles(target.content_dir, check=_character_scan_check, names_policy=names_policy)
    return static_profiles(plans, renpy=True, source_bindings=True)


def _scan_rpgmaker_characters(target, *, names_policy=None):
    _character_scan_check()
    actors = _rpgmaker_actors(Path(target.content_dir) / "data", _character_scan_check)
    return static_profiles(dict(character_id=_rpgmaker_actor_identity(actor_id), who=name)
                           for actor_id, name in actors.items())


def _scan_rgss3_characters(target, *, names_policy=None):
    from rgss3.scanner import actor_profiles
    return static_profiles(actor_profiles(target.exe_path, _character_scan_check))


def _stable_character_profiles(rows):
    def candidates():
        for row in rows:
            _character_scan_check()
            identity = row.get('character_id')
            if identity and not re.search(r'[{}⟦⟧]', identity):
                yield dict(character_id=identity, who=row.get('speaker'))
    return static_profiles(candidates())


def _scan_native_characters(target, *, names_policy=None):
    from native_engines.bridge import script_index

    index = script_index(target.exe_path, target.engine, _character_scan_check)
    profiles = _stable_character_profiles(index.scan(_character_scan_check))
    index.store.validate_revision()
    return profiles


def _scan_script_characters(target, *, names_policy=None):
    from native_engines.script_engines import script_index
    index = script_index(target.exe_path, target.engine, _character_scan_check)
    return _stable_character_profiles(index.scan())


def _scan_yofu_characters(target, *, names_policy=None):
    from renpylens_sdk.names import character_key

    # The live DSL bridge reports trimmed raw speaker text and no actor ID.
    names = {}
    def collect(rows):
        for row in rows:
            name = static_name(row.get('speaker'))
            if name:
                names[name] = dict(character_id=character_key('', name), who=name)
    yofu_bridge.scan(target, collect, _character_scan_check, lambda:False, lambda *args:None)
    return list(names.values())


def _scan_script(target, receive, check, cancelled, progress):
    from native_engines.script_engines import scan
    for row in scan(target.exe_path, target.engine, check, progress):
        receive([row])


def _scan_native(target, receive, check, cancelled, progress):
    from native_engines.bridge import script_index
    for row in script_index(target.exe_path, target.engine, check).scan(check):
        check()
        receive([row])


def _scan_rgss3(target, receive, check, cancelled, progress):
    from rgss3.scanner import scan
    scan(target.exe_path, on_chunk=receive, cancel_requested=cancelled, collect=False, progress=progress)


def _scan_rpgmaker(target, receive, check, cancelled, progress):
    scan_rpgmaker_game(target, on_chunk=receive, cancel_requested=cancelled, collect=False)


def _scan_flash(target, receive, check, cancelled, progress):
    from flash_text import FlashTextIndex
    receive({'source': text, 'entry_type': 'dialogue', 'speaker': ''}
            for text in FlashTextIndex(target.exe_path).all_texts())


def _flash_prefetch(target, count, *, policy=None):
    from flash_text import FlashTextIndex
    index = FlashTextIndex(target.exe_path, policy=policy)
    return lambda message: index.lookahead(message['current_segment']['source'],
        int(message.get('frame') or 0), policy.call('sizes', {'count':count()})['lookahead']) if policy and policy.available else []


def _retouch_bridge(target, session_id, receive, count):
    from retouch_bridge import RetouchBridge
    from i18n import resource_path
    return RetouchBridge(session_id, resource_path('assets', 'RetouchBridge.js'), receive)


def _unity_bridge(target, session_id, receive, count):
    from unity_bridge import UnityBridge
    from i18n import resource_path
    return UnityBridge(session_id, resource_path('assets', 'UnityMonoBridge.js'), receive, count)


def _unity_il2cpp_bridge(target, session_id, receive, count):
    from unity_il2cpp_bridge import UnityIl2CppBridge
    from i18n import resource_path
    return UnityIl2CppBridge(session_id, resource_path('assets', 'UnityIl2CppBridge.js'), receive, count)


def _majiro_bridge(target, session_id, receive, count):
    from majiro_bridge import MajiroBridge
    from i18n import resource_path
    return MajiroBridge(session_id, resource_path('assets', 'MajiroBridge.js'), receive, count)


def _alice_legacy_bridge(target, session_id, receive, count):
    from alice_legacy_bridge import AliceLegacyBridge
    from i18n import resource_path
    return AliceLegacyBridge(session_id, resource_path('assets', 'AliceLegacyBridge.js'), receive, target.engine, count)


def _gdi_text_bridge(target, session_id, receive, count):
    from gdi_text_bridge import GdiTextBridge
    from i18n import resource_path
    return GdiTextBridge(session_id, resource_path('assets', 'GdiTextBridge.js'), receive, target.engine)


def _system39_bridge(target, session_id, receive, count):
    from system39_bridge import System39Bridge
    from i18n import resource_path
    return System39Bridge(session_id, resource_path('assets', 'System39Bridge.js'), receive, prefetch_count=count)


def _unreal_bridge(target, session_id, receive, count):
    from unreal_bridge import UnrealBridge
    from i18n import resource_path
    return UnrealBridge(session_id, resource_path('assets', 'UnrealBridge.js'), receive, count)


def _visual_novel_bridge(target, session_id, receive, count):
    from visual_novel_bridge import VisualNovelBridge
    from i18n import resource_path
    asset = 'OnscripterBridge.js' if target.engine == ENGINE_ONSCRIPTER else 'VisualNovelGdiBridge.js'
    return VisualNovelBridge(session_id, resource_path('assets', asset), receive, target.engine, count)


def _rgss3_bridge(target, session_id, receive, count):
    from rgss3.bridge import RGSS3Bridge
    from i18n import resource_path
    return RGSS3Bridge(session_id, resource_path('assets', 'RGSS3Bridge.js'), receive, count)


def _native_bridge(asset):
    def create(target, session_id, receive, count):
        from native_engines.bridge import NativeBridge
        from i18n import resource_path
        return NativeBridge(session_id, resource_path('assets', asset), receive, target.engine, count)
    return create


def _script_bridge(asset):
    def create(target, session_id, receive, count):
        from native_engines.script_engines import ScriptEngineBridge
        from i18n import resource_path
        return ScriptEngineBridge(session_id, resource_path('assets', asset), receive, target.engine, count)
    return create


# The settings list and detection share this order. Family detectors run only once.
ENGINE_ADAPTERS = {
    ENGINE_RENPY: EngineAdapter("Ren'Py", EngineCapabilities(runtime_scan=True, native_history=True), _detect_renpy,
        _install_renpy, _uninstall_renpy,
        attach=_attach_renpy, launch_environment=_renpy_launch_environment, accepts_bundle=True,
        legacy_cache=True, character_scan=_scan_characters, session_identity=False,
        reading_snapshot=True, install_before_attach=True, pending_launch_is_attached=True),
    ENGINE_RPGMAKER_MV: EngineAdapter('RPG Maker MV', EngineCapabilities(offline_scan=True), _detect_rpgmaker,
        _install_rpgmaker, _uninstall_rpgmaker_bridge, scan=_scan_rpgmaker, attach=_attach_rpgmaker,
        character_scan=_scan_rpgmaker_characters, launch_environment=_rpgmaker_launch_environment),
    ENGINE_RPGMAKER_MZ: EngineAdapter('RPG Maker MZ', EngineCapabilities(offline_scan=True), None,
        _install_rpgmaker, _uninstall_rpgmaker_bridge, scan=_scan_rpgmaker, attach=_attach_rpgmaker,
        character_scan=_scan_rpgmaker_characters, launch_environment=_rpgmaker_launch_environment),
    ENGINE_RPGMAKER_VX_ACE: EngineAdapter('RPG Maker VX Ace (RGSS3)', EngineCapabilities(offline_scan=True),
        _detect_rgss3, lambda t, o: check_rgss3_backend(), _remove_runtime_bridge,
        scan=_scan_rgss3, bridge_factory=_rgss3_bridge, attach_requires_restart=True, bridge_prefetch=True,
        character_scan=_scan_rgss3_characters),
    ENGINE_UNITY_IL2CPP: EngineAdapter('Unity (IL2CPP)', EngineCapabilities(screen_text=True),
        _detect_unity_il2cpp, lambda t, o: check_unity_backend(), _remove_runtime_bridge,
        bridge_factory=_unity_il2cpp_bridge, bridge_prefetch=True),
    ENGINE_UNITY_MONO: EngineAdapter('Unity (Mono)', EngineCapabilities(prefetch=False, screen_text=True),
        _detect_unity, lambda t, o: check_unity_backend(), _remove_runtime_bridge,
        bridge_factory=_unity_bridge, bridge_prefetch=True),
    yofu_bridge.ENGINE: EngineAdapter('YOFU', EngineCapabilities(offline_scan=True), _detect_yofu,
        yofu_bridge.install, yofu_bridge.uninstall, scan=yofu_bridge.scan,
        bridge_factory=yofu_bridge.Bridge, bridge_prefetch=True, hook_startup_timeout=20,
        character_scan=_scan_yofu_characters),
    ENGINE_GODOT: EngineAdapter('Godot', EngineCapabilities(runtime_scan=True, screen_text=True),
        _detect_godot, _install_godot, _uninstall_godot, hook_startup_timeout=20),
    ENGINE_KIRIKIRI2: EngineAdapter('KiriKiri 2 / Z', EngineCapabilities(offline_scan=True, native_history=True),
        _detect_script, lambda t, o: check_script_backend(t.engine), _remove_runtime_bridge,
        scan=_scan_script, bridge_factory=_script_bridge('KiriKiri2Bridge.js'), bridge_prefetch=True,
        character_scan=_scan_script_characters),
    ENGINE_SYSTEM4: EngineAdapter('AliceSoft System 4.x', EngineCapabilities(offline_scan=True, prefetch=False, screen_text=True),
        None, lambda t, o: check_script_backend(t.engine), _remove_runtime_bridge,
        scan=_scan_script, bridge_factory=_script_bridge('System4Bridge.js'), bridge_prefetch=True,
        character_scan=_scan_script_characters),
    ENGINE_SYSTEM3_SDL: EngineAdapter('AliceSoft System3 SDL', EngineCapabilities(speaker=False, choices=False, prefetch=False, screen_text=True),
        _detect_alice_legacy, lambda t, o: check_alice_legacy_backend(), _remove_runtime_bridge, bridge_factory=_alice_legacy_bridge,
        bridge_prefetch=True),
    ENGINE_XSYSTEM35: EngineAdapter('AliceSoft xsystem35', EngineCapabilities(speaker=False, choices=False, prefetch=False, screen_text=True),
        None, lambda t, o: check_alice_legacy_backend(), _remove_runtime_bridge, bridge_factory=_alice_legacy_bridge,
        bridge_prefetch=True),
    ENGINE_SYSTEM39: EngineAdapter('AliceSoft System3.9', EngineCapabilities(speaker=False, choices=False, prefetch=False, screen_text=True),
        None, lambda t, o: check_system39_backend(), _remove_runtime_bridge, bridge_factory=_system39_bridge,
        bridge_prefetch=True),
    ENGINE_CLICKTEAM: EngineAdapter('Clickteam', EngineCapabilities(speaker=False, choices=False, prefetch=False, screen_text=True),
        _detect_clickteam, lambda t, o: check_gdi_text_backend(), _remove_runtime_bridge, bridge_factory=_gdi_text_bridge),
    ENGINE_UNREAL4: EngineAdapter('Unreal Engine 4', EngineCapabilities(speaker=False, choices=False, prefetch=False, screen_text=True),
        _detect_unreal, lambda t, o: check_unreal_backend(), _remove_runtime_bridge, bridge_factory=_unreal_bridge,
        bridge_prefetch=True),
    ENGINE_NSCRIPTER: EngineAdapter('NScripter', EngineCapabilities(speaker=False, choices=False, prefetch=False, screen_text=True),
        _detect_visual_novel, lambda t, o: check_gdi_text_backend(), _remove_runtime_bridge, bridge_factory=_visual_novel_bridge,
        bridge_prefetch=True),
    ENGINE_ONSCRIPTER: EngineAdapter('ONScripter', EngineCapabilities(speaker=False, choices=False, prefetch=False, screen_text=True),
        None, lambda t, o: check_gdi_text_backend(), _remove_runtime_bridge, bridge_factory=_visual_novel_bridge, bridge_prefetch=True),
    ENGINE_YURIS: EngineAdapter('YU-RIS', EngineCapabilities(speaker=False, choices=False, prefetch=False, screen_text=True),
        None, lambda t, o: check_gdi_text_backend(), _remove_runtime_bridge, bridge_factory=_visual_novel_bridge,
        bridge_prefetch=True),
    ENGINE_MAJIRO: EngineAdapter('Majiro', EngineCapabilities(speaker=False, choices=False, prefetch=False, screen_text=True),
        _detect_majiro, lambda t, o: check_majiro_backend(), _remove_runtime_bridge, bridge_factory=_majiro_bridge,
        bridge_prefetch=True),
    ENGINE_RETOUCH: EngineAdapter('ExHIBIT (Retouch)', EngineCapabilities(choices=False, prefetch=False),
        _detect_retouch, lambda t, o: check_retouch_backend(), _remove_runtime_bridge, bridge_factory=_retouch_bridge),
    ENGINE_ARTEMIS: EngineAdapter('Artemis', EngineCapabilities(offline_scan=True), _detect_native,
        lambda t, o: check_native_backend(t.engine), _remove_runtime_bridge,
        scan=_scan_native, bridge_factory=_native_bridge('ArtemisBridge.js'), bridge_prefetch=True,
        character_scan=_scan_native_characters),
    ENGINE_CATSYSTEM2: EngineAdapter('CatSystem2', EngineCapabilities(offline_scan=True), None,
        lambda t, o: check_native_backend(t.engine), _remove_runtime_bridge,
        scan=_scan_native, bridge_factory=_native_bridge('CatSystem2Bridge.js'), bridge_prefetch=True,
        character_scan=_scan_native_characters),
    ENGINE_FLASH: EngineAdapter('Flash (AS1/AS2)',
        EngineCapabilities(speaker=False, choices=False, offline_scan=True, screen_text=True), _detect_flash,
        lambda t, o: install_flash_hook(t.exe_path, o.port, o.session_id),
        lambda t: uninstall_flash_hook(t.exe_path), scan=_scan_flash, prefetch_provider=_flash_prefetch),
}


FRIDA_ENGINES = {key for key, adapter in ENGINE_ADAPTERS.items()
                 if adapter.bridge_factory and key != yofu_bridge.ENGINE}


def _experimental_target(executable, profile):
    target = _target(executable, ENGINE_EXPERIMENTAL_CAPTURE, version=profile.engine)
    if title := profile.emulator:
        target = replace(target, cache_id=_cache_id(target.engine, target.exe_path,
                                                   (title.family, title.game_id, title.version)))
    return target


def _selected_experimental_profile(target):
    if not experimental_capture_enabled():
        return None
    from native_engines.experimental_capture import profile_for

    profile = profile_for(target.exe_path)
    if profile and _experimental_target(target.exe_path, profile).cache_id == target.cache_id:
        return profile
    return None


def _install_experimental_capture(target, _options):
    if _selected_experimental_profile(target):
        return True, 'Experimental text capture configured'
    return False, 'The selected game no longer matches the experimental capture profile'


def _experimental_bridge(target, session_id, receive, _prefetch):
    profile = _selected_experimental_profile(target)
    if not profile:
        raise ValueError('The selected game no longer matches the experimental capture profile')
    from native_engines.experimental_capture import (ExperimentalLightVNBridge, ExperimentalLunaBridge,
                                                      ExperimentalMkxpZBridge, ExperimentalSuika2Bridge)
    if profile.backend == 'lightvn':
        return ExperimentalLightVNBridge(session_id, receive)
    if profile.backend == 'mkxpz':
        return ExperimentalMkxpZBridge(session_id, receive)
    if profile.backend == 'suika2':
        return ExperimentalSuika2Bridge(session_id, receive)
    return ExperimentalLunaBridge(session_id, receive, profile.runtime_dir, profile.source,
                                  emulator=profile.emulator, embed=profile.embed)


_EXPERIMENTAL_ADAPTER = EngineAdapter(
    'Experimental text capture',
    EngineCapabilities(speaker=False, choices=False, prefetch=False, screen_text=True),
    None, _install_experimental_capture, _remove_runtime_bridge, bridge_factory=_experimental_bridge,
)


def engine_adapter(engine: str) -> EngineAdapter:
    if engine == ENGINE_EXPERIMENTAL_CAPTURE:
        return _EXPERIMENTAL_ADAPTER
    return ENGINE_ADAPTERS[engine]


def game_launch_environment(target: GameTarget) -> dict[str, str] | None:
    return engine_adapter(target.engine).launch_environment(target)
