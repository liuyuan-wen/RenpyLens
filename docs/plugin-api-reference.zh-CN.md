# 公共插件 API 参考

参阅[快速开始](plugin-quickstart.zh-CN.md)、[插件开发示例](plugin-examples.zh-CN.md)和[扩展入口指南](plugin-sdk-guide.zh-CN.md)。

`?` 表示可选字段。公开类型定义见随附的[插件协议](../protocol/public-services.json)，Python／TypeScript 类型随 SDK 分发。

```bash
python -m renpylens_sdk inspect --offline
python -m renpylens_sdk inspect library.media.source
python -m renpylens_sdk inspect --all
```

## 日常业务能力

### library — 游戏库操作

通过宿主管理、选择和启动游戏。

上下文: `application`. 请求和句柄归属插件代次；固定仓库同时绑定游戏与语言。

契约: `1.0.0`; one. 在 `services.requires` 或 `optional_requires` 声明依赖。

示例: [application-command](../assets/plugin_examples/application-command/).

| 方法 | 参数 | 返回 |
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

### settings — 应用设置服务

读取翻译连接和语言；自身配置优先用 plugin.config。

上下文: `application`. 在自身代次内读取已提交配置；替换设置实现需要重启，普通调用无需重启。

契约: `1.0.0`; one. 在 `services.requires` 或 `optional_requires` 声明依赖。

示例: [settings-provider](../assets/plugin_examples/settings-provider/).

| 方法 | 参数 | 返回 |
| --- | --- | --- |
| `settings.get` | `{  }` | `SettingsSnapshot` |
| `settings.patch` | `{ fields: object, expected_revision?: integer / null }` | `SettingsSnapshot` |
| `locale.get` | `{  }` | `{ locale: string, messages: object }` |

### texts — 交互文本操作

查询和编辑工作台文本；固定目标使用 store.texts。

上下文: `game`. 请求和句柄归属插件代次；固定仓库同时绑定游戏与语言。

契约: `1.0.0`; one. 在 `services.requires` 或 `optional_requires` 声明依赖。

示例: [text-roundtrip](../assets/plugin_examples/text-roundtrip/).

| 方法 | 参数 | 返回 |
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

### translation — 可用翻译引擎

发现内置及已启用外部引擎；批量调用使用 translation.batch。

上下文: `application`. 请求和句柄归属插件代次；固定仓库同时绑定游戏与语言。

契约: `1.0.0`; one. 在 `services.requires` 或 `optional_requires` 声明依赖。

| 方法 | 参数 | 返回 |
| --- | --- | --- |
| `translation.providers` | `{  }` | `Provider[]` |
| `translation.retranslate` | `{  }` | `OcrState / null` |
| `translation.models` | `{ provider_id: string, fields?: object }` | `string[]` |
| `translation.test` | `{ provider_id: string }` | `{ translation: string, milliseconds: integer }` |
| `translation.configure` | `{ provider_id: string, fields: object }` | `SettingsSnapshot` |

### workbench — 命令文本快照与写回

支持命令上下文中的文本快照与保护写回。

上下文: `command`. 请求和句柄归属插件代次；固定仓库同时绑定游戏与语言。

契约: `1.0.0`; one. 在 `services.requires` 或 `optional_requires` 声明依赖。

示例: [text-roundtrip](../assets/plugin_examples/text-roundtrip/).

| 方法 | 参数 | 返回 |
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

### ocr.recognition — 图像文字识别

注册识别提供者，或通过 context.ocr.recognize 识别图像。

上下文: `application`. 请求和句柄归属插件代次；固定仓库同时绑定游戏与语言。

契约: `1.0.0`; one. 在 `services.requires` 或 `optional_requires` 声明依赖。

| 方法 | 参数 | 返回 |
| --- | --- | --- |
| `recognize` | `{ image: string, settings: object }` | `{ raw: { id: string, source: string, polygon: number[][], order: integer, confidence?: number, translation?: string }[], blocks: { id: string, source: string, polygon: number[][], order: integer, confidence?: number, translation?: string }[] }` |
| `models` | `{ settings: object }` | `string[]` |

### store.texts — 固定游戏文本仓库

固定游戏与语言，读取快照并按预期版本提交。

上下文: `game`. 仓库和快照句柄绑定插件代次、游戏及语言，停止时由 SDK 释放。

契约: `1.4.0`; one. 在 `services.requires` 或 `optional_requires` 声明依赖。

| 方法 | 参数 | 返回 |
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

### translation.batch — 翻译引擎组合

创建客户端；委托继承取消、请求优先级和任务配额。

上下文: `application`. 客户端归属插件代次，用后关闭；委托调用共用原任务的取消和配额。

契约: `1.0.0`; one. 在 `services.requires` 或 `optional_requires` 声明依赖。

| 方法 | 参数 | 返回 |
| --- | --- | --- |
| `open` | `{ provider_id: string, config: object, options: { priority: foreground / background, purpose: string, quota: { id: string, rpm: number } / null } }` | `{ client: string }` |
| `close` | `{ client: string }` | `null` |
| `priority` | `{ waiting: boolean }` | `null` |
| `translate_batch` | `{ client: string, request: { entries: { source: string, character: object, id?: string, typography?: object, token_values?: object }[], source_lang: string / null, target_lang: string / null, game_title: string, history?: { source: string, translation?: string, character?: object }[], extract_names?: boolean, collect_name_translations?: boolean, histories?: { source: string, translation?: string, character?: object }[][] / null, entity_protocol?: legacy / source-v1 } }` | `{ translations: string[], failures: object, pending: integer[], error: { code: string, message: string, details: object } / null, timing: object, quota: { requests: integer, plugin_requests: integer, splits: integer, recoveries: integer }, name_updates?: NameUpdate[], speaker_translations?: object, style_spans?: object }` |

### translation.presentation — 翻译显示模式

查询或切换已接入游戏的浮窗与内嵌翻译模式。

上下文: `game`. 宿主管理游戏连接，按游戏记忆成功切换的模式；调用在游戏执行确认后完成。

契约: `1.0.0`; one. 在 `services.requires` 或 `optional_requires` 声明依赖。

| 方法 | 参数 | 返回 |
| --- | --- | --- |
| `snapshot` | `{  }` | `{ game_id: string, mode: overlay / embedded, preferred_mode: overlay / embedded, available: boolean, switching: boolean, error: string, overlay_fallback?: boolean }` |
| `set_mode` | `{ mode: overlay / embedded }` | `{ game_id: string, mode: overlay / embedded, preferred_mode: overlay / embedded, available: boolean, switching: boolean, error: string, overlay_fallback?: boolean }` |

### game.extensions — 游戏端扩展

加载清单声明的游戏端资源；句柄绑定插件代次及游戏会话。

上下文: `game`. 资源绑定插件代次及已连接的游戏会话；停用或重载前释放。

契约: `1.0.0`; one. 在 `services.requires` 或 `optional_requires` 声明依赖。

| 方法 | 参数 | 返回 |
| --- | --- | --- |
| `snapshot` | `{  }` | `{ game: Game / null, connection: disconnected / legacy / ready, session_id: string }` |
| `load` | `{ extension_id: string, game_id: string }` | `{ handle: string }` |
| `call` | `{ handle: string, method: string, params: object }` | `JSON` |
| `unload` | `{ handle: string }` | `JSON` |

### plugin.config — 自身插件配置

读取默认值及已保存字段，局部更新、每游戏配置及自身快捷键。

上下文: `application`. 请求和句柄归属插件代次；固定仓库同时绑定游戏与语言。

契约: `1.0.0`; one. SDK 自动可用，无需声明依赖。

示例: [application-command](../assets/plugin_examples/application-command/).

| 方法 | 参数 | 返回 |
| --- | --- | --- |
| `get` | `{ game_id?: string }` | `{ values: object, revision: integer }` |
| `patch` | `{ fields: object, game_id?: string, expected_revision?: integer }` | `{ values: object, revision: integer }` |
| `shortcuts` | `{  }` | `object` |

### plugin.session — 游戏与当前文本状态

读取游戏列表与当前状态；对白语义事件为 session.text。

上下文: `application`. 请求和句柄归属插件代次；固定仓库同时绑定游戏与语言。

契约: `1.0.0`; one. SDK 自动可用，无需声明依赖。

示例: [current-text](../assets/plugin_examples/current-text/).

| 方法 | 参数 | 返回 |
| --- | --- | --- |
| `snapshot` | `{  }` | `object` |
| `games` | `{  }` | `object[]` |

### plugin.ui — 宿主交互

显示原生打开/保存对话框；取消时返回空路径。

上下文: `application`. 请求和句柄归属插件代次；固定仓库同时绑定游戏与语言。

契约: `1.0.0`; one. SDK 自动可用，无需声明依赖。

示例: [application-command](../assets/plugin_examples/application-command/).

| 方法 | 参数 | 返回 |
| --- | --- | --- |
| `choose_file` | `{ save?: boolean, title?: string, filter?: string }` | `string` |

### plugin.tasks — 独立命令任务

启动、观察、取消自身代次任务；每插件同时运行一个命令。

上下文: `application`. 请求和句柄归属插件代次；固定仓库同时绑定游戏与语言。

契约: `1.0.0`; one. SDK 自动可用，无需声明依赖。

示例: [application-command](../assets/plugin_examples/application-command/).

| 方法 | 参数 | 返回 |
| --- | --- | --- |
| `run` | `{ command_id: string, inputs?: object, context?: PluginCommandContext }` | `PluginTask` |
| `get` | `{ task_id: string }` | `PluginTask` |
| `cancel` | `{ task_id: string }` | `PluginTask` |

### capabilities — 公共能力发现

读取能力目录、运行中提供者与实际契约版本。

上下文: `application`. 请求和句柄归属插件代次；固定仓库同时绑定游戏与语言。

契约: `1.0.0`; one. SDK 自动可用，无需声明依赖。

| 方法 | 参数 | 返回 |
| --- | --- | --- |
| `describe` | `{  }` | `object` |

### library.media.source — 封面检索来源

VNDB、Steam 与外部来源共同使用的多提供者检索契约。

上下文: `application`. 请求和句柄归属插件代次；固定仓库同时绑定游戏与语言。

契约: `1.0.0`; many. 在 `services.requires` 或 `optional_requires` 声明依赖。

示例: [media-source](../assets/plugin_examples/media-source/).

| 方法 | 参数 | 返回 |
| --- | --- | --- |
| `info` | `{  }` | `{ id: string, name: string }` |
| `search` | `{ query: string, steam_id?: string }` | `MediaMatch[]` |
| `fetch` | `{ external_id: string }` | `{ match: MediaMatch, items: object[], linked_steam: string[] }` |

### translation.schedule — 翻译连接冷却状态

按连接与凭据查看冷却；其他连接独立调度。

上下文: `application`. 请求和句柄归属插件代次；固定仓库同时绑定游戏与语言。

契约: `1.0.0`; one. 在 `services.requires` 或 `optional_requires` 声明依赖。

| 方法 | 参数 | 返回 |
| --- | --- | --- |
| `status` | `{ provider_id: string, config?: object }` | `{ provider_id: string, retry_after: number, ready: boolean }` |

### fonts — 翻译字体

管理目标语言字体、原生预览和游戏字体分类。

上下文: `application`. 资源共享，游戏字体分类按 game_id 保存。

契约: `1.0.0`; one. 在 `services.requires` 或 `optional_requires` 声明依赖。

| 方法 | 参数 | 返回 |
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

## 基础服务替换（进阶）

### application — 应用组合

替换应用编排；仅供深入开发。

上下文: `advanced`. 请求和句柄归属插件代次；固定仓库同时绑定游戏与语言。

契约: `1.0.0`; one. 在 `services.requires` 或 `optional_requires` 声明依赖。

| 方法 | 参数 | 返回 |
| --- | --- | --- |
| `state.get` | `{  }` | `InitialState` |
| `updates.check` | `{  }` | `UpdateInfo` |
| `instance.prepare` | `{ view?: object }` | `{ closed: boolean }` |
| `session.restore` | `{  }` | `WorkbenchView / null` |
| `diagnostics.snapshot` | `{  }` | `object` |

### tasks — 旧工作台任务

单工作台任务槽的兼容接口，新命令使用 plugin.tasks。

上下文: `game`. 请求和句柄归属插件代次；固定仓库同时绑定游戏与语言。

契约: `1.0.0`; one. 在 `services.requires` 或 `optional_requires` 声明依赖。

| 方法 | 参数 | 返回 |
| --- | --- | --- |
| `tasks.start` | `{ kind: scan / translate_cached / full_translate / retry_failed / plugin, options?: object }` | `Task` |
| `tasks.get` | `{  }` | `Task` |
| `tasks.cancel` | `{  }` | `Task` |
| `tasks.failures` | `{  }` | `{ scope: Scope, count: integer }` |
| `plugin_call` | `{ method: tasks.get / tasks.cancel / tasks.results, params: object, plugin_id: string, panel_id: string }` | `JSON` |

### plugins — 插件界面通信

带能力校验的 Web 界面通信，通常由 Web SDK 处理。

上下文: `advanced`. 请求和句柄归属插件代次；固定仓库同时绑定游戏与语言。

契约: `1.0.0`; one. 在 `services.requires` 或 `optional_requires` 声明依赖。

| 方法 | 参数 | 返回 |
| --- | --- | --- |
| `plugins.web_call` | `{ plugin_id: string, panel_id: string, method: string, params: object, instance?: string, context?: PluginCommandContext, generation?: integer }` | `JSON` |
| `plugins.examples` | `{  }` | `PluginExample[]` |
| `plugins.install_example` | `{ plugin_id: string }` | `Plugin[]` |
| `plugins.page_open` | `{ plugin_id: string, page_id: string, context?: PluginCommandContext }` | `{ instance: string, path: string, entry: string }` |
| `plugins.page_close` | `{ instance: string }` | `null` |

### overlay — 悬浮窗实现

替换原生悬浮窗渲染与控制。

上下文: `advanced`. 请求和句柄归属插件代次；固定仓库同时绑定游戏与语言。

契约: `1.0.0`; one. 在 `services.requires` 或 `optional_requires` 声明依赖。

| 方法 | 参数 | 返回 |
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

### ocr — OCR 流程实现

替换屏幕 OCR 流程；单图识别使用 ocr.recognition。

上下文: `advanced`. 请求和句柄归属插件代次；固定仓库同时绑定游戏与语言。

契约: `1.0.0`; one. 在 `services.requires` 或 `optional_requires` 声明依赖。

| 方法 | 参数 | 返回 |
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

### storage.database — 数据库实现

基础存储替换；普通插件使用仓库客户端。

上下文: `advanced`. 基础实现替换；启停与替换需要重启应用。

契约: `1.0.0`; one. 在 `services.requires` 或 `optional_requires` 声明依赖。

| 方法 | 参数 | 返回 |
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

### kernel.resources — 代次资源管理

宿主资源归属与释放；由 SDK 客户端管理句柄。

上下文: `advanced`. 请求和句柄归属插件代次；固定仓库同时绑定游戏与语言。

契约: `1.0.0`; one. 在 `services.requires` 或 `optional_requires` 声明依赖。

| 方法 | 参数 | 返回 |
| --- | --- | --- |
| `create` | `{ service: string, data: string }` | `{ handle: string }` |
| `read` | `{ handle: string }` | `{ data: string }` |
| `release` | `{ handle: string }` | `null` |

### store.library — 游戏库存储实现

替换游戏库存储；新增封面来源使用 library.media.source。

上下文: `advanced`. 基础实现替换；启停与替换需要重启应用。

契约: `1.0.0`; one. 在 `services.requires` 或 `optional_requires` 声明依赖。

| 方法 | 参数 | 返回 |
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

### store.records — 记录存储实现

替换阅读与会话记录存储。

上下文: `advanced`. 基础实现替换；启停与替换需要重启应用。

契约: `1.0.0`; one. 在 `services.requires` 或 `optional_requires` 声明依赖。

| 方法 | 参数 | 返回 |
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

### engines — 引擎流程实现

宿主引擎发现、注入、启动与传输选择。

上下文: `advanced`. 请求和句柄归属插件代次；固定仓库同时绑定游戏与语言。

契约: `1.0.0`; one. 在 `services.requires` 或 `optional_requires` 声明依赖。

| 方法 | 参数 | 返回 |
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

### kernel.storage_ready — 存储启动屏障

持久存储就绪后的内核激活屏障。

上下文: `advanced`. 请求和句柄归属插件代次；固定仓库同时绑定游戏与语言。

契约: `1.0.0`; one. 在 `services.requires` 或 `optional_requires` 声明依赖。

| 方法 | 参数 | 返回 |
| --- | --- | --- |
| `ready` | `{  }` | `boolean` |

### session — 会话生命周期实现

替换会话编排；普通观察使用 plugin.session 及事件。

上下文: `advanced`. 基础实现替换；启停与替换需要重启应用。

契约: `1.0.0`; one. 在 `services.requires` 或 `optional_requires` 声明依赖。

| 方法 | 参数 | 返回 |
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

### translation.live — 实时翻译实现

替换实时翻译、预取及显示流程。

上下文: `advanced`. 基础实现替换；启停与替换需要重启应用。

契约: `1.2.0`; one. 在 `services.requires` 或 `optional_requires` 声明依赖。

| 方法 | 参数 | 返回 |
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

### engines.adapter — 引擎适配器

提供引擎识别、文本提取与传输行为。

上下文: `advanced`. 请求和句柄归属插件代次；固定仓库同时绑定游戏与语言。

契约: `1.0.0`; many. 在 `services.requires` 或 `optional_requires` 声明依赖。

| 方法 | 参数 | 返回 |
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

### kernel.data_ready — 数据启动屏障

数据存储就绪后的内核屏障。

上下文: `advanced`. 基础实现替换；启停与替换需要重启应用。

契约: `1.0.0`; one. 在 `services.requires` 或 `optional_requires` 声明依赖。

| 方法 | 参数 | 返回 |
| --- | --- | --- |
| `ready` | `{  }` | `boolean` |

### kernel.configuration — 配置持久化实现

应用整体配置存储与版本；普通插件使用 plugin.config。

上下文: `advanced`. 基础实现替换；启停与替换需要重启应用。

契约: `1.0.0`; one. 在 `services.requires` 或 `optional_requires` 声明依赖。

示例: [settings-provider](../assets/plugin_examples/settings-provider/).

| 方法 | 参数 | 返回 |
| --- | --- | --- |
| `snapshot` | `{  }` | `ConfigurationSnapshot` |
| `commit` | `{ fields: object, expected_revision: integer }` | `ConfigurationSnapshot` |

### renpy.tools — 可选 Ren’Py 工具契约

由外部 Ren’Py 工具插件提供的可选兼容接口。

上下文: `game`. 请求和句柄归属插件代次；固定仓库同时绑定游戏与语言。

契约: `1.0.0`; one. 在 `services.requires` 或 `optional_requires` 声明依赖。

| 方法 | 参数 | 返回 |
| --- | --- | --- |
| `renpy.tools.status` | `{ game_id: string }` | `RenpyToolsStatus` |
| `renpy.tools.gallery` | `{ game_id: string, enabled: boolean }` | `RenpyToolsStatus` |
| `renpy.tools.opacity` | `{ game_id: string, value: integer }` | `RenpyToolsStatus` |

### engines.fes.capture — FES 当前按钮分类

常驻二进制仅分类当前剧情、系统及未知按钮，不返回未来对白或模拟变量。

上下文: `advanced`. 无状态请求属于调用者代次；调用前后核对资源版本与当前会话。

契约: `1.0.0`; one. 在 `services.requires` 或 `optional_requires` 声明依赖。

| 方法 | 参数 | 返回 |
| --- | --- | --- |
| `classify` | `{ revision: string, script: { macros: object, labels: object, subcommands: string[][] }, buttons: { button: string, object_index: integer }[], variables: object, local_variables: object }` | `{ revision: string, buttons: { button: string, object_index: integer, classification: story / system / unknown, stop_reason: string }[] }` |

## 官方功能兼容性

### 内置通道

通过公共 `translation` 服务选择可用的翻译渠道。渠道不可用时保留其他已配置渠道。

### 会员功能

官方功能权益由宿主管理。根据相关功能的可用状态决定是否启用入口。基础翻译和第三方插件无需官方会员权益。

### 高级剧情预取

预取可能不可用。订阅 `session.text` 获取实际显示的对白，避免把预取结果当作已读记录。

### 自动角色收录

自动收录不可用时仍可使用已存译名和人工资料。转发翻译请求和结果时保留相关开关与类型化更新。

### 字体适配

通过公共 `fonts` 服务获取字体与预览。风格适配不可用时使用当前选定的字体。

### 内嵌模式

通过公共 `translation.presentation` 服务读取实际模式及可用性。内嵌不可用时保留浮窗。

## 事件

### engines.packet — 原始引擎包

引擎适配传输数据；当前对白消费者应订阅 session.text。

订阅随插件代次结束。

`{ handle: string, packet: object }`

### settings.changed — 应用设置已提交

共享配置提交版本；自身配置使用 plugin.config.changed。

订阅随插件代次结束。

`{ fields: object, revision: integer }`

### session.selected — 当前选择游戏变化

观察新选择；显式命令或仓库目标保持固定。

订阅随插件代次结束。

`{ game_id: string }`

### session.status — 会话状态

会话编排发布的游戏连接或状态变化。

订阅随插件代次结束。

`{ key: string, params: object }`

### session.message — 已校验游戏消息

游戏协议消息，可含后台数据，并不代表当前对白。

订阅随插件代次结束。

`{ message: object }`

### workflow.task — 工作台任务进度

旧工作台任务更新；独立插件任务使用 plugin.task.changed。

订阅随插件代次结束。

`{ active: boolean }`

### session.invalidating — 游戏会话失效中

传输变化前释放会话资源。

订阅随插件代次结束。

`{  }`

### session.exited — 游戏退出

旧游戏会话已结束。

订阅随插件代次结束。

`{  }`

### session.overlay — 会话悬浮窗状态

当前会话的悬浮窗显示和交互状态。

订阅随插件代次结束。

`{  }`

### session.overlay_context — 悬浮窗游戏上下文

发送给原生悬浮窗的游戏上下文。

订阅随插件代次结束。

`{  }`

### translation.texts — 存储译文已变化

文本状态变化；可选 invalidate_ui 标记指定游戏和语言中成功替换或移除译文，供当前会话的界面缓存失效。

订阅随插件代次结束。

`{ invalidate_ui?: { game_ids: string[], target_lang: string / null } }`

### overlay.content — 悬浮窗内容

原生悬浮窗渲染内容。

订阅随插件代次结束。

`{ content: object, scope: string[] }`

### overlay.disconnected — 悬浮窗进程断开

原生悬浮窗结束或与宿主失去连接。

订阅随插件代次结束。

`{  }`

### ocr.texts — OCR 识别文本

OCR 流程识别出的屏幕文本。

订阅随插件代次结束。

`{  }`

### ocr.state — OCR 流程状态

截图识别会话状态、进度与错误。

订阅随插件代次结束。

`{ active: boolean, owns_pane: boolean }`

### engines.adapter.packet — 引擎适配输出

引擎适配器向共享会话流程输出的标准化数据包。

订阅随插件代次结束。

`{ handle: string, packet: object }`

### records.changed — 阅读记录变化

会话或阅读记录已保存，可刷新相关视图。

订阅随插件代次结束。

`{ game_id: string }`

### game.extensions.changed — 游戏扩展连接变化

兼容 Hook 就绪后协调已声明扩展。

订阅随插件代次结束。

`{ game: Game / null, connection: disconnected / legacy / ready, session_id: string }`

### game.extensions.event — 游戏扩展事件

宿主校验的插件代次及游戏会话事件。

订阅随插件代次结束。

`{ plugin_id: string, handle: string, name: string, payload: object }`

### services.providers_changed — 可用提供者变化

启用、失败、停止或重载后重新发现；可选依赖消费者继续运行。

订阅随插件代次结束。

`{ service: string, providers: string[] }`

### plugin.config.changed — 插件配置变化

只传归属、游戏和版本；context.config.subscribe 读取自身新值，不广播密码。

订阅随插件代次结束。

`{ plugin_id: string, game_id: string, revision: integer }`

示例: [application-command](../assets/plugin_examples/application-command/).

### session.text — 当前显示对白

game_id/session_id 标识会话，display_id 随游戏翻页改变，sequence 排序更新。state 区分待译、流式、完成、失败与清空；reason 区分显示、更新、刷新与清空，origin 标记来源。预取不会触发此事件。

订阅随插件代次结束。

`{ game_id: string, session_id: string, display_id: string, sequence: integer, source: string, translation: string, speaker: string, kind: dialogue / screen, state: pending / partial / complete / failed / cleared, reason: advance / update / refresh / clear, choices: string[], target_lang: string, origin?: game / cache / translation / stream / refresh }`

示例: [current-text](../assets/plugin_examples/current-text/).

### translation.presentation.changed — 翻译显示模式变化

当前游戏的实际模式、记忆偏好、运行时可用性、切换状态及最近错误。

订阅随插件代次结束；视图接入时先读取 snapshot。

`{ game_id: string, mode: overlay / embedded, preferred_mode: overlay / embedded, available: boolean, switching: boolean, error: string, overlay_fallback?: boolean }`

### plugin.task.changed — 插件任务变化

任务状态与进度带插件归属；所属代次停止后失效。

订阅随插件代次结束。

`{ plugin_id: string, task: object }`

示例: [application-command](../assets/plugin_examples/application-command/).

### overlay.connection — 字幕连接状态变化

不含显示内容的原生字幕连接状态。

订阅随插件代次结束。

`{ connected: boolean }`

### fonts.changed — 翻译字体变化

字体资源、游戏分类或预览就绪状态变化。

订阅随插件代次结束。

`{ game_id: string }`

### library.cleanup_progress — 游戏清理进度

按 cleanup_id 观察清理阶段与结果；同一操作内序号递增。

订阅随插件代次结束。

`CleanupProgress`

## 界面位置

| 位置 | 上下文 | 用途 |
| --- | --- | --- |
| `home` | application | 应用操作或面板；是否需要游戏由引用的命令决定。 |
| `library.game` | game | 对选中的游戏安装版本执行操作，触发时固定游戏 ID。 |
| `library.details` | game | 针对详情页当前展示的安装版本提供操作和面板。 |
| `workbench` | game | 工作台中的游戏处理操作，兼容旧 toolbar 声明。 |
| `texts` | text | 对固定的选中文本及其游戏、语言执行操作。 |
| `translation.services` | application | 在现有翻译服务旁提供配置操作和面板。 |
| `settings` | application | 无需游戏上下文的应用设置操作和面板。 |

操作引用清单中已声明的命令或窗口；面板引用已声明面板。缺少游戏或文本上下文时不显示相应操作。停止插件后统一撤销贡献。
