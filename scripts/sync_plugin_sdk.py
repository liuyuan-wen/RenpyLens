"""Synchronize SDK resources and component license notices."""
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))
from plugin_runtime.feature_packages import GAME_TOOL_PLUGIN_IDS, NATIVE_PLUGIN_IDS

SDK = ROOT / 'packages/web-sdk'
UI = ROOT / 'packages/ui'
python_sdk = ROOT / 'src/renpylens_sdk'
gpl = (ROOT / 'LICENSE').read_bytes()
exception = ROOT / 'LICENSE-PLUGIN-EXCEPTION.md'
plugin_exception = exception.read_bytes()
official_license = (ROOT / 'assets/licenses/RenpyLens-Official-Plugins.txt').read_bytes()
outputs = {
    SDK / 'controls.css': (UI/'controls.css').read_bytes() + b'\n' + (UI/'extras.css').read_bytes(),
    SDK / 'theme.css': b'@import "./tokens.css";\n@import "./controls.css";\n' + (UI/'layout.css').read_bytes(),
}
for directory in (SDK, UI, python_sdk):
    outputs[directory / 'LICENSE'] = gpl
    outputs[directory / exception.name] = plugin_exception
for plugin_id in GAME_TOOL_PLUGIN_IDS:
    outputs[ROOT / 'plugins' / plugin_id / 'LICENSE'] = gpl
for plugin_id in NATIVE_PLUGIN_IDS:
    directory = ROOT / 'bundled_plugins' / plugin_id
    if (directory / 'plugin.json').is_file():
        outputs[directory / 'LICENSE'] = official_license

for folder in ('html-panel/panel','react-panel/frontend','page-text-tools/panel'):
    destination=ROOT/'assets/plugin_examples'/folder/'vendor'
    outputs[destination / 'LICENSE'] = gpl
    outputs[destination / exception.name] = plugin_exception
    for name in ('index.js','index.d.ts','errors.js','errors.d.ts','frame.js','frame.d.ts','schema.d.ts','services.ts','theme.css','tokens.css','controls.css'):
        source = SDK / name
        outputs[destination / name] = outputs.get(source, source.read_bytes())
for name in ('index.js','errors.js','frame.js','theme.css','tokens.css','controls.css'):
    source=SDK/name
    outputs[ROOT/'src/renpylens_sdk/templates/web/vendor'/name]=outputs.get(source,source.read_bytes())
vendor = python_sdk / 'templates/web/vendor'
outputs[vendor / 'LICENSE'] = gpl
outputs[vendor / exception.name] = plugin_exception
for source in (SDK/'runtime').glob('*'):
    if source.is_file():
        outputs[ROOT/'assets/plugin_examples/html-panel/panel/vendor/runtime'/source.name] = source.read_bytes()
for path, content in outputs.items():
    if '--check' in sys.argv:
        if not path.exists() or path.read_bytes() != content:
            raise SystemExit('Outdated SDK resource: ' + str(path))
    else:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content)
