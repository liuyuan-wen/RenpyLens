"""Register shipped plugins and maintain unmodified installations of the game tools."""
from copy import deepcopy
from pathlib import Path
import shutil
import tempfile
import json
import hashlib
import os
import stat

from .feature_packages import BUILTIN_CHANNEL_ID, GAME_TOOL_PLUGIN_IDS, REQUIRED_PLUGINS
from renpylens_sdk import PluginError
from renpylens_sdk.contracts import ServiceError
from renpylens_sdk.versions import version_matches

TOOL_CACHE_DIRECTORIES = ('node_modules', '__pycache__', '.pytest_cache')
# Whole-package fingerprints of the two Windows 2.0.0 preview distributions
# and the 1.0.0 source and runtime trees shipped before installation receipts.
_LEGACY_TOOL_DIGESTS = {
    'renpylens-tools.renpy': {
        '00d8c998963d321787892b1a7943a82467bffff5aa198a37fcd72c07143a6928',
        '10a609a08b1db730721c23596f248a396a6f4a83feb90b78cfd7f1f345036979',
        'f745ee9b590e622881195f9303daf6add37c03870c422b9899ece0f19274ed7a',
    },
    'renpylens-tools.rpgmaker': {
        'de14ee7a52a0ddd1acd2abe001338c534d1f3c99af6d3c8ebb29d85686e55fb4',
        '16ce3d50d13dc702d5ba6b8d5f07c5d090d5dc3772e02a3c78a45f377aa99aba',
        '088aed8ac46747094406297e4406a0fc3887d06861846015c00e2c99166636c5',
    },
}
_EMBEDDED_LEGACY_BUILDS = (
    (Path('.'), '00c3d28936c89249b0527cfd62b44701c7b595673e37cea901bdb56f17f93a55'),
    (Path('native/renpy/windows-x64-cp39'), 'bd75b6e7fd6350ec0b049e0f77b2b5961a4254436d5f2d3e65c1f08754ea190f'),
)
_EMBEDDED_VISIBLE_PAGE_BUILDS = (
    (Path('.'), 'f2bef5fcb26d4cde640c2e1ebb2c16c2c6e83ecfcec160391a6d2dea16577465'),
    (Path('native/renpy/windows-x64-cp39'), '1c52ac0edf10b86ffc5b68367d7c415b187bf12a9f07d00c0b92db8533c83e93'),
    (Path('native/renpy/windows-x64-cp312'), 'd7367161527b65271984b6d785c547c1b4fd585a43335886633857fcb8e4e514'),
)
_EMBEDDED_SHARED_UI_BUILDS = (
    (Path('.'), '0a92f74e3afb08a06e3336d61511aa891012de5e6215d19e8be5f42560b2280b'),
    (Path('native/renpy/windows-x64-cp39'), (
        'c85c8dd212f6f18b151a3331df74b8f8966b9d691fdb956532c2b5d141a950a4',
        '98846802b13883e3e90b1a85c495972fce110b98fada04fd7f4402c3c5d3f060',
    )),
    (Path('native/renpy/windows-x64-cp312'), (
        '7ba4a09b3d87507b09e2aedf734beec66b4683c6952390c899273332dc1c24dc',
        '65494c2a5f0b3c8bd853ed36262e35964b1e6399660167ff996095fd7dbc75ee',
    )),
)
_EMBEDDED_HOST_ONLY_BUILDS = (
    (Path('.'), '4fa5e4973e7740d0e462b4a9f00078b690d40e31cf57f50ff03e0f27b4b19074'),
)
_EMBEDDED_LEGACY_ABI_BUILDS = (
    (Path('native/renpy/windows-x64-cp27'), '3a98fbde73172009a1163745e5f4cda4d434b182fcbc661be40e7b498fc7f71a'),
    (Path('native/renpy/windows-x86-cp27'), '3494c6910d69dd3d2c602dfe306abb40421c20fead065337529ff471a794c8e7'),
)
_AUTOMATIC_NAMES_PREVIOUS_BUILDS = (
    (Path('.'), '6750fceb0dc0d2026e51a95982c4e59044303eb3f479b82b89fca2decb9bd1f2'),
)
_BUILTIN_CHANNEL_PREVIOUS_BUILDS = (
    (Path('.'), (
        'a06d7b92b692e99b46f27d19e89f74feb254cdc0dd08828b10d086cfd89546cc',
        'd3aa396b20cc176f54cc1ec846467a434c65056624421bba155a743a793fa113',
        '6f7a3362cfa9248d8a84301b00eb0ba6305a02edeecf9a4bde6b5c6b51518b36',
    )),
)


def ui_metadata(manifest):
    """Ignore the duplicate application shortcut in older game-tool manifests."""
    locales, ui = deepcopy(manifest.locales), deepcopy(manifest.ui)
    if manifest.id in GAME_TOOL_PLUGIN_IDS and 'settings' in ui:
        ui['settings'] = [row for row in ui['settings'] if not (
            row.get('id') == row.get('window') == 'settings' and row.get('page', 'application') == 'application'
            and not row.get('fields') and not row.get('panel'))]
    return locales, ui


def _migrate_guest_resources(source, target):
    """Add resources to matching official code/contracts, preserving saved text."""
    packaged = json.loads((source/'plugin.json').read_text(encoding='utf-8'))
    if not packaged.get('native_guests') or not (target/'plugin.json').is_file(): return False
    installed = json.loads((target/'plugin.json').read_text(encoding='utf-8'))
    # Help/localization can be added or edited independently of executable
    # capabilities. They must neither block guest deployment nor be overwritten.
    previous = {key: value for key, value in packaged.items()
                if key not in ('native_guests', 'usage', 'locales')}
    earlier = {key: value for key, value in installed.items() if key not in ('usage', 'locales')}
    if earlier != previous or (target/'native').exists(): return False
    info = source/'build-info.json'
    if not info.is_file() or not (target/'build-info.json').is_file(): return False
    build = json.loads(info.read_text(encoding='utf-8'))
    if json.loads((target/'build-info.json').read_text(encoding='utf-8')) != build: return False
    binary = target/build['binary']
    if (not binary.is_file() or binary.parent != target or
            hashlib.sha256(binary.read_bytes()).hexdigest() != build['binary_sha256']): return False
    with tempfile.TemporaryDirectory(prefix='.guest-migration-', dir=target.parent) as temporary:
        staged = Path(temporary)/'native'
        shutil.copytree(source/'native', staged)
        declaration = Path(temporary)/'plugin.json'
        declaration.write_text(json.dumps({**installed, 'native_guests': packaged['native_guests']},
                                         ensure_ascii=False, indent=2), encoding='utf-8')
        staged.rename(target/'native')
        try:
            os.replace(declaration, target/'plugin.json')
        except BaseException:
            (target/'native').rename(staged)
            raise
    return True


def _bundled_upgrade_files(source, target, builds):
    files=[]
    for relative,previous in builds:
        old_info=target/relative/'build-info.json'
        new_info=source/relative/'build-info.json'
        if not old_info.is_file() or not new_info.is_file():return False
        try:
            old=json.loads(old_info.read_bytes())
        except (ValueError, UnicodeError):
            return False
        new=json.loads(new_info.read_bytes())
        filename=new.get('binary','')
        if not filename or Path(filename).name!=filename or old.get('binary')!=filename:return False
        old_binary=target/relative/filename
        new_binary=source/relative/filename
        if not old_binary.is_file() or not new_binary.is_file():return False
        current=hashlib.sha256(old_binary.read_bytes()).hexdigest()
        replacement=hashlib.sha256(new_binary.read_bytes()).hexdigest()
        known = previous if isinstance(previous,tuple) else (previous,)
        if (current!=old.get('binary_sha256') or current not in (*known,replacement)
                or replacement!=new.get('binary_sha256')):
            return False
        if current!=replacement:
            files.extend((relative/filename,relative/'build-info.json'))
    return files


def _same_bundled_manifest(source, target):
    packaged = json.loads((source/'plugin.json').read_text(encoding='utf-8'))
    installed = json.loads((target/'plugin.json').read_text(encoding='utf-8'))
    return {k:v for k,v in packaged.items() if k not in ('usage','locales')} == {
        k:v for k,v in installed.items() if k not in ('usage','locales')}


def _upgrade_embedded_pack(source, target):
    """Replace known bundled builds as a unit, preserving installed settings."""
    if not _same_bundled_manifest(source, target):
        return False
    files = (_bundled_upgrade_files(source, target, _EMBEDDED_SHARED_UI_BUILDS)
             or _bundled_upgrade_files(source, target, _EMBEDDED_VISIBLE_PAGE_BUILDS)
             or _bundled_upgrade_files(source, target, _EMBEDDED_LEGACY_BUILDS)
             or _bundled_upgrade_files(source, target, _EMBEDDED_HOST_ONLY_BUILDS)
             or [])
    legacy_abis = _bundled_upgrade_files(source, target, _EMBEDDED_LEGACY_ABI_BUILDS)
    if legacy_abis:
        # Old guest manifests predate story-cache negotiation. Keep any
        # installed metadata and add only the capabilities this build ships.
        for relative, _ in _EMBEDDED_LEGACY_ABI_BUILDS:
            try:
                old = json.loads((target/relative/'plugin.json').read_bytes())
                new = json.loads((source/relative/'plugin.json').read_bytes())
                old.setdefault('guest_protocols', new['guest_protocols'])
                old['runtime'].setdefault('protocols', new['runtime']['protocols'])
            except (OSError, ValueError, TypeError, KeyError, AttributeError):
                legacy_abis = []
                break
            if old != new:
                legacy_abis = []
                break
        files.extend(legacy_abis)
        files.extend(dict.fromkeys(path.parent/'plugin.json' for path in legacy_abis))
    return _replace_bundled_files(source, target, files)


def _replace_bundled_files(source, target, files):
    if not files:
        return False
    # The registry has not started workers yet. Publish the complete plugin
    # directory, retaining installed metadata, settings and other guest ABIs.
    with tempfile.TemporaryDirectory(prefix='.bundled-plugin-',dir=target.parent) as root:
        staged,old=Path(root)/'staged',Path(root)/'previous'
        shutil.copytree(target,staged,symlinks=True)
        for relative in files:
            destination=staged/relative
            if destination.is_symlink() or any(parent.is_symlink() for parent in destination.parents if parent!=staged):
                return False
            shutil.copy2(source/relative,destination)
        target.rename(old)
        try:
            staged.rename(target)
        except BaseException:
            old.rename(target)
            raise
    return True


def upgrade_legacy_preinstalled(source, target, plugin_id):
    """Preserve settings and custom code when migrating a known official build."""
    _migrate_guest_resources(source, target)
    if plugin_id == 'renpylens-embedded.mode':
        _upgrade_embedded_pack(source, target)
    elif plugin_id in ('renpylens-automatic.names', BUILTIN_CHANNEL_ID) and _same_bundled_manifest(source, target):
        previous = _BUILTIN_CHANNEL_PREVIOUS_BUILDS if plugin_id == BUILTIN_CHANNEL_ID else _AUTOMATIC_NAMES_PREVIOUS_BUILDS
        files = _bundled_upgrade_files(source, target, previous)
        _replace_bundled_files(source, target, files)


def tool_file_hashes(root):
    """Fingerprint the full package, including editable source and extra files."""
    def mode(path):
        status = path.lstat()
        if stat.S_ISLNK(status.st_mode) or (
                getattr(status, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise ValueError(f'Linked plugin resource: {path}')
        return status.st_mode

    def entries(directory):
        for path in directory.iterdir():
            if path.name in TOOL_CACHE_DIRECTORIES and path.is_dir():
                continue
            file_mode = mode(path)
            if stat.S_ISDIR(file_mode):
                yield from entries(path)
            elif stat.S_ISREG(file_mode):
                yield path
            else:
                raise ValueError(f'Unsupported plugin resource: {path}')

    try:
        if not stat.S_ISDIR(mode(root)):
            return None
        files = {}
        for path in sorted(entries(root)):
            with path.open('rb') as handle:
                files[path.relative_to(root).as_posix()] = hashlib.file_digest(handle, 'sha256').hexdigest()
        return files
    except (OSError, ValueError):
        return None


def tool_previously_installed(saved):
    # Old versions retained a config row when a preinstalled tool was removed.
    return saved is not None and saved.get('installation', 'removed') in ('installed', 'removed')


def _known_tool_files(owner, files, saved):
    if files is None:
        return False
    signature = hashlib.sha256(json.dumps(files, sort_keys=True, separators=(',', ':')).encode()).hexdigest()
    return files == saved.get('official_files') or signature in _LEGACY_TOOL_DIGESTS[owner]


def _seed_game_tool(registry, bundle, owner, existing, saved):
    from plugin_manager import read_manifest
    from .diagnostics import diagnostics
    values = {'enabled':False, **(saved or {})}
    if not existing and tool_previously_installed(saved):
        values['installation'] = 'removed'
        values.pop('official_files', None)
        return values
    if existing:
        values['installation'] = 'installed'
    if len(existing) > 1 or existing and existing[0].error:
        return values

    shipped = read_manifest(bundle)
    official_files = tool_file_hashes(bundle)
    if not official_files or shipped.error:
        return values if existing else saved
    current = existing[0] if existing else None
    current_files = tool_file_hashes(current.path) if current else None
    if current_files == official_files or current_files == {
        name:digest for name, digest in official_files.items() if not name.startswith('frontend/')
    }:
        values['official_files'] = current_files
        return values
    if current:
        try:
            newer = version_matches(current.version, '<' + shipped.version)
        except ValueError:
            # The manifest allows version labels that do not define an ordering.
            return values
        if not newer:
            return values
    if current and not _known_tool_files(owner, current_files, values):
        registry.bundled_updates[owner] = shipped.version
        return values
    try:
        registry.install_bundled_tool(bundle, owner, official_files=official_files, expected_files=current_files)
    except (OSError, PluginError, ServiceError) as error:
        diagnostics.exception('plugins', 'plugin.bundled_install_failed', error)
        if current:
            registry.bundled_updates[owner] = shipped.version
        return values if current else saved
    values.update(installation='installed', official_files=official_files)
    return values


def seed(registry, configuration):
    from .source_packages import default_profile, official_root
    from .feature_packages import NATIVE_PLUGIN_IDS
    defaults = default_profile()['preinstalled']
    snapshot = configuration.snapshot()
    original = snapshot['values'].get('plugins', {})
    plugins = deepcopy(original)
    for owner in NATIVE_PLUGIN_IDS:
        manifest = official_root() / owner / 'plugin.json'
        if manifest.is_file():
            registry.bundled[owner] = manifest
    installed = {}
    for item in registry.discover(force=True):
        installed.setdefault(item.id, []).append(item)
    registry.bundled_updates.clear()
    for owner, enabled_by_default in defaults.items():
        bundle = official_root() / owner
        if owner in GAME_TOOL_PLUGIN_IDS and (bundle / 'plugin.json').is_file():
            updated = _seed_game_tool(registry, bundle, owner, installed.get(owner, []), plugins.get(owner))
            if updated is not None:
                plugins[owner] = updated
        elif (owner in installed or owner in registry.bundled) and (
                owner not in plugins or owner in REQUIRED_PLUGINS and not plugins[owner].get('enabled')):
            plugins[owner] = {**plugins.get(owner, {}), 'enabled': enabled_by_default}
    if plugins != original:
        configuration.commit({'plugins':plugins}, expected_revision=snapshot['revision'])


def migrate_game_tools(values):
    """Compatibility only: new tools never read or write the retired fields."""
    renpy, rpgm = 'renpylens-tools.renpy', 'renpylens-tools.rpgmaker'
    plugins = values.setdefault('plugins', {})
    settings = plugins.setdefault(renpy, {'enabled':False, 'installation':'pending'}).setdefault('settings', {})
    if not settings.get('_legacy_migrated'):
        games = settings.setdefault('games', {})
        for key, options in values.get('renpy_tools_games', {}).items():
            games.setdefault(key, deepcopy(options))
        settings['_legacy_migrated'] = True
    old_games, old_features = values.get('rpgmaker_qol_games',{}), values.get('rpgmaker_qol_features',{})
    settings = plugins.setdefault(rpgm, {'enabled':False, 'installation':'pending'}).setdefault('settings', {})
    if not settings.get('_legacy_migrated'):
        features = ('textSpeed','messageOpacity','autoAdvance','dialogueRollback','saveAnywhere','moveSpeed','through','encounters','battleVictory')
        games = {key:{'enabled':bool(old_games.get(key)), 'features':{
            name:bool(old_features[key].get(name,False)) if key in old_features else name in ('textSpeed','moveSpeed','through','encounters','battleVictory')
            for name in features}} for key in set(old_games)|set(old_features)}
        saved = settings.setdefault('games', {})
        for key, options in games.items(): saved.setdefault(key, options)
        settings['_legacy_migrated'] = True
    migrate_game_shortcuts(values)
    for key in ('plugin_service_bindings','plugin_pending_bindings'):
        bindings = values.get(key)
        if isinstance(bindings,dict) and bindings.get('renpy.tools') == 'renpylens.renpy_tools':
            bindings.pop('renpy.tools')


def migrate_game_shortcuts(values):
    shortcuts = values.get('shortcuts', {})
    for name in ('dialogue_rollback','save_anywhere','move_speed','through','encounters','battle_victory'):
        old = 'rpgmaker_'+name
        if old in shortcuts: shortcuts.setdefault('plugin:renpylens-tools.rpgmaker:'+name,shortcuts[old])
