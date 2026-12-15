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
