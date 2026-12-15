# PyInstaller onedir recipe. Only run when packaging is explicitly requested.
from pathlib import Path
import os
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
a=Analysis([str(root/'src/runtime.py')],pathex=[str(root/'src')],binaries=binaries,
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
# PyInstaller initializes QtCore even in a frozen core/worker process. Replace
# Qt's private copies too, because Windows searches beside Qt5Core.dll first.
a.binaries=[(destination,msvc_libraries.get(Path(destination).name.lower(),source),kind)
            for destination,source,kind in a.binaries]
a.binaries=[row for row in a.binaries if include_resource(row[0])]
a.datas=[row for row in a.datas if include_resource(row[0])]
pyz=PYZ(a.pure)
with reuse_upx_output(upx_enabled):
    exe=EXE(pyz,a.scripts,[],exclude_binaries=True,name='RenpyLensRuntime',console=False,upx=upx_enabled)
    coll=COLLECT(exe,a.binaries,a.datas,name='RenpyLensRuntime',upx=upx_enabled)
