"""Load the optional guest extension from an explicitly owned installation."""
import json
import os
import platform
import struct
import sys
import zipfile
from .guest_cache import guest_io_path

MODULE = "rl_renpy_prediction"
OWNER = "RenpyLens native guest 1"


def semantics_source_files(source):
    for directory, _dirs, files in os.walk(source):
        for filename in files:
            if filename.endswith('.py'):
                path = os.path.join(directory, filename)
                name = os.path.relpath(path, source).replace(os.sep, '/')
                yield 'renpylens_semantics/' + name, path


def semantics_source_sha256(kernel_archive):
    import hashlib
    digest = hashlib.sha256()
    if os.path.isdir(kernel_archive):
        sources = sorted(semantics_source_files(kernel_archive))
        for name, path in sources:
            with open(path, 'rb') as stream:
                digest.update(name.encode('utf-8') + b'\0')
                digest.update(stream.read() + b'\0')
        return digest.hexdigest() if sources else None
    if not os.path.isfile(kernel_archive):
        return None
    with zipfile.ZipFile(kernel_archive, 'r') as archive:
        for name in sorted(archive.namelist()):
            if name.startswith('renpylens_semantics/') and name.endswith('.py'):
                digest.update(name.encode('utf-8') + b'\0')
                digest.update(archive.read(name) + b'\0')
    return digest.hexdigest()


def load_guest(kernel_archive, module_name, plugin_id, capability='prediction'):
    status = {"available": False, "python": list(sys.version_info[:2]),
              "bits": struct.calcsize("P") * 8, "maxunicode": sys.maxunicode}
    system = {"win32": "windows", "darwin": "macos"}.get(sys.platform, sys.platform)
    machine = platform.machine().lower()
    architecture = ('x64' if status['bits'] == 64 else 'x86') if system == 'windows' else {
        'amd64': 'x64', 'x86_64': 'x64', 'i686': 'x86', 'i386': 'x86',
        'aarch64': 'arm64', 'arm64': 'arm64'}.get(machine, machine)
    target = "%s-%s-cp%d%d" % (system, architecture,
                                sys.version_info[0], sys.version_info[1])
    status["target"] = target
    root = guest_io_path(os.path.join(os.path.dirname(kernel_archive), "_renpylens_native"))
    try:
        if os.path.isfile(kernel_archive):
            with zipfile.ZipFile(kernel_archive, 'r') as archive:
                try:
                    deployment = json.loads(archive.read('__renpylens_guest_deployment__.json').decode('utf-8'))
                except KeyError:
                    deployment = {}
            if deployment.get('error'):
                raise ValueError(deployment['error'])
            if deployment.get('errors',{}).get(capability):
                raise ValueError(deployment['errors'][capability])
        index_path = os.path.join(root, "index.json")
        if not os.path.isfile(index_path):
            raise ValueError("guest-not-deployed")
        with open(index_path, "rb") as stream:
            index = json.loads(stream.read().decode("utf-8"))
        if index.get("owner") != OWNER:
            raise ValueError("guest-installation-not-owned")
        targets = index.get('targets',{}) if capability == 'prediction' else index.get('capabilities',{}).get(capability,{})
        if target == 'windows-x86-cp27':
            executable_dir = os.path.dirname(sys.executable)
            libraries = [name for name in ('python27.dll', 'libpython2.7.dll')
                         if os.path.isfile(guest_io_path(os.path.join(executable_dir, name)))]
            if libraries == ['python27.dll']:
                target += '-python27'
                status['target'] = target
            elif len(libraries) > 1:
                raise ValueError('guest-python-library-ambiguous')
        entry = targets.get(target)
        if entry is None:
            raise ValueError("guest-abi-unavailable:" + target)
        runtime = entry["runtime"]
        if target == 'windows-x86-cp27-python27' and runtime.get('python_library') != 'python27.dll':
            raise ValueError('guest-python-library-mismatch')
        if (runtime["kind"] != "renpy-guest" or runtime["python_abi"] != 'cp%d%d' % tuple(sys.version_info[:2])
                or runtime["bits"] != status["bits"] or runtime["maxunicode"] != sys.maxunicode):
            raise ValueError("guest-abi-mismatch")
        relative = entry["binary"]
        parts = relative.replace("\\", "/").split("/")
        if (len(parts) != 2 or any(part in ("", ".", "..") for part in parts)
                or parts[1] != module_name + runtime["extension_suffix"]):
            raise ValueError("guest-binary-path-invalid")
        binary = os.path.join(root, *parts)
        try:
            from importlib.machinery import EXTENSION_SUFFIXES
            suffixes = EXTENSION_SUFFIXES
        except ImportError:
            import imp
            suffixes = [value[0] for value in imp.get_suffixes() if value[2] == imp.C_EXTENSION]
        extension_suffix = runtime["extension_suffix"]
        # Early Ren'Py 8 Windows builds accept generic .pyd filenames and
        # predate the decorated suffix emitted by later builds of CPython 3.9.
        legacy_windows_cp39 = (target == 'windows-x64-cp39' and '.pyd' in suffixes and
                               extension_suffix == '.cp39-mingw_x86_64_clang.pyd')
        if extension_suffix not in suffixes and not legacy_windows_cp39:
            raise ValueError("guest-loader-abi-mismatch")
        import hashlib
        with open(binary, "rb") as stream:
            content = stream.read()
            if hashlib.sha256(content).hexdigest() != entry["sha256"]:
                raise ValueError("guest-binary-hash-mismatch")
        if sys.platform == 'win32' and sys.version_info[0] == 2 and len(binary) >= 260:
            from .guest_cache import cache_binary
            binary = cache_binary(content, entry['sha256'], module_name)
        previous = sys.modules.get(module_name)
        if previous is not None:
            if os.path.normcase(os.path.realpath(previous.__file__)) != os.path.normcase(os.path.realpath(binary)):
                raise ValueError("guest-update-requires-restart")
            module = previous
        elif sys.version_info[0] == 2:
            import imp
            module = imp.load_dynamic(module_name, binary)
        else:
            from importlib.util import module_from_spec, spec_from_file_location
            from importlib.machinery import ExtensionFileLoader
            spec = spec_from_file_location(module_name, binary, loader=ExtensionFileLoader(module_name,binary))
            module = module_from_spec(spec)
            spec.loader.exec_module(module)
            sys.modules[module_name] = module
        handshake = module.handshake()
        if (handshake["python"] != status["python"] or handshake["bits"] != status["bits"]
                or handshake["maxunicode"] != status["maxunicode"]
                or handshake["plugin"] != plugin_id
                or handshake["version"] != entry["version"]):
            raise ValueError("guest-handshake-mismatch")
        status.update(available=True, version=handshake["version"], sha256=entry["sha256"])
        return module, status
    except (IOError, OSError, ValueError, KeyError, ImportError, TypeError, AttributeError, zipfile.BadZipfile) as error:
        reason = str(error)
        status["reason"] = reason if reason.startswith("guest-") else "guest-load-failed"
        return None, status


def load_prediction(kernel_archive):
    module,status = load_guest(kernel_archive,MODULE,'renpylens-prefetch.renpy-guest')
    return (module.predict if module is not None else None),status


def unavailable_prediction(*args, **kwargs):
    return [], [], {"stop_reason": "prediction-plugin-unavailable", "visited_nodes": 0,
                    "prefetch_items": 0}, []
