"""Keep the optional prebuilt HTML renderer tied to its public SDK sources."""
import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
paths = [ROOT / 'scripts/build_plugin_runtime.mjs', ROOT / 'pnpm-lock.yaml']
for package in ('ui', 'web-sdk'):
    directory = ROOT / 'packages' / package
    paths.extend(path for path in directory.rglob('*')
                 if not {'node_modules', 'runtime'}.intersection(path.relative_to(directory).parts)
                 and path.suffix in ('.tsx', '.ts', '.js', '.css', '.json'))
digest = hashlib.sha256()
for path in sorted(paths):
    digest.update(path.relative_to(ROOT).as_posix().encode())
    digest.update(path.read_text(encoding='utf-8').encode())
manifest = ROOT / 'packages/web-sdk/runtime/sources.json'
expected = {'sha256': digest.hexdigest()}
if '--write' in sys.argv:
    manifest.write_text(json.dumps(expected) + '\n', encoding='utf-8')
elif not manifest.exists() or json.loads(manifest.read_text(encoding='utf-8')) != expected:
    raise SystemExit('HTML renderer is outdated. Run pnpm build:sdk.')
