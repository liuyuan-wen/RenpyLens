# PyInstaller onedir recipe. Only run when packaging is explicitly requested.
from pathlib import Path
import os
import json
import shutil
import zipfile
from contextlib import nullcontext
from unittest.mock import patch
from PyInstaller.config import CONF
import ssl
import sys
from PyInstaller.utils.hooks import collect_submodules, collect_dynamic_libs, collect_data_files, copy_metadata
from PyQt5.QtCore import QLibraryInfo
root=Path(SPECPATH).parent
sys.path.insert(0,str(root))
sys.path.insert(0,str(root/"src"))
sys.path.insert(0,str(root/'scripts'))
from portable_resources import (include_module, include_resource, PRIVATE_CAPTURE_MODULES,
                                PUBLIC_GUEST_ASSETS, QT_LOCALES, source_plugin_host_imports)
from upx_cache import reuse_upx_output
upx_enabled=sys.platform=='win32' and bool(os.environ.get('RENPYLENS_BUILD_UPX_DIR'))
translations=Path(QLibraryInfo.location(QLibraryInfo.TranslationsPath))
qt_data=[(str(path),'assets/qt_translations') for locale in sorted(QT_LOCALES)
         if (path:=translations/f'qtbase_{locale}.qm').is_file()]
# Conda's Expat DLL is outside the executable's directory on some installs.
binaries=[]
msvc_libraries={}
if sys.platform=='win32':
    for prefix in dict.fromkeys((sys.prefix,sys.base_prefix,str(Path(sys.executable).parent))):
        for directory in (Path(prefix)/'Library/bin',Path(prefix)/'DLLs',Path(prefix)):
            if (directory/'libexpat.dll').is_file():
                binaries=[(str(directory/'libexpat.dll'),'.')]
                break
        if binaries:break
    # ONNX Runtime needs the installed MSVC runtime; Qt ships older copies.
    system32=Path(os.environ['SystemRoot'])/'System32'
    for name in ('msvcp140.dll','msvcp140_1.dll','vcruntime140.dll','vcruntime140_1.dll'):
        path=system32/name
        if not path.is_file():
            raise FileNotFoundError('Install the Microsoft Visual C++ x64 Redistributable: '+str(path))
        msvc_libraries[name]=str(path)
        binaries.append((str(path),'.'))
hidden=['csv','decimal','asyncio','http.client','urllib.request','xml.etree.ElementTree','sqlite3','ssl','zipfile','statistics','dataclasses','hashlib','tempfile','pathlib']
if sys.platform=='darwin':hidden.extend(['AppKit','Foundation','objc','ScreenCaptureKit','Quartz'])
hidden.extend(collect_submodules('frida'))
hidden.extend(['Crypto.Signature.eddsa', 'Crypto.PublicKey._edwards'])
examples=[]
examples_root = root/'assets/plugin_examples'
for path in examples_root.rglob('*'):
    relative = path.relative_to(examples_root)
    if path.is_file() and not {'frontend', 'node_modules', '__pycache__', '.git'}.intersection(relative.parts):
        examples.append((str(path), str(Path('assets/plugin_examples')/relative.parent)))
for package in ('renpylens_sdk','plugin_runtime','builtin_plugins','renpylens_semantics','core','desktop_runtime','pydantic','av','native_engines','rgss3','Crypto','ocr','fonts','fontTools'):
    hidden.extend(collect_submodules(package, filter=include_module))
# RapidOCR lazily imports its entrypoint. Only its ONNX CPU backend is used.
hidden.extend(['rapidocr.main','rapidocr.inference_engine.onnxruntime','onnxruntime'])
unused = ['onnxruntime.tools','onnxruntime.transformers','onnxruntime.quantization',
          'onnxruntime.datasets','onnxruntime.backend','onnxruntime.training',
          *('rapidocr.inference_engine.'+backend for backend in ('mnn','openvino','paddle','pytorch','tensorrt')),
          'jieba.analyse','jieba.posseg','jieba.lac_small',
          'IPython','jedi','matplotlib','pandas','transformers','torch','tensorflow']
binaries.extend(collect_dynamic_libs('Crypto'))
binaries.extend(collect_dynamic_libs('onnxruntime'))
ocr_data = collect_data_files('rapidocr', excludes=['models/**', '**/*.onnx'])
ocr_data += copy_metadata('rapidocr') + copy_metadata('onnxruntime')
ocr_data += copy_metadata('opencv-python-headless')
sdk_data = collect_data_files('renpylens_sdk')
# The game interpreter needs Python sources, separately from the host's PYZ.
semantics_source = root/'src/renpylens_semantics'
semantics_data = [(str(path), str(Path('assets/renpylens_semantics')/path.relative_to(semantics_source).parent))
                  for path in sorted(semantics_source.rglob('*.py'))]
# Some Python distributions load additional CA files alongside ssl.py.
ssl_data = [(str(path), '.') for path in sorted(Path(ssl.__file__).parent.glob('*.pem'))]
host_analysis=Analysis([str(root/'src/runtime.py')],pathex=[str(root/'src')],binaries=binaries,
    datas=[*((str(root/'assets'/name), 'assets') for name in PUBLIC_GUEST_ASSETS),
           (str(root/'assets/locales'),'assets/locales'),(str(root/'assets/icon.png'),'assets'),
           (str(root/'assets/licenses'),'assets/licenses'),
           (str(root/'assets/fonts'),'assets/fonts'),
           (str(root/'assets/ui'),'assets/ui'),
            (str(root/'assets/update-trust.json'),'assets'),
           (str(root/'assets/plugin_development'),'assets/plugin_development'),
           (str(root/'profiles/default.json'),'profiles'),
           *qt_data,*examples,*ocr_data,*sdk_data,*semantics_data,*ssl_data],
    hiddenimports=sorted(set(hidden+source_plugin_host_imports(root)+['overlay','PyQt5.QtWidgets','PyQt5.QtNetwork','pefile'])),
    hookspath=[str(root/'scripts/pyinstaller_hooks')],
    excludes=['tkinter','unittest',*PRIVATE_CAPTURE_MODULES,*unused])
# Stage only the public projection, never the host SDK. files.json is the
# distribution allowlist maintained by the synchronization checks.
public_sdk_stage = Path(workpath) / 'cli-public'
public_package = public_sdk_stage / 'renpylens_sdk'
public_source = root / 'assets/plugin_development/python-sdk'
public_files = json.loads((root/'assets/plugin_development/files.json').read_text(encoding='utf-8'))
for relative in sorted(public_files):
    path = Path(relative)
    if path.parts[:1] != ('python-sdk',):
        continue
    source = root/'assets/plugin_development'/path
    target = public_package/path.relative_to('python-sdk')
    target.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(source, target)
expected_public = {str(Path(path).relative_to('python-sdk')).replace('\\', '/')
                   for path in public_files if Path(path).parts[:1] == ('python-sdk',)}
if {p.relative_to(public_package).as_posix() for p in public_package.rglob('*') if p.is_file()} != expected_public:
    raise ValueError('Unexpected files in CLI public staging; use a clean build workpath')
if (public_package/'manifest_schema.json').read_bytes() != (public_package/'authoring_manifest.json').read_bytes():
    raise ValueError('CLI manifest must be the public authoring projection')

# Analysis normally prepends the entry script's src directory even before
# pathex. Override that policy for this one Analysis and remove ambient source
# paths as well. Keep separate work dirs: Analysis writes base_library.zip.
cli_workpath = Path(workpath)/'cli-analysis'
cli_workpath.mkdir(parents=True, exist_ok=True)
old_path, old_workpath = sys.path[:], CONF['workpath']
try:
    source_paths = {root.resolve(), (root/'src').resolve(), (root/'scripts').resolve()}
    sys.path[:] = [str(public_sdk_stage)] + [p for p in sys.path
        if p and Path(p).resolve() not in source_paths]
    CONF['workpath'] = str(cli_workpath)
    path_policy = (patch.object(Analysis, '_extend_pathex',
        lambda self, spec_pathex, scripts: [str(public_sdk_stage)])
        if isinstance(Analysis, type) else nullcontext())
    with path_policy:
        cli_analysis = Analysis([str(root/'src/cli_entry.py')],
            pathex=[str(public_sdk_stage)], binaries=[],
            datas=[(str(path), 'assets/plugin_development/python-sdk/'+str(path.relative_to(public_package).parent))
                   for path in sorted(public_package.rglob('*')) if path.is_file() and path.suffix != '.py'],
            hiddenimports=['renpylens_sdk.'+path.stem for path in sorted(public_package.glob('*.py'))
                           if path.stem not in ('__init__', '__main__')]
                          + ['unittest', 'unittest.loader', 'unittest.runner', 'unittest.result',
                             'unittest.mock', 'unittest.signals'],
            hookspath=[], excludes=['tkinter', 'PyQt5', 'PySide6', 'desktop_runtime',
                                    'core', 'plugin_manager', *PRIVATE_CAPTURE_MODULES])
finally:
    sys.path[:] = old_path
    CONF['workpath'] = old_workpath


def validate_cli_modules(rows):
    for name, source, kind in rows:
        if name == 'renpylens_sdk' or name.startswith('renpylens_sdk.'):
            if not Path(source).resolve().is_relative_to(public_package.resolve()):
                raise ValueError('CLI resolved non-public SDK module: '+name)
            relative = Path(source).relative_to(public_package)
            if Path(source).read_bytes() != (public_source/relative).read_bytes():
                raise ValueError('CLI SDK differs from public distribution: '+name)


validate_cli_modules(cli_analysis.pure)
# PyInstaller initializes QtCore even in a frozen core/worker process. Replace
# Qt's private copies too, because Windows searches beside Qt5Core.dll first.
for analysis in (host_analysis, cli_analysis):
    analysis.binaries=[(destination,msvc_libraries.get(Path(destination).name.lower(),source),kind)
                       for destination,source,kind in analysis.binaries if include_resource(destination)]
    analysis.datas=[row for row in analysis.datas if include_resource(row[0])]


def merge_resources(*tables):
    """Merge TOCs by destination; conflicting bytes never silently win."""
    merged = {}
    for table in tables:
        for destination, source, kind in table:
            key = destination.replace('\\', '/').casefold() if sys.platform == 'win32' else destination
            previous = merged.get(key)
            if previous is None:
                merged[key] = (destination, source, kind)
                continue
            _, old_source, old_kind = previous
            if old_kind == kind and (old_source == source or
                kind != 'SYMLINK' and Path(old_source).read_bytes() == Path(source).read_bytes()):
                continue
            if destination == 'base_library.zip' and kind == old_kind == 'DATA':
                # The CLI includes unittest; retain the union of bootstrap modules.
                members = {}
                for archive in (old_source, source):
                    with zipfile.ZipFile(archive) as bundle:
                        for name in bundle.namelist():
                            data = bundle.read(name)
                            if name in members and members[name] != data:
                                raise ValueError('Conflicting base_library.zip member: '+name)
                            members[name] = data
                combined = Path(workpath)/'shared-base_library.zip'
                with zipfile.ZipFile(combined, 'w') as bundle:
                    for name, data in sorted(members.items()):
                        bundle.writestr(name, data)
                merged[key] = (destination, str(combined), kind)
                continue
            raise ValueError('Conflicting shared runtime resource: '+destination)
    return list(merged.values())


# Check binaries and data together too, so cross-kind collisions cannot escape.
shared = merge_resources(host_analysis.binaries, cli_analysis.binaries,
                         host_analysis.datas, cli_analysis.datas)
shared_binaries = [row for row in shared if row[2] in ('BINARY', 'EXTENSION', 'SYMLINK')]
shared_datas = [row for row in shared if row[2] not in ('BINARY', 'EXTENSION', 'SYMLINK')]
host_pyz=PYZ(host_analysis.pure)
cli_pyz=PYZ(cli_analysis.pure)
with reuse_upx_output(upx_enabled):
    host_exe=EXE(host_pyz,host_analysis.scripts,[],exclude_binaries=True,name='RenpyLensRuntime',console=False,upx=upx_enabled)
    cli_exe=EXE(cli_pyz,cli_analysis.scripts,[],exclude_binaries=True,name='RenpyLensCLI',console=True,upx=upx_enabled)
    coll=COLLECT(host_exe,cli_exe,shared_binaries,shared_datas,name='RenpyLensRuntime',upx=upx_enabled)
