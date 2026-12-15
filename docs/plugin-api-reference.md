# Public plugin API reference

See the [quickstart](plugin-quickstart.md), [plugin examples](plugin-examples.md) and [extension guide](plugin-sdk-guide.md).

`?` marks optional fields. The [plugin protocol](../protocol/public-services.json) defines public types. Python and TypeScript types ship with the SDK.

```bash
python -m renpylens_sdk inspect --offline
python -m renpylens_sdk inspect library.media.source
python -m renpylens_sdk inspect --all
```

## Business capabilities

### library — Game library operations

List, select, launch and manage saved games through the host.

Context: `application`. Requests and handles belong to the plugin generation; fixed repositories also bind game/language.

Contract: `1.0.0`; one. Declare in `services.requires` or `optional_requires`.

Example: [application-command](../assets/plugin_examples/application-command/).

| Method | Parameters | Result |
| --- | --- | --- |
| `games.media.list` | `{ game_id: string }` | `LibraryMedia` |
| `games.media.refresh` | `{ game_id: string, provider?: string, force?: boolean, automatic?: boolean }` | `{ running: boolean }` |
| `games.media.search` | `{ game_id: string, provider: string, query: string }` | `{ matches: MediaMatch[] }` |
| `games.media.bind` | `{ game_id: string, provider: string, external_id: string }` | `{ bound: boolean }` |
| `games.media.image` | `{ game_id: string, candidate_id?: string, thumbnail?: boolean }` | `MediaImage` |
| `games.media.select` | `{ game_id: string, candidate_id: string }` | `{ found: boolean }` |
| `games.list` | `{  }` | `SavedGame[]` |
| `games.library` | `{  }` | `LibraryGame[]` |
| `games.add` | `{ paths: string[] }` | `LibraryAddResult` |
| `games.scan_start` | `{ paths: string[] }` | `LibraryScan` |
| `games.scan_status` | `{ scan_id: string }` | `LibraryScan` |
| `games.scan_cancel` | `{ scan_id: string }` | `LibraryScan` |
| `games.rename` | `{ game_id: string, title: string }` | `{ game_id: string, title: string }` |
| `games.activate` | `{ game_id: string }` | `Game` |
| `games.launch` | `{ game_id: string }` | `{ running: boolean }` |
| `games.cover` | `{ game_id: string, width?: integer, height?: integer }` | `{ data_url: string }` |
| `games.set_cover` | `{ game_id: string, path?: string }` | `{ found: boolean }` |
| `games.directory` | `{ game_id: string }` | `string` |
| `games.delete` | `{ game_id: string, delete_translations?: boolean, delete_manual?: boolean, delete_characters?: boolean, uninstall_hook?: boolean, remove_from_library?: boolean, cleanup_id?: string }` | `null` |
| `games.delete_all` | `{ delete_translations?: boolean, delete_manual?: boolean, delete_characters?: boolean, uninstall_hook?: boolean, remove_from_library?: boolean, cleanup_id?: string }` | `null` |
| `games.works` | `{  }` | `LibraryWork[]` |
| `games.details` | `{ work_id: string, game_id: string, refresh_content?: boolean }` | `GameDetails` |
| `games.details.update` | `{ work_id: string, fields: object }` | `{ updated: boolean }` |
| `games.versions.link` | `{ work_id: string, game_ids: string[] }` | `{ work_id: string }` |
| `games.versions.unlink` | `{ game_id: string }` | `{ work_id: string }` |
| `games.versions.update` | `{ game_id: string, label: string }` | `{ updated: boolean }` |
| `games.playtime` | `{ work_id: string, game_id: string, offset: integer, limit: integer }` | `Playtime` |
| `games.works.media` | `{ work_id: string, game_id: string }` | `LibraryMedia` |
| `games.works.delete` | `{ work_id: string, delete_translations: boolean, delete_manual: boolean, delete_characters?: boolean, uninstall_hook: boolean, remove_from_library: boolean, cleanup_id?: string }` | `{ deleted: boolean }` |
| `games.media.delete` | `{ game_id: string, candidate_id: string }` | `{ removed: boolean }` |
| `games.media.providers` | `{  }` | `{ id: string, name: string }[]` |
| `games.statistics` | `{ work_id: string, game_id: string }` | `{ playtime: Playtime, reading: ReadingProgress }` |
| `games.media.reorder` | `{ game_ids: string[] }` | `null` |
| `games.cleanup_status` | `{ cleanup_id: string }` | `CleanupProgress / null` |

### settings — Application settings workflow

Read shared provider settings and locale, or replace the settings workflow. Use plugin.config for your own settings.

Context: `application`. Read committed application settings during your generation. Replacing the settings implementation requires restart; consuming it does not.

Contract: `1.0.0`; one. Declare in `services.requires` or `optional_requires`.

Example: [settings-provider](../assets/plugin_examples/settings-provider/).

| Method | Parameters | Result |
| --- | --- | --- |
| `settings.get` | `{  }` | `SettingsSnapshot` |
| `settings.patch` | `{ fields: object, expected_revision?: integer / null }` | `SettingsSnapshot` |
| `locale.get` | `{  }` | `{ locale: string, messages: object }` |

### texts — Interactive text operations

Query and edit Workbench text; use store.texts for an explicitly fixed repository.

Context: `game`. Requests and handles belong to the plugin generation; fixed repositories also bind game/language.

Contract: `1.0.0`; one. Declare in `services.requires` or `optional_requires`.

Example: [text-roundtrip](../assets/plugin_examples/text-roundtrip/).

| Method | Parameters | Result |
| --- | --- | --- |
| `texts.query` | `{ game_id: string, target_lang: string, offset?: integer, limit?: integer, search?: string, status?: all / missing / manual, entry_type?: interface / story, association?: all / linked / unlinked }` | `TextPage` |
| `texts.save` | `{ game_id: string, target_lang: string, source: string, translation: string, expected_version: string, id?: string, expected_name_revision?: string }` | `TextEntry` |
| `texts.interface_name` | `{ game_id: string, target_lang: string, id: string, expected_version: string, character_id: string, expected_name_revision?: string, prefer?: interface / name }` | `TextEntry` |
| `texts.move_to_names` | `{ game_id: string, target_lang: string, id: string, expected_version: string }` | `{ character_id: string }` |
| `texts.scope` | `{ game_id: string }` | `Scope` |
| `texts.clear` | `{ include_manual?: boolean, include_names?: boolean }` | `null` |
| `characters.list` | `{ game_id: string }` | `Character[]` |
| `characters.update` | `{ game_id: string, character_id: string, gender?: string, notes?: string / null, translated_name?: string / null, display_name?: string, new_character_id?: string, entity_type?: person / place / organization / object / term / unknown / null, manual_notes?: string, auto_notes?: string, aliases?: AliasMapping[], aliases_manual?: boolean, removed_aliases?: string[], expected_revision?: string }` | `null` |
| `characters.add` | `{ game_id: string, character_id: string, display_name: string, gender: string, notes: string / null, translated_name?: string / null, entity_type?: person / place / organization / object / term / unknown }` | `null` |
| `texts.retranslate` | `{ game_id: string, target_lang: string, source: string, expected_version: string, request_id?: string, id?: string, expected_name_revision?: string }` | `TextEntry` |
| `characters.delete` | `{ game_id: string, character_id: string }` | `null` |
| `texts.delete` | `{ game_id: string, target_lang: string, id: string, expected_version: string }` | `null` |

### translation — Available translation engines

Discover built-in and enabled external engines; execute batches through translation.batch.

Context: `application`. Requests and handles belong to the plugin generation; fixed repositories also bind game/language.

Contract: `1.0.0`; one. Declare in `services.requires` or `optional_requires`.

| Method | Parameters | Result |
| --- | --- | --- |
| `translation.providers` | `{  }` | `Provider[]` |
| `translation.retranslate` | `{  }` | `OcrState / null` |
| `translation.models` | `{ provider_id: string, fields?: object }` | `string[]` |
| `translation.test` | `{ provider_id: string }` | `{ translation: string, milliseconds: integer }` |
| `translation.configure` | `{ provider_id: string, fields: object }` | `SettingsSnapshot` |

### workbench — Command text snapshots and writes

Backs context.texts and context.translations.apply in a captured command context.

Context: `command`. Requests and handles belong to the plugin generation; fixed repositories also bind game/language.

Contract: `1.0.0`; one. Declare in `services.requires` or `optional_requires`.

Example: [text-roundtrip](../assets/plugin_examples/text-roundtrip/).

| Method | Parameters | Result |
| --- | --- | --- |
| `changes.preview` | `{ results: object[] }` | `ChangePreview` |
| `changes.commit` | `{ preview_id: string, ids: string[], mode?: fill_missing / replace_machine }` | `{ written: integer }` |
| `scope` | `{  }` | `Scope` |
| `invalidate` | `{  }` | `null` |
| `refresh` | `{  }` | `null` |
| `cancel_requests` | `{  }` | `null` |
| `preview` | `{ params: object, owner: string[] / null }` | `JSON` |
| `commit` | `{ params: object, owner: string[] / null }` | `{ written: integer }` |
| `failures.clear` | `{ scope?: object, game_ids?: string[] }` | `null` |
| `command.texts.open` | `{ context: string, scope: current / cached / full }` | `{ id: string, count: integer }` |
| `command.texts.read` | `{ context: string, snapshot: string, offset: integer, limit: integer }` | `PluginTextEntry[]` |
| `command.texts.close` | `{ context: string, snapshot: string }` | `null` |
| `command.translations.apply` | `{ context: string, results: { id: string, source?: string, translation: string }[], mode: fill_missing / replace_machine }` | `{ written: integer, skipped: integer, rejected: integer }` |

### ocr.recognition — Recognize images

Register recognition providers or call context.ocr.recognize with a bounded image resource.

Context: `application`. Requests and handles belong to the plugin generation; fixed repositories also bind game/language.

Contract: `1.0.0`; one. Declare in `services.requires` or `optional_requires`.

| Method | Parameters | Result |
| --- | --- | --- |
| `recognize` | `{ image: string, settings: object }` | `{ raw: { id: string, source: string, polygon: number[][], order: integer, confidence?: number, translation?: string }[], blocks: { id: string, source: string, polygon: number[][], order: integer, confidence?: number, translation?: string }[] }` |
| `models` | `{ settings: object }` | `string[]` |

### store.texts — Fixed game text repositories

Open a game/language repository, snapshot entries and commit with expected versions.

Context: `game`. Repository and snapshot handles bind the plugin generation, game and language; the SDK releases them on stop.

Contract: `1.4.0`; one. Declare in `services.requires` or `optional_requires`.

| Method | Parameters | Result |
| --- | --- | --- |
| `texts.get` | `{ repository: string, text: string }` | `string / null` |
| `texts.get_entry` | `{ repository: string, text: string }` | `RepositoryEntry / null` |
| `texts.entry_version` | `{ repository: string, text: string }` | `string / null` |
| `texts.has_translation_or_manual` | `{ repository: string, text: string }` | `boolean` |
| `texts.is_empty` | `{ repository: string }` | `boolean` |
| `texts.has_manual_translation` | `{ repository: string, text: string }` | `boolean` |
| `texts.mark_seen` | `{ repository: string, text: string, entry_type?: string, speaker?: string, character_id?: string, id?: string, fingerprint?: string, context?: object[], metadata?: object }` | `RepositoryEntry / null` |
| `texts.save_manual_translation` | `{ repository: string, text: string, translation: string, entry_type?: string, speaker?: string, character_id?: string }` | `RepositoryEntry / null` |
| `texts.scope_token` | `{ repository: string }` | `JSON[]` |
| `texts.list_recent_entries` | `{ repository: string, limit?: integer }` | `RepositoryEntry[]` |
| `texts.clear` | `{ repository: string, include_manual?: boolean, include_names?: boolean }` | `null` |
| `texts.set_game` | `{ repository: string, game_exe: string, game_id?: string / null, migrate_legacy?: boolean, game_title?: string, game_target?: object / null, launch_path?: string, preload?: boolean }` | `null` |
| `texts.set_target_language` | `{ repository: string, target_lang: string }` | `null` |
| `texts.translation_context` | `{ repository: string, game_id: string, items: JSON[] }` | `CharacterContext[]` |
| `texts.game_revision` | `{ repository: string, game_id: string }` | `integer` |
| `texts.import_character_profiles` | `{ repository: string, game_id: string, profiles: JSON[], revision: integer }` | `null` |
| `texts.delete_game` | `{ repository: string, game_id: string, delete_translations?: boolean, delete_manual?: boolean, delete_characters?: boolean, remove_from_library?: boolean }` | `null` |
| `texts.delete_games` | `{ repository: string, game_ids: JSON[], delete_translations?: boolean, delete_manual?: boolean, delete_characters?: boolean, remove_from_library?: boolean }` | `null` |
| `texts.forget_game` | `{ repository: string, game_id: string }` | `null` |
| `texts.snapshot_entries` | `{ repository: string, game_id: string, target_lang: string }` | `RepositoryEntry[]` |
| `texts.observe_sources` | `{ repository: string, items: JSON[], scope: JSON[], preserve_metadata?: boolean }` | `null` |
| `texts.commit_machine` | `{ repository: string, items: JSON[], scope: JSON[], replace_machine?: boolean, replace_manual?: boolean, expected_versions?: object / null, strict_versions?: boolean, create_missing?: boolean, notify_accepted?: boolean, preserve_metadata?: boolean }` | `string[]` |
| `texts.query` | `{ repository: string, game_id: string, target_lang: string, offset?: integer, limit?: integer, search?: string, status?: string, entry_type?: interface / story, association?: all / linked / unlinked }` | `TextPage` |
| `texts.lookup` | `{ repository: string, game_id: string, target_lang: string, source?: string, id?: string, for_edit?: boolean }` | `RepositoryEntry / null` |
| `texts.save_edit` | `{ repository: string, game_id: string, target_lang: string, source: string, translation: string, expected_version: string, id?: string, expected_name_revision?: string, machine?: boolean }` | `TextEntry` |
| `texts.set_interface_name` | `{ repository: string, game_id: string, target_lang: string, id: string, expected_version: string, character_id: string, expected_name_revision?: string, prefer?: interface / name }` | `TextEntry` |
| `texts.move_to_names` | `{ repository: string, game_id: string, target_lang: string, id: string, expected_version: string }` | `TextEntry` |
| `texts.register_interfaces` | `{ repository: string, items: object[], scope: JSON[], collect_names: boolean }` | `{ texts: boolean, names: boolean }` |
| `texts.flush` | `{ repository: string }` | `null` |
| `characters.import_static` | `{ repository: string, game_id: string, items: JSON[] }` | `null` |
| `characters.observe` | `{ repository: string, game_id: string, items: JSON[], current?: boolean }` | `null` |
| `characters.list` | `{ repository: string, game_id: string, target_lang?: string }` | `Character[]` |
| `characters.update` | `{ repository: string, game_id: string, character_id: string, gender?: string, notes?: string / null, translated_name?: string / null, display_name?: string, new_character_id?: string, target_lang?: string, entity_type?: person / place / organization / object / term / unknown / null, manual_notes?: string, auto_notes?: string, aliases?: AliasMapping[], aliases_manual?: boolean, removed_aliases?: string[], expected_revision?: string }` | `null` |
| `characters.delete` | `{ repository: string, game_id: string, character_id: string }` | `null` |
| `characters.add` | `{ repository: string, game_id: string, character_id: string, display_name: string, gender: string, notes: string / null, translated_name?: string / null, target_lang?: string, entity_type?: person / place / organization / object / term / unknown }` | `null` |
| `characters.render_profiles` | `{ repository: string, game_id: string }` | `object[]` |
| `characters.context` | `{ repository: string, game_id: string, items: JSON[] }` | `CharacterContext[]` |
| `open` | `{ target_lang: string, parent?: string }` | `{ repository: string }` |
| `close` | `{ repository: string }` | `null` |
| `snapshot.open` | `{ repository: string, game_id: string, target_lang: string }` | `{ snapshot: string, count: integer }` |
| `snapshot.read` | `{ snapshot: string, offset: integer, limit: integer }` | `RepositoryEntry[]` |
| `snapshot.close` | `{ snapshot: string }` | `null` |
| `texts.invalidate` | `{ repository: string }` | `null` |
| `export.open` | `{  }` | `{ snapshot: string, collections: SnapshotCollection[] }` |
| `export.read` | `{ snapshot: string, collection: texts / characters, offset: integer, limit: integer }` | `Domain_texts / Domain_characters[]` |
| `export.close` | `{ snapshot: string }` | `null` |
| `import.begin` | `{ collections: SnapshotCollection[] }` | `{ transfer: string }` |
| `import.write` | `{ transfer: string, collection: texts / characters, rows: Domain_texts / Domain_characters[] }` | `null` |
| `import.prepare` | `{ transfer: string }` | `{ verified: True }` |
| `import.commit` | `{ transfer: string }` | `{ verified: True }` |
| `import.abort` | `{ transfer: string }` | `null` |
| `inventory` | `{  }` | `string[]` |
| `texts.delete_entry` | `{ repository: string, game_id: string, target_lang: string, id: string, expected_version: string }` | `null` |
| `texts.missing_entry_ids` | `{ repository: string, identities: string[] }` | `string[]` |
| `texts.accept_machine` | `{ repository: string, items: JSON[], scope: JSON[], replace_machine?: boolean, replace_manual?: boolean, expected_versions?: object / null, strict_versions?: boolean, create_missing?: boolean, notify_accepted?: boolean, preserve_metadata?: boolean }` | `string[]` |
| `texts.get_many` | `{ repository: string, ids: string[] }` | `object` |

### translation.batch — Compose translation engines

Open scoped clients; share cancellation, request priority and task budget across delegation.

Context: `application`. Clients belong to the plugin generation; close them after use. Delegated calls share the originating task's cancellation and budget.

Contract: `1.0.0`; one. Declare in `services.requires` or `optional_requires`.

| Method | Parameters | Result |
| --- | --- | --- |
| `open` | `{ provider_id: string, config: object, options: { priority: foreground / background, purpose: string, quota: { id: string, rpm: number } / null } }` | `{ client: string }` |
| `close` | `{ client: string }` | `null` |
| `priority` | `{ waiting: boolean }` | `null` |
| `translate_batch` | `{ client: string, request: { entries: { source: string, character: object, id?: string, typography?: object, token_values?: object }[], source_lang: string / null, target_lang: string / null, game_title: string, history?: { source: string, translation?: string, character?: object }[], extract_names?: boolean, collect_name_translations?: boolean, histories?: { source: string, translation?: string, character?: object }[][] / null, entity_protocol?: legacy / source-v1 } }` | `{ translations: string[], failures: object, pending: integer[], error: { code: string, message: string, details: object } / null, timing: object, quota: { requests: integer, plugin_requests: integer, splits: integer, recoveries: integer }, name_updates?: NameUpdate[], speaker_translations?: object, style_spans?: object }` |

### translation.presentation — Translation display mode

Query or switch the connected game's overlay and embedded translation modes.

Context: `game`. The host owns the game connection and remembers a successful selection per game. Calls acknowledge game execution.

Contract: `1.0.0`; one. Declare in `services.requires` or `optional_requires`.

| Method | Parameters | Result |
| --- | --- | --- |
| `snapshot` | `{  }` | `{ game_id: string, mode: overlay / embedded, preferred_mode: overlay / embedded, available: boolean, switching: boolean, error: string, overlay_fallback?: boolean }` |
| `set_mode` | `{ mode: overlay / embedded }` | `{ game_id: string, mode: overlay / embedded, preferred_mode: overlay / embedded, available: boolean, switching: boolean, error: string, overlay_fallback?: boolean }` |

### game.extensions — Connected game extensions

Load only manifest-declared game resources; handles belong to the plugin generation and game session.

Context: `game`. Loaded resources belong to the plugin generation and connected game session; release them before stop or reload.

Contract: `1.0.0`; one. Declare in `services.requires` or `optional_requires`.

| Method | Parameters | Result |
| --- | --- | --- |
| `snapshot` | `{  }` | `{ game: Game / null, connection: disconnected / legacy / ready, session_id: string }` |
| `load` | `{ extension_id: string, game_id: string }` | `{ handle: string }` |
| `call` | `{ handle: string, method: string, params: object }` | `JSON` |
| `unload` | `{ handle: string }` | `JSON` |

### plugin.config — Your plugin settings

Read defaults and saved fields, patch atomically, or use per-game settings and own shortcuts.

Context: `application`. Requests and handles belong to the plugin generation; fixed repositories also bind game/language.

Contract: `1.0.0`; one. Implicit SDK dependency.

Example: [application-command](../assets/plugin_examples/application-command/).

| Method | Parameters | Result |
| --- | --- | --- |
| `get` | `{ game_id?: string }` | `{ values: object, revision: integer }` |
| `patch` | `{ fields: object, game_id?: string, expected_revision?: integer }` | `{ values: object, revision: integer }` |
| `shortcuts` | `{  }` | `object` |

### plugin.session — Game and current-text state

Read game-library and current-session snapshots; semantic dialogue events use session.text.

Context: `application`. Requests and handles belong to the plugin generation; fixed repositories also bind game/language.

Contract: `1.0.0`; one. Implicit SDK dependency.

Example: [current-text](../assets/plugin_examples/current-text/).

| Method | Parameters | Result |
| --- | --- | --- |
| `snapshot` | `{  }` | `object` |
| `games` | `{  }` | `object[]` |

### plugin.ui — Host interaction

Show native open/save dialogs; an empty path means the user cancelled.

Context: `application`. Requests and handles belong to the plugin generation; fixed repositories also bind game/language.

Contract: `1.0.0`; one. Implicit SDK dependency.

Example: [application-command](../assets/plugin_examples/application-command/).

| Method | Parameters | Result |
| --- | --- | --- |
| `choose_file` | `{ save?: boolean, title?: string, filter?: string }` | `string` |

### plugin.tasks — Independent command tasks

Start, inspect and cancel tasks owned by this plugin generation; one active command per plugin.

Context: `application`. Requests and handles belong to the plugin generation; fixed repositories also bind game/language.

Contract: `1.0.0`; one. Implicit SDK dependency.

Example: [application-command](../assets/plugin_examples/application-command/).

| Method | Parameters | Result |
| --- | --- | --- |
| `run` | `{ command_id: string, inputs?: object, context?: PluginCommandContext }` | `PluginTask` |
| `get` | `{ task_id: string }` | `PluginTask` |
| `cancel` | `{ task_id: string }` | `PluginTask` |

### capabilities — Public capability discovery

Read this catalog, running providers and their actual contract versions.

Context: `application`. Requests and handles belong to the plugin generation; fixed repositories also bind game/language.

Contract: `1.0.0`; one. Implicit SDK dependency.

| Method | Parameters | Result |
| --- | --- | --- |
| `describe` | `{  }` | `object` |

### library.media.source — Artwork search providers

Many-provider contract used by VNDB, Steam and external sources in the same search UI.

Context: `application`. Requests and handles belong to the plugin generation; fixed repositories also bind game/language.

Contract: `1.0.0`; many. Declare in `services.requires` or `optional_requires`.

Example: [media-source](../assets/plugin_examples/media-source/).

| Method | Parameters | Result |
| --- | --- | --- |
| `info` | `{  }` | `{ id: string, name: string }` |
| `search` | `{ query: string, steam_id?: string }` | `MediaMatch[]` |
| `fetch` | `{ external_id: string }` | `{ match: MediaMatch, items: object[], linked_steam: string[] }` |

### translation.schedule — Connection cooldown state

Inspect cooldown by connection and credential identity; other connections remain independent.

Context: `application`. Requests and handles belong to the plugin generation; fixed repositories also bind game/language.

Contract: `1.0.0`; one. Declare in `services.requires` or `optional_requires`.

| Method | Parameters | Result |
| --- | --- | --- |
| `status` | `{ provider_id: string, config?: object }` | `{ provider_id: string, retry_after: number, ready: boolean }` |

### fonts — Translation fonts

Manage target-language fonts, native previews and game font categories.

Context: `application`. Resources are shared; game classifications are scoped to game_id.

Contract: `1.0.0`; one. Declare in `services.requires` or `optional_requires`.

| Method | Parameters | Result |
| --- | --- | --- |
| `fonts.catalog` | `{ target_lang: string }` | `FontCatalog` |
| `fonts.download` | `{ target_lang: string, category?: string }` | `{ id: string }` |
| `fonts.cancel` | `{ id: string }` | `null` |
| `fonts.status` | `{  }` | `FontDownload[]` |
| `fonts.system` | `{  }` | `SystemFont[]` |
| `fonts.check` | `{ target_lang: string, family: string, style: string, category?: string }` | `{ available: boolean, required: integer, missing: integer, examples: string, combined_missing?: integer, ready?: boolean }` |
| `fonts.preview` | `{ target_lang: string, category: string, text?: string, game_id?: string, font_id?: string, original?: boolean, family?: string, style?: string }` | `FontPreview` |
| `fonts.game_fonts` | `{ game_id: string }` | `GameFont[]` |
| `fonts.classify` | `{ game_id: string, id: string, category: string }` | `GameFont` |

## Infrastructure replacement (advanced)

### application — Application composition

Replace the application workflow; a foundational service for advanced authors.

Context: `advanced`. Requests and handles belong to the plugin generation; fixed repositories also bind game/language.

Contract: `1.0.0`; one. Declare in `services.requires` or `optional_requires`.

| Method | Parameters | Result |
| --- | --- | --- |
| `state.get` | `{  }` | `InitialState` |
| `updates.check` | `{  }` | `UpdateInfo` |
| `instance.prepare` | `{ view?: object }` | `{ closed: boolean }` |
| `session.restore` | `{  }` | `WorkbenchView / null` |
| `diagnostics.snapshot` | `{  }` | `object` |

### tasks — Legacy Workbench tasks

Compatibility workflow with one Workbench task slot. New commands use plugin.tasks.

Context: `game`. Requests and handles belong to the plugin generation; fixed repositories also bind game/language.

Contract: `1.0.0`; one. Declare in `services.requires` or `optional_requires`.

| Method | Parameters | Result |
| --- | --- | --- |
| `tasks.start` | `{ kind: scan / translate_cached / full_translate / retry_failed / plugin, options?: object }` | `Task` |
| `tasks.get` | `{  }` | `Task` |
| `tasks.cancel` | `{  }` | `Task` |
| `tasks.failures` | `{  }` | `{ scope: Scope, count: integer }` |
| `plugin_call` | `{ method: tasks.get / tasks.cancel / tasks.results, params: object, plugin_id: string, panel_id: string }` | `JSON` |

### plugins — Plugin window and page transport

Capability-scoped Web transport and UI grants; normally handled by the Web SDK.

Context: `advanced`. Requests and handles belong to the plugin generation; fixed repositories also bind game/language.

Contract: `1.0.0`; one. Declare in `services.requires` or `optional_requires`.

| Method | Parameters | Result |
| --- | --- | --- |
| `plugins.web_call` | `{ plugin_id: string, panel_id: string, method: string, params: object, instance?: string, context?: PluginCommandContext, generation?: integer }` | `JSON` |
| `plugins.examples` | `{  }` | `PluginExample[]` |
| `plugins.install_example` | `{ plugin_id: string }` | `Plugin[]` |
| `plugins.page_open` | `{ plugin_id: string, page_id: string, context?: PluginCommandContext }` | `{ instance: string, path: string, entry: string }` |
| `plugins.page_close` | `{ instance: string }` | `null` |

### overlay — Overlay implementation

Replace native overlay rendering and controls.

Context: `advanced`. Requests and handles belong to the plugin generation; fixed repositories also bind game/language.

Contract: `1.0.0`; one. Declare in `services.requires` or `optional_requires`.

| Method | Parameters | Result |
| --- | --- | --- |
| `overlay.toggle` | `{  }` | `{ available: boolean, visible: boolean }` |
| `overlay.reset` | `{ settings?: boolean }` | `null` |
| `overlay.shortcut` | `{ action?: toggle_overlay / toggle_overlay_passthrough }` | `ShortcutResult` |
| `overlay.interaction` | `{ passthrough: boolean }` | `OverlayInteraction` |
| `shortcuts.invoke` | `{ action: string }` | `ShortcutResult` |
| `snapshot` | `{  }` | `{ available: boolean, visible: boolean, passthrough: boolean }` |
| `ensure` | `{  }` | `null` |
| `show` | `{  }` | `object` |
| `sync_game` | `{  }` | `null` |
| `flush` | `{  }` | `null` |
| `notify` | `{ method: string, params: object }` | `null` |
| `command` | `{ method: string, params: object }` | `JSON` |

### ocr — OCR workflow implementation

Replace screen capture and live OCR workflow; use ocr.recognition to recognize an image.

Context: `advanced`. Requests and handles belong to the plugin generation; fixed repositories also bind game/language.

Contract: `1.0.0`; one. Declare in `services.requires` or `optional_requires`.

| Method | Parameters | Result |
| --- | --- | --- |
| `ocr.status` | `{  }` | `OcrState` |
| `ocr.start` | `{ automatic?: boolean }` | `OcrState` |
| `ocr.control` | `{ action: stop / pause / resume / reselect / retranslate / capture_current / refresh / toggle_pause / start_auto / adjust_region / cancel_selection }` | `OcrState` |
| `ocr.models` | `{ cancel?: boolean, verify?: boolean }` | `OcrState` |
| `ocr.preview.input` | `{ source: capture / file }` | `OcrPreview` |
| `ocr.preview.status` | `{ include_images?: boolean }` | `OcrPreview` |
| `ocr.preview.process` | `{  }` | `OcrPreview` |
| `ocr.preview.recognize` | `{  }` | `OcrPreview` |
| `ocr.preview.translate` | `{  }` | `OcrPreview` |
| `ocr.preview.cancel` | `{  }` | `OcrPreview` |
| `ocr.preview.clear` | `{  }` | `OcrPreview` |
| `ocr.vision_models` | `{  }` | `string[]` |
| `update_entry` | `{ entry: JSON }` | `null` |
| `region` | `object` | `JSON` |
| `capture_error` | `object` | `JSON` |
| `frame` | `object` | `JSON` |
| `invalidate_frame` | `object` | `JSON` |
| `ocr.result` | `{ include_image?: boolean }` | `OcrResult` |

### storage.database — Database implementation

Foundational storage replacement; ordinary plugins should use repository clients.

Context: `advanced`. Foundational replacement; enabling, disabling or replacing requires application restart.

Contract: `1.0.0`; one. Declare in `services.requires` or `optional_requires`.

| Method | Parameters | Result |
| --- | --- | --- |
| `open` | `{  }` | `{ connection: string }` |
| `execute` | `{ connection: string, statement: string, parameters: JSON[], many: boolean }` | `{ cursor: string, rowcount: integer, lastrowid: integer / null, columns: string[] }` |
| `fetch` | `{ connection: string, cursor: string, limit: integer }` | `{ rows: string / integer / number / null / boolean[][], done: boolean }` |
| `backup` | `{ connection: string, suffix: string }` | `null` |
| `commit` | `{ connection: string }` | `null` |
| `rollback` | `{ connection: string }` | `null` |
| `close` | `{ connection: string }` | `null` |
| `snapshot.open` | `{  }` | `{ snapshot: string, tables: object[], schema: string[] }` |
| `snapshot.read` | `{ snapshot: string, table: string, offset: integer, limit: integer }` | `JSON[][]` |
| `snapshot.close` | `{ snapshot: string }` | `null` |
| `import.begin` | `{ tables: object[], schema: string[] }` | `{ transfer: string }` |
| `import.write` | `{ transfer: string, table: string, rows: JSON[][] }` | `null` |
| `import.commit` | `{ transfer: string }` | `{ verified: boolean }` |
| `import.abort` | `{ transfer: string }` | `null` |
| `cursor.close` | `{ connection: string, cursor: string }` | `null` |

### kernel.resources — Generation-owned resources

Host resource ownership and release notifications; SDK clients manage handles.

Context: `advanced`. Requests and handles belong to the plugin generation; fixed repositories also bind game/language.

Contract: `1.0.0`; one. Declare in `services.requires` or `optional_requires`.

| Method | Parameters | Result |
| --- | --- | --- |
| `create` | `{ service: string, data: string }` | `{ handle: string }` |
| `read` | `{ handle: string }` | `{ data: string }` |
| `release` | `{ handle: string }` | `null` |

### store.library — Library persistence implementation

Replace game-library persistence; media providers use library.media.source instead.

Context: `advanced`. Foundational replacement; enabling, disabling or replacing requires application restart.

Contract: `1.0.0`; one. Declare in `services.requires` or `optional_requires`.

| Method | Parameters | Result |
| --- | --- | --- |
| `library.list` | `{  }` | `LibraryGame[]` |
| `library.scan` | `{ paths: JSON[] }` | `{ games: LibraryScanGame[], errors: LibraryImportError[] }` |
| `library.add` | `{ paths: JSON[] }` | `LibraryAddResult` |
| `library.launch_path` | `{ game_id: string }` | `string` |
| `library.rename` | `{ game_id: string, title: string }` | `{ game_id: string, title: string }` |
| `library.directory` | `{ game_id: string }` | `string` |
| `library.record_launch` | `{ game_id: string }` | `null` |
| `library.cover` | `{ game_id: string, width?: integer, height?: integer }` | `{ data_url: string }` |
| `library.set_cover` | `{ game_id: string, path: string }` | `{ found: boolean }` |
| `library.forget_cover` | `{ game_id: string }` | `null` |
| `details.sync` | `{ game_ids?: string[] }` | `LibraryGame[]` |
| `details.work_for` | `{ game_id: string }` | `string` |
| `details.notify` | `{ work_id: string, game_id?: string, favorite?: JSON, version_label?: string, change?: metadata / media / records }` | `null` |
| `details.versions` | `{ work_id: string }` | `LibraryVersion[]` |
| `details.list` | `{  }` | `LibraryWork[]` |
| `details.details` | `{ work_id: string, game_id?: string, refresh_content?: boolean }` | `GameDetails` |
| `details.update` | `{ work_id: string, fields: object }` | `{ updated: boolean }` |
| `details.version_update` | `{ game_id: string, label: string }` | `{ updated: boolean }` |
| `details.link` | `{ work_id: string, game_ids: JSON[], automatic?: boolean }` | `{ work_id: string }` |
| `details.unlink` | `{ game_id: string }` | `{ work_id: string }` |
| `details.suggestions` | `{ work_id: string }` | `{ work_id: string, title: string }[]` |
| `details.media_changed` | `{ game_id: string }` | `null` |
| `details.pin_cover` | `{ game_id: string, candidate_id?: string }` | `null` |
| `details.media_referenced` | `{ game_id: string }` | `boolean` |
| `details.media_list` | `{ work_id: string, game_id: string }` | `LibraryMedia` |
| `details.removed` | `{ game_ids: JSON[] }` | `null` |
| `details.delete` | `{ work_id: string }` | `string[]` |
| `details.playtime` | `{ work_id: string, game_id?: string, offset?: integer, limit?: integer }` | `Playtime` |
| `details.reading` | `{ work_id: string, game_id: string }` | `ReadingProgress` |
| `media.state` | `{ game_id: string }` | `{ bindings: object, sources: object, selected_id: string, manual?: boolean }` |
| `media.notify_changed` | `{ game_id: string }` | `null` |
| `media.list` | `{ game_id: string }` | `LibraryMedia` |
| `media.import_current` | `{ game_id: string, manual?: JSON }` | `object / null` |
| `media.refresh` | `{ game_id: string, provider?: string, force?: boolean, automatic?: boolean, priority?: boolean }` | `{ running: boolean }` |
| `media.search` | `{ game_id: string, provider: string, query: string }` | `{ matches: MediaMatch[] }` |
| `media.bind` | `{ game_id: string, provider: string, identifier: string }` | `{ bound: boolean }` |
| `media.image` | `{ game_id: string, candidate_id?: string, thumbnail?: boolean }` | `MediaImage` |
| `media.select` | `{ game_id: string, candidate_id: string, manual?: boolean, replace?: boolean }` | `{ found: boolean }` |
| `media.restore` | `{ game_id: string }` | `{ found: boolean }` |
| `media.submit` | `{ game_id: string, plugin_id: string, candidates: JSON[] }` | `{ ids: string[], submitted: integer }` |
| `media.forget` | `{ game_id: string }` | `null` |
| `media.close` | `{  }` | `null` |
| `export.open` | `{  }` | `{ snapshot: string, collections: SnapshotCollection[] }` |
| `export.read` | `{ snapshot: string, collection: games / works / versions / media / media_state, offset: integer, limit: integer }` | `Domain_games / Domain_works / Domain_versions / Domain_media / Domain_media_state[]` |
| `export.close` | `{ snapshot: string }` | `null` |
| `import.begin` | `{ collections: SnapshotCollection[] }` | `{ transfer: string }` |
| `import.write` | `{ transfer: string, collection: games / works / versions / media / media_state, rows: Domain_games / Domain_works / Domain_versions / Domain_media / Domain_media_state[] }` | `null` |
| `import.prepare` | `{ transfer: string }` | `{ verified: True }` |
| `import.commit` | `{ transfer: string }` | `{ verified: True }` |
| `import.abort` | `{ transfer: string }` | `null` |
| `metadata.register_game` | `{ game_exe: string, game_id: string, game_title?: string, game_target?: object / null, launch_path?: string }` | `null` |
| `metadata.list_saved_games` | `{ with_targets?: boolean }` | `JSON[]` |
| `metadata.get_game_target` | `{ game_id: string }` | `object / null` |
| `metadata.get_game_title` | `{ game_id: string }` | `string` |
| `metadata.delete_games` | `{ game_ids: string[], delete_all: boolean }` | `null` |
| `details.remove_media` | `{ game_id: string, candidate_id: string }` | `{ removed: boolean }` |
| `media.providers_list` | `{  }` | `{ id: string, name: string }[]` |
| `details.statistics` | `{ work_id: string, game_id: string }` | `{ playtime: Playtime, reading: ReadingProgress }` |
| `media.reorder` | `{ game_ids: string[] }` | `null` |

### store.records — Record persistence implementation

Replace reading and session record persistence.

Context: `advanced`. Foundational replacement; enabling, disabling or replacing requires application restart.

Contract: `1.0.0`; one. Declare in `services.requires` or `optional_requires`.

| Method | Parameters | Result |
| --- | --- | --- |
| `playtime.start` | `{ game_id: string, version: string }` | `null` |
| `playtime.tick` | `{  }` | `null` |
| `playtime.stop` | `{ account?: boolean }` | `null` |
| `reading.flush` | `{  }` | `null` |
| `reading.invalidate` | `{ game_id?: string }` | `null` |
| `reading.receive` | `{ game_id: string, message: object }` | `null` |
| `export.open` | `{  }` | `{ snapshot: string, collections: SnapshotCollection[] }` |
| `export.read` | `{ snapshot: string, collection: play_sessions / play_days / reading_state / reading_blocks / reading_seen, offset: integer, limit: integer }` | `Domain_play_sessions / Domain_play_days / Domain_reading_state / Domain_reading_blocks / Domain_reading_seen[]` |
| `export.close` | `{ snapshot: string }` | `null` |
| `import.begin` | `{ collections: SnapshotCollection[] }` | `{ transfer: string }` |
| `import.write` | `{ transfer: string, collection: play_sessions / play_days / reading_state / reading_blocks / reading_seen, rows: Domain_play_sessions / Domain_play_days / Domain_reading_state / Domain_reading_blocks / Domain_reading_seen[] }` | `null` |
| `import.prepare` | `{ transfer: string }` | `{ verified: True }` |
| `import.commit` | `{ transfer: string }` | `{ verified: True }` |
| `import.abort` | `{ transfer: string }` | `null` |
| `records.playtime_summary` | `{ game_ids: string[] }` | `{ game_id: string, total_seconds: number, last_at: number }[]` |
| `records.playtime` | `{ versions: { game_id: string, removed: boolean, engine?: string }[], game_id: string, offset: integer, limit: integer }` | `Playtime` |
| `records.reading` | `{ versions: { game_id: string, removed: boolean, engine?: string }[], game_id: string }` | `ReadingProgress` |
| `records.delete` | `{ game_ids: string[] }` | `null` |
| `records.recover` | `{  }` | `null` |
| `records.mark_stale` | `{ game_id: string }` | `null` |

### engines — Engine workflow implementation

Host engine discovery, injection, launch and transport selection.

Context: `advanced`. Requests and handles belong to the plugin generation; fixed repositories also bind game/language.

Contract: `1.0.0`; one. Declare in `services.requires` or `optional_requires`.

| Method | Parameters | Result |
| --- | --- | --- |
| `list` | `{  }` | `string[]` |
| `describe` | `{ engine: string }` | `EngineDescriptor` |
| `detect` | `{ path: string }` | `Game / null` |
| `install` | `{ target: Game, options: object }` | `JSON[]` |
| `uninstall` | `{ target: Game }` | `JSON[]` |
| `environment` | `{ target: Game }` | `object / null` |
| `characters` | `{ target: Game }` | `object[]` |
| `scan` | `{ target: Game }` | `null` |
| `bridge.create` | `{ target: Game, session_id: string, prefetch_count: integer }` | `{ handle: string }` |
| `process` | `{ handle: string, operation: start / status / prefetch / close / presentation, values: object }` | `{ pid: integer, exit_code: integer / null, connected: boolean } / null` |
| `attach` | `{ target: Game, options: object, pid: integer / null }` | `{ handle: string } / null` |
| `lookahead` | `{ target: Game, count: integer, message: object }` | `object[]` |

### kernel.storage_ready — Storage startup barrier

Kernel activation barrier after persistent storage is ready.

Context: `advanced`. Requests and handles belong to the plugin generation; fixed repositories also bind game/language.

Contract: `1.0.0`; one. Declare in `services.requires` or `optional_requires`.

| Method | Parameters | Result |
| --- | --- | --- |
| `ready` | `{  }` | `boolean` |

### session — Session lifecycle implementation

Replace selected-game session orchestration; observe via plugin.session and events.

Context: `advanced`. Foundational replacement; enabling, disabling or replacing requires application restart.

Contract: `1.0.0`; one. Declare in `services.requires` or `optional_requires`.

| Method | Parameters | Result |
| --- | --- | --- |
| `snapshot` | `{  }` | `{ target: Game / null, executable: string / null, launch: GameLaunch / null, installed: boolean, config_dirty: boolean, session_id: string, graph_id: string, running: boolean, restored_running: boolean, process: { pid: integer, exit_code: integer / null, connected: boolean } / null, bridge: { pid: integer, exit_code: integer / null, connected: boolean } / null }` |
| `patch` | `{ fields: { target?: Game / null, executable?: string / null, launch?: GameLaunch / null, installed?: boolean, config_dirty?: boolean, session_id?: string, graph_id?: string, running?: boolean, restored_running?: boolean } }` | `{ target: JSON, executable: JSON, launch: JSON, installed: boolean, config_dirty: boolean, session_id: string, graph_id: string, running: boolean, restored_running: boolean, process: { pid: integer, exit_code: JSON, connected: boolean } / null, bridge: { pid: integer, exit_code: JSON, connected: boolean } / null }` |
| `prefetch` | `{ operation: configure / sync }` | `null` |
| `restart_server` | `{ port: integer }` | `null` |
| `start_bridge` | `{ attach: boolean, pid: integer / null }` | `null` |
| `close_bridge` | `{  }` | `null` |
| `track_playtime` | `{  }` | `null` |
| `check_uninstall_target` | `{ target: Game }` | `null` |
| `uninstall_target` | `{ target: Game }` | `JSON[]` |
| `is_running` | `{ executable: string }` | `boolean` |
| `expected_session` | `{ session_id: string }` | `null` |
| `games.select` | `{ path: string }` | `Game` |
| `games.start` | `{  }` | `{ running: boolean }` |
| `games.disconnect` | `{ keep_selected?: boolean }` | `null` |
| `games.pick_window` | `{  }` | `{ pid: integer }` |
| `games.cancel_window_pick` | `{  }` | `null` |
| `games.attach` | `{ pid: integer }` | `{ running: boolean }` |
| `games.install_bridge` | `{  }` | `{ message: string }` |
| `games.uninstall_bridge` | `{  }` | `{ message: string }` |
| `control` | `{ command: string, payload: object }` | `JSON[]` |

### translation.live — Live translation implementation

Replace the live translation pipeline, prefetch and overlay updates.

Context: `advanced`. Foundational replacement; enabling, disabling or replacing requires application restart.

Contract: `1.2.0`; one. Declare in `services.requires` or `optional_requires`.

| Method | Parameters | Result |
| --- | --- | --- |
| `speaker_translations` | `{ items: { who: string, character_id: string }[] }` | `string[]` |
| `visible_translations` | `{  }` | `object` |
| `interfaces` | `{ game_id: string, sources: string[] }` | `object` |
| `snapshot` | `{  }` | `{ last_displayed_data: object, formatted_overlay_runs: JSON[], screen_text_active: boolean, text_generation: integer, hook_session_ready: boolean, hook_runtime_ready: boolean, hook_prefetch_control: boolean, foreground_pending: boolean, current_entry_id: string, diagnostics?: object, hook_control_session: string }` |
| `patch` | `{ fields: { last_displayed_data?: object, formatted_overlay_runs?: JSON[], screen_text_active?: boolean, text_generation?: integer, hook_session_ready?: boolean, hook_runtime_ready?: boolean, hook_prefetch_control?: boolean, foreground_pending?: boolean, hook_control_session?: string } }` | `{ last_displayed_data: object, formatted_overlay_runs: JSON[], screen_text_active: boolean, text_generation: integer, hook_session_ready: boolean, hook_runtime_ready: boolean, hook_prefetch_control: boolean, foreground_pending: boolean, current_entry_id: string, diagnostics?: object, hook_control_session: string }` |
| `reset` | `{ runtime: boolean }` | `null` |
| `control` | `{ command: string, payload: object }` | `JSON[]` |
| `message` | `{ message: object }` | `null` |
| `text` | `{ args: JSON[] }` | `null` |
| `text_event` | `{ event: object }` | `null` |
| `foreground` | `{ acquire: boolean }` | `null` |
| `rebuild` | `{  }` | `null` |
| `retranslate` | `{  }` | `null` |
| `refresh` | `{  }` | `null` |
| `shortcuts` | `{  }` | `null` |
| `ready` | `{  }` | `null` |
| `interfaces_typed` | `{ game_id: string, entries: TypedInterfaceEntry[], cached_only?: boolean, visible?: boolean }` | `object` |

### engines.adapter — Engine adapters

Contribute native engine discovery, extraction and transport behavior.

Context: `advanced`. Requests and handles belong to the plugin generation; fixed repositories also bind game/language.

Contract: `1.0.0`; many. Declare in `services.requires` or `optional_requires`.

| Method | Parameters | Result |
| --- | --- | --- |
| `list` | `{  }` | `string[]` |
| `describe` | `{ engine: string }` | `EngineDescriptor` |
| `detect` | `{ path: string }` | `Game / null` |
| `install` | `{ target: Game, options: object }` | `JSON[]` |
| `uninstall` | `{ target: Game }` | `JSON[]` |
| `environment` | `{ target: Game }` | `object / null` |
| `characters` | `{ target: Game }` | `object[]` |
| `scan` | `{ target: Game }` | `null` |
| `bridge.create` | `{ target: Game, session_id: string, prefetch_count: integer }` | `{ handle: string }` |
| `process` | `{ handle: string, operation: start / status / prefetch / close / presentation, values: object }` | `{ pid: integer, exit_code: integer / null, connected: boolean } / null` |
| `attach` | `{ target: Game, options: object, pid: integer / null }` | `{ handle: string } / null` |
| `lookahead` | `{ target: Game, count: integer, message: object }` | `object[]` |

### kernel.data_ready — Data startup barrier

Kernel barrier after data stores are ready.

Context: `advanced`. Foundational replacement; enabling, disabling or replacing requires application restart.

Contract: `1.0.0`; one. Declare in `services.requires` or `optional_requires`.

| Method | Parameters | Result |
| --- | --- | --- |
| `ready` | `{  }` | `boolean` |

### kernel.configuration — Configuration persistence implementation

Revisioned whole-application storage. Ordinary plugins use plugin.config.

Context: `advanced`. Foundational replacement; enabling, disabling or replacing requires application restart.

Contract: `1.0.0`; one. Declare in `services.requires` or `optional_requires`.

Example: [settings-provider](../assets/plugin_examples/settings-provider/).

| Method | Parameters | Result |
| --- | --- | --- |
| `snapshot` | `{  }` | `ConfigurationSnapshot` |
| `commit` | `{ fields: object, expected_revision: integer }` | `ConfigurationSnapshot` |

### renpy.tools — Optional Ren’Py tools contract

Optional compatibility API supplied by the external Ren’Py tools plugin.

Context: `game`. Requests and handles belong to the plugin generation; fixed repositories also bind game/language.

Contract: `1.0.0`; one. Declare in `services.requires` or `optional_requires`.

| Method | Parameters | Result |
| --- | --- | --- |
| `renpy.tools.status` | `{ game_id: string }` | `RenpyToolsStatus` |
| `renpy.tools.gallery` | `{ game_id: string, enabled: boolean }` | `RenpyToolsStatus` |
| `renpy.tools.opacity` | `{ game_id: string, value: integer }` | `RenpyToolsStatus` |

### engines.fes.capture — Current FES button capture

Always-on binary facts for current story, system and unknown buttons; no future dialogue or simulated variables.

Context: `advanced`. Stateless requests belong to the caller generation; validate resource revision and current session before and after the call.

Contract: `1.0.0`; one. Declare in `services.requires` or `optional_requires`.

| Method | Parameters | Result |
| --- | --- | --- |
| `classify` | `{ revision: string, script: { macros: object, labels: object, subcommands: string[][] }, buttons: { button: string, object_index: integer }[], variables: object, local_variables: object }` | `{ revision: string, buttons: { button: string, object_index: integer, classification: story / system / unknown, stop_reason: string }[] }` |

## Official feature compatibility

### Built-in channel

Use the public `translation` service to select an available channel. Keep other configured channels available when the built-in channel is unavailable.

### Membership features

The host manages official feature access. Use reported availability to enable feature controls. Basic translation and third-party plugins do not require official membership.

### Advanced story prefetching

Prefetch may be unavailable. Subscribe to `session.text` for visible dialogue and keep speculative text out of reading history.

### Automatic character collection

Saved names and manual profiles remain available when automatic collection is unavailable. Preserve the request flags and typed updates when forwarding translations.

### Font adaptation

Use the public `fonts` service for fonts and previews. Keep the selected font when adaptation is unavailable.

### Embedded mode

Use the public `translation.presentation` service to read the active mode and availability. Keep the overlay available when embedded mode is unavailable.

## Events

### engines.packet — Raw engine packet

Transport packet for engine adapters; current-dialogue consumers should subscribe to session.text.

Subscription ends with the plugin generation.

`{ handle: string, packet: object }`

### settings.changed — Application settings committed

Committed shared settings revision; own settings clients use plugin.config.changed.

Subscription ends with the plugin generation.

`{ fields: object, revision: integer }`

### session.selected — Selected game changed

Observe a new selection; explicit command/repository targets remain fixed.

Subscription ends with the plugin generation.

`{ game_id: string }`

### session.status — Session status

Game connection/status transition from session orchestration.

Subscription ends with the plugin generation.

`{ key: string, params: object }`

### session.message — Validated game message

Game protocol message, including background data; not necessarily the visible dialogue.

Subscription ends with the plugin generation.

`{ message: object }`

### workflow.task — Workbench task progress

Legacy Workbench task updates; independent plugin tasks use plugin.task.changed.

Subscription ends with the plugin generation.

`{ active: boolean }`

### session.invalidating — Game session invalidating

Release game-session resources before the transport changes.

Subscription ends with the plugin generation.

`{  }`

### session.exited — Game exited

The previous game session is no longer active.

Subscription ends with the plugin generation.

`{  }`

### session.overlay — Session overlay state

Overlay visibility and interaction state for the active session.

Subscription ends with the plugin generation.

`{  }`

### session.overlay_context — Overlay game context

Current game context supplied to the native overlay.

Subscription ends with the plugin generation.

`{  }`

### translation.texts — Stored translation entries changed

Text state changed. Optional invalidate_ui identifies successful replacements or removals in the listed game/language scopes.

Subscription ends with the plugin generation.

`{ invalidate_ui?: { game_ids: string[], target_lang: string / null } }`

### overlay.content — Overlay content

Native overlay render content.

Subscription ends with the plugin generation.

`{ content: object, scope: string[] }`

### overlay.disconnected — Overlay process disconnected

The native overlay process ended or lost its host connection.

Subscription ends with the plugin generation.

`{  }`

### ocr.texts — OCR recognized text

Recognized screen text from the OCR workflow.

Subscription ends with the plugin generation.

`{  }`

### ocr.state — OCR workflow state

Capture/recognition session state, progress and errors.

Subscription ends with the plugin generation.

`{ active: boolean, owns_pane: boolean }`

### engines.adapter.packet — Engine adapter output

Normalized packet from an engine adapter to the shared session pipeline.

Subscription ends with the plugin generation.

`{ handle: string, packet: object }`

### records.changed — Reading records changed

Session and reading records were persisted; refresh related views.

Subscription ends with the plugin generation.

`{ game_id: string }`

### game.extensions.changed — Game extension connection changed

Reconcile manifest-declared extensions when a compatible Hook becomes ready.

Subscription ends with the plugin generation.

`{ game: Game / null, connection: disconnected / legacy / ready, session_id: string }`

### game.extensions.event — Game extension event

Host-validated events owned by a plugin generation and game session.

Subscription ends with the plugin generation.

`{ plugin_id: string, handle: string, name: string, payload: object }`

### services.providers_changed — Available providers changed

Discover again after activation, failure, stopping or reload; optional consumers continue running.

Subscription ends with the plugin generation.

`{ service: string, providers: string[] }`

### plugin.config.changed — Plugin settings changed

Owner ID, optional game ID and revision only. Read your values with context.config.subscribe; secrets are not broadcast.

Subscription ends with the plugin generation.

`{ plugin_id: string, game_id: string, revision: integer }`

Example: [application-command](../assets/plugin_examples/application-command/).

### session.text — Current visible dialogue

game_id/session_id identify the session; display_id changes on each game display. sequence orders updates. state=pending/partial/complete/failed/cleared; reason=display/update/refresh/clear. origin identifies game/cache/translation/stream/refresh. Prefetch never emits here.

Subscription ends with the plugin generation.

`{ game_id: string, session_id: string, display_id: string, sequence: integer, source: string, translation: string, speaker: string, kind: dialogue / screen, state: pending / partial / complete / failed / cleared, reason: advance / update / refresh / clear, choices: string[], target_lang: string, origin?: game / cache / translation / stream / refresh }`

Example: [current-text](../assets/plugin_examples/current-text/).

### translation.presentation.changed — Translation display mode changed

Actual and preferred modes, runtime availability, switching state and the latest error for the selected game.

Subscription ends with the plugin generation. Re-read snapshot when attaching a view.

`{ game_id: string, mode: overlay / embedded, preferred_mode: overlay / embedded, available: boolean, switching: boolean, error: string, overlay_fallback?: boolean }`

### plugin.task.changed — Plugin task changed

Task state and progress carry plugin ownership; tasks expire when their plugin generation stops.

Subscription ends with the plugin generation.

`{ plugin_id: string, task: object }`

Example: [application-command](../assets/plugin_examples/application-command/).

### overlay.connection — Overlay connection changed

Native overlay connection state, without display content.

Subscription ends with the plugin generation.

`{ connected: boolean }`

### fonts.changed — Translation fonts changed

Font resources, game classifications or preview readiness changed.

Subscription ends with the plugin generation.

`{ game_id: string }`

### library.cleanup_progress — Game cleanup progress

Observe cleanup stages and results by cleanup_id; sequences are increasing within one operation.

Subscription ends with the plugin generation.

`CleanupProgress`

## UI placements

| Placement | Context | Purpose |
| --- | --- | --- |
| `home` | application | Application actions or panels; a game is optional unless required by the referenced command. |
| `library.game` | game | Actions for the selected library installation, with its game ID captured on invocation. |
| `library.details` | game | Actions and panels for the installation currently shown in game details. |
| `workbench` | game | Game-level processing beside the Workbench; legacy toolbar actions are adapted here. |
| `texts` | text | Actions for the captured selection of original texts and its game/language. |
| `translation.services` | application | Provider configuration actions and panels next to the existing translation services. |
| `settings` | application | Application-wide settings actions and panels, without requiring a game. |

Actions reference declared commands/windows; sections reference declared panels. Game/text actions require their context. All contributions disappear when the plugin stops.
