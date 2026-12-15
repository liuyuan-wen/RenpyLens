# SPDX-License-Identifier: GPL-3.0-only
"""Discover user-supplied TMP AssetBundles without downloading font assets."""
from __future__ import annotations

import os
from pathlib import Path
import re
import stat

from application_paths import application_data_dir

_MAX_BUNDLE_SIZE = 128 * 1024 * 1024
_BUNDLE_MAJOR = re.compile(r'(?:^|[_.-])u?(6000|20\d{2}|[3-6])(?!\d)', re.IGNORECASE)


def discover_tmp_bundles(unity_version: str = '', extra_dir: Path | None = None) -> list[dict]:
    """Rank exact, older (newest first), then unversioned local bundles.

    Directory priority breaks version ties. Newer bundles are excluded when the
    player's major version is known; compatibility still depends on TMP/platform.
    Only immediate files whose resolved paths stay inside the selected root qualify.
    """
    roots = [Path(extra_dir)] if extra_dir is not None else []
    configured = os.environ.get('RENPYLENS_UNITY_TMP_FONT_DIR', '')
    if configured and Path(configured).is_absolute():
        roots.append(Path(configured))
    roots.append(Path(application_data_dir()) / 'fonts' / 'unity_tmp')
    match = re.match(r'^(\d+)\.', unity_version)
    major = int(match[1]) if match else None
    found, seen, visited = [], set(), set()
    for priority, directory in enumerate(roots):
        try:
            root = directory.resolve(strict=True)
            if root in visited or not root.is_dir():
                continue
            visited.add(root)
            candidates = sorted(root.iterdir(), key=lambda p: (p.name.casefold(), p.name))
        except (OSError, RuntimeError):
            continue
        for candidate in candidates:
            try:
                path = candidate.resolve(strict=True)
                if not path.is_relative_to(root) or path in seen:
                    continue
                if not stat.S_ISREG(path.stat().st_mode):
                    continue
                with path.open('rb') as stream:
                    info = os.fstat(stream.fileno())
                    if not stat.S_ISREG(info.st_mode) or not 0 < info.st_size <= _MAX_BUNDLE_SIZE:
                        continue
                    header = stream.read(8)
                if not any(header.startswith(magic) for magic in (b'UnityFS\0', b'UnityRaw', b'UnityWeb')):
                    continue
                version = _BUNDLE_MAJOR.search(candidate.stem)
                bundle_major = int(version[1]) if version else None
                if major is not None and bundle_major is not None and bundle_major > major:
                    continue
                seen.add(path)
                rank = (0 if bundle_major == major and major is not None else
                        1 if bundle_major is not None else 2)
                found.append(((rank, -(bundle_major or 0), priority, candidate.name.casefold()),
                              dict(path=str(path), name=candidate.name, unity_major=bundle_major)))
            except (OSError, RuntimeError, ValueError):
                continue
    return [item for _, item in sorted(found, key=lambda pair: pair[0])]
