"""Generate a plugin's typed service/event augmentation from its manifest."""
import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'src'))
from renpylens_sdk.codegen import plugin_python, plugin_typescript as generate




if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('manifest',type=Path)
    parser.add_argument('--output',type=Path)
    parser.add_argument('--check',action='store_true')
    parser.add_argument('--language',choices=['typescript','python'],default='typescript')
    args=parser.parse_args()
    manifest=json.loads(args.manifest.read_text(encoding='utf-8'))
    result=generate(manifest) if args.language=='typescript' else plugin_python(manifest)
    path=args.output or args.manifest.with_name('services.d.ts' if args.language=='typescript' else 'services_generated.py')
    if args.check:
        if not path.exists() or path.read_text(encoding='utf-8')!=result:raise SystemExit('Outdated plugin types: '+str(path))
    else:path.write_text(result,encoding='utf-8')
