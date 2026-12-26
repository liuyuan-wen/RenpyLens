"""Portable layout recipe. Defaults to a dry run; never builds executables."""
import argparse
import hashlib
import json
from pathlib import Path
import plistlib
import shutil
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT/'src'))
from plugin_runtime.feature_packages import GAME_TOOL_PLUGIN_IDS, PREINSTALLED_PLUGIN_IDS
from plugin_runtime.source_packages import native_distribution_directory
from renpylens_sdk.developer import check_plugin
from renpylens_sdk.native_guests import GUEST_CAPABILITIES, guest_resource_roots
from update_manifest import checked_stat, create_manifest, json_bytes, scan_files

PLATFORMS = {
    'windows-x64': ('RenpyLens.exe','runtime','WebView2 Evergreen Runtime'),
    'macos-arm64': ('RenpyLens.app/Contents/MacOS/RenpyLens','RenpyLens.app/Contents/Resources/runtime','macOS 14+, system WKWebView'),
    'macos-x64': ('RenpyLens.app/Contents/MacOS/RenpyLens','RenpyLens.app/Contents/Resources/runtime','macOS 14+, system WKWebView'),
    'linux-x64': ('RenpyLens','runtime','Ubuntu 24.04: libwebkit2gtk-4.1-0, libgtk-3-0, libayatana-appindicator3-1; X11 for full window integration'),
}


def layout(platform, host, runtime):
    executable, destination, requirements = PLATFORMS[platform]
    return {'platform':platform,'files':[{'source':str(host),'destination':executable},
                                      {'source':str(runtime),'destination':destination}],
            'requirements':requirements,
            **({'runtime_entries':['RenpyLensRuntime.exe', 'RenpyLensCLI.exe']}
               if platform == 'windows-x64' else {})}


def _native_build_files(directory, package_root):
    manifest, build_info = directory/'plugin.json', directory/'build-info.json'
    metadata = json.loads(manifest.read_text(encoding='utf-8'))
    build = json.loads(build_info.read_text(encoding='utf-8'))
    name = build['binary']
    binary = directory/name
    if (Path(name).name != name or binary.suffix not in {'.pyd', '.so', '.node'}
            or any(not path.resolve().is_relative_to(package_root) for path in (manifest, build_info, binary))
            or metadata['id'] != build['plugin_id']
            or hashlib.sha256(binary.read_bytes()).hexdigest() != build['binary_sha256']):
        raise ValueError(f'Invalid native plugin build: {directory}')
    return manifest, build_info, binary


def _game_tool_files(package):
    check_plugin(package)
    paths = [package/'plugin.json', package/'plugin.py', package/'ui/index.html', package/'LICENSE']
    for directory, pattern in (('game', '*'), ('locales', '*.json'), ('ui/assets', '*')):
        suffixes = {'.py', '.js'} if directory == 'game' else {'.json'} if directory == 'locales' else {'.js', '.css'}
        paths.extend(path for path in sorted((package/directory).glob(pattern))
                     if path.suffix in suffixes and path.is_file() and '.sync-conflict-' not in path.name)
    if not all(path.is_file() and path.resolve().is_relative_to(package) for path in paths):
        raise ValueError(f'Invalid game tool resources: {package}')
    if not any(path.parent == package/'ui/assets' and path.suffix == '.js' for path in paths):
        raise ValueError(f'Build the game tool UI before packaging: {package}')
    return paths


def preinstalled_files(project_root, platform):
    files = []
    project_root = Path(project_root).resolve()
    for plugin_id in sorted(PREINSTALLED_PLUGIN_IDS):
        package = (project_root/'plugins'/plugin_id if plugin_id in GAME_TOOL_PLUGIN_IDS
                   else native_distribution_directory(plugin_id, project=project_root))
        if package.resolve() != package:
            raise ValueError(f'Expected a local plugin directory: {package}')
        metadata = json.loads((package/'plugin.json').read_text(encoding='utf-8'))
        if metadata['id'] != plugin_id:
            raise ValueError(f'Unexpected plugin ID in {package}')
        if platform not in metadata.get('platforms', [platform]):
            if platform == 'windows-x64':
                raise ValueError(f'{plugin_id} has no {platform} build')
            continue
        if plugin_id in GAME_TOOL_PLUGIN_IDS:
            files.extend(_game_tool_files(package))
            files.extend(path for path in package.glob('README.md'))
            files.extend(path for path in (package/'frontend').iterdir()
                         if path.is_file() and path.suffix in {'.ts','.tsx','.json','.mjs','.html'})
            continue
        expected = {kind for service, kind in GUEST_CAPABILITIES if service in metadata['services']['provides']}
        if expected != {entry['kind'] for entry in metadata.get('native_guests', [])}:
            raise ValueError(f'Incomplete native guest declarations: {package}')
        license_file = package / 'LICENSE'
        if not license_file.is_file() or license_file.resolve().parent != package or license_file.read_bytes() != (
            ROOT / 'assets/licenses/RenpyLens-Official-Plugins.txt'
        ).read_bytes():
            raise ValueError(f'Missing or outdated official plugin license: {package}')
        files.append(license_file)
        files.extend(_native_build_files(package, package))
        for root in guest_resource_roots(package, metadata):
            for info in sorted(root.rglob('build-info.json')):
                files.extend(_native_build_files(info.parent, package))
    return [{'source':str(path), 'destination':(Path(PLATFORMS[platform][1])/'plugins'/path.relative_to(
             project_root / ('plugins' if path.is_relative_to(project_root/'plugins') else 'bundled_plugins'))).as_posix()}
            for path in files]


def component_sources(project_root):
    profile = json.loads((project_root/'profiles/default.json').read_text(encoding='utf-8'))
    root = project_root/'plugins'
    paths = []
    for owner in profile['components']:
        package = root/owner
        paths.extend(path for path in package.rglob('*')
                     if path.is_file() and path.suffix in {'.py','.json','.tsx','.md'})
    return paths


def component_files(project_root, platform):
    root = project_root/'plugins'
    return [{'source':str(path),'destination':(Path(PLATFORMS[platform][1])/'plugins'/path.relative_to(root)).as_posix()}
            for path in component_sources(project_root)]


def assemble(platform, host, runtime, output, version, *, host_libraries=(), project_root=ROOT, updater=None):
    plan = layout(platform,host,runtime)
    if updater is not None:
        if platform != 'windows-x64' or not Path(updater).is_file():
            raise ValueError('Provide a Windows updater executable')
        plan['files'].append({'source':str(updater), 'destination':'renpylens-updater.exe'})
    plan['files'].extend({'source':str(path),'destination':Path(path).name} for path in host_libraries)
    project_root = Path(project_root).resolve()
    plan['files'].extend(preinstalled_files(project_root, platform))
    plan['files'].extend(component_files(project_root, platform))
    plan['version'] = version
    output = Path(output)
    if output.exists():
        raise FileExistsError('Choose a new output directory')
    runtime = Path(runtime)
    if not Path(host).is_file() or not runtime.is_dir():
        raise FileNotFoundError('Provide an already built host and shared runtime directory')
    if platform == 'windows-x64':
        scan_files(runtime)
        for item in plan['files']:
            checked_stat(item['source'])
    def ignore_old_seeds(directory, _):
        return ['native_plugins', 'bundled_plugins'] if Path(directory) == runtime/'_internal/assets' else []

    output.mkdir(parents=True)
    for item in plan['files']:
        source, destination = Path(item['source']),output/item['destination']
        destination.parent.mkdir(parents=True,exist_ok=True)
        if source.is_dir():
            shutil.copytree(source,destination,symlinks=True,ignore=ignore_old_seeds)
        else:
            shutil.copy2(source,destination)
    if platform.startswith('macos'):
        contents = output/'RenpyLens.app/Contents'
        with (contents/'Info.plist').open('wb') as stream:
            plistlib.dump({'CFBundleName':'RenpyLens','CFBundleDisplayName':'RenpyLens',
                'CFBundleIdentifier':'io.renpylens.desktop','CFBundleExecutable':'RenpyLens',
                'CFBundlePackageType':'APPL','CFBundleShortVersionString':version.lstrip('v'),
                'LSMinimumSystemVersion':'14.0','NSHighResolutionCapable':True},stream)
    for name in ('LICENSE', 'LICENSE-PLUGIN-EXCEPTION.md'):
        shutil.copy2(ROOT / name, output / name)
    (output/'SYSTEM-REQUIREMENTS.txt').write_text(plan['requirements']+'\n',encoding='utf-8')
    manifest = {**plan, 'files': [{'destination': item['destination']} for item in plan['files']]}
    if platform == 'windows-x64':
        manifest = create_manifest(output, version, plan['requirements'])
    (output/'portable-manifest.json').write_bytes(json_bytes(manifest))
    return plan


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('platform',choices=PLATFORMS)
    parser.add_argument('--host',type=Path,required=True)
    parser.add_argument('--runtime',type=Path,required=True)
    parser.add_argument('--output',type=Path)
    parser.add_argument('--version',default='v2.1.1')
    parser.add_argument('--assemble',action='store_true')
    args=parser.parse_args()
    if args.assemble:
        if not args.output:parser.error('--assemble requires --output')
        print(json.dumps(assemble(args.platform,args.host,args.runtime,args.output,args.version),indent=2))
    else:
        print(json.dumps(layout(args.platform,args.host,args.runtime),indent=2))
