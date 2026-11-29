"""Locate and load the source packages in the application plugin directory."""
import importlib
import json
from pathlib import Path
import sys
from types import ModuleType

from application_paths import resource_path
from renpylens_sdk.contracts import ServiceError


def official_root():
    if getattr(sys, 'frozen', False):
        return Path(sys.executable).resolve().parent / 'plugins'
    return resource_path('plugins')


def default_profile():
    return json.loads(resource_path('profiles','default.json').read_text(encoding='utf-8'))


def catalog():
    root = official_root()
    return [json.loads((root / owner / 'component.json').read_text(encoding='utf-8'))
            for owner in default_profile()['components']]


def native_package_directory(owner, *, project=None, profile=None):
    from renpylens_sdk.paths import profile_directory
    shipped = (Path(project) / 'plugins' if project else official_root()) / owner
    if (shipped / 'plugin.json').is_file():
        return shipped
    active = (profile or profile_directory()) / 'plugins' / owner
    if getattr(sys, 'frozen', False) or (active / 'plugin.json').is_file():
        return active
    # Source builds keep the compiled distribution inputs under data/plugins.
    return (Path(project) if project else official_root().parent) / 'data' / 'plugins' / owner


def load_entry(item, context):
    module_name, function = item['entrypoint'].split(':')
    if item.get('restart_required', True) and not getattr(sys, 'frozen', False):
        return getattr(importlib.import_module(module_name), function)
    root = official_root() / item['id']
    stem = module_name.rsplit('.', 1)[1]
    path = (root / (stem + '.py')).resolve()
    if path.parent != root.resolve():
        raise ServiceError('INVALID_PLUGIN_PATH', f'Invalid source entry for {item["id"]}')
    # A private package reads the entry afresh and isolates each activation.
    name = f'builtin_plugins._component_{id(context.runtime)}_{context.scope.generation}'
    package = ModuleType(name)
    package.__path__ = [str(root)]
    sys.modules[name] = package
    def unload():
        for key in tuple(sys.modules):
            if key == name or key.startswith(name + '.'):
                sys.modules.pop(key, None)
    context.defer(unload)
    module = ModuleType(name + '.' + stem)
    module.__package__, module.__file__ = name, str(path)
    sys.modules[module.__name__] = module
    exec(compile(path.read_bytes(), str(path), 'exec'), module.__dict__)
    return getattr(module, function)
