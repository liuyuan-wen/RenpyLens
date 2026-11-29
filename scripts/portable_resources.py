"""Guest assets and dependency boundaries for frozen runtimes."""
import ast
from pathlib import PurePosixPath

QT_LOCALES = {'zh_CN', 'zh_TW', 'en', 'ja', 'ko', 'ru'}
PUBLIC_GUEST_ASSETS = (
    '_translator_hook.rpy', 'RenpyLensBridge.js', 'RenpyAttach.js', 'NwjsAttach.js',
    'RetouchBridge.js', 'RetouchPresentation.js', 'RetouchHistoryPresentation.js',
    'UnityMonoBridge.js', 'UnityIl2CppBridge.js', 'UnityTextEvents.js', 'UnityPresentation.js',
    'KiriKiri2Bridge.js', 'KiriKiri2Presentation.js', 'KiriKiri2Presentation.tjs', 'KiriKiriZRuntime.tjs',
    'NativeTextRuntime.js', 'NativeTextStream.js', 'GdiTextBridge.js', 'ClickteamDialoguePresentation.js',
    'UnrealBridge.js', 'UnrealDialoguePresentation.js',
    'System4Bridge.js', 'System4SpritePresentation.js', 'System4PartsPresentation.js',
    'AliceLegacyBridge.js', 'System3Presentation.js', 'XSystem35Presentation.js',
    'System39Bridge.js', 'System39Presentation.js', 'MajiroBridge.js',
    'VisualNovelGdiBridge.js', 'NScripterPresentation.js', 'OnscripterBridge.js', 'OnscripterPresentation.js',
    'YurisCapture.js', 'YurisPresentation.js',
    'ArtemisBridge.js', 'ArtemisObserver.lua', 'ArtemisPresentation.lua',
    'CatSystem2Bridge.js', 'CatSystem2Presentation.js',
    'RGSS3Bridge.js', 'RGSS3Observer.rb', 'RGSS3Presentation.rb',
    'GodotBridge.gd', 'GodotBridge3.gd', 'YofuBridge.js',
)
PRIVATE_CAPTURE_MODULES = ('native_engines.experimental_capture', 'native_engines.luna_compat')


def include_module(name):
    return not any(name == private or name.startswith(private + '.') for private in PRIVATE_CAPTURE_MODULES)


def source_plugin_host_imports(project):
    from scripts.portable_layout import GAME_TOOL_PLUGIN_IDS, component_sources

    # The frozen host loads component code from its shipped source directory.
    # PyInstaller cannot see those imports by analysing the host entrypoint.
    src = project/'src'
    sources = [path for path in component_sources(project) if path.suffix == '.py']
    sources.extend(project/'plugins'/owner/'plugin.py' for owner in sorted(GAME_TOOL_PLUGIN_IDS))
    candidates = set()
    for path in sources:
        for item in ast.walk(ast.parse(path.read_bytes(), filename=str(path))):
            if isinstance(item, ast.Import):
                candidates.update(alias.name for alias in item.names)
            elif isinstance(item, ast.ImportFrom) and not item.level and item.module:
                candidates.add(item.module)
                candidates.update(f'{item.module}.{alias.name}' for alias in item.names if alias.name != '*')

    imports = []
    for name in sorted(candidates):
        path = src.joinpath(*name.split('.'))
        if include_module(name) and (path.with_suffix('.py').is_file() or (path/'__init__.py').is_file()):
            imports.append(name)
    return imports


def include_resource(name):
    path = PurePosixPath(str(name).replace('\\', '/'))
    if any('.sync-conflict-' in part for part in path.parts):
        return False
    if path.parts[:2] == ('onnxruntime', 'capi') and path.name == 'onnxruntime.dll':
        return False
    if path.parts[:1] == ('cv2',) and path.match('opencv_videoio_ffmpeg*.dll'):
        return False
    if path.parts[:3] == ('PyQt5', 'Qt5', 'translations'):
        return any(path.stem.endswith('_' + locale) for locale in QT_LOCALES)
    return True
