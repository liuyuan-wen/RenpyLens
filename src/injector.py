# -*- coding: utf-8 -*-
"""Hook injection helpers for Ren'Py games."""

from __future__ import annotations

import os
import base64
import io
import json
import ast
import pickletools
import re
from pathlib import Path
from contextlib import contextmanager, nullcontext
from contextvars import ContextVar
from dataclasses import dataclass
from typing import Literal
import hashlib
import struct
import subprocess
import shlex
import tempfile
import textwrap
import time
import zipfile
import zlib
from managed_files import is_managed_file, managed_file


_HOOK_FILE_PREFIX = "_translator_hook"
_HOOK_FILE_EXTENSIONS = {".rpy", ".rpyc"}
_SEMANTICS_ARCHIVE_NAME = "_renpylens_semantics.zip"
_SEMANTICS_MARKER = "RenpyLens Semantic Kernel\n"
_process_snapshot = ContextVar('game_process_snapshot', default=None)


@contextmanager
def _game_process_snapshot():
    """One lazy OS snapshot for a batch preflight, never a mutation permit."""
    token = _process_snapshot.set({'entries': None, 'images': {}})
    try:
        yield
    finally:
        _process_snapshot.reset(token)


from renpylens_sdk.native_guests import (
    _UnownedGuestDirectory, _digest, _game_transaction, _plan_guests, _plan_guest_removal,
)
from game_package import GameLaunchSpec, find_renpy_layout, resolve_game_launch
from process_runtime import ProcessEntry as _ProcessEntry
from process_runtime import process_entries, process_executable_path


def _normalize_path(path: str) -> str:
    return os.path.normcase(os.path.normpath(os.path.abspath(path)))


def _is_within_dir(path: str, root: str) -> bool:
    path = _normalize_path(path)
    root = _normalize_path(root)
    try:
        return os.path.commonpath([path, root]) == root
    except ValueError:
        return False


def _iter_process_entries() -> list[_ProcessEntry]:
    return process_entries()


def _query_process_image_path(pid: int) -> str | None:
    return process_executable_path(pid) or None


def running_game_pids(exe_path: str) -> list[int]:
    """Match an executable, including Ren'Py's bundled interpreter launchers."""
    if not exe_path:
        return []
    target_path = _normalize_path(exe_path)
    expected_name = os.path.basename(target_path).lower()
    layout = find_renpy_layout(exe_path)
    runtime_dir = os.path.join(layout.root_dir, "lib") if layout else None
    names = {expected_name}
    if layout:
        names.update({"python", "pythonw", "python.exe", "pythonw.exe"})
        if expected_name.endswith(".sh"):
            names.add(expected_name[:-3])
    snapshot = _process_snapshot.get()
    if snapshot is None:
        entries = _iter_process_entries()
    else:
        if snapshot['entries'] is None:
            snapshot['entries'] = _iter_process_entries()
        entries = snapshot['entries']
    matched = set()
    for entry in entries:
        if entry.name.lower() not in names:
            continue
        if snapshot is None:
            path = _query_process_image_path(entry.pid)
        else:
            if entry.pid not in snapshot['images']:
                snapshot['images'][entry.pid] = _query_process_image_path(entry.pid)
            path = snapshot['images'][entry.pid]
        if path == target_path or (runtime_dir and path and _is_within_dir(path, runtime_dir)):
            matched.add(entry.pid)
    # A launcher and its interpreter are one game instance. Prefer the child
    # containing Python, while retaining separate instances for explicit refusal.
    parents = {entry.pid: entry.ppid for entry in entries}
    ancestors = set()
    for pid in matched:
        seen = {pid}
        while (pid := parents.get(pid)) and pid not in seen:
            seen.add(pid)
            ancestors.add(pid)
    return sorted(matched - ancestors)


def is_game_running(exe_path: str) -> bool:
    return bool(running_game_pids(exe_path))


class GameLaunchHandle:
    """Track a launched game and keep wrapper-spawned children alive logically."""

    def __init__(self, process: subprocess.Popen, exe_path: str):
        self._process = process
        self._root_pid = int(process.pid)
        self._root_returncode: int | None = None
        self._launch_started_at = time.monotonic()
        self._tracked_pids = {self._root_pid}
        self._game_root = _normalize_path(os.path.dirname(exe_path))
        self._expected_exe_name = os.path.basename(exe_path).lower()

    @property
    def pid(self) -> int:
        return self._root_pid

    def _collect_game_descendants(self) -> set[int]:
        entries = _iter_process_entries()
        if not entries:
            return set()

        children_by_parent: dict[int, list[_ProcessEntry]] = {}
        for entry in entries:
            children_by_parent.setdefault(entry.ppid, []).append(entry)

        live_pids = {entry.pid for entry in entries}
        descendants = {pid for pid in self._tracked_pids if pid in live_pids and pid != self._root_pid}
        queue = [pid for pid in self._tracked_pids if pid in live_pids or pid == self._root_pid]
        path_cache: dict[int, str | None] = {}

        while queue:
            parent_pid = queue.pop()
            for child in children_by_parent.get(parent_pid, []):
                if child.pid in descendants:
                    continue

                image_path = path_cache.get(child.pid)
                if image_path is None:
                    image_path = _query_process_image_path(child.pid)
                    path_cache[child.pid] = image_path

                # 只接管游戏目录内的子进程，或同名的包装 EXE，避免误跟踪外部程序。
                if image_path and _is_within_dir(image_path, self._game_root):
                    descendants.add(child.pid)
                    queue.append(child.pid)
                    continue

                if child.name.lower() == self._expected_exe_name:
                    descendants.add(child.pid)
                    queue.append(child.pid)

        if descendants:
            return descendants

        # 个别启动器会瞬间退出并重拉同名 EXE，这里给一个短暂的兜底窗口。
        if time.monotonic() - self._launch_started_at > 8.0:
            return set()

        fallback: set[int] = set()
        for entry in entries:
            if entry.name.lower() != self._expected_exe_name:
                continue

            image_path = path_cache.get(entry.pid)
            if image_path is None:
                image_path = _query_process_image_path(entry.pid)
                path_cache[entry.pid] = image_path

            if image_path and _is_within_dir(image_path, self._game_root):
                fallback.add(entry.pid)

        return fallback

    def poll(self) -> int | None:
        root_returncode = self._process.poll()
        if root_returncode is None:
            return None

        if self._root_returncode is None:
            self._root_returncode = int(root_returncode)

        descendants = self._collect_game_descendants()
        if descendants:
            self._tracked_pids.update(descendants)
            return None

        return self._root_returncode


def find_game_dir(exe_path: str) -> str | None:
    layout = find_renpy_layout(exe_path)
    return layout.content_dir if layout else None


def is_renpy_game(exe_path: str) -> bool:
    return find_renpy_layout(exe_path) is not None


def _hook_source_fingerprint(content: str) -> str:
    # The loaded callbacks depend on the loader as well as the source. A
    # process using the old string-chunk loader must restart, not reconnect.
    return hashlib.sha256(b'RenpyLens Hook loader base64-utf8-v1\0'+content.encode('utf-8')).hexdigest()


def _render_hook_script(hook_rpy_path: str, socket_port: int, graph_id: str = "") -> str:
    with open(hook_rpy_path, "r", encoding="utf-8") as f:
        content = f.read()

    rendered = (
        content.replace("{{SOCKET_PORT}}", str(int(socket_port)))
        .replace("{{CONTROL_PORT}}", str(int(socket_port) + 1))
        .replace("{{GRAPH_ID}}", str(graph_id or ""))
    )
    header, body = rendered.split("init python:\n", 1)
    # Run the hook in a Python module rather than the game's rollback store.
    # Script indexes, transport state and callbacks must survive save/load
    # without being serialized. python hide also keeps loader locals out of
    # the store on older engines that do not support constant named stores.
    body = textwrap.dedent(body)
    # Ren'Py rewrites private-looking names inside string literals. Splitting
    # __name__ as '__na'/'me__' makes even a Python magic name look private.
    # Base64 contains no underscores, so every chunk survives its lexer.
    payload = base64.b64encode(body.encode('utf-8')).decode('ascii')
    # The guest must not reserve a widget for an official translation that
    # the host cannot accept for *any* target. Keep the host alias table authoritative.
    from renpylens_sdk.standard_ui import TRANSLATIONS, _LANGUAGE_NAMES
    languages = sorted(set(_LANGUAGE_NAMES).union(TRANSLATIONS))
    literals = ", ".join("u" + ascii(name) for name in languages)
    # Ren'Py 6.99 limits logical lines to 65536 characters. Separate append
    # statements keep the ASCII payload below that limit; adjacent
    # literals inside parentheses would still be a single logical line.
    source_chunks = "".join(
        "    _rl_source.append(u" + repr(payload[start:start + 4096]) + ")\n"
        for start in range(0, len(payload), 4096)
    )
    script = header + (
        "init python hide:\n"
        "    import sys as _rl_sys\n"
        "    import types as _rl_types\n"
        "    import base64 as _rl_base64\n"
        "    import renpy as _rl_renpy\n"
        "    _rl_runtime = _rl_types.ModuleType(\n"
        "        b'_renpylens_hook' if _rl_sys.version_info[0] == 2 else '_renpylens_hook')\n"
        "    _rl_runtime.__dict__.update(\n"
        "        (k, v) for k, v in vars(_rl_renpy.minstore).items()\n"
        "        if not k.startswith('__')\n"
        "    )\n"
        "    _rl_renpy._renpylens_official_languages = frozenset([" + literals + "])\n"
        "    _rl_runtime.config = _rl_renpy.config\n"
        "    _rl_runtime._translator_hook_sha256 = " + repr(_hook_source_fingerprint(content)) + "\n"
        "    _rl_sys.modules['_renpylens_hook'] = _rl_runtime\n"
        "    _rl_source = []\n"
        + source_chunks
        + "    exec(_rl_base64.b64decode(u''.join(_rl_source)).decode('utf-8'), _rl_runtime.__dict__)\n"
    )
    return managed_file(script.encode('utf-8'), 'renpy-hook').decode('utf-8')


def _find_hook_artifacts(game_dir: str, *, inventory=None) -> list[str]:
    """Find RenpyLens Hook source/compiled files, including renamed copies."""
    def raise_scan_error(error: OSError):
        raise error

    artifacts: list[str] = []
    if inventory is not None:
        return sorted((str(path) for path, kind in inventory.items()
                       if kind != 'directory' and path.stem.casefold().startswith(_HOOK_FILE_PREFIX.casefold())
                       and path.suffix.lower() in _HOOK_FILE_EXTENSIONS),
                      key=lambda path: os.path.relpath(path, game_dir).casefold())
    for root, dirs, files in os.walk(
        game_dir,
        topdown=True,
        onerror=raise_scan_error,
        followlinks=False,
    ):
        dirs[:] = [
            name for name in dirs
            if name.lower() not in {"save", "saves", ".renpylens-transaction"}
            and not os.path.islink(os.path.join(root, name))
        ]
        for filename in files:
            stem, extension = os.path.splitext(filename)
            if (
                stem.casefold().startswith(_HOOK_FILE_PREFIX.casefold())
                and extension.casefold() in _HOOK_FILE_EXTENSIONS
            ):
                artifacts.append(os.path.join(root, filename))

    return sorted(
        artifacts,
        key=lambda path: os.path.relpath(path, game_dir).casefold(),
    )


def _find_semantics_source(hook_rpy_path: str) -> str | None:
    hook_dir = os.path.dirname(os.path.abspath(hook_rpy_path))
    candidates = (
        os.path.join(hook_dir, "renpylens_semantics"),
        os.path.join(hook_dir, "..", "src", "renpylens_semantics"),
    )
    for candidate in candidates:
        if os.path.isdir(candidate) and os.path.isfile(os.path.join(candidate, "__init__.py")):
            return os.path.abspath(candidate)
    return None


def renpy_semantics_current(hook_rpy_path: str, game_dir: str, *, socket_port=None) -> bool:
    """Check the deployed payload and its receipt before reusing an installation."""
    source = _find_semantics_source(hook_rpy_path)
    if source is None:
        return False
    with _game_transaction(game_dir, 'check RenPy installation') as tx:
        path = tx.root/_SEMANTICS_ARCHIVE_NAME
        data = tx.read(path)
        try:
            manifest = _hook_manifest(tx)
        except ValueError:
            return False
        if data is None:
            return False
        if socket_port is not None and (manifest is None or
                tx.read(tx.root/_HOOK_NAME) != _render_hook_script(hook_rpy_path, socket_port).encode()):
            return False
        if manifest is not None:
            hook = tx.read(tx.root/_HOOK_NAME)
            if (hook is None or _digest(hook) != manifest['files'].get(_HOOK_NAME)
                    or not _kernel_owned(data, manifest, source)):
                return False
        return _zip_digest(data) == _kernel_source_digest(source)


def _stage_semantics_archive(source_dir: str, game_dir: str) -> str:
    """Build a temporary ZIP for isolated engine probes. No installed file is published here."""
    data = _kernel_bytes(source_dir)
    with tempfile.NamedTemporaryFile(prefix=".renpylens-semantics-", suffix=".tmp", dir=game_dir, delete=False) as temp:
        try:
            temp.write(data)
            temp.flush()
        except OSError:
            temp.close()
            os.unlink(temp.name)
            raise
        return temp.name


_HOOK_NAME = '_translator_hook.rpy'
_HOOK_MANIFEST = '.renpylens-hook.json'
# Recognize inert companions left by earlier uninstallers.
_DISABLED_SOURCE = b'# RenpyLens Hook uninstalled.\n'


def _is_legacy_renpylens_hook(data):
    """Recognize historic source/exec/base64 loaders without executing them."""
    if not isinstance(data, bytes):
        return False
    if is_managed_file(data, 'renpy-hook') or data == _DISABLED_SOURCE:
        return True
    try:
        text = data.decode('utf-8-sig').replace('\r\n', '\n')
    except UnicodeError:
        return False
    header = text.split('init ', 1)[0]
    english = ("# Hook injected into a Ren'Py game's game/ directory." in header and
               '# It forwards runtime text to RenpyLens and accepts local control commands.' in header)
    # The first Chinese releases predate the RenpyLens English heading.
    chinese = ('# Hook - ' in header and "Ren'Py" in header and
               'config.all_character_callbacks' in header)
    if not (english or chinese):
        return False
    match = re.search(r'^init(?: -?[0-9]+)? python(?: hide)?:\n', text, re.M)
    if match is None:
        return False
    try:
        tree = ast.parse(textwrap.dedent(text[match.end():]))
    except (SyntaxError, ValueError):
        # Early Python 2 source need not parse on the host's Python 3. It can
        # still prove its fixed header and plain runtime structure below.
        tree = ast.Module(body=[], type_ignores=[])
    payloads = []
    chunks = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            if isinstance(node.func, ast.Name) and node.func.id == 'exec' and node.args:
                if isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                    payloads.append(node.args[0].value)
            if (isinstance(node.func, ast.Attribute) and node.func.attr == 'append' and
                    isinstance(node.func.value, ast.Name) and node.func.value.id == '_rl_source' and
                    len(node.args) == 1 and isinstance(node.args[0], ast.Constant) and
                    isinstance(node.args[0].value, str)):
                chunks.append((node.lineno, node.args[0].value))
    if chunks:
        try:
            joined = ''.join(value for _, value in sorted(chunks))
            payloads.append(base64.b64decode(joined, validate=True).decode('utf-8')
                if any(isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and
                       node.func.attr == 'b64decode' for node in ast.walk(tree)) else joined)
        except (ValueError, UnicodeError):
            return False
    if not payloads:
        payloads.append(textwrap.dedent(text[match.end():]))
    for payload in payloads:
        if (all(re.search(r'\b' + name + r'\b', payload) for name in
                ('_translator_port', '_translator_callback')) and
                ('_translator_control_port' in payload or
                 '_translator_send' in payload and 'config.all_character_callbacks' in payload)):
            return True
    return False


def _is_owned_renpylens_rpyc(data):
    """Inspect RPC2 framing and pickle opcodes only; never unpickle game code."""
    if not data or not data.startswith(b'RENPY RPC2'):
        return False
    try:
        position, slots = 10, []
        while position + 12 <= len(data):
            slot, start, size = struct.unpack_from('<III', data, position)
            position += 12
            if slot == 0:
                if start or size: return False
                break
            if slot not in (1, 2) or any(row[0] == slot for row in slots): return False
            slots.append((slot, start, size))
        else:
            return False
        if not slots: return False
        end, owned = position, False
        for _, start, size in sorted(slots, key=lambda row: row[1]):
            if start != end or not size or start + size > len(data): return False
            decoder = zlib.decompressobj()
            payload = decoder.decompress(data[start:start+size], 64*1024*1024+1)
            if len(payload) > 64*1024*1024 or not decoder.eof or decoder.unused_data: return False
            operations = list(pickletools.genops(payload))
            if not operations or operations[-1][0].name != 'STOP' or operations[-1][2]+1 != len(payload):
                return False
            strings = [value.encode('utf-8') if isinstance(value, str) else value
                       for _, value, _ in operations if isinstance(value, (str, bytes))]
            # Compilers differ in AST layout and protocol. The source/module
            # ownership declaration survives in their literal strings.
            owned |= any(b'_renpylens_hook' in value or b'RENPYLENS_MANAGED_FILE' in value or
                         all(name in value for name in (b'_translator_port', b'_translator_send',
                                                       b'_translator_callback')) for value in strings)
            end = start + size
        return owned and len(data)-end in (0, 16)
    except (ValueError, UnicodeError, struct.error, zlib.error):
        return False


def _member_digest(members):
    digest = hashlib.sha256()
    for name, checksum in sorted(members.items()):
        digest.update(name.encode() + b'\0' + checksum)
    return digest.hexdigest()


def _kernel_source_digest(source):
    from renpylens_semantics.native_prediction import semantics_source_files
    members = {'__renpylens_manifest__.txt': hashlib.sha256(_SEMANTICS_MARKER.encode()).digest()}
    for name, path in semantics_source_files(source):
        with open(path, 'rb') as stream:
            members[name] = hashlib.file_digest(stream, 'sha256').digest()
    return _member_digest(members)


def _zip_digest(data, *, allow_legacy_failure=True):
    try:
        return _zip_members_digest(data, allow_legacy_failure=allow_legacy_failure)
    except (OSError, ValueError, RuntimeError, EOFError, struct.error, zipfile.BadZipFile, zlib.error):
        return None


def _managed_kernel(data):
    """A valid, self-described ZIP may contain only our reserved namespace."""
    if not data or not data.startswith(b'PK\x03\x04'):
        return False
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            entries = archive.infolist()
            names = archive.namelist()
            if (not entries or len(names) != len(set(names)) or min(e.header_offset for e in entries) != 0
                    or any(e.orig_filename != e.filename for e in entries)):
                return False
            # Reject appended/prepended foreign payloads and concatenated ZIPs.
            end = len(data)-22-len(archive.comment)
            if end < 0 or data[end:end+4] != b'PK\x05\x06': return False
            for name in names:
                if name in ('__renpylens_manifest__.txt', '__renpylens_guest_deployment__.json'):
                    continue
                parts = name.removesuffix('/').split('/')
                if (len(parts) < 2 or parts[0] != 'renpylens_semantics' or
                        any(part in ('', '.', '..') for part in parts) or '\\' in name):
                    if name != 'renpylens_semantics/': return False
            return (archive.read('__renpylens_manifest__.txt') == _SEMANTICS_MARKER.encode() and
                    archive.testzip() is None)
    except (OSError, ValueError, KeyError, RuntimeError, EOFError, struct.error, zipfile.BadZipFile, zlib.error):
        return False


def _zip_members_digest(data, *, allow_legacy_failure=True):
    if not _managed_kernel(data):
        return None
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        members = {}
        for member in archive.infolist():
            if member.is_dir(): continue
            if member.filename == '__renpylens_guest_deployment__.json':
                if not allow_legacy_failure: return None
                continue
            with archive.open(member) as stream:
                members[member.filename] = hashlib.file_digest(stream, 'sha256').digest()
        return _member_digest(members)


def _is_legacy_renpylens_kernel(data, source=None):
    return _managed_kernel(data)


def _kernel_bytes(source, failure=None):
    from renpylens_semantics.native_prediction import semantics_source_files
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, 'w', zipfile.ZIP_DEFLATED) as archive:
        def add(name, content):
            # Stable bytes across reinstalls and machines, irrespective of mtime.
            archive.writestr(zipfile.ZipInfo(name), content, compress_type=zipfile.ZIP_DEFLATED)
        add('__renpylens_manifest__.txt', _SEMANTICS_MARKER.encode())
        for name, path in sorted(semantics_source_files(source)):
            add(name, Path(path).read_bytes())
        if 'renpylens_semantics/__init__.py' not in archive.namelist():
            raise ValueError('Incomplete Semantic Kernel package')
        if failure:
            add('__renpylens_guest_deployment__.json', json.dumps(failure).encode())
    return buffer.getvalue()


def _hook_manifest(tx):
    raw = tx.read(tx.root/_HOOK_MANIFEST)
    if raw is None:
        return None
    try:
        manifest = json.loads(raw)
    except (ValueError, UnicodeError):
        return None
    if not isinstance(manifest, dict) or not str(manifest.get('owner', '')).startswith('RenpyLens Hook '):
        return None
    files = manifest.get('files')
    manifest['files'] = {key:value for key,value in files.items() if isinstance(key, str) and
                         isinstance(value, str) and re.fullmatch('[a-f0-9]{64}', value)} if isinstance(files, dict) else {}
    return manifest


def _hook_inventory(tx, manifest, rendered=None):
    artifacts = [(Path(name), tx.read(Path(name))) for name in
                 _find_hook_artifacts(str(tx.root), inventory=tx.inventory())]
    sources = {path for path,data in artifacts if path.suffix.lower() == '.rpy' and
               (_is_legacy_renpylens_hook(data) or data == rendered)}
    hooks, preserved = [], []
    for path, data in artifacts:
        owned = path in sources if path.suffix.lower() == '.rpy' else (
            path.with_suffix('.rpy') in sources or _is_owned_renpylens_rpyc(data))
        (hooks if owned else preserved).append(path)
    # Old preservation copies are inert. Remove only self-identifying RenpyLens
    # bytecode; an unknown player's recovery copy remains untouched.
    for path, kind in tx.inventory().items():
        if (kind != 'directory' and re.fullmatch(r'_translator_hook\.preserved-[a-f0-9]{64}\.rpyc\.original', path.name)
                and _is_owned_renpylens_rpyc(tx.read(path))):
            hooks.append(path)
    return hooks, preserved


def _remove_sources(tx, paths):
    for path in paths:
        tx.put(path, None)


def _kernel_owned(data, manifest=None, source=None):
    return _managed_kernel(data)


def _needs_kernel(tx, path):
    if path.suffix.lower() == '.rpyc':
        return not path.with_suffix('.rpy').exists()
    return path == tx.root/_HOOK_NAME or any(marker in tx.read(path) for marker in (
        b'renpylens_semantics', b'_renpylens_native', b'_rl_runtime'))


def _preserved_kernel(root, digest):
    if not isinstance(digest, str) or not re.fullmatch('[a-f0-9]{64}', digest):
        raise ValueError('Invalid preserved Semantic Kernel receipt')
    return root/f'_renpylens_semantics.preserved-{digest}.zip'


def _deployment_generation(transaction, names):
    """Read the current deployment, including replacements with identical bytes."""
    generation = []
    for name in names:
        path = transaction.path(transaction.root / name)
        try:
            with path.open('rb') as stream:
                stamp = os.fstat(stream.fileno())
                generation.append((stamp.st_dev, stamp.st_ino, stamp.st_mtime_ns,
                                   hashlib.file_digest(stream, 'sha256').hexdigest()))
        except FileNotFoundError:
            generation.append(None)
    return tuple(generation)


def inject_hook(exe_path: str, hook_rpy_path: str, socket_port: int, *, install_dir: str | None = None,
                guest_sources=()) -> tuple[bool, str]:
    content_dir = find_game_dir(exe_path)
    if not os.path.isfile(exe_path) or not content_dir:
        return False, f"Ren'Py game not found: {exe_path}"
    try:
        with _game_transaction(install_dir or content_dir, 'install RenPy hook') as tx:
            tx.root.mkdir(parents=True, exist_ok=True)
            hook = tx.root/_HOOK_NAME
            archive = tx.root/_SEMANTICS_ARCHIVE_NAME
            source = _find_semantics_source(hook_rpy_path)
            if source is None:
                raise ValueError('Semantic Kernel package not found')
            rendered = _render_hook_script(hook_rpy_path, socket_port).encode()
            manifest = _hook_manifest(tx)
            hooks, preserved = _hook_inventory(tx, manifest, rendered)
            active = hook if hook.exists() else hook.with_suffix('.rpyc')
            if active in preserved:
                raise ValueError(f'Unowned or edited Hook; preserved: {active}')
            previous = tx.read(archive)
            backup_digest = manifest.get('preserved_kernel') if manifest is not None else None
            if backup_digest is not None:
                backup = _preserved_kernel(tx.root, backup_digest)
                if _digest(tx.read(backup)) != backup_digest:
                    raise ValueError(f'Preserved Semantic Kernel missing or changed: {backup}')
            if previous is not None and not _kernel_owned(previous):
                raise ValueError(f'Unowned Semantic Kernel; preserved: {archive}')
            residuals = [p for p in hooks if p != hook and not (p == hook.with_suffix('.rpyc') and tx.read(hook) == rendered)]
            _remove_sources(tx, residuals)
            failure = None
            warning = ''
            try:
                _plan_guests(tx, guest_sources, tx.root, 'renpy-guest')
            except _UnownedGuestDirectory as exc:
                # Capture-only installation never writes into a foreign directory.
                detail = f'native-guest-deployment-failed: {exc}'
                failure = {'error': detail}
                warning = f'; prediction unavailable: {detail}'
            if (manifest is not None and previous is not None and not residuals and not tx.changes
                    and failure is None and tx.read(hook) == rendered
                    and manifest['files'] == {_HOOK_NAME: _digest(rendered), _SEMANTICS_ARCHIVE_NAME: _digest(previous)}
                    and _zip_digest(previous, allow_legacy_failure=False) == _kernel_source_digest(source)):
                return True, f'Injected to: {hook} (verified installation reused)'
            kernel = _kernel_bytes(source, failure)
            tx.put(archive, kernel)
            tx.entry(hook, rendered, _DISABLED_SOURCE)
            files = {_HOOK_NAME: _digest(rendered), _SEMANTICS_ARCHIVE_NAME: _digest(kernel)}
            receipt = dict(owner='RenpyLens Hook 1', files=files)
            if backup_digest is not None:
                receipt['preserved_kernel'] = backup_digest
                warning += f'; previous Semantic Kernel preserved: {backup}; uninstall restores the original'
            tx.put(tx.root/_HOOK_MANIFEST, json.dumps(receipt).encode())
            tx.commit()
            message = f'Injected to: {hook} (Semantic Kernel installed){warning}'
            if preserved:
                message += '; preserved: ' + ', '.join(
                    p.relative_to(tx.root).as_posix() for p in dict.fromkeys(preserved))
            if residuals:
                names = ', '.join(p.relative_to(tx.root).as_posix() for p in residuals)
                message += f'; cleaned {len(residuals)} residual Hook file(s): {names}'
            return True, message
    except Exception as exc:
        return False, f'Failed to install Hook: {exc}'


@dataclass(frozen=True)
class HookRemovalResult:
    outcome: Literal['removed', 'retained', 'failed']
    message: str

    def as_tuple(self) -> tuple[bool, str]:
        return self.outcome == 'removed', self.message


def remove_hook(exe_path: str, *, install_dir: str | None = None) -> tuple[bool, str]:
    return remove_hook_result(exe_path, install_dir=install_dir).as_tuple()


def remove_hook_result(exe_path: str, *, install_dir: str | None = None) -> HookRemovalResult:
    try:
        directory = install_dir or find_game_dir(exe_path)
        if not directory:
            return HookRemovalResult('failed', 'game/ directory not found')
        from i18n import resource_path
        with _game_transaction(directory, 'remove RenPy hook') as tx:
            manifest = _hook_manifest(tx)
            hooks, preserved = _hook_inventory(tx, manifest)
            _remove_sources(tx, hooks)
            archive = tx.root/_SEMANTICS_ARCHIVE_NAME
            existing = tx.read(archive)
            keep_dependencies = any(_needs_kernel(tx, path) for path in preserved)
            backup_digest = manifest.get('preserved_kernel') if manifest is not None else None
            restored = False
            if not keep_dependencies:
                owned_kernel = existing is not None and _kernel_owned(
                    existing, manifest, _find_semantics_source(str(resource_path('assets', _HOOK_NAME))))
                if existing is not None and not owned_kernel:
                    preserved.append(archive)
                if backup_digest is not None:
                    backup = _preserved_kernel(tx.root, backup_digest)
                    original = tx.read(backup)
                    if (existing is None or owned_kernel) and _digest(original) == backup_digest:
                        tx.put(archive, original)
                        tx.put(backup, None)
                        restored = True
                    else:
                        preserved.append(backup)
                elif owned_kernel:
                    tx.put(archive, None)
                native = tx.root/'_renpylens_native'
                if native.exists():
                    try:
                        _plan_guest_removal(tx, tx.root, preserved=preserved)
                    except _UnownedGuestDirectory:
                        preserved.append(native)
            if manifest is not None:
                # Keep receipt precedence across retries. Drop claims on files
                # actually removed; record any inert source the uninstall wrote.
                if keep_dependencies or any(p == archive or p.suffix.lower() in _HOOK_FILE_EXTENSIONS
                                            for p in preserved) or (backup_digest is not None and not restored):
                    files = manifest['files']
                    for path, content in tx.changes.items():
                        relative = path.relative_to(tx.root).as_posix()
                        if relative in files:
                            if content == _DISABLED_SOURCE:
                                files[relative] = _digest(content)
                            else:
                                del files[relative]
                    if restored:
                        manifest['restored_kernel'] = manifest.pop('preserved_kernel')
                    if tx.changes:
                        tx.put(tx.root/_HOOK_MANIFEST, json.dumps(manifest).encode())
                else:
                    tx.put(tx.root/_HOOK_MANIFEST, None)
            elif tx.read(tx.root/_HOOK_MANIFEST) is not None and (hooks or _managed_kernel(existing)):
                # A missing/corrupt/cross-version receipt cannot strand a
                # self-identifying deployment or survive its complete removal.
                tx.put(tx.root/_HOOK_MANIFEST, None)
            tx.commit(removal=True)
            names = ', '.join(p.relative_to(tx.root).as_posix() for p, value in tx.changes.items() if value is None)
            message = f'Removed: {names}' if names else 'No Hook files to remove'
            if backup_digest is not None and not restored and not keep_dependencies:
                message += '; original Semantic Kernel could not be restored; check the preserved copy and destination'
            if restored:
                message += f'; restored preserved Semantic Kernel: {archive}'
            if preserved:
                message += '; preserved: ' + ', '.join(
                    p.relative_to(tx.root).as_posix() for p in dict.fromkeys(preserved))
            if keep_dependencies:
                if existing is not None:
                    message += f'; preserved: {archive.name}'
                message += '; retained dependencies for unowned or edited Hook files'
            blocked = [p for p in preserved if p == archive or p.suffix.lower() in _HOOK_FILE_EXTENSIONS]
            if keep_dependencies and existing is not None:
                blocked.append(archive)
            if blocked:
                from i18n import tr
                message = tr('dialog.hook_uninstall_incomplete', files=', '.join(
                    p.relative_to(tx.root).as_posix() for p in dict.fromkeys(blocked)))
                return HookRemovalResult('retained', message)
            return HookRemovalResult('removed', message)
    except Exception as exc:
        return HookRemovalResult('failed', f'Failed to remove Hook: {exc}')


def launch_game(
    exe_path: str,
    arguments: str = "",
    working_directory: str = "",
    environment: dict[str, str] | None = None,
) -> GameLaunchHandle | None:
    """Launch the selected game executable."""
    try:
        command = [exe_path]
        options = {"cwd": working_directory or os.path.dirname(exe_path)}
        if os.name == "nt":
            options["creationflags"] = subprocess.CREATE_NEW_PROCESS_GROUP
            if arguments:
                command = f"{subprocess.list2cmdline([exe_path])} {arguments}"
        else:
            command.extend(shlex.split(arguments))
            options["start_new_session"] = True
        if environment is not None:
            options["env"] = environment
        # Direct callers also use this launcher, without the engine adapter's
        # environment callback. Hold the directory lock through process creation.
        root = Path(exe_path).absolute().parent
        directories = [root/'game', root, root/'www']
        kernel = (environment or {}).get('RENPYLENS_KERNEL_PATH')
        if kernel:
            directories.insert(0, Path(kernel).parent)
        installation = next((d for d in directories if (d/'.renpylens-transaction').exists()
                             or (d/_HOOK_MANIFEST).is_file() or (d/'.renpylens/install.json').is_file()), None)
        with _game_transaction(installation, 'launch game') if installation else nullcontext():
            process = subprocess.Popen(command, **options)
        return GameLaunchHandle(process, exe_path)
    except Exception as exc:
        print(f"[Launcher] Failed to launch {exe_path}: {exc}")
        return None
