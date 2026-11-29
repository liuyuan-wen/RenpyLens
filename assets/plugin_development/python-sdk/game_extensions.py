"""Manifest resource boundaries shared by SDK validation and the native host."""
from pathlib import Path


def extension_resources(plugin_root, extension):
    plugin_root = Path(plugin_root).resolve()
    root = (plugin_root/extension['root']).resolve()
    entry = (root/extension['entry']).resolve()
    if not root.is_relative_to(plugin_root) or root == plugin_root or not root.is_dir():
        raise ValueError('Game extension root must be a directory inside the plugin')
    if not entry.is_relative_to(root) or not entry.is_file():
        raise ValueError('Game extension entry must be a file inside its resource directory')
    expected = '.py' if extension['engines'] == ['renpy'] else '.js'
    if entry.suffix != expected or ('renpy' in extension['engines'] and expected != '.py'):
        raise ValueError('Game extension entry does not match its engine runtime')
    for path in root.rglob('*'):
        if not path.resolve().is_relative_to(root): raise ValueError('Game extension resource escapes its directory')
    return root, entry
