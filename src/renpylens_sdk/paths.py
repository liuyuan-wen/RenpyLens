"""Public profile location shared by SDK tools and the host."""
import os
import sys
import json
from pathlib import Path


def profile_directory(directory=None):
    return _profile_location(directory)[0]


def _profile_location(directory=None):
    if directory is not None:
        return Path(directory).expanduser().resolve(), 'argument'
    if os.environ.get('RENPYLENS_CONFIG_DIR'):
        return Path(os.environ['RENPYLENS_CONFIG_DIR']).expanduser().resolve(), 'environment'
    root = application_directory()
    if not getattr(sys, 'frozen', False) and (root / 'src/application_paths.py').is_file():
        config = root / '.renpylens-dev.json'
        if config.is_file():
            values = json.loads(config.read_text(encoding='utf-8-sig'))
            if not isinstance(values, dict):
                raise ValueError('Invalid .renpylens-dev.json: expected a JSON object')
            if 'data_dir' in values:
                value = values['data_dir']
                if not isinstance(value, str) or not value.strip():
                    raise ValueError('Invalid .renpylens-dev.json: data_dir must be a nonempty path')
                return (root / Path(value).expanduser()).resolve(), 'development'
    return root / 'data', 'default'


def application_directory():
    """Resolve the host location, never the caller's working directory."""
    if os.environ.get('RENPYLENS_APP_DIR'):
        return Path(os.environ['RENPYLENS_APP_DIR']).expanduser().resolve()
    if getattr(sys, 'frozen', False):
        root = Path(sys.executable).resolve().parent
        if root.name == 'RenpyLensRuntime' and root.parent.name == 'runtime':
            root = root.parent
        if root.name == 'runtime':
            if sys.platform == 'darwin' and root.parent.name == 'Resources' and root.parents[1].name == 'Contents':
                return root.parents[3]
            return root.parent
        if sys.platform == 'darwin' and root.name == 'MacOS' and root.parent.name == 'Contents':
            root = root.parents[2]
        return root
    for root in Path(__file__).resolve().parents:
        if (root / 'src/application_paths.py').is_file():
            return root
    raise ValueError('Specify --config-dir <RenpyLens data directory> or RENPYLENS_CONFIG_DIR')


def _resource_directory(*relative_paths):
    roots = [Path(__file__).resolve().parent, Path(__file__).resolve().parent.parent]
    try: roots.insert(0, application_directory())
    except ValueError: pass
    roots.extend(root for root in Path(__file__).resolve().parents if (root/'python-sdk').is_dir() or (root/'plugin_development').is_dir())
    for root in dict.fromkeys(roots):
        for relative in relative_paths:
            candidate = root / relative
            if candidate.is_dir(): return candidate
    return None


def development_kit_directory():
    return _resource_directory('assets/plugin_development', 'plugin_development')


def documentation_directory():
    kit = development_kit_directory()
    if kit and (kit/'docs').is_dir(): return kit/'docs'
    return _resource_directory('docs')


def examples_directory():
    kit = development_kit_directory()
    if kit and (kit/'examples').is_dir(): return kit/'examples'
    return _resource_directory('assets/plugin_examples', 'examples')


def skill_path():
    kit = development_kit_directory()
    if kit:
        for relative in ('skills/renpylens-plugin-development/SKILL.md', 'SKILL.md'):
            candidate = kit/relative
            if candidate.is_file(): return candidate
    return None


def sdk_version():
    from importlib.metadata import version, PackageNotFoundError
    try: return version('renpylens-sdk')
    except PackageNotFoundError:
        import tomllib
        for root in Path(__file__).resolve().parents:
            for relative in ('pyproject.toml', 'scripts/plugin_sdk_pyproject.toml'):
                candidate = root/relative
                if candidate.is_file():
                    project = tomllib.loads(candidate.read_text('utf-8')).get('project', {})
                    if project.get('name') == 'renpylens-sdk': return project.get('version')
    return None
