# Generated from service contracts. Do not edit.
from __future__ import annotations
from typing import Any, Callable, Literal, NotRequired, Protocol, Required, TypeAlias, TypedDict, overload
from .client import Cancellation, ServiceClient

T_MediaRelease = TypedDict('T_MediaRelease', {'id': Required['str'], 'title': Required['str'], 'type': Required['str'], 'languages': Required['list[str]']})
T_MediaMatch = TypedDict('T_MediaMatch', {'provider': Required['str'], 'external_id': Required['str'], 'title': Required['str'], 'aliases': Required['list[str]'], 'developers': Required['list[str]'], 'app_type': Required['str'], 'confirmed': NotRequired['bool'], 'metadata': NotRequired['dict[str, Any]']})
T_MediaSource = TypedDict('T_MediaSource', {'provider': Required['str'], 'status': Required['str'], 'error': NotRequired['str'], 'expires_at': NotRequired['float'], 'retry_at': NotRequired['float']})
T_MediaItem = TypedDict('T_MediaItem', {'id': Required['str'], 'source': Required['str'], 'sources': Required['list[str]'], 'external_id': Required['str'], 'kind': Required['str'], 'kinds': Required['list[str]'], 'label': Required['str'], 'url': Required['str'], 'thumbnail_url': Required['str'], 'width': Required['int'], 'height': Required['int'], 'releases': Required['list[T_MediaRelease]'], 'original_available': Required['bool'], 'selected': Required['bool'], 'game_id': NotRequired['str'], 'candidate_id': NotRequired['str'], 'versions': NotRequired['list[str]']})
T_LibraryMedia = TypedDict('T_LibraryMedia', {'items': Required['list[T_MediaItem]'], 'bindings': Required['list[T_MediaMatch]'], 'sources': Required['list[T_MediaSource]'], 'running': Required['bool'], 'selected_id': Required['str'], 'manual': Required['bool']})
T_MediaImage = TypedDict('T_MediaImage', {'path': Required['str'], 'width': Required['int'], 'height': Required['int'], 'original_available': Required['bool']})
T_TranslationStats = TypedDict('T_TranslationStats', {'written': Required['int'], 'skipped': Required['int'], 'failed': Required['int'], 'pending': Required['int']})
T_Scope = TypedDict('T_Scope', {'game_id': Required['str'], 'target_lang': Required['str'], 'generation': Required['int']})
T_InterfaceNameMatch = TypedDict('T_InterfaceNameMatch', {'character_id': Required['str'], 'display_name': Required['str'], 'entity_type': Required["Literal['person', 'place', 'organization', 'object', 'term', 'unknown']"], 'revision': Required['str'], 'source': Required['str'], 'translation': Required['str'], 'is_manual': Required['bool']})
T_InterfaceNameAssociation = TypedDict('T_InterfaceNameAssociation', {'candidates': Required['list[T_InterfaceNameMatch]'], 'linked': NotRequired['T_InterfaceNameMatch'], 'local': Required['bool'], 'conflict': Required['bool']})
T_TextEntry = TypedDict('T_TextEntry', {'id': Required['str'], 'game_id': Required['str'], 'target_lang': Required['str'], 'source': Required['str'], 'translation': Required['str'], 'speaker': Required['str'], 'entry_type': Required['str'], 'character_id': Required['str'], 'version': Required['str'], 'is_manual': Required['bool'], 'context_summary': NotRequired['str'], 'context': NotRequired['list[dict[str, Any]]'], 'typography': NotRequired['dict[str, Any]'], 'style_spans': NotRequired['list[dict[str, Any]]'], 'interface_name': NotRequired['T_InterfaceNameAssociation'], 'context_key': NotRequired['str']})
T_TextPage = TypedDict('T_TextPage', {'entries': Required['list[T_TextEntry]'], 'total': Required['int'], 'offset': Required['int'], 'legacy_available': NotRequired['bool']})
T_Task = TypedDict('T_Task', {'id': Required['str'], 'kind': NotRequired['str'], 'message': Required['str'], 'error': NotRequired['str'], 'plugin_id': NotRequired['str'], 'command_id': NotRequired['str'], 'state': Required["Literal['idle', 'running', 'cancelling', 'completed', 'cancelled', 'failed']"], 'progress': Required['int'], 'total': Required['int'], 'scope': NotRequired['T_Scope'], 'result': NotRequired['Any'], 'translation_stats': NotRequired['T_TranslationStats'], 'panel_id': NotRequired['str']})
T_PreviewEntry = TypedDict('T_PreviewEntry', {'id': Required['str'], 'source': Required['str'], 'translation': Required['str'], 'previous_translation': Required['str'], 'version': Required['str'], 'valid': Required['bool'], 'typography': NotRequired['dict[str, Any]'], 'style_spans': NotRequired['list[dict[str, Any]]']})
T_ChangePreview = TypedDict('T_ChangePreview', {'id': Required['str'], 'scope': Required['T_Scope'], 'entries': Required['list[T_PreviewEntry]']})
T_StructuredError = TypedDict('T_StructuredError', {'code': Required['str'], 'message': Required['str'], 'details': NotRequired['Any']})
T_GameCapabilities = TypedDict('T_GameCapabilities', {'realtime_text': Required['bool'], 'speaker': Required['bool'], 'choices': Required['bool'], 'prefetch': Required['bool'], 'offline_scan': Required['bool'], 'runtime_scan': Required['bool'], 'native_history': NotRequired['bool']})
T_PluginConfigurationResult = TypedDict('T_PluginConfigurationResult', {'values': Required['T_Settings'], 'revision': Required['int'], 'game_hook': NotRequired['T_GameHookStatus']})
T_SettingsSnapshot = TypedDict('T_SettingsSnapshot', {'values': Required['T_Settings'], 'revision': Required['int']})
T_LogEntry = TypedDict('T_LogEntry', {'id': Required['int'], 'time': Required['float'], 'message': Required['str'], 'session_id': NotRequired['str'], 'level': NotRequired["Literal['DEBUG', 'INFO', 'WARNING', 'ERROR']"], 'module': NotRequired['str'], 'source': NotRequired['str'], 'event': NotRequired['str'], 'details': NotRequired['dict[str, Any]'], 'body': NotRequired['bool'], 'summary': NotRequired['bool']})
T_PluginExample = TypedDict('T_PluginExample', {'id': Required['str'], 'name': Required['str'], 'description': Required['str'], 'usage': Required['str']})
T_LibraryGame = TypedDict('T_LibraryGame', {'game_id': Required['str'], 'title': Required['str'], 'game_version': Required['str'], 'engine': Required['str'], 'engine_version': Required['str'], 'exe_path': Required['str'], 'directory': Required['str'], 'available': Required['bool'], 'added_at': Required['int'], 'last_launched_at': Required['int'], 'cover_version': Required['str'], 'custom_cover': Required['bool']})
T_LibraryImportError = TypedDict('T_LibraryImportError', {'path': Required['str'], 'message': Required['str']})
T_LibraryScanGame = TypedDict('T_LibraryScanGame', {'game_id': Required['str'], 'title': Required['str'], 'engine': Required['str'], 'engine_version': Required['str'], 'path': Required['str'], 'already_added': Required['bool']})
T_LibraryScan = TypedDict('T_LibraryScan', {'id': Required['str'], 'state': Required["Literal['running', 'cancelling', 'completed', 'cancelled', 'failed']"], 'progress': Required['int'], 'message': Required['str'], 'games': Required['list[T_LibraryScanGame]'], 'errors': Required['list[T_LibraryImportError]'], 'error': NotRequired['str']})
T_LibraryAddResult = TypedDict('T_LibraryAddResult', {'added': Required['list[str]'], 'errors': Required['list[T_LibraryImportError]']})
T_LogSession = TypedDict('T_LogSession', {'id': Required['str'], 'current': Required['bool']})
T_LogPage = TypedDict('T_LogPage', {'session_id': Required['str'], 'cursor': Required['int'], 'has_more': Required['bool'], 'entries': Required['list[T_LogEntry]']})
T_LibraryVersion = TypedDict('T_LibraryVersion', {'game_id': Required['str'], 'title': Required['str'], 'game_version': Required['str'], 'engine': Required['str'], 'engine_version': Required['str'], 'exe_path': Required['str'], 'directory': Required['str'], 'available': Required['bool'], 'added_at': Required['int'], 'last_launched_at': Required['int'], 'cover_version': Required['str'], 'custom_cover': Required['bool'], 'version_label': Required['str'], 'removed': Required['bool']})
T_LibraryWork = TypedDict('T_LibraryWork', {'game_id': Required['str'], 'title': Required['str'], 'game_version': Required['str'], 'engine': Required['str'], 'engine_version': Required['str'], 'exe_path': Required['str'], 'directory': Required['str'], 'available': Required['bool'], 'added_at': Required['int'], 'last_launched_at': Required['float'], 'cover_version': Required['str'], 'custom_cover': Required['bool'], 'work_id': Required['str'], 'version_count': Required['int'], 'favorite': Required['bool'], 'total_seconds': Required['float'], 'cover_game_id': Required['str'], 'default_game_id': Required['str'], 'game_ids': NotRequired['list[str]']})
T_PlaySession = TypedDict('T_PlaySession', {'id': Required['str'], 'game_id': Required['str'], 'started_at': Required['float'], 'last_at': Required['float'], 'seconds': Required['float'], 'ended': Required['int'], 'version': Required['str'], 'removed': Required['bool']})
T_Playtime_T_days_item = TypedDict('T_Playtime_T_days_item', {'day': Required['str'], 'seconds': Required['float']})
T_Playtime = TypedDict('T_Playtime', {'total_seconds': Required['float'], 'version_seconds': Required['float'], 'first_at': Required['float'], 'last_at': Required['float'], 'session_count': Required['int'], 'sessions': Required['list[T_PlaySession]'], 'days': Required['list[T_Playtime_T_days_item]']})
T_ReadingProgress = TypedDict('T_ReadingProgress', {'status': Required["Literal['pending', 'ready', 'unsupported']"], 'read': Required['int'], 'total': Required['int'], 'percent': Required['float'], 'inherited': Required['int'], 'updated_at': Required['float']})
T_GameMetadata = TypedDict('T_GameMetadata', {'description': NotRequired['str'], 'developers': NotRequired['list[str]'], 'publishers': NotRequired['list[str]'], 'release_date': NotRequired['str'], 'genres': NotRequired['list[str]'], 'languages': NotRequired['list[str]']})
T_GameDetails_T_links_item = TypedDict('T_GameDetails_T_links_item', {'provider': Required['str'], 'url': Required['str'], 'title': Required['str']})
T_GameDetails_T_suggestions_item = TypedDict('T_GameDetails_T_suggestions_item', {'work_id': Required['str'], 'title': Required['str']})
T_GameDetails = TypedDict('T_GameDetails', {'work_id': Required['str'], 'title': Required['str'], 'favorite': Required['bool'], 'notes': Required['str'], 'default_game_id': Required['str'], 'cover_game_id': Required['str'], 'cover_candidate_id': Required['str'], 'versions': Required['list[T_LibraryVersion]'], 'selected': Required['T_LibraryVersion'], 'automatic_game_id': NotRequired['str'], 'metadata': Required['T_GameMetadata'], 'metadata_sources': Required['dict[str, Any]'], 'links': Required['list[T_GameDetails_T_links_item]'], 'playtime': Required['T_Playtime'], 'reading': Required['T_ReadingProgress'], 'suggestions': Required['list[T_GameDetails_T_suggestions_item]']})
T_OcrModelState = TypedDict('T_OcrModelState', {'running': Required['bool'], 'phase': NotRequired["Literal['idle', 'preparing', 'verifying', 'ready', 'verified', 'cancelled', 'error']"], 'kind': Required['str'], 'done': Required['int'], 'total': Required['int'], 'error': Required['str'], 'det_ready': Required['bool'], 'rec_ready': Required['bool'], 'recognition_download': NotRequired['bool']})
T_OcrState_T_region_0 = TypedDict('T_OcrState_T_region_0', {'x': Required['float'], 'y': Required['float'], 'width': Required['float'], 'height': Required['float']})
T_OcrState = TypedDict('T_OcrState', {'active': Required['bool'], 'session_id': Required['str'], 'automatic': Required['bool'], 'paused': Required['bool'], 'busy': Required['bool'], 'error': Required['str'], 'models': Required['T_OcrModelState'], 'region': Required['T_OcrState_T_region_0 | None'], 'stage': Required['str'], 'elapsed_ms': Required['int'], 'error_phase': NotRequired['str'], 'retry_after': NotRequired['float'], 'result_revision': NotRequired['int'], 'actions': NotRequired['list[str]']})
T_OcrBlock = TypedDict('T_OcrBlock', {'id': Required['str'], 'source': Required['str'], 'polygon': Required['list[list[float]]'], 'order': Required['int'], 'translation': Required['str'], 'confidence': NotRequired['float']})
T_OcrPreview = TypedDict('T_OcrPreview', {'id': Required['str'], 'busy': Required['bool'], 'stage': Required['str'], 'error': Required['str'], 'original': Required['str'], 'processed': Required['str'], 'width': Required['int'], 'height': Required['int'], 'raw': Required['list[T_OcrBlock]'], 'blocks': Required['list[T_OcrBlock]'], 'elapsed_ms': Required['int'], 'image_difference': Required['float | None'], 'text_similarity': Required['float | None'], 'image_revision': NotRequired['int'], 'stale': NotRequired['bool'], 'capturing': NotRequired['bool']})
T_GameCleanupOptions = TypedDict('T_GameCleanupOptions', {'delete_translations': Required['bool'], 'delete_characters': Required['bool'], 'delete_manual': Required['bool']})
T_Settings = TypedDict('T_Settings', {'version': Required['str'], 'translation_engine': Required['str'], 'source_lang': Required['str'], 'target_lang': Required['str'], 'ui_theme': Required["Literal['light', 'dark', 'system']"], 'close_action': NotRequired["Literal['ask', 'tray', 'quit']"], 'shortcuts': Required['dict[str, str]'], 'custom_select_options': NotRequired['dict[str, list[str]]'], 'provider_models': NotRequired['dict[str, list[str]]'], 'hidden_translation_services': NotRequired['list[str]'], 'character_column_widths': NotRequired['dict[str, float]'], 'game_cleanup_options': NotRequired['T_GameCleanupOptions'], 'renpy_tools_games': NotRequired['dict[str, T_RenpyToolOptions]'], 'auto_collect_names': Required['bool'], 'font_adaptation': NotRequired['T_FontAdaptation']})
T_Game = TypedDict('T_Game', {'cache_id': Required['str'], 'title': Required['str'], 'engine': Required['str'], 'exe_path': Required['str'], 'root_dir': NotRequired['str'], 'content_dir': NotRequired['str'], 'engine_version': NotRequired['str'], 'bundle_path': NotRequired['str'], 'capabilities': Required['T_GameCapabilities'], 'engine_name': NotRequired['str']})
T_SavedGame = TypedDict('T_SavedGame', {'game_id': Required['str'], 'title': Required['str'], 'has_target': Required['bool'], 'capabilities': NotRequired['T_GameCapabilities | None']})
T_Provider = TypedDict('T_Provider', {'id': Required['str'], 'name': Required['str'], 'protocol': Required['str'], 'url': Required['str'], 'api_key': Required['str'], 'model': Required['str'], 'profile': NotRequired['str'], 'chat_path': NotRequired['str'], 'recommended_models': Required['list[str]'], 'is_custom': NotRequired['bool']})
T_Character = TypedDict('T_Character', {'character_id': Required['str'], 'variable_locked': NotRequired['bool'], 'variable_ids': NotRequired['list[str]'], 'display_name': Required['str'], 'translated_name': Required['str'], 'gender': Required['str'], 'notes': Required['str'], 'game_id': NotRequired['str'], 'created_at': NotRequired['int'], 'updated_at': NotRequired['int'], 'promoted_from': NotRequired['str'], 'entity_type': NotRequired["Literal['person', 'place', 'organization', 'object', 'term', 'unknown']"], 'auto_notes': NotRequired['str'], 'manual_notes': NotRequired['str'], 'aliases': NotRequired['list[T_AliasMapping]'], 'revision': NotRequired['str']})
T_Plugin_T_engines_item = TypedDict('T_Plugin_T_engines_item', {'id': Required['str'], 'label': Required['str'], 'enabled': Required['bool']})
T_Plugin = TypedDict('T_Plugin', {'id': Required['str'], 'name': Required['str'], 'version': Required['str'], 'description': Required['str'], 'usage': Required['str'], 'error': Required['str'], 'path': Required['str'], 'enabled': Required['bool'], 'template': Required['bool'], 'compatible': Required['bool'], 'settings': Required['list[T_PluginField]'], 'values': Required['dict[str, Any]'], 'commands': Required['list[T_PluginCommand]'], 'translators': Required['list[T_PluginTranslator]'], 'ui': Required['T_PluginUi'], 'builtin': Required['bool'], 'restart_required': Required['bool'], 'development': NotRequired['bool'], 'category': NotRequired["Literal['capture', 'translation', 'display', 'tools', 'library', 'core', 'other']"], 'management_group': NotRequired["Literal['membership', 'game_tools', 'custom', 'basic', 'system']"], 'source_kind': NotRequired["Literal['official_source', 'official_binary', 'installed_source', 'installed_binary']"], 'disable_reason': NotRequired["Literal['', 'required', 'in_use']"], 'cleanup_required': NotRequired['bool'], 'restart_pending': NotRequired['bool'], 'related_to': NotRequired['str'], 'entry_pages': NotRequired['list[str]'], 'bundled_update_version': NotRequired['str'], 'blocked_by': NotRequired['str'], 'engines': NotRequired['list[T_Plugin_T_engines_item]']})
T_ShortcutAction = TypedDict('T_ShortcutAction', {'id': Required['str'], 'group': Required['str'], 'scope': Required['str'], 'default': Required['str'], 'allow_in_input': Required['bool'], 'conflicts_with': Required['list[str]']})
T_GameHookStatus = TypedDict('T_GameHookStatus', {'game_id': Required['str'], 'hook_state': Required["Literal['no_game', 'absent', 'present', 'retained', 'unknown', 'in_use']"], 'command': Required['str'], 'effect': NotRequired['str']})
T_InitialState_T_settings_5f_recovery = TypedDict('T_InitialState_T_settings_5f_recovery', {'path': Required['str'], 'from_backup': Required['bool']})
T_InitialState_T_capabilities = TypedDict('T_InitialState_T_capabilities', {'platform': Required['str'], 'wayland': Required['bool'], 'overlay': Required['bool']})
T_InitialState_T_game_5f_options = TypedDict('T_InitialState_T_game_5f_options', {'enabled': Required['bool'], 'features': Required['dict[str, bool]']})
T_InitialState = TypedDict('T_InitialState', {'protocol_version': Required['int'], 'version': Required['str'], 'settings': Required['T_Settings'], 'settings_recovery': NotRequired['T_InitialState_T_settings_5f_recovery'], 'games': Required['list[T_SavedGame]'], 'game': Required['T_Game | None'], 'scope': Required['T_Scope'], 'task': Required['T_Task'], 'status': Required['str'], 'capabilities': Required['T_InitialState_T_capabilities'], 'game_running': Required['bool'], 'game_connected': NotRequired['bool'], 'overlay_visible': Required['bool'], 'overlay_passthrough': Required['bool'], 'game_options': Required['T_InitialState_T_game_5f_options'], 'translation_languages': Required['list[str]'], 'shortcut_defaults': Required['dict[str, str]'], 'shortcut_actions': Required['list[T_ShortcutAction]'], 'providers': Required['list[T_Provider]'], 'locale': Required['str'], 'messages': Required['dict[str, str]'], 'runtime': NotRequired['T_PluginRuntimeState']})
T_OverlayInteraction = TypedDict('T_OverlayInteraction', {'passthrough': Required['bool'], 'available': NotRequired['bool'], 'reason': NotRequired['str']})
T_ShortcutResult_0 = TypedDict('T_ShortcutResult_0', {'handled': Required['bool']})
T_ShortcutResult_1 = TypedDict('T_ShortcutResult_1', {'available': NotRequired['bool'], 'visible': Required['bool']})
T_ShortcutResult_5 = TypedDict('T_ShortcutResult_5', {'shown': Required['bool']})
T_ShortcutResult: TypeAlias = 'T_ShortcutResult_0 | T_ShortcutResult_1 | T_OverlayInteraction | T_OcrState | None | T_ShortcutResult_5'
T_UpdateInfo = TypedDict('T_UpdateInfo', {'tag_name': Required['str'], 'html_url': Required['str'], 'body': Required['str'], 'published_at': Required['str'], 'available': Required['bool']})
T_TranslationDisplay = TypedDict('T_TranslationDisplay', {'text': Required['str'], 'screen_text': NotRequired['bool'], 'context': NotRequired['dict[str, Any]'], 'is_status': NotRequired['bool'], 'is_partial': NotRequired['bool'], 'ocr': NotRequired['bool'], 'dialogue': NotRequired['dict[str, Any] | None'], 'choices': NotRequired['list[dict[str, Any]]'], 'runs': NotRequired['list[dict[str, Any]]'], 'visible_page': NotRequired['list[str | int]'], 'diagnostic': NotRequired['dict[str, Any]']})
T_WorkbenchView = TypedDict('T_WorkbenchView', {'tab': NotRequired["Literal['translation', 'interface', 'characters', 'fonts']"], 'game': NotRequired['str'], 'search': NotRequired['str'], 'status': NotRequired["Literal['all', 'missing', 'manual']"], 'page': NotRequired['int'], 'selected': NotRequired['T_TextEntry | None'], 'draft': NotRequired['str'], 'characterId': NotRequired['str | None'], 'scroll': NotRequired['float'], 'splitRatio': NotRequired['float'], 'textTab': NotRequired["Literal['translation', 'interface']"], 'legacyArchive': NotRequired['bool'], 'association': NotRequired["Literal['all', 'linked', 'unlinked']"]})
T_NativeShortcutIssues_value = TypedDict('T_NativeShortcutIssues_value', {'binding': Required['str'], 'kind': Required["Literal['conflict', 'unavailable']"]})
T_NativeShortcutIssues: TypeAlias = 'dict[str, T_NativeShortcutIssues_value]'
T_PluginRuntimeState_T_contributions_T_pages_item = TypedDict('T_PluginRuntimeState_T_contributions_T_pages_item', {'id': Required['str'], 'plugin_id': Required['str'], 'generation': Required['int'], 'renderer': NotRequired['str'], 'page_id': NotRequired['str'], 'name': NotRequired['str'], 'kind': NotRequired["Literal['external']"]})
T_PluginRuntimeState_T_contributions_T_panels_item = TypedDict('T_PluginRuntimeState_T_contributions_T_panels_item', {'id': Required['str'], 'plugin_id': Required['str'], 'generation': Required['int'], 'panel_id': Required['str'], 'name': Required['str']})
T_PluginRuntimeState_T_contributions_T_toolbar_item = TypedDict('T_PluginRuntimeState_T_contributions_T_toolbar_item', {'id': Required['str'], 'plugin_id': Required['str'], 'generation': Required['int'], 'command_id': Required['str'], 'name': Required['str']})
T_PluginRuntimeState_T_contributions_T_commands_item = TypedDict('T_PluginRuntimeState_T_contributions_T_commands_item', {'id': Required['str'], 'plugin_id': Required['str'], 'generation': Required['int'], 'command_id': Required['str'], 'name': Required['str']})
T_PluginRuntimeState_T_contributions_T_settings_item = TypedDict('T_PluginRuntimeState_T_contributions_T_settings_item', {'id': Required['str'], 'plugin_id': Required['str'], 'generation': Required['int'], 'name': Required['str'], 'fields': NotRequired['list[str]'], 'page': NotRequired["Literal['application', 'translation']"], 'panel': NotRequired['str'], 'window': NotRequired['str']})
T_PluginRuntimeState_T_contributions_T_shortcuts_item = TypedDict('T_PluginRuntimeState_T_contributions_T_shortcuts_item', {'id': Required['str'], 'plugin_id': Required['str'], 'generation': Required['int'], 'group': Required['str'], 'scope': Required['str'], 'default': Required['str'], 'allow_in_input': Required['bool'], 'conflicts_with': Required['list[str]'], 'command_id': Required['str'], 'label': Required['str']})
T_PluginRuntimeState_T_contributions_T_home_5f_actions_item = TypedDict('T_PluginRuntimeState_T_contributions_T_home_5f_actions_item', {'id': Required['str'], 'plugin_id': Required['str'], 'generation': Required['int'], 'name': Required['str'], 'window_id': Required['str']})
T_PluginRuntimeState_T_contributions_T_actions_item = TypedDict('T_PluginRuntimeState_T_contributions_T_actions_item', {'id': Required['str'], 'name': Required['str'], 'placement': Required["Literal['home', 'library.game', 'library.details', 'workbench', 'texts', 'translation.services', 'settings']"], 'plugin_id': Required['str'], 'generation': Required['int'], 'command_id': NotRequired['str'], 'window_id': NotRequired['str']})
T_PluginRuntimeState_T_contributions_T_sections_item = TypedDict('T_PluginRuntimeState_T_contributions_T_sections_item', {'id': Required['str'], 'placement': Required["Literal['home', 'library.game', 'library.details', 'workbench', 'texts', 'translation.services', 'settings']"], 'plugin_id': Required['str'], 'generation': Required['int'], 'panel_id': Required['str']})
T_PluginRuntimeState_T_contributions = TypedDict('T_PluginRuntimeState_T_contributions', {'pages': NotRequired['list[T_PluginRuntimeState_T_contributions_T_pages_item]'], 'panels': NotRequired['list[T_PluginRuntimeState_T_contributions_T_panels_item]'], 'toolbar': NotRequired['list[T_PluginRuntimeState_T_contributions_T_toolbar_item]'], 'commands': NotRequired['list[T_PluginRuntimeState_T_contributions_T_commands_item]'], 'settings': NotRequired['list[T_PluginRuntimeState_T_contributions_T_settings_item]'], 'shortcuts': NotRequired['list[T_PluginRuntimeState_T_contributions_T_shortcuts_item]'], 'home_actions': NotRequired['list[T_PluginRuntimeState_T_contributions_T_home_5f_actions_item]'], 'actions': NotRequired['list[T_PluginRuntimeState_T_contributions_T_actions_item]'], 'sections': NotRequired['list[T_PluginRuntimeState_T_contributions_T_sections_item]']})
T_PluginRuntimeState_T_available_value = TypedDict('T_PluginRuntimeState_T_available_value', {'plugin_id': Required['str'], 'generation': Required['int']})
T_PluginRuntimeState_T_feature_5f_access_value = TypedDict('T_PluginRuntimeState_T_feature_5f_access_value', {'allowed': Required['bool'], 'reason': Required['str'], 'required_tier': Required['str']})
T_PluginRuntimeState = TypedDict('T_PluginRuntimeState', {'states': Required['dict[str, str]'], 'errors': Required['dict[str, str]'], 'bindings': Required['dict[str, str]'], 'pending': Required['dict[str, str] | None'], 'recovery': Required['str'], 'contributions': Required['T_PluginRuntimeState_T_contributions'], 'providers': Required['dict[str, list[str]]'], 'extensions': NotRequired['dict[str, list[str]]'], 'available': NotRequired['dict[str, T_PluginRuntimeState_T_available_value]'], 'feature_access': NotRequired['dict[str, T_PluginRuntimeState_T_feature_5f_access_value]']})
T_RenpyToolsStatus_T_gallery = TypedDict('T_RenpyToolsStatus_T_gallery', {'enabled': Required['bool'], 'support': Required["Literal['unknown', 'supported', 'partial', 'unsupported']"], 'entries': Required['int'], 'adapted': Required['int'], 'skipped': Required['int']})
T_RenpyToolsStatus = TypedDict('T_RenpyToolsStatus', {'game_id': Required['str'], 'supported': Required['bool'], 'connection': Required["Literal['disconnected', 'legacy', 'ready']"], 'opacity': Required['int'], 'opacity_state': Required["Literal['original', 'pending', 'applied', 'unsupported']"], 'gallery': Required['T_RenpyToolsStatus_T_gallery'], 'applied_opacity': Required['int | None'], 'error': NotRequired['str']})
T_RenpyToolOptions_T_features = TypedDict('T_RenpyToolOptions_T_features', {'gallery': NotRequired['bool'], 'dialogue_opacity': NotRequired['bool']})
T_RenpyToolOptions = TypedDict('T_RenpyToolOptions', {'dialogue_opacity': Required['int'], 'enabled': NotRequired['bool'], 'features': NotRequired['T_RenpyToolOptions_T_features']})
T_OcrResult = TypedDict('T_OcrResult', {'session_id': Required['str'], 'revision': Required['int'], 'blocks': Required['list[T_OcrBlock]'], 'image': Required['str'], 'width': Required['int'], 'height': Required['int']})
T_BuiltinKeyInfo = TypedDict('T_BuiltinKeyInfo', {'plan': Required["Literal['free', 'basic', 'plus', 'pro', 'unknown']"], 'tier_name': Required['str'], 'state': Required["Literal['active', 'expired', 'blocked', 'invalid', 'unissued']"], 'expires_at': Required['str | None'], 'is_hwid_key': Required['bool'], 'is_plus_trial': NotRequired['bool'], 'using_free': NotRequired['bool']})
T_PluginCommandContext = TypedDict('T_PluginCommandContext', {'game_id': NotRequired['str'], 'target_lang': NotRequired['str'], 'source': NotRequired['str'], 'sources': NotRequired['list[str]'], 'ids': NotRequired['list[str]']})
T_PluginTask_T_scope = TypedDict('T_PluginTask_T_scope', {'game_id': Required['str'], 'target_lang': Required['str'], 'generation': Required['int']})
T_PluginTask = TypedDict('T_PluginTask', {'id': Required['str'], 'state': Required["Literal['idle', 'running', 'cancelling', 'completed', 'cancelled', 'failed']"], 'progress': Required['float'], 'total': Required['float'], 'message': Required['str'], 'plugin_id': NotRequired['str'], 'panel_id': NotRequired['str'], 'command_id': NotRequired['str'], 'result': NotRequired['Any'], 'error': NotRequired['str'], 'scope': NotRequired['T_PluginTask_T_scope']})
T_LogStatus = TypedDict('T_LogStatus', {'session_id': Required['str'], 'active': Required['bool'], 'expires_at': Required['float'], 'capture_id': Required['str'], 'capture_bytes': Required['int'], 'capture_limit': Required['int'], 'dropped': Required['int'], 'write_failed': Required['bool'], 'log_to_file': Required['bool'], 'log_retention_days': Required['int'], 'capture_version': NotRequired['int']})
T_FontAsset = TypedDict('T_FontAsset', {'id': Required['str'], 'name': Required['str'], 'family': Required['str'], 'version': Required['str'], 'url': Required['str'], 'source': Required['str'], 'sha256': Required['str'], 'download_sha256': Required['str'], 'member': Required['str'], 'suffix': Required['str'], 'license': Required['str'], 'license_file': Required['str'], 'exclude': Required['str'], 'size': Required['int'], 'face': Required['int'], 'axes': Required['dict[str, float]'], 'ready': Required['bool']})
T_FontPreset = TypedDict('T_FontPreset', {'assets': Required['list[T_FontAsset]'], 'weight': Required['int'], 'substitute': Required['bool'], 'name': Required['str'], 'fallback_style': Required['bool'], 'ready': Required['bool'], 'missing_bytes': Required['int'], 'preview': Required['str']})
T_FontCatalog = TypedDict('T_FontCatalog', {'id': Required['str'], 'language': Required['str'], 'sample': Required['str'], 'required_count': Required['int'], 'presets': Required['dict[str, T_FontPreset]']})
T_SystemFont = TypedDict('T_SystemFont', {'id': Required['str'], 'family': Required['str'], 'style': Required['str']})
T_FontDownload = TypedDict('T_FontDownload', {'id': Required['str'], 'language': Required['str'], 'category': Required['str'], 'state': Required['str'], 'asset': Required['str'], 'error': Required['str'], 'done': Required['int'], 'total': Required['int']})
T_GameFont = TypedDict('T_GameFont', {'id': Required['str'], 'aliases': Required['list[str]'], 'family': Required['str'], 'style': Required['str'], 'category': Required['str'], 'confident': Required['bool'], 'override': Required['str'], 'sample': Required['str'], 'face': Required['int'], 'available': Required['bool']})
T_FontPreview_T_glyph_5f_runs_item = TypedDict('T_FontPreview_T_glyph_5f_runs_item', {'family': Required['str'], 'style': Required['str'], 'glyphs': Required['list[int]'], 'font_id': NotRequired['str']})
T_FontPreview = TypedDict('T_FontPreview', {'image': Required['str'], 'glyph_runs': Required['list[T_FontPreview_T_glyph_5f_runs_item]'], 'missing': Required['int'], 'text': Required['str'], 'unexpected_fallback': NotRequired['int'], 'ready': NotRequired['bool']})
T_FontAdaptation_T_overrides_value_value = TypedDict('T_FontAdaptation_T_overrides_value_value', {'family': Required['str'], 'style': Required['str']})
T_FontAdaptation = TypedDict('T_FontAdaptation', {'enabled': Required['bool'], 'overrides': Required['dict[str, dict[str, T_FontAdaptation_T_overrides_value_value]]']})
T_AliasMapping = TypedDict('T_AliasMapping', {'source': Required['str'], 'translation': Required['str']})
T_DesktopUpdateStatus = TypedDict('T_DesktopUpdateStatus', {'seq': Required['int'], 'phase': Required["Literal['idle', 'downloading', 'verifying', 'staging', 'ready', 'cancelling', 'cancelled', 'failed', 'applying']"], 'received_bytes': Required['int'], 'total_bytes': Required['int'], 'job_id': NotRequired['str'], 'kind': NotRequired["Literal['full', 'patch']"], 'target_version': NotRequired['str'], 'reason': NotRequired["Literal['source_mode', 'legacy_manifest', 'untrusted_release', 'unsupported_platform', 'updater_invalid', 'game_connected', 'task_running', 'patch_base_changed', 'update_busy', 'stale_offer', 'stale_job', 'cancelled', 'signature_invalid', 'release_mismatch', 'manual_release', 'invalid_release', 'invalid_package', 'unsafe_url', 'unauthorized_url', 'redirect_limit', 'content_encoding', 'metadata_too_large', 'proxy_error', 'network_error', 'retryable_http', 'range_mismatch', 'unexpected_http', 'oversized_download', 'incomplete_download', 'package_hash_mismatch', 'manifest_hash_mismatch', 'incomplete_payload', 'unsafe_path', 'invalid_transaction', 'oversized_archive', 'download_busy', 'permission_denied', 'disk_full', 'shutdown_failed', 'recovery_required', 'file_in_use', 'rolled_back', 'profile_conflict'] | None"], 'last_result': NotRequired['T_DesktopUpdateResult']})
T_DesktopUpdateResult = TypedDict('T_DesktopUpdateResult', {'transaction_id': Required['str'], 'result': Required["Literal['committed', 'rolled_back', 'rollback_pending']"], 'version': Required['str'], 'reason': NotRequired["Literal['source_mode', 'legacy_manifest', 'untrusted_release', 'unsupported_platform', 'updater_invalid', 'game_connected', 'task_running', 'patch_base_changed', 'update_busy', 'stale_offer', 'stale_job', 'cancelled', 'signature_invalid', 'release_mismatch', 'manual_release', 'invalid_release', 'invalid_package', 'unsafe_url', 'unauthorized_url', 'redirect_limit', 'content_encoding', 'metadata_too_large', 'proxy_error', 'network_error', 'retryable_http', 'range_mismatch', 'unexpected_http', 'oversized_download', 'incomplete_download', 'package_hash_mismatch', 'manifest_hash_mismatch', 'incomplete_payload', 'unsafe_path', 'invalid_transaction', 'oversized_archive', 'download_busy', 'permission_denied', 'disk_full', 'shutdown_failed', 'recovery_required', 'file_in_use', 'rolled_back', 'profile_conflict'] | None"], 'seq': Required['int']})
T_DesktopUpdateOffer_T_packages_item = TypedDict('T_DesktopUpdateOffer_T_packages_item', {'kind': Required["Literal['full', 'patch']"], 'size': Required['int']})
T_DesktopUpdateOffer = TypedDict('T_DesktopUpdateOffer', {'status': Required["Literal['current', 'available', 'manual_only', 'failed']"], 'current_version': Required['str'], 'target_version': NotRequired['str'], 'release_url': Required['str'], 'notes_summary': NotRequired['dict[str, str]'], 'packages': Required['list[T_DesktopUpdateOffer_T_packages_item]'], 'preferred_kind': NotRequired["Literal['full', 'patch']"], 'offer_id': NotRequired['str'], 'reason': NotRequired["Literal['source_mode', 'legacy_manifest', 'untrusted_release', 'unsupported_platform', 'updater_invalid', 'game_connected', 'task_running', 'patch_base_changed', 'update_busy', 'stale_offer', 'stale_job', 'cancelled', 'signature_invalid', 'release_mismatch', 'manual_release', 'invalid_release', 'invalid_package', 'unsafe_url', 'unauthorized_url', 'redirect_limit', 'content_encoding', 'metadata_too_large', 'proxy_error', 'network_error', 'retryable_http', 'range_mismatch', 'unexpected_http', 'oversized_download', 'incomplete_download', 'package_hash_mismatch', 'manifest_hash_mismatch', 'incomplete_payload', 'unsafe_path', 'invalid_transaction', 'oversized_archive', 'download_busy', 'permission_denied', 'disk_full', 'shutdown_failed', 'recovery_required', 'file_in_use', 'rolled_back', 'profile_conflict'] | None"]})
T_DailyQuotaState = TypedDict('T_DailyQuotaState', {'blocked': Required['bool'], 'checking': Required['bool'], 'current_limit': Required['int | None'], 'reset_at': Required['str'], 'reset_local': Required['str'], 'revision': Required['int'], 'retry_after': Required['float']})
T_CleanupProgress = TypedDict('T_CleanupProgress', {'cleanup_id': Required['str'], 'seq': Required['int'], 'state': Required["Literal['running', 'done', 'failed']"], 'phase': Required["Literal['waiting', 'preparing', 'disconnecting', 'uninstalling', 'deleting', 'finishing']"], 'current': Required['int'], 'total': Required['int'], 'completed': Required['int'], 'uninstalled': Required['int'], 'game_id': NotRequired['str'], 'data_cleared': NotRequired['bool'], 'failed_phase': NotRequired['str'], 'error_code': NotRequired['str']})
T_PluginField_T_options_item_1 = TypedDict('T_PluginField_T_options_item_1', {'label': Required['str'], 'value': Required['str']})
T_PluginField = TypedDict('T_PluginField', {'id': Required['str'], 'label': NotRequired['str'], 'name': NotRequired['str'], 'type': Required["Literal['text', 'password', 'integer', 'number', 'boolean', 'choice', 'textarea', 'multiselect', 'slider', 'managed_choice']"], 'default': NotRequired['Any'], 'min': NotRequired['float'], 'max': NotRequired['float'], 'step': NotRequired['float'], 'required': NotRequired['bool'], 'hint': NotRequired['str'], 'options': NotRequired['list[str | T_PluginField_T_options_item_1]']})
T_Condition = TypedDict('T_Condition', {'field': Required['str'], 'equals': Required['Any'], 'source': NotRequired["Literal['settings', 'inputs']"], 'command': NotRequired['str']})
T_UiNode = TypedDict('T_UiNode', {'type': Required["Literal['group', 'row', 'column', 'collapse', 'tabs', 'field', 'command', 'cancel', 'summary', 'progress', 'texts', 'results', 'preview']"], 'id': NotRequired['str'], 'label': NotRequired['str'], 'field': NotRequired['str'], 'source': NotRequired["Literal['settings', 'inputs']"], 'command': NotRequired['str'], 'children': NotRequired['list[T_UiNode]'], 'visibleWhen': NotRequired['T_Condition'], 'disabledWhen': NotRequired['T_Condition']})
T_PluginPage = TypedDict('T_PluginPage', {'id': Required['str'], 'name': Required['str'], 'capabilities': Required["list[Literal['texts.read', 'commands.run', 'changes.preview', 'changes.write', 'settings.read', 'settings.write', 'services.call', 'events.subscribe']]"], 'content': NotRequired['list[T_UiNode]'], 'command': NotRequired['str'], 'entry': NotRequired['str']})
T_PluginCommand = TypedDict('T_PluginCommand', {'id': Required['str'], 'name': Required['str'], 'inputs': NotRequired['list[T_PluginField]'], 'scope': NotRequired["Literal['application', 'game', 'text', 'workbench']"]})
T_PluginContext_T_scope = TypedDict('T_PluginContext_T_scope', {'game_id': Required['str'], 'target_lang': Required['str'], 'generation': Required['int']})
T_PluginContext = TypedDict('T_PluginContext', {'plugin_id': Required['str'], 'theme': Required["Literal['light', 'dark', 'system']"], 'locale': Required['str'], 'scope': Required['T_PluginContext_T_scope']})
T_PluginWindow = TypedDict('T_PluginWindow', {'id': Required['str'], 'name': Required['str'], 'entry': Required['str'], 'capabilities': Required["list[Literal['texts.read', 'commands.run', 'changes.preview', 'changes.write', 'settings.read', 'settings.write', 'services.call', 'events.subscribe']]"]})
T_PluginUi = TypedDict('T_PluginUi', {'pages': NotRequired['list[T_PluginPage]'], 'panels': NotRequired['list[T_PluginPage]'], 'toolbar': NotRequired['list[T_ToolbarCommand]'], 'windows': NotRequired['list[T_PluginWindow]'], 'shortcuts': NotRequired['list[T_PluginShortcut]'], 'settings': NotRequired['list[T_PluginSettingsSection]'], 'home_actions': NotRequired['list[T_PluginHomeAction]'], 'actions': NotRequired['list[T_PluginAction]'], 'sections': NotRequired['list[T_PluginSection]']})
T_PluginEvent_0 = TypedDict('T_PluginEvent_0', {'method': Required["Literal['task']"], 'params': Required['T_PluginTask']})
T_PluginEvent_1 = TypedDict('T_PluginEvent_1', {'method': Required["Literal['settings']"], 'params': Required['dict[str, Any]']})
T_PluginEvent: TypeAlias = 'T_PluginEvent_0 | T_PluginEvent_1'
T_ToolbarCommand = TypedDict('T_ToolbarCommand', {'id': Required['str'], 'name': Required['str'], 'command': Required['str']})
T_PluginTranslator = TypedDict('T_PluginTranslator', {'id': Required['str'], 'name': Required['str']})
T_PluginShortcut = TypedDict('T_PluginShortcut', {'id': Required['str'], 'name': Required['str'], 'command': Required['str'], 'keys': Required['str'], 'scope': NotRequired["Literal['application', 'workbench', 'game']"], 'allow_in_input': NotRequired['bool']})
T_PluginSettingsSection = TypedDict('T_PluginSettingsSection', {'id': Required['str'], 'name': Required['str'], 'fields': NotRequired['list[str]'], 'page': NotRequired["Literal['application', 'translation']"], 'panel': NotRequired['str'], 'window': NotRequired['str']})
T_PluginActionState = TypedDict('T_PluginActionState', {'game_setting': Required['str']})
T_PluginHomeAction = TypedDict('T_PluginHomeAction', {'id': Required['str'], 'name': Required['str'], 'window': Required['str'], 'state': NotRequired['T_PluginActionState']})
T_PluginAction = TypedDict('T_PluginAction', {'id': Required['str'], 'name': Required['str'], 'placement': Required["Literal['home', 'library.game', 'library.details', 'workbench', 'texts', 'translation.services', 'settings']"], 'command': NotRequired['str'], 'window': NotRequired['str'], 'state': NotRequired['T_PluginActionState']})
T_PluginSection = TypedDict('T_PluginSection', {'id': Required['str'], 'placement': Required["Literal['home', 'library.game', 'library.details', 'workbench', 'texts', 'translation.services', 'settings']"], 'panel': Required['str']})
T_Domain_5f_texts = TypedDict('T_Domain_5f_texts', {'game_id': Required['str'], 'source': Required['str'], 'translation': Required['str'], 'entry_type': Required['str'], 'speaker': Required['str'], 'character_id': Required['str'], 'is_manual': Required['bool'], 'created_at': Required['int'], 'updated_at': Required['int'], 'last_seen_at': Required['int'], 'seen_count': Required['int'], 'target_lang': Required['str'], 'row_version': Required['str'], 'id': Required['str'], 'fingerprint': Required['str'], 'context': Required['list[dict[str, Any]]'], 'metadata': Required['dict[str, Any]']})
T_Domain_5f_characters = TypedDict('T_Domain_5f_characters', {'game_id': Required['str'], 'character_id': Required['str'], 'display_name': Required['str'], 'gender': Required['str'], 'notes': Required['str'], 'name_source': Required['str'], 'translated_name': Required['str'], 'auto_notes': NotRequired['str'], 'name_translations': NotRequired['str'], 'revision': NotRequired['str'], 'promoted_from': NotRequired['str'], 'entity_type': NotRequired["Literal['person', 'place', 'organization', 'object', 'term', 'unknown']"], 'entity_type_source': NotRequired['str'], 'gender_source': NotRequired['str'], 'aliases': NotRequired['str'], 'variable_locked': NotRequired['bool'], 'updated_at': NotRequired['int']})
T_Domain_5f_games = TypedDict('T_Domain_5f_games', {'game_id': Required['str'], 'title': Required['str'], 'target': Required['dict[str, Any] | None'], 'added_at': Required['int'], 'last_launched_at': Required['int'], 'launch_path': Required['str'], 'cover_version': Required['str'], 'cover_custom': Required['bool'], 'custom_title': Required['str'], 'library_hidden': Required['bool']})
T_Domain_5f_works = TypedDict('T_Domain_5f_works', {'work_id': Required['str'], 'title': Required['str'], 'favorite': Required['bool'], 'notes': Required['str'], 'default_game_id': Required['str'], 'cover_game_id': Required['str'], 'cover_candidate_id': Required['str']})
T_Domain_5f_versions = TypedDict('T_Domain_5f_versions', {'game_id': Required['str'], 'work_id': Required['str'], 'label': Required['str'], 'removed': Required['bool'], 'auto_link': Required['bool'], 'snapshot': Required['dict[str, Any] | None']})
T_Domain_5f_media = TypedDict('T_Domain_5f_media', {'game_id': Required['str'], 'id': Required['str'], 'data': Required['dict[str, Any] | None']})
T_Domain_5f_media_5f_state = TypedDict('T_Domain_5f_media_5f_state', {'game_id': Required['str'], 'data': Required['dict[str, Any] | None']})
T_Domain_5f_play_5f_sessions = TypedDict('T_Domain_5f_play_5f_sessions', {'id': Required['str'], 'game_id': Required['str'], 'started_at': Required['float'], 'last_at': Required['float'], 'seconds': Required['float'], 'ended': Required['bool'], 'version': Required['str']})
T_Domain_5f_play_5f_days = TypedDict('T_Domain_5f_play_5f_days', {'session_id': Required['str'], 'day': Required['str'], 'seconds': Required['float']})
T_Domain_5f_reading_5f_state = TypedDict('T_Domain_5f_reading_5f_state', {'game_id': Required['str'], 'revision': Required['str'], 'status': Required['str'], 'updated_at': Required['float']})
T_Domain_5f_reading_5f_blocks = TypedDict('T_Domain_5f_reading_5f_blocks', {'game_id': Required['str'], 'revision': Required['str'], 'block_id': Required['str'], 'speaker': Required['str'], 'signature': Required['str']})
T_Domain_5f_reading_5f_seen = TypedDict('T_Domain_5f_reading_5f_seen', {'game_id': Required['str'], 'revision': Required['str'], 'block_id': Required['str'], 'origin': Required['str']})
T_SnapshotCollection = TypedDict('T_SnapshotCollection', {'name': Required['str'], 'count': Required['int'], 'digest': Required['str']})
T_RepositoryEntry = TypedDict('T_RepositoryEntry', {'id': NotRequired['str'], 'game_id': Required['str'], 'target_lang': Required['str'], 'source': Required['str'], 'translation': Required['str'], 'speaker': Required['str'], 'entry_type': Required['str'], 'character_id': Required['str'], 'version': NotRequired['str'], 'is_manual': Required['bool'], 'created_at': NotRequired['int'], 'updated_at': NotRequired['int'], 'last_seen_at': NotRequired['int'], 'seen_count': NotRequired['int'], 'fingerprint': NotRequired['str'], 'context': NotRequired['list[dict[str, Any]]'], 'context_summary': NotRequired['str'], 'display_text': NotRequired['str'], 'token_values': NotRequired['dict[str, Any]'], 'node_id': NotRequired['str'], 'location': NotRequired['Any'], 'position': NotRequired['int'], 'screen_text': NotRequired['bool'], 'choice_path': NotRequired['list[list[Any]]'], 'reused_from': NotRequired['str']})
T_CharacterContext = TypedDict('T_CharacterContext', {'character_id': Required['str'], 'display_name': NotRequired['str'], 'translated_name': NotRequired['str'], 'gender': NotRequired['str'], 'notes': NotRequired['str'], 'game_id': NotRequired['str'], 'created_at': NotRequired['int'], 'updated_at': NotRequired['int'], 'speaker': Required['str'], 'entry_type': Required['str'], 'mentioned_characters': NotRequired['list[T_MentionedCharacter]'], 'screen_text': NotRequired['bool'], 'protected_notes': NotRequired['str'], 'machine_notes': NotRequired['str'], 'promoted_from': NotRequired['str'], 'entity_type': NotRequired["Literal['person', 'place', 'organization', 'object', 'term', 'unknown']"], 'protected_entity_type': NotRequired['bool'], 'protected_gender': NotRequired['bool'], 'protected_translation': NotRequired['bool'], 'protected_spellings': NotRequired['list[str]'], 'manual_notes': NotRequired['str'], 'auto_notes': NotRequired['str'], 'aliases': NotRequired['list[T_AliasMapping]'], 'revision': NotRequired['str'], 'primary_translation': NotRequired['str']})
T_GameLaunch = TypedDict('T_GameLaunch', {'executable': Required['str'], 'arguments': Required['str'], 'working_directory': Required['str'], 'shortcut_path': Required['str']})
T_EngineDescriptor = TypedDict('T_EngineDescriptor', {'label': Required['str'], 'capabilities': Required['T_GameCapabilities'], 'detect': NotRequired['bool'], 'install': NotRequired['bool'], 'uninstall': NotRequired['bool'], 'scan': NotRequired['bool'], 'bridge_factory': NotRequired['bool'], 'attach': NotRequired['bool'], 'launch_environment': NotRequired['bool'], 'accepts_bundle': NotRequired['bool'], 'legacy_cache': NotRequired['bool'], 'character_scan': NotRequired['bool'], 'session_identity': NotRequired['bool'], 'reading_snapshot': NotRequired['bool'], 'attach_requires_restart': NotRequired['bool'], 'install_before_attach': NotRequired['bool'], 'pending_launch_is_attached': NotRequired['bool'], 'bridge_prefetch': NotRequired['bool'], 'prefetch_provider': NotRequired['bool'], 'hook_startup_timeout': NotRequired['float']})
T_ConfigurationSnapshot = TypedDict('T_ConfigurationSnapshot', {'values': Required['dict[str, Any]'], 'revision': Required['int']})
T_PluginTextEntry = TypedDict('T_PluginTextEntry', {'id': Required['str'], 'source': Required['str'], 'translation': Required['str'], 'speaker': Required['str'], 'entry_type': Required['str'], 'character_id': Required['str'], 'character': Required['dict[str, Any]'], 'context': NotRequired['list[dict[str, Any]]'], 'version': NotRequired['str'], 'typography': NotRequired['dict[str, Any]'], 'style_spans': NotRequired['list[dict[str, Any]]'], 'token_values': NotRequired['dict[str, Any]']})
T_NameUpdate = TypedDict('T_NameUpdate', {'index': Required['int'], 'history_index': NotRequired['int | None'], 'kind': Required["Literal['speaker', 'mention']"], 'source': Required['str'], 'translation': NotRequired['str | None'], 'note': NotRequired['str | None'], 'entity_type': NotRequired["Literal['person', 'place', 'organization', 'object', 'term'] | None"], 'gender': NotRequired["Literal['male', 'female', 'other'] | None"], 'note_mode': NotRequired["Literal['append', 'replace']"], 'aliases': NotRequired['list[T_AliasMapping]']})
T_NameSnapshot = TypedDict('T_NameSnapshot', {'epoch': Required['str'], 'versions': Required['dict[str, str]'], 'provider_generation': NotRequired['str']})
T_MentionedCharacter = TypedDict('T_MentionedCharacter', {'character_id': Required['str'], 'display_name': Required['str'], 'translated_name': Required['str'], 'gender': Required['str'], 'notes': Required['str'], 'game_id': NotRequired['str'], 'created_at': NotRequired['int'], 'updated_at': NotRequired['int'], 'protected_notes': NotRequired['str'], 'machine_notes': NotRequired['str'], 'entity_type': NotRequired["Literal['person', 'place', 'organization', 'object', 'term', 'unknown']"], 'protected_entity_type': NotRequired['bool'], 'protected_gender': NotRequired['bool'], 'manual_notes': NotRequired['str'], 'auto_notes': NotRequired['str'], 'protected_translation': NotRequired['bool'], 'aliases': NotRequired['list[T_AliasMapping]'], 'revision': NotRequired['str'], 'primary_translation': NotRequired['str']})
T_AutomaticNameRow_T_name_5f_translations_value_value = TypedDict('T_AutomaticNameRow_T_name_5f_translations_value_value', {'value': Required['str'], 'origin': Required["Literal['manual', 'machine']"]})
T_AutomaticNameRow = TypedDict('T_AutomaticNameRow', {'character_id': Required['str'], 'display_name': Required['str'], 'gender': Required['str'], 'notes': Required['str'], 'translated_name': Required['str'], 'auto_notes': Required['str'], 'revision': Required['str'], 'name_source': Required['str'], 'promoted_from': Required['str'], 'entity_type': Required['str'], 'entity_type_source': Required['str'], 'gender_source': Required['str'], 'name_translations': Required['dict[str, dict[str, T_AutomaticNameRow_T_name_5f_translations_value_value]]'], 'aliases': NotRequired['list[str]']})
T_AutomaticNameDefinition = TypedDict('T_AutomaticNameDefinition', {'expression': Required['str'], 'variable': Required['str'], 'character_class': Required['str'], 'source': Required['str'], 'name': Required['str | None'], 'line': Required['int'], 'dynamic': Required['bool']})
T_FontDescriptor = TypedDict('T_FontDescriptor', {'kind': Required["Literal['asset', 'source', 'system', 'default']"], 'id': Required['str'], 'exclude': Required['str'], 'exclude_name_prefixes': NotRequired['list[str]'], 'weight': NotRequired['int'], 'family': NotRequired['str'], 'style': NotRequired['str']})
T_FontSegment = TypedDict('T_FontSegment', {'start': Required['int'], 'end': Required['int'], 'candidate': Required['int'], 'identity': Required['str']})
T_FontCoverageResult = TypedDict('T_FontCoverageResult', {'available': Required['bool'], 'required': Required['int'], 'missing': Required['int'], 'examples': Required['str'], 'combined_missing': Required['int'], 'ready': Required['bool']})
T_FontRecord = TypedDict('T_FontRecord', {'id': Required['str'], 'aliases': Required['list[str]'], 'family': Required['str'], 'style': Required['str'], 'category': Required["Literal['sans', 'serif', 'hand', 'pixel', 'fantasy', 'heavy']"], 'confident': Required['bool'], 'override': Required["Literal['', 'sans', 'serif', 'hand', 'pixel', 'fantasy', 'heavy']"], 'sample': Required['str'], 'face': Required['int'], 'available': Required['bool'], 'symbol_map': NotRequired['bool'], 'sha256': NotRequired['str'], 'weight': NotRequired['int'], 'panose': NotRequired['list[int]'], 'bitmap': NotRequired['bool'], 'family_class': NotRequired['int'], 'outline_serif': NotRequired['bool']})
T_PresentationScope = TypedDict('T_PresentationScope', {'host_session': Required['str'], 'game_id': Required['str'], 'runtime': Required['str'], 'graph': Required['str']})
T_EmbeddedPresentationState = TypedDict('T_EmbeddedPresentationState', {'game_id': Required['str'], 'mode': Required["Literal['overlay', 'embedded']"], 'preferred_mode': Required["Literal['overlay', 'embedded']"], 'available': Required['bool'], 'switching': Required['bool'], 'error': Required['str'], 'overlay_fallback': NotRequired['bool']})
T_TypedInterfaceEntry_T_official_5f_translation = TypedDict('T_TypedInterfaceEntry_T_official_5f_translation', {'target_lang': Required['str'], 'text': Required['str']})
T_TypedInterfaceEntry = TypedDict('T_TypedInterfaceEntry', {'key': Required['str'], 'source': Required['str'], 'purpose': Required["Literal['button_label', 'message', 'tooltip', 'other_ui']"], 'context_key': Required['str'], 'template': NotRequired['str'], 'disambiguation': NotRequired['str'], 'official_translation': NotRequired['T_TypedInterfaceEntry_T_official_5f_translation']})
T_BoundStoryTranslations_T_display_5f_identity = TypedDict('T_BoundStoryTranslations_T_display_5f_identity', {'dialogue': Required['list[str]'], 'speaker': Required['list[str]'], 'menu_id': Required['str'], 'choices': Required['dict[str, str]']})
T_BoundStoryTranslations_T_units_item_T_binding = TypedDict('T_BoundStoryTranslations_T_units_item_T_binding', {'node_id': NotRequired['str'], 'menu_id': NotRequired['str'], 'choice_index': NotRequired['int'], 'location': NotRequired['dict[str, Any]']})
T_BoundStoryTranslations_T_units_item = TypedDict('T_BoundStoryTranslations_T_units_item', {'role': Required["Literal['dialogue', 'choice']"], 'binding': Required['T_BoundStoryTranslations_T_units_item_T_binding'], 'source': Required['str'], 'translation': Required['str'], 'render_cached': NotRequired['bool'], 'entry_id': NotRequired['str'], 'entry_version': NotRequired['str'], 'is_manual': NotRequired['bool']})
T_BoundStoryTranslations = TypedDict('T_BoundStoryTranslations', {'session_id': Required['str'], 'graph_id': Required['str'], 'state_version': Required['int'], 'display_identity': NotRequired['T_BoundStoryTranslations_T_display_5f_identity'], 'units': Required['list[T_BoundStoryTranslations_T_units_item]']})
T_PageSnapshot_0 = TypedDict('T_PageSnapshot_0', {'sequence': Required['int'], 'generation': Required['int'], 'game_id': Required['str'], 'target_lang': Required['str'], 'story': Required['T_BoundStoryTranslations'], 'speaker': Required['dict[str, Any]'], 'text': Required['str'], 'data': Required['dict[str, Any]'], 'runs': Required['list[Any]'], 'screen_text': Required['bool'], 'is_partial': Required['bool'], 'visible_translations': NotRequired['dict[str, str]']})
T_PageSnapshot: TypeAlias = 'T_PageSnapshot_0 | None'
T_library_T_games_2e_media_2e_list_params = TypedDict('T_library_T_games_2e_media_2e_list_params', {'game_id': Required['str']})
T_library_T_games_2e_media_2e_refresh_params = TypedDict('T_library_T_games_2e_media_2e_refresh_params', {'game_id': Required['str'], 'provider': NotRequired['str'], 'force': NotRequired['bool'], 'automatic': NotRequired['bool']})
T_library_T_games_2e_media_2e_refresh_result = TypedDict('T_library_T_games_2e_media_2e_refresh_result', {'running': Required['bool']})
T_library_T_games_2e_media_2e_search_params = TypedDict('T_library_T_games_2e_media_2e_search_params', {'game_id': Required['str'], 'provider': Required['str'], 'query': Required['str']})
T_library_T_games_2e_media_2e_search_result = TypedDict('T_library_T_games_2e_media_2e_search_result', {'matches': Required['list[T_MediaMatch]']})
T_library_T_games_2e_media_2e_bind_params = TypedDict('T_library_T_games_2e_media_2e_bind_params', {'game_id': Required['str'], 'provider': Required['str'], 'external_id': Required['str']})
T_library_T_games_2e_media_2e_bind_result = TypedDict('T_library_T_games_2e_media_2e_bind_result', {'bound': Required['bool']})
T_library_T_games_2e_media_2e_image_params = TypedDict('T_library_T_games_2e_media_2e_image_params', {'game_id': Required['str'], 'candidate_id': NotRequired['str'], 'thumbnail': NotRequired['bool']})
T_library_T_games_2e_media_2e_select_params = TypedDict('T_library_T_games_2e_media_2e_select_params', {'game_id': Required['str'], 'candidate_id': Required['str']})
T_library_T_games_2e_media_2e_select_result = TypedDict('T_library_T_games_2e_media_2e_select_result', {'found': Required['bool']})
T_library_T_games_2e_list_params = TypedDict('T_library_T_games_2e_list_params', {})
T_library_T_games_2e_library_params = TypedDict('T_library_T_games_2e_library_params', {})
T_library_T_games_2e_add_params = TypedDict('T_library_T_games_2e_add_params', {'paths': Required['list[str]']})
T_library_T_games_2e_scan_5f_start_params = TypedDict('T_library_T_games_2e_scan_5f_start_params', {'paths': Required['list[str]']})
T_library_T_games_2e_scan_5f_status_params = TypedDict('T_library_T_games_2e_scan_5f_status_params', {'scan_id': Required['str']})
T_library_T_games_2e_scan_5f_cancel_params = TypedDict('T_library_T_games_2e_scan_5f_cancel_params', {'scan_id': Required['str']})
T_library_T_games_2e_rename_params = TypedDict('T_library_T_games_2e_rename_params', {'game_id': Required['str'], 'title': Required['str']})
T_library_T_games_2e_rename_result = TypedDict('T_library_T_games_2e_rename_result', {'game_id': Required['str'], 'title': Required['str']})
T_library_T_games_2e_activate_params = TypedDict('T_library_T_games_2e_activate_params', {'game_id': Required['str']})
T_library_T_games_2e_launch_params = TypedDict('T_library_T_games_2e_launch_params', {'game_id': Required['str']})
T_library_T_games_2e_launch_result = TypedDict('T_library_T_games_2e_launch_result', {'running': Required['bool']})
T_library_T_games_2e_cover_params = TypedDict('T_library_T_games_2e_cover_params', {'game_id': Required['str'], 'width': NotRequired['int'], 'height': NotRequired['int']})
T_library_T_games_2e_cover_result = TypedDict('T_library_T_games_2e_cover_result', {'data_url': Required['str']})
T_library_T_games_2e_set_5f_cover_params = TypedDict('T_library_T_games_2e_set_5f_cover_params', {'game_id': Required['str'], 'path': NotRequired['str']})
T_library_T_games_2e_set_5f_cover_result = TypedDict('T_library_T_games_2e_set_5f_cover_result', {'found': Required['bool']})
T_library_T_games_2e_directory_params = TypedDict('T_library_T_games_2e_directory_params', {'game_id': Required['str']})
T_library_T_games_2e_delete_params = TypedDict('T_library_T_games_2e_delete_params', {'game_id': Required['str'], 'delete_translations': NotRequired['bool'], 'delete_manual': NotRequired['bool'], 'delete_characters': NotRequired['bool'], 'uninstall_hook': NotRequired['bool'], 'remove_from_library': NotRequired['bool'], 'cleanup_id': NotRequired['str']})
T_library_T_games_2e_delete_5f_all_params = TypedDict('T_library_T_games_2e_delete_5f_all_params', {'delete_translations': NotRequired['bool'], 'delete_manual': NotRequired['bool'], 'delete_characters': NotRequired['bool'], 'uninstall_hook': NotRequired['bool'], 'remove_from_library': NotRequired['bool'], 'cleanup_id': NotRequired['str']})
T_library_T_games_2e_works_params = TypedDict('T_library_T_games_2e_works_params', {})
T_library_T_games_2e_details_params = TypedDict('T_library_T_games_2e_details_params', {'work_id': Required['str'], 'game_id': Required['str'], 'refresh_content': NotRequired['bool']})
T_library_T_games_2e_details_2e_update_params = TypedDict('T_library_T_games_2e_details_2e_update_params', {'work_id': Required['str'], 'fields': Required['dict[str, Any]']})
T_library_T_games_2e_details_2e_update_result = TypedDict('T_library_T_games_2e_details_2e_update_result', {'updated': Required['bool']})
T_library_T_games_2e_versions_2e_link_params = TypedDict('T_library_T_games_2e_versions_2e_link_params', {'work_id': Required['str'], 'game_ids': Required['list[str]']})
T_library_T_games_2e_versions_2e_link_result = TypedDict('T_library_T_games_2e_versions_2e_link_result', {'work_id': Required['str']})
T_library_T_games_2e_versions_2e_unlink_params = TypedDict('T_library_T_games_2e_versions_2e_unlink_params', {'game_id': Required['str']})
T_library_T_games_2e_versions_2e_unlink_result = TypedDict('T_library_T_games_2e_versions_2e_unlink_result', {'work_id': Required['str']})
T_library_T_games_2e_versions_2e_update_params = TypedDict('T_library_T_games_2e_versions_2e_update_params', {'game_id': Required['str'], 'label': Required['str']})
T_library_T_games_2e_versions_2e_update_result = TypedDict('T_library_T_games_2e_versions_2e_update_result', {'updated': Required['bool']})
T_library_T_games_2e_playtime_params = TypedDict('T_library_T_games_2e_playtime_params', {'work_id': Required['str'], 'game_id': Required['str'], 'offset': Required['int'], 'limit': Required['int']})
T_library_T_games_2e_works_2e_media_params = TypedDict('T_library_T_games_2e_works_2e_media_params', {'work_id': Required['str'], 'game_id': Required['str']})
T_library_T_games_2e_works_2e_delete_params = TypedDict('T_library_T_games_2e_works_2e_delete_params', {'work_id': Required['str'], 'delete_translations': Required['bool'], 'delete_manual': Required['bool'], 'delete_characters': NotRequired['bool'], 'uninstall_hook': Required['bool'], 'remove_from_library': Required['bool'], 'cleanup_id': NotRequired['str']})
T_library_T_games_2e_works_2e_delete_result = TypedDict('T_library_T_games_2e_works_2e_delete_result', {'deleted': Required['bool']})
T_library_T_games_2e_media_2e_delete_params = TypedDict('T_library_T_games_2e_media_2e_delete_params', {'game_id': Required['str'], 'candidate_id': Required['str']})
T_library_T_games_2e_media_2e_delete_result = TypedDict('T_library_T_games_2e_media_2e_delete_result', {'removed': Required['bool']})
T_library_T_games_2e_media_2e_providers_params = TypedDict('T_library_T_games_2e_media_2e_providers_params', {})
T_library_T_games_2e_media_2e_providers_result_item = TypedDict('T_library_T_games_2e_media_2e_providers_result_item', {'id': Required['str'], 'name': Required['str']})
T_library_T_games_2e_statistics_params = TypedDict('T_library_T_games_2e_statistics_params', {'work_id': Required['str'], 'game_id': Required['str']})
T_library_T_games_2e_statistics_result = TypedDict('T_library_T_games_2e_statistics_result', {'playtime': Required['T_Playtime'], 'reading': Required['T_ReadingProgress']})
T_library_T_games_2e_media_2e_reorder_params = TypedDict('T_library_T_games_2e_media_2e_reorder_params', {'game_ids': Required['list[str]']})
T_library_T_games_2e_cleanup_5f_status_params = TypedDict('T_library_T_games_2e_cleanup_5f_status_params', {'cleanup_id': Required['str']})
T_application_T_state_2e_get_params = TypedDict('T_application_T_state_2e_get_params', {})
T_application_T_updates_2e_check_params = TypedDict('T_application_T_updates_2e_check_params', {})
T_application_T_instance_2e_prepare_params = TypedDict('T_application_T_instance_2e_prepare_params', {'view': NotRequired['dict[str, Any]']})
T_application_T_instance_2e_prepare_result = TypedDict('T_application_T_instance_2e_prepare_result', {'closed': Required['bool']})
T_application_T_session_2e_restore_params = TypedDict('T_application_T_session_2e_restore_params', {})
T_application_T_diagnostics_2e_snapshot_params = TypedDict('T_application_T_diagnostics_2e_snapshot_params', {})
T_settings_T_settings_2e_get_params = TypedDict('T_settings_T_settings_2e_get_params', {})
T_settings_T_settings_2e_patch_params = TypedDict('T_settings_T_settings_2e_patch_params', {'fields': Required['dict[str, Any]'], 'expected_revision': NotRequired['int | None']})
T_settings_T_locale_2e_get_params = TypedDict('T_settings_T_locale_2e_get_params', {})
T_settings_T_locale_2e_get_result = TypedDict('T_settings_T_locale_2e_get_result', {'locale': Required['str'], 'messages': Required['dict[str, str]']})
T_texts_T_texts_2e_query_params = TypedDict('T_texts_T_texts_2e_query_params', {'game_id': Required['str'], 'target_lang': Required['str'], 'offset': NotRequired['int'], 'limit': NotRequired['int'], 'search': NotRequired['str'], 'status': NotRequired["Literal['all', 'missing', 'manual']"], 'entry_type': NotRequired["Literal['interface', 'story']"], 'association': NotRequired["Literal['all', 'linked', 'unlinked']"]})
T_texts_T_texts_2e_save_params = TypedDict('T_texts_T_texts_2e_save_params', {'game_id': Required['str'], 'target_lang': Required['str'], 'source': Required['str'], 'translation': Required['str'], 'expected_version': Required['str'], 'id': NotRequired['str'], 'expected_name_revision': NotRequired['str']})
T_texts_T_texts_2e_interface_5f_name_params = TypedDict('T_texts_T_texts_2e_interface_5f_name_params', {'game_id': Required['str'], 'target_lang': Required['str'], 'id': Required['str'], 'expected_version': Required['str'], 'character_id': Required['str'], 'expected_name_revision': NotRequired['str'], 'prefer': NotRequired["Literal['interface', 'name']"]})
T_texts_T_texts_2e_move_5f_to_5f_names_params = TypedDict('T_texts_T_texts_2e_move_5f_to_5f_names_params', {'game_id': Required['str'], 'target_lang': Required['str'], 'id': Required['str'], 'expected_version': Required['str']})
T_texts_T_texts_2e_move_5f_to_5f_names_result = TypedDict('T_texts_T_texts_2e_move_5f_to_5f_names_result', {'character_id': Required['str']})
T_texts_T_texts_2e_scope_params = TypedDict('T_texts_T_texts_2e_scope_params', {'game_id': Required['str']})
T_texts_T_texts_2e_clear_params = TypedDict('T_texts_T_texts_2e_clear_params', {'include_manual': NotRequired['bool'], 'include_names': NotRequired['bool']})
T_texts_T_characters_2e_list_params = TypedDict('T_texts_T_characters_2e_list_params', {'game_id': Required['str']})
T_texts_T_characters_2e_update_params = TypedDict('T_texts_T_characters_2e_update_params', {'game_id': Required['str'], 'character_id': Required['str'], 'gender': NotRequired['str'], 'notes': NotRequired['str | None'], 'translated_name': NotRequired['str | None'], 'display_name': NotRequired['str'], 'new_character_id': NotRequired['str'], 'entity_type': NotRequired["Literal['person', 'place', 'organization', 'object', 'term', 'unknown'] | None"], 'manual_notes': NotRequired['str'], 'auto_notes': NotRequired['str'], 'aliases': NotRequired['list[T_AliasMapping]'], 'aliases_manual': NotRequired['bool'], 'removed_aliases': NotRequired['list[str]'], 'expected_revision': NotRequired['str']})
T_texts_T_characters_2e_add_params = TypedDict('T_texts_T_characters_2e_add_params', {'game_id': Required['str'], 'character_id': Required['str'], 'display_name': Required['str'], 'gender': Required['str'], 'notes': Required['str | None'], 'translated_name': NotRequired['str | None'], 'entity_type': NotRequired["Literal['person', 'place', 'organization', 'object', 'term', 'unknown']"]})
T_texts_T_texts_2e_retranslate_params = TypedDict('T_texts_T_texts_2e_retranslate_params', {'game_id': Required['str'], 'target_lang': Required['str'], 'source': Required['str'], 'expected_version': Required['str'], 'request_id': NotRequired['str'], 'id': NotRequired['str'], 'expected_name_revision': NotRequired['str']})
T_texts_T_characters_2e_delete_params = TypedDict('T_texts_T_characters_2e_delete_params', {'game_id': Required['str'], 'character_id': Required['str']})
T_texts_T_texts_2e_delete_params = TypedDict('T_texts_T_texts_2e_delete_params', {'game_id': Required['str'], 'target_lang': Required['str'], 'id': Required['str'], 'expected_version': Required['str']})
T_translation_T_translation_2e_providers_params = TypedDict('T_translation_T_translation_2e_providers_params', {})
T_translation_T_translation_2e_retranslate_params = TypedDict('T_translation_T_translation_2e_retranslate_params', {})
T_translation_T_translation_2e_models_params = TypedDict('T_translation_T_translation_2e_models_params', {'provider_id': Required['str'], 'fields': NotRequired['dict[str, Any]']})
T_translation_T_translation_2e_test_params = TypedDict('T_translation_T_translation_2e_test_params', {'provider_id': Required['str']})
T_translation_T_translation_2e_test_result = TypedDict('T_translation_T_translation_2e_test_result', {'translation': Required['str'], 'milliseconds': Required['int']})
T_translation_T_translation_2e_configure_params = TypedDict('T_translation_T_translation_2e_configure_params', {'provider_id': Required['str'], 'fields': Required['dict[str, Any]']})
T_translation_T_translation_2e_trial_params = TypedDict('T_translation_T_translation_2e_trial_params', {})
T_translation_T_translation_2e_plus_5f_trial_params = TypedDict('T_translation_T_translation_2e_plus_5f_trial_params', {})
T_translation_T_translation_2e_plus_5f_trial_result = TypedDict('T_translation_T_translation_2e_plus_5f_trial_result', {'status': Required["Literal['success', 'unavailable', 'used', 'paid', 'failed']"]})
T_translation_T_translation_2e_expiry_params = TypedDict('T_translation_T_translation_2e_expiry_params', {})
T_translation_T_translation_2e_expiry_result = TypedDict('T_translation_T_translation_2e_expiry_result', {'expiry': Required['str | None']})
T_translation_T_translation_2e_key_5f_info_params = TypedDict('T_translation_T_translation_2e_key_5f_info_params', {})
T_translation_T_translation_2e_daily_5f_quota_2e_status_params = TypedDict('T_translation_T_translation_2e_daily_5f_quota_2e_status_params', {})
T_translation_T_translation_2e_daily_5f_quota_2e_retry_params = TypedDict('T_translation_T_translation_2e_daily_5f_quota_2e_retry_params', {})
T_tasks_T_tasks_2e_start_params = TypedDict('T_tasks_T_tasks_2e_start_params', {'kind': Required["Literal['scan', 'translate_cached', 'full_translate', 'retry_failed', 'plugin']"], 'options': NotRequired['dict[str, Any]']})
T_tasks_T_tasks_2e_get_params = TypedDict('T_tasks_T_tasks_2e_get_params', {})
T_tasks_T_tasks_2e_cancel_params = TypedDict('T_tasks_T_tasks_2e_cancel_params', {})
T_tasks_T_tasks_2e_failures_params = TypedDict('T_tasks_T_tasks_2e_failures_params', {})
T_tasks_T_tasks_2e_failures_result = TypedDict('T_tasks_T_tasks_2e_failures_result', {'scope': Required['T_Scope'], 'count': Required['int']})
T_tasks_T_plugin_5f_call_params = TypedDict('T_tasks_T_plugin_5f_call_params', {'method': Required["Literal['tasks.get', 'tasks.cancel', 'tasks.results']"], 'params': Required['dict[str, Any]'], 'plugin_id': Required['str'], 'panel_id': Required['str']})
T_plugins_T_plugins_2e_web_5f_call_params = TypedDict('T_plugins_T_plugins_2e_web_5f_call_params', {'plugin_id': Required['str'], 'panel_id': Required['str'], 'method': Required['str'], 'params': Required['dict[str, Any]'], 'instance': NotRequired['str'], 'context': NotRequired['T_PluginCommandContext'], 'generation': NotRequired['int']})
T_plugins_T_plugins_2e_examples_params = TypedDict('T_plugins_T_plugins_2e_examples_params', {})
T_plugins_T_plugins_2e_install_5f_example_params = TypedDict('T_plugins_T_plugins_2e_install_5f_example_params', {'plugin_id': Required['str']})
T_plugins_T_plugins_2e_page_5f_open_params = TypedDict('T_plugins_T_plugins_2e_page_5f_open_params', {'plugin_id': Required['str'], 'page_id': Required['str'], 'context': NotRequired['T_PluginCommandContext']})
T_plugins_T_plugins_2e_page_5f_open_result = TypedDict('T_plugins_T_plugins_2e_page_5f_open_result', {'instance': Required['str'], 'path': Required['str'], 'entry': Required['str']})
T_plugins_T_plugins_2e_page_5f_close_params = TypedDict('T_plugins_T_plugins_2e_page_5f_close_params', {'instance': Required['str']})
T_overlay_T_overlay_2e_toggle_params = TypedDict('T_overlay_T_overlay_2e_toggle_params', {})
T_overlay_T_overlay_2e_toggle_result = TypedDict('T_overlay_T_overlay_2e_toggle_result', {'available': Required['bool'], 'visible': Required['bool']})
T_overlay_T_overlay_2e_reset_params = TypedDict('T_overlay_T_overlay_2e_reset_params', {'settings': NotRequired['bool']})
T_overlay_T_overlay_2e_shortcut_params = TypedDict('T_overlay_T_overlay_2e_shortcut_params', {'action': NotRequired["Literal['toggle_overlay', 'toggle_overlay_passthrough']"]})
T_overlay_T_overlay_2e_interaction_params = TypedDict('T_overlay_T_overlay_2e_interaction_params', {'passthrough': Required['bool']})
T_overlay_T_shortcuts_2e_invoke_params = TypedDict('T_overlay_T_shortcuts_2e_invoke_params', {'action': Required['str']})
T_overlay_T_snapshot_params = TypedDict('T_overlay_T_snapshot_params', {})
T_overlay_T_snapshot_result = TypedDict('T_overlay_T_snapshot_result', {'available': Required['bool'], 'visible': Required['bool'], 'passthrough': Required['bool']})
T_overlay_T_ensure_params = TypedDict('T_overlay_T_ensure_params', {})
T_overlay_T_show_params = TypedDict('T_overlay_T_show_params', {})
T_overlay_T_sync_5f_game_params = TypedDict('T_overlay_T_sync_5f_game_params', {})
T_overlay_T_flush_params = TypedDict('T_overlay_T_flush_params', {})
T_overlay_T_notify_params = TypedDict('T_overlay_T_notify_params', {'method': Required['str'], 'params': Required['dict[str, Any]']})
T_overlay_T_command_params = TypedDict('T_overlay_T_command_params', {'method': Required['str'], 'params': Required['dict[str, Any]']})
T_workbench_T_changes_2e_preview_params = TypedDict('T_workbench_T_changes_2e_preview_params', {'results': Required['list[dict[str, Any]]']})
T_workbench_T_changes_2e_commit_params = TypedDict('T_workbench_T_changes_2e_commit_params', {'preview_id': Required['str'], 'ids': Required['list[str]'], 'mode': NotRequired["Literal['fill_missing', 'replace_machine']"]})
T_workbench_T_changes_2e_commit_result = TypedDict('T_workbench_T_changes_2e_commit_result', {'written': Required['int']})
T_workbench_T_scope_params = TypedDict('T_workbench_T_scope_params', {})
T_workbench_T_invalidate_params = TypedDict('T_workbench_T_invalidate_params', {})
T_workbench_T_refresh_params = TypedDict('T_workbench_T_refresh_params', {})
T_workbench_T_cancel_5f_requests_params = TypedDict('T_workbench_T_cancel_5f_requests_params', {})
T_workbench_T_preview_params = TypedDict('T_workbench_T_preview_params', {'params': Required['dict[str, Any]'], 'owner': Required['list[str] | None']})
T_workbench_T_commit_params = TypedDict('T_workbench_T_commit_params', {'params': Required['dict[str, Any]'], 'owner': Required['list[str] | None']})
T_workbench_T_commit_result = TypedDict('T_workbench_T_commit_result', {'written': Required['int']})
T_workbench_T_failures_2e_clear_params = TypedDict('T_workbench_T_failures_2e_clear_params', {'scope': NotRequired['dict[str, Any]'], 'game_ids': NotRequired['list[str]']})
T_workbench_T_command_2e_texts_2e_open_params = TypedDict('T_workbench_T_command_2e_texts_2e_open_params', {'context': Required['str'], 'scope': Required["Literal['current', 'cached', 'full']"]})
T_workbench_T_command_2e_texts_2e_open_result = TypedDict('T_workbench_T_command_2e_texts_2e_open_result', {'id': Required['str'], 'count': Required['int']})
T_workbench_T_command_2e_texts_2e_read_params = TypedDict('T_workbench_T_command_2e_texts_2e_read_params', {'context': Required['str'], 'snapshot': Required['str'], 'offset': Required['int'], 'limit': Required['int']})
T_workbench_T_command_2e_texts_2e_close_params = TypedDict('T_workbench_T_command_2e_texts_2e_close_params', {'context': Required['str'], 'snapshot': Required['str']})
T_workbench_T_command_2e_translations_2e_apply_params_T_results_item = TypedDict('T_workbench_T_command_2e_translations_2e_apply_params_T_results_item', {'id': Required['str'], 'source': NotRequired['str'], 'translation': Required['str']})
T_workbench_T_command_2e_translations_2e_apply_params = TypedDict('T_workbench_T_command_2e_translations_2e_apply_params', {'context': Required['str'], 'results': Required['list[T_workbench_T_command_2e_translations_2e_apply_params_T_results_item]'], 'mode': Required["Literal['fill_missing', 'replace_machine']"]})
T_workbench_T_command_2e_translations_2e_apply_result = TypedDict('T_workbench_T_command_2e_translations_2e_apply_result', {'written': Required['int'], 'skipped': Required['int'], 'rejected': Required['int']})
T_ocr_T_ocr_2e_status_params = TypedDict('T_ocr_T_ocr_2e_status_params', {})
T_ocr_T_ocr_2e_start_params = TypedDict('T_ocr_T_ocr_2e_start_params', {'automatic': NotRequired['bool']})
T_ocr_T_ocr_2e_control_params = TypedDict('T_ocr_T_ocr_2e_control_params', {'action': Required["Literal['stop', 'pause', 'resume', 'reselect', 'retranslate', 'capture_current', 'refresh', 'toggle_pause', 'start_auto', 'adjust_region', 'cancel_selection']"]})
T_ocr_T_ocr_2e_models_params = TypedDict('T_ocr_T_ocr_2e_models_params', {'cancel': NotRequired['bool'], 'verify': NotRequired['bool']})
T_ocr_T_ocr_2e_preview_2e_input_params = TypedDict('T_ocr_T_ocr_2e_preview_2e_input_params', {'source': Required["Literal['capture', 'file']"]})
T_ocr_T_ocr_2e_preview_2e_status_params = TypedDict('T_ocr_T_ocr_2e_preview_2e_status_params', {'include_images': NotRequired['bool']})
T_ocr_T_ocr_2e_preview_2e_process_params = TypedDict('T_ocr_T_ocr_2e_preview_2e_process_params', {})
T_ocr_T_ocr_2e_preview_2e_recognize_params = TypedDict('T_ocr_T_ocr_2e_preview_2e_recognize_params', {})
T_ocr_T_ocr_2e_preview_2e_translate_params = TypedDict('T_ocr_T_ocr_2e_preview_2e_translate_params', {})
T_ocr_T_ocr_2e_preview_2e_cancel_params = TypedDict('T_ocr_T_ocr_2e_preview_2e_cancel_params', {})
T_ocr_T_ocr_2e_preview_2e_clear_params = TypedDict('T_ocr_T_ocr_2e_preview_2e_clear_params', {})
T_ocr_T_ocr_2e_vision_5f_models_params = TypedDict('T_ocr_T_ocr_2e_vision_5f_models_params', {})
T_ocr_T_update_5f_entry_params = TypedDict('T_ocr_T_update_5f_entry_params', {'entry': Required['Any']})
T_ocr_T_ocr_2e_result_params = TypedDict('T_ocr_T_ocr_2e_result_params', {'include_image': NotRequired['bool']})
T_storage_2e_database_T_open_params = TypedDict('T_storage_2e_database_T_open_params', {})
T_storage_2e_database_T_open_result = TypedDict('T_storage_2e_database_T_open_result', {'connection': Required['str']})
T_storage_2e_database_T_execute_params = TypedDict('T_storage_2e_database_T_execute_params', {'connection': Required['str'], 'statement': Required['str'], 'parameters': Required['list[Any]'], 'many': Required['bool']})
T_storage_2e_database_T_execute_result = TypedDict('T_storage_2e_database_T_execute_result', {'cursor': Required['str'], 'rowcount': Required['int'], 'lastrowid': Required['int | None'], 'columns': Required['list[str]']})
T_storage_2e_database_T_fetch_params = TypedDict('T_storage_2e_database_T_fetch_params', {'connection': Required['str'], 'cursor': Required['str'], 'limit': Required['int']})
T_storage_2e_database_T_fetch_result = TypedDict('T_storage_2e_database_T_fetch_result', {'rows': Required['list[list[str | int | float | None | bool]]'], 'done': Required['bool']})
T_storage_2e_database_T_backup_params = TypedDict('T_storage_2e_database_T_backup_params', {'connection': Required['str'], 'suffix': Required['str']})
T_storage_2e_database_T_commit_params = TypedDict('T_storage_2e_database_T_commit_params', {'connection': Required['str']})
T_storage_2e_database_T_rollback_params = TypedDict('T_storage_2e_database_T_rollback_params', {'connection': Required['str']})
T_storage_2e_database_T_close_params = TypedDict('T_storage_2e_database_T_close_params', {'connection': Required['str']})
T_storage_2e_database_T_snapshot_2e_open_params = TypedDict('T_storage_2e_database_T_snapshot_2e_open_params', {})
T_storage_2e_database_T_snapshot_2e_open_result = TypedDict('T_storage_2e_database_T_snapshot_2e_open_result', {'snapshot': Required['str'], 'tables': Required['list[dict[str, Any]]'], 'schema': Required['list[str]']})
T_storage_2e_database_T_snapshot_2e_read_params = TypedDict('T_storage_2e_database_T_snapshot_2e_read_params', {'snapshot': Required['str'], 'table': Required['str'], 'offset': Required['int'], 'limit': Required['int']})
T_storage_2e_database_T_snapshot_2e_close_params = TypedDict('T_storage_2e_database_T_snapshot_2e_close_params', {'snapshot': Required['str']})
T_storage_2e_database_T_import_2e_begin_params = TypedDict('T_storage_2e_database_T_import_2e_begin_params', {'tables': Required['list[dict[str, Any]]'], 'schema': Required['list[str]']})
T_storage_2e_database_T_import_2e_begin_result = TypedDict('T_storage_2e_database_T_import_2e_begin_result', {'transfer': Required['str']})
T_storage_2e_database_T_import_2e_write_params = TypedDict('T_storage_2e_database_T_import_2e_write_params', {'transfer': Required['str'], 'table': Required['str'], 'rows': Required['list[list[Any]]']})
T_storage_2e_database_T_import_2e_commit_params = TypedDict('T_storage_2e_database_T_import_2e_commit_params', {'transfer': Required['str']})
T_storage_2e_database_T_import_2e_commit_result = TypedDict('T_storage_2e_database_T_import_2e_commit_result', {'verified': Required['bool']})
T_storage_2e_database_T_import_2e_abort_params = TypedDict('T_storage_2e_database_T_import_2e_abort_params', {'transfer': Required['str']})
T_storage_2e_database_T_cursor_2e_close_params = TypedDict('T_storage_2e_database_T_cursor_2e_close_params', {'connection': Required['str'], 'cursor': Required['str']})
T_kernel_2e_resources_T_create_params = TypedDict('T_kernel_2e_resources_T_create_params', {'service': Required['str'], 'data': Required['str']})
T_kernel_2e_resources_T_create_result = TypedDict('T_kernel_2e_resources_T_create_result', {'handle': Required['str']})
T_kernel_2e_resources_T_read_params = TypedDict('T_kernel_2e_resources_T_read_params', {'handle': Required['str']})
T_kernel_2e_resources_T_read_result = TypedDict('T_kernel_2e_resources_T_read_result', {'data': Required['str']})
T_kernel_2e_resources_T_release_params = TypedDict('T_kernel_2e_resources_T_release_params', {'handle': Required['str']})
T_ocr_2e_recognition_T_recognize_params = TypedDict('T_ocr_2e_recognition_T_recognize_params', {'image': Required['str'], 'settings': Required['dict[str, Any]']})
T_ocr_2e_recognition_T_recognize_result_T_raw_item = TypedDict('T_ocr_2e_recognition_T_recognize_result_T_raw_item', {'id': Required['str'], 'source': Required['str'], 'polygon': Required['list[list[float]]'], 'order': Required['int'], 'confidence': NotRequired['float'], 'translation': NotRequired['str']})
T_ocr_2e_recognition_T_recognize_result_T_blocks_item = TypedDict('T_ocr_2e_recognition_T_recognize_result_T_blocks_item', {'id': Required['str'], 'source': Required['str'], 'polygon': Required['list[list[float]]'], 'order': Required['int'], 'confidence': NotRequired['float'], 'translation': NotRequired['str']})
T_ocr_2e_recognition_T_recognize_result = TypedDict('T_ocr_2e_recognition_T_recognize_result', {'raw': Required['list[T_ocr_2e_recognition_T_recognize_result_T_raw_item]'], 'blocks': Required['list[T_ocr_2e_recognition_T_recognize_result_T_blocks_item]']})
T_ocr_2e_recognition_T_models_params = TypedDict('T_ocr_2e_recognition_T_models_params', {'settings': Required['dict[str, Any]']})
T_store_2e_texts_T_texts_2e_get_params = TypedDict('T_store_2e_texts_T_texts_2e_get_params', {'repository': Required['str'], 'text': Required['str']})
T_store_2e_texts_T_texts_2e_get_5f_entry_params = TypedDict('T_store_2e_texts_T_texts_2e_get_5f_entry_params', {'repository': Required['str'], 'text': Required['str']})
T_store_2e_texts_T_texts_2e_entry_5f_version_params = TypedDict('T_store_2e_texts_T_texts_2e_entry_5f_version_params', {'repository': Required['str'], 'text': Required['str']})
T_store_2e_texts_T_texts_2e_has_5f_translation_5f_or_5f_manual_params = TypedDict('T_store_2e_texts_T_texts_2e_has_5f_translation_5f_or_5f_manual_params', {'repository': Required['str'], 'text': Required['str']})
T_store_2e_texts_T_texts_2e_is_5f_empty_params = TypedDict('T_store_2e_texts_T_texts_2e_is_5f_empty_params', {'repository': Required['str']})
T_store_2e_texts_T_texts_2e_has_5f_manual_5f_translation_params = TypedDict('T_store_2e_texts_T_texts_2e_has_5f_manual_5f_translation_params', {'repository': Required['str'], 'text': Required['str']})
T_store_2e_texts_T_texts_2e_mark_5f_seen_params = TypedDict('T_store_2e_texts_T_texts_2e_mark_5f_seen_params', {'repository': Required['str'], 'text': Required['str'], 'entry_type': NotRequired['str'], 'speaker': NotRequired['str'], 'character_id': NotRequired['str'], 'id': NotRequired['str'], 'fingerprint': NotRequired['str'], 'context': NotRequired['list[dict[str, Any]]'], 'metadata': NotRequired['dict[str, Any]']})
T_store_2e_texts_T_texts_2e_save_5f_manual_5f_translation_params = TypedDict('T_store_2e_texts_T_texts_2e_save_5f_manual_5f_translation_params', {'repository': Required['str'], 'text': Required['str'], 'translation': Required['str'], 'entry_type': NotRequired['str'], 'speaker': NotRequired['str'], 'character_id': NotRequired['str']})
T_store_2e_texts_T_texts_2e_scope_5f_token_params = TypedDict('T_store_2e_texts_T_texts_2e_scope_5f_token_params', {'repository': Required['str']})
T_store_2e_texts_T_texts_2e_list_5f_recent_5f_entries_params = TypedDict('T_store_2e_texts_T_texts_2e_list_5f_recent_5f_entries_params', {'repository': Required['str'], 'limit': NotRequired['int']})
T_store_2e_texts_T_texts_2e_clear_params = TypedDict('T_store_2e_texts_T_texts_2e_clear_params', {'repository': Required['str'], 'include_manual': NotRequired['bool'], 'include_names': NotRequired['bool']})
T_store_2e_texts_T_texts_2e_set_5f_game_params = TypedDict('T_store_2e_texts_T_texts_2e_set_5f_game_params', {'repository': Required['str'], 'game_exe': Required['str'], 'game_id': NotRequired['str | None'], 'migrate_legacy': NotRequired['bool'], 'game_title': NotRequired['str'], 'game_target': NotRequired['dict[str, Any] | None'], 'launch_path': NotRequired['str'], 'preload': NotRequired['bool']})
T_store_2e_texts_T_texts_2e_set_5f_target_5f_language_params = TypedDict('T_store_2e_texts_T_texts_2e_set_5f_target_5f_language_params', {'repository': Required['str'], 'target_lang': Required['str']})
T_store_2e_texts_T_texts_2e_translation_5f_context_params = TypedDict('T_store_2e_texts_T_texts_2e_translation_5f_context_params', {'repository': Required['str'], 'game_id': Required['str'], 'items': Required['list[Any]']})
T_store_2e_texts_T_texts_2e_game_5f_revision_params = TypedDict('T_store_2e_texts_T_texts_2e_game_5f_revision_params', {'repository': Required['str'], 'game_id': Required['str']})
T_store_2e_texts_T_texts_2e_import_5f_character_5f_profiles_params = TypedDict('T_store_2e_texts_T_texts_2e_import_5f_character_5f_profiles_params', {'repository': Required['str'], 'game_id': Required['str'], 'profiles': Required['list[Any]'], 'revision': Required['int']})
T_store_2e_texts_T_texts_2e_delete_5f_game_params = TypedDict('T_store_2e_texts_T_texts_2e_delete_5f_game_params', {'repository': Required['str'], 'game_id': Required['str'], 'delete_translations': NotRequired['bool'], 'delete_manual': NotRequired['bool'], 'delete_characters': NotRequired['bool'], 'remove_from_library': NotRequired['bool']})
T_store_2e_texts_T_texts_2e_delete_5f_games_params = TypedDict('T_store_2e_texts_T_texts_2e_delete_5f_games_params', {'repository': Required['str'], 'game_ids': Required['list[Any]'], 'delete_translations': NotRequired['bool'], 'delete_manual': NotRequired['bool'], 'delete_characters': NotRequired['bool'], 'remove_from_library': NotRequired['bool']})
T_store_2e_texts_T_texts_2e_forget_5f_game_params = TypedDict('T_store_2e_texts_T_texts_2e_forget_5f_game_params', {'repository': Required['str'], 'game_id': Required['str']})
T_store_2e_texts_T_texts_2e_snapshot_5f_entries_params = TypedDict('T_store_2e_texts_T_texts_2e_snapshot_5f_entries_params', {'repository': Required['str'], 'game_id': Required['str'], 'target_lang': Required['str']})
T_store_2e_texts_T_texts_2e_observe_5f_sources_params = TypedDict('T_store_2e_texts_T_texts_2e_observe_5f_sources_params', {'repository': Required['str'], 'items': Required['list[Any]'], 'scope': Required['list[Any]'], 'preserve_metadata': NotRequired['bool']})
T_store_2e_texts_T_texts_2e_commit_5f_machine_params = TypedDict('T_store_2e_texts_T_texts_2e_commit_5f_machine_params', {'repository': Required['str'], 'items': Required['list[Any]'], 'scope': Required['list[Any]'], 'replace_machine': NotRequired['bool'], 'replace_manual': NotRequired['bool'], 'expected_versions': NotRequired['dict[str, Any] | None'], 'strict_versions': NotRequired['bool'], 'create_missing': NotRequired['bool'], 'notify_accepted': NotRequired['bool'], 'preserve_metadata': NotRequired['bool']})
T_store_2e_texts_T_texts_2e_query_params = TypedDict('T_store_2e_texts_T_texts_2e_query_params', {'repository': Required['str'], 'game_id': Required['str'], 'target_lang': Required['str'], 'offset': NotRequired['int'], 'limit': NotRequired['int'], 'search': NotRequired['str'], 'status': NotRequired['str'], 'entry_type': NotRequired["Literal['interface', 'story']"], 'association': NotRequired["Literal['all', 'linked', 'unlinked']"]})
T_store_2e_texts_T_texts_2e_lookup_params = TypedDict('T_store_2e_texts_T_texts_2e_lookup_params', {'repository': Required['str'], 'game_id': Required['str'], 'target_lang': Required['str'], 'source': NotRequired['str'], 'id': NotRequired['str'], 'for_edit': NotRequired['bool']})
T_store_2e_texts_T_texts_2e_save_5f_edit_params = TypedDict('T_store_2e_texts_T_texts_2e_save_5f_edit_params', {'repository': Required['str'], 'game_id': Required['str'], 'target_lang': Required['str'], 'source': Required['str'], 'translation': Required['str'], 'expected_version': Required['str'], 'id': NotRequired['str'], 'expected_name_revision': NotRequired['str'], 'machine': NotRequired['bool']})
T_store_2e_texts_T_texts_2e_set_5f_interface_5f_name_params = TypedDict('T_store_2e_texts_T_texts_2e_set_5f_interface_5f_name_params', {'repository': Required['str'], 'game_id': Required['str'], 'target_lang': Required['str'], 'id': Required['str'], 'expected_version': Required['str'], 'character_id': Required['str'], 'expected_name_revision': NotRequired['str'], 'prefer': NotRequired["Literal['interface', 'name']"]})
T_store_2e_texts_T_texts_2e_move_5f_to_5f_names_params = TypedDict('T_store_2e_texts_T_texts_2e_move_5f_to_5f_names_params', {'repository': Required['str'], 'game_id': Required['str'], 'target_lang': Required['str'], 'id': Required['str'], 'expected_version': Required['str']})
T_store_2e_texts_T_texts_2e_register_5f_interfaces_params = TypedDict('T_store_2e_texts_T_texts_2e_register_5f_interfaces_params', {'repository': Required['str'], 'items': Required['list[dict[str, Any]]'], 'scope': Required['list[Any]'], 'collect_names': Required['bool']})
T_store_2e_texts_T_texts_2e_register_5f_interfaces_result = TypedDict('T_store_2e_texts_T_texts_2e_register_5f_interfaces_result', {'texts': Required['bool'], 'names': Required['bool']})
T_store_2e_texts_T_texts_2e_flush_params = TypedDict('T_store_2e_texts_T_texts_2e_flush_params', {'repository': Required['str']})
T_store_2e_texts_T_characters_2e_import_5f_static_params = TypedDict('T_store_2e_texts_T_characters_2e_import_5f_static_params', {'repository': Required['str'], 'game_id': Required['str'], 'items': Required['list[Any]']})
T_store_2e_texts_T_characters_2e_observe_params = TypedDict('T_store_2e_texts_T_characters_2e_observe_params', {'repository': Required['str'], 'game_id': Required['str'], 'items': Required['list[Any]'], 'current': NotRequired['bool']})
T_store_2e_texts_T_characters_2e_list_params = TypedDict('T_store_2e_texts_T_characters_2e_list_params', {'repository': Required['str'], 'game_id': Required['str'], 'target_lang': NotRequired['str']})
T_store_2e_texts_T_characters_2e_update_params = TypedDict('T_store_2e_texts_T_characters_2e_update_params', {'repository': Required['str'], 'game_id': Required['str'], 'character_id': Required['str'], 'gender': NotRequired['str'], 'notes': NotRequired['str | None'], 'translated_name': NotRequired['str | None'], 'display_name': NotRequired['str'], 'new_character_id': NotRequired['str'], 'target_lang': NotRequired['str'], 'entity_type': NotRequired["Literal['person', 'place', 'organization', 'object', 'term', 'unknown'] | None"], 'manual_notes': NotRequired['str'], 'auto_notes': NotRequired['str'], 'aliases': NotRequired['list[T_AliasMapping]'], 'aliases_manual': NotRequired['bool'], 'removed_aliases': NotRequired['list[str]'], 'expected_revision': NotRequired['str']})
T_store_2e_texts_T_characters_2e_delete_params = TypedDict('T_store_2e_texts_T_characters_2e_delete_params', {'repository': Required['str'], 'game_id': Required['str'], 'character_id': Required['str']})
T_store_2e_texts_T_characters_2e_add_params = TypedDict('T_store_2e_texts_T_characters_2e_add_params', {'repository': Required['str'], 'game_id': Required['str'], 'character_id': Required['str'], 'display_name': Required['str'], 'gender': Required['str'], 'notes': Required['str | None'], 'translated_name': NotRequired['str | None'], 'target_lang': NotRequired['str'], 'entity_type': NotRequired["Literal['person', 'place', 'organization', 'object', 'term', 'unknown']"]})
T_store_2e_texts_T_characters_2e_render_5f_profiles_params = TypedDict('T_store_2e_texts_T_characters_2e_render_5f_profiles_params', {'repository': Required['str'], 'game_id': Required['str']})
T_store_2e_texts_T_characters_2e_context_params = TypedDict('T_store_2e_texts_T_characters_2e_context_params', {'repository': Required['str'], 'game_id': Required['str'], 'items': Required['list[Any]']})
T_store_2e_texts_T_open_params = TypedDict('T_store_2e_texts_T_open_params', {'target_lang': Required['str'], 'parent': NotRequired['str']})
T_store_2e_texts_T_open_result = TypedDict('T_store_2e_texts_T_open_result', {'repository': Required['str']})
T_store_2e_texts_T_close_params = TypedDict('T_store_2e_texts_T_close_params', {'repository': Required['str']})
T_store_2e_texts_T_snapshot_2e_open_params = TypedDict('T_store_2e_texts_T_snapshot_2e_open_params', {'repository': Required['str'], 'game_id': Required['str'], 'target_lang': Required['str']})
T_store_2e_texts_T_snapshot_2e_open_result = TypedDict('T_store_2e_texts_T_snapshot_2e_open_result', {'snapshot': Required['str'], 'count': Required['int']})
T_store_2e_texts_T_snapshot_2e_read_params = TypedDict('T_store_2e_texts_T_snapshot_2e_read_params', {'snapshot': Required['str'], 'offset': Required['int'], 'limit': Required['int']})
T_store_2e_texts_T_snapshot_2e_close_params = TypedDict('T_store_2e_texts_T_snapshot_2e_close_params', {'snapshot': Required['str']})
T_store_2e_texts_T_texts_2e_invalidate_params = TypedDict('T_store_2e_texts_T_texts_2e_invalidate_params', {'repository': Required['str']})
T_store_2e_texts_T_export_2e_open_params = TypedDict('T_store_2e_texts_T_export_2e_open_params', {})
T_store_2e_texts_T_export_2e_open_result = TypedDict('T_store_2e_texts_T_export_2e_open_result', {'snapshot': Required['str'], 'collections': Required['list[T_SnapshotCollection]']})
T_store_2e_texts_T_export_2e_read_params = TypedDict('T_store_2e_texts_T_export_2e_read_params', {'snapshot': Required['str'], 'collection': Required["Literal['texts', 'characters']"], 'offset': Required['int'], 'limit': Required['int']})
T_store_2e_texts_T_export_2e_close_params = TypedDict('T_store_2e_texts_T_export_2e_close_params', {'snapshot': Required['str']})
T_store_2e_texts_T_import_2e_begin_params = TypedDict('T_store_2e_texts_T_import_2e_begin_params', {'collections': Required['list[T_SnapshotCollection]']})
T_store_2e_texts_T_import_2e_begin_result = TypedDict('T_store_2e_texts_T_import_2e_begin_result', {'transfer': Required['str']})
T_store_2e_texts_T_import_2e_write_params = TypedDict('T_store_2e_texts_T_import_2e_write_params', {'transfer': Required['str'], 'collection': Required["Literal['texts', 'characters']"], 'rows': Required['list[T_Domain_5f_texts | T_Domain_5f_characters]']})
T_store_2e_texts_T_import_2e_prepare_params = TypedDict('T_store_2e_texts_T_import_2e_prepare_params', {'transfer': Required['str']})
T_store_2e_texts_T_import_2e_prepare_result = TypedDict('T_store_2e_texts_T_import_2e_prepare_result', {'verified': Required['Literal[True]']})
T_store_2e_texts_T_import_2e_commit_params = TypedDict('T_store_2e_texts_T_import_2e_commit_params', {'transfer': Required['str']})
T_store_2e_texts_T_import_2e_commit_result = TypedDict('T_store_2e_texts_T_import_2e_commit_result', {'verified': Required['Literal[True]']})
T_store_2e_texts_T_import_2e_abort_params = TypedDict('T_store_2e_texts_T_import_2e_abort_params', {'transfer': Required['str']})
T_store_2e_texts_T_inventory_params = TypedDict('T_store_2e_texts_T_inventory_params', {})
T_store_2e_texts_T_characters_2e_snapshot_params = TypedDict('T_store_2e_texts_T_characters_2e_snapshot_params', {'repository': Required['str'], 'game_id': Required['str']})
T_store_2e_texts_T_texts_2e_commit_5f_names_params_T_entries_item = TypedDict('T_store_2e_texts_T_texts_2e_commit_5f_names_params_T_entries_item', {'id': NotRequired['str'], 'source': Required['str'], 'character': Required['dict[str, Any]'], 'typography': NotRequired['dict[str, Any]'], 'token_values': NotRequired['dict[str, Any]']})
T_store_2e_texts_T_texts_2e_commit_5f_names_params = TypedDict('T_store_2e_texts_T_texts_2e_commit_5f_names_params', {'repository': Required['str'], 'entries': Required['list[T_store_2e_texts_T_texts_2e_commit_5f_names_params_T_entries_item]'], 'updates': Required['list[T_NameUpdate]'], 'snapshot': Required['T_NameSnapshot'], 'collect_name_translations': NotRequired['bool'], 'scope': Required['list[Any]']})
T_store_2e_texts_T_texts_2e_delete_5f_entry_params = TypedDict('T_store_2e_texts_T_texts_2e_delete_5f_entry_params', {'repository': Required['str'], 'game_id': Required['str'], 'target_lang': Required['str'], 'id': Required['str'], 'expected_version': Required['str']})
T_store_2e_texts_T_texts_2e_missing_5f_entry_5f_ids_params = TypedDict('T_store_2e_texts_T_texts_2e_missing_5f_entry_5f_ids_params', {'repository': Required['str'], 'identities': Required['list[str]']})
T_store_2e_texts_T_texts_2e_accept_5f_machine_params = TypedDict('T_store_2e_texts_T_texts_2e_accept_5f_machine_params', {'repository': Required['str'], 'items': Required['list[Any]'], 'scope': Required['list[Any]'], 'replace_machine': NotRequired['bool'], 'replace_manual': NotRequired['bool'], 'expected_versions': NotRequired['dict[str, Any] | None'], 'strict_versions': NotRequired['bool'], 'create_missing': NotRequired['bool'], 'notify_accepted': NotRequired['bool'], 'preserve_metadata': NotRequired['bool']})
T_store_2e_texts_T_texts_2e_runtime_5f_revision_params = TypedDict('T_store_2e_texts_T_texts_2e_runtime_5f_revision_params', {'repository': Required['str']})
T_store_2e_texts_T_texts_2e_render_5f_source_5f_stamp_params = TypedDict('T_store_2e_texts_T_texts_2e_render_5f_source_5f_stamp_params', {'repository': Required['str']})
T_store_2e_texts_T_texts_2e_render_5f_changes_5f_since_params = TypedDict('T_store_2e_texts_T_texts_2e_render_5f_changes_5f_since_params', {'repository': Required['str'], 'revision': Required['int']})
T_store_2e_texts_T_texts_2e_render_5f_rows_params = TypedDict('T_store_2e_texts_T_texts_2e_render_5f_rows_params', {'repository': Required['str'], 'ids': NotRequired['list[str]'], 'graph_id': Required['str']})
T_store_2e_texts_T_texts_2e_render_5f_rows_5f_encoded_params = TypedDict('T_store_2e_texts_T_texts_2e_render_5f_rows_5f_encoded_params', {'repository': Required['str'], 'graph_id': Required['str']})
T_store_2e_texts_T_texts_2e_invalidate_5f_render_5f_names_params = TypedDict('T_store_2e_texts_T_texts_2e_invalidate_5f_render_5f_names_params', {'repository': Required['str'], 'scope': Required['list[Any]']})
T_store_2e_texts_T_texts_2e_runtime_5f_view_params = TypedDict('T_store_2e_texts_T_texts_2e_runtime_5f_view_params', {'repository': Required['str'], 'ids': Required['list[str]']})
T_store_2e_texts_T_texts_2e_runtime_5f_view_result_T_entries_item = TypedDict('T_store_2e_texts_T_texts_2e_runtime_5f_view_result_T_entries_item', {'id': Required['str'], 'version': Required['str']})
T_store_2e_texts_T_texts_2e_runtime_5f_view_result = TypedDict('T_store_2e_texts_T_texts_2e_runtime_5f_view_result', {'game_id': Required['str'], 'target_lang': Required['str'], 'revision': Required['int'], 'entries': Required['list[T_store_2e_texts_T_texts_2e_runtime_5f_view_result_T_entries_item]']})
T_store_2e_texts_T_texts_2e_set_5f_runtime_5f_policy_params = TypedDict('T_store_2e_texts_T_texts_2e_set_5f_runtime_5f_policy_params', {'repository': Required['str'], 'policy': Required['str']})
T_store_2e_texts_T_texts_2e_get_5f_many_params = TypedDict('T_store_2e_texts_T_texts_2e_get_5f_many_params', {'repository': Required['str'], 'ids': Required['list[str]']})
T_store_2e_library_T_library_2e_list_params = TypedDict('T_store_2e_library_T_library_2e_list_params', {})
T_store_2e_library_T_library_2e_scan_params = TypedDict('T_store_2e_library_T_library_2e_scan_params', {'paths': Required['list[Any]']})
T_store_2e_library_T_library_2e_scan_result = TypedDict('T_store_2e_library_T_library_2e_scan_result', {'games': Required['list[T_LibraryScanGame]'], 'errors': Required['list[T_LibraryImportError]']})
T_store_2e_library_T_library_2e_add_params = TypedDict('T_store_2e_library_T_library_2e_add_params', {'paths': Required['list[Any]']})
T_store_2e_library_T_library_2e_launch_5f_path_params = TypedDict('T_store_2e_library_T_library_2e_launch_5f_path_params', {'game_id': Required['str']})
T_store_2e_library_T_library_2e_rename_params = TypedDict('T_store_2e_library_T_library_2e_rename_params', {'game_id': Required['str'], 'title': Required['str']})
T_store_2e_library_T_library_2e_rename_result = TypedDict('T_store_2e_library_T_library_2e_rename_result', {'game_id': Required['str'], 'title': Required['str']})
T_store_2e_library_T_library_2e_directory_params = TypedDict('T_store_2e_library_T_library_2e_directory_params', {'game_id': Required['str']})
T_store_2e_library_T_library_2e_record_5f_launch_params = TypedDict('T_store_2e_library_T_library_2e_record_5f_launch_params', {'game_id': Required['str']})
T_store_2e_library_T_library_2e_cover_params = TypedDict('T_store_2e_library_T_library_2e_cover_params', {'game_id': Required['str'], 'width': NotRequired['int'], 'height': NotRequired['int']})
T_store_2e_library_T_library_2e_cover_result = TypedDict('T_store_2e_library_T_library_2e_cover_result', {'data_url': Required['str']})
T_store_2e_library_T_library_2e_set_5f_cover_params = TypedDict('T_store_2e_library_T_library_2e_set_5f_cover_params', {'game_id': Required['str'], 'path': Required['str']})
T_store_2e_library_T_library_2e_set_5f_cover_result = TypedDict('T_store_2e_library_T_library_2e_set_5f_cover_result', {'found': Required['bool']})
T_store_2e_library_T_library_2e_forget_5f_cover_params = TypedDict('T_store_2e_library_T_library_2e_forget_5f_cover_params', {'game_id': Required['str']})
T_store_2e_library_T_details_2e_sync_params = TypedDict('T_store_2e_library_T_details_2e_sync_params', {'game_ids': NotRequired['list[str]']})
T_store_2e_library_T_details_2e_work_5f_for_params = TypedDict('T_store_2e_library_T_details_2e_work_5f_for_params', {'game_id': Required['str']})
T_store_2e_library_T_details_2e_notify_params = TypedDict('T_store_2e_library_T_details_2e_notify_params', {'work_id': Required['str'], 'game_id': NotRequired['str'], 'favorite': NotRequired['Any'], 'version_label': NotRequired['str'], 'change': NotRequired["Literal['metadata', 'media', 'records']"]})
T_store_2e_library_T_details_2e_versions_params = TypedDict('T_store_2e_library_T_details_2e_versions_params', {'work_id': Required['str']})
T_store_2e_library_T_details_2e_list_params = TypedDict('T_store_2e_library_T_details_2e_list_params', {})
T_store_2e_library_T_details_2e_details_params = TypedDict('T_store_2e_library_T_details_2e_details_params', {'work_id': Required['str'], 'game_id': NotRequired['str'], 'refresh_content': NotRequired['bool']})
T_store_2e_library_T_details_2e_update_params = TypedDict('T_store_2e_library_T_details_2e_update_params', {'work_id': Required['str'], 'fields': Required['dict[str, Any]']})
T_store_2e_library_T_details_2e_update_result = TypedDict('T_store_2e_library_T_details_2e_update_result', {'updated': Required['bool']})
T_store_2e_library_T_details_2e_version_5f_update_params = TypedDict('T_store_2e_library_T_details_2e_version_5f_update_params', {'game_id': Required['str'], 'label': Required['str']})
T_store_2e_library_T_details_2e_version_5f_update_result = TypedDict('T_store_2e_library_T_details_2e_version_5f_update_result', {'updated': Required['bool']})
T_store_2e_library_T_details_2e_link_params = TypedDict('T_store_2e_library_T_details_2e_link_params', {'work_id': Required['str'], 'game_ids': Required['list[Any]'], 'automatic': NotRequired['bool']})
T_store_2e_library_T_details_2e_link_result = TypedDict('T_store_2e_library_T_details_2e_link_result', {'work_id': Required['str']})
T_store_2e_library_T_details_2e_unlink_params = TypedDict('T_store_2e_library_T_details_2e_unlink_params', {'game_id': Required['str']})
T_store_2e_library_T_details_2e_unlink_result = TypedDict('T_store_2e_library_T_details_2e_unlink_result', {'work_id': Required['str']})
T_store_2e_library_T_details_2e_suggestions_params = TypedDict('T_store_2e_library_T_details_2e_suggestions_params', {'work_id': Required['str']})
T_store_2e_library_T_details_2e_suggestions_result_item = TypedDict('T_store_2e_library_T_details_2e_suggestions_result_item', {'work_id': Required['str'], 'title': Required['str']})
T_store_2e_library_T_details_2e_media_5f_changed_params = TypedDict('T_store_2e_library_T_details_2e_media_5f_changed_params', {'game_id': Required['str']})
T_store_2e_library_T_details_2e_pin_5f_cover_params = TypedDict('T_store_2e_library_T_details_2e_pin_5f_cover_params', {'game_id': Required['str'], 'candidate_id': NotRequired['str']})
T_store_2e_library_T_details_2e_media_5f_referenced_params = TypedDict('T_store_2e_library_T_details_2e_media_5f_referenced_params', {'game_id': Required['str']})
T_store_2e_library_T_details_2e_media_5f_list_params = TypedDict('T_store_2e_library_T_details_2e_media_5f_list_params', {'work_id': Required['str'], 'game_id': Required['str']})
T_store_2e_library_T_details_2e_removed_params = TypedDict('T_store_2e_library_T_details_2e_removed_params', {'game_ids': Required['list[Any]']})
T_store_2e_library_T_details_2e_delete_params = TypedDict('T_store_2e_library_T_details_2e_delete_params', {'work_id': Required['str']})
T_store_2e_library_T_details_2e_playtime_params = TypedDict('T_store_2e_library_T_details_2e_playtime_params', {'work_id': Required['str'], 'game_id': NotRequired['str'], 'offset': NotRequired['int'], 'limit': NotRequired['int']})
T_store_2e_library_T_details_2e_reading_params = TypedDict('T_store_2e_library_T_details_2e_reading_params', {'work_id': Required['str'], 'game_id': Required['str']})
T_store_2e_library_T_media_2e_state_params = TypedDict('T_store_2e_library_T_media_2e_state_params', {'game_id': Required['str']})
T_store_2e_library_T_media_2e_state_result = TypedDict('T_store_2e_library_T_media_2e_state_result', {'bindings': Required['dict[str, Any]'], 'sources': Required['dict[str, Any]'], 'selected_id': Required['str'], 'manual': NotRequired['bool']})
T_store_2e_library_T_media_2e_notify_5f_changed_params = TypedDict('T_store_2e_library_T_media_2e_notify_5f_changed_params', {'game_id': Required['str']})
T_store_2e_library_T_media_2e_list_params = TypedDict('T_store_2e_library_T_media_2e_list_params', {'game_id': Required['str']})
T_store_2e_library_T_media_2e_import_5f_current_params = TypedDict('T_store_2e_library_T_media_2e_import_5f_current_params', {'game_id': Required['str'], 'manual': NotRequired['Any']})
T_store_2e_library_T_media_2e_refresh_params = TypedDict('T_store_2e_library_T_media_2e_refresh_params', {'game_id': Required['str'], 'provider': NotRequired['str'], 'force': NotRequired['bool'], 'automatic': NotRequired['bool'], 'priority': NotRequired['bool']})
T_store_2e_library_T_media_2e_refresh_result = TypedDict('T_store_2e_library_T_media_2e_refresh_result', {'running': Required['bool']})
T_store_2e_library_T_media_2e_search_params = TypedDict('T_store_2e_library_T_media_2e_search_params', {'game_id': Required['str'], 'provider': Required['str'], 'query': Required['str']})
T_store_2e_library_T_media_2e_search_result = TypedDict('T_store_2e_library_T_media_2e_search_result', {'matches': Required['list[T_MediaMatch]']})
T_store_2e_library_T_media_2e_bind_params = TypedDict('T_store_2e_library_T_media_2e_bind_params', {'game_id': Required['str'], 'provider': Required['str'], 'identifier': Required['str']})
T_store_2e_library_T_media_2e_bind_result = TypedDict('T_store_2e_library_T_media_2e_bind_result', {'bound': Required['bool']})
T_store_2e_library_T_media_2e_image_params = TypedDict('T_store_2e_library_T_media_2e_image_params', {'game_id': Required['str'], 'candidate_id': NotRequired['str'], 'thumbnail': NotRequired['bool']})
T_store_2e_library_T_media_2e_select_params = TypedDict('T_store_2e_library_T_media_2e_select_params', {'game_id': Required['str'], 'candidate_id': Required['str'], 'manual': NotRequired['bool'], 'replace': NotRequired['bool']})
T_store_2e_library_T_media_2e_select_result = TypedDict('T_store_2e_library_T_media_2e_select_result', {'found': Required['bool']})
T_store_2e_library_T_media_2e_restore_params = TypedDict('T_store_2e_library_T_media_2e_restore_params', {'game_id': Required['str']})
T_store_2e_library_T_media_2e_restore_result = TypedDict('T_store_2e_library_T_media_2e_restore_result', {'found': Required['bool']})
T_store_2e_library_T_media_2e_submit_params = TypedDict('T_store_2e_library_T_media_2e_submit_params', {'game_id': Required['str'], 'plugin_id': Required['str'], 'candidates': Required['list[Any]']})
T_store_2e_library_T_media_2e_submit_result = TypedDict('T_store_2e_library_T_media_2e_submit_result', {'ids': Required['list[str]'], 'submitted': Required['int']})
T_store_2e_library_T_media_2e_forget_params = TypedDict('T_store_2e_library_T_media_2e_forget_params', {'game_id': Required['str']})
T_store_2e_library_T_media_2e_close_params = TypedDict('T_store_2e_library_T_media_2e_close_params', {})
T_store_2e_library_T_export_2e_open_params = TypedDict('T_store_2e_library_T_export_2e_open_params', {})
T_store_2e_library_T_export_2e_open_result = TypedDict('T_store_2e_library_T_export_2e_open_result', {'snapshot': Required['str'], 'collections': Required['list[T_SnapshotCollection]']})
T_store_2e_library_T_export_2e_read_params = TypedDict('T_store_2e_library_T_export_2e_read_params', {'snapshot': Required['str'], 'collection': Required["Literal['games', 'works', 'versions', 'media', 'media_state']"], 'offset': Required['int'], 'limit': Required['int']})
T_store_2e_library_T_export_2e_close_params = TypedDict('T_store_2e_library_T_export_2e_close_params', {'snapshot': Required['str']})
T_store_2e_library_T_import_2e_begin_params = TypedDict('T_store_2e_library_T_import_2e_begin_params', {'collections': Required['list[T_SnapshotCollection]']})
T_store_2e_library_T_import_2e_begin_result = TypedDict('T_store_2e_library_T_import_2e_begin_result', {'transfer': Required['str']})
T_store_2e_library_T_import_2e_write_params = TypedDict('T_store_2e_library_T_import_2e_write_params', {'transfer': Required['str'], 'collection': Required["Literal['games', 'works', 'versions', 'media', 'media_state']"], 'rows': Required['list[T_Domain_5f_games | T_Domain_5f_works | T_Domain_5f_versions | T_Domain_5f_media | T_Domain_5f_media_5f_state]']})
T_store_2e_library_T_import_2e_prepare_params = TypedDict('T_store_2e_library_T_import_2e_prepare_params', {'transfer': Required['str']})
T_store_2e_library_T_import_2e_prepare_result = TypedDict('T_store_2e_library_T_import_2e_prepare_result', {'verified': Required['Literal[True]']})
T_store_2e_library_T_import_2e_commit_params = TypedDict('T_store_2e_library_T_import_2e_commit_params', {'transfer': Required['str']})
T_store_2e_library_T_import_2e_commit_result = TypedDict('T_store_2e_library_T_import_2e_commit_result', {'verified': Required['Literal[True]']})
T_store_2e_library_T_import_2e_abort_params = TypedDict('T_store_2e_library_T_import_2e_abort_params', {'transfer': Required['str']})
T_store_2e_library_T_metadata_2e_register_5f_game_params = TypedDict('T_store_2e_library_T_metadata_2e_register_5f_game_params', {'game_exe': Required['str'], 'game_id': Required['str'], 'game_title': NotRequired['str'], 'game_target': NotRequired['dict[str, Any] | None'], 'launch_path': NotRequired['str']})
T_store_2e_library_T_metadata_2e_list_5f_saved_5f_games_params = TypedDict('T_store_2e_library_T_metadata_2e_list_5f_saved_5f_games_params', {'with_targets': NotRequired['bool']})
T_store_2e_library_T_metadata_2e_get_5f_game_5f_target_params = TypedDict('T_store_2e_library_T_metadata_2e_get_5f_game_5f_target_params', {'game_id': Required['str']})
T_store_2e_library_T_metadata_2e_get_5f_game_5f_title_params = TypedDict('T_store_2e_library_T_metadata_2e_get_5f_game_5f_title_params', {'game_id': Required['str']})
T_store_2e_library_T_metadata_2e_delete_5f_games_params = TypedDict('T_store_2e_library_T_metadata_2e_delete_5f_games_params', {'game_ids': Required['list[str]'], 'delete_all': Required['bool']})
T_store_2e_library_T_details_2e_remove_5f_media_params = TypedDict('T_store_2e_library_T_details_2e_remove_5f_media_params', {'game_id': Required['str'], 'candidate_id': Required['str']})
T_store_2e_library_T_details_2e_remove_5f_media_result = TypedDict('T_store_2e_library_T_details_2e_remove_5f_media_result', {'removed': Required['bool']})
T_store_2e_library_T_media_2e_providers_5f_list_params = TypedDict('T_store_2e_library_T_media_2e_providers_5f_list_params', {})
T_store_2e_library_T_media_2e_providers_5f_list_result_item = TypedDict('T_store_2e_library_T_media_2e_providers_5f_list_result_item', {'id': Required['str'], 'name': Required['str']})
T_store_2e_library_T_details_2e_statistics_params = TypedDict('T_store_2e_library_T_details_2e_statistics_params', {'work_id': Required['str'], 'game_id': Required['str']})
T_store_2e_library_T_details_2e_statistics_result = TypedDict('T_store_2e_library_T_details_2e_statistics_result', {'playtime': Required['T_Playtime'], 'reading': Required['T_ReadingProgress']})
T_store_2e_library_T_media_2e_reorder_params = TypedDict('T_store_2e_library_T_media_2e_reorder_params', {'game_ids': Required['list[str]']})
T_store_2e_records_T_playtime_2e_start_params = TypedDict('T_store_2e_records_T_playtime_2e_start_params', {'game_id': Required['str'], 'version': Required['str']})
T_store_2e_records_T_playtime_2e_tick_params = TypedDict('T_store_2e_records_T_playtime_2e_tick_params', {})
T_store_2e_records_T_playtime_2e_stop_params = TypedDict('T_store_2e_records_T_playtime_2e_stop_params', {'account': NotRequired['bool']})
T_store_2e_records_T_reading_2e_flush_params = TypedDict('T_store_2e_records_T_reading_2e_flush_params', {})
T_store_2e_records_T_reading_2e_invalidate_params = TypedDict('T_store_2e_records_T_reading_2e_invalidate_params', {'game_id': NotRequired['str']})
T_store_2e_records_T_reading_2e_receive_params = TypedDict('T_store_2e_records_T_reading_2e_receive_params', {'game_id': Required['str'], 'message': Required['dict[str, Any]']})
T_store_2e_records_T_export_2e_open_params = TypedDict('T_store_2e_records_T_export_2e_open_params', {})
T_store_2e_records_T_export_2e_open_result = TypedDict('T_store_2e_records_T_export_2e_open_result', {'snapshot': Required['str'], 'collections': Required['list[T_SnapshotCollection]']})
T_store_2e_records_T_export_2e_read_params = TypedDict('T_store_2e_records_T_export_2e_read_params', {'snapshot': Required['str'], 'collection': Required["Literal['play_sessions', 'play_days', 'reading_state', 'reading_blocks', 'reading_seen']"], 'offset': Required['int'], 'limit': Required['int']})
T_store_2e_records_T_export_2e_close_params = TypedDict('T_store_2e_records_T_export_2e_close_params', {'snapshot': Required['str']})
T_store_2e_records_T_import_2e_begin_params = TypedDict('T_store_2e_records_T_import_2e_begin_params', {'collections': Required['list[T_SnapshotCollection]']})
T_store_2e_records_T_import_2e_begin_result = TypedDict('T_store_2e_records_T_import_2e_begin_result', {'transfer': Required['str']})
T_store_2e_records_T_import_2e_write_params = TypedDict('T_store_2e_records_T_import_2e_write_params', {'transfer': Required['str'], 'collection': Required["Literal['play_sessions', 'play_days', 'reading_state', 'reading_blocks', 'reading_seen']"], 'rows': Required['list[T_Domain_5f_play_5f_sessions | T_Domain_5f_play_5f_days | T_Domain_5f_reading_5f_state | T_Domain_5f_reading_5f_blocks | T_Domain_5f_reading_5f_seen]']})
T_store_2e_records_T_import_2e_prepare_params = TypedDict('T_store_2e_records_T_import_2e_prepare_params', {'transfer': Required['str']})
T_store_2e_records_T_import_2e_prepare_result = TypedDict('T_store_2e_records_T_import_2e_prepare_result', {'verified': Required['Literal[True]']})
T_store_2e_records_T_import_2e_commit_params = TypedDict('T_store_2e_records_T_import_2e_commit_params', {'transfer': Required['str']})
T_store_2e_records_T_import_2e_commit_result = TypedDict('T_store_2e_records_T_import_2e_commit_result', {'verified': Required['Literal[True]']})
T_store_2e_records_T_import_2e_abort_params = TypedDict('T_store_2e_records_T_import_2e_abort_params', {'transfer': Required['str']})
T_store_2e_records_T_records_2e_playtime_5f_summary_params = TypedDict('T_store_2e_records_T_records_2e_playtime_5f_summary_params', {'game_ids': Required['list[str]']})
T_store_2e_records_T_records_2e_playtime_5f_summary_result_item = TypedDict('T_store_2e_records_T_records_2e_playtime_5f_summary_result_item', {'game_id': Required['str'], 'total_seconds': Required['float'], 'last_at': Required['float']})
T_store_2e_records_T_records_2e_playtime_params_T_versions_item = TypedDict('T_store_2e_records_T_records_2e_playtime_params_T_versions_item', {'game_id': Required['str'], 'removed': Required['bool'], 'engine': NotRequired['str']})
T_store_2e_records_T_records_2e_playtime_params = TypedDict('T_store_2e_records_T_records_2e_playtime_params', {'versions': Required['list[T_store_2e_records_T_records_2e_playtime_params_T_versions_item]'], 'game_id': Required['str'], 'offset': Required['int'], 'limit': Required['int']})
T_store_2e_records_T_records_2e_reading_params_T_versions_item = TypedDict('T_store_2e_records_T_records_2e_reading_params_T_versions_item', {'game_id': Required['str'], 'removed': Required['bool'], 'engine': NotRequired['str']})
T_store_2e_records_T_records_2e_reading_params = TypedDict('T_store_2e_records_T_records_2e_reading_params', {'versions': Required['list[T_store_2e_records_T_records_2e_reading_params_T_versions_item]'], 'game_id': Required['str']})
T_store_2e_records_T_records_2e_delete_params = TypedDict('T_store_2e_records_T_records_2e_delete_params', {'game_ids': Required['list[str]']})
T_store_2e_records_T_records_2e_recover_params = TypedDict('T_store_2e_records_T_records_2e_recover_params', {})
T_store_2e_records_T_records_2e_mark_5f_stale_params = TypedDict('T_store_2e_records_T_records_2e_mark_5f_stale_params', {'game_id': Required['str']})
T_engines_T_list_params = TypedDict('T_engines_T_list_params', {})
T_engines_T_describe_params = TypedDict('T_engines_T_describe_params', {'engine': Required['str']})
T_engines_T_detect_params = TypedDict('T_engines_T_detect_params', {'path': Required['str']})
T_engines_T_install_params = TypedDict('T_engines_T_install_params', {'target': Required['T_Game'], 'options': Required['dict[str, Any]']})
T_engines_T_uninstall_params = TypedDict('T_engines_T_uninstall_params', {'target': Required['T_Game']})
T_engines_T_environment_params = TypedDict('T_engines_T_environment_params', {'target': Required['T_Game']})
T_engines_T_characters_params = TypedDict('T_engines_T_characters_params', {'target': Required['T_Game']})
T_engines_T_scan_params = TypedDict('T_engines_T_scan_params', {'target': Required['T_Game']})
T_engines_T_bridge_2e_create_params = TypedDict('T_engines_T_bridge_2e_create_params', {'target': Required['T_Game'], 'session_id': Required['str'], 'prefetch_count': Required['int']})
T_engines_T_bridge_2e_create_result = TypedDict('T_engines_T_bridge_2e_create_result', {'handle': Required['str']})
T_engines_T_process_params = TypedDict('T_engines_T_process_params', {'handle': Required['str'], 'operation': Required["Literal['start', 'status', 'prefetch', 'close', 'presentation']"], 'values': Required['dict[str, Any]']})
T_engines_T_process_result_0 = TypedDict('T_engines_T_process_result_0', {'pid': Required['int'], 'exit_code': Required['int | None'], 'connected': Required['bool']})
T_engines_T_attach_params = TypedDict('T_engines_T_attach_params', {'target': Required['T_Game'], 'options': Required['dict[str, Any]'], 'pid': Required['int | None']})
T_engines_T_attach_result_0 = TypedDict('T_engines_T_attach_result_0', {'handle': Required['str']})
T_engines_T_lookahead_params = TypedDict('T_engines_T_lookahead_params', {'target': Required['T_Game'], 'count': Required['int'], 'message': Required['dict[str, Any]']})
T_kernel_2e_storage_5f_ready_T_ready_params = TypedDict('T_kernel_2e_storage_5f_ready_T_ready_params', {})
T_translation_2e_batch_T_open_params_T_options_T_quota_0 = TypedDict('T_translation_2e_batch_T_open_params_T_options_T_quota_0', {'id': Required['str'], 'rpm': Required['float']})
T_translation_2e_batch_T_open_params_T_options = TypedDict('T_translation_2e_batch_T_open_params_T_options', {'priority': Required["Literal['foreground', 'background']"], 'purpose': Required['str'], 'quota': Required['T_translation_2e_batch_T_open_params_T_options_T_quota_0 | None']})
T_translation_2e_batch_T_open_params = TypedDict('T_translation_2e_batch_T_open_params', {'provider_id': Required['str'], 'config': Required['dict[str, Any]'], 'options': Required['T_translation_2e_batch_T_open_params_T_options']})
T_translation_2e_batch_T_open_result = TypedDict('T_translation_2e_batch_T_open_result', {'client': Required['str']})
T_translation_2e_batch_T_close_params = TypedDict('T_translation_2e_batch_T_close_params', {'client': Required['str']})
T_translation_2e_batch_T_priority_params = TypedDict('T_translation_2e_batch_T_priority_params', {'waiting': Required['bool']})
T_translation_2e_batch_T_translate_5f_batch_params_T_request_T_entries_item = TypedDict('T_translation_2e_batch_T_translate_5f_batch_params_T_request_T_entries_item', {'source': Required['str'], 'character': Required['dict[str, Any]'], 'id': NotRequired['str'], 'typography': NotRequired['dict[str, Any]'], 'token_values': NotRequired['dict[str, Any]']})
T_translation_2e_batch_T_translate_5f_batch_params_T_request_T_history_item = TypedDict('T_translation_2e_batch_T_translate_5f_batch_params_T_request_T_history_item', {'source': Required['str'], 'translation': NotRequired['str'], 'character': NotRequired['dict[str, Any]']})
T_translation_2e_batch_T_translate_5f_batch_params_T_request_T_histories_0_item_item = TypedDict('T_translation_2e_batch_T_translate_5f_batch_params_T_request_T_histories_0_item_item', {'source': Required['str'], 'translation': NotRequired['str'], 'character': NotRequired['dict[str, Any]']})
T_translation_2e_batch_T_translate_5f_batch_params_T_request = TypedDict('T_translation_2e_batch_T_translate_5f_batch_params_T_request', {'entries': Required['list[T_translation_2e_batch_T_translate_5f_batch_params_T_request_T_entries_item]'], 'source_lang': Required['str | None'], 'target_lang': Required['str | None'], 'game_title': Required['str'], 'history': NotRequired['list[T_translation_2e_batch_T_translate_5f_batch_params_T_request_T_history_item]'], 'extract_names': NotRequired['bool'], 'collect_name_translations': NotRequired['bool'], 'histories': NotRequired['list[list[T_translation_2e_batch_T_translate_5f_batch_params_T_request_T_histories_0_item_item]] | None'], 'entity_protocol': NotRequired["Literal['legacy', 'source-v1']"]})
T_translation_2e_batch_T_translate_5f_batch_params = TypedDict('T_translation_2e_batch_T_translate_5f_batch_params', {'client': Required['str'], 'request': Required['T_translation_2e_batch_T_translate_5f_batch_params_T_request']})
T_translation_2e_batch_T_translate_5f_batch_result_T_error_0 = TypedDict('T_translation_2e_batch_T_translate_5f_batch_result_T_error_0', {'code': Required['str'], 'message': Required['str'], 'details': Required['dict[str, Any]']})
T_translation_2e_batch_T_translate_5f_batch_result_T_quota = TypedDict('T_translation_2e_batch_T_translate_5f_batch_result_T_quota', {'requests': Required['int'], 'plugin_requests': Required['int'], 'splits': Required['int'], 'recoveries': Required['int']})
T_translation_2e_batch_T_translate_5f_batch_result = TypedDict('T_translation_2e_batch_T_translate_5f_batch_result', {'translations': Required['list[str]'], 'failures': Required['dict[str, str]'], 'pending': Required['list[int]'], 'error': Required['T_translation_2e_batch_T_translate_5f_batch_result_T_error_0 | None'], 'timing': Required['dict[str, Any]'], 'quota': Required['T_translation_2e_batch_T_translate_5f_batch_result_T_quota'], 'name_updates': NotRequired['list[T_NameUpdate]'], 'speaker_translations': NotRequired['dict[str, str]'], 'style_spans': NotRequired['dict[str, list[dict[str, Any]]]']})
T_translation_2e_batch_T_translate_5f_batch_progress = TypedDict('T_translation_2e_batch_T_translate_5f_batch_progress', {'index': Required['int'], 'text': Required['str'], 'state': Required['str'], 'style_spans': NotRequired['list[dict[str, Any]]'], 'speaker_translation': NotRequired['str']})
T_session_T_snapshot_params = TypedDict('T_session_T_snapshot_params', {})
T_session_T_snapshot_result_T_process_0 = TypedDict('T_session_T_snapshot_result_T_process_0', {'pid': Required['int'], 'exit_code': Required['int | None'], 'connected': Required['bool']})
T_session_T_snapshot_result_T_bridge_0 = TypedDict('T_session_T_snapshot_result_T_bridge_0', {'pid': Required['int'], 'exit_code': Required['int | None'], 'connected': Required['bool']})
T_session_T_snapshot_result = TypedDict('T_session_T_snapshot_result', {'target': Required['T_Game | None'], 'executable': Required['str | None'], 'launch': Required['T_GameLaunch | None'], 'installed': Required['bool'], 'config_dirty': Required['bool'], 'session_id': Required['str'], 'graph_id': Required['str'], 'running': Required['bool'], 'restored_running': Required['bool'], 'process': Required['T_session_T_snapshot_result_T_process_0 | None'], 'bridge': Required['T_session_T_snapshot_result_T_bridge_0 | None']})
T_session_T_patch_params_T_fields = TypedDict('T_session_T_patch_params_T_fields', {'target': NotRequired['T_Game | None'], 'executable': NotRequired['str | None'], 'launch': NotRequired['T_GameLaunch | None'], 'installed': NotRequired['bool'], 'config_dirty': NotRequired['bool'], 'session_id': NotRequired['str'], 'graph_id': NotRequired['str'], 'running': NotRequired['bool'], 'restored_running': NotRequired['bool']})
T_session_T_patch_params = TypedDict('T_session_T_patch_params', {'fields': Required['T_session_T_patch_params_T_fields']})
T_session_T_patch_result_T_process_0 = TypedDict('T_session_T_patch_result_T_process_0', {'pid': Required['int'], 'exit_code': Required['Any'], 'connected': Required['bool']})
T_session_T_patch_result_T_bridge_0 = TypedDict('T_session_T_patch_result_T_bridge_0', {'pid': Required['int'], 'exit_code': Required['Any'], 'connected': Required['bool']})
T_session_T_patch_result = TypedDict('T_session_T_patch_result', {'target': Required['Any'], 'executable': Required['Any'], 'launch': Required['Any'], 'installed': Required['bool'], 'config_dirty': Required['bool'], 'session_id': Required['str'], 'graph_id': Required['str'], 'running': Required['bool'], 'restored_running': Required['bool'], 'process': Required['T_session_T_patch_result_T_process_0 | None'], 'bridge': Required['T_session_T_patch_result_T_bridge_0 | None']})
T_session_T_prefetch_params = TypedDict('T_session_T_prefetch_params', {'operation': Required["Literal['configure', 'sync']"]})
T_session_T_restart_5f_server_params = TypedDict('T_session_T_restart_5f_server_params', {'port': Required['int']})
T_session_T_start_5f_bridge_params = TypedDict('T_session_T_start_5f_bridge_params', {'attach': Required['bool'], 'pid': Required['int | None']})
T_session_T_close_5f_bridge_params = TypedDict('T_session_T_close_5f_bridge_params', {})
T_session_T_track_5f_playtime_params = TypedDict('T_session_T_track_5f_playtime_params', {})
T_session_T_check_5f_uninstall_5f_target_params = TypedDict('T_session_T_check_5f_uninstall_5f_target_params', {'target': Required['T_Game']})
T_session_T_uninstall_5f_target_params = TypedDict('T_session_T_uninstall_5f_target_params', {'target': Required['T_Game']})
T_session_T_is_5f_running_params = TypedDict('T_session_T_is_5f_running_params', {'executable': Required['str']})
T_session_T_expected_5f_session_params = TypedDict('T_session_T_expected_5f_session_params', {'session_id': Required['str']})
T_session_T_games_2e_select_params = TypedDict('T_session_T_games_2e_select_params', {'path': Required['str']})
T_session_T_games_2e_start_params = TypedDict('T_session_T_games_2e_start_params', {})
T_session_T_games_2e_start_result = TypedDict('T_session_T_games_2e_start_result', {'running': Required['bool']})
T_session_T_games_2e_disconnect_params = TypedDict('T_session_T_games_2e_disconnect_params', {'keep_selected': NotRequired['bool']})
T_session_T_games_2e_pick_5f_window_params = TypedDict('T_session_T_games_2e_pick_5f_window_params', {})
T_session_T_games_2e_pick_5f_window_result = TypedDict('T_session_T_games_2e_pick_5f_window_result', {'pid': Required['int']})
T_session_T_games_2e_cancel_5f_window_5f_pick_params = TypedDict('T_session_T_games_2e_cancel_5f_window_5f_pick_params', {})
T_session_T_games_2e_attach_params = TypedDict('T_session_T_games_2e_attach_params', {'pid': Required['int']})
T_session_T_games_2e_attach_result = TypedDict('T_session_T_games_2e_attach_result', {'running': Required['bool']})
T_session_T_games_2e_install_5f_bridge_params = TypedDict('T_session_T_games_2e_install_5f_bridge_params', {})
T_session_T_games_2e_install_5f_bridge_result = TypedDict('T_session_T_games_2e_install_5f_bridge_result', {'message': Required['str']})
T_session_T_games_2e_uninstall_5f_bridge_params = TypedDict('T_session_T_games_2e_uninstall_5f_bridge_params', {'game_id': NotRequired['str']})
T_session_T_games_2e_uninstall_5f_bridge_result = TypedDict('T_session_T_games_2e_uninstall_5f_bridge_result', {'game_hook': NotRequired['T_GameHookStatus'], 'message': Required['str']})
T_session_T_control_params = TypedDict('T_session_T_control_params', {'command': Required['str'], 'payload': Required['dict[str, Any]']})
T_session_T_check_5f_uninstall_5f_targets_params = TypedDict('T_session_T_check_5f_uninstall_5f_targets_params', {'targets': Required['list[T_Game]']})
T_translation_2e_live_T_prepared_5f_translations_params = TypedDict('T_translation_2e_live_T_prepared_5f_translations_params', {})
T_translation_2e_live_T_prepared_5f_translations_result_T_units_item_T_speaker = TypedDict('T_translation_2e_live_T_prepared_5f_translations_result_T_units_item_T_speaker', {'source': Required['str'], 'character_id': Required['str'], 'translation': Required['str']})
T_translation_2e_live_T_prepared_5f_translations_result_T_units_item = TypedDict('T_translation_2e_live_T_prepared_5f_translations_result_T_units_item', {'node_id': Required['str'], 'source': Required['str'], 'translation': Required['str'], 'location': NotRequired['dict[str, Any]'], 'speaker': NotRequired['T_translation_2e_live_T_prepared_5f_translations_result_T_units_item_T_speaker']})
T_translation_2e_live_T_prepared_5f_translations_result = TypedDict('T_translation_2e_live_T_prepared_5f_translations_result', {'state_version': Required['int'], 'units': Required['list[T_translation_2e_live_T_prepared_5f_translations_result_T_units_item]']})
T_translation_2e_live_T_speaker_5f_translations_params_T_items_item = TypedDict('T_translation_2e_live_T_speaker_5f_translations_params_T_items_item', {'who': Required['str'], 'character_id': Required['str']})
T_translation_2e_live_T_speaker_5f_translations_params = TypedDict('T_translation_2e_live_T_speaker_5f_translations_params', {'items': Required['list[T_translation_2e_live_T_speaker_5f_translations_params_T_items_item]']})
T_translation_2e_live_T_visible_5f_translations_params = TypedDict('T_translation_2e_live_T_visible_5f_translations_params', {})
T_translation_2e_live_T_interfaces_params = TypedDict('T_translation_2e_live_T_interfaces_params', {'game_id': Required['str'], 'sources': Required['list[str]']})
T_translation_2e_live_T_snapshot_params = TypedDict('T_translation_2e_live_T_snapshot_params', {})
T_translation_2e_live_T_snapshot_result = TypedDict('T_translation_2e_live_T_snapshot_result', {'last_displayed_data': Required['dict[str, Any]'], 'formatted_overlay_runs': Required['list[Any]'], 'screen_text_active': Required['bool'], 'text_generation': Required['int'], 'hook_session_ready': Required['bool'], 'hook_runtime_ready': Required['bool'], 'hook_prefetch_control': Required['bool'], 'foreground_pending': Required['bool'], 'current_entry_id': Required['str'], 'diagnostics': NotRequired['dict[str, Any]'], 'hook_control_session': Required['str']})
T_translation_2e_live_T_patch_params_T_fields = TypedDict('T_translation_2e_live_T_patch_params_T_fields', {'last_displayed_data': NotRequired['dict[str, Any]'], 'formatted_overlay_runs': NotRequired['list[Any]'], 'screen_text_active': NotRequired['bool'], 'text_generation': NotRequired['int'], 'hook_session_ready': NotRequired['bool'], 'hook_runtime_ready': NotRequired['bool'], 'hook_prefetch_control': NotRequired['bool'], 'foreground_pending': NotRequired['bool'], 'hook_control_session': NotRequired['str']})
T_translation_2e_live_T_patch_params = TypedDict('T_translation_2e_live_T_patch_params', {'fields': Required['T_translation_2e_live_T_patch_params_T_fields']})
T_translation_2e_live_T_patch_result = TypedDict('T_translation_2e_live_T_patch_result', {'last_displayed_data': Required['dict[str, Any]'], 'formatted_overlay_runs': Required['list[Any]'], 'screen_text_active': Required['bool'], 'text_generation': Required['int'], 'hook_session_ready': Required['bool'], 'hook_runtime_ready': Required['bool'], 'hook_prefetch_control': Required['bool'], 'foreground_pending': Required['bool'], 'current_entry_id': Required['str'], 'diagnostics': NotRequired['dict[str, Any]'], 'hook_control_session': Required['str']})
T_translation_2e_live_T_reset_params = TypedDict('T_translation_2e_live_T_reset_params', {'runtime': Required['bool']})
T_translation_2e_live_T_reset_5f_prefetch_params = TypedDict('T_translation_2e_live_T_reset_5f_prefetch_params', {'discard_results': Required['bool'], 'rebuild_translator': Required['bool'], 'reset_event_order': Required['bool']})
T_translation_2e_live_T_control_params = TypedDict('T_translation_2e_live_T_control_params', {'command': Required['str'], 'payload': Required['dict[str, Any]']})
T_translation_2e_live_T_message_params = TypedDict('T_translation_2e_live_T_message_params', {'message': Required['dict[str, Any]']})
T_translation_2e_live_T_text_params = TypedDict('T_translation_2e_live_T_text_params', {'args': Required['list[Any]']})
T_translation_2e_live_T_text_5f_event_params = TypedDict('T_translation_2e_live_T_text_5f_event_params', {'event': Required['dict[str, Any]']})
T_translation_2e_live_T_prefetch_params = TypedDict('T_translation_2e_live_T_prefetch_params', {'items': Required['list[Any]']})
T_translation_2e_live_T_foreground_params = TypedDict('T_translation_2e_live_T_foreground_params', {'acquire': Required['bool']})
T_translation_2e_live_T_rebuild_params = TypedDict('T_translation_2e_live_T_rebuild_params', {})
T_translation_2e_live_T_sync_5f_prefetch_params = TypedDict('T_translation_2e_live_T_sync_5f_prefetch_params', {})
T_translation_2e_live_T_configure_5f_prefetch_params = TypedDict('T_translation_2e_live_T_configure_5f_prefetch_params', {})
T_translation_2e_live_T_retranslate_params = TypedDict('T_translation_2e_live_T_retranslate_params', {})
T_translation_2e_live_T_refresh_params = TypedDict('T_translation_2e_live_T_refresh_params', {})
T_translation_2e_live_T_shortcuts_params = TypedDict('T_translation_2e_live_T_shortcuts_params', {})
T_translation_2e_live_T_ready_params = TypedDict('T_translation_2e_live_T_ready_params', {})
T_translation_2e_live_T_interfaces_5f_typed_params = TypedDict('T_translation_2e_live_T_interfaces_5f_typed_params', {'game_id': Required['str'], 'entries': Required['list[T_TypedInterfaceEntry]'], 'cached_only': NotRequired['bool'], 'visible': NotRequired['bool']})
T_translation_2e_live_T_bound_5f_translations_params = TypedDict('T_translation_2e_live_T_bound_5f_translations_params', {})
T_translation_2e_live_T_page_5f_snapshot_params = TypedDict('T_translation_2e_live_T_page_5f_snapshot_params', {})
T_translation_2e_live_T_render_5f_cache_params = TypedDict('T_translation_2e_live_T_render_5f_cache_params', {'known_revision': NotRequired['int']})
T_translation_2e_live_T_render_5f_cache_result = TypedDict('T_translation_2e_live_T_render_5f_cache_result', {'ready': Required['bool'], 'revision': Required['int'], 'game_id': Required['str'], 'target_lang': Required['str'], 'graph_id': Required['str'], 'units': Required['list[dict[str, Any]]'], 'delta': NotRequired['bool'], 'removed': NotRequired['list[list[str]]'], 'render_scope_epoch': NotRequired['int'], 'persistent_scope': NotRequired['list[str]']})
T_translation_2e_live_T_names_5f_edited_params = TypedDict('T_translation_2e_live_T_names_5f_edited_params', {'game_id': Required['str'], 'automatic': NotRequired['bool']})
T_translation_2e_live_T_fast_5f_current_params = TypedDict('T_translation_2e_live_T_fast_5f_current_params', {'event': Required['dict[str, Any]']})
T_engines_2e_adapter_T_list_params = TypedDict('T_engines_2e_adapter_T_list_params', {})
T_engines_2e_adapter_T_describe_params = TypedDict('T_engines_2e_adapter_T_describe_params', {'engine': Required['str']})
T_engines_2e_adapter_T_detect_params = TypedDict('T_engines_2e_adapter_T_detect_params', {'path': Required['str']})
T_engines_2e_adapter_T_install_params = TypedDict('T_engines_2e_adapter_T_install_params', {'target': Required['T_Game'], 'options': Required['dict[str, Any]']})
T_engines_2e_adapter_T_uninstall_params = TypedDict('T_engines_2e_adapter_T_uninstall_params', {'target': Required['T_Game']})
T_engines_2e_adapter_T_environment_params = TypedDict('T_engines_2e_adapter_T_environment_params', {'target': Required['T_Game']})
T_engines_2e_adapter_T_characters_params = TypedDict('T_engines_2e_adapter_T_characters_params', {'target': Required['T_Game']})
T_engines_2e_adapter_T_scan_params = TypedDict('T_engines_2e_adapter_T_scan_params', {'target': Required['T_Game']})
T_engines_2e_adapter_T_bridge_2e_create_params = TypedDict('T_engines_2e_adapter_T_bridge_2e_create_params', {'target': Required['T_Game'], 'session_id': Required['str'], 'prefetch_count': Required['int']})
T_engines_2e_adapter_T_bridge_2e_create_result = TypedDict('T_engines_2e_adapter_T_bridge_2e_create_result', {'handle': Required['str']})
T_engines_2e_adapter_T_process_params = TypedDict('T_engines_2e_adapter_T_process_params', {'handle': Required['str'], 'operation': Required["Literal['start', 'status', 'prefetch', 'close', 'presentation']"], 'values': Required['dict[str, Any]']})
T_engines_2e_adapter_T_process_result_0 = TypedDict('T_engines_2e_adapter_T_process_result_0', {'pid': Required['int'], 'exit_code': Required['int | None'], 'connected': Required['bool']})
T_engines_2e_adapter_T_attach_params = TypedDict('T_engines_2e_adapter_T_attach_params', {'target': Required['T_Game'], 'options': Required['dict[str, Any]'], 'pid': Required['int | None']})
T_engines_2e_adapter_T_attach_result_0 = TypedDict('T_engines_2e_adapter_T_attach_result_0', {'handle': Required['str']})
T_engines_2e_adapter_T_lookahead_params = TypedDict('T_engines_2e_adapter_T_lookahead_params', {'target': Required['T_Game'], 'count': Required['int'], 'message': Required['dict[str, Any]']})
T_kernel_2e_data_5f_ready_T_ready_params = TypedDict('T_kernel_2e_data_5f_ready_T_ready_params', {})
T_kernel_2e_configuration_T_snapshot_params = TypedDict('T_kernel_2e_configuration_T_snapshot_params', {})
T_kernel_2e_configuration_T_commit_params = TypedDict('T_kernel_2e_configuration_T_commit_params', {'fields': Required['dict[str, Any]'], 'expected_revision': Required['int']})
T_renpy_2e_tools_T_renpy_2e_tools_2e_status_params = TypedDict('T_renpy_2e_tools_T_renpy_2e_tools_2e_status_params', {'game_id': Required['str']})
T_renpy_2e_tools_T_renpy_2e_tools_2e_gallery_params = TypedDict('T_renpy_2e_tools_T_renpy_2e_tools_2e_gallery_params', {'game_id': Required['str'], 'enabled': Required['bool']})
T_renpy_2e_tools_T_renpy_2e_tools_2e_opacity_params = TypedDict('T_renpy_2e_tools_T_renpy_2e_tools_2e_opacity_params', {'game_id': Required['str'], 'value': Required['int']})
T_game_2e_extensions_T_snapshot_params = TypedDict('T_game_2e_extensions_T_snapshot_params', {})
T_game_2e_extensions_T_snapshot_result = TypedDict('T_game_2e_extensions_T_snapshot_result', {'game': Required['T_Game | None'], 'connection': Required["Literal['disconnected', 'legacy', 'ready']"], 'session_id': Required['str']})
T_game_2e_extensions_T_load_params = TypedDict('T_game_2e_extensions_T_load_params', {'extension_id': Required['str'], 'game_id': Required['str']})
T_game_2e_extensions_T_load_result = TypedDict('T_game_2e_extensions_T_load_result', {'handle': Required['str']})
T_game_2e_extensions_T_call_params = TypedDict('T_game_2e_extensions_T_call_params', {'handle': Required['str'], 'method': Required['str'], 'params': Required['dict[str, Any]']})
T_game_2e_extensions_T_unload_params = TypedDict('T_game_2e_extensions_T_unload_params', {'handle': Required['str']})
T_plugin_2e_config_T_get_params = TypedDict('T_plugin_2e_config_T_get_params', {'game_id': NotRequired['str']})
T_plugin_2e_config_T_get_result = TypedDict('T_plugin_2e_config_T_get_result', {'values': Required['dict[str, Any]'], 'revision': Required['int']})
T_plugin_2e_config_T_patch_params = TypedDict('T_plugin_2e_config_T_patch_params', {'fields': Required['dict[str, Any]'], 'game_id': NotRequired['str'], 'expected_revision': NotRequired['int']})
T_plugin_2e_config_T_patch_result = TypedDict('T_plugin_2e_config_T_patch_result', {'values': Required['dict[str, Any]'], 'revision': Required['int']})
T_plugin_2e_config_T_shortcuts_params = TypedDict('T_plugin_2e_config_T_shortcuts_params', {})
T_plugin_2e_session_T_snapshot_params = TypedDict('T_plugin_2e_session_T_snapshot_params', {})
T_plugin_2e_session_T_games_params = TypedDict('T_plugin_2e_session_T_games_params', {})
T_plugin_2e_ui_T_choose_5f_file_params = TypedDict('T_plugin_2e_ui_T_choose_5f_file_params', {'save': NotRequired['bool'], 'title': NotRequired['str'], 'filter': NotRequired['str']})
T_plugin_2e_tasks_T_run_params = TypedDict('T_plugin_2e_tasks_T_run_params', {'command_id': Required['str'], 'inputs': NotRequired['dict[str, Any]'], 'context': NotRequired['T_PluginCommandContext']})
T_plugin_2e_tasks_T_get_params = TypedDict('T_plugin_2e_tasks_T_get_params', {'task_id': Required['str']})
T_plugin_2e_tasks_T_cancel_params = TypedDict('T_plugin_2e_tasks_T_cancel_params', {'task_id': Required['str']})
T_capabilities_T_describe_params = TypedDict('T_capabilities_T_describe_params', {})
T_library_2e_media_2e_source_T_info_params = TypedDict('T_library_2e_media_2e_source_T_info_params', {})
T_library_2e_media_2e_source_T_info_result = TypedDict('T_library_2e_media_2e_source_T_info_result', {'id': Required['str'], 'name': Required['str']})
T_library_2e_media_2e_source_T_search_params = TypedDict('T_library_2e_media_2e_source_T_search_params', {'query': Required['str'], 'steam_id': NotRequired['str']})
T_library_2e_media_2e_source_T_fetch_params = TypedDict('T_library_2e_media_2e_source_T_fetch_params', {'external_id': Required['str']})
T_library_2e_media_2e_source_T_fetch_result = TypedDict('T_library_2e_media_2e_source_T_fetch_result', {'match': Required['T_MediaMatch'], 'items': Required['list[dict[str, Any]]'], 'linked_steam': Required['list[str]']})
T_translation_2e_schedule_T_status_params = TypedDict('T_translation_2e_schedule_T_status_params', {'provider_id': Required['str'], 'config': NotRequired['dict[str, Any]']})
T_translation_2e_schedule_T_status_result = TypedDict('T_translation_2e_schedule_T_status_result', {'provider_id': Required['str'], 'retry_after': Required['float'], 'ready': Required['bool']})
T_fonts_T_fonts_2e_catalog_params = TypedDict('T_fonts_T_fonts_2e_catalog_params', {'target_lang': Required['str']})
T_fonts_T_fonts_2e_download_params = TypedDict('T_fonts_T_fonts_2e_download_params', {'target_lang': Required['str'], 'category': NotRequired['str']})
T_fonts_T_fonts_2e_download_result = TypedDict('T_fonts_T_fonts_2e_download_result', {'id': Required['str']})
T_fonts_T_fonts_2e_cancel_params = TypedDict('T_fonts_T_fonts_2e_cancel_params', {'id': Required['str']})
T_fonts_T_fonts_2e_status_params = TypedDict('T_fonts_T_fonts_2e_status_params', {})
T_fonts_T_fonts_2e_system_params = TypedDict('T_fonts_T_fonts_2e_system_params', {})
T_fonts_T_fonts_2e_check_params = TypedDict('T_fonts_T_fonts_2e_check_params', {'target_lang': Required['str'], 'family': Required['str'], 'style': Required['str'], 'category': NotRequired['str']})
T_fonts_T_fonts_2e_check_result = TypedDict('T_fonts_T_fonts_2e_check_result', {'available': Required['bool'], 'required': Required['int'], 'missing': Required['int'], 'examples': Required['str'], 'combined_missing': NotRequired['int'], 'ready': NotRequired['bool']})
T_fonts_T_fonts_2e_preview_params = TypedDict('T_fonts_T_fonts_2e_preview_params', {'target_lang': Required['str'], 'category': Required['str'], 'text': NotRequired['str'], 'game_id': NotRequired['str'], 'font_id': NotRequired['str'], 'original': NotRequired['bool'], 'family': NotRequired['str'], 'style': NotRequired['str']})
T_fonts_T_fonts_2e_game_5f_fonts_params = TypedDict('T_fonts_T_fonts_2e_game_5f_fonts_params', {'game_id': Required['str']})
T_fonts_T_fonts_2e_classify_params = TypedDict('T_fonts_T_fonts_2e_classify_params', {'game_id': Required['str'], 'id': Required['str'], 'category': Required['str']})
T_fonts_T_plan_2e_candidates_params = TypedDict('T_fonts_T_plan_2e_candidates_params', {'text': Required['str'], 'reusable': NotRequired['bool'], 'category': Required["Literal['sans', 'serif', 'hand', 'pixel', 'fantasy', 'heavy']"], 'target_lang': Required['str'], 'reference': Required['dict[str, Any] | None'], 'original': Required['bool'], 'selected': Required['dict[str, Any] | None'], 'group': Required['list[dict[str, Any]]'], 'game_id': NotRequired['str']})
T_fonts_T_plan_2e_candidates_result = TypedDict('T_fonts_T_plan_2e_candidates_result', {'stamp': Required['str'], 'expires_at': NotRequired['float | None'], 'candidates': Required['list[T_FontDescriptor]']})
T_fonts_T_plan_2e_segments_params_T_facts = TypedDict('T_fonts_T_plan_2e_segments_params_T_facts', {'text': Required['str'], 'candidates': Required['list[T_FontDescriptor]'], 'fragments': Required['list[list[int]]'], 'coverage': Required['list[list[bool]]']})
T_fonts_T_plan_2e_segments_params = TypedDict('T_fonts_T_plan_2e_segments_params', {'stamp': Required['str'], 'facts': Required['T_fonts_T_plan_2e_segments_params_T_facts']})
T_fonts_T_plan_2e_check_5f_candidates_params = TypedDict('T_fonts_T_plan_2e_check_5f_candidates_params', {'target_lang': Required['str'], 'family': Required['str'], 'style': Required['str'], 'category': NotRequired['str']})
T_fonts_T_plan_2e_check_5f_candidates_result = TypedDict('T_fonts_T_plan_2e_check_5f_candidates_result', {'stamp': Required['str'], 'candidates': Required['list[T_FontDescriptor]'], 'text': Required['str']})
T_fonts_T_plan_2e_check_params_T_facts = TypedDict('T_fonts_T_plan_2e_check_params_T_facts', {'text': Required['str'], 'candidates': Required['list[T_FontDescriptor]'], 'coverage': Required['list[list[bool]]'], 'available': Required['bool']})
T_fonts_T_plan_2e_check_params = TypedDict('T_fonts_T_plan_2e_check_params', {'stamp': Required['str'], 'facts': Required['T_fonts_T_plan_2e_check_params_T_facts']})
T_translation_2e_presentation_T_snapshot_params = TypedDict('T_translation_2e_presentation_T_snapshot_params', {})
T_translation_2e_presentation_T_snapshot_result = TypedDict('T_translation_2e_presentation_T_snapshot_result', {'game_id': Required['str'], 'mode': Required["Literal['overlay', 'embedded']"], 'preferred_mode': Required["Literal['overlay', 'embedded']"], 'available': Required['bool'], 'switching': Required['bool'], 'error': Required['str'], 'overlay_fallback': NotRequired['bool']})
T_translation_2e_presentation_T_set_5f_mode_params = TypedDict('T_translation_2e_presentation_T_set_5f_mode_params', {'mode': Required["Literal['overlay', 'embedded']"]})
T_translation_2e_presentation_T_set_5f_mode_result = TypedDict('T_translation_2e_presentation_T_set_5f_mode_result', {'game_id': Required['str'], 'mode': Required["Literal['overlay', 'embedded']"], 'preferred_mode': Required["Literal['overlay', 'embedded']"], 'available': Required['bool'], 'switching': Required['bool'], 'error': Required['str'], 'overlay_fallback': NotRequired['bool']})
T_builtin_2e_channel_T_device_params = TypedDict('T_builtin_2e_channel_T_device_params', {})
T_builtin_2e_channel_T_effective_params = TypedDict('T_builtin_2e_channel_T_effective_params', {'config': Required['dict[str, Any]']})
T_builtin_2e_channel_T_expiry_5f_value_params = TypedDict('T_builtin_2e_channel_T_expiry_5f_value_params', {'data': Required['dict[str, Any]']})
T_builtin_2e_channel_T_client_2e_open_params = TypedDict('T_builtin_2e_channel_T_client_2e_open_params', {'config': Required['dict[str, Any]'], 'key': NotRequired['str'], 'budget': NotRequired['str'], 'official': NotRequired['bool'], 'quota_probe': NotRequired['str']})
T_builtin_2e_channel_T_client_2e_open_result = TypedDict('T_builtin_2e_channel_T_client_2e_open_result', {'client': Required['str'], 'model': Required['str'], 'api_url': Required['str']})
T_builtin_2e_channel_T_client_2e_close_params = TypedDict('T_builtin_2e_channel_T_client_2e_close_params', {'client': Required['str']})
T_builtin_2e_channel_T_client_2e_payload_params = TypedDict('T_builtin_2e_channel_T_client_2e_payload_params', {'client': Required['str'], 'request': Required['dict[str, Any]']})
T_builtin_2e_channel_T_client_2e_headers_params = TypedDict('T_builtin_2e_channel_T_client_2e_headers_params', {'client': Required['str']})
T_builtin_2e_channel_T_operation_2e_start_params = TypedDict('T_builtin_2e_channel_T_operation_2e_start_params', {'method': Required["Literal['access.trial', 'access.plus_trial', 'access.refresh', 'access.resolve', 'access.expiry', 'models', 'warmup', 'latency', 'infer']"], 'params': NotRequired['dict[str, Any]'], 'client': NotRequired['str'], 'operation': NotRequired['str']})
T_builtin_2e_channel_T_operation_2e_start_result = TypedDict('T_builtin_2e_channel_T_operation_2e_start_result', {'operation': Required['str']})
T_builtin_2e_channel_T_operation_2e_poll_params = TypedDict('T_builtin_2e_channel_T_operation_2e_poll_params', {'operation': Required['str']})
T_builtin_2e_channel_T_operation_2e_poll_result_T_error_0 = TypedDict('T_builtin_2e_channel_T_operation_2e_poll_result_T_error_0', {'code': Required['str'], 'message': Required['str'], 'details': Required['Any']})
T_builtin_2e_channel_T_operation_2e_poll_result = TypedDict('T_builtin_2e_channel_T_operation_2e_poll_result', {'done': Required['bool'], 'result': Required['Any'], 'error': Required['T_builtin_2e_channel_T_operation_2e_poll_result_T_error_0 | None']})
T_builtin_2e_channel_T_operation_2e_poll_progress_0 = TypedDict('T_builtin_2e_channel_T_operation_2e_poll_progress_0', {'text': Required['str']})
T_builtin_2e_channel_T_operation_2e_poll_progress_1 = TypedDict('T_builtin_2e_channel_T_operation_2e_poll_progress_1', {'request': Required['dict[str, Any]']})
T_builtin_2e_channel_T_operation_2e_poll_progress_2 = TypedDict('T_builtin_2e_channel_T_operation_2e_poll_progress_2', {'response': Required['str']})
T_builtin_2e_channel_T_operation_2e_cancel_params = TypedDict('T_builtin_2e_channel_T_operation_2e_cancel_params', {'operation': Required['str']})
T_builtin_2e_channel_T_budget_2e_create_params = TypedDict('T_builtin_2e_channel_T_budget_2e_create_params', {'max_requests': Required['int']})
T_builtin_2e_channel_T_budget_2e_create_result = TypedDict('T_builtin_2e_channel_T_budget_2e_create_result', {'budget': Required['str']})
T_builtin_2e_channel_T_budget_2e_status_params = TypedDict('T_builtin_2e_channel_T_budget_2e_status_params', {'budget': Required['str']})
T_builtin_2e_channel_T_budget_2e_status_result = TypedDict('T_builtin_2e_channel_T_budget_2e_status_result', {'requests': Required['int']})
T_builtin_2e_channel_T_budget_2e_close_params = TypedDict('T_builtin_2e_channel_T_budget_2e_close_params', {'budget': Required['str']})
T_builtin_2e_channel_T_quota_2e_status_params = TypedDict('T_builtin_2e_channel_T_quota_2e_status_params', {'config': Required['dict[str, Any]'], 'official': Required['bool']})
T_builtin_2e_channel_T_quota_2e_retry_params = TypedDict('T_builtin_2e_channel_T_quota_2e_retry_params', {'config': Required['dict[str, Any]'], 'official': Required['bool'], 'release': NotRequired['str']})
T_builtin_2e_channel_T_quota_2e_retry_result = TypedDict('T_builtin_2e_channel_T_quota_2e_retry_result', {'permit': Required['str']})
T_translation_2e_prefetch_T_sizes_params = TypedDict('T_translation_2e_prefetch_T_sizes_params', {'count': Required['int']})
T_translation_2e_prefetch_T_sizes_result = TypedDict('T_translation_2e_prefetch_T_sizes_result', {'batch': Required['int'], 'lookahead': Required['int']})
T_translation_2e_prefetch_T_histories_params = TypedDict('T_translation_2e_prefetch_T_histories_params', {'items': Required['list[dict[str, Any]]'], 'history': Required['list[dict[str, Any]]'], 'current': Required['list[dict[str, Any]]'], 'linear': Required['list[dict[str, Any]]'], 'branches': Required['dict[str, Any]'], 'selected': Required['int | None'], 'count': Required['int']})
T_translation_2e_prefetch_T_branch_2e_rows_params = TypedDict('T_translation_2e_prefetch_T_branch_2e_rows_params', {'snapshot': Required['dict[str, Any]'], 'capacity': Required['int'], 'menu_id': Required['str'], 'session_id': Required['str'], 'selected': Required['int | None']})
T_translation_2e_prefetch_T_branch_2e_rows_result = TypedDict('T_translation_2e_prefetch_T_branch_2e_rows_result', {'choices': Required['list[dict[str, Any]]'], 'branches': Required['list[dict[str, Any]]']})
T_translation_2e_prefetch_T_branch_2e_plan_params = TypedDict('T_translation_2e_prefetch_T_branch_2e_plan_params', {'choices': Required['list[dict[str, Any]]'], 'branches': Required['list[dict[str, Any]]'], 'capacity': Required['int'], 'count': Required['int'], 'cached': Required['list[str]'], 'inflight': Required['list[str]']})
T_translation_2e_prefetch_T_plan_params = TypedDict('T_translation_2e_prefetch_T_plan_params', {'revision': Required['str'], 'items': Required['list[dict[str, Any]]'], 'choices': Required['list[dict[str, Any]]'], 'branches': Required['list[dict[str, Any]]'], 'cached': Required['list[str]'], 'inflight': Required['list[str]'], 'count': Required['int'], 'menu_id': Required['str'], 'branch_menu_id': Required['str']})
T_translation_2e_prefetch_T_plan_result = TypedDict('T_translation_2e_prefetch_T_plan_result', {'revision': Required['str'], 'cached_ahead': Required['int'], 'items': Required['list[dict[str, Any]]']})
T_translation_2e_prefetch_T_groups_params = TypedDict('T_translation_2e_prefetch_T_groups_params', {'entries': Required['list[dict[str, Any]]'], 'paths': Required['list[list[list[Any]]]'], 'contexts': Required['list[list[dict[str, Any]]] | None'], 'histories': Required['list[list[dict[str, Any]]] | None']})
T_translation_2e_prefetch_T_branch_2e_event_params = TypedDict('T_translation_2e_prefetch_T_branch_2e_event_params', {'operation': Required["Literal['prediction', 'selection']"], 'state': Required['dict[str, Any]'], 'message': Required['dict[str, Any]']})
T_translation_2e_prefetch_T_branch_2e_event_result = TypedDict('T_translation_2e_prefetch_T_branch_2e_event_result', {'accepted': Required['bool'], 'state': Required['dict[str, Any]'], 'choice': Required['str']})
T_translation_2e_prefetch_T_route_2e_revision_params = TypedDict('T_translation_2e_prefetch_T_route_2e_revision_params', {'items': Required['list[dict[str, Any]]'], 'state': Required['dict[str, Any]']})
T_translation_2e_prefetch_T_route_2e_revisions_params = TypedDict('T_translation_2e_prefetch_T_route_2e_revisions_params', {'items': Required['list[dict[str, Any]]'], 'state': Required['dict[str, Any]']})
T_translation_2e_prefetch_T_leases_2e_invalid_params = TypedDict('T_translation_2e_prefetch_T_leases_2e_invalid_params', {'leases': Required['list[dict[str, Any]]'], 'state': Required['dict[str, Any]']})
T_translation_2e_prefetch_T_job_2e_relevant_params = TypedDict('T_translation_2e_prefetch_T_job_2e_relevant_params', {'job': Required['dict[str, Any]'], 'state': Required['dict[str, Any]']})
T_translation_2e_prefetch_T_job_2e_plan_params = TypedDict('T_translation_2e_prefetch_T_job_2e_plan_params', {'job': Required['dict[str, Any]'], 'items': Required['list[dict[str, Any]]'], 'cached': Required['list[str]'], 'cached_linear': Required['list[str]'], 'inflight': Required['list[str]'], 'relevant': Required['bool'], 'foreground_pending': Required['bool'], 'now': Required['float']})
T_translation_2e_prefetch_T_job_2e_plan_result = TypedDict('T_translation_2e_prefetch_T_job_2e_plan_result', {'action': Required["Literal['skip', 'wait', 'translate']"], 'indices': Required['list[int]'], 'owner': Required['str'], 'wait_seconds': Required['float']})
T_translation_2e_prefetch_T_execution_2e_plan_params = TypedDict('T_translation_2e_prefetch_T_execution_2e_plan_params', {'revision': Required['str'], 'items': Required['list[dict[str, Any]]'], 'cached': Required['list[str]'], 'inflight': Required['dict[str, Any]'], 'foreground': Required['bool'], 'generation': Required['int'], 'state': Required['dict[str, Any]'], 'elapsed': Required['float'], 'now': Required['float'], 'timeout': Required['float']})
T_translation_2e_prefetch_T_execution_2e_plan_result = TypedDict('T_translation_2e_prefetch_T_execution_2e_plan_result', {'revision': Required['str'], 'action': Required["Literal['wait', 'claim']"], 'indices': Required['list[int]'], 'ids': Required['list[str]'], 'seconds': Required['float'], 'extend_live': Required['bool'], 'live_timeout': Required['float'], 'result_revisions': Required['list[dict[str, Any] | None]']})
T_translation_2e_prefetch_T_completion_params = TypedDict('T_translation_2e_prefetch_T_completion_params', {'outcome': Required["Literal['committed', 'cancelled', 'empty', 'failed']"], 'closing': Required['bool'], 'foreground_pending': Required['bool']})
T_translation_2e_prefetch_T_engine_2e_begin_params = TypedDict('T_translation_2e_prefetch_T_engine_2e_begin_params', {'engine': Required['str'], 'args': Required['dict[str, Any]'], 'revision': Required['str']})
T_translation_2e_prefetch_T_engine_2e_begin_result = TypedDict('T_translation_2e_prefetch_T_engine_2e_begin_result', {'revision': Required['str'], 'done': Required['bool'], 'result': Required['Any'], 'continuation': Required['dict[str, Any]'], 'requests': Required['list[dict[str, Any]]']})
T_translation_2e_prefetch_T_engine_2e_step_params = TypedDict('T_translation_2e_prefetch_T_engine_2e_step_params', {'continuation': Required['dict[str, Any]'], 'resources': Required['dict[str, Any]']})
T_translation_2e_prefetch_T_engine_2e_step_result = TypedDict('T_translation_2e_prefetch_T_engine_2e_step_result', {'revision': Required['str'], 'done': Required['bool'], 'result': Required['Any'], 'continuation': Required['dict[str, Any]'], 'requests': Required['list[dict[str, Any]]']})
T_translation_2e_names_T_prepare_params_T_request_T_entries_item = TypedDict('T_translation_2e_names_T_prepare_params_T_request_T_entries_item', {'source': Required['str'], 'character': Required['dict[str, Any]'], 'id': NotRequired['str'], 'typography': NotRequired['dict[str, Any]'], 'token_values': NotRequired['dict[str, Any]']})
T_translation_2e_names_T_prepare_params_T_request_T_history_item = TypedDict('T_translation_2e_names_T_prepare_params_T_request_T_history_item', {'source': Required['str'], 'translation': NotRequired['str'], 'character': NotRequired['dict[str, Any]']})
T_translation_2e_names_T_prepare_params_T_request_T_histories_0_item_item = TypedDict('T_translation_2e_names_T_prepare_params_T_request_T_histories_0_item_item', {'source': Required['str'], 'translation': NotRequired['str'], 'character': NotRequired['dict[str, Any]']})
T_translation_2e_names_T_prepare_params_T_request = TypedDict('T_translation_2e_names_T_prepare_params_T_request', {'entries': Required['list[T_translation_2e_names_T_prepare_params_T_request_T_entries_item]'], 'source_lang': Required['str | None'], 'target_lang': Required['str | None'], 'game_title': Required['str'], 'history': NotRequired['list[T_translation_2e_names_T_prepare_params_T_request_T_history_item]'], 'extract_names': NotRequired['bool'], 'collect_name_translations': NotRequired['bool'], 'histories': NotRequired['list[list[T_translation_2e_names_T_prepare_params_T_request_T_histories_0_item_item]] | None'], 'entity_protocol': NotRequired["Literal['legacy', 'source-v1']"]})
T_translation_2e_names_T_prepare_params = TypedDict('T_translation_2e_names_T_prepare_params', {'characters': Required['list[dict[str, Any]]'], 'keep_original_names': Required['bool'], 'collect_name_translations': Required['bool'], 'current_count': Required['int | None'], 'request': Required['T_translation_2e_names_T_prepare_params_T_request']})
T_translation_2e_names_T_prepare_result = TypedDict('T_translation_2e_names_T_prepare_result', {'labels': Required['list[str]'], 'context': Required['str'], 'instruction': Required['str'], 'allowance': Required['int']})
T_translation_2e_names_T_parse_params_T_request_T_entries_item = TypedDict('T_translation_2e_names_T_parse_params_T_request_T_entries_item', {'source': Required['str'], 'character': Required['dict[str, Any]'], 'id': NotRequired['str'], 'typography': NotRequired['dict[str, Any]'], 'token_values': NotRequired['dict[str, Any]']})
T_translation_2e_names_T_parse_params_T_request_T_history_item = TypedDict('T_translation_2e_names_T_parse_params_T_request_T_history_item', {'source': Required['str'], 'translation': NotRequired['str'], 'character': NotRequired['dict[str, Any]']})
T_translation_2e_names_T_parse_params_T_request_T_histories_0_item_item = TypedDict('T_translation_2e_names_T_parse_params_T_request_T_histories_0_item_item', {'source': Required['str'], 'translation': NotRequired['str'], 'character': NotRequired['dict[str, Any]']})
T_translation_2e_names_T_parse_params_T_request = TypedDict('T_translation_2e_names_T_parse_params_T_request', {'entries': Required['list[T_translation_2e_names_T_parse_params_T_request_T_entries_item]'], 'source_lang': Required['str | None'], 'target_lang': Required['str | None'], 'game_title': Required['str'], 'history': NotRequired['list[T_translation_2e_names_T_parse_params_T_request_T_history_item]'], 'extract_names': NotRequired['bool'], 'collect_name_translations': NotRequired['bool'], 'histories': NotRequired['list[list[T_translation_2e_names_T_parse_params_T_request_T_histories_0_item_item]] | None'], 'entity_protocol': NotRequired["Literal['legacy', 'source-v1']"]})
T_translation_2e_names_T_parse_params = TypedDict('T_translation_2e_names_T_parse_params', {'raw': Required['str'], 'request': Required['T_translation_2e_names_T_parse_params_T_request'], 'labels': Required['list[str]']})
T_translation_2e_names_T_normalize_params_T_request_T_entries_item = TypedDict('T_translation_2e_names_T_normalize_params_T_request_T_entries_item', {'source': Required['str'], 'character': Required['dict[str, Any]'], 'id': NotRequired['str'], 'typography': NotRequired['dict[str, Any]'], 'token_values': NotRequired['dict[str, Any]']})
T_translation_2e_names_T_normalize_params_T_request_T_history_item = TypedDict('T_translation_2e_names_T_normalize_params_T_request_T_history_item', {'source': Required['str'], 'translation': NotRequired['str'], 'character': NotRequired['dict[str, Any]']})
T_translation_2e_names_T_normalize_params_T_request_T_histories_0_item_item = TypedDict('T_translation_2e_names_T_normalize_params_T_request_T_histories_0_item_item', {'source': Required['str'], 'translation': NotRequired['str'], 'character': NotRequired['dict[str, Any]']})
T_translation_2e_names_T_normalize_params_T_request = TypedDict('T_translation_2e_names_T_normalize_params_T_request', {'entries': Required['list[T_translation_2e_names_T_normalize_params_T_request_T_entries_item]'], 'source_lang': Required['str | None'], 'target_lang': Required['str | None'], 'game_title': Required['str'], 'history': NotRequired['list[T_translation_2e_names_T_normalize_params_T_request_T_history_item]'], 'extract_names': NotRequired['bool'], 'collect_name_translations': NotRequired['bool'], 'histories': NotRequired['list[list[T_translation_2e_names_T_normalize_params_T_request_T_histories_0_item_item]] | None'], 'entity_protocol': NotRequired["Literal['legacy', 'source-v1']"]})
T_translation_2e_names_T_normalize_params = TypedDict('T_translation_2e_names_T_normalize_params', {'updates': Required['list[T_NameUpdate]'], 'request': Required['T_translation_2e_names_T_normalize_params_T_request'], 'accepted': Required['list[int]']})
T_translation_2e_names_T_machine_2e_plan_params_T_entries_item = TypedDict('T_translation_2e_names_T_machine_2e_plan_params_T_entries_item', {'id': NotRequired['str'], 'source': Required['str'], 'character': Required['dict[str, Any]'], 'typography': NotRequired['dict[str, Any]'], 'token_values': NotRequired['dict[str, Any]']})
T_translation_2e_names_T_machine_2e_plan_params = TypedDict('T_translation_2e_names_T_machine_2e_plan_params', {'operation': Required["Literal['machine', 'observe', 'import_static']"], 'rows': Required['list[T_AutomaticNameRow]'], 'entries': NotRequired['list[T_translation_2e_names_T_machine_2e_plan_params_T_entries_item]'], 'updates': NotRequired['list[T_NameUpdate]'], 'snapshot': NotRequired['T_NameSnapshot'], 'target_lang': NotRequired['str'], 'collect_name_translations': NotRequired['bool'], 'items': NotRequired['list[dict[str, Any]]'], 'current': NotRequired['bool']})
T_translation_2e_names_T_machine_2e_plan_result = TypedDict('T_translation_2e_names_T_machine_2e_plan_result', {'upserts': Required['list[T_AutomaticNameRow]'], 'deletes': Required['list[str]']})
T_translation_2e_names_T_output_2e_allowance_params = TypedDict('T_translation_2e_names_T_output_2e_allowance_params', {'system_prompt': Required['str'], 'user_content': Required['str']})
T_translation_2e_names_T_prompt_2e_rules_params = TypedDict('T_translation_2e_names_T_prompt_2e_rules_params', {})
T_translation_2e_names_T_prompt_2e_rules_result = TypedDict('T_translation_2e_names_T_prompt_2e_rules_result', {'name_updates': Required['str'], 'name_extraction': Required['str'], 'name_notes': Required['str'], 'source_entity_system': NotRequired['str']})
T_translation_2e_names_T_static_2e_scan_2e_begin_params = TypedDict('T_translation_2e_names_T_static_2e_scan_2e_begin_params', {'files': Required['int']})
T_translation_2e_names_T_static_2e_scan_2e_begin_result = TypedDict('T_translation_2e_names_T_static_2e_scan_2e_begin_result', {'handle': Required['str']})
T_translation_2e_names_T_static_2e_scan_2e_append_params = TypedDict('T_translation_2e_names_T_static_2e_scan_2e_append_params', {'handle': Required['str'], 'file': Required['int'], 'name': Required['str'], 'offset': Required['int'], 'length': Required['int'], 'sha256': Required['str'], 'text': Required['str']})
T_translation_2e_names_T_static_2e_scan_2e_finish_params = TypedDict('T_translation_2e_names_T_static_2e_scan_2e_finish_params', {'handle': Required['str'], 'kind': Required["Literal['definitions', 'profiles']"]})
T_translation_2e_names_T_static_2e_scan_2e_finish_result = TypedDict('T_translation_2e_names_T_static_2e_scan_2e_finish_result', {'count': Required['int']})
T_translation_2e_names_T_static_2e_scan_2e_read_params = TypedDict('T_translation_2e_names_T_static_2e_scan_2e_read_params', {'handle': Required['str'], 'offset': Required['int'], 'max_bytes': Required['int']})
T_translation_2e_names_T_static_2e_scan_2e_read_result = TypedDict('T_translation_2e_names_T_static_2e_scan_2e_read_result', {'text': Required['str'], 'next': Required['int'], 'done': Required['bool']})
T_translation_2e_names_T_static_2e_scan_2e_close_params = TypedDict('T_translation_2e_names_T_static_2e_scan_2e_close_params', {'handle': Required['str']})
T_fonts_2e_adaptation_T_classify_params = TypedDict('T_fonts_2e_adaptation_T_classify_params', {'catalog': Required['dict[str, Any]'], 'metadata': Required['dict[str, Any]']})
T_fonts_2e_adaptation_T_records_2e_observe_params = TypedDict('T_fonts_2e_adaptation_T_records_2e_observe_params', {'catalog': Required['dict[str, Any]'], 'rows': Required['dict[str, T_FontRecord]'], 'typography': Required['dict[str, Any]'], 'sample': Required['str'], 'speaker': Required['str']})
T_fonts_2e_adaptation_T_records_2e_observe_result = TypedDict('T_fonts_2e_adaptation_T_records_2e_observe_result', {'rows': Required['dict[str, T_FontRecord]'], 'result': Required['list[str]'], 'source': NotRequired['T_FontRecord']})
T_fonts_2e_adaptation_T_records_2e_ingest_params = TypedDict('T_fonts_2e_adaptation_T_records_2e_ingest_params', {'catalog': Required['dict[str, Any]'], 'rows': Required['dict[str, T_FontRecord]'], 'id': Required['str'], 'metadata': Required['dict[str, Any]']})
T_fonts_2e_adaptation_T_records_2e_ingest_result = TypedDict('T_fonts_2e_adaptation_T_records_2e_ingest_result', {'rows': Required['dict[str, T_FontRecord]'], 'result': Required['bool'], 'source': NotRequired['T_FontRecord']})
T_fonts_2e_adaptation_T_records_2e_correct_params = TypedDict('T_fonts_2e_adaptation_T_records_2e_correct_params', {'catalog': Required['dict[str, Any]'], 'rows': Required['dict[str, T_FontRecord]'], 'id': Required['str'], 'category': Required["Literal['', 'sans', 'serif', 'hand', 'pixel', 'fantasy', 'heavy']"]})
T_fonts_2e_adaptation_T_records_2e_correct_result = TypedDict('T_fonts_2e_adaptation_T_records_2e_correct_result', {'rows': Required['dict[str, T_FontRecord]'], 'result': Required['T_FontRecord'], 'source': NotRequired['T_FontRecord']})
T_fonts_2e_adaptation_T_resources_params = TypedDict('T_fonts_2e_adaptation_T_resources_params', {'catalog': Required['dict[str, Any]'], 'operation': Required["Literal['prepare', 'download', 'presets']"], 'target_lang': NotRequired['str'], 'category': NotRequired['str'], 'identities': NotRequired['list[str]'], 'ready': NotRequired['dict[str, bool]']})
T_fonts_2e_adaptation_T_resources_result_1_item = TypedDict('T_fonts_2e_adaptation_T_resources_result_1_item', {'id': Required['str'], 'weight': Required['int']})
T_fonts_2e_adaptation_T_resources_result_2 = TypedDict('T_fonts_2e_adaptation_T_resources_result_2', {'id': Required['str'], 'language': Required['str'], 'sample': Required['str'], 'required_count': Required['int'], 'presets': Required['dict[str, Any]']})
T_fonts_2e_adaptation_T_render_2e_candidates_params = TypedDict('T_fonts_2e_adaptation_T_render_2e_candidates_params', {'catalog': Required['dict[str, Any]'], 'text': Required['str'], 'reusable': NotRequired['bool'], 'target_lang': Required['str'], 'category': Required['str'], 'ready': Required['dict[str, bool]'], 'settings': NotRequired['dict[str, Any]'], 'rows': NotRequired['list[T_FontRecord]'], 'original': NotRequired['bool'], 'reference': NotRequired['dict[str, Any] | None'], 'selected': NotRequired['dict[str, Any] | None'], 'group': NotRequired['list[dict[str, Any]]']})
T_fonts_2e_adaptation_T_render_2e_candidates_result_1 = TypedDict('T_fonts_2e_adaptation_T_render_2e_candidates_result_1', {'candidates': Required['list[T_FontDescriptor]'], 'expires_at': Required['float | None']})
T_fonts_2e_adaptation_T_render_2e_segments_params = TypedDict('T_fonts_2e_adaptation_T_render_2e_segments_params', {'text': Required['str'], 'candidates': Required['list[T_FontDescriptor]'], 'fragments': Required['list[list[int]]'], 'coverage': Required['list[list[bool]]']})
T_fonts_2e_adaptation_T_presentation_2e_candidates_params = TypedDict('T_fonts_2e_adaptation_T_presentation_2e_candidates_params', {'catalog': Required['dict[str, Any]'], 'config': Required['dict[str, Any]'], 'ready': Required['dict[str, bool]']})
T_fonts_2e_adaptation_T_render_2e_check_params = TypedDict('T_fonts_2e_adaptation_T_render_2e_check_params', {'text': Required['str'], 'candidates': Required['list[T_FontDescriptor]'], 'coverage': Required['list[list[bool]]'], 'available': Required['bool']})
T_presentation_2e_embedded_T_snapshot_params = TypedDict('T_presentation_2e_embedded_T_snapshot_params', {})
T_presentation_2e_embedded_T_receive_params = TypedDict('T_presentation_2e_embedded_T_receive_params', {'message': Required['dict[str, Any]']})
T_presentation_2e_embedded_T_refresh_params = TypedDict('T_presentation_2e_embedded_T_refresh_params', {'invalidate_ui': NotRequired['bool'], 'page': NotRequired['T_PageSnapshot']})
T_presentation_2e_embedded_T_refresh_5f_fonts_params = TypedDict('T_presentation_2e_embedded_T_refresh_5f_fonts_params', {})
T_presentation_2e_embedded_T_operation_2e_start_params = TypedDict('T_presentation_2e_embedded_T_operation_2e_start_params', {'action': Required["Literal['mode', 'invalidate', 'reset']"], 'mode': NotRequired["Literal['overlay', 'embedded']"], 'remember': NotRequired['bool'], 'restore': NotRequired['bool'], 'notify': NotRequired['bool']})
T_presentation_2e_embedded_T_operation_2e_start_result = TypedDict('T_presentation_2e_embedded_T_operation_2e_start_result', {'id': Required['str'], 'generation': Required['int']})
T_presentation_2e_embedded_T_operation_2e_poll_params = TypedDict('T_presentation_2e_embedded_T_operation_2e_poll_params', {'id': Required['str'], 'generation': Required['int']})
T_presentation_2e_embedded_T_operation_2e_poll_result_T_error_0 = TypedDict('T_presentation_2e_embedded_T_operation_2e_poll_result_T_error_0', {'code': Required['str'], 'message': Required['str'], 'details': Required['Any']})
T_presentation_2e_embedded_T_operation_2e_poll_result = TypedDict('T_presentation_2e_embedded_T_operation_2e_poll_result', {'done': Required['bool'], 'result': Required['T_EmbeddedPresentationState | None'], 'error': Required['T_presentation_2e_embedded_T_operation_2e_poll_result_T_error_0 | None']})
T_presentation_2e_embedded_T_operation_2e_cancel_params = TypedDict('T_presentation_2e_embedded_T_operation_2e_cancel_params', {'id': Required['str'], 'generation': Required['int']})
T_presentation_2e_host_T_selected_params = TypedDict('T_presentation_2e_host_T_selected_params', {})
T_presentation_2e_host_T_preference_params = TypedDict('T_presentation_2e_host_T_preference_params', {'game_id': Required['str']})
T_presentation_2e_host_T_send_params = TypedDict('T_presentation_2e_host_T_send_params', {'scope': Required['T_PresentationScope'], 'command': Required["Literal['presentation']"], 'payload': Required['dict[str, Any]']})
T_presentation_2e_host_T_save_params = TypedDict('T_presentation_2e_host_T_save_params', {'scope': Required['T_PresentationScope'], 'game_id': Required['str'], 'mode': Required["Literal['overlay', 'embedded']"]})
T_presentation_2e_host_T_changed_params = TypedDict('T_presentation_2e_host_T_changed_params', {'scope': Required['T_PresentationScope'], 'state': Required['T_EmbeddedPresentationState'], 'fallback_texts': NotRequired['list[str]'], 'state_version': NotRequired['int']})
T_presentation_2e_host_T_interfaces_params = TypedDict('T_presentation_2e_host_T_interfaces_params', {'scope': Required['T_PresentationScope'], 'game_id': Required['str'], 'sources': Required['list[str]']})
T_presentation_2e_host_T_current_params = TypedDict('T_presentation_2e_host_T_current_params', {'scope': Required['T_PresentationScope']})
T_presentation_2e_host_T_fonts_params = TypedDict('T_presentation_2e_host_T_fonts_params', {'scope': Required['T_PresentationScope'], 'text': Required['str'], 'default_plan': NotRequired['bool']})
T_presentation_2e_host_T_font_5f_styles_params = TypedDict('T_presentation_2e_host_T_font_5f_styles_params', {'scope': Required['T_PresentationScope']})
T_presentation_2e_host_T_font_5f_styles_result = TypedDict('T_presentation_2e_host_T_font_5f_styles_result', {'target_lang': Required['str'], 'fonts': Required['dict[str, list[dict[str, Any]]]']})
T_presentation_2e_host_T_prepared_params = TypedDict('T_presentation_2e_host_T_prepared_params', {'scope': Required['T_PresentationScope']})
T_presentation_2e_host_T_prepared_result_0_T_units_item_T_speaker = TypedDict('T_presentation_2e_host_T_prepared_result_0_T_units_item_T_speaker', {'source': Required['str'], 'character_id': Required['str'], 'translation': Required['str']})
T_presentation_2e_host_T_prepared_result_0_T_units_item = TypedDict('T_presentation_2e_host_T_prepared_result_0_T_units_item', {'node_id': Required['str'], 'source': Required['str'], 'translation': Required['str'], 'location': NotRequired['dict[str, Any]'], 'speaker': NotRequired['T_presentation_2e_host_T_prepared_result_0_T_units_item_T_speaker']})
T_presentation_2e_host_T_prepared_result_0 = TypedDict('T_presentation_2e_host_T_prepared_result_0', {'state_version': Required['int'], 'units': Required['list[T_presentation_2e_host_T_prepared_result_0_T_units_item]']})
T_presentation_2e_host_T_speakers_params_T_units_item = TypedDict('T_presentation_2e_host_T_speakers_params_T_units_item', {'source': Required['str'], 'character_id': NotRequired['str']})
T_presentation_2e_host_T_speakers_params = TypedDict('T_presentation_2e_host_T_speakers_params', {'scope': Required['T_PresentationScope'], 'units': Required['list[T_presentation_2e_host_T_speakers_params_T_units_item]']})
T_presentation_2e_host_T_interfaces_5f_typed_params = TypedDict('T_presentation_2e_host_T_interfaces_5f_typed_params', {'game_id': Required['str'], 'entries': Required['list[T_TypedInterfaceEntry]'], 'scope': Required['T_PresentationScope'], 'cached_only': NotRequired['bool'], 'visible': NotRequired['bool']})
T_presentation_2e_host_T_current_5f_bound_params = TypedDict('T_presentation_2e_host_T_current_5f_bound_params', {'scope': Required['T_PresentationScope']})
T_presentation_2e_host_T_page_params = TypedDict('T_presentation_2e_host_T_page_params', {'scope': Required['T_PresentationScope']})
T_presentation_2e_host_T_render_5f_cache_params = TypedDict('T_presentation_2e_host_T_render_5f_cache_params', {'scope': Required['T_PresentationScope'], 'known_revision': NotRequired['int']})
T_presentation_2e_host_T_render_5f_cache_result = TypedDict('T_presentation_2e_host_T_render_5f_cache_result', {'ready': Required['bool'], 'revision': Required['int'], 'game_id': Required['str'], 'target_lang': Required['str'], 'graph_id': Required['str'], 'units': Required['list[dict[str, Any]]'], 'delta': NotRequired['bool'], 'removed': NotRequired['list[list[str]]'], 'render_scope_epoch': NotRequired['int'], 'persistent_scope': NotRequired['list[str]']})
T_engines_2e_fes_2e_capture_T_classify_params_T_script = TypedDict('T_engines_2e_fes_2e_capture_T_classify_params_T_script', {'macros': Required['dict[str, Any]'], 'labels': Required['dict[str, list[str]]'], 'subcommands': Required['list[list[str]]']})
T_engines_2e_fes_2e_capture_T_classify_params_T_buttons_item = TypedDict('T_engines_2e_fes_2e_capture_T_classify_params_T_buttons_item', {'button': Required['str'], 'object_index': Required['int']})
T_engines_2e_fes_2e_capture_T_classify_params = TypedDict('T_engines_2e_fes_2e_capture_T_classify_params', {'revision': Required['str'], 'script': Required['T_engines_2e_fes_2e_capture_T_classify_params_T_script'], 'buttons': Required['list[T_engines_2e_fes_2e_capture_T_classify_params_T_buttons_item]'], 'variables': Required['dict[str, Any]'], 'local_variables': Required['dict[str, Any]']})
T_engines_2e_fes_2e_capture_T_classify_result_T_buttons_item = TypedDict('T_engines_2e_fes_2e_capture_T_classify_result_T_buttons_item', {'button': Required['str'], 'object_index': Required['int'], 'classification': Required["Literal['story', 'system', 'unknown']"], 'stop_reason': Required['str']})
T_engines_2e_fes_2e_capture_T_classify_result = TypedDict('T_engines_2e_fes_2e_capture_T_classify_result', {'revision': Required['str'], 'buttons': Required['list[T_engines_2e_fes_2e_capture_T_classify_result_T_buttons_item]']})
T_membership_2e_features_T_check_params = TypedDict('T_membership_2e_features_T_check_params', {'config': Required['dict[str, Any]']})
T_membership_2e_features_T_check_result = TypedDict('T_membership_2e_features_T_check_result', {'enforced': Required['bool'], 'features': Required['list[str]'], 'plan': Required['str'], 'required_plans': Required['dict[str, str]'], 'valid_for': NotRequired['float']})
T_membership_2e_features_T_status_params = TypedDict('T_membership_2e_features_T_status_params', {})
T_membership_2e_features_T_status_result = TypedDict('T_membership_2e_features_T_status_result', {'enforced': Required['bool']})
T_engines_2e_packet_event = TypedDict('T_engines_2e_packet_event', {'handle': Required['str'], 'packet': Required['dict[str, Any]']})
T_settings_2e_changed_event = TypedDict('T_settings_2e_changed_event', {'fields': Required['dict[str, Any]'], 'revision': Required['int']})
T_session_2e_selected_event = TypedDict('T_session_2e_selected_event', {'game_id': Required['str']})
T_session_2e_status_event = TypedDict('T_session_2e_status_event', {'key': Required['str'], 'params': Required['dict[str, Any]']})
T_session_2e_message_event = TypedDict('T_session_2e_message_event', {'message': Required['dict[str, Any]']})
T_translation_2e_display_event = TypedDict('T_translation_2e_display_event', {'text': Required['str'], 'is_status': NotRequired['bool'], 'is_partial': NotRequired['bool'], 'diagnostic': NotRequired['dict[str, Any]'], 'page': NotRequired['T_PageSnapshot']})
T_workflow_2e_task_event = TypedDict('T_workflow_2e_task_event', {'active': Required['bool']})
T_session_2e_invalidating_event = TypedDict('T_session_2e_invalidating_event', {})
T_session_2e_exited_event = TypedDict('T_session_2e_exited_event', {})
T_session_2e_overlay_event = TypedDict('T_session_2e_overlay_event', {})
T_session_2e_overlay_5f_context_event = TypedDict('T_session_2e_overlay_5f_context_event', {})
T_translation_2e_texts_event_T_invalidate_5f_ui = TypedDict('T_translation_2e_texts_event_T_invalidate_5f_ui', {'game_ids': Required['list[str]'], 'target_lang': Required['str | None']})
T_translation_2e_texts_event = TypedDict('T_translation_2e_texts_event', {'invalidate_ui': NotRequired['T_translation_2e_texts_event_T_invalidate_5f_ui']})
T_overlay_2e_content_event = TypedDict('T_overlay_2e_content_event', {'content': Required['dict[str, Any]'], 'scope': Required['list[str]']})
T_overlay_2e_disconnected_event = TypedDict('T_overlay_2e_disconnected_event', {})
T_ocr_2e_texts_event = TypedDict('T_ocr_2e_texts_event', {})
T_ocr_2e_state_event = TypedDict('T_ocr_2e_state_event', {'active': Required['bool'], 'owns_pane': Required['bool']})
T_kernel_2e_scope_5f_stopped_event = TypedDict('T_kernel_2e_scope_5f_stopped_event', {'plugin_id': Required['str'], 'generation': Required['int']})
T_engines_2e_adapter_2e_packet_event = TypedDict('T_engines_2e_adapter_2e_packet_event', {'handle': Required['str'], 'packet': Required['dict[str, Any]']})
T_records_2e_changed_event = TypedDict('T_records_2e_changed_event', {'game_id': Required['str']})
T_game_2e_extensions_2e_changed_event = TypedDict('T_game_2e_extensions_2e_changed_event', {'game': Required['T_Game | None'], 'connection': Required["Literal['disconnected', 'legacy', 'ready']"], 'session_id': Required['str']})
T_game_2e_extensions_2e_event_event = TypedDict('T_game_2e_extensions_2e_event_event', {'plugin_id': Required['str'], 'handle': Required['str'], 'name': Required['str'], 'payload': Required['dict[str, Any]']})
T_services_2e_providers_5f_changed_event = TypedDict('T_services_2e_providers_5f_changed_event', {'service': Required['str'], 'providers': Required['list[str]']})
T_plugin_2e_config_2e_changed_event = TypedDict('T_plugin_2e_config_2e_changed_event', {'plugin_id': Required['str'], 'game_id': Required['str'], 'revision': Required['int']})
T_session_2e_text_event = TypedDict('T_session_2e_text_event', {'game_id': Required['str'], 'session_id': Required['str'], 'display_id': Required['str'], 'sequence': Required['int'], 'source': Required['str'], 'translation': Required['str'], 'speaker': Required['str'], 'kind': Required["Literal['dialogue', 'screen']"], 'state': Required["Literal['pending', 'partial', 'complete', 'failed', 'cleared']"], 'reason': Required["Literal['advance', 'update', 'refresh', 'clear']"], 'choices': Required['list[str]'], 'target_lang': Required['str'], 'origin': NotRequired["Literal['game', 'cache', 'translation', 'stream', 'refresh']"]})
T_plugin_2e_task_2e_changed_event = TypedDict('T_plugin_2e_task_2e_changed_event', {'plugin_id': Required['str'], 'task': Required['dict[str, Any]']})
T_overlay_2e_connection_event = TypedDict('T_overlay_2e_connection_event', {'connected': Required['bool']})
T_fonts_2e_changed_event = TypedDict('T_fonts_2e_changed_event', {'game_id': Required['str']})
T_translation_2e_presentation_2e_changed_event = TypedDict('T_translation_2e_presentation_2e_changed_event', {'game_id': Required['str'], 'mode': Required["Literal['overlay', 'embedded']"], 'preferred_mode': Required["Literal['overlay', 'embedded']"], 'available': Required['bool'], 'switching': Required['bool'], 'error': Required['str'], 'overlay_fallback': NotRequired['bool']})
T_builtin_2e_quota_2e_changed_event = TypedDict('T_builtin_2e_quota_2e_changed_event', {})

class T_library(Protocol):
    service: str
    def providers(self) -> list[str]: ...
    @overload
    def call(self, method: Literal['games.media.list'], params: T_library_T_games_2e_media_2e_list_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_LibraryMedia: ...
    @overload
    def call(self, method: Literal['games.media.refresh'], params: T_library_T_games_2e_media_2e_refresh_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_library_T_games_2e_media_2e_refresh_result: ...
    @overload
    def call(self, method: Literal['games.media.search'], params: T_library_T_games_2e_media_2e_search_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_library_T_games_2e_media_2e_search_result: ...
    @overload
    def call(self, method: Literal['games.media.bind'], params: T_library_T_games_2e_media_2e_bind_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_library_T_games_2e_media_2e_bind_result: ...
    @overload
    def call(self, method: Literal['games.media.image'], params: T_library_T_games_2e_media_2e_image_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_MediaImage: ...
    @overload
    def call(self, method: Literal['games.media.select'], params: T_library_T_games_2e_media_2e_select_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_library_T_games_2e_media_2e_select_result: ...
    @overload
    def call(self, method: Literal['games.list'], params: T_library_T_games_2e_list_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[T_SavedGame]: ...
    @overload
    def call(self, method: Literal['games.library'], params: T_library_T_games_2e_library_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[T_LibraryGame]: ...
    @overload
    def call(self, method: Literal['games.add'], params: T_library_T_games_2e_add_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_LibraryAddResult: ...
    @overload
    def call(self, method: Literal['games.scan_start'], params: T_library_T_games_2e_scan_5f_start_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_LibraryScan: ...
    @overload
    def call(self, method: Literal['games.scan_status'], params: T_library_T_games_2e_scan_5f_status_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_LibraryScan: ...
    @overload
    def call(self, method: Literal['games.scan_cancel'], params: T_library_T_games_2e_scan_5f_cancel_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_LibraryScan: ...
    @overload
    def call(self, method: Literal['games.rename'], params: T_library_T_games_2e_rename_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_library_T_games_2e_rename_result: ...
    @overload
    def call(self, method: Literal['games.activate'], params: T_library_T_games_2e_activate_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_Game: ...
    @overload
    def call(self, method: Literal['games.launch'], params: T_library_T_games_2e_launch_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_library_T_games_2e_launch_result: ...
    @overload
    def call(self, method: Literal['games.cover'], params: T_library_T_games_2e_cover_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_library_T_games_2e_cover_result: ...
    @overload
    def call(self, method: Literal['games.set_cover'], params: T_library_T_games_2e_set_5f_cover_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_library_T_games_2e_set_5f_cover_result: ...
    @overload
    def call(self, method: Literal['games.directory'], params: T_library_T_games_2e_directory_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> str: ...
    @overload
    def call(self, method: Literal['games.delete'], params: T_library_T_games_2e_delete_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['games.delete_all'], params: T_library_T_games_2e_delete_5f_all_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['games.works'], params: T_library_T_games_2e_works_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[T_LibraryWork]: ...
    @overload
    def call(self, method: Literal['games.details'], params: T_library_T_games_2e_details_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_GameDetails: ...
    @overload
    def call(self, method: Literal['games.details.update'], params: T_library_T_games_2e_details_2e_update_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_library_T_games_2e_details_2e_update_result: ...
    @overload
    def call(self, method: Literal['games.versions.link'], params: T_library_T_games_2e_versions_2e_link_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_library_T_games_2e_versions_2e_link_result: ...
    @overload
    def call(self, method: Literal['games.versions.unlink'], params: T_library_T_games_2e_versions_2e_unlink_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_library_T_games_2e_versions_2e_unlink_result: ...
    @overload
    def call(self, method: Literal['games.versions.update'], params: T_library_T_games_2e_versions_2e_update_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_library_T_games_2e_versions_2e_update_result: ...
    @overload
    def call(self, method: Literal['games.playtime'], params: T_library_T_games_2e_playtime_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_Playtime: ...
    @overload
    def call(self, method: Literal['games.works.media'], params: T_library_T_games_2e_works_2e_media_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_LibraryMedia: ...
    @overload
    def call(self, method: Literal['games.works.delete'], params: T_library_T_games_2e_works_2e_delete_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_library_T_games_2e_works_2e_delete_result: ...
    @overload
    def call(self, method: Literal['games.media.delete'], params: T_library_T_games_2e_media_2e_delete_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_library_T_games_2e_media_2e_delete_result: ...
    @overload
    def call(self, method: Literal['games.media.providers'], params: T_library_T_games_2e_media_2e_providers_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[T_library_T_games_2e_media_2e_providers_result_item]: ...
    @overload
    def call(self, method: Literal['games.statistics'], params: T_library_T_games_2e_statistics_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_library_T_games_2e_statistics_result: ...
    @overload
    def call(self, method: Literal['games.media.reorder'], params: T_library_T_games_2e_media_2e_reorder_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['games.cleanup_status'], params: T_library_T_games_2e_cleanup_5f_status_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_CleanupProgress | None: ...

class T_application(Protocol):
    service: str
    def providers(self) -> list[str]: ...
    @overload
    def call(self, method: Literal['state.get'], params: T_application_T_state_2e_get_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_InitialState: ...
    @overload
    def call(self, method: Literal['updates.check'], params: T_application_T_updates_2e_check_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_UpdateInfo: ...
    @overload
    def call(self, method: Literal['instance.prepare'], params: T_application_T_instance_2e_prepare_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_application_T_instance_2e_prepare_result: ...
    @overload
    def call(self, method: Literal['session.restore'], params: T_application_T_session_2e_restore_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_WorkbenchView | None: ...
    @overload
    def call(self, method: Literal['diagnostics.snapshot'], params: T_application_T_diagnostics_2e_snapshot_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> dict[str, Any]: ...

class T_settings(Protocol):
    service: str
    def providers(self) -> list[str]: ...
    @overload
    def call(self, method: Literal['settings.get'], params: T_settings_T_settings_2e_get_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_SettingsSnapshot: ...
    @overload
    def call(self, method: Literal['settings.patch'], params: T_settings_T_settings_2e_patch_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_SettingsSnapshot: ...
    @overload
    def call(self, method: Literal['locale.get'], params: T_settings_T_locale_2e_get_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_settings_T_locale_2e_get_result: ...

class T_texts(Protocol):
    service: str
    def providers(self) -> list[str]: ...
    @overload
    def call(self, method: Literal['texts.query'], params: T_texts_T_texts_2e_query_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_TextPage: ...
    @overload
    def call(self, method: Literal['texts.save'], params: T_texts_T_texts_2e_save_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_TextEntry: ...
    @overload
    def call(self, method: Literal['texts.interface_name'], params: T_texts_T_texts_2e_interface_5f_name_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_TextEntry: ...
    @overload
    def call(self, method: Literal['texts.move_to_names'], params: T_texts_T_texts_2e_move_5f_to_5f_names_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_texts_T_texts_2e_move_5f_to_5f_names_result: ...
    @overload
    def call(self, method: Literal['texts.scope'], params: T_texts_T_texts_2e_scope_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_Scope: ...
    @overload
    def call(self, method: Literal['texts.clear'], params: T_texts_T_texts_2e_clear_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['characters.list'], params: T_texts_T_characters_2e_list_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[T_Character]: ...
    @overload
    def call(self, method: Literal['characters.update'], params: T_texts_T_characters_2e_update_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['characters.add'], params: T_texts_T_characters_2e_add_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['texts.retranslate'], params: T_texts_T_texts_2e_retranslate_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_TextEntry: ...
    @overload
    def call(self, method: Literal['characters.delete'], params: T_texts_T_characters_2e_delete_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['texts.delete'], params: T_texts_T_texts_2e_delete_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...

class T_translation(Protocol):
    service: str
    def providers(self) -> list[str]: ...
    @overload
    def call(self, method: Literal['translation.providers'], params: T_translation_T_translation_2e_providers_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[T_Provider]: ...
    @overload
    def call(self, method: Literal['translation.retranslate'], params: T_translation_T_translation_2e_retranslate_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_OcrState | None: ...
    @overload
    def call(self, method: Literal['translation.models'], params: T_translation_T_translation_2e_models_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[str]: ...
    @overload
    def call(self, method: Literal['translation.test'], params: T_translation_T_translation_2e_test_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_translation_T_translation_2e_test_result: ...
    @overload
    def call(self, method: Literal['translation.configure'], params: T_translation_T_translation_2e_configure_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_SettingsSnapshot: ...
    @overload
    def call(self, method: Literal['translation.trial'], params: T_translation_T_translation_2e_trial_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_SettingsSnapshot: ...
    @overload
    def call(self, method: Literal['translation.plus_trial'], params: T_translation_T_translation_2e_plus_5f_trial_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_translation_T_translation_2e_plus_5f_trial_result: ...
    @overload
    def call(self, method: Literal['translation.expiry'], params: T_translation_T_translation_2e_expiry_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_translation_T_translation_2e_expiry_result: ...
    @overload
    def call(self, method: Literal['translation.key_info'], params: T_translation_T_translation_2e_key_5f_info_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_BuiltinKeyInfo: ...
    @overload
    def call(self, method: Literal['translation.daily_quota.status'], params: T_translation_T_translation_2e_daily_5f_quota_2e_status_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_DailyQuotaState: ...
    @overload
    def call(self, method: Literal['translation.daily_quota.retry'], params: T_translation_T_translation_2e_daily_5f_quota_2e_retry_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_DailyQuotaState: ...

class T_tasks(Protocol):
    service: str
    def providers(self) -> list[str]: ...
    @overload
    def call(self, method: Literal['tasks.start'], params: T_tasks_T_tasks_2e_start_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_Task: ...
    @overload
    def call(self, method: Literal['tasks.get'], params: T_tasks_T_tasks_2e_get_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_Task: ...
    @overload
    def call(self, method: Literal['tasks.cancel'], params: T_tasks_T_tasks_2e_cancel_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_Task: ...
    @overload
    def call(self, method: Literal['tasks.failures'], params: T_tasks_T_tasks_2e_failures_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_tasks_T_tasks_2e_failures_result: ...
    @overload
    def call(self, method: Literal['plugin_call'], params: T_tasks_T_plugin_5f_call_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> Any: ...

class T_plugins(Protocol):
    service: str
    def providers(self) -> list[str]: ...
    @overload
    def call(self, method: Literal['plugins.web_call'], params: T_plugins_T_plugins_2e_web_5f_call_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> Any: ...
    @overload
    def call(self, method: Literal['plugins.examples'], params: T_plugins_T_plugins_2e_examples_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[T_PluginExample]: ...
    @overload
    def call(self, method: Literal['plugins.install_example'], params: T_plugins_T_plugins_2e_install_5f_example_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[T_Plugin]: ...
    @overload
    def call(self, method: Literal['plugins.page_open'], params: T_plugins_T_plugins_2e_page_5f_open_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_plugins_T_plugins_2e_page_5f_open_result: ...
    @overload
    def call(self, method: Literal['plugins.page_close'], params: T_plugins_T_plugins_2e_page_5f_close_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...

class T_overlay(Protocol):
    service: str
    def providers(self) -> list[str]: ...
    @overload
    def call(self, method: Literal['overlay.toggle'], params: T_overlay_T_overlay_2e_toggle_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_overlay_T_overlay_2e_toggle_result: ...
    @overload
    def call(self, method: Literal['overlay.reset'], params: T_overlay_T_overlay_2e_reset_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['overlay.shortcut'], params: T_overlay_T_overlay_2e_shortcut_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_ShortcutResult: ...
    @overload
    def call(self, method: Literal['overlay.interaction'], params: T_overlay_T_overlay_2e_interaction_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_OverlayInteraction: ...
    @overload
    def call(self, method: Literal['shortcuts.invoke'], params: T_overlay_T_shortcuts_2e_invoke_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_ShortcutResult: ...
    @overload
    def call(self, method: Literal['snapshot'], params: T_overlay_T_snapshot_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_overlay_T_snapshot_result: ...
    @overload
    def call(self, method: Literal['ensure'], params: T_overlay_T_ensure_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['show'], params: T_overlay_T_show_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> dict[str, Any]: ...
    @overload
    def call(self, method: Literal['sync_game'], params: T_overlay_T_sync_5f_game_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['flush'], params: T_overlay_T_flush_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['notify'], params: T_overlay_T_notify_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['command'], params: T_overlay_T_command_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> Any: ...

class T_workbench(Protocol):
    service: str
    def providers(self) -> list[str]: ...
    @overload
    def call(self, method: Literal['changes.preview'], params: T_workbench_T_changes_2e_preview_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_ChangePreview: ...
    @overload
    def call(self, method: Literal['changes.commit'], params: T_workbench_T_changes_2e_commit_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_workbench_T_changes_2e_commit_result: ...
    @overload
    def call(self, method: Literal['scope'], params: T_workbench_T_scope_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_Scope: ...
    @overload
    def call(self, method: Literal['invalidate'], params: T_workbench_T_invalidate_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['refresh'], params: T_workbench_T_refresh_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['cancel_requests'], params: T_workbench_T_cancel_5f_requests_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['preview'], params: T_workbench_T_preview_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> Any: ...
    @overload
    def call(self, method: Literal['commit'], params: T_workbench_T_commit_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_workbench_T_commit_result: ...
    @overload
    def call(self, method: Literal['failures.clear'], params: T_workbench_T_failures_2e_clear_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['command.texts.open'], params: T_workbench_T_command_2e_texts_2e_open_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_workbench_T_command_2e_texts_2e_open_result: ...
    @overload
    def call(self, method: Literal['command.texts.read'], params: T_workbench_T_command_2e_texts_2e_read_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[T_PluginTextEntry]: ...
    @overload
    def call(self, method: Literal['command.texts.close'], params: T_workbench_T_command_2e_texts_2e_close_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['command.translations.apply'], params: T_workbench_T_command_2e_translations_2e_apply_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_workbench_T_command_2e_translations_2e_apply_result: ...

class T_ocr(Protocol):
    service: str
    def providers(self) -> list[str]: ...
    @overload
    def call(self, method: Literal['ocr.status'], params: T_ocr_T_ocr_2e_status_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_OcrState: ...
    @overload
    def call(self, method: Literal['ocr.start'], params: T_ocr_T_ocr_2e_start_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_OcrState: ...
    @overload
    def call(self, method: Literal['ocr.control'], params: T_ocr_T_ocr_2e_control_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_OcrState: ...
    @overload
    def call(self, method: Literal['ocr.models'], params: T_ocr_T_ocr_2e_models_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_OcrState: ...
    @overload
    def call(self, method: Literal['ocr.preview.input'], params: T_ocr_T_ocr_2e_preview_2e_input_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_OcrPreview: ...
    @overload
    def call(self, method: Literal['ocr.preview.status'], params: T_ocr_T_ocr_2e_preview_2e_status_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_OcrPreview: ...
    @overload
    def call(self, method: Literal['ocr.preview.process'], params: T_ocr_T_ocr_2e_preview_2e_process_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_OcrPreview: ...
    @overload
    def call(self, method: Literal['ocr.preview.recognize'], params: T_ocr_T_ocr_2e_preview_2e_recognize_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_OcrPreview: ...
    @overload
    def call(self, method: Literal['ocr.preview.translate'], params: T_ocr_T_ocr_2e_preview_2e_translate_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_OcrPreview: ...
    @overload
    def call(self, method: Literal['ocr.preview.cancel'], params: T_ocr_T_ocr_2e_preview_2e_cancel_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_OcrPreview: ...
    @overload
    def call(self, method: Literal['ocr.preview.clear'], params: T_ocr_T_ocr_2e_preview_2e_clear_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_OcrPreview: ...
    @overload
    def call(self, method: Literal['ocr.vision_models'], params: T_ocr_T_ocr_2e_vision_5f_models_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[str]: ...
    @overload
    def call(self, method: Literal['update_entry'], params: T_ocr_T_update_5f_entry_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['region'], params: dict[str, Any] = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> Any: ...
    @overload
    def call(self, method: Literal['capture_error'], params: dict[str, Any] = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> Any: ...
    @overload
    def call(self, method: Literal['frame'], params: dict[str, Any] = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> Any: ...
    @overload
    def call(self, method: Literal['invalidate_frame'], params: dict[str, Any] = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> Any: ...
    @overload
    def call(self, method: Literal['ocr.result'], params: T_ocr_T_ocr_2e_result_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_OcrResult: ...

class T_storage_2e_database(Protocol):
    service: str
    def providers(self) -> list[str]: ...
    @overload
    def call(self, method: Literal['open'], params: T_storage_2e_database_T_open_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_storage_2e_database_T_open_result: ...
    @overload
    def call(self, method: Literal['execute'], params: T_storage_2e_database_T_execute_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_storage_2e_database_T_execute_result: ...
    @overload
    def call(self, method: Literal['fetch'], params: T_storage_2e_database_T_fetch_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_storage_2e_database_T_fetch_result: ...
    @overload
    def call(self, method: Literal['backup'], params: T_storage_2e_database_T_backup_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['commit'], params: T_storage_2e_database_T_commit_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['rollback'], params: T_storage_2e_database_T_rollback_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['close'], params: T_storage_2e_database_T_close_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['snapshot.open'], params: T_storage_2e_database_T_snapshot_2e_open_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_storage_2e_database_T_snapshot_2e_open_result: ...
    @overload
    def call(self, method: Literal['snapshot.read'], params: T_storage_2e_database_T_snapshot_2e_read_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[list[Any]]: ...
    @overload
    def call(self, method: Literal['snapshot.close'], params: T_storage_2e_database_T_snapshot_2e_close_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['import.begin'], params: T_storage_2e_database_T_import_2e_begin_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_storage_2e_database_T_import_2e_begin_result: ...
    @overload
    def call(self, method: Literal['import.write'], params: T_storage_2e_database_T_import_2e_write_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['import.commit'], params: T_storage_2e_database_T_import_2e_commit_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_storage_2e_database_T_import_2e_commit_result: ...
    @overload
    def call(self, method: Literal['import.abort'], params: T_storage_2e_database_T_import_2e_abort_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['cursor.close'], params: T_storage_2e_database_T_cursor_2e_close_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...

class T_kernel_2e_resources(Protocol):
    service: str
    def providers(self) -> list[str]: ...
    @overload
    def call(self, method: Literal['create'], params: T_kernel_2e_resources_T_create_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_kernel_2e_resources_T_create_result: ...
    @overload
    def call(self, method: Literal['read'], params: T_kernel_2e_resources_T_read_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_kernel_2e_resources_T_read_result: ...
    @overload
    def call(self, method: Literal['release'], params: T_kernel_2e_resources_T_release_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...

class T_ocr_2e_recognition(Protocol):
    service: str
    def providers(self) -> list[str]: ...
    @overload
    def call(self, method: Literal['recognize'], params: T_ocr_2e_recognition_T_recognize_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[dict[str, Any]], object] | None = ...) -> T_ocr_2e_recognition_T_recognize_result: ...
    @overload
    def call(self, method: Literal['models'], params: T_ocr_2e_recognition_T_models_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[str]: ...

class T_store_2e_texts(Protocol):
    service: str
    def providers(self) -> list[str]: ...
    @overload
    def call(self, method: Literal['texts.get'], params: T_store_2e_texts_T_texts_2e_get_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> str | None: ...
    @overload
    def call(self, method: Literal['texts.get_entry'], params: T_store_2e_texts_T_texts_2e_get_5f_entry_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_RepositoryEntry | None: ...
    @overload
    def call(self, method: Literal['texts.entry_version'], params: T_store_2e_texts_T_texts_2e_entry_5f_version_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> str | None: ...
    @overload
    def call(self, method: Literal['texts.has_translation_or_manual'], params: T_store_2e_texts_T_texts_2e_has_5f_translation_5f_or_5f_manual_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> bool: ...
    @overload
    def call(self, method: Literal['texts.is_empty'], params: T_store_2e_texts_T_texts_2e_is_5f_empty_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> bool: ...
    @overload
    def call(self, method: Literal['texts.has_manual_translation'], params: T_store_2e_texts_T_texts_2e_has_5f_manual_5f_translation_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> bool: ...
    @overload
    def call(self, method: Literal['texts.mark_seen'], params: T_store_2e_texts_T_texts_2e_mark_5f_seen_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_RepositoryEntry | None: ...
    @overload
    def call(self, method: Literal['texts.save_manual_translation'], params: T_store_2e_texts_T_texts_2e_save_5f_manual_5f_translation_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_RepositoryEntry | None: ...
    @overload
    def call(self, method: Literal['texts.scope_token'], params: T_store_2e_texts_T_texts_2e_scope_5f_token_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[Any]: ...
    @overload
    def call(self, method: Literal['texts.list_recent_entries'], params: T_store_2e_texts_T_texts_2e_list_5f_recent_5f_entries_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[T_RepositoryEntry]: ...
    @overload
    def call(self, method: Literal['texts.clear'], params: T_store_2e_texts_T_texts_2e_clear_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['texts.set_game'], params: T_store_2e_texts_T_texts_2e_set_5f_game_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['texts.set_target_language'], params: T_store_2e_texts_T_texts_2e_set_5f_target_5f_language_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['texts.translation_context'], params: T_store_2e_texts_T_texts_2e_translation_5f_context_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[T_CharacterContext]: ...
    @overload
    def call(self, method: Literal['texts.game_revision'], params: T_store_2e_texts_T_texts_2e_game_5f_revision_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> int: ...
    @overload
    def call(self, method: Literal['texts.import_character_profiles'], params: T_store_2e_texts_T_texts_2e_import_5f_character_5f_profiles_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['texts.delete_game'], params: T_store_2e_texts_T_texts_2e_delete_5f_game_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['texts.delete_games'], params: T_store_2e_texts_T_texts_2e_delete_5f_games_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['texts.forget_game'], params: T_store_2e_texts_T_texts_2e_forget_5f_game_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['texts.snapshot_entries'], params: T_store_2e_texts_T_texts_2e_snapshot_5f_entries_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[T_RepositoryEntry]: ...
    @overload
    def call(self, method: Literal['texts.observe_sources'], params: T_store_2e_texts_T_texts_2e_observe_5f_sources_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[dict[str, Any]], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['texts.commit_machine'], params: T_store_2e_texts_T_texts_2e_commit_5f_machine_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[str]: ...
    @overload
    def call(self, method: Literal['texts.query'], params: T_store_2e_texts_T_texts_2e_query_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_TextPage: ...
    @overload
    def call(self, method: Literal['texts.lookup'], params: T_store_2e_texts_T_texts_2e_lookup_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_RepositoryEntry | None: ...
    @overload
    def call(self, method: Literal['texts.save_edit'], params: T_store_2e_texts_T_texts_2e_save_5f_edit_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_TextEntry: ...
    @overload
    def call(self, method: Literal['texts.set_interface_name'], params: T_store_2e_texts_T_texts_2e_set_5f_interface_5f_name_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_TextEntry: ...
    @overload
    def call(self, method: Literal['texts.move_to_names'], params: T_store_2e_texts_T_texts_2e_move_5f_to_5f_names_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_TextEntry: ...
    @overload
    def call(self, method: Literal['texts.register_interfaces'], params: T_store_2e_texts_T_texts_2e_register_5f_interfaces_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_store_2e_texts_T_texts_2e_register_5f_interfaces_result: ...
    @overload
    def call(self, method: Literal['texts.flush'], params: T_store_2e_texts_T_texts_2e_flush_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['characters.import_static'], params: T_store_2e_texts_T_characters_2e_import_5f_static_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['characters.observe'], params: T_store_2e_texts_T_characters_2e_observe_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['characters.list'], params: T_store_2e_texts_T_characters_2e_list_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[T_Character]: ...
    @overload
    def call(self, method: Literal['characters.update'], params: T_store_2e_texts_T_characters_2e_update_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['characters.delete'], params: T_store_2e_texts_T_characters_2e_delete_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['characters.add'], params: T_store_2e_texts_T_characters_2e_add_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['characters.render_profiles'], params: T_store_2e_texts_T_characters_2e_render_5f_profiles_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[dict[str, Any]]: ...
    @overload
    def call(self, method: Literal['characters.context'], params: T_store_2e_texts_T_characters_2e_context_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[T_CharacterContext]: ...
    @overload
    def call(self, method: Literal['open'], params: T_store_2e_texts_T_open_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_store_2e_texts_T_open_result: ...
    @overload
    def call(self, method: Literal['close'], params: T_store_2e_texts_T_close_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['snapshot.open'], params: T_store_2e_texts_T_snapshot_2e_open_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_store_2e_texts_T_snapshot_2e_open_result: ...
    @overload
    def call(self, method: Literal['snapshot.read'], params: T_store_2e_texts_T_snapshot_2e_read_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[T_RepositoryEntry]: ...
    @overload
    def call(self, method: Literal['snapshot.close'], params: T_store_2e_texts_T_snapshot_2e_close_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['texts.invalidate'], params: T_store_2e_texts_T_texts_2e_invalidate_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['export.open'], params: T_store_2e_texts_T_export_2e_open_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_store_2e_texts_T_export_2e_open_result: ...
    @overload
    def call(self, method: Literal['export.read'], params: T_store_2e_texts_T_export_2e_read_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[T_Domain_5f_texts | T_Domain_5f_characters]: ...
    @overload
    def call(self, method: Literal['export.close'], params: T_store_2e_texts_T_export_2e_close_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['import.begin'], params: T_store_2e_texts_T_import_2e_begin_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_store_2e_texts_T_import_2e_begin_result: ...
    @overload
    def call(self, method: Literal['import.write'], params: T_store_2e_texts_T_import_2e_write_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['import.prepare'], params: T_store_2e_texts_T_import_2e_prepare_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_store_2e_texts_T_import_2e_prepare_result: ...
    @overload
    def call(self, method: Literal['import.commit'], params: T_store_2e_texts_T_import_2e_commit_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_store_2e_texts_T_import_2e_commit_result: ...
    @overload
    def call(self, method: Literal['import.abort'], params: T_store_2e_texts_T_import_2e_abort_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['inventory'], params: T_store_2e_texts_T_inventory_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[str]: ...
    @overload
    def call(self, method: Literal['characters.snapshot'], params: T_store_2e_texts_T_characters_2e_snapshot_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_NameSnapshot: ...
    @overload
    def call(self, method: Literal['texts.commit_names'], params: T_store_2e_texts_T_texts_2e_commit_5f_names_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> bool: ...
    @overload
    def call(self, method: Literal['texts.delete_entry'], params: T_store_2e_texts_T_texts_2e_delete_5f_entry_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['texts.missing_entry_ids'], params: T_store_2e_texts_T_texts_2e_missing_5f_entry_5f_ids_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[str]: ...
    @overload
    def call(self, method: Literal['texts.accept_machine'], params: T_store_2e_texts_T_texts_2e_accept_5f_machine_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[str]: ...
    @overload
    def call(self, method: Literal['texts.runtime_revision'], params: T_store_2e_texts_T_texts_2e_runtime_5f_revision_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> int: ...
    @overload
    def call(self, method: Literal['texts.render_source_stamp'], params: T_store_2e_texts_T_texts_2e_render_5f_source_5f_stamp_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None | list[str]: ...
    @overload
    def call(self, method: Literal['texts.render_changes_since'], params: T_store_2e_texts_T_texts_2e_render_5f_changes_5f_since_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None | list[str]: ...
    @overload
    def call(self, method: Literal['texts.render_rows'], params: T_store_2e_texts_T_texts_2e_render_5f_rows_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[dict[str, Any]]: ...
    @overload
    def call(self, method: Literal['texts.render_rows_encoded'], params: T_store_2e_texts_T_texts_2e_render_5f_rows_5f_encoded_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> str: ...
    @overload
    def call(self, method: Literal['texts.invalidate_render_names'], params: T_store_2e_texts_T_texts_2e_invalidate_5f_render_5f_names_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['texts.runtime_view'], params: T_store_2e_texts_T_texts_2e_runtime_5f_view_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_store_2e_texts_T_texts_2e_runtime_5f_view_result: ...
    @overload
    def call(self, method: Literal['texts.set_runtime_policy'], params: T_store_2e_texts_T_texts_2e_set_5f_runtime_5f_policy_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['texts.get_many'], params: T_store_2e_texts_T_texts_2e_get_5f_many_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> dict[str, str | None]: ...

class T_store_2e_library(Protocol):
    service: str
    def providers(self) -> list[str]: ...
    @overload
    def call(self, method: Literal['library.list'], params: T_store_2e_library_T_library_2e_list_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[T_LibraryGame]: ...
    @overload
    def call(self, method: Literal['library.scan'], params: T_store_2e_library_T_library_2e_scan_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[dict[str, Any]], object] | None = ...) -> T_store_2e_library_T_library_2e_scan_result: ...
    @overload
    def call(self, method: Literal['library.add'], params: T_store_2e_library_T_library_2e_add_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_LibraryAddResult: ...
    @overload
    def call(self, method: Literal['library.launch_path'], params: T_store_2e_library_T_library_2e_launch_5f_path_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> str: ...
    @overload
    def call(self, method: Literal['library.rename'], params: T_store_2e_library_T_library_2e_rename_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_store_2e_library_T_library_2e_rename_result: ...
    @overload
    def call(self, method: Literal['library.directory'], params: T_store_2e_library_T_library_2e_directory_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> str: ...
    @overload
    def call(self, method: Literal['library.record_launch'], params: T_store_2e_library_T_library_2e_record_5f_launch_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['library.cover'], params: T_store_2e_library_T_library_2e_cover_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_store_2e_library_T_library_2e_cover_result: ...
    @overload
    def call(self, method: Literal['library.set_cover'], params: T_store_2e_library_T_library_2e_set_5f_cover_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_store_2e_library_T_library_2e_set_5f_cover_result: ...
    @overload
    def call(self, method: Literal['library.forget_cover'], params: T_store_2e_library_T_library_2e_forget_5f_cover_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['details.sync'], params: T_store_2e_library_T_details_2e_sync_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[T_LibraryGame]: ...
    @overload
    def call(self, method: Literal['details.work_for'], params: T_store_2e_library_T_details_2e_work_5f_for_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> str: ...
    @overload
    def call(self, method: Literal['details.notify'], params: T_store_2e_library_T_details_2e_notify_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['details.versions'], params: T_store_2e_library_T_details_2e_versions_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[T_LibraryVersion]: ...
    @overload
    def call(self, method: Literal['details.list'], params: T_store_2e_library_T_details_2e_list_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[T_LibraryWork]: ...
    @overload
    def call(self, method: Literal['details.details'], params: T_store_2e_library_T_details_2e_details_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_GameDetails: ...
    @overload
    def call(self, method: Literal['details.update'], params: T_store_2e_library_T_details_2e_update_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_store_2e_library_T_details_2e_update_result: ...
    @overload
    def call(self, method: Literal['details.version_update'], params: T_store_2e_library_T_details_2e_version_5f_update_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_store_2e_library_T_details_2e_version_5f_update_result: ...
    @overload
    def call(self, method: Literal['details.link'], params: T_store_2e_library_T_details_2e_link_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_store_2e_library_T_details_2e_link_result: ...
    @overload
    def call(self, method: Literal['details.unlink'], params: T_store_2e_library_T_details_2e_unlink_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_store_2e_library_T_details_2e_unlink_result: ...
    @overload
    def call(self, method: Literal['details.suggestions'], params: T_store_2e_library_T_details_2e_suggestions_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[T_store_2e_library_T_details_2e_suggestions_result_item]: ...
    @overload
    def call(self, method: Literal['details.media_changed'], params: T_store_2e_library_T_details_2e_media_5f_changed_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['details.pin_cover'], params: T_store_2e_library_T_details_2e_pin_5f_cover_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['details.media_referenced'], params: T_store_2e_library_T_details_2e_media_5f_referenced_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> bool: ...
    @overload
    def call(self, method: Literal['details.media_list'], params: T_store_2e_library_T_details_2e_media_5f_list_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_LibraryMedia: ...
    @overload
    def call(self, method: Literal['details.removed'], params: T_store_2e_library_T_details_2e_removed_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['details.delete'], params: T_store_2e_library_T_details_2e_delete_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[str]: ...
    @overload
    def call(self, method: Literal['details.playtime'], params: T_store_2e_library_T_details_2e_playtime_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_Playtime: ...
    @overload
    def call(self, method: Literal['details.reading'], params: T_store_2e_library_T_details_2e_reading_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_ReadingProgress: ...
    @overload
    def call(self, method: Literal['media.state'], params: T_store_2e_library_T_media_2e_state_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_store_2e_library_T_media_2e_state_result: ...
    @overload
    def call(self, method: Literal['media.notify_changed'], params: T_store_2e_library_T_media_2e_notify_5f_changed_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['media.list'], params: T_store_2e_library_T_media_2e_list_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_LibraryMedia: ...
    @overload
    def call(self, method: Literal['media.import_current'], params: T_store_2e_library_T_media_2e_import_5f_current_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> dict[str, Any] | None: ...
    @overload
    def call(self, method: Literal['media.refresh'], params: T_store_2e_library_T_media_2e_refresh_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_store_2e_library_T_media_2e_refresh_result: ...
    @overload
    def call(self, method: Literal['media.search'], params: T_store_2e_library_T_media_2e_search_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_store_2e_library_T_media_2e_search_result: ...
    @overload
    def call(self, method: Literal['media.bind'], params: T_store_2e_library_T_media_2e_bind_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_store_2e_library_T_media_2e_bind_result: ...
    @overload
    def call(self, method: Literal['media.image'], params: T_store_2e_library_T_media_2e_image_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_MediaImage: ...
    @overload
    def call(self, method: Literal['media.select'], params: T_store_2e_library_T_media_2e_select_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_store_2e_library_T_media_2e_select_result: ...
    @overload
    def call(self, method: Literal['media.restore'], params: T_store_2e_library_T_media_2e_restore_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_store_2e_library_T_media_2e_restore_result: ...
    @overload
    def call(self, method: Literal['media.submit'], params: T_store_2e_library_T_media_2e_submit_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_store_2e_library_T_media_2e_submit_result: ...
    @overload
    def call(self, method: Literal['media.forget'], params: T_store_2e_library_T_media_2e_forget_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['media.close'], params: T_store_2e_library_T_media_2e_close_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['export.open'], params: T_store_2e_library_T_export_2e_open_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_store_2e_library_T_export_2e_open_result: ...
    @overload
    def call(self, method: Literal['export.read'], params: T_store_2e_library_T_export_2e_read_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[T_Domain_5f_games | T_Domain_5f_works | T_Domain_5f_versions | T_Domain_5f_media | T_Domain_5f_media_5f_state]: ...
    @overload
    def call(self, method: Literal['export.close'], params: T_store_2e_library_T_export_2e_close_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['import.begin'], params: T_store_2e_library_T_import_2e_begin_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_store_2e_library_T_import_2e_begin_result: ...
    @overload
    def call(self, method: Literal['import.write'], params: T_store_2e_library_T_import_2e_write_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['import.prepare'], params: T_store_2e_library_T_import_2e_prepare_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_store_2e_library_T_import_2e_prepare_result: ...
    @overload
    def call(self, method: Literal['import.commit'], params: T_store_2e_library_T_import_2e_commit_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_store_2e_library_T_import_2e_commit_result: ...
    @overload
    def call(self, method: Literal['import.abort'], params: T_store_2e_library_T_import_2e_abort_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['metadata.register_game'], params: T_store_2e_library_T_metadata_2e_register_5f_game_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['metadata.list_saved_games'], params: T_store_2e_library_T_metadata_2e_list_5f_saved_5f_games_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[Any]: ...
    @overload
    def call(self, method: Literal['metadata.get_game_target'], params: T_store_2e_library_T_metadata_2e_get_5f_game_5f_target_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> dict[str, Any] | None: ...
    @overload
    def call(self, method: Literal['metadata.get_game_title'], params: T_store_2e_library_T_metadata_2e_get_5f_game_5f_title_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> str: ...
    @overload
    def call(self, method: Literal['metadata.delete_games'], params: T_store_2e_library_T_metadata_2e_delete_5f_games_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['details.remove_media'], params: T_store_2e_library_T_details_2e_remove_5f_media_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_store_2e_library_T_details_2e_remove_5f_media_result: ...
    @overload
    def call(self, method: Literal['media.providers_list'], params: T_store_2e_library_T_media_2e_providers_5f_list_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[T_store_2e_library_T_media_2e_providers_5f_list_result_item]: ...
    @overload
    def call(self, method: Literal['details.statistics'], params: T_store_2e_library_T_details_2e_statistics_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_store_2e_library_T_details_2e_statistics_result: ...
    @overload
    def call(self, method: Literal['media.reorder'], params: T_store_2e_library_T_media_2e_reorder_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...

class T_store_2e_records(Protocol):
    service: str
    def providers(self) -> list[str]: ...
    @overload
    def call(self, method: Literal['playtime.start'], params: T_store_2e_records_T_playtime_2e_start_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['playtime.tick'], params: T_store_2e_records_T_playtime_2e_tick_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['playtime.stop'], params: T_store_2e_records_T_playtime_2e_stop_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['reading.flush'], params: T_store_2e_records_T_reading_2e_flush_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['reading.invalidate'], params: T_store_2e_records_T_reading_2e_invalidate_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['reading.receive'], params: T_store_2e_records_T_reading_2e_receive_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['export.open'], params: T_store_2e_records_T_export_2e_open_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_store_2e_records_T_export_2e_open_result: ...
    @overload
    def call(self, method: Literal['export.read'], params: T_store_2e_records_T_export_2e_read_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[T_Domain_5f_play_5f_sessions | T_Domain_5f_play_5f_days | T_Domain_5f_reading_5f_state | T_Domain_5f_reading_5f_blocks | T_Domain_5f_reading_5f_seen]: ...
    @overload
    def call(self, method: Literal['export.close'], params: T_store_2e_records_T_export_2e_close_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['import.begin'], params: T_store_2e_records_T_import_2e_begin_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_store_2e_records_T_import_2e_begin_result: ...
    @overload
    def call(self, method: Literal['import.write'], params: T_store_2e_records_T_import_2e_write_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['import.prepare'], params: T_store_2e_records_T_import_2e_prepare_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_store_2e_records_T_import_2e_prepare_result: ...
    @overload
    def call(self, method: Literal['import.commit'], params: T_store_2e_records_T_import_2e_commit_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_store_2e_records_T_import_2e_commit_result: ...
    @overload
    def call(self, method: Literal['import.abort'], params: T_store_2e_records_T_import_2e_abort_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['records.playtime_summary'], params: T_store_2e_records_T_records_2e_playtime_5f_summary_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[T_store_2e_records_T_records_2e_playtime_5f_summary_result_item]: ...
    @overload
    def call(self, method: Literal['records.playtime'], params: T_store_2e_records_T_records_2e_playtime_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_Playtime: ...
    @overload
    def call(self, method: Literal['records.reading'], params: T_store_2e_records_T_records_2e_reading_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_ReadingProgress: ...
    @overload
    def call(self, method: Literal['records.delete'], params: T_store_2e_records_T_records_2e_delete_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['records.recover'], params: T_store_2e_records_T_records_2e_recover_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['records.mark_stale'], params: T_store_2e_records_T_records_2e_mark_5f_stale_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...

class T_engines(Protocol):
    service: str
    def providers(self) -> list[str]: ...
    @overload
    def call(self, method: Literal['list'], params: T_engines_T_list_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[str]: ...
    @overload
    def call(self, method: Literal['describe'], params: T_engines_T_describe_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_EngineDescriptor: ...
    @overload
    def call(self, method: Literal['detect'], params: T_engines_T_detect_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_Game | None: ...
    @overload
    def call(self, method: Literal['install'], params: T_engines_T_install_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[Any]: ...
    @overload
    def call(self, method: Literal['uninstall'], params: T_engines_T_uninstall_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[Any]: ...
    @overload
    def call(self, method: Literal['environment'], params: T_engines_T_environment_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> dict[str, str] | None: ...
    @overload
    def call(self, method: Literal['characters'], params: T_engines_T_characters_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[dict[str, Any]]: ...
    @overload
    def call(self, method: Literal['scan'], params: T_engines_T_scan_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[dict[str, Any]], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['bridge.create'], params: T_engines_T_bridge_2e_create_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_engines_T_bridge_2e_create_result: ...
    @overload
    def call(self, method: Literal['process'], params: T_engines_T_process_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_engines_T_process_result_0 | None: ...
    @overload
    def call(self, method: Literal['attach'], params: T_engines_T_attach_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_engines_T_attach_result_0 | None: ...
    @overload
    def call(self, method: Literal['lookahead'], params: T_engines_T_lookahead_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[dict[str, Any]]: ...

class T_kernel_2e_storage_5f_ready(Protocol):
    service: str
    def providers(self) -> list[str]: ...
    def call(self, method: Literal['ready'], params: T_kernel_2e_storage_5f_ready_T_ready_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> bool: ...

class T_translation_2e_batch(Protocol):
    service: str
    def providers(self) -> list[str]: ...
    @overload
    def call(self, method: Literal['open'], params: T_translation_2e_batch_T_open_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_translation_2e_batch_T_open_result: ...
    @overload
    def call(self, method: Literal['close'], params: T_translation_2e_batch_T_close_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['priority'], params: T_translation_2e_batch_T_priority_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['translate_batch'], params: T_translation_2e_batch_T_translate_5f_batch_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[T_translation_2e_batch_T_translate_5f_batch_progress], object] | None = ...) -> T_translation_2e_batch_T_translate_5f_batch_result: ...

class T_session(Protocol):
    service: str
    def providers(self) -> list[str]: ...
    @overload
    def call(self, method: Literal['snapshot'], params: T_session_T_snapshot_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_session_T_snapshot_result: ...
    @overload
    def call(self, method: Literal['patch'], params: T_session_T_patch_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_session_T_patch_result: ...
    @overload
    def call(self, method: Literal['prefetch'], params: T_session_T_prefetch_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['restart_server'], params: T_session_T_restart_5f_server_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['start_bridge'], params: T_session_T_start_5f_bridge_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['close_bridge'], params: T_session_T_close_5f_bridge_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['track_playtime'], params: T_session_T_track_5f_playtime_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['check_uninstall_target'], params: T_session_T_check_5f_uninstall_5f_target_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['uninstall_target'], params: T_session_T_uninstall_5f_target_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[Any]: ...
    @overload
    def call(self, method: Literal['is_running'], params: T_session_T_is_5f_running_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> bool: ...
    @overload
    def call(self, method: Literal['expected_session'], params: T_session_T_expected_5f_session_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['games.select'], params: T_session_T_games_2e_select_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_Game: ...
    @overload
    def call(self, method: Literal['games.start'], params: T_session_T_games_2e_start_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_session_T_games_2e_start_result: ...
    @overload
    def call(self, method: Literal['games.disconnect'], params: T_session_T_games_2e_disconnect_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['games.pick_window'], params: T_session_T_games_2e_pick_5f_window_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_session_T_games_2e_pick_5f_window_result: ...
    @overload
    def call(self, method: Literal['games.cancel_window_pick'], params: T_session_T_games_2e_cancel_5f_window_5f_pick_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['games.attach'], params: T_session_T_games_2e_attach_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_session_T_games_2e_attach_result: ...
    @overload
    def call(self, method: Literal['games.install_bridge'], params: T_session_T_games_2e_install_5f_bridge_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_session_T_games_2e_install_5f_bridge_result: ...
    @overload
    def call(self, method: Literal['games.uninstall_bridge'], params: T_session_T_games_2e_uninstall_5f_bridge_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_session_T_games_2e_uninstall_5f_bridge_result: ...
    @overload
    def call(self, method: Literal['control'], params: T_session_T_control_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[Any]: ...
    @overload
    def call(self, method: Literal['check_uninstall_targets'], params: T_session_T_check_5f_uninstall_5f_targets_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...

class T_translation_2e_live(Protocol):
    service: str
    def providers(self) -> list[str]: ...
    @overload
    def call(self, method: Literal['prepared_translations'], params: T_translation_2e_live_T_prepared_5f_translations_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_translation_2e_live_T_prepared_5f_translations_result: ...
    @overload
    def call(self, method: Literal['speaker_translations'], params: T_translation_2e_live_T_speaker_5f_translations_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[str]: ...
    @overload
    def call(self, method: Literal['visible_translations'], params: T_translation_2e_live_T_visible_5f_translations_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> dict[str, str]: ...
    @overload
    def call(self, method: Literal['interfaces'], params: T_translation_2e_live_T_interfaces_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> dict[str, str]: ...
    @overload
    def call(self, method: Literal['snapshot'], params: T_translation_2e_live_T_snapshot_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_translation_2e_live_T_snapshot_result: ...
    @overload
    def call(self, method: Literal['patch'], params: T_translation_2e_live_T_patch_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_translation_2e_live_T_patch_result: ...
    @overload
    def call(self, method: Literal['reset'], params: T_translation_2e_live_T_reset_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['reset_prefetch'], params: T_translation_2e_live_T_reset_5f_prefetch_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['control'], params: T_translation_2e_live_T_control_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[Any]: ...
    @overload
    def call(self, method: Literal['message'], params: T_translation_2e_live_T_message_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['text'], params: T_translation_2e_live_T_text_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['text_event'], params: T_translation_2e_live_T_text_5f_event_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['prefetch'], params: T_translation_2e_live_T_prefetch_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['foreground'], params: T_translation_2e_live_T_foreground_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['rebuild'], params: T_translation_2e_live_T_rebuild_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['sync_prefetch'], params: T_translation_2e_live_T_sync_5f_prefetch_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['configure_prefetch'], params: T_translation_2e_live_T_configure_5f_prefetch_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['retranslate'], params: T_translation_2e_live_T_retranslate_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['refresh'], params: T_translation_2e_live_T_refresh_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['shortcuts'], params: T_translation_2e_live_T_shortcuts_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['ready'], params: T_translation_2e_live_T_ready_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['interfaces_typed'], params: T_translation_2e_live_T_interfaces_5f_typed_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> dict[str, str]: ...
    @overload
    def call(self, method: Literal['bound_translations'], params: T_translation_2e_live_T_bound_5f_translations_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_BoundStoryTranslations: ...
    @overload
    def call(self, method: Literal['page_snapshot'], params: T_translation_2e_live_T_page_5f_snapshot_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_PageSnapshot: ...
    @overload
    def call(self, method: Literal['render_cache'], params: T_translation_2e_live_T_render_5f_cache_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_translation_2e_live_T_render_5f_cache_result: ...
    @overload
    def call(self, method: Literal['names_edited'], params: T_translation_2e_live_T_names_5f_edited_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['fast_current'], params: T_translation_2e_live_T_fast_5f_current_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...

class T_engines_2e_adapter(Protocol):
    service: str
    def providers(self) -> list[str]: ...
    @overload
    def call(self, method: Literal['list'], params: T_engines_2e_adapter_T_list_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[str]: ...
    @overload
    def call(self, method: Literal['describe'], params: T_engines_2e_adapter_T_describe_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_EngineDescriptor: ...
    @overload
    def call(self, method: Literal['detect'], params: T_engines_2e_adapter_T_detect_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_Game | None: ...
    @overload
    def call(self, method: Literal['install'], params: T_engines_2e_adapter_T_install_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[Any]: ...
    @overload
    def call(self, method: Literal['uninstall'], params: T_engines_2e_adapter_T_uninstall_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[Any]: ...
    @overload
    def call(self, method: Literal['environment'], params: T_engines_2e_adapter_T_environment_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> dict[str, str] | None: ...
    @overload
    def call(self, method: Literal['characters'], params: T_engines_2e_adapter_T_characters_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[dict[str, Any]]: ...
    @overload
    def call(self, method: Literal['scan'], params: T_engines_2e_adapter_T_scan_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[dict[str, Any]], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['bridge.create'], params: T_engines_2e_adapter_T_bridge_2e_create_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_engines_2e_adapter_T_bridge_2e_create_result: ...
    @overload
    def call(self, method: Literal['process'], params: T_engines_2e_adapter_T_process_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_engines_2e_adapter_T_process_result_0 | None: ...
    @overload
    def call(self, method: Literal['attach'], params: T_engines_2e_adapter_T_attach_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_engines_2e_adapter_T_attach_result_0 | None: ...
    @overload
    def call(self, method: Literal['lookahead'], params: T_engines_2e_adapter_T_lookahead_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[dict[str, Any]]: ...

class T_kernel_2e_data_5f_ready(Protocol):
    service: str
    def providers(self) -> list[str]: ...
    def call(self, method: Literal['ready'], params: T_kernel_2e_data_5f_ready_T_ready_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> bool: ...

class T_kernel_2e_configuration(Protocol):
    service: str
    def providers(self) -> list[str]: ...
    @overload
    def call(self, method: Literal['snapshot'], params: T_kernel_2e_configuration_T_snapshot_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_ConfigurationSnapshot: ...
    @overload
    def call(self, method: Literal['commit'], params: T_kernel_2e_configuration_T_commit_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_ConfigurationSnapshot: ...

class T_renpy_2e_tools(Protocol):
    service: str
    def providers(self) -> list[str]: ...
    @overload
    def call(self, method: Literal['renpy.tools.status'], params: T_renpy_2e_tools_T_renpy_2e_tools_2e_status_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_RenpyToolsStatus: ...
    @overload
    def call(self, method: Literal['renpy.tools.gallery'], params: T_renpy_2e_tools_T_renpy_2e_tools_2e_gallery_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_RenpyToolsStatus: ...
    @overload
    def call(self, method: Literal['renpy.tools.opacity'], params: T_renpy_2e_tools_T_renpy_2e_tools_2e_opacity_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_RenpyToolsStatus: ...

class T_game_2e_extensions(Protocol):
    service: str
    def providers(self) -> list[str]: ...
    @overload
    def call(self, method: Literal['snapshot'], params: T_game_2e_extensions_T_snapshot_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_game_2e_extensions_T_snapshot_result: ...
    @overload
    def call(self, method: Literal['load'], params: T_game_2e_extensions_T_load_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_game_2e_extensions_T_load_result: ...
    @overload
    def call(self, method: Literal['call'], params: T_game_2e_extensions_T_call_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> Any: ...
    @overload
    def call(self, method: Literal['unload'], params: T_game_2e_extensions_T_unload_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> Any: ...

class T_plugin_2e_config(Protocol):
    service: str
    def providers(self) -> list[str]: ...
    @overload
    def call(self, method: Literal['get'], params: T_plugin_2e_config_T_get_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_plugin_2e_config_T_get_result: ...
    @overload
    def call(self, method: Literal['patch'], params: T_plugin_2e_config_T_patch_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_plugin_2e_config_T_patch_result: ...
    @overload
    def call(self, method: Literal['shortcuts'], params: T_plugin_2e_config_T_shortcuts_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> dict[str, str]: ...

class T_plugin_2e_session(Protocol):
    service: str
    def providers(self) -> list[str]: ...
    @overload
    def call(self, method: Literal['snapshot'], params: T_plugin_2e_session_T_snapshot_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> dict[str, Any]: ...
    @overload
    def call(self, method: Literal['games'], params: T_plugin_2e_session_T_games_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[dict[str, Any]]: ...

class T_plugin_2e_ui(Protocol):
    service: str
    def providers(self) -> list[str]: ...
    def call(self, method: Literal['choose_file'], params: T_plugin_2e_ui_T_choose_5f_file_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> str: ...

class T_plugin_2e_tasks(Protocol):
    service: str
    def providers(self) -> list[str]: ...
    @overload
    def call(self, method: Literal['run'], params: T_plugin_2e_tasks_T_run_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_PluginTask: ...
    @overload
    def call(self, method: Literal['get'], params: T_plugin_2e_tasks_T_get_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_PluginTask: ...
    @overload
    def call(self, method: Literal['cancel'], params: T_plugin_2e_tasks_T_cancel_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_PluginTask: ...

class T_capabilities(Protocol):
    service: str
    def providers(self) -> list[str]: ...
    def call(self, method: Literal['describe'], params: T_capabilities_T_describe_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> dict[str, Any]: ...

class T_library_2e_media_2e_source(Protocol):
    service: str
    def providers(self) -> list[str]: ...
    @overload
    def call(self, method: Literal['info'], params: T_library_2e_media_2e_source_T_info_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_library_2e_media_2e_source_T_info_result: ...
    @overload
    def call(self, method: Literal['search'], params: T_library_2e_media_2e_source_T_search_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[T_MediaMatch]: ...
    @overload
    def call(self, method: Literal['fetch'], params: T_library_2e_media_2e_source_T_fetch_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_library_2e_media_2e_source_T_fetch_result: ...

class T_translation_2e_schedule(Protocol):
    service: str
    def providers(self) -> list[str]: ...
    def call(self, method: Literal['status'], params: T_translation_2e_schedule_T_status_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_translation_2e_schedule_T_status_result: ...

class T_fonts(Protocol):
    service: str
    def providers(self) -> list[str]: ...
    @overload
    def call(self, method: Literal['fonts.catalog'], params: T_fonts_T_fonts_2e_catalog_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_FontCatalog: ...
    @overload
    def call(self, method: Literal['fonts.download'], params: T_fonts_T_fonts_2e_download_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_fonts_T_fonts_2e_download_result: ...
    @overload
    def call(self, method: Literal['fonts.cancel'], params: T_fonts_T_fonts_2e_cancel_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['fonts.status'], params: T_fonts_T_fonts_2e_status_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[T_FontDownload]: ...
    @overload
    def call(self, method: Literal['fonts.system'], params: T_fonts_T_fonts_2e_system_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[T_SystemFont]: ...
    @overload
    def call(self, method: Literal['fonts.check'], params: T_fonts_T_fonts_2e_check_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_fonts_T_fonts_2e_check_result: ...
    @overload
    def call(self, method: Literal['fonts.preview'], params: T_fonts_T_fonts_2e_preview_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_FontPreview: ...
    @overload
    def call(self, method: Literal['fonts.game_fonts'], params: T_fonts_T_fonts_2e_game_5f_fonts_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[T_GameFont]: ...
    @overload
    def call(self, method: Literal['fonts.classify'], params: T_fonts_T_fonts_2e_classify_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_GameFont: ...
    @overload
    def call(self, method: Literal['plan.candidates'], params: T_fonts_T_plan_2e_candidates_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_fonts_T_plan_2e_candidates_result: ...
    @overload
    def call(self, method: Literal['plan.segments'], params: T_fonts_T_plan_2e_segments_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[T_FontSegment]: ...
    @overload
    def call(self, method: Literal['plan.check_candidates'], params: T_fonts_T_plan_2e_check_5f_candidates_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_fonts_T_plan_2e_check_5f_candidates_result: ...
    @overload
    def call(self, method: Literal['plan.check'], params: T_fonts_T_plan_2e_check_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_FontCoverageResult: ...

class T_translation_2e_presentation(Protocol):
    service: str
    def providers(self) -> list[str]: ...
    @overload
    def call(self, method: Literal['snapshot'], params: T_translation_2e_presentation_T_snapshot_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_translation_2e_presentation_T_snapshot_result: ...
    @overload
    def call(self, method: Literal['set_mode'], params: T_translation_2e_presentation_T_set_5f_mode_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_translation_2e_presentation_T_set_5f_mode_result: ...

class T_builtin_2e_channel(Protocol):
    service: str
    def providers(self) -> list[str]: ...
    @overload
    def call(self, method: Literal['device'], params: T_builtin_2e_channel_T_device_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> str: ...
    @overload
    def call(self, method: Literal['effective'], params: T_builtin_2e_channel_T_effective_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> str: ...
    @overload
    def call(self, method: Literal['expiry_value'], params: T_builtin_2e_channel_T_expiry_5f_value_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> str: ...
    @overload
    def call(self, method: Literal['client.open'], params: T_builtin_2e_channel_T_client_2e_open_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_builtin_2e_channel_T_client_2e_open_result: ...
    @overload
    def call(self, method: Literal['client.close'], params: T_builtin_2e_channel_T_client_2e_close_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['client.payload'], params: T_builtin_2e_channel_T_client_2e_payload_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> dict[str, Any]: ...
    @overload
    def call(self, method: Literal['client.headers'], params: T_builtin_2e_channel_T_client_2e_headers_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> dict[str, str]: ...
    @overload
    def call(self, method: Literal['operation.start'], params: T_builtin_2e_channel_T_operation_2e_start_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_builtin_2e_channel_T_operation_2e_start_result: ...
    @overload
    def call(self, method: Literal['operation.poll'], params: T_builtin_2e_channel_T_operation_2e_poll_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[T_builtin_2e_channel_T_operation_2e_poll_progress_0 | T_builtin_2e_channel_T_operation_2e_poll_progress_1 | T_builtin_2e_channel_T_operation_2e_poll_progress_2], object] | None = ...) -> T_builtin_2e_channel_T_operation_2e_poll_result: ...
    @overload
    def call(self, method: Literal['operation.cancel'], params: T_builtin_2e_channel_T_operation_2e_cancel_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['budget.create'], params: T_builtin_2e_channel_T_budget_2e_create_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_builtin_2e_channel_T_budget_2e_create_result: ...
    @overload
    def call(self, method: Literal['budget.status'], params: T_builtin_2e_channel_T_budget_2e_status_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_builtin_2e_channel_T_budget_2e_status_result: ...
    @overload
    def call(self, method: Literal['budget.close'], params: T_builtin_2e_channel_T_budget_2e_close_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['quota.status'], params: T_builtin_2e_channel_T_quota_2e_status_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> dict[str, Any]: ...
    @overload
    def call(self, method: Literal['quota.retry'], params: T_builtin_2e_channel_T_quota_2e_retry_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_builtin_2e_channel_T_quota_2e_retry_result: ...

class T_translation_2e_prefetch(Protocol):
    service: str
    def providers(self) -> list[str]: ...
    @overload
    def call(self, method: Literal['sizes'], params: T_translation_2e_prefetch_T_sizes_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_translation_2e_prefetch_T_sizes_result: ...
    @overload
    def call(self, method: Literal['histories'], params: T_translation_2e_prefetch_T_histories_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[list[dict[str, Any]]]: ...
    @overload
    def call(self, method: Literal['branch.rows'], params: T_translation_2e_prefetch_T_branch_2e_rows_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_translation_2e_prefetch_T_branch_2e_rows_result: ...
    @overload
    def call(self, method: Literal['branch.plan'], params: T_translation_2e_prefetch_T_branch_2e_plan_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[dict[str, Any]]: ...
    @overload
    def call(self, method: Literal['plan'], params: T_translation_2e_prefetch_T_plan_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_translation_2e_prefetch_T_plan_result: ...
    @overload
    def call(self, method: Literal['groups'], params: T_translation_2e_prefetch_T_groups_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[list[int]]: ...
    @overload
    def call(self, method: Literal['first_batch'], params: Any | Any, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[dict[str, Any]]: ...
    @overload
    def call(self, method: Literal['branch.event'], params: T_translation_2e_prefetch_T_branch_2e_event_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_translation_2e_prefetch_T_branch_2e_event_result: ...
    @overload
    def call(self, method: Literal['route.revision'], params: T_translation_2e_prefetch_T_route_2e_revision_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> dict[str, Any] | None: ...
    @overload
    def call(self, method: Literal['route.revisions'], params: T_translation_2e_prefetch_T_route_2e_revisions_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[dict[str, Any] | None]: ...
    @overload
    def call(self, method: Literal['leases.invalid'], params: T_translation_2e_prefetch_T_leases_2e_invalid_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[str]: ...
    @overload
    def call(self, method: Literal['job.relevant'], params: T_translation_2e_prefetch_T_job_2e_relevant_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> bool: ...
    @overload
    def call(self, method: Literal['job.plan'], params: T_translation_2e_prefetch_T_job_2e_plan_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_translation_2e_prefetch_T_job_2e_plan_result: ...
    @overload
    def call(self, method: Literal['execution.plan'], params: T_translation_2e_prefetch_T_execution_2e_plan_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_translation_2e_prefetch_T_execution_2e_plan_result: ...
    @overload
    def call(self, method: Literal['completion'], params: T_translation_2e_prefetch_T_completion_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> bool: ...
    @overload
    def call(self, method: Literal['engine.begin'], params: T_translation_2e_prefetch_T_engine_2e_begin_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_translation_2e_prefetch_T_engine_2e_begin_result: ...
    @overload
    def call(self, method: Literal['engine.step'], params: T_translation_2e_prefetch_T_engine_2e_step_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_translation_2e_prefetch_T_engine_2e_step_result: ...

class T_translation_2e_names(Protocol):
    service: str
    def providers(self) -> list[str]: ...
    @overload
    def call(self, method: Literal['prepare'], params: T_translation_2e_names_T_prepare_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_translation_2e_names_T_prepare_result: ...
    @overload
    def call(self, method: Literal['parse'], params: T_translation_2e_names_T_parse_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[dict[str, Any]]: ...
    @overload
    def call(self, method: Literal['normalize'], params: T_translation_2e_names_T_normalize_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[T_NameUpdate]: ...
    @overload
    def call(self, method: Literal['machine.plan'], params: T_translation_2e_names_T_machine_2e_plan_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_translation_2e_names_T_machine_2e_plan_result: ...
    @overload
    def call(self, method: Literal['output.allowance'], params: T_translation_2e_names_T_output_2e_allowance_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> int: ...
    @overload
    def call(self, method: Literal['prompt.rules'], params: T_translation_2e_names_T_prompt_2e_rules_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_translation_2e_names_T_prompt_2e_rules_result: ...
    @overload
    def call(self, method: Literal['static.scan.begin'], params: T_translation_2e_names_T_static_2e_scan_2e_begin_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_translation_2e_names_T_static_2e_scan_2e_begin_result: ...
    @overload
    def call(self, method: Literal['static.scan.append'], params: T_translation_2e_names_T_static_2e_scan_2e_append_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['static.scan.finish'], params: T_translation_2e_names_T_static_2e_scan_2e_finish_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_translation_2e_names_T_static_2e_scan_2e_finish_result: ...
    @overload
    def call(self, method: Literal['static.scan.read'], params: T_translation_2e_names_T_static_2e_scan_2e_read_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_translation_2e_names_T_static_2e_scan_2e_read_result: ...
    @overload
    def call(self, method: Literal['static.scan.close'], params: T_translation_2e_names_T_static_2e_scan_2e_close_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...

class T_fonts_2e_adaptation(Protocol):
    service: str
    def providers(self) -> list[str]: ...
    @overload
    def call(self, method: Literal['classify'], params: T_fonts_2e_adaptation_T_classify_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[Literal['sans', 'serif', 'hand', 'pixel', 'fantasy', 'heavy'] | bool]: ...
    @overload
    def call(self, method: Literal['records.observe'], params: T_fonts_2e_adaptation_T_records_2e_observe_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_fonts_2e_adaptation_T_records_2e_observe_result: ...
    @overload
    def call(self, method: Literal['records.ingest'], params: T_fonts_2e_adaptation_T_records_2e_ingest_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_fonts_2e_adaptation_T_records_2e_ingest_result: ...
    @overload
    def call(self, method: Literal['records.correct'], params: T_fonts_2e_adaptation_T_records_2e_correct_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_fonts_2e_adaptation_T_records_2e_correct_result: ...
    @overload
    def call(self, method: Literal['resources'], params: T_fonts_2e_adaptation_T_resources_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[str] | list[T_fonts_2e_adaptation_T_resources_result_1_item] | T_fonts_2e_adaptation_T_resources_result_2: ...
    @overload
    def call(self, method: Literal['render.candidates'], params: T_fonts_2e_adaptation_T_render_2e_candidates_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[T_FontDescriptor] | T_fonts_2e_adaptation_T_render_2e_candidates_result_1: ...
    @overload
    def call(self, method: Literal['render.segments'], params: T_fonts_2e_adaptation_T_render_2e_segments_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[T_FontSegment]: ...
    @overload
    def call(self, method: Literal['presentation.candidates'], params: T_fonts_2e_adaptation_T_presentation_2e_candidates_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[T_FontDescriptor]: ...
    @overload
    def call(self, method: Literal['render.check'], params: T_fonts_2e_adaptation_T_render_2e_check_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_FontCoverageResult: ...

class T_presentation_2e_embedded(Protocol):
    service: str
    def providers(self) -> list[str]: ...
    @overload
    def call(self, method: Literal['snapshot'], params: T_presentation_2e_embedded_T_snapshot_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_EmbeddedPresentationState: ...
    @overload
    def call(self, method: Literal['receive'], params: T_presentation_2e_embedded_T_receive_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['refresh'], params: T_presentation_2e_embedded_T_refresh_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['refresh_fonts'], params: T_presentation_2e_embedded_T_refresh_5f_fonts_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['operation.start'], params: T_presentation_2e_embedded_T_operation_2e_start_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_presentation_2e_embedded_T_operation_2e_start_result: ...
    @overload
    def call(self, method: Literal['operation.poll'], params: T_presentation_2e_embedded_T_operation_2e_poll_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_presentation_2e_embedded_T_operation_2e_poll_result: ...
    @overload
    def call(self, method: Literal['operation.cancel'], params: T_presentation_2e_embedded_T_operation_2e_cancel_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...

class T_presentation_2e_host(Protocol):
    service: str
    def providers(self) -> list[str]: ...
    @overload
    def call(self, method: Literal['selected'], params: T_presentation_2e_host_T_selected_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> dict[str, Any] | None: ...
    @overload
    def call(self, method: Literal['preference'], params: T_presentation_2e_host_T_preference_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> Literal['overlay', 'embedded']: ...
    @overload
    def call(self, method: Literal['send'], params: T_presentation_2e_host_T_send_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[Any]: ...
    @overload
    def call(self, method: Literal['save'], params: T_presentation_2e_host_T_save_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['changed'], params: T_presentation_2e_host_T_changed_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> None: ...
    @overload
    def call(self, method: Literal['interfaces'], params: T_presentation_2e_host_T_interfaces_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> dict[str, str]: ...
    @overload
    def call(self, method: Literal['current'], params: T_presentation_2e_host_T_current_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> dict[str, str]: ...
    @overload
    def call(self, method: Literal['fonts'], params: T_presentation_2e_host_T_fonts_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[dict[str, Any]]: ...
    @overload
    def call(self, method: Literal['font_styles'], params: T_presentation_2e_host_T_font_5f_styles_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_presentation_2e_host_T_font_5f_styles_result: ...
    @overload
    def call(self, method: Literal['prepared'], params: T_presentation_2e_host_T_prepared_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_presentation_2e_host_T_prepared_result_0 | None: ...
    @overload
    def call(self, method: Literal['speakers'], params: T_presentation_2e_host_T_speakers_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> list[str]: ...
    @overload
    def call(self, method: Literal['interfaces_typed'], params: T_presentation_2e_host_T_interfaces_5f_typed_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> dict[str, str]: ...
    @overload
    def call(self, method: Literal['current_bound'], params: T_presentation_2e_host_T_current_5f_bound_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_BoundStoryTranslations: ...
    @overload
    def call(self, method: Literal['page'], params: T_presentation_2e_host_T_page_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_PageSnapshot: ...
    @overload
    def call(self, method: Literal['render_cache'], params: T_presentation_2e_host_T_render_5f_cache_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_presentation_2e_host_T_render_5f_cache_result: ...

class T_engines_2e_fes_2e_capture(Protocol):
    service: str
    def providers(self) -> list[str]: ...
    def call(self, method: Literal['classify'], params: T_engines_2e_fes_2e_capture_T_classify_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_engines_2e_fes_2e_capture_T_classify_result: ...

class T_membership_2e_features(Protocol):
    service: str
    def providers(self) -> list[str]: ...
    @overload
    def call(self, method: Literal['check'], params: T_membership_2e_features_T_check_params, *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_membership_2e_features_T_check_result: ...
    @overload
    def call(self, method: Literal['status'], params: T_membership_2e_features_T_status_params = ..., *, provider: str | None = ..., cancel: Cancellation | None = ..., on_progress: Callable[[Any], object] | None = ...) -> T_membership_2e_features_T_status_result: ...

class ServiceConsumer:
    @overload
    def require(self, service: Literal['library']) -> T_library: ...
    @overload
    def require(self, service: Literal['application']) -> T_application: ...
    @overload
    def require(self, service: Literal['settings']) -> T_settings: ...
    @overload
    def require(self, service: Literal['texts']) -> T_texts: ...
    @overload
    def require(self, service: Literal['translation']) -> T_translation: ...
    @overload
    def require(self, service: Literal['tasks']) -> T_tasks: ...
    @overload
    def require(self, service: Literal['plugins']) -> T_plugins: ...
    @overload
    def require(self, service: Literal['overlay']) -> T_overlay: ...
    @overload
    def require(self, service: Literal['workbench']) -> T_workbench: ...
    @overload
    def require(self, service: Literal['ocr']) -> T_ocr: ...
    @overload
    def require(self, service: Literal['storage.database']) -> T_storage_2e_database: ...
    @overload
    def require(self, service: Literal['kernel.resources']) -> T_kernel_2e_resources: ...
    @overload
    def require(self, service: Literal['ocr.recognition']) -> T_ocr_2e_recognition: ...
    @overload
    def require(self, service: Literal['store.texts']) -> T_store_2e_texts: ...
    @overload
    def require(self, service: Literal['store.library']) -> T_store_2e_library: ...
    @overload
    def require(self, service: Literal['store.records']) -> T_store_2e_records: ...
    @overload
    def require(self, service: Literal['engines']) -> T_engines: ...
    @overload
    def require(self, service: Literal['kernel.storage_ready']) -> T_kernel_2e_storage_5f_ready: ...
    @overload
    def require(self, service: Literal['translation.batch']) -> T_translation_2e_batch: ...
    @overload
    def require(self, service: Literal['session']) -> T_session: ...
    @overload
    def require(self, service: Literal['translation.live']) -> T_translation_2e_live: ...
    @overload
    def require(self, service: Literal['engines.adapter']) -> T_engines_2e_adapter: ...
    @overload
    def require(self, service: Literal['kernel.data_ready']) -> T_kernel_2e_data_5f_ready: ...
    @overload
    def require(self, service: Literal['kernel.configuration']) -> T_kernel_2e_configuration: ...
    @overload
    def require(self, service: Literal['renpy.tools']) -> T_renpy_2e_tools: ...
    @overload
    def require(self, service: Literal['game.extensions']) -> T_game_2e_extensions: ...
    @overload
    def require(self, service: Literal['plugin.config']) -> T_plugin_2e_config: ...
    @overload
    def require(self, service: Literal['plugin.session']) -> T_plugin_2e_session: ...
    @overload
    def require(self, service: Literal['plugin.ui']) -> T_plugin_2e_ui: ...
    @overload
    def require(self, service: Literal['plugin.tasks']) -> T_plugin_2e_tasks: ...
    @overload
    def require(self, service: Literal['capabilities']) -> T_capabilities: ...
    @overload
    def require(self, service: Literal['library.media.source']) -> T_library_2e_media_2e_source: ...
    @overload
    def require(self, service: Literal['translation.schedule']) -> T_translation_2e_schedule: ...
    @overload
    def require(self, service: Literal['fonts']) -> T_fonts: ...
    @overload
    def require(self, service: Literal['translation.presentation']) -> T_translation_2e_presentation: ...
    @overload
    def require(self, service: Literal['builtin.channel']) -> T_builtin_2e_channel: ...
    @overload
    def require(self, service: Literal['translation.prefetch']) -> T_translation_2e_prefetch: ...
    @overload
    def require(self, service: Literal['translation.names']) -> T_translation_2e_names: ...
    @overload
    def require(self, service: Literal['fonts.adaptation']) -> T_fonts_2e_adaptation: ...
    @overload
    def require(self, service: Literal['presentation.embedded']) -> T_presentation_2e_embedded: ...
    @overload
    def require(self, service: Literal['presentation.host']) -> T_presentation_2e_host: ...
    @overload
    def require(self, service: Literal['engines.fes.capture']) -> T_engines_2e_fes_2e_capture: ...
    @overload
    def require(self, service: Literal['membership.features']) -> T_membership_2e_features: ...
    @overload
    def require(self, service: str) -> Any: ...
    def require(self, service): return self._require(service)
    def _require(self, service) -> Any: raise NotImplementedError
    @overload
    def subscribe(self, event: Literal['engines.packet'], callback: Callable[[T_engines_2e_packet_event], object]) -> Callable[[], None]: ...
    @overload
    def subscribe(self, event: Literal['settings.changed'], callback: Callable[[T_settings_2e_changed_event], object]) -> Callable[[], None]: ...
    @overload
    def subscribe(self, event: Literal['session.selected'], callback: Callable[[T_session_2e_selected_event], object]) -> Callable[[], None]: ...
    @overload
    def subscribe(self, event: Literal['session.status'], callback: Callable[[T_session_2e_status_event], object]) -> Callable[[], None]: ...
    @overload
    def subscribe(self, event: Literal['session.message'], callback: Callable[[T_session_2e_message_event], object]) -> Callable[[], None]: ...
    @overload
    def subscribe(self, event: Literal['translation.display'], callback: Callable[[T_translation_2e_display_event], object]) -> Callable[[], None]: ...
    @overload
    def subscribe(self, event: Literal['workflow.task'], callback: Callable[[T_workflow_2e_task_event], object]) -> Callable[[], None]: ...
    @overload
    def subscribe(self, event: Literal['session.invalidating'], callback: Callable[[T_session_2e_invalidating_event], object]) -> Callable[[], None]: ...
    @overload
    def subscribe(self, event: Literal['session.exited'], callback: Callable[[T_session_2e_exited_event], object]) -> Callable[[], None]: ...
    @overload
    def subscribe(self, event: Literal['session.overlay'], callback: Callable[[T_session_2e_overlay_event], object]) -> Callable[[], None]: ...
    @overload
    def subscribe(self, event: Literal['session.overlay_context'], callback: Callable[[T_session_2e_overlay_5f_context_event], object]) -> Callable[[], None]: ...
    @overload
    def subscribe(self, event: Literal['translation.texts'], callback: Callable[[T_translation_2e_texts_event], object]) -> Callable[[], None]: ...
    @overload
    def subscribe(self, event: Literal['overlay.content'], callback: Callable[[T_overlay_2e_content_event], object]) -> Callable[[], None]: ...
    @overload
    def subscribe(self, event: Literal['overlay.disconnected'], callback: Callable[[T_overlay_2e_disconnected_event], object]) -> Callable[[], None]: ...
    @overload
    def subscribe(self, event: Literal['ocr.texts'], callback: Callable[[T_ocr_2e_texts_event], object]) -> Callable[[], None]: ...
    @overload
    def subscribe(self, event: Literal['ocr.state'], callback: Callable[[T_ocr_2e_state_event], object]) -> Callable[[], None]: ...
    @overload
    def subscribe(self, event: Literal['kernel.scope_stopped'], callback: Callable[[T_kernel_2e_scope_5f_stopped_event], object]) -> Callable[[], None]: ...
    @overload
    def subscribe(self, event: Literal['engines.adapter.packet'], callback: Callable[[T_engines_2e_adapter_2e_packet_event], object]) -> Callable[[], None]: ...
    @overload
    def subscribe(self, event: Literal['records.changed'], callback: Callable[[T_records_2e_changed_event], object]) -> Callable[[], None]: ...
    @overload
    def subscribe(self, event: Literal['game.extensions.changed'], callback: Callable[[T_game_2e_extensions_2e_changed_event], object]) -> Callable[[], None]: ...
    @overload
    def subscribe(self, event: Literal['game.extensions.event'], callback: Callable[[T_game_2e_extensions_2e_event_event], object]) -> Callable[[], None]: ...
    @overload
    def subscribe(self, event: Literal['services.providers_changed'], callback: Callable[[T_services_2e_providers_5f_changed_event], object]) -> Callable[[], None]: ...
    @overload
    def subscribe(self, event: Literal['plugin.config.changed'], callback: Callable[[T_plugin_2e_config_2e_changed_event], object]) -> Callable[[], None]: ...
    @overload
    def subscribe(self, event: Literal['session.text'], callback: Callable[[T_session_2e_text_event], object]) -> Callable[[], None]: ...
    @overload
    def subscribe(self, event: Literal['plugin.task.changed'], callback: Callable[[T_plugin_2e_task_2e_changed_event], object]) -> Callable[[], None]: ...
    @overload
    def subscribe(self, event: Literal['overlay.connection'], callback: Callable[[T_overlay_2e_connection_event], object]) -> Callable[[], None]: ...
    @overload
    def subscribe(self, event: Literal['fonts.changed'], callback: Callable[[T_fonts_2e_changed_event], object]) -> Callable[[], None]: ...
    @overload
    def subscribe(self, event: Literal['translation.presentation.changed'], callback: Callable[[T_translation_2e_presentation_2e_changed_event], object]) -> Callable[[], None]: ...
    @overload
    def subscribe(self, event: Literal['builtin.quota.changed'], callback: Callable[[T_builtin_2e_quota_2e_changed_event], object]) -> Callable[[], None]: ...
    @overload
    def subscribe(self, event: Literal['translation.daily_quota.changed'], callback: Callable[[T_DailyQuotaState], object]) -> Callable[[], None]: ...
    @overload
    def subscribe(self, event: Literal['library.cleanup_progress'], callback: Callable[[T_CleanupProgress], object]) -> Callable[[], None]: ...
    def subscribe(self, event, callback): return self._subscribe(event, callback)
    def _subscribe(self, event, callback) -> Any: raise NotImplementedError
