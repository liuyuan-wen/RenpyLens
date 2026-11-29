"""Check public package boundaries and distributable exports without building native binaries."""
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
for package in ('ui', 'web-sdk'):
    directory = ROOT/'packages'/package
    metadata = json.loads((directory/'package.json').read_text(encoding='utf-8'))
    for name, target in metadata['exports'].items():
        targets = target.values() if isinstance(target, dict) else [target]
        for target in targets:
            if not (directory/target).is_file():
                raise SystemExit(f'Missing export {package}:{name} -> {target}')
    for path in directory.rglob('*'):
        if any(part in {'node_modules', 'runtime'} for part in path.relative_to(directory).parts):
            continue
        if path.suffix not in ('.ts','.tsx','.js','.css'):
            continue
        source = path.read_text(encoding='utf-8')
        if re.search(r'(?:from\s*|import\s*\(|@import\s*)[\"\'][^\"\']*(?:desktop/|src/core/|src/state)',source):
            raise SystemExit('Public SDK imports application internals: ' + str(path))
        if package == 'ui' and ('@tauri-apps/' in source or '@renpylens/web-sdk' in source):
            raise SystemExit('UI depends on a host runtime: ' + str(path))
for path in (ROOT/'desktop/src/pages').rglob('*.tsx'):
    if '.test.' not in path.name and '@radix-ui/' in path.read_text(encoding='utf-8'):
        raise SystemExit('Pages must use shared controls: ' + str(path))
print('UI SDK exports and dependency boundaries verified.')
