"""Read authored versions and project identities without running game code."""
import ast
from functools import lru_cache
import hashlib
from io import BytesIO
from itertools import islice, zip_longest
import json
import os
from pathlib import Path
import pickle
import plistlib
import re
import struct
import zlib

from .game_resources import iter_rpa_resources
from renpylens_sdk.contracts import check_cancelled


_SCRIPT_EXTENSIONS = {".rpy", ".rpym", ".rpyc", ".rpymc"}
_SKIP_DIRS = {"tl", "saves", "cache", "images", "audio", "video", "videos", "fonts", "node_modules", ".git",
              "_renpylens_native"}
_MAX_SCRIPT = 2 * 1024 * 1024
_MAX_COMPILED = 16 * 1024 * 1024


def _version(value):
    if not isinstance(value, (str, int, float)) or isinstance(value, bool):
        return ""
    text = str(value).strip()
    return text if 0 < len(text) <= 80 and not any(ord(char) < 32 for char in text) else ""


def _setting(expression, field):
    try:
        node = ast.parse(expression, mode="eval").body
        if (field == "name" and isinstance(node, ast.Call) and isinstance(node.func, ast.Name)
                and node.func.id == "_" and len(node.args) == 1 and not node.keywords):
            node = node.args[0]
        value = ast.literal_eval(node)
    except (ValueError, SyntaxError):
        return ""
    if field == "version":
        return _version(value)
    if isinstance(value, str) and 0 < len(value.strip()) <= 512 and not any(ord(char) < 32 for char in value):
        return value.strip()
    return ""


def metadata_from_source(source):
    result = {}
    for field, expression in re.findall(
        r"(?m)^\s*(?:(?:define|default)(?:\s+-?\d+)?\s+)?(?:store\.)?config\.(version|name|save_directory)\s*=\s*(.+)$", source,
    ):
        value = _setting(expression, field)
        if value and field not in result:
            result[field] = value
    return result


def version_from_source(source):
    return metadata_from_source(source).get("version", "")


class _ScriptNode:
    """Inert stand-in for a serialized AST node, including its saved state."""
    def __new__(cls, *args):
        node = object.__new__(cls)
        node.args, node.state = args, None
        return node

    def __init__(self, *args):
        pass

    def __setstate__(self, state):
        self.state = state


class _ScriptReader(pickle.Unpickler):
    def find_class(self, module, name):
        # Never import serialized game classes or resolve arbitrary callables.
        # All Ren'Py globals become local data containers, not engine objects.
        if (module.startswith("renpy.") or (module, name) == ("collections", "defaultdict")
                or module in {"builtins", "__builtin__"} and name in {"list", "set", "frozenset", "bytes"}):
            return type(name, (_ScriptNode,), {})
        raise pickle.UnpicklingError(f"Unsupported compiled-script object: {module}.{name}")


def metadata_from_compiled(data):
    if data.startswith(b"RENPY RPC2"):
        # Slot 1 stores the AST; later slots contain bytecode we do not need.
        for offset in range(10, min(len(data) - 11, 1024), 12):
            slot, start, size = struct.unpack_from("<III", data, offset)
            if slot == 1:
                if start < offset + 12 or start + size > len(data):
                    raise ValueError("Invalid compiled script range")
                data = data[start:start + size]
                break
            if slot == 0:
                return {}
        else:
            return {}
    decoder = zlib.decompressobj()
    decoded = decoder.decompress(data, _MAX_COMPILED)
    if not decoder.eof:
        raise ValueError("Invalid or oversized compiled script")
    root = _ScriptReader(BytesIO(decoded), encoding="utf-8", errors="replace").load()
    pending, seen, result = [root], set(), {}
    while pending:
        node = pending.pop()
        if id(node) in seen:
            continue
        seen.add(id(node))
        if isinstance(node, _ScriptNode):
            state = node.state
            fields = state if isinstance(state, dict) else {}
            if isinstance(state, tuple):
                for part in state:
                    if isinstance(part, dict):
                        fields.update(part)
            field = fields.get("varname")
            if (type(node).__name__ == "Define" and field in {"version", "name", "save_directory"}
                    and fields.get("store") == "store.config"):
                code = fields.get("code")
                if isinstance(code, _ScriptNode) and isinstance(code.state, tuple) and len(code.state) > 1:
                    source = code.state[1]
                    source = source.args[0] if isinstance(source, _ScriptNode) and source.args else source
                    if isinstance(source, str):
                        value = _setting(source, field)
                        if value:
                            result.setdefault(field, value)
            pending.extend((node.args, state))
        elif isinstance(node, dict):
            pending.extend(node.values())
        elif isinstance(node, (list, tuple, set, frozenset)):
            pending.extend(node)
    return result


def version_from_compiled(data):
    return metadata_from_compiled(data).get("version", "")


def _metadata_files(target):
    check_cancelled()
    engine, content = target.get("engine"), target.get("content_dir")
    files = []
    if engine == "renpy" and content:
        examined = 0
        for directory, dirs, names in os.walk(content, followlinks=False):
            check_cancelled()
            current = Path(directory)
            depth = len(current.relative_to(content).parts)
            dirs[:] = sorted(name for name in dirs if depth < 4 and name.casefold() not in _SKIP_DIRS
                             and not (current / name).is_symlink())
            for name in sorted(names):
                examined += 1
                path = current / name
                if (path.suffix.lower() in _SCRIPT_EXTENSIONS | {".rpa"}
                        and not name.lower().startswith(('_translator_hook', 'zz_renpylens_'))):
                    files.append(path)
                if examined >= 6000:
                    break
            if examined >= 6000:
                break
    elif engine in {"rpgmaker_mv", "rpgmaker_mz"}:
        files = [Path(root) / "package.json" for root in dict.fromkeys((target.get("root_dir"), content)) if root]
        if content:
            files.append(Path(content) / "data" / "System.json")
    if target.get("bundle_path"):
        files.append(Path(target["bundle_path"]) / "Contents" / "Info.plist")
    signature = []
    for path in files:
        check_cancelled()
        try:
            stat = path.stat()
            signature.append((str(path), stat.st_mtime_ns, stat.st_size))
        except OSError:
            continue
    return tuple(signature)


def _source_priority(item):
    name = Path(item[0])
    return ({"options": 0, "version": 1, "config": 2}.get(name.stem, 3), name.suffix.endswith("c"), item[0])


def _rpgmaker_directory_version(root, title):
    """Use a release label only when it follows the game's authored title."""
    if not root or not isinstance(title, str) or len(title) > 512:
        return ""
    words = re.findall(r"[^\W_]+", title)
    if not words:
        return ""
    title_pattern = r"[\W_]+".join(re.escape(word) for word in words)
    release = re.compile(rf"^{title_pattern}[\W_]+(?:v(?:ersion)?[\s_-]*)?"
                         r"(\d+(?:\.\d+){1,4})(?=$|[\s_()\[\]-])", re.IGNORECASE)
    directory = Path(root)
    candidates = set()
    # Distributions sometimes wrap the executable in one or two folders.
    for folder in (directory, *islice(directory.parents, 2)):
        match = release.match(folder.name)
        if match and not re.search(r"\d+\.\d+", folder.name[match.end():]):
            candidates.add(match[1])
    return candidates.pop() if len(candidates) == 1 else ""


def _rpgmaker_project_fingerprint(system):
    # RPG Maker uses the slot IDs in event scripts and saves. A small prefix
    # of named slots survives the additions common in subsequent releases.
    catalogs = [system.get(key) for key in ("switches", "variables")]
    catalogs = [catalog if isinstance(catalog, list) else [] for catalog in catalogs]
    anchors, names = [], set()
    for index, slots in enumerate(zip_longest(*catalogs)):
        if index == 0:
            continue
        for kind, label in zip(("switch", "variable"), slots):
            if not isinstance(label, str):
                continue
            name = label.strip().casefold()
            if not name or name.isdecimal() or name in names:
                continue
            anchors.append((kind, index, name))
            names.add(name)
            if len(anchors) == 12:
                return hashlib.sha256(json.dumps(anchors).encode()).hexdigest()
    return ""


@lru_cache(maxsize=256)
def _read_metadata(engine, root, content, signature):
    check_cancelled()
    resources, archives, metadata, result = {}, [], [], {}
    for filename, _, _ in signature:
        path = Path(filename)
        if path.suffix.lower() == ".rpa":
            archives.append(path)
        elif path.suffix.lower() in _SCRIPT_EXTENSIONS:
            resources[path.relative_to(content).as_posix().casefold()] = path
        else:
            metadata.append(path)
    for archive in sorted(archives, reverse=True)[:32]:
        check_cancelled()
        try:
            for resource in islice(iter_rpa_resources(archive, _SCRIPT_EXTENSIONS), 6000):
                check_cancelled()
                name = resource.name.casefold()
                if "tl" not in Path(name).parts:
                    resources.setdefault(name, resource)
        except (OSError, ValueError, TypeError, EOFError, pickle.UnpicklingError, zlib.error):
            continue
    remaining = 8 * 1024 * 1024
    for name, resource in sorted(resources.items(), key=_source_priority)[:128]:
        check_cancelled()
        compiled = Path(name).suffix.endswith("c")
        if compiled and name[:-1] in resources:
            continue
        try:
            with resource.open("rb") as handle:
                data = handle.read(min(_MAX_SCRIPT, remaining) + 1)
            if len(data) > min(_MAX_SCRIPT, remaining):
                continue
            remaining -= len(data)
            info = metadata_from_compiled(data) if compiled else metadata_from_source(data.decode("utf-8-sig"))
            for field, value in info.items():
                result.setdefault(field, value)
            if {"version", "name", "save_directory"} <= result.keys():
                break
            if remaining <= 0:
                break
        except (OSError, ValueError, TypeError, EOFError, pickle.UnpicklingError, zlib.error, RecursionError):
            continue
    rpgmaker_title = ""
    for path in metadata:
        rpgmaker_system = (path.name == "System.json" and engine in {"rpgmaker_mv", "rpgmaker_mz"})
        if "version" in result and not rpgmaker_system:
            continue
        try:
            with path.open("rb") as handle:
                data = handle.read(_MAX_SCRIPT + 1)
            if len(data) > _MAX_SCRIPT:
                continue
            if path.suffix == ".plist":
                info = plistlib.loads(data)
                version = _version(info.get("CFBundleShortVersionString"))
            else:
                info = json.loads(data.decode("utf-8-sig"))
                if rpgmaker_system:
                    rpgmaker_title = info.get("gameTitle", "")
                    if isinstance(rpgmaker_title, str) and 0 < len(rpgmaker_title.strip()) <= 512:
                        result["name"] = rpgmaker_title.strip()
                        fingerprint = _rpgmaker_project_fingerprint(info)
                        if fingerprint:
                            result["project_fingerprint"] = fingerprint
                    continue
                version = _version(info.get("version"))
            if version:
                result.setdefault("version", version)
        except (OSError, ValueError, TypeError, AttributeError, plistlib.InvalidFileException):
            continue
    if "version" not in result:
        version = _rpgmaker_directory_version(root, rpgmaker_title)
        if version:
            result["version"] = version
    return result


def game_metadata(target, *, signature=None):
    if signature is None:
        signature = _metadata_files(target)
    return dict(_read_metadata(target.get("engine", ""), target.get("root_dir", ""),
                               target.get("content_dir", ""), signature))


def version_order(value):
    """Compare authored release numbers, including labels such as IC_0.15_Name."""
    value = value.casefold()
    match = re.search(r"(?<!\d)(\d+(?:\.\d+)+)(?!\d)", value)
    if not match:
        match = re.match(r"\s*(?:v(?:ersion)?\s*)?(\d+)(?=$|\b)", value)
    if not match:
        return None
    release = tuple(int(part) for part in match[1].split("."))
    while len(release) > 1 and release[-1] == 0:
        release = release[:-1]
    pre = re.match(r"[\s_.-]*(dev|alpha|beta|preview|pre|rc|a|b)(?:[\s_.-]*(\d+))?\b", value[match.end():])
    stages = {"dev": 0, "alpha": 1, "a": 1, "beta": 2, "b": 2, "preview": 2, "pre": 2, "rc": 3}
    return release, stages[pre[1]] if pre else 4, int(pre[2] or 0) if pre else 0


def game_version(target):
    return game_metadata(target).get("version", "")
