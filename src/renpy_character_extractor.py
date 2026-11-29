# -*- coding: utf-8 -*-
"""Statically extract character display names from Ren'Py source files."""

from __future__ import annotations

import argparse
import io
import json
import pickle
import sys
import zlib
from dataclasses import asdict, dataclass
from renpylens_sdk.renpy_source import _tokenize
from renpylens_sdk.contracts import ServiceError
from pathlib import Path


class CharacterExtractionError(ValueError):
    """Raised when an input cannot be scanned as a supported Ren'Py source."""


@dataclass(frozen=True)
class CharacterDefinition:
    """A name-bearing Ren'Py Character call found in source code."""

    name: str | None
    expression: str
    variable: str
    character_class: str
    source: str
    line: int
    dynamic: bool = False


@dataclass(frozen=True)
class _SourceFile:
    name: str
    text: str


class _IndexUnpickler(pickle.Unpickler):
    """Load primitive RPA indexes without allowing global object creation."""

    def find_class(self, module, name):  # pragma: no cover - only used by bad input
        if module in {"builtins", "__builtin__"} and name == "bytes":
            return bytes
        raise pickle.UnpicklingError(f"unsupported object in RPA index: {module}.{name}")


def _safe_unpickle(data: bytes):
    return _IndexUnpickler(io.BytesIO(data), encoding="bytes").load()


def _decode_source(data: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _archive_name(value) -> str:
    if isinstance(value, bytes):
        for encoding in ("utf-8", "cp1252"):
            try:
                return value.decode(encoding)
            except UnicodeDecodeError:
                continue
        return value.decode("utf-8", errors="replace")
    return str(value)


def _entry_prefix(value) -> bytes:
    if not value:
        return b""
    if isinstance(value, bytes):
        return value
    return value.encode("latin-1")


def _read_rpa_sources(
    path: Path,
    source_prefix: str = "",
    include_translations: bool = False,
    check=lambda: None,
) -> list[_SourceFile]:
    try:
        archive_size = path.stat().st_size
        with path.open("rb") as handle:
            header = handle.read(40)
            if header.startswith(b"RPA-3.0 "):
                index_offset = int(header[8:24], 16)
                key = int(header[25:33], 16)
            elif header.startswith(b"RPA-2.0 "):
                index_offset = int(header[8:24], 16)
                key = 0
            else:
                raise CharacterExtractionError(
                    f"unsupported RPA format in {path}; only RPA-2.0 and RPA-3.0 are supported"
                )

            handle.seek(index_offset)
            index = _safe_unpickle(zlib.decompress(handle.read()))
            if not isinstance(index, dict):
                raise CharacterExtractionError(f"invalid RPA index in {path}")

            result: list[_SourceFile] = []
            for raw_name, raw_segments in index.items():
                check()
                internal_name = _archive_name(raw_name).replace("\\", "/")
                lower_name = internal_name.lower()
                if not lower_name.endswith(".rpy"):
                    continue
                if not include_translations and (
                    lower_name.startswith("tl/") or "/tl/" in lower_name
                ):
                    continue
                if not isinstance(raw_segments, (list, tuple)):
                    continue

                chunks: list[bytes] = []
                for raw_segment in raw_segments:
                    check()
                    if not isinstance(raw_segment, (list, tuple)) or len(raw_segment) < 2:
                        raise CharacterExtractionError(
                            f"invalid entry for {internal_name} in {path}"
                        )
                    offset = int(raw_segment[0]) ^ key
                    length = int(raw_segment[1]) ^ key
                    if offset < 0 or length < 0 or offset + length > archive_size:
                        raise CharacterExtractionError(
                            f"invalid data range for {internal_name} in {path}"
                        )
                    prefix = _entry_prefix(raw_segment[2]) if len(raw_segment) >= 3 else b""
                    handle.seek(offset)
                    chunks.append(prefix + handle.read(length))

                display_name = f"{source_prefix}{path.name}::{internal_name}"
                result.append(_SourceFile(display_name, _decode_source(b"".join(chunks))))
            return result
    except CharacterExtractionError:
        raise
    except (OSError, ValueError, TypeError, pickle.UnpicklingError, zlib.error) as exc:
        raise CharacterExtractionError(f"failed to read RPA archive {path}: {exc}") from exc


def _is_translation_path(relative_path: Path) -> bool:
    lowered = [part.lower() for part in relative_path.parts]
    return "tl" in lowered


def _collect_sources(path: Path, include_translations: bool, check=lambda: None) -> list[_SourceFile]:
    check()
    if path.is_file():
        suffix = path.suffix.lower()
        if suffix == ".rpy":
            return [_SourceFile(path.name, _decode_source(path.read_bytes()))]
        if suffix == ".rpa":
            return _read_rpa_sources(path, include_translations=include_translations, check=check)
        raise CharacterExtractionError("input must be an .rpy file, an .rpa file, or a directory")

    if not path.is_dir():
        raise CharacterExtractionError(f"input does not exist: {path}")

    scan_root = path / "game" if (path / "game").is_dir() else path
    result: list[_SourceFile] = []
    for source_path in scan_root.rglob("*.rpy"):
        check()
        relative = source_path.relative_to(scan_root)
        if not include_translations and _is_translation_path(relative):
            continue
        result.append(_SourceFile(relative.as_posix(), _decode_source(source_path.read_bytes())))
    for archive_path in scan_root.rglob("*.rpa"):
        check()
        relative = archive_path.relative_to(scan_root)
        prefix = relative.parent.as_posix()
        if prefix == ".":
            prefix = ""
        elif prefix:
            prefix += "/"
        result.extend(
            _read_rpa_sources(
                archive_path,
                source_prefix=prefix,
                include_translations=include_translations, check=check,
            )
        )
    return result


def _source_revision(path):
    paths = [path] if path.is_file() else [value for value in path.rglob('*')
        if value.is_file() and value.suffix.lower() in ('.rpy', '.rpa')]
    return [(str(value), value.stat().st_mtime_ns, value.stat().st_size) for value in sorted(paths)]


def _scan(path, include_translations, check, names_policy, kind):
    from renpylens_sdk.automatic_names import NamesPolicy
    from renpylens_sdk.contracts import ServiceError
    policy = names_policy or NamesPolicy()
    if not policy.available:
        return []
    token = policy.capture()
    path = Path(path).expanduser().resolve()
    revision = _source_revision(path)
    sources = _collect_sources(path, include_translations, check)
    def current():
        check()
        if _source_revision(path) != revision:
            raise ServiceError('SCOPE_EXPIRED', 'Static source files changed during scan')
    current()
    result = policy.static_scan([asdict(source) for source in sources], kind, check=check, token=token)
    current()
    return result


def extract_character_definitions(path: str | Path, *, include_translations=False, check=lambda:None, names_policy=None):
    """Read supported source containers and stream frozen sources to native discovery."""
    return [CharacterDefinition(**row) for row in _scan(path,include_translations,check,names_policy,'definitions')]


def scan_character_profiles(path: str | Path, *, check=lambda:None, names_policy=None):
    """Return native discovery plans; missing policy never creates automatic records."""
    return _scan(path,False,check,names_policy,'profiles')


def extract_character_names(
    path: str | Path,
    *,
    include_translations: bool = False,
    names_policy=None,
) -> list[str]:
    """Return unique resolved display names, preserving source order."""

    names: list[str] = []
    seen: set[str] = set()
    for definition in extract_character_definitions(
        path, include_translations=include_translations, names_policy=names_policy
    ):
        if definition.name is None or definition.name in seen:
            continue
        seen.add(definition.name)
        names.append(definition.name)
    return names


def _main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Extract character names from Ren'Py .rpy/.rpa files."
    )
    parser.add_argument("path", help=".rpy/.rpa file, game directory, or game root")
    parser.add_argument('--native-plugin-dir', type=Path, help='compiled automatic-names plugin directory')
    parser.add_argument(
        "--include-translations",
        action="store_true",
        help="also scan scripts below tl/ directories",
    )
    parser.add_argument(
        "--json",
        action="store_true",
        help="output definitions with source locations as JSON",
    )
    args = parser.parse_args(argv)
    session = None
    try:
        from core.automatic_names import StandaloneNames
        session = StandaloneNames(args.native_plugin_dir)
        definitions = extract_character_definitions(
            args.path,
            include_translations=args.include_translations,
            names_policy=session.policy,
        )
        if not session.policy.available:
            raise CharacterExtractionError('Automatic names native service stopped during scan')
    except (CharacterExtractionError, ServiceError, RuntimeError, OSError) as exc:
        parser.error(str(exc))
    finally:
        if session is not None: session.close()

    if args.json:
        print(json.dumps([asdict(item) for item in definitions], ensure_ascii=False, indent=2))
    else:
        seen: set[str] = set()
        for item in definitions:
            if item.name is not None and item.name not in seen:
                seen.add(item.name)
                print(item.name)
    return 0


if __name__ == "__main__":
    sys.exit(_main())
