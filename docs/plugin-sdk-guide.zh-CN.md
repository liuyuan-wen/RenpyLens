# RenpyLens 插件 SDK 指南

[English](plugin-sdk-guide.md) · [插件 UI SDK](plugin-ui.md)

第一次写插件请先看[上手指南](plugin-quickstart.zh-CN.md)：从两个文件开始，完成加载、修改、重载和打包。
本指南及 SDK、示例、协议随软件一起分发，插件页的“开发文档”打开本地副本。

RenpyLens 插件可以增加翻译引擎、工作台命令、由宿主渲染的页面和独立 Web
窗口。所有插件使用本指南定义的同一套 Python 和 Web SDK 接口。

可以从[插件开发示例](plugin-examples.zh-CN.md)中选择最接近需求的起点。

## 使用公开开发包自动化开发

Windows 便携版优先使用 `runtime/RenpyLensCLI.exe sdk <command>`。
也可用 Python 入口 `python -m renpylens_sdk <command>`，省略 `sdk` 前缀。
日常开发只需公开开发包，无需宿主源码。开发包中的 Skill 位于
`skills/renpylens-plugin-development/SKILL.md`，文档源文件为
`docs/skills/renpylens-plugin-development/SKILL.md`。
`doctor --json` 会报告实际找到的 Skill、文档、示例、解释器和宿主信息。

使用 `dev`、`verify --live` 或 `session` 联调前，请在**设置 → 游戏接入 → 本地开发工具**中
打开**启用本地插件开发服务**（默认关闭），允许本机工具临时挂载并运行可信插件代码。
离线检查无需开启服务。可随时关闭服务，开发端口会随之关闭，安装授权也会清除。

```bash
python -m renpylens_sdk doctor --json
python -m renpylens_sdk inspect --offline --summary --json
python -m renpylens_sdk inspect --summary --json
python -m renpylens_sdk inspect --event session.text --json
python -m renpylens_sdk inspect library.media.source --json
python -m renpylens_sdk create my-tool --id author.my-tool --template application --json
python -m renpylens_sdk check my-tool --json
python -m renpylens_sdk test my-tool --json
python -m renpylens_sdk verify my-tool --live --command run --config-dir PROFILE --json
python -m renpylens_sdk package my-tool output/my-tool.zip --verify --json
python -m renpylens_sdk install output/my-tool.zip --enable --config-dir PROFILE --json
python -m renpylens_sdk status author.my-tool --config-dir PROFILE --json
```

实现前先编写行为测试。生成的测试使用 `PluginTestCase`。
`renpylens_sdk.scenarios` 提供模拟的 `session.text` 序列，覆盖流式输出、刷新去重、
不同显示位置出现相同原文、会话切换和语言切换。还要测试取消和清理。
模拟测试、宿主联调和真实游戏验收须分别验证。`verify --live` 通过同一连接挂载插件、
获取命令或任务结果、收集有限的诊断信息并清理。逐阶段核对结果。
后台插件省略 `--command`，仅激活成功无法证明订阅生效。

自动化命令加上 `--json` 后返回 `{ok, command, data, error}`。检查退出码和 `ok`，
查看错误码、出错阶段及任务终态（`completed`、`failed`、`cancelled`）。
修复失败后重跑。安装超时可能导致结果不明，重试前先用 `status` 查询。
如有部分成功或清理失败，应如实报告。交互式开发使用 `dev --watch`，按 `q` 或 Ctrl+C 退出。

如需永久安装到当前配置，用户还须在同一分组打开**允许本地开发工具安装和启用插件**
（`allow_local_plugin_install`，默认关闭）。不得绕过授权。Python 插件以当前用户的系统权限运行。
源码、测试和 ZIP 中都不得包含凭据。检查打包警告，保留已验证的压缩包哈希。
经授权更新时须指定 `--replace-version VERSION`。保留其他插件、草稿和人工译文。
关闭授权不会停用已安装的插件。用 `status` 区分已安装文件与实际加载的代码，
核对就绪状态、已加载版本和代次、入口文件哈希及 `matches_installed`。
经同意重启宿主后再次核对。证据不足或仍需重启时不能判定通过。


## 按需求选择公共扩展入口

先看[生成的 API 参考](plugin-api-reference.zh-CN.md)，或运行 `python -m renpylens_sdk inspect --offline`。在线 `inspect` 还会列出实际提供者与契约版本。默认显示业务能力，`--all` 才展示基础实现替换。

| 需求 | 公共入口 | 起点 |
| --- | --- | --- |
| 无游戏也可运行的操作 | application 命令 + ui.actions | [application-command](../assets/plugin_examples/application-command/) |
| 新增封面检索网站 | library.media.source，多提供者 | [media-source](../assets/plugin_examples/media-source/) |
| 按条件选择翻译引擎 | context.translations + 固定文本仓库 | [按条件分派和保存译文](#protected-translation) |
| 观察当前对白，例如 TTS | context.session + session.text | [current-text](../assets/plugin_examples/current-text/) |
| 新翻译 API | translators + translate_batch | [http-translator](../assets/plugin_examples/http-translator/) |
| 原生／游戏端集成 | 宿主受限服务 → SDK 客户端 | game.extensions 与 plugins/ 中的两个工具插件 |

普通需求先组合现有服务和界面贡献。需要窗口、文件归属或游戏传输等原生能力时，在宿主公共服务增加受限能力，再提供 SDK 客户端；业务策略留在插件中。基础实现替换用于更换整层实现，可能要求重启。

## 命令上下文、任务与界面位置

命令 `scope` 为 `application`、`game`、`text` 或 `workbench`。应用级命令不需要游戏；游戏／文本操作在触发时、打开输入对话框前固定游戏、语言和所选原文，不会因焦点变化写入另一游戏。省略 scope 的旧命令继续沿用工作台选择与取消语义。`context.texts.open(game_id, language)` 显式打开的仓库也保持固定目标。

`context.tasks.run(command_id, game_id=..., target_lang=..., sources=...)` 返回带 `id`、`snapshot()`、`cancel()`、`wait()` 的句柄。任务拥有自己的状态、进度和结果，不占用工作台或其他插件的任务槽。每插件仍串行执行：启动命令的回调应先返回，再等待同一插件执行新命令；不要在自己的活动命令中等待新命令。长期订阅用 `context.spawn`，循环检查取消，并用 `defer` 注册释放。停止／重载统一取消和排空，迟到结果不能写入。

`context.ui.choose_file(save=False, title='选择文件', filter='*.txt')` 打开宿主对话框，取消返回空路径；`context.progress(done,total,message)` 更新本次任务进度，无需自行管理原生通信。

统一贡献引用清单中已有的命令、窗口与面板：

```json
{
  "ui": {
    "actions": [{"id":"inspect", "name":"检查", "placement":"library.game", "command":"inspect"}],
    "sections": [{"id":"details", "placement":"library.details", "panel":"details"}]
  }
}
```

位置包括 `home`、`library.game`、`library.details`、`workbench`、`texts`、`translation.services` 和 `settings`。缺少游戏／文本上下文时隐藏相应操作。面板复用声明式控件或隔离 HTML。旧 toolbar、home_actions 和面板声明适配到同一路径，页面不识别特定插件 ID。插件停止或失败后撤销操作、面板并关闭窗口。

## 自身配置，不再复制整个应用设置

`context.config.get()` 读取默认值和已保存字段；`patch({'field':value})` 只更新声明字段，与设置表单共用提交及密码保存路径。`update(transform)` 在版本冲突时重试，回调返回需更新的字段；`subscribe(callback)` 在提交后读取自身新值。

```python
values = context.config.get()
context.config.patch({'label': '我的标签'})  # label 已在 settings 声明
per_game = context.config.for_game(context.game_id)
per_game.patch({'enabled': True})
stop_listening = per_game.subscribe(lambda values: context.log('游戏设置已变化'))
```

清单 `game_settings_schema` 校验每游戏业务 JSON。局部更新保留其他插件和游戏的数据。自身配置、会话、交互、任务及能力目录为自动可用的宿主服务；`context.settings` 作为调用快照继续兼容。`context.config.shortcuts()` 读取自身声明的快捷键，并保留显式清空的按键。Ren’Py／RPGM 工具已使用这些客户端。

## 可选提供者与翻译组合

强依赖放 `services.requires`；可选来源放 `services.optional_requires`，都带版本范围。`context.require(name).providers()` 返回兼容且运行中的提供者插件 ID；`.call(method, params, provider=id)` 调用指定提供者。订阅 `services.providers_changed`，在启用、失败、停止或重载后重新发现。可选来源消失时消费者继续运行，调用端处理不可用／失败；强依赖仍阻塞激活，并在来源失败后停止消费者。它们共用本体注册表和生命周期。

VNDB、Steam 与外部封面来源实现同一 `library.media.source`（`info`、`search`、`fetch`），自动进入原有检索界面。使用来源自己的 external_id，按标准类型返回候选。media-source 示例附模拟 HTTP 和测试。

翻译组合使用 `context.translations.providers()`、`.open(provider_id)` 和 `.status(provider_id)`，按实际调用声明 `translation`、`translation.batch`、`translation.schedule` 与 `settings`。SDK 读取连接配置；宿主按连接／凭据隔离冷却，同一连接和 Key 的模型共享必要限额。委托继承取消、优先级、截止时间和任务预算，总任务配额仍跨线路生效。跨插件错误保持 `ServiceError.code/message/details`（含 retry_after/pause），批量结果保留成功条目与逐项失败。重试前可以查询线路状态；优先顺序、文件翻译、长句过滤等策略由插件实现。

## 当前对白与显示实例

`context.session.snapshot()` 读取当前上下文及文本，`games()` 读取游戏列表。在 `subscribes` 声明 `session.text`，通过 `context.session.subscribe_text(callback)` 订阅。

载荷包含 game_id、session_id、display_id、sequence、source、translation、speaker、choices、target_lang、kind、state、reason 和 origin。每次游戏翻页得到新 display_id，即使原文重复；流式片段更新同一实例，缓存命中可以立即 complete。`reason=refresh` 表示同一实例刷新，`state=cleared` 表示清空。origin 区分 game/cache/translation/stream/refresh。预取结果不充当当前对白。current-text 示例对每个完成实例只处理一次，可作为 TTS 或其他后台需求的起点。

## 浮窗与内嵌翻译

在 `services.requires` 声明 `translation.presentation`。`snapshot({})` 返回
`game_id`、实际 `mode`（`overlay` 或 `embedded`）、`preferred_mode`、`available`、
`switching` 和 `error`。游戏确认文字显示运行时就绪后，`available` 才为真。
`set_mode({"mode":"embedded"})` 在游戏执行确认后完成，成功的选择按游戏记忆；
切换失败保留原模式。订阅 `translation.presentation.changed`，打开视图时先读取快照。

使用此服务控制显示，由宿主管理原生窗口。浮窗正文显隐是独立状态。识别对白、姓名和界面文字时，要保留各自的来源和身份。界面文字不进入剧情历史。

## 在自己的目录测试和联调

完整流程见[快速开始](plugin-quickstart.zh-CN.md)。`check` 静态检查；`test` 执行自有测试，`renpylens_sdk.testing` 提供契约模拟服务、真实 httpx 模拟传输、可控事件／取消和临时数据；`doctor` 检查宿主／SDK 兼容、资源与强依赖契约版本。`dev 目录` 直接把源码挂到当前软件，`--watch` 在检查后重载生成资源，不启动第二个实例。

本机认证连接描述在所有平台上均保存在软件目录下的 `data`。显式 `--config-dir` 优先于 `RENPYLENS_CONFIG_DIR`。源码开发可在 `.renpylens-dev.json` 中设置 `data_dir`，相对路径以仓库根目录为基准。使用其他配置目录时，可以传入 `--config-dir 路径` 或设置 `RENPYLENS_CONFIG_DIR`。`--replace` 只临时替换同 ID、可热重载的外部安装版本；开发配置和数据隔离在 plugin_development/id。退出或断线会停止挂载并恢复安装版本与原启用状态，永不删除源码。保存失败保留当前代次，清理失败阻止替换／移除并明确提示；静态检查失败保留运行版本，激活失败后可修复重试。

模板包括 `application`、`text`、`translator`、`service`、`background`、`web` 和 `command` 别名。`create --template service --service library.media.source` 填入标准契约及带类型的方法骨架；create 同时生成类型和测试，修改自定义接口后用 types 重新生成。运行器自动加载随插件携带的 vendor/ 依赖。

## 独立开发入口

### 在 RenpyLens 中加载和测试

打开**插件 → 更多 → 打开插件目录**，将插件文件夹放进去，确保 `plugin.json`
直接位于该文件夹内，再点击**刷新列表**。选中插件，按需配置后启用。新插件默认停用。

修改该文件夹中的代码后，点击插件的**重新加载**测试改动；**打开文件夹**可以返回源码目录。
停用插件会停止运行；**卸载**会删除插件文件及其中的本地代码修改，保留配置和独立的插件数据目录。
卸载前请先备份修改过的代码。重新安装后，插件保持停用，需再次手动启用。
要求重启的插件会在重启 RenpyLens 后应用变更。仍被其他模块依赖或选作服务实现的插件，需要先解除使用再卸载。

分发插件时，将插件目录打包为 ZIP，`plugin.json` 位于压缩包根目录或唯一的一级文件夹中。
接收者在插件页点击**安装插件**即可安装。

### 创建和检查项目

在自己的 Python 3.11+ 环境中，从随软件附带的开发资料根目录运行
`python -m pip install ./python-sdk`。SDK 可独立于宿主运行。

```bash
python -m renpylens_sdk create my-tool --id author.my-tool --template command
python -m renpylens_sdk types my-tool
python -m renpylens_sdk check my-tool
python -m renpylens_sdk package my-tool dist/my-tool.zip
```

模板包括 `application`、`text`、`translator`、`service`、`background`、`web` 和 `command`。`types` 默认同时生成 `services_generated.py` 与 `services.d.ts`，可用 `--language python|typescript` 及 `--output` 指定单种输出。`check` 静态检查清单、依赖版本约束、入口、页面资源及已有生成类型，不导入或执行插件代码；实际运行另做契约测试。工具不自动安装插件依赖。

标准服务的 Python 参数、结果、进度和事件类型由 `services.json` 生成，包内带有 `py.typed`。`context.require('store.texts')` 自动推导方法签名。自定义服务可导入生成文件中的 `Services`，使用 `Services(context).require('author.my-tool.service')`；Web 导入生成的声明文件。两种类型都来自清单，不再另写接口定义。

自定义事件使用 `Services(context).subscribe('author.my-tool.event', callback)`，回调载荷类型也由清单推导。

## 游戏扩展与主页入口

[Ren’Py 工具](../plugins/renpylens-tools.renpy/)和
[RPG Maker MV/MZ 工具](../plugins/renpylens-tools.rpgmaker/)是完整的外部插件源码，
包含控制器、游戏脚本、语言资源和 React 设置窗口。离线开发包的 `plugins/` 中也有副本。
便携版首次启动时将这两个工具安装到用户数据目录下的 `plugins`，默认停用。主程序升级时会更新可确认未修改的旧官方版本，保留本地修改和已卸载选择。也可以在插件页导入新版 ZIP 手动更新。离线开发资料提供两套源码示例，在开发资料目录安装工作区依赖后，执行示例的前端构建即可生成 `ui` 文件。

在完整插件清单中增加以下声明：

```json
{
  "game_extensions": [{"id":"tools", "engines":["renpy"], "root":"game", "entry":"main.py"}],
  "ui": {
    "windows": [{"id":"settings", "name":"我的工具", "entry":"ui/index.html", "capabilities":["services.call", "events.subscribe"]}],
    "home_actions": [{"id":"tools", "name":"我的工具", "window":"settings"}]
  },
  "services": {"requires":{"game.extensions":">=1.0.0,<2.0.0", "settings":">=1.0.0,<2.0.0"}}
}
```

RPGM 使用 `rpgmaker_mv`、`rpgmaker_mz` 和 JavaScript 入口。一个扩展使用一种引擎运行时。
宿主校验声明目录内的全部资源，创建新的源码快照并选择游戏连接适配器。主页只渲染运行中插件
贡献的按钮，并打开声明的窗口；停用或加载失败会移除按钮、关闭窗口。

`ui.actions` 或 `ui.home_actions` 可声明 `"state":{"game_setting":"enabled"}`，
在按钮上显示“工具：开／关”。字段必须在 `game_settings_schema` 中声明为布尔类型。
按钮读取对应游戏已保存的设置，配置修改或切换游戏后自动更新；未选游戏或没有保存值时显示“关”。
这表示配置的开关状态；游戏端是否已应用仍需以执行回执为准。

`context.require('game.extensions')` 提供：

| 方法 | 参数 | 返回 |
| --- | --- | --- |
| `snapshot` | `{}` | 当前 `game`、`connection`（`disconnected`、`legacy`、`ready`）、`session_id` |
| `load` | `extension_id`、`game_id` | 属于本插件代次和游戏会话的 `{handle}` |
| `call` | `handle`、`method`、`params` | 游戏端执行完成后的 JSON 结果 |
| `unload` | `handle` | 清理完成后的最终 JSON 结果 |

等待 `ready`，订阅 `game.extensions.changed` 后重新检查连接。`legacy` 表示需要更新 Hook
并重启游戏。宿主直接处理执行回执，不依赖外部插件的串行事件处理线程；请求五秒超时，过期请求、
旧会话和旧代次失效。`game.extensions.event` 包含 `{plugin_id,handle,name,payload}`，
处理前核对插件和句柄；宿主过滤早于最近回执的旧事件。
将 `session_id` 作为不透明的连接标识。重新连接会先释放旧游戏扩展并更新此标识，
即使游戏进程没有退出，旧句柄及请求也不会复用。

Python 游戏入口实现 `activate(context)`，返回提供 `call(method,params)` 和 `close()` 的对象；
JavaScript 导出 `activate` 并返回同样的接口。两者均在游戏线程执行。Ren’Py 通过 `context.renpy`
访问引擎，共享 UI、主题及只读分析能力统一从 `renpylens_semantics.game_sdk` 导入。RPGM 在游戏
页面环境执行，可访问引擎全局变量，相对模块缓存按代次隔离。两种上下文均提供 `defer(release)`
和 `emit(name,payload)`；RPGM 另有 `theme`、子 `scope()`、
`listen(target,event,callback,capture)` 和 `replace(target,key,callback)`。
重新配置前关闭旧子作用域。释放后的函数包装即使被其他模组保留，也会变为无效包装。
关闭时释放屏幕、DOM、定时器、监听和临时效果；清理失败阻止重载、卸载并保留文件，需重启后重试。

Ren’Py 原生工具栏使用游戏端 SDK 的 `GameToolsUI` 和 `create_overlay`，统一提供闲置淡出、
悬停与按下样式、手型及拖动光标、鼠标捕获。悬停标题自动展开；离开标题、面板及连接间隙后，
按 `THEME['behavior']['collapse_delay']` 延迟收起（默认 0.6 秒），移回或正在拖动时取消收起。
移除工具栏时调用 `overlay.dismiss()`，释放其光标
注册和鼠标捕获，保留游戏原有的光标设置。

Ren’Py 工具的 `game/renpy_auto_advance.py` 演示了通过 `Preference`／`SetField` 控制原生自动前进，
沿用文本和语音计时。工具栏复用公共按钮、滑杆，通过游戏事件保存速度；停用、重载时释放自己改动
的偏好设置，保留用户后来在游戏内的调整。

两个工具插件将 `hide_name`、`hide_dialogue` 保存在每游戏设置中。主页工具控制台选择功能是否可用
（Ren’Py 的 `features.text_visibility`、RPGM 的 `features.textVisibility`），游戏内按钮通过游戏事件
分别更新隐藏状态。关闭功能会移除两个按钮并恢复原文显示，保留已保存的选择。Ren’Py 的 `game/renpy_text_visibility.py`
和 RPGM 的 `game/text_visibility.js` 仅隐藏渲染，保留原文内容与原生对话处理，停用或重载时恢复。

公开辅助类 `renpylens_sdk.game_plugin.GameExtensionPlugin` 负责单扩展的连接和配置流程，
控制服务及事件声明参照两个工具插件，在 `options` 中校验业务字段。
`payload(game_id, config)` 收到的 `config` 已是当前插件的设置，直接通过
`config.get('games', {}).get(game_id, {})` 读取每游戏选项。
使用 `context.config.for_game(game_id).patch(...)` 保存修改，保留其他插件和游戏的值。
收到游戏回执后才能表示已应用。
旧工具选项和显式取消的快捷键一次性迁移，迁移不会启用插件。

声明普通命令，并将 `ui.shortcuts` 的 `scope` 设为 `game`，即可使用公共快捷键设置及冲突检查。
桌面不执行该作用域的命令；使用 `context.config.shortcuts()` 读取绑定并传给游戏端处理。
返回值以插件内的快捷键 ID 为键，空字符串表示已取消绑定。
macOS 上保留 Ctrl/Meta 的原始含义。`renpy.tools` 是由外部 Ren’Py 插件提供的可选公共契约，
启动链不依赖它；需要调用的插件必须声明依赖。

调试流程：放入插件目录 → 刷新 → 启用 → 连接游戏。修改控制器或游戏脚本后单独重载；
前端修改需要先生成该插件的 `ui/`。连接游戏后验证已保存的选项和快捷键确实生效，
仅在未连接时启用插件不会执行 `payload`。反复测试停用、重载和清理，再打包 ZIP 并独立安装验证。
卸载保留设置和独立数据，重新安装仍停用。前端构建命令见各插件 README。翻译及预取由本体独立运行。

## 翻译请求的对话上下文

`BatchRequest.history` 是可选的 `TranslationHistoryEntry(source, translation='', character={})` 序列，
可通过 `BatchRequest.from_texts(..., history=history)` 传入。它仅供参考，不增加结果条目，也不改变进度索引。
公共批量服务在拆批、失败恢复和屏幕文本处理中保留历史；翻译插件通过 `context.history` 获取这些条目，
并自行决定如何使用。

`TranslationEntry.id` 标识独立的对白条目，同文也各有 ID。通过 `ids=` 保留宿主身份，纯文本请求为各项分配局部 ID。
`BatchRequest.histories` 可为每项提供冻结的前文（翻译插件中的 `context.histories`）；省略时使用批次 `history`。
恢复请求使用首个剩余项目的前文，保留中间命中缓存的对白。转发请求时保留 ID 和逐项前文；
返回的 `history_index` 指向其所属项目的前文。

将请求附带的前文视为该条目的固定上下文。不同分支的前文不能混用，预取结果也不能当作实际阅读记录。离线全量翻译、任意工作台条目和独立 OCR 不会自动继承实时游戏历史。

工作台文本命令可通过 `context.ids` 定位所选条目；`texts.delete_entry` 按 ID 和版本删除，迟到写入不能恢复该条目。

## 翻译字体与局部样式

`TranslationEntry.token_values`（同 `TextEntry.token_values`）默认为 `{}`，将原文占位符映射到当前示例值，供翻译器理解动态文本；输出仍须保留原占位符。转发请求时使用 `BatchRequest.from_texts(..., token_values=[...])`，每项映射独立，不将示例值直接写入译文。

`TranslationEntry.typography` 默认为 `{}`，包含基础 `font`、可选的 `speaker_font`、
`font_group` 补字引用和带 `start`、`end`、`font` 的 `spans`。字体使用宿主管理的不透明 ID。
所有范围均为 Unicode 码点的半开区间；在 JavaScript 字符串和 Qt 游标中使用前应转换偏移，
补充平面字符也遵守此规则。原文和译文始终为纯文本。

通过 `BatchRequest.from_texts(..., typographies=...)` 传入。
`BatchResult.style_spans[index]` 返回局部范围；进度和插件 `TranslationResult` 同样支持
`style_spans`。转发时同时保留这些字段、ID、历史和专名结果。旧提供器只返回文本时使用基础字体。
仓库按请求捕获的正文版本提交；人工改文清除局部范围。字体配置不改变译文缓存身份。

翻译器需要保留原文的动态占位符。缺少有效的局部样式时，仍可返回有效译文，由宿主使用基础字体。

公共 `fonts` 服务提供 `fonts.catalog`、`fonts.download`、`fonts.cancel`、`fonts.status`、`fonts.system`、`fonts.check`、
`fonts.preview`、`fonts.game_fonts` 和 `fonts.classify`；使用前声明服务依赖。`fonts.download` 仅在用户操作后调用，
固定 URL、哈希、许可和存储由宿主管理。`fonts.preview` 使用浮窗相同的 Qt 渲染器，报告实际字形来源和就绪状态；
`fonts.check` 检查目标语言固定字集及声明的补字链，不表示全部 Unicode 覆盖。
本机字体选择使用 `fonts.system` 返回的家族与字面；游戏字体及分类使用字体 ID，不传任意路径。
`fonts.classify` 按游戏保存分类纠正，空字符串恢复自动分类。通过 `fonts.changed` 刷新资源和预览。
目录及逐项许可见 [assets/fonts](../assets/fonts/catalog.json)。

## 自动收录专名

自动收录不可用时，已存译名和人工资料仍可使用。翻译插件通过 `context.extract_names` 和
`context.collect_name_translations` 获取请求开关，可在各条 `TranslationResult.name_updates` 中返回类型化更新。
转发时保留这些开关、`entity_protocol` 及已有的条目和历史索引。索引从零开始，只将更新关联到对应的成功译文。
`collect_name_translations` 关闭时，遵守人物原名设置。只返回译文的插件仍可使用。

使用角色接口编辑资料时，只提交待改字段并检查版本。省略人工备注、分类、性别等未修改字段。
在收到过期响应时，保留用户最新的修改。

工作台 `texts.clear` 默认开启 `include_names`，关闭后保留名词表。
存储 SDK 通过 `repository.clear(include_names=True)` 启用相同清理；省略该参数仍只清理正文。
名词表按游戏删除完整自动条目，包含各语言译名和备注；人工修改过名称、译名、备注、性别或分类的条目
仅在 `include_manual=True` 时删除。清理前发起的请求不能补回已删条目。
正文翻译仍只清理所选目标语言。

## 从页面或命令处理文本

要从内嵌页面启动文本处理，可给 [React 文本浏览器](../assets/plugin_examples/react-panel/)添加 `commands.run` 能力，调用 `host.commands.run(commandId)` 启动清单中声明的命令。命令可参考[文本导入导出](../assets/plugin_examples/text-roundtrip/)，声明 `workbench`，用 `context.texts.iter_entries('cached')` 读取，再用 `context.translations.apply` 保存。宿主在命令启动时捕获游戏、语言和作用域代次。`current`、`cached`、`full` 均使用该作用域，全文扫描由工作台或引擎提供。切换游戏或语言会取消旧式命令。使用显式捕获上下文的命令保留原目标。

普通服务、事件回调或后台任务显式打开固定目标：

```python
from renpylens_sdk import TranslationResult

with context.texts.open('installation-id', 'Chinese') as texts:
    for rows in texts.iter_entries(batch_size=100):
        results = [TranslationResult(row['id'], '新译文', row['source']) for row in rows]
        texts.apply(results)
```

声明依赖 `store.texts`。SDK 管理仓库与分页快照句柄、条目 ID、角色上下文和写入作用域。界面切换后，该仓库继续指向固定目标。`texts.characters` 提供内置功能使用的相同角色接口。选中文本助手需要命令上下文；宿主文件选择框可独立通过 `context.ui.choose_file()` 使用。打开仓库不会改变界面选中的游戏。

`texts.missing_entry_ids(ids)` 一次检查最多 2,000 个确切的出现 ID，无需读取完整原文与上下文；返回该仓库游戏及语言中尚不存在的 ID。

<a id="protected-translation"></a>

## 批量翻译并受保护保存

在工作台命令里声明 `settings`、`translation.batch` 和 `store.texts`。请求翻译前记录条目 ID 和版本。

```python
from renpylens_sdk import TranslationResult
from renpylens_sdk.translation_types import BatchRequest

with context.texts.open(context.game_id, context.target_lang) as texts, context.translations.open('openai') as translator:
    for rows in texts.iter_entries(batch_size=100):
        versions = {row['id']: row['version'] for row in rows}
        request = BatchRequest.from_texts(
            [row['source'] for row in rows], target_lang=context.target_lang,
            characters=[row['character'] for row in rows], ids=[row['id'] for row in rows])
        result = translator.translate_batch(request, on_progress=lambda value: context.log(value.state))
        accepted = [TranslationResult(row['id'], value, row['source'])
                    for index, (row, value) in enumerate(zip(rows, result.translations))
                    if value and index not in result.failures and index not in result.pending]
        texts.apply(accepted, expected_versions=versions)
```

唯一批量方法是 `translate_batch(request, *, on_progress=None) -> BatchResult`。译文、失败及未完成项按输入索引对应；请求错误可以与部分有效结果并存，应保留成功条目。质量和占位符校验与宿主共用，失败结果不能入库。`fill_missing` 保留已有译文，`replace_machine` 可以替换机器译文；人工编辑仍受保护，预期版本过期返回 `EDIT_CONFLICT`。

`context.translations.providers()` 依赖 `translation`，列出内置、自定义渠道及已启用的插件提供器。按句长选择引擎时，先按目标引擎对条目分组，再分别调用 `context.translations.translate_batch(request, provider_id=...)`，按原始条目 ID 对应结果。使用备用引擎时，转发原来的条目元数据，只重试尚未完成的条目，保留已成功的译文、译名更新和样式。直接或间接调用自身会返回 `REENTRANT_CALL`。

新捕获的界面条目可通过 `store.texts` 的 `texts.commit_machine(..., create_missing=True, expected_versions={entry_id: None})` 在完成后原子创建记录并写入译文，仅在该 ID 仍不存在时生效。已有或已删除条目、过期作用域和人工编辑仍受保护，因此无需先完成一次原文落盘才能发出请求。

可选 `on_progress` 回调会启用 `notify_accepted`，在完整译文通过质量和版本检查、SQL 写入成功后，持久化提交完成前收到 `{"accepted": {条目ID: 译文}}`；直接调用 JSON 接口时须设置 `notify_accepted=True`。`translation.live.interfaces_typed` 将其转为 `{"ready": {请求键: 译文}}`，供立即显示。这是完整结果，区别于模型流式片段；方法返回仍等待落盘，写入失败仍报错，不能将此通知当作持久化成功。

## 识别图像

声明依赖 `ocr.recognition` 与 `kernel.resources`：

```python
blocks = context.ocr.recognize(png_bytes, settings, progress=lambda done, total, message: context.log(message))
```

公共 OCR 客户端负责创建和释放图像句柄，将结果转为 `OcrBlock`，并保留结构化错误（`OCR_ERROR` 转为 `OcrError`）。它也接受取消信号。资源读取是有上限的整块 base64 读取，不提供 offset/limit 分页。

<a id="background-tasks"></a>

## 订阅事件与后台任务

处理对白可从[当前对白订阅](../assets/plugin_examples/current-text/)开始。处理其他事件时，在 `subscribes` 声明事件，通过 `context.subscribe('session.message', callback)` 将消息加入队列，再用 `context.spawn(operation)` 在任务上下文中处理。后台任务归属插件代次。写游戏数据时在任务内显式打开仓库，长循环检查 `task.cancelled`。`spawn` 返回取消函数。文件等资源通过 `context.defer` 登记。停止时先排空任务，再调用 `deactivate` 并逆序释放。单项释放失败后仍继续处理其余项，每项执行一次。

## 请求取消与进度

Python 客户端共用 `.service`、`.providers()` 和 `call(method, params, *, provider=None, cancel=None, on_progress=None)`。取消对象只需实现 `is_set()`，例如 `threading.Event`。方法进度遵循契约，提供器用 `context.report_progress(value)` 发送；工作台任务使用 `context.progress(done, total, message)`。

Web 使用相同服务名与方法名：

```typescript
const controller = new AbortController();
await host.services.require('translation.batch').call('translate_batch', params, {
  signal: controller.signal,
  onProgress(value) { console.log(value.index, value.text); }
});
```

`provider` 用于选择多实现扩展点。取消信号和回调不进入 JSON 参数。每个请求绑定真实插件、代次和页面实例；页面关闭、插件停止或超时会取消请求并移除进度监听，迟到消息被丢弃。回调在 RPC 读取线程和全局锁之外执行，可以调用另一个服务。Python 进度回调抛错时先取消并排空实际请求，再返回错误；无响应进程在取消宽限期后被回收。`ServiceError` 保留 `code`、`message`、`details`。

## 安装和调试

你编写的插件在安装或开发挂载后会列在「自定义插件」。清单的可选 `category` 字段描述插件用途，可选值为 `capture`、`translation`、`display`、`tools`、`library`、`core` 和 `other`。

开发时把插件文件夹复制到 RenpyLens 插件目录，打开软件的**插件**页面，填写设置并启用。提供器和工具修改代码后点击**重新加载**，基础插件修改后重启；设置和
`plugin_data/<插件 ID>` 中的数据会保留。新安装的插件默认禁用。

便携版数据统一保存在软件目录下的 `data` 中，覆盖升级时保留该文件夹。首次启动会校验并复制旧用户目录中的数据，保留原目录作为备份；已有 data 时不会覆盖或合并：

```text
data/
  config.json
  plugins/
    author.my-plugin/
      plugin.json
      plugin.py
      resources/
  plugin_data/
    author.my-plugin/
```

插件以当前用户权限运行本地 Python 代码。独立工作进程可以隔离异常和卡顿，但不是权限沙箱；只安装可信插件。

## 运行时与公开服务

宿主由小型内核和功能插件组成。内置插件默认启用，可以在核心进程运行；外部插件始终由独立进程承载，每个插件代次只有一个工作进程。两者共用服务契约、依赖解析、注册和生命周期。外部插件可以显式替换设置、存储、会话和翻译调度等基础业务服务。

参阅[插件清单](../protocol/public-plugin.json)、[公开服务及事件](../protocol/public-services.json)和 [UI 契约](../protocol/plugin-ui.json)。原生程序接入见 [IPC 协议](plugin-protocol.md)，分发许可见[插件与商业授权](plugin-licensing.md)。

任务排空超时或资源释放失败后，`PLUGIN_CLEANUP` 会持续阻止重新加载、停用再启用、依赖者激活和覆盖安装，必须重启后重试。清理只执行一次，某个回调失败仍继续释放其他资源，当前运行期间不会自动重试清理。

### 替换设置服务

声明依赖 `kernel.configuration`，通过 `snapshot` 和 `commit` 读取及保存宿主配置。提供器保留业务校验和 `locale.get`，不要自行持久化另一份完整 `config.json` 快照：

```python
configuration = context.require('kernel.configuration')
snapshot = configuration.call('snapshot')
result = configuration.call('commit', {
    'fields': {'ui_theme': 'light'},
    'expected_revision': snapshot['revision'],
})
```

两者均返回 `{values, revision}`。旧修订返回 `CONFIG_CONFLICT`，调用者应重读并核对要修改的字段；落盘失败不改变状态。`plugin_service_bindings`、`plugin_pending_bindings`、`plugin_binding_error` 仅由内核管理，公共提交返回 `CONFIG_READ_ONLY`。`settings.changed` 由内核在成功提交后统一发布 `{fields, revision}`；设置插件不自行发布，订阅者直接应用字段，不在回调内同步回读设置进程。重启后需重新获取修订号。`settings-provider` 示例只使用公开 SDK，演示最小校验和英文语言元数据；正式替换插件应补齐业务校验和语言目录。

`settings.patch` 新增可选 `expected_revision`；替换提供器收到后须原样转交 `commit`。原有调用仍可仅传 `fields`。插件管理通过修订号拒绝覆盖并发编辑的插件配置表，桌面命令名称和返回结构保持不变。

```json
{
  "id":"author.tool", "name":"My tool", "version":"1.0.0",
  "entrypoint":"plugin:Plugin",
  "services":{"provides":{"author.tool.inspect":{"version":"1.0.0","methods":{
    "length":{"params":{"type":"object","properties":{"text":{"type":"string"}},"required":["text"],"additionalProperties":false},"result":{"type":"integer"}}
  }}},"requires":{}}
}
```

```python
class Plugin:
    def activate(self, context):
        context.provide('author.tool.inspect', {'length':lambda p:len(p['text'])})
        context.defer(self.release)
    def release(self):
        pass
    def deactivate(self):
        pass
```

使用 `context.require(service).call(method, params)` 调用已声明的依赖；事件使用 `emit`/`subscribe`；后台任务使用 `context.spawn` 并检查取消。跨服务只传有限 JSON 值。宿主校验参数、返回结构并绑定调用者、代次和资源句柄；已结束请求不能通过丢弃请求身份获取后台权限。

实现已有服务时，在 `services.provides` 中用服务名和 `{}` 引用当前标准契约。基础服务替换属于进阶集成：绑定由内核管理，日常插件页不提供绑定编辑入口。通过内核管理接口保存待生效绑定并重启，迁移和健康检查通过后才确认；失败进入恢复入口并保留原绑定、原数据。提供器和工具可以在任务取消、资源释放后重载。

源码插件使用默认的 `runtime.kind: "python"`。原生扩展使用同一 Python worker，声明 `python_abi` 和支持的平台。Rust/C++ 程序使用 `runtime.kind: "executable"`，在 `targets` 中按平台指定包内程序。宿主直接启动程序，作者负责构建和准备依赖。构建要求见[原生插件指南](plugin-native.zh-CN.md)，协议一致性测试见[协议指南](plugin-protocol.md)。

自定义前端服务类型由清单生成：

```bash
python -m renpylens_sdk types path/to/plugin --language typescript --output path/to/frontend/services.d.ts
```

导入声明后，`host.services.require("author.tool.inspect").call("length", {text:"Hello"})` 自动推导参数和返回值，调用方不能自行断言返回类型。`react-panel` 示例同时展示 iframe、独立窗口、公共 UI 和类型化服务调用。Web 错误保留 `ServiceError.code`、`message`、`details`。

## 插件结构

```text
author.my-plugin/
  plugin.json
  plugin.py
  resources/          # 可选资源
  panel/              # 可选的已构建前端
```

插件 ID 应使用稳定的作者命名空间，以字母或数字开头，可包含字母、数字、点、下划线和连字符。入口格式为
`模块名:类名`，入口类必须能无参数构造。

```json
{
  "id": "author.my-plugin",
  "name": "My plugin",
  "version": "1.0.0",
  "entrypoint": "plugin:Plugin",
  "description": "Translate dialogue through my service.",
  "usage": "Configure the endpoint, enable the plugin, then select its engine.",
  "translators": [{"id": "main", "name": "My service"}],
  "commands": [{"id": "process", "name": "Process texts"}],
  "settings": [
    {"id": "endpoint", "label": "Endpoint", "type": "text", "default": ""},
    {"id": "api_key", "label": "API key", "type": "password", "default": ""}
  ]
}
```

`description`、`usage`、`template`、`locales`、
`translators`、`commands`、`settings` 和 `ui` 都是可选项。宿主发现插件时只读取
`plugin.json`，不会执行 Python 入口。一个入口类可以同时实现翻译和命令接口。

本地化文本放在 `locales.<locale>` 下，支持 `name`、`description`、`usage`
以及 `settings.<字段 ID>.label` 等键。

## 翻译引擎

在 `translators` 中声明引擎后，它在宿主中的完整 ID 为
`plugin:<插件 ID>:<引擎 ID>`。

```python
from renpylens_sdk import TranslatorPlugin, TranslationResult, to_dict


class Plugin(TranslatorPlugin):
    def translate_batch(self, entries, context):
        response = context.http.post(
            context.settings["endpoint"],
            headers={"Authorization": f"Bearer {context.settings['api_key']}"},
            json={
                "source_lang": context.source_lang,
                "target_lang": context.target_lang,
                "game_title": context.game_title,
                "entries": [to_dict(entry) for entry in entries],
            },
        )
        return [
            TranslationResult(row["id"], row["translation"])
            for row in response.json()["translations"]
        ]
```

每个输入 ID 必须恰好返回一个结果。不要修改 ID、合并条目，也不要破坏
`⟦RL_V_1⟧` 等 RenpyLens 占位符；宿主仍会执行占位符和译文质量检查。

`TextEntry` 提供 `id`、`source`、`translation`、`speaker`、`entry_type`、
`character_id` 和 `character`。`TranslationResult` 提供 `id`、`translation`
以及可选的 `source`。

`character` 包含说话人资料，以及可选的 `mentioned_characters`：原名出现在当前
条目原文中的专名资料列表。它为人物、地点、组织、事物和术语提供类型、译名及备注，不改变
条目本身的说话人。

## 工作台命令

下面的示例沿用旧的工作台范围。新命令可以按前文声明 `application`、`game` 或 `text` 范围，业务代码同样实现 `run`：

```python
from renpylens_sdk import CommandPlugin, TranslationResult


class Plugin(CommandPlugin):
    def run(self, command_id, context):
        if command_id != "process":
            raise ValueError(f"Unknown command: {command_id}")

        suffix = str(context.inputs.get("suffix", ""))
        written = 0
        for batch in context.texts.iter_entries("cached", batch_size=200):
            context.check_cancelled()
            results = [
                TranslationResult(entry.id, entry.translation + suffix, entry.source)
                for entry in batch
                if entry.translation
            ]
            if results:
                written += context.translations.apply(
                    results, mode="replace_machine"
                )["written"]
            context.progress(written, 0, f"Updated {written}")
        return {"written": written}
```

文本快照范围：

| 范围 | 内容 |
| --- | --- |
| `current` | 启动命令时选中的工作台条目 |
| `cached` | 当前游戏和目标语言的全部缓存条目 |
| `full` | 受支持游戏的全文扫描结果，并合并已有译文 |

`iter_entries()` 以每批 1–2000 条返回固定快照。依赖全文扫描前先检查
`context.capabilities["full_scan"]`。

`context.translations.providers()` 列出内置、自定义及插件提供器。使用 `translate_batch(request, provider_id=...)` 选择提供器，不改变用户当前引擎；声明 `translation`、`settings`、`translation.batch` 依赖。使用工作台隐式快照与保存的命令还需声明 `workbench`。

`apply(results, mode)` 会校验并写回译文。默认的 `fill_missing` 只填补缺失译文；
`replace_machine` 可以替换机器译文；两种模式都会保留人工编辑。单次最多写入 2000 条。

## 插件上下文

每次操作都会收到一个 `PluginContext`：

| 成员 | 用途 |
| --- | --- |
| `settings`、`inputs` | 已保存设置和本次命令的临时输入 |
| `game_id`、`game_title` | 当前游戏信息 |
| `source_lang`、`target_lang` | 当前语言范围 |
| `characters` | 当前角色信息 |
| `translator_id` | 当前使用的插件翻译引擎 |
| `resource_dir` | 插件安装目录，按只读使用 |
| `data_dir` | 插件持久数据目录 |
| `timeout` | 宿主 API 超时秒数 |
| `cancelled`、`check_cancelled()` | 协作式取消 |
| `http.get/post/request()` | 带超时限制的同步 HTTP 请求 |
| `config`、`config.for_game(id)` | 读取、局部更新和订阅插件自身设置 |
| `session` | 游戏列表、当前会话及可见文本状态与事件 |
| `tasks` | 启动命令，查询和取消独立任务句柄 |
| `ui.choose_file()` | 不依赖工作台的宿主文件选择框 |
| `choose_file()` | 旧交互命令的文件选择框；新代码使用 `ui.choose_file()` |
| `progress()` | 更新任务进度 |
| `log()` | 写入结构化应用日志 |

持久数据写入 `context.data_dir`。不要修改安装目录，也不要直接访问 RenpyLens 数据库。

`game_id` 对应一个安装版本。将多个安装版本关联到同一作品，不会合并翻译缓存、
角色数据或插件上下文。当前安装版本提交的图片会带版本标记出现在作品图库中；
作品关联不会扩大插件的访问范围。

日志级别支持 `DEBUG`、`INFO`、`WARNING` 和 `ERROR`。原文、译文、Prompt
或响应正文应标记为正文内容，让宿主按临时采集状态和脱敏规则处理：

```python
context.log(response_text, level="DEBUG", body=True)
context.log("服务就绪", event="service.ready", details={"count": 3})
```

普通异常默认保留不含正文的错误类型和调用位置。`body=True` 与 `DEBUG` 记录
仅在宿主开启十分钟的“记录翻译详情”期间采集；旧诊断设置不会启动采集。
插件身份和调用关联由宿主补充。不要将对白、提示词、响应等自由文本放进普通 `details`。
日志页的“导出诊断”包含所选运行及前一次运行、状态快照，不受当前查看筛选影响。
预期内且需要展示给用户的错误应抛出 `PluginError`；未处理异常由宿主记录。

## 封面与图库候选

插件命令及 UI 的 Python 后端可以调用 `context.media.submit(candidates)`，
每次最多提交 100 个 `MediaCandidate`。宿主填写插件来源和当前游戏身份，
校验图片并保存原图和缩略图。提交后由用户在“详细信息 → 图库”中选择，插件不能
修改条目绑定、直接更换封面或覆盖其他插件的候选。用户也可以在图库中删除图片；
刷新或重新提交已删除的候选不会将其恢复。

```python
from renpylens_sdk import MediaCandidate

context.media.submit([
    MediaCandidate(url="https://example.org/cover.jpg", kind="cover", label="封面"),
    MediaCandidate(path="images/menu.png", location="resources", kind="local_menu"),
    MediaCandidate(path="screenshots/scene.png", location="data", kind="screenshot"),
])
```

`url` 与 `path` 二选一，网址必须为 HTTPS；相对路径只能位于自身资源目录
（`resources`，默认）或数据目录（`data`）。类型支持 `cover`、`release_cover`、
`screenshot` 和 `local_menu`。可选稳定 `id` 用于更新本插件的同一个候选。
上下文取消或失效后拒绝提交。提交前检查当前上下文的
`context.capabilities["media_submit"]`。

## 设置和命令输入

插件字段支持 `text`、`password`、`integer`、`number`、`boolean`、`choice`、
`textarea`、`multiselect`、`slider` 和 `managed_choice`。数字字段可以声明
`min`、`max`、`step`，字段还可以声明 `required`、`hint` 和 `options`。

需要持久保存的值放在顶层 `settings`。只服务一次命令的临时值放在
`commands[].inputs`，运行期间通过 `context.inputs` 读取。

```json
{
  "commands": [{
    "id": "process",
    "name": "Process texts",
    "inputs": [
      {"id": "suffix", "label": "Suffix", "type": "text", "default": ""}
    ]
  }]
}
```

## 声明式 UI

标准控件、任务进度和结果足以表达功能时，优先使用声明式页面。它由宿主渲染，不需要 JavaScript 构建：

```json
{
  "ui": {
    "pages": [{
      "id": "tools",
      "name": "My tools",
      "capabilities": ["settings.read", "settings.write", "commands.run"],
      "command": "process",
      "content": [
        {"type": "field", "field": "endpoint"},
        {"type": "field", "source": "inputs", "field": "suffix"},
        {"type": "command", "label": "Run"},
        {"type": "progress"},
        {"type": "results"}
      ]
    }]
  }
}
```

布局节点包括 `group`、`row`、`column`、`collapse` 和 `tabs`；内容节点包括
`field`、`command`、`cancel`、`summary`、`progress`、`texts`、`results`
和 `preview`。`ui.pages` 用于侧栏页面，`ui.panels` 用于工作台面板。

## 自定义 Web 窗口

自定义 HTML/React 可以通过 `ui.pages` 的 `entry` 在主界面隔离 iframe 中显示，也可以通过 `ui.windows` 打开受限独立 WebView。两者共用 Web SDK 和公共 UI。页面、面板、窗口 ID 不能重复。

```json
{
  "ui": {
    "windows": [{
      "id": "editor",
      "name": "My editor",
      "entry": "panel/index.html",
      "capabilities": ["texts.read", "settings.read"]
    }]
  }
}
```

| 能力 | 可用 API |
| --- | --- |
| `settings.read` | `host.settings.get()` |
| `settings.write` | `host.settings.patch()`，同时需要 `settings.read` |
| `commands.run` | `host.commands.run()`、`host.tasks.*` |
| `texts.read` | `host.texts.query()`、`host.texts.locate()` |
| `changes.preview` | `host.changes.preview()` |
| `changes.write` | `host.changes.commit()` |
| `services.call` | `host.services.require(service).call(method, params)` |
| `events.subscribe` | `host.events.subscribe(name, callback)` |

宿主会把每次调用绑定到当前安装的插件和窗口，插件之间不能读取彼此的任务或预览。
使用 `host.context()`、`host.describe()`、`host.subscribe()` 和
`host.followTheme()` 获取上下文及生命周期更新。使用 `host.onClose()`、
`host.guardClose()` 和 `host.close()` 协调原生窗口关闭。

React 界面可以使用 `@renpylens/ui` 和 `@renpylens/web-sdk/react`。浏览器开发时可使用
`@renpylens/web-sdk/mock` 提供的 `createMockHost`；它不能作为正式运行时回退。
普通 HTML 可以直接调用较小的 `host` API，或使用模板内置的声明式渲染器。

完整说明见[插件 UI SDK](plugin-ui.md)。

自定义界面后端使用清单声明的服务，在 `activate(context)` 中注册，再通过 `host.services` 调用。页面/窗口声明 `services.call`；HTTP、文件和编译算法放在工作进程中。

## 生命周期和兼容性

原生扩展构建、可选内置通道和异步任务取消见[原生插件说明](plugin-native.zh-CN.md)。

- 导入和构造函数应保持轻量，网络和文件操作放在实际命令中。
- 长循环以及外部调用前后检查取消状态。
- 实例状态可保留到当前工作进程代次结束；重启后需要的状态写入 `data_dir`。
- RenpyLens 提供 Python 3.11+、`renpylens_sdk` 和 `httpx`。
- 可随包交付 Python 模块和匹配平台、架构、Python ABI 的原生扩展；运行时不安装 pip 依赖。
- `version` 表示插件自身的发布版本。

## 测试、打包和分发

安装 SDK 后，在自己的工作目录校验并打包：

```bash
python -m renpylens_sdk package path/to/author.my-plugin dist/author.my-plugin.zip
```

打包工具会校验 `plugin.json` 和自定义窗口入口，并排除 `node_modules`、`.git`、
`frontend`、`__pycache__` 等开发目录。用户从插件页安装 ZIP，无需安装 Node、pip
或单独的 Python。

发布前至少检查：

- 启用、禁用、重新加载、取消、无效设置和离线失败。
- 清单中声明的每项能力及作用域变化后的旧数据拒绝。
- 深浅主题、键盘操作、紧凑窗口和长文本。
- ZIP 中没有密钥、本机路径、缓存、source map、`node_modules` 或开发工具。

参阅[插件清单](../protocol/public-plugin.json)、[公开服务](../protocol/public-services.json)和 [UI 契约](../protocol/plugin-ui.json)。

### 设置目的地

`ui.settings` 保持 `{id, name, fields}` 写法，默认进入应用设置；可选 `page` 为 `application` 或 `translation`。也可用 `panel` 或 `window` 替代 `fields`，三者只能选择一个，且必须引用同一 manifest 已声明的面板、窗口或非空设置字段。例如：`{"id":"preferences","name":"偏好设置","page":"translation","window":"preferences"}`；窗口仍按原方式声明 entry 与 capabilities。宿主将同一插件在每页的设置合为一个分组，随可用性隐藏，并提供设置直达。使用 locales 中的 `ui.settings.<id>.name` 翻译标题。停用不会删除配置；没有设置的插件不必声明空目的地。
