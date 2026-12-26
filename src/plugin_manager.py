"""Manifest-only plugin discovery and installation. Never imports plugin code."""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
import shutil
import tempfile
import threading
import weakref
import zipfile

from application_paths import application_data_dir
from renpylens_sdk import PluginError
from renpylens_sdk.contracts import ServiceError

PREFIX = "plugin:"


def is_plugin_provider(provider_id):
    return str(provider_id).startswith(PREFIX)


def split_provider_id(provider_id):
    _, plugin_id, translator_id = provider_id.split(":", 2)
    return plugin_id, translator_id


@dataclass
class PluginManifest:
    path: Path
    id: str = ""
    name: str = ""
    version: str = ""
    entrypoint: str = ""
    translators: list = field(default_factory=list)
    commands: list = field(default_factory=list)
    settings: list = field(default_factory=list)
    error: str = ""
    description: str = ""
    usage: str = ""
    template: bool = False
    locales: dict = field(default_factory=dict)
    ui: dict = field(default_factory=dict)
    requires_host: str = ""
    platforms: list = field(default_factory=list)
    runtime: dict = field(default_factory=lambda: {"kind": "python"})
    services: dict = field(default_factory=dict)
    events: dict = field(default_factory=dict)
    restart_required: bool = False
    subscribes: list = field(default_factory=list)
    game_extensions: list = field(default_factory=list)
    native_guests: list = field(default_factory=list)
    category: str = ""
    game_settings_schema: dict = field(default_factory=dict)
    declared_id: str = ""

    def text(self, key, locale='en_US', default=''):
        """Optional localized display text; never needed by the worker runtime."""
        localized = self.locales.get(locale, {})
        return localized.get(key, getattr(self, key, default))

    def display(self, locale):
        from copy import deepcopy
        from plugin_runtime.bundled import ui_metadata
        locales, ui = ui_metadata(self)
        def text(key, default=''):
            return locales.get(locale,{}).get(key,getattr(self,key,default))
        for kind, rows in ui.items():
            for row in rows:
                if 'name' in row:
                    key = row.get('id',row.get('command',''))
                    row['name'] = text('ui.'+kind+'.'+key+'.name', row['name'])
        return {**{key:text(key) for key in ('name','description','usage')},
            'ui':ui,
            'settings':[{**item, 'label':text('settings.'+item['id']+'.label', item['label'])}
                        for item in self.settings]}

    def values(self, config):
        values = {item["id"]: item.get("default", "") for item in self.settings}
        values.update(config.get("plugins", {}).get(self.id, {}).get("settings", {}))
        return values

    def enabled(self, config):
        from plugin_runtime.bundled import REQUIRED_PLUGINS
        return not self.error and (self.id in REQUIRED_PLUGINS or bool(config.get("plugins", {}).get(self.id, {}).get("enabled")))


def host_contracts():
    from renpylens_sdk.services_generated import SERVICES, EVENTS
    schema = json.loads((Path(__file__).parent/'renpylens_sdk'/'manifest_schema.json').read_text('utf-8'))
    return dict(schema=schema, services=SERVICES, events=EVENTS)


def validate_host_manifest(data):
    from renpylens_sdk.developer import _validate_manifest
    _validate_manifest(data, **host_contracts())


def package_host_plugin(root, output):
    from renpylens_sdk.developer import _package_plugin
    manifest = read_manifest(root)
    if manifest.error:
        raise ValueError(manifest.error)
    return _package_plugin(root, output, **host_contracts())


def read_manifest(path):
    manifest = PluginManifest(Path(path), id=Path(path).name, name=Path(path).name)
    try:
        data = json.loads((manifest.path / "plugin.json").read_text(encoding="utf-8-sig"))
        if isinstance(data, dict) and isinstance(data.get('id'), str) and data['id']:
            manifest.id = manifest.declared_id = data['id']
        validate_host_manifest(data)
        for key in ('id', 'name', 'version', 'entrypoint', 'description', 'usage',
                    'template', 'locales', 'ui', 'translators', 'commands', 'settings', 'category',
                    'requires_host', 'platforms', 'runtime', 'services', 'events', 'restart_required', 'subscribes', 'game_extensions', 'game_settings_schema', 'native_guests'):
            if key in data:
                setattr(manifest, key, data[key])
        from plugin_runtime.launchers import validate_runtime
        validate_runtime(manifest)
        from renpylens_sdk.services_generated import EVENTS
        for name in manifest.events:
            if name in EVENTS:manifest.events[name]=EVENTS[name]
        from shortcuts import normalize_shortcut
        from renpylens_sdk.game_extensions import extension_resources
        for extension in manifest.game_extensions:
            extension_resources(manifest.path, extension)
        from renpylens_sdk.native_guests import guest_resource_roots
        guest_resource_roots(manifest.path, data)
        for item in manifest.ui.get('shortcuts',[]):
            if item['keys'] and not normalize_shortcut(item['keys']):raise ValueError('Invalid shortcut keys')
        for window in manifest.ui.get('windows', []):
            entry = Path(window['entry'])
            root = manifest.path.resolve()
            if entry.suffix.lower() != '.html' or not (root / entry).resolve().is_relative_to(root):
                raise ValueError('Plugin window entry must be an HTML file inside its directory')
        for page in [*manifest.ui.get('pages', []),*manifest.ui.get('panels', [])]:
            if 'entry' in page:
                entry = Path(page['entry'])
                if entry.suffix.lower() != '.html' or not (manifest.path / entry).resolve().is_relative_to(manifest.path.resolve()):
                    raise ValueError('Plugin page entry must be an HTML file inside its directory')
    except (OSError, ValueError, KeyError, TypeError, AttributeError, PluginError) as exc:
        manifest.error = str(exc)
    return manifest


class PluginRegistry:
    def __init__(self, config_dir=None):
        self.use_profile_bundles = config_dir is None
        self.config_dir = Path(config_dir or application_data_dir())
        self.root = self.config_dir / "plugins"
        self.data_root = self.config_dir / "plugin_data"
        self._lock = threading.RLock()
        self._install_lock = threading.Lock()
        self._fingerprint = None
        self._manifests = []
        self._workers = weakref.WeakSet()
        self.errors = {}
        self.game_id = ""
        self.runtime = None
        self.development = {}
        self.bundled_updates = {}
        from plugin_runtime.feature_packages import NATIVE_PLUGIN_IDS
        from plugin_runtime.source_packages import native_package_directory, official_root
        # An explicitly injected registry can stage a private set of source-test packages.
        roots = ([(owner, official_root() / owner) for owner in NATIVE_PLUGIN_IDS] if config_dir is not None
                 else [(owner, native_package_directory(owner, profile=self.config_dir)) for owner in NATIVE_PLUGIN_IDS])
        self.bundled = {owner:root / 'plugin.json' for owner,root in roots if (root / 'plugin.json').is_file()}

    def data_directory(self, owner):
        return self.config_dir/'plugin_development'/owner/'data' if owner in self.development else self.data_root/owner

    def generation(self, plugin_id):
        if self.runtime and plugin_id in self.runtime.scopes:
            return self.runtime.scopes[plugin_id].generation
        return 0

    def discover(self, force=False):
        with self._lock:
            paths = sorted(path for path in self.root.glob("*/plugin.json") if not path.parent.name.startswith("."))
            paths = sorted(set(paths).union(path for path in self.bundled.values() if path.is_file()))
            fingerprint = []
            for path in paths:
                try:
                    status = path.stat()
                    fingerprint.append((str(path), status.st_mtime_ns, status.st_size))
                except OSError:
                    # Manual folder updates can briefly remove a discovered file.
                    fingerprint.append((str(path), None, None))
            fingerprint = tuple(fingerprint)
            if force or fingerprint != self._fingerprint:
                manifests = [read_manifest(path.parent) for path in paths]
                manifests = [manifest for manifest in manifests if manifest.id not in self.bundled
                             or manifest.path == self.bundled[manifest.id].parent]
                locations = {}
                for manifest in manifests:
                    locations.setdefault(manifest.id, []).append(str(manifest.path))
                for manifest in manifests:
                    paths = locations[manifest.id]
                    if len(paths) > 1:
                        manifest.error = f"Duplicate plugin ID: {manifest.id} ({', '.join(paths)})"
                    if manifest.error:
                        from plugin_runtime.diagnostics import diagnostics as journal
                        journal.emit("plugins", "plugin.incompatible", level="WARNING", plugin_id=manifest.id,
                                     version=manifest.version, reason=manifest.error)
                self._manifests = manifests
                self._fingerprint = fingerprint
            return [row for row in self._manifests if row.id not in self.development] + list(self.development.values())

    def require(self, config, plugin_id):
        for manifest in self.discover():
            if manifest.id == plugin_id:
                if manifest.error:
                    raise PluginError(manifest.error)
                if not manifest.enabled(config) and plugin_id not in self.development:
                    raise PluginError(f"Plugin is disabled: {manifest.name}")
                return manifest
        raise PluginError(f"Plugin is not installed: {plugin_id}")

    def providers(self, config):
        for manifest in self.discover():
            if manifest.enabled(config) or manifest.id in self.development:
                for item in manifest.translators:
                    yield f"{PREFIX}{manifest.id}:{item['id']}", item["name"]

    def commands(self, config):
        for manifest in self.discover():
            if manifest.enabled(config) or manifest.id in self.development:
                for item in manifest.commands:
                    yield manifest, item

    def track(self, worker):
        with self._lock:
            self._workers.add(worker)

    def bind_runtime(self, runtime):
        if runtime is self.runtime:
            return
        self.runtime = runtime
        if not runtime.definitions:
            return
        from plugin_runtime.feature_packages import FEATURE_OWNERS
        from plugin_runtime.source_packages import LoadedHostDiagnostics
        from plugin_runtime.bundled import MONITORED_PACKAGES
        from plugin_runtime.diagnostics import diagnostics

        # Observe notifications already being published. Subscribing another service
        # to session.message would copy every dialogue and prediction payload.
        publish = runtime.publish
        last_guest = {}
        loaded_hosts = LoadedHostDiagnostics(self.config_dir)

        def publish_with_fingerprints(topic, payload):
            if topic == 'plugins.lifecycle' and payload.get('state') == 'ready':
                owner = payload['plugin_id']
                if owner in MONITORED_PACKAGES:
                    with self._lock:
                        workers = [(w.manifest, process) for w in self._workers
                                   if w.manifest.id == owner and not w.closed and (process := w.process)]
                    for manifest, process in workers:
                        loaded_hosts.submit(manifest, process)
            elif (topic == 'plugins.event' and payload.get('name') == 'session.message'
                  and payload.get('plugin_id') == 'renpylens.gameplay'):
                message = payload['payload'].get('message')
                if isinstance(message, dict) and (
                        'native_guests' in message or 'prediction_plugin' in message or 'embedded_plugin' in message):
                    statuses = message.get('native_guests')
                    for capability, field, service in (('prefetch', 'prediction_plugin', 'translation.prefetch'),
                                                       ('embedded', 'embedded_plugin', 'presentation.embedded')):
                        status = (statuses.get(capability) if isinstance(statuses, dict) else None) or message.get(field)
                        if not isinstance(status, dict) or status.get('available') is not True:
                            continue
                        sha = status.get('sha256')
                        if not isinstance(sha, str) or len(sha) != 64 or any(c not in '0123456789abcdef' for c in sha):
                            continue
                        key = (message.get('session_id'), sha)
                        if last_guest.get(capability) != key:
                            last_guest[capability] = key
                            diagnostics.emit('plugins', 'plugin.guest.loaded', plugin_id=FEATURE_OWNERS[service],
                                             capability=capability, guest_sha256=sha)
            return publish(topic, payload)

        runtime.publish = publish_with_fingerprints

    def invoke(self, manifest, method, params, *, handler=None, timeout=None, cancel=None):
        """All feature calls share the activated plugin generation's worker."""
        runtime = self.runtime
        if runtime is None:
            raise ServiceError('SERVICE_UNAVAILABLE', f'Plugin unavailable: {manifest.id}')
        return runtime.invoke_feature(manifest.id, method, params, handler=handler, timeout=timeout, cancel=cancel)

    def stop(self, plugin_id=None):
        runtime = self.runtime
        if runtime:
            for owner in ([plugin_id] if plugin_id else list(runtime.order)):
                if runtime.states.get(owner) == 'ready': runtime.stop_plugin(owner)
        with self._lock:
            workers = [worker for worker in self._workers if plugin_id is None or worker.manifest.id == plugin_id]
        for worker in workers:
            worker.close()

    def install(self, archive, *, activate=None, restore=None, replacement=None):
        with self._install_lock:
            return self._install(archive, activate, restore, replacement)

    def uninstall_path(self, plugin_id):
        if plugin_id in self.bundled:
            raise ServiceError('BUILTIN_PLUGIN', 'Built-in modules cannot be uninstalled')
        matches = [item for item in self.discover(force=True) if item.id == plugin_id]
        if len(matches) != 1:
            raise ServiceError('UNKNOWN_PLUGIN', 'Select one installed external plugin: '+plugin_id)
        path = matches[0].path
        if path.resolve().parent != self.root.resolve():
            raise ServiceError('INVALID_PLUGIN_PATH', 'Plugin directory must be inside the plugins directory')
        return path

    def uninstall(self, plugin_id, *, removed=None):
        with self._install_lock:
            path = self.uninstall_path(plugin_id)
            temporary = Path(tempfile.mkdtemp(prefix='.uninstall-', dir=self.root))
            backup = temporary / 'plugin'
            try:
                path.rename(backup)
                try:
                    if removed:
                        removed()
                except Exception:
                    backup.rename(path)
                    raise
            finally:
                if not backup.exists():
                    temporary.rmdir()
            if backup.exists():
                self._discard_backup(temporary)
            self.discover(force=True)

    @staticmethod
    def _discard_backup(path):
        try:
            shutil.rmtree(path)
        except OSError as error:
            from plugin_runtime.diagnostics import diagnostics
            diagnostics.exception('plugins', 'plugin.backup_cleanup_failed', error)

    def _install(self, archive, activate, restore, replacement):
        self.root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=".install-", dir=self.root) as stage:
            stage = Path(stage) / 'package'
            stage.mkdir()
            with zipfile.ZipFile(archive) as package:
                for item in package.infolist():
                    name = item.filename.replace("\\", "/")
                    target = (stage / name).resolve()
                    if not target.is_relative_to(stage.resolve()) or (item.external_attr >> 16) & 0o170000 == 0o120000:
                        raise PluginError("Plugin archive contains an unsafe path")
                    if item.is_dir():
                        target.mkdir(parents=True, exist_ok=True)
                    else:
                        target.parent.mkdir(parents=True, exist_ok=True)
                        with package.open(item) as source, target.open("wb") as output:
                            shutil.copyfileobj(source, output)
                        if os.name != 'nt':
                            target.chmod(0o755 if (item.external_attr >> 16) & 0o111 else 0o644)
            candidates = [stage] if (stage / "plugin.json").is_file() else [p.parent for p in stage.glob("*/plugin.json")]
            if len(candidates) != 1:
                raise PluginError("ZIP must contain one plugin.json at the root or inside one folder")
            return self._replace_package(candidates[0], activate, restore, replacement)

    def install_bundled_tool(self, source, owner, *, official_files, expected_files=None):
        from plugin_runtime.bundled import TOOL_CACHE_DIRECTORIES, tool_file_hashes
        with self._install_lock:
            self.root.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(prefix='.install-', dir=self.root) as temporary:
                candidate = Path(temporary) / 'package'
                shutil.copytree(source, candidate, ignore=shutil.ignore_patterns(*TOOL_CACHE_DIRECTORIES))
                if tool_file_hashes(candidate) != official_files:
                    raise ServiceError('PLUGIN_CHANGED', 'The bundled plugin changed while it was being copied.')

                def check_current(previous):
                    current = tool_file_hashes(previous) if previous is not None else None
                    if current != expected_files or (previous is None) != (expected_files is None):
                        raise ServiceError('PLUGIN_CHANGED', 'The installed plugin changed. Retry the update.')

                return self._replace_package(candidate, None, None, None, owner=owner, check_current=check_current)

    def _replace_package(self, candidate, activate, restore, replacement, *, owner=None, check_current=None):
        manifest = read_manifest(candidate)
        if manifest.error:
            raise PluginError(manifest.error)
        if owner is not None and manifest.id != owner:
            raise PluginError(f'Expected plugin {owner}; found {manifest.id}')
        from plugin_runtime.feature_packages import NATIVE_PLUGIN_IDS
        if manifest.id in NATIVE_PLUGIN_IDS or manifest.id.startswith(('renpylens.', 'kernel.')):
            raise PluginError('This plugin ID is reserved for the official distribution')
        destination = self.root / manifest.id
        existing = [item for item in self.discover(force=True) if item.id == manifest.id]
        matches = [item.path for item in existing]
        previous = matches[0] if len(matches) == 1 else None
        if (len(matches) > 1 or existing and existing[0].declared_id != manifest.id
                or previous is not None and (previous.is_symlink() or previous.resolve().parent != self.root.resolve())
                or previous != destination and (destination.exists() or destination.is_symlink())):
            locations = ', '.join(str(path) for path in dict.fromkeys([*matches, destination]))
            raise PluginError(f"Conflicting plugin directories for {manifest.id}: {locations}")
        if replacement is not None:
            expected = {key:value for key,value in replacement.items() if value is not None}
            versions = {'id':manifest.id,'installed':existing[0].version,'incoming':manifest.version} if existing else {}
            if versions != expected:
                if not existing:
                    raise ServiceError('PLUGIN_CHANGED', 'The installed plugin changed. Select the file again.')
                raise ServiceError('PLUGIN_REPLACE_CONFIRM', 'Confirm replacement of the installed plugin',
                                   {**versions,'name':manifest.name})
        if check_current:
            check_current(previous)
        runtime = self.runtime
        definition = runtime.definitions.get(manifest.id) if runtime else None
        if runtime:
            runtime.check_cleanup(runtime.dependents(manifest.id), dependencies=True)
        if definition and definition.restart_required and runtime.states.get(manifest.id) == 'ready':
            raise ServiceError('RESTART_REQUIRED','Disable this foundational plugin and restart before replacing its files')
        backup_dir = Path(tempfile.mkdtemp(prefix=".previous-", dir=self.root))
        backup = backup_dir / "plugin"
        published = False
        try:
            self.stop(manifest.id)
            if previous is not None:
                previous.rename(backup)
            candidate.rename(destination)
            published = True
            self.discover(force=True)
            if activate:
                activate(manifest.id)
        except Exception as error:
            try:
                try:
                    if published:
                        try:
                            self.stop(manifest.id)
                        finally:
                            destination.rename(candidate)
                finally:
                    if backup.exists():
                        backup.rename(previous)
                self.discover(force=True)
                if restore:
                    restore(manifest.id)
            except Exception as rollback_error:
                details = {'update_error': str(error), 'rollback_error': str(rollback_error)}
                if backup.exists():
                    details['backup'] = str(backup)
                raise ServiceError('PLUGIN_UPDATE_ROLLBACK_FAILED',
                                   f'{error} (Plugin rollback failed: {rollback_error})', details) from error
            raise
        finally:
            if not backup.exists():
                backup_dir.rmdir()
        if backup.exists():
            self._discard_backup(backup_dir)
        return manifest.id

