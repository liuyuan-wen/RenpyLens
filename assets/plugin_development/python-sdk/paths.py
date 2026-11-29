"""Public profile location shared by SDK tools and the host."""
import os
import sys
from pathlib import Path


def profile_directory(directory=None):
    if directory or os.environ.get('RENPYLENS_CONFIG_DIR'):
        return Path(directory or os.environ['RENPYLENS_CONFIG_DIR']).expanduser().resolve()
    if sys.platform == 'win32':
        local = os.environ.get('LOCALAPPDATA') or Path.home() / 'AppData' / 'Local'
        return Path(local).resolve() / 'RenpyLens' / 'data'
    return application_directory() / 'data'


def application_directory():
    """Resolve the host location, never the caller's working directory."""
    if os.environ.get('RENPYLENS_APP_DIR'):
        return Path(os.environ['RENPYLENS_APP_DIR']).expanduser().resolve()
    if getattr(sys, 'frozen', False):
        root = Path(sys.executable).resolve().parent
        if root.name == 'RenpyLensRuntime' and root.parent.name == 'runtime':
            root = root.parent.parent
        if sys.platform == 'darwin' and root.name == 'MacOS' and root.parent.name == 'Contents':
            root = root.parents[2]
        return root
    for root in Path(__file__).resolve().parents:
        if (root / 'src/application_paths.py').is_file():
            return root
    raise ValueError('Specify --config-dir <RenpyLens data directory> or RENPYLENS_CONFIG_DIR')
