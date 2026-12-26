"""Launch the Tauri desktop, without importing the retired Qt desktop."""
from pathlib import Path
import errno
import hashlib
import json
import os
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from urllib.parse import urlsplit


BUILD_OUTPUTS = ('renpylens-desktop.exe', 'WebView2Loader.dll')
RETIRED_OUTPUT_MARKER = '.renpylens-stale-'


def application_root():
    if getattr(sys, 'frozen', False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parents[1]


def desktop_executable(root=None, platform=None):
    root = Path(root) if root is not None else application_root()
    platform = sys.platform if platform is None else platform
    override = os.environ.get('RENPYLENS_DESKTOP')
    if override:
        return Path(override)
    if platform == 'win32':
        return root / 'RenpyLens.exe'
    if platform == 'darwin':
        return root / 'RenpyLens.app/Contents/MacOS/RenpyLens'
    return root / 'RenpyLens'


def source_environment(root):
    """Load optional machine-local development paths without changing system PATH."""
    env = os.environ.copy()
    # A reused Cargo binary may still contain the checkout's previous location.
    env['RENPYLENS_SOURCE_ROOT'] = str(root.resolve())
    config_path = root / '.renpylens-dev.json'
    config = {}
    if config_path.is_file():
        try:
            config = json.loads(config_path.read_text(encoding='utf-8-sig'))
        except ValueError as error:
            raise ValueError(f'Invalid {config_path.name}: {error}') from error
        if not isinstance(config, dict):
            raise ValueError(f'Invalid {config_path.name}: expected a JSON object')

    def local_path(value):
        return str((root / Path(value).expanduser()).resolve())

    for field in ('cargo_home', 'rustup_home', 'cargo_target_dir'):
        if field in config:
            env.setdefault(field.upper(), local_path(config[field]))
    if 'rustup_toolchain' in config:
        env.setdefault('RUSTUP_TOOLCHAIN', config['rustup_toolchain'])

    cargo_home = Path(env.get('CARGO_HOME', str(Path.home() / '.cargo')))
    env['PATH'] = os.pathsep.join([
        str(cargo_home / 'bin'),
        *(local_path(path) for path in config.get('paths', [])),
        env.get('PATH', ''),
    ])
    return env


def source_target_directory(root, env):
    """Keep machine-dependent Cargo artifacts outside the synced checkout."""
    if sys.platform == 'win32':
        cache = Path(env.get('LOCALAPPDATA', Path.home() / 'AppData/Local'))
    elif sys.platform == 'darwin':
        cache = Path.home() / 'Library/Caches'
    else:
        cache = Path(env.get('XDG_CACHE_HOME', Path.home() / '.cache'))
    identity = os.path.normcase(str(root.resolve()))
    checkout = hashlib.sha256(identity.encode('utf-8')).hexdigest()[:12]
    return cache / 'RenpyLens/development' / checkout / 'cargo-target'


def source_python_error(root=None):
    """Probe a candidate interpreter against required packaged Python plugins."""
    if sys.version_info < (3, 11):
        return 'Python 3.11+ is required.'
    root = application_root() if root is None else Path(root)
    from plugin_runtime.feature_packages import REQUIRED_PLUGINS
    from plugin_runtime.source_packages import native_package_directory
    from renpylens_sdk.paths import profile_directory
    profile = profile_directory()
    current = 'cp%d%d' % sys.version_info[:2]
    for plugin_id in sorted(REQUIRED_PLUGINS):
        path = native_package_directory(plugin_id, project=root, profile=profile) / 'plugin.json'
        if not path.is_file():
            continue
        try:
            manifest = json.loads(path.read_text(encoding='utf-8'))
        except (OSError, ValueError):
            continue  # The plugin registry reports malformed manifests in the app.
        if not isinstance(manifest, dict) or manifest.get('id') != plugin_id:
            continue
        from plugin_runtime.launchers import platform_key
        if manifest.get('platforms') and platform_key() not in manifest['platforms']:
            continue
        runtime = manifest.get('runtime', {})
        abi = runtime.get('python_abi')
        if runtime.get('kind') == 'python' and abi and abi not in (current, 'abi3'):
            return (f'{manifest["id"]} requires Python ABI {abi}; '
                    f'{sys.executable} uses {current}.')
    return ''


def check_runtime_dependencies():
    from importlib.metadata import version
    from packaging.version import Version

    for name, minimum in (('Pillow', '13.0.0'), ('certifi', '2026.10.18')):
        installed = version(name)
        if Version(installed) < Version(minimum):
            raise RuntimeError(f'{name} {minimum} or later is required; found {installed}.')


def check_source_outputs(root, env):
    """Free Windows output names without terminating their current users.

    Windows permits renaming a loaded image even when its mapping denies writes.
    Keep that image intact until Windows releases it, so Cargo can create a new
    output at the original path. build.rs also does this for direct CLI/rebuilds.
    """
    if sys.platform != 'win32':
        return
    target = Path(env.get('CARGO_TARGET_DIR', 'target'))
    if not target.is_absolute():
        target = root / 'desktop/src-tauri' / target
    if env.get('CARGO_BUILD_TARGET'):
        target /= env['CARGO_BUILD_TARGET']
    directory = target / 'debug'
    # Cargo hard-links the executable from deps/. Both names can address the
    # active image, including when the top-level name has already been retired.
    linker_outputs = directory / 'deps'
    outputs = [*(directory / name for name in BUILD_OUTPUTS),
               *linker_outputs.glob('renpylens_desktop-*.exe')]
    # Only our retired build files are eligible; an image still mapped by
    # Windows stays here until a subsequent launch can remove it.
    retired_files = [*(path for name in BUILD_OUTPUTS
                       for path in directory.glob(name + RETIRED_OUTPUT_MARKER + '*')),
                     *linker_outputs.glob('renpylens_desktop-*.exe' + RETIRED_OUTPUT_MARKER + '*')]
    for retired in retired_files:
        try:
            retired.unlink()
        except OSError:
            pass
    for path in outputs:
        if path.is_file():
            try:
                with path.open('r+b'):
                    pass
            except PermissionError:
                retired = path.with_name(
                    f'{path.name}{RETIRED_OUTPUT_MARKER}{os.getpid()}-{time.time_ns()}')
                try:
                    path.rename(retired)
                except OSError as error:
                    raise PermissionError(
                        f'Windows could not replace the desktop build output:\n{path}\n'
                        f'{error}\n'
                        'Close the background renpylens-desktop.exe and retry. '
                        'If no process remains, restart Windows to release the file.'
                    ) from error
                print(f'Retired locked build output: {path.name}', flush=True)


def source_dev_config(desktop):
    """Keep Vite and the native webview on the same available loopback port."""
    config = json.loads((desktop / 'src-tauri/tauri.conf.json').read_text(encoding='utf-8'))
    build = config['build']
    url = urlsplit(build['devUrl'])
    explicit = os.environ.get('RENPYLENS_DEV_FRONTEND_PORT')
    if explicit is not None:
        if url.hostname != '127.0.0.1':
            raise ValueError('RENPYLENS_DEV_FRONTEND_PORT requires a 127.0.0.1 devUrl')
        if not (isinstance(explicit, str) and explicit.isascii() and explicit.isdecimal()
                and 1024 <= int(explicit) <= 65535):
            raise ValueError('RENPYLENS_DEV_FRONTEND_PORT must be an integer from 1024 to 65535')
        port = int(explicit)
    else:
        port = url.port
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        try:
            probe.bind((url.hostname, port))
            probe.listen()
        except OSError as error:
            if explicit is not None:
                raise OSError(
                    f'RENPYLENS_DEV_FRONTEND_PORT: 127.0.0.1:{port} unavailable: {error}'
                ) from error
            if error.errno not in (errno.EACCES, errno.EADDRINUSE):
                raise
            # Ask the OS for an available port, including on Windows where a
            # non-listening outbound socket can reserve the default port.
            with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as fallback:
                fallback.bind((url.hostname, 0))
                fallback.listen()
                port = fallback.getsockname()[1]
            print(f'Development port {url.port} unavailable; using {port}.', flush=True)
    return {'build': {
        'devUrl': url._replace(netloc=f'{url.hostname}:{port}').geturl(),
        'beforeDevCommand': f'{build["beforeDevCommand"]} --port {port}',
    }}


def launch_source(root, arguments):
    """Run the installed local Tauri CLI; no global pnpm shim is needed."""
    started = time.perf_counter()
    error = source_python_error(root)
    checked = time.perf_counter()
    if error:
        print(error, file=sys.stderr)
        return 1
    desktop = root / 'desktop'
    cli = desktop / 'node_modules/@tauri-apps/cli/tauri.js'
    vite = desktop / 'node_modules/vite/bin/vite.js'
    if not cli.is_file() or not vite.is_file():
        print('Desktop development dependencies are missing.\n'
              'Run pnpm install in the RenpyLens project directory.', file=sys.stderr)
        return 1

    env = source_environment(root)
    # Cargo fingerprints are not a portable cache. Sync tools can mix .rmeta
    # and .rlib from different machines while leaving the same artifact names.
    env.setdefault('CARGO_TARGET_DIR', str(source_target_directory(root, env)))
    node = shutil.which('node', path=env['PATH'])
    if node is None:
        print('Node.js was not found. Install Node.js 22.12+ for source development.',
              file=sys.stderr)
        return 1
    if shutil.which('cargo', path=env['PATH']) is None:
        print('Rust / Cargo was not found.\n'
              'Install the Rust toolchain and Tauri platform prerequisites, '
              'or configure existing paths in .renpylens-dev.json.', file=sys.stderr)
        return 1

    env.pop('RENPYLENS_DEV_NATIVE_PACKAGES', None)
    if sys.platform == 'win32' and (root / 'native_plugins').is_dir():
        cache = source_target_directory(root, env).with_name('native-plugins')
        prepared = subprocess.run([sys.executable, str(root / 'scripts/prepare_dev_native.py'), str(cache)],
                                  cwd=root, env=env, stdout=subprocess.PIPE, text=True, encoding='utf-8')
        if prepared.returncode:
            return prepared.returncode
        env['RENPYLENS_DEV_NATIVE_PACKAGES'] = json.dumps(json.loads(prepared.stdout))

    check_source_outputs(root, env)

    probe_started = time.perf_counter()
    # Imports may resolve the profile. Only the desktop bootstraps real data.
    with tempfile.TemporaryDirectory(prefix='renpylens-source-probe-') as profile:
        probe = subprocess.run(
            [sys.executable, '-c',
             'from desktop_launcher import check_runtime_dependencies; check_runtime_dependencies(); '
             'from core.application import ApplicationCore; '
             'from protocol_generated import validate_request; '
             'from PIL import Image, ImageOps; '
             'from fontTools.ttLib import TTFont; '
             'from fontTools.varLib.instancer import instantiateVariableFont; '
             'from ocr.providers import load_local_runtime; load_local_runtime()'],
            cwd=root / 'src', env={**env, 'PYTHONIOENCODING': 'utf-8', 'RENPYLENS_CONFIG_DIR': profile},
            capture_output=True, text=True, encoding='utf-8', errors='replace',
        )
    probed = time.perf_counter()
    # Inherit durations only. The Rust host owns the persistent startup journal.
    env['RENPYLENS_LAUNCH_CLOCK_NS'] = str(round(started * 1_000_000_000))
    env['RENPYLENS_LAUNCH_ABI_MS'] = str(round((checked - started) * 1000))
    env['RENPYLENS_LAUNCH_SETUP_MS'] = str(round((probe_started - checked) * 1000))
    env['RENPYLENS_LAUNCH_PROBE_MS'] = str(round((probed - probe_started) * 1000))
    if probe.returncode:
        print(f'Python core could not load using {sys.executable}:\n'
              f'{probe.stderr.strip() or "Process exited with code " + str(probe.returncode)}\n'
              f'Install core dependencies with:\n"{sys.executable}" -m pip install '
              f'-r "{root / "requirements-core.txt"}"', file=sys.stderr)
        return 1

    env['RENPYLENS_PYTHON'] = sys.executable
    env['PATH'] = os.pathsep.join([str(Path(node).parent), env['PATH']])
    print('Starting RenpyLens Tauri desktop (source development).\n'
          'The first launch compiles the desktop host; keep this terminal open.\n'
          f'Local desktop build cache: {env["CARGO_TARGET_DIR"]}', flush=True)
    # The first separator selects cargo arguments; the second selects app arguments.
    command = [node, str(cli), 'dev', '--config', json.dumps(source_dev_config(desktop))]
    if arguments:
        command.extend(['--', '--', *arguments])
    return subprocess.call(command, cwd=desktop, env=env)


def main(arguments=None):
    root = application_root()
    executable = desktop_executable()
    args = sys.argv[1:] if arguments is None else arguments
    try:
        if executable.is_file():
            return subprocess.call([str(executable), *args])
        # An explicit override must not silently launch a different desktop.
        if not os.environ.get('RENPYLENS_DESKTOP') and not getattr(sys, 'frozen', False) \
                and (root / 'desktop/src-tauri/Cargo.toml').is_file():
            return launch_source(root, args)
        print(f'RenpyLens Tauri desktop was not found: {executable}\n'
              'Portable distributions must include the desktop host and shared runtime.',
              file=sys.stderr)
        return 1
    except (OSError, ValueError) as error:
        print(str(error), file=sys.stderr)
        return 1


if __name__ == '__main__':
    if sys.argv[1:] == ['--check-source-python']:
        error = source_python_error()
        if error:
            print(error, file=sys.stderr)
        raise SystemExit(bool(error))
    raise SystemExit(main())
