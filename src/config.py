# -*- coding: utf-8 -*-
"""Configuration loading and persistence."""

from __future__ import annotations

import json
import os
import copy
import hashlib
from pathlib import Path
import tempfile
from urllib.parse import urlsplit

from core.locale import system_locale_name

from shortcuts import DEFAULT_SHORTCUTS, resolve_shortcuts
from settings_constraints import SETTING_CONSTRAINTS

from application_paths import application_data_dir, DEFAULT_FONT_FAMILY

from ocr.settings import DEFAULT_OCR, normalize_ocr
from fonts import DEFAULT_FONT_ADAPTATION, normalize_settings as normalize_font_adaptation

CONFIG_DIR = application_data_dir()

CONFIG_FILE = os.path.join(CONFIG_DIR, "config.json")

AUTO_SOURCE_LANGUAGE = "auto"
BUILTIN_MAINLAND_URL = "https://www-api-1.h53633179.nyat.app:50588/v1"
BUILTIN_GLOBAL_URL = "https://www-api-2.h3043b325.nyat.app:42747/v1"


def is_official_builtin_url(url):
    """Recognize the transport endpoints owned by the built-in service."""
    try:
        parsed = urlsplit(str(url or '').strip())
        endpoint = (parsed.hostname, parsed.port)
    except ValueError:
        return False
    return (parsed.scheme == 'https' and not parsed.username and not parsed.password
            and not parsed.query and not parsed.fragment
            and parsed.path.rstrip('/') in ('', '/v1', '/v1/chat/completions')
            and endpoint in tuple((urlsplit(node).hostname, urlsplit(node).port)
                                  for node in (BUILTIN_MAINLAND_URL, BUILTIN_GLOBAL_URL)))

TRANSLATION_LANGUAGES = [
    "简体中文", "繁體中文", "English", "日本語", "한국어",
    "Français", "Deutsch", "Español", "Português", "Русский", "Italiano",
    "ไทย", "Tiếng Việt", "Bahasa Indonesia", "العربية", "Türkçe",
    "Polski", "Українська", "Čeština", "Magyar", "Nederlands", "Svenska",
]

PREVIOUS_DEFAULT_BATCH_PROMPT = (
    'You are a game localization expert specializing in visual novels. '
    'You are currently localizing the game "{game_title}". '
    "LOCALIZE ALL numbered lines into {target_lang} so they read as if originally written in {target_lang}. "
    "Dialogue should sound natural, narration should flow like polished prose. "
    "Never translate word-for-word."
)

DEFAULT_CONFIG = {
    "plugin_development_enabled": False,
    "allow_local_plugin_install": False,
    "agent_access_enabled": False,
    "agent_control_enabled": False,
    "agent_control_consent_version": 0,
    "entity_protocol": "source-v1",
    "plugin_service_bindings": {},
    "plugin_pending_bindings": None,
    "plugin_binding_error": "",
    "ocr": copy.deepcopy(DEFAULT_OCR),
    "font_adaptation": copy.deepcopy(DEFAULT_FONT_ADAPTATION),
    "version": "v2.1.1",
    "ui_language": "auto",
    "ui_theme": "dark",
    "window_pinned": False,
    "close_action": "ask",
    "main_window_size": [960, 680],
    "workbench_detached": False,
    "character_column_widths": {},
    "library_layout": "grid",
    "game_cleanup_options": {
        "delete_translations": True,
        "delete_characters": True,
        "delete_manual": False,
    },
    "settings_window_size": None,
    "rpgmaker_qol_games": {},
    "rpgmaker_qol_features": {},
    "renpy_tools_games": {},
    "shortcuts": copy.deepcopy(DEFAULT_SHORTCUTS),
    "translation_engine": "builtin",
    "gemini_api_key": "",
    "gemini_url": "https://generativelanguage.googleapis.com",
    "gemini_model": "gemini-2.5-flash-lite",
    "zhipu_api_key": "",
    "zhipu_url": "https://open.bigmodel.cn",
    "zhipu_model": "glm-4.7-flash",
    "ollama_url": "http://localhost:11434",
    "ollama_model": "gemma3:4b",
    "ollama_available_models": ["gemma3:4b", "qwen3:8b"],
    "builtin_url": BUILTIN_MAINLAND_URL,
    "builtin_model": "模型1",
    "builtin_api_key": "",
    "builtin_api_expiry": "",
    "builtin_key_info": {},
    "builtin_free_api_key": "",
    "builtin_free_hwid": "",
    "builtin_plus_trial_api_key": "",
    "builtin_plus_trial_hwid": "",
    "builtin_plus_trial_info": {},
    "builtin_nodes": [
        {"name": "中国大陆节点", "url": BUILTIN_MAINLAND_URL},
        {"name": "全球节点", "url": BUILTIN_GLOBAL_URL},
    ],
    "openai_api_key": "",
    "openai_url": "https://api.openai.com",
    "openai_model": "gpt-4o-mini",
    "anthropic_api_key": "",
    "anthropic_url": "https://api.anthropic.com",
    "anthropic_model": "claude-3-5-haiku-20241022",
    "deepseek_api_key": "",
    "deepseek_url": "https://api.deepseek.com",
    "deepseek_model": "deepseek-chat",
    "siliconflow_api_key": "",
    "siliconflow_url": "https://api.siliconflow.cn",
    "siliconflow_model": "Pro/deepseek-ai/DeepSeek-V3",
    "moonshot_api_key": "",
    "moonshot_url": "https://api.moonshot.cn",
    "moonshot_model": "moonshot-v1-8k",
    "xai_api_key": "",
    "xai_url": "https://api.x.ai",
    "xai_model": "grok-2-latest",
    "alibaba_api_key": "",
    "alibaba_url": "https://dashscope.aliyuncs.com/compatible-mode",
    "alibaba_model": "qwen-plus",
    "volcengine_api_key": "",
    "volcengine_url": "https://ark.cn-beijing.volces.com",
    "volcengine_model": "",
    "openrouter_api_key": "",
    "openrouter_url": "https://openrouter.ai/api/v1",
    "openrouter_model": "openrouter/auto",
    "groq_api_key": "",
    "groq_url": "https://api.groq.com/openai/v1",
    "groq_model": "openai/gpt-oss-120b",
    "minimax_api_key": "",
    "minimax_url": "https://api.minimaxi.com/v1",
    "minimax_model": "MiniMax-M3",
    "custom_api_key": "",
    "custom_url": "http://localhost:8000",
    "custom_model": "custom-model",
    "custom_select_options": {},
    "provider_models": {},
    "custom_openai_channels": [],
    "hidden_translation_services": [],
    "plugins": {},
    "plugins_revision": 0,
    "batch_prompt": (
        "You are a game localization expert specializing in visual novels.  "
        "LOCALIZE ALL CURRENT_LINES into TARGET_LANGUAGE so they read as if originally written in TARGET_LANGUAGE. "
        "Dialogue should sound natural, narration should flow like polished prose. "
        "Never translate word-for-word."
    ),
    "temperature": 0.3,
    "keep_original_names": False,
    "source_lang": AUTO_SOURCE_LANGUAGE,
    "target_lang": "简体中文",
    "socket_port": 19876,
    "font_size": 22,
    "font_family": DEFAULT_FONT_FAMILY,
    "font_bold": False,
    "font_color": "auto",
    "overlay_outline": 1,
    "overlay_shadow": 3,
    "overlay_shadow_color": "auto",
    "overlay_border": True,
    "overlay_recent_fonts": [],
    "overlay_theme": "app",
    "overlay_background_opacity": 0.8,
    "overlay_show_original": False,
    "overlay_auto_height": False,
    "overlay_toolbar_pinned": False,
    "overlay_passthrough": False,
    "translation_presentation_modes": {},
    "overlay_hidden_tools": [],
    "ocr_hidden_tools": [],
    "ocr_toolbar_pinned": False,
    "ocr_locked": False,
    "overlay_locked": False,
    "overlay_opacity": 1.0,
    "auto_copy_original": False,
    "auto_copy_translation": False,
    "auto_copy_all": False,
    "overlay_x": 100,
    "overlay_y": 100,
    "overlay_width": 800,
    "overlay_read_height": 0,
    "overlay_long_height": 0,
    "overlay_edit_width": 800,
    "overlay_edit_height": 300,
    "overlay_edit_ui_version": 6,
    "prefetch_count": 10,
    "history_count": 8,
    "provide_history_translations": False,
    "auto_collect_names": True,
    "debounce_ms": 100,
    "bulk_translate_batch_size": 10,
    "bulk_translate_rpm": 60,
    "bulk_translate_concurrency": 2,
    "bulk_translate_auto_recover": True,
    "library_online_media": True,
    "api_timeout_seconds": 120,
    "enable_timing_log": True,
    "log_to_file": True,
    "log_retention_days": 3,
    "log_diagnostics": False,
    "log_modules": ["system", "settings", "library", "game", "services", "translation", "tasks", "workbench", "desktop", "plugins", "storage", "network"],
    "log_text_summary": False,
    "log_model_body": False,
    "trial_key_url": "https://www-map.h53633179.nyat.app:58385/get_trial_key",
    "github_repo": "liuyuan-wen/RenpyLens",
    "show_character_name": False,
    "workbench_x": 120,
    "workbench_y": 120,
    "workbench_width": 960,
    "workbench_height": 640,
}

PRIORITY_CONFIG_PY = False


def normalize_config(values):
    """Normalize loaded values once, before any configuration consumer starts."""
    from provider_registry import is_model_permission_marker
    values = copy.deepcopy(values)
    values["plugin_development_enabled"] = values.get("plugin_development_enabled") is True
    values["allow_local_plugin_install"] = (
        values["plugin_development_enabled"] and values.get("allow_local_plugin_install") is True)
    values["agent_access_enabled"] = values.get("agent_access_enabled") is True
    values["agent_control_enabled"] = (
        values["agent_access_enabled"] and values.get("agent_control_enabled") is True
        and values.get("agent_control_consent_version") == 2)
    if not values["agent_control_enabled"]:
        values["agent_control_consent_version"] = 0
    if values.get('target_lang') == '':
        values['target_lang'] = DEFAULT_CONFIG['target_lang']
    if values.get('batch_prompt') == PREVIOUS_DEFAULT_BATCH_PROMPT:
        values['batch_prompt'] = DEFAULT_CONFIG['batch_prompt']
    prefetch_count = values.get('prefetch_count')
    if type(prefetch_count) is int:
        values['prefetch_count'] = min(prefetch_count, SETTING_CONSTRAINTS['prefetch_count']['max'])
    values['font_adaptation'] = normalize_font_adaptation(values.get('font_adaptation'))
    from plugin_runtime.bundled import migrate_game_shortcuts
    migrate_game_shortcuts(values)
    values['ocr'] = normalize_ocr(values.get('ocr'))
    values['shortcuts'] = resolve_shortcuts(values)
    # Discard model permission markers saved by earlier clients.
    for key in ('provider_models', 'custom_select_options'):
        for group, options in values.get(key, {}).items():
            if key == 'provider_models' or group.startswith('models:'):
                values[key][group] = [item for item in options if not is_model_permission_marker(item)]
    for key, value in values.items():
        if key.endswith('_model') and is_model_permission_marker(value):
            values[key] = ''
    for channel in values.get('custom_openai_channels', []):
        if is_model_permission_marker(channel.get('model', '')):
            channel['model'] = ''
    return values


def batch_prompt_cache_key(prompt):
    # Keep the cache identity of translations made with the previous default.
    return PREVIOUS_DEFAULT_BATCH_PROMPT if prompt == DEFAULT_CONFIG['batch_prompt'] else prompt


def load_config(on_recovery=None) -> dict:
    defaults = copy.deepcopy(DEFAULT_CONFIG)
    locale_name = system_locale_name().replace("-", "_").lower()
    simplified_chinese = locale_name.startswith("zh") and not any(
        suffix in locale_name for suffix in ("_tw", "_hk", "_mo", "hant"))
    defaults["target_lang"] = {
        "zh": "简体中文" if simplified_chinese else "繁體中文",
        "en": "English", "ja": "日本語", "ko": "한국어",
        "fr": "Français", "de": "Deutsch", "es": "Español",
        "pt": "Português", "ru": "Русский", "it": "Italiano",
        "th": "ไทย", "vi": "Tiếng Việt", "id": "Bahasa Indonesia",
        "ar": "العربية", "tr": "Türkçe",
        "pl": "Polski", "uk": "Українська", "cs": "Čeština",
        "hu": "Magyar", "nl": "Nederlands", "sv": "Svenska",
    }.get(locale_name.split("_", 1)[0], DEFAULT_CONFIG["target_lang"])
    defaults["builtin_url"] = defaults["builtin_nodes"][0 if simplified_chinese else 1]["url"]
    os.makedirs(CONFIG_DIR, exist_ok=True)
    path = Path(CONFIG_FILE)
    try:
        raw = path.read_bytes()
    except FileNotFoundError:
        return defaults
    try:
        return _migrate_config(raw, defaults)
    except (ValueError, TypeError, AttributeError, KeyError) as error:
        preserved = _preserve_corrupt_config(path, raw)
        try:
            recovered = _migrate_config(_backup_path(path).read_bytes(), defaults)
        except (OSError, ValueError, TypeError, AttributeError, KeyError):
            recovered = defaults
        from core import logging as journal
        journal.emit("settings", "settings.load_failed", level="WARNING", error_code=type(error).__name__)
        if on_recovery:
            on_recovery(str(preserved), recovered is not defaults)
        return recovered


def _parse_config(raw):
    saved = json.loads(raw.decode('utf-8-sig'))
    if not isinstance(saved, dict):
        raise ValueError('Configuration must be a JSON object')
    return saved


def _migrate_config(raw, defaults):
    saved = _parse_config(raw)
    # The old English default never constrained the translation prompt.
    # Preserve that behavior unless English was added to the new picker.
    if (saved.get("source_lang") == "English" and
            "source_languages" not in saved.get("custom_select_options", {})):
        saved["source_lang"] = AUTO_SOURCE_LANGUAGE

    old_batch_prompts = [
        "You are a professional game dialogue translator. Translate ALL numbered dialogues into {target_lang}. Keep translations natural and concise. Output ONLY translations in the same numbered format [1]...[2]... No extra text.",
        "You are a game localization expert specializing in visual novels. LOCALIZE ALL numbered lines into {target_lang} so they read as if originally written in {target_lang}. Dialogue should sound natural, narration should flow like polished prose. Never translate word-for-word. Output ONLY translations in the same numbered format [1]...[2]... No extra text.",
    ]

    if saved.get("batch_prompt") in old_batch_prompts:
        saved["batch_prompt"] = DEFAULT_CONFIG["batch_prompt"]
    if saved.get("overlay_edit_ui_version", 0) < DEFAULT_CONFIG["overlay_edit_ui_version"]:
        saved["overlay_edit_width"] = DEFAULT_CONFIG["overlay_edit_width"]
        saved["overlay_edit_height"] = DEFAULT_CONFIG["overlay_edit_height"]
        saved["overlay_edit_ui_version"] = DEFAULT_CONFIG["overlay_edit_ui_version"]

    # Migrate the built-in service away from legacy endpoints whose TLS
    # certificates do not match their hostnames.  This also updates
    # existing installations instead of only changing fresh defaults.
    builtin_url_migrations = {
        "http://localhost:8000": DEFAULT_CONFIG["builtin_nodes"][0]["url"],
        "https://frp-bar.com:50588": DEFAULT_CONFIG["builtin_nodes"][0]["url"],
        "https://frp-bar.com:50588/": DEFAULT_CONFIG["builtin_nodes"][0]["url"],
        "https://frp-bar.com:50588/v1": DEFAULT_CONFIG["builtin_nodes"][0]["url"],
        "https://frp-cup.com:42747": DEFAULT_CONFIG["builtin_nodes"][1]["url"],
        "https://frp-cup.com:42747/": DEFAULT_CONFIG["builtin_nodes"][1]["url"],
        "https://frp-cup.com:42747/v1": DEFAULT_CONFIG["builtin_nodes"][1]["url"],
        "https://flush-communities-maintained-polyester.trycloudflare.com": DEFAULT_CONFIG["builtin_nodes"][1]["url"],
    }
    current_builtin_url = saved.get("builtin_url")
    if current_builtin_url in builtin_url_migrations:
        saved["builtin_url"] = builtin_url_migrations[current_builtin_url]
    for node in saved.get("builtin_nodes", []):
        if isinstance(node, dict):
            node["url"] = builtin_url_migrations.get(node.get("url"), node.get("url"))
            for default_node in DEFAULT_CONFIG["builtin_nodes"]:
                if node.get("url") == default_node["url"]:
                    node["name"] = default_node["name"]
                    break
    if saved.get("trial_key_url") in {
        "https://frp-bar.com:58385/get_trial_key",
        "https://www-map.h53633179.nyat.app:58385/get_trial_key",
    }:
        saved["trial_key_url"] = DEFAULT_CONFIG["trial_key_url"]

    merged = copy.deepcopy(defaults)
    saved.pop("overlay_background", None)
    merged.update(saved)
    merged["version"] = DEFAULT_CONFIG["version"]
    if PRIORITY_CONFIG_PY:
        merged.update(defaults)
    return normalize_config(merged)


def _backup_path(path):
    return path.with_suffix('.backup.json')


def _preserve_corrupt_config(path, raw):
    digest = hashlib.sha256(raw).hexdigest()
    preserved = path.with_name(f'{path.stem}.corrupt-{digest}.json')
    if not preserved.exists():
        _atomic_config_write(preserved, raw)
    return preserved


def _atomic_config_write(path, data):
    descriptor, temporary = tempfile.mkstemp(prefix="config-", suffix=".tmp", dir=path.parent)
    try:
        with os.fdopen(descriptor, "wb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        Path(temporary).unlink(missing_ok=True)


def save_config(cfg: dict):
    data = json.dumps(cfg, ensure_ascii=False, indent=2).encode('utf-8')
    path = Path(CONFIG_FILE)
    try:
        previous = path.read_bytes()
    except FileNotFoundError:
        path.parent.mkdir(parents=True, exist_ok=True)
        previous = None
    if previous == data:
        return
    if previous is not None:
        try:
            _migrate_config(previous, DEFAULT_CONFIG)
        except (ValueError, TypeError, AttributeError, KeyError):
            _preserve_corrupt_config(path, previous)
        else:
            backup = _backup_path(path)
            # A retry after a failed replacement may already have saved this
            # recovery point. Leave its flushed bytes in place.
            try:
                backed_up = backup.read_bytes() == previous
            except FileNotFoundError:
                backed_up = False
            if not backed_up:
                _atomic_config_write(backup, previous)
    _atomic_config_write(path, data)
