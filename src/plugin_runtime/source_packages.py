"""Locate and load the source packages in the application plugin directory."""
import importlib
import json
import os
from pathlib import Path
import sys
from threading import Lock, Thread
from types import ModuleType

from application_paths import resource_path
from renpylens_sdk.contracts import ServiceError


def official_root():
    if getattr(sys, 'frozen', False):
        return Path(sys.executable).resolve().parent / 'plugins'
    return resource_path('plugins')


def native_distribution_directory(owner, *, project=None):
    """Locate the official package shipped with this source or frozen runtime."""
    root = Path(project) / 'plugins' if project is not None else official_root()
    shipped = root / owner
    if getattr(sys, 'frozen', False) or (shipped / 'plugin.json').is_file():
        return shipped
    return root.parent / 'bundled_plugins' / owner


def development_native_package(owner):
    if getattr(sys, 'frozen', False) or not os.environ.get('RENPYLENS_DEV_NATIVE_PACKAGES'):
        return None
    value = json.loads(os.environ['RENPYLENS_DEV_NATIVE_PACKAGES']).get(owner)
    if value:
        path = Path(value)
        if not path.is_absolute() or not (path / 'plugin.json').is_file():
            raise ValueError(f'Prepared development plugin is missing: {owner}')
        return path
    return None


def native_package_label(path, profile):
    """Identify the selected directory without logging account or game paths."""
    path = Path(path).resolve()
    root = official_root()
    profile_label = 'profile/plugins'
    override = os.environ.get('RENPYLENS_CONFIG_DIR')
    local = os.environ.get('LOCALAPPDATA')
    if override and profile.resolve() == Path(override).expanduser().resolve():
        profile_label = '%RENPYLENS_CONFIG_DIR%/plugins'
    elif local and profile.resolve() == (Path(local) / 'RenpyLens/data').resolve():
        profile_label = '%LOCALAPPDATA%/RenpyLens/data/plugins'
    for label, parent in ((profile_label, profile / 'plugins'), ('shipped/plugins', root),
                          ('project/bundled_plugins', root.parent / 'bundled_plugins')):
        if path.is_relative_to(parent.resolve()):
            return label + '/' + path.relative_to(parent.resolve()).as_posix()
    selected = development_native_package(path.parent.name)
    if selected == path:
        return 'development/native-plugins/' + path.parent.name
    return 'external/' + path.name


class LoadedHostDiagnostics:
    """One scanner, with at most one pending observation per official package."""

    def __init__(self, profile):
        self.profile = profile
        self.lock = Lock()
        self.pending = {}
        self.submitted = {}
        self.running = False

    def submit(self, manifest, process):
        with self.lock:
            if self.submitted.get(manifest.id) is process:
                return
            self.submitted[manifest.id] = process
            self.pending[manifest.id] = (manifest, process)
            if self.running:
                return
            self.running = True
            Thread(target=self._drain, name='plugin-loaded-host-diagnostics', daemon=True).start()

    def _drain(self):
        from .diagnostics import diagnostics
        while True:
            with self.lock:
                if not self.pending:
                    self.running = False
                    return
                manifest, process = self.pending.pop(next(iter(self.pending)))
            try:
                report_loaded_host(manifest, process, self.profile)
            except Exception as error:
                diagnostics.exception('plugins', 'plugin.host.diagnostic_failed', error, plugin_id=manifest.id)


def report_loaded_host(manifest, process, profile):
    """One observation per activated worker; a manifest is not proof of a load."""
    import hashlib
    import psutil
    from .diagnostics import diagnostics

    module = manifest.entrypoint.split(':')[0]
    details = dict(plugin_id=manifest.id, pid=process.pid, version=manifest.version,
                   directory=native_package_label(manifest.path, profile))
    try:
        root = manifest.path.resolve()
        worker = psutil.Process(process.pid)
        if process.poll() is not None:
            raise psutil.NoSuchProcess(process.pid)
        for mapping in worker.memory_maps():
            path = Path(mapping.path)
            if (path.suffix.lower() == '.pyd' and path.name.split('.')[0] == module
                    and path.resolve().parent == root):
                with path.open('rb') as stream:
                    sha = hashlib.file_digest(stream, 'sha256').hexdigest()
                if process.poll() is not None or not worker.is_running():
                    raise psutil.NoSuchProcess(process.pid)
                diagnostics.emit('plugins', 'plugin.host.loaded', binary=path.name,
                                 loaded_sha256=sha, **details)
                return
        reason = 'module not mapped in selected directory'
    except (OSError, psutil.Error) as error:
        reason = type(error).__name__
    diagnostics.emit('plugins', 'plugin.host.unverified', reason=reason, **details)


def default_profile():
    return json.loads(resource_path('profiles','default.json').read_text(encoding='utf-8'))


def catalog():
    root = official_root()
    return [json.loads((root / owner / 'component.json').read_text(encoding='utf-8'))
            for owner in default_profile()['components']]


def native_package_directory(owner, *, project=None, profile=None):
    from renpylens_sdk.paths import profile_directory
    development = development_native_package(owner)
    if development is not None:
        return development
    shipped = (Path(project) / 'plugins' if project else official_root()) / owner
    if (shipped / 'plugin.json').is_file():
        return shipped
    active = (profile or profile_directory()) / 'plugins' / owner
    if getattr(sys, 'frozen', False) or (active / 'plugin.json').is_file():
        return active
    return native_distribution_directory(owner, project=project)


def load_entry(item, context):
    module_name, function = item['entrypoint'].split(':')
    if item.get('restart_required', True) and not getattr(sys, 'frozen', False):
        return getattr(importlib.import_module(module_name), function)
    root = official_root() / item['id']
    stem = module_name.rsplit('.', 1)[1]
    path = (root / (stem + '.py')).resolve()
    if path.parent != root.resolve():
        raise ServiceError('INVALID_PLUGIN_PATH', f'Invalid source entry for {item["id"]}')
    # A private package reads the entry afresh and isolates each activation.
    name = f'builtin_plugins._component_{id(context.runtime)}_{context.scope.generation}'
    package = ModuleType(name)
    package.__path__ = [str(root)]
    sys.modules[name] = package
    def unload():
        for key in tuple(sys.modules):
            if key == name or key.startswith(name + '.'):
                sys.modules.pop(key, None)
    context.defer(unload)
    module = ModuleType(name + '.' + stem)
    module.__package__, module.__file__ = name, str(path)
    sys.modules[module.__name__] = module
    exec(compile(path.read_bytes(), str(path), 'exec'), module.__dict__)
    return getattr(module, function)
