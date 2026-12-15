"""Build an ordinary native Python plugin with its target CPython interpreter."""
import argparse
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import platform
import re
import shutil
import subprocess
import sys
import sysconfig
import tempfile


def native_source_file(source, module):
    if not module.isidentifier():
        raise ValueError('Native entrypoint must be a single module')
    source_file = source / (module + '.pyx')
    if not source_file.is_file():
        source_file = source / (module + '.py')
    if not source_file.is_file():
        raise ValueError('Missing native plugin source: ' + str(source_file))
    return source_file


def native_source_fingerprint(source, source_file):
    inputs = {}

    def collect(path):
        path = path.resolve()
        if path not in inputs:
            data = path.read_bytes()
            inputs[path] = hashlib.sha256(data).hexdigest()
            for name in re.findall(r'^\s*include\s+[\'"]([^\'"]+)[\'"]', data.decode('utf-8'), re.M):
                collect(path.parent / name)

    collect(source_file)
    if len(inputs) == 1:
        return {'source_sha256': inputs[source_file.resolve()]}
    relative = {os.path.relpath(path, source).replace('\\', '/'): value for path, value in inputs.items()}
    return {'source_inputs': relative,
            'source_sha256': hashlib.sha256(json.dumps(relative, sort_keys=True).encode()).hexdigest()}


def build(source, output, *, tools=None, work=None, compiler_tools=None):
    source, output = Path(source).resolve(), Path(output).resolve()
    metadata = json.loads((source / 'plugin.json').read_text(encoding='utf-8'))
    module = metadata['entrypoint'].split(':', 1)[0]
    source_file = native_source_file(source, module)
    fingerprint = native_source_fingerprint(source, source_file)

    if tools:
        sys.path.insert(0, str(Path(tools).resolve()))
    import Cython
    from Cython.Compiler.Main import CompilationOptions, compile, default_options

    if compiler_tools:
        sys.path.append(str(Path(compiler_tools).resolve()))
    zig_module = importlib.util.find_spec('ziglang')
    zig = Path(zig_module.origin).parent / ('zig.exe' if os.name == 'nt' else 'zig') if zig_module else None
    compiler = [str(zig), 'cc'] if zig and zig.is_file() else [os.environ.get('CC', 'cc')]
    if work:
        Path(work).mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix=module+'-', dir=work) as temporary:
        stage = Path(temporary)
        generated = stage / (module + '.c')
        options = CompilationOptions(default_options, output_file=str(generated), language_level=3,
                                     compiler_directives={'embedsignature': False, 'binding': True})
        if compile(str(source_file), options=options).num_errors:
            raise RuntimeError('Cython compilation failed')
        extension = stage / (module + sysconfig.get_config_var('EXT_SUFFIX'))
        command = [*compiler, '-shared', '-O2', '-I'+sysconfig.get_config_var('INCLUDEPY'),
                   str(generated), '-o', str(extension)]
        if os.name == 'nt':
            if platform.machine().lower() not in ('amd64', 'x86_64'):
                raise RuntimeError('This Windows toolchain currently supports x64 only')
            command += ['-target', 'x86_64-windows-gnu',
                        str(Path(sys.base_prefix)/'libs'/f'python{sys.version_info.major}{sys.version_info.minor}.lib')]
        elif sys.platform == 'darwin':
            command += ['-undefined', 'dynamic_lookup']
        else:
            command += ['-fPIC']
        subprocess.run(command, check=True)
        output.mkdir(parents=True, exist_ok=True)
        forbidden = [p for p in output.rglob('*') if p.is_file()
                     and p.suffix.lower() in ('.py', '.pyc', '.pyx', '.pxi', '.c', '.cpp', '.pdb')]
        if forbidden:
            raise ValueError('Non-distributable source/debug files: ' + str(forbidden))
        for previous in output.glob(module+'.*'):
            if previous.suffix.lower() in ('.pyd', '.so'):
                previous.unlink()
        shipped = Path(shutil.copy2(extension, output / extension.name))

    machine = platform.machine().lower()
    machine = {'amd64': 'x64', 'x86_64': 'x64', 'aarch64': 'arm64'}.get(machine, machine)
    system = {'win32': 'windows', 'darwin': 'macos'}.get(sys.platform, sys.platform)
    metadata['platforms'] = [system+'-'+machine]
    metadata['runtime'] = {'kind': 'python', 'python_abi': f'cp{sys.version_info.major}{sys.version_info.minor}'}
    manifest = {'plugin_id': metadata['id'], 'python': platform.python_version(),
                'platform': metadata['platforms'][0], 'cython': Cython.__version__,
                'binary_sha256': hashlib.sha256(shipped.read_bytes()).hexdigest(), 'binary': shipped.name,
                **fingerprint}
    (output/'plugin.json').write_text(json.dumps(metadata, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
    (output/'build-info.json').write_text(json.dumps(manifest, indent=2)+'\n', encoding='utf-8')
    return manifest


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('source', type=Path)
    parser.add_argument('output', type=Path)
    parser.add_argument('--tools', type=Path)
    parser.add_argument('--work', type=Path)
    args = parser.parse_args()
    print(json.dumps(build(args.source, args.output, tools=args.tools, work=args.work), indent=2))
