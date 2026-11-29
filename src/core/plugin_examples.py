"""Bundled SDK examples and the selection offered by the desktop installer."""
from pathlib import Path
import tempfile
import zipfile
from i18n import resource_path, manager
from plugin_manager import read_manifest


DESKTOP_EXAMPLES = (
    'application-command',
    'text-roundtrip',
    'media-candidates',
    'declarative-panel',
    'react-panel',
    'http-translator',
)


def manifests(folders=None):
    root = resource_path('assets', 'plugin_examples')
    if folders is None:
        folders = sorted(path.parent.name for path in root.glob('*/plugin.json'))
    return [read_manifest(root / folder) for folder in folders]


def examples():
    locale=manager().locale
    return [{'id':item.id,'name':item.text('name',locale),'description':item.text('description',locale),
             'usage':item.text('usage',locale)} for item in manifests(DESKTOP_EXAMPLES) if not item.error]


def install(install_archive, plugin_id):
    manifest=next((item for item in manifests() if item.id==plugin_id and not item.error),None)
    if manifest is None:
        raise ValueError('Unknown bundled template')
    with tempfile.TemporaryDirectory(prefix='renpylens-example-') as directory:
        archive=Path(directory)/'plugin.zip'
        with zipfile.ZipFile(archive,'w',zipfile.ZIP_DEFLATED) as package:
            for path in manifest.path.rglob('*'):
                relative=path.relative_to(manifest.path)
                if path.is_file() and not any(part in {'frontend','node_modules','__pycache__','.git'} for part in relative.parts):
                    package.write(path,str(Path(manifest.id)/relative))
        return install_archive(str(archive))
