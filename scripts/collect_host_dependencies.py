"""Resolve non-system DLLs with the selected build Python's PyInstaller rules."""
import json
import os
from pathlib import Path
import sys


def collect(host, *, get_imports=None, include_library=None):
    if get_imports is None:
        from PyInstaller.depend.bindepend import get_imports
        from PyInstaller.depend.dylib import include_library
    pending = [Path(host)]
    libraries = {}
    search = [str(Path(host).parent), *os.environ.get("PATH", "").split(os.pathsep)]
    while pending:
        binary = pending.pop()
        for name, source in get_imports(str(binary), search_paths=search):
            # Windows 10+ provides API-set contracts through its loader; these
            # imports need not resolve to individual files on the build machine.
            if name.lower().startswith(('api-ms-win-', 'ext-ms-win-')):
                continue
            if not include_library(source or name):
                continue
            if not source:
                raise FileNotFoundError(f"Could not resolve {name}, required by {binary.name}")
            path = Path(source).resolve()
            key = path.name.lower()
            if key in libraries:
                if libraries[key] != path:
                    raise ValueError(f"Conflicting host libraries: {libraries[key]} and {path}")
                continue
            libraries[key] = path
            pending.append(path)
    return [str(path) for path in libraries.values()]


if __name__ == "__main__":
    host, report = sys.argv[1:]
    Path(report).write_text(json.dumps(collect(host), indent=2), encoding="utf-8")
