"""Validated field patches; commit before broadcasting new configuration."""
from copy import deepcopy
from threading import RLock
import math
import string
from config import DEFAULT_CONFIG, load_config, save_config, normalize_config
from font_settings import recent_fonts
from settings_constraints import SETTING_CONSTRAINTS
from core.events import Signal
from ocr.settings import validate_ocr
from plugin_runtime.configuration import ConfigurationStore, KERNEL_FIELDS, require_authorization_settings_authority, _authorization_settings_authorized, PROTECTED_AUTHORIZATION_SETTINGS, authorization_patch
from shortcuts import find_shortcut_conflicts, resolve_shortcuts
from i18n import tr
from provider_registry import is_model_permission_marker
from overlay_actions import TOOLBAR_ACTION_IDS
from ocr.actions import TOOLBAR_ACTION_IDS as OCR_TOOLBAR_ACTION_IDS
from core import logging as journal


class SettingsService:
    def __init__(self, initial=None, persist=save_config, *, registry=None, configuration=None):
        from plugin_manager import PluginRegistry
        self.plugin_registry = registry or PluginRegistry()
        self.changed = Signal()
        self._lock = RLock()
        self.configuration = configuration or ConfigurationStore(
            load_config() if initial is None else normalize_config(initial), persist)
        snapshot = self.configuration.call('snapshot')
        self.values, self.revision = snapshot['values'], snapshot['revision']
        self._notified_revision = self.revision
        if configuration is None:
            self.configuration.subscribe(self.accept_change)

    def accept_change(self, event):
        with self._lock:
            if event['revision'] <= self._notified_revision: return
            if event['revision'] >= self.revision:
                self.values.update(deepcopy(event['fields']))
                self.revision = event['revision']
            self._notified_revision = event['revision']
        self.changed.emit(deepcopy(event['fields']))

    def patch(self, fields, *, expected_revision=None):
        try:
            return self._patch(fields, expected_revision=expected_revision)
        except ValueError as error:
            journal.emit("settings", "settings.invalid", type(error).__name__, level="WARNING", fields=list(fields) if isinstance(fields, dict) else [])
            error._journal_recorded = True
            raise
        except Exception as error:
            journal.exception("settings", "settings.failed", error, fields=list(fields) if isinstance(fields, dict) else [])
            raise

    def _patch(self, fields, *, expected_revision=None):
        with self._lock:
            snapshot = self.configuration.call('snapshot')
            if expected_revision is None: expected_revision = snapshot['revision']
            self.values.update(snapshot['values'])
            self.revision = snapshot['revision']
            if callable(fields):
                fields = fields(deepcopy(self.values))
            require_authorization_settings_authority(fields)
            fields = authorization_patch(self.values, fields)
            journal.register_secrets(fields)
            if 'shortcuts' in fields and isinstance(fields['shortcuts'], dict):
                unknown = {key for key in fields['shortcuts'] if key not in DEFAULT_CONFIG['shortcuts'] and not key.startswith('plugin:')}
                if unknown or any(not isinstance(value, str) for value in fields['shortcuts'].values()):
                    raise ValueError('Unknown shortcut action or invalid key binding')
                fields = {**fields, 'shortcuts': resolve_shortcuts({'shortcuts': {
                    **self.values['shortcuts'], **fields['shortcuts']}})}
            for key, value in fields.items():
                if key not in DEFAULT_CONFIG or key == "version" or key in KERNEL_FIELDS:
                    raise ValueError("Unknown or read-only setting: "+key)
                default = DEFAULT_CONFIG[key]
                if type(default) is int and type(value) is not int:
                    raise ValueError("Invalid setting type: "+key)
                if default is not None and not isinstance(value, type(default)):
                    if not (type(default) is float and type(value) in (int,float)):
                        raise ValueError("Invalid setting type: "+key)
                constraint = SETTING_CONSTRAINTS.get(key)
                if constraint and not constraint.get('min', -math.inf) <= value <= constraint.get('max', math.inf):
                    raise ValueError("Setting is outside its range: "+key)
                if key == "ui_theme" and value not in ("dark","light","system"):
                    raise ValueError("Unknown theme")
                if key == "close_action" and value not in ("ask", "tray", "quit"):
                    raise ValueError("Unknown window close action")
                if key == "overlay_theme" and value not in ("dark", "light", "app"):
                    raise ValueError("Unknown overlay theme")
                if key == 'overlay_recent_fonts' and (len(value) > 3 or any(
                        not isinstance(font, str) or not font.strip() for font in value)
                        or len(set(value)) != len(value)):
                    raise ValueError('Invalid recent fonts')
                if key == 'overlay_hidden_tools' and (any(
                        not isinstance(item, str) or item not in TOOLBAR_ACTION_IDS for item in value)
                        or len(set(value)) != len(value)):
                    raise ValueError('Unknown or duplicate overlay toolbar action')
                if key == 'translation_presentation_modes' and any(
                        not isinstance(game, str) or not game or mode not in ('overlay', 'embedded')
                        for game, mode in value.items()):
                    raise ValueError('Invalid game presentation mode')
                if key == 'ocr_hidden_tools' and (any(
                        not isinstance(item, str) or item not in OCR_TOOLBAR_ACTION_IDS for item in value)
                        or len(set(value)) != len(value)):
                    raise ValueError('Unknown or duplicate OCR toolbar action')
                if key in ("font_color", "overlay_shadow_color") and value != "auto":
                    import re
                    if not re.fullmatch(r'#[0-9a-fA-F]{6}', value):
                        raise ValueError("Expected a six-digit color")
                if key == "log_retention_days" and value not in (3, 7, 14, 30):
                    raise ValueError("Unknown log retention period")
                if key == "log_modules" and (any(not isinstance(item, str) or item not in journal.CATEGORIES for item in value) or len(set(value)) != len(value)):
                    raise ValueError("Unknown diagnostic module")
                if key == "library_layout" and value not in ("list", "grid"):
                    raise ValueError("Unknown library layout")
                if key == 'game_cleanup_options' and (
                        set(value) != set(DEFAULT_CONFIG[key]) or
                        any(type(option) is not bool for option in value.values())):
                    raise ValueError('Invalid game cleanup options')
                if key == 'character_column_widths':
                    minimums = {'variable': 96, 'name': 96, 'translated_name': 96,
                                'entity_type': 96, 'gender': 96, 'notes': 120,
                                'auto_notes': 120, 'manual_notes': 120}
                    columns = set(minimums) - {'notes'}
                    legacy = columns - {'auto_notes', 'manual_notes'} | {'notes'}
                    layouts = (columns, legacy, legacy - {'entity_type'})
                    if value and (set(value) not in layouts or any(
                            type(width) not in (int, float) or not math.isfinite(width) or
                            width < minimums[column] for column, width in value.items())):
                        raise ValueError('Invalid character column widths')
                if key in {"source_lang","target_lang"} and not value.strip():
                    raise ValueError("Language cannot be empty: "+key)
                if key == "batch_prompt":
                    if any(field not in {None,"target_lang","game_title"} for _,field,_,_ in string.Formatter().parse(value)):
                        raise ValueError("Prompt fields must be {target_lang} or {game_title}")
                if key == "plugins":
                    self._validate_plugins(value)
                if key == 'ocr':
                    self._validate_ocr(value)
                if key.endswith('_model') and is_model_permission_marker(value):
                    raise ValueError(str(tr('desktop.models_invalid')))
                if key == 'custom_openai_channels' and any(
                        is_model_permission_marker(channel.get('model', '')) for channel in value):
                    raise ValueError(str(tr('desktop.models_invalid')))
                if key in {"custom_select_options", "provider_models"}:
                    for group, options in value.items():
                        if (not isinstance(options, list) or
                            any(not isinstance(item, str) or not item.strip() for item in options) or
                            len(set(options)) != len(options)):
                            raise ValueError("Options must be distinct, non-empty text values")
                        if ((key == 'provider_models' or group.startswith('models:')) and
                                any(is_model_permission_marker(item) for item in options)):
                            raise ValueError(str(tr('desktop.models_invalid')))
                if key == "hidden_translation_services":
                    if (any(not isinstance(item, str) or not item.strip() for item in value) or
                        len(set(value)) != len(value)):
                        raise ValueError("Service IDs must be distinct, non-empty text values")
                if key == "shortcuts":
                    from plugin_runtime.contributions import external_contributions
                    actions = [row for plugin in self.plugin_registry.discover() if plugin.enabled(self.values)
                               for row in external_contributions(plugin)['shortcuts']]
                    bindings = {**{row['id']:row['default'] for row in actions}, **resolve_shortcuts({"shortcuts":value})}
                    conflicts = find_shortcut_conflicts(bindings, actions)
                    if conflicts:
                        first, second = conflicts[0]
                        labels = {row['id']:row.get('label',row['id']) for row in actions}
                        raise ValueError(str(tr("settings.shortcut_conflict",
                            first=labels.get(first,tr("settings.shortcut."+first)), second=labels.get(second,tr("settings.shortcut."+second)))))
            if 'font_family' in fields:
                current = self.values.get('font_family', DEFAULT_CONFIG['font_family'])
                history = fields.get('overlay_recent_fonts', self.values.get('overlay_recent_fonts', []))
                fields = {**fields, 'overlay_recent_fonts': recent_fonts(fields['font_family'], current, history)}
            if 'ocr' in fields:
                previous = self.values['ocr']['style']
                style = fields['ocr']['style']
                if style['font_family'] != previous['font_family']:
                    fields = {**fields, 'ocr': deepcopy(fields['ocr'])}
                    fields['ocr']['style']['recent_fonts'] = recent_fonts(style['font_family'],
                        previous['font_family'], style['recent_fonts'])
            if ('builtin_api_key' in fields
                    and fields['builtin_api_key'] != self.values['builtin_api_key']):
                fields = {'builtin_api_expiry': '', 'builtin_key_info': {}, **fields}
            fields = {key: value for key, value in fields.items() if value != self.values.get(key)}
            before = {key: deepcopy(self.values.get(key)) for key in fields}
        token = _authorization_settings_authorized.set(PROTECTED_AUTHORIZATION_SETTINGS.intersection(fields))
        try:
            result = self.configuration.call('commit', {'fields':fields, 'expected_revision':expected_revision})
        finally:
            _authorization_settings_authorized.reset(token)
        with self._lock:
            if result['revision'] >= self.revision:
                self.values.update(result['values'])
                self.revision = result['revision']
        if not fields: return result
        automatic = {"main_window_size", "workbench_width", "workbench_height", "overlay_position", "overlay_size", "character_column_widths"}
        journal.emit("settings", "settings.saved", level="DEBUG" if set(fields) <= automatic else "INFO",
                     changes={key: {"before": before[key], "after": value} for key, value in fields.items()}, revision=result['revision'])
        return result

    @staticmethod
    def _validate_ocr(value):
        validate_ocr(value)

    def _validate_plugins(self, values):
        manifests = {item.id:item for item in self.plugin_registry.discover()}
        for plugin_id,configuration in values.items():
            manifest = manifests.get(plugin_id)
            if manifest is None:
                continue  # Preserve configuration for temporarily missing plugins.
            if configuration.get("enabled") and manifest.error:
                raise ValueError(manifest.error)
            fields = {item["id"]:item for item in manifest.settings}
            for key,value in configuration.get("settings",{}).items():
                if key not in fields:
                    continue
                from renpylens_sdk.ui import validate_value
                validate_value(fields[key], value, configuration.get("ui_options", {}).get(key, []))
