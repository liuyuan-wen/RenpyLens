[![English](https://img.shields.io/badge/Language-English-4a9eff)](README.md)

# <img src="assets/app-icon.png" width="44" align="absmiddle"/> RenpyLens

**RenpyLens** 是一款小白友好、拖入即玩的 AI 实时游戏翻译工具。无需复杂操作，拖入游戏即可借助大语言模型（LLM）将对白、人名和选项实时翻译成几乎任何语言。

界面支持简体中文、繁体中文、英语、日语、韩语和俄语。

[下载（Releases）](https://github.com/liuyuan-wen/RenpyLens/releases) · [快速上手](#quick-start) · [引擎支持](#engine-support) · [插件 SDK](docs/plugin-quickstart.zh-CN.md) · [社区与支持](#community)

<img src="assets/screenshots/readme/zh-hero.webp" alt="RenpyLens · AI 游戏伴侣" width="100%">

## ✨ 核心特性

- **拖拽启动、窗口接入与安全卸载**：把游戏 `.exe` 拖进主页点启动即可使用，已运行的游戏可通过「选择游戏窗口接入」选中窗口；不用时可一键安全卸载 Hook。
- **内置通道 + BYOK 灵活接入**：
  - **内置通道**：提供中国大陆与全球线路，开箱即用。
  - **BYOK 云端与本地模型**：支持 **OpenAI、Gemini、Anthropic Claude、DeepSeek、OpenRouter、Groq、MiniMax、硅基流动、月之暗面、xAI、阿里通义、火山引擎、智谱 AI**、本地离线 **Ollama** 以及任意 **OpenAI 兼容接口**。
- **LLM 上下文翻译与本地缓存**：借助大模型理解上下文语气而不是生硬机翻，自动通过 SQLite 缓存译文并保留人工修改，减少重复请求。

![主页拖放区域与启动按钮](assets/screenshots/readme/zh-drop-dark.webp)

## 🖥️ 浮窗与内嵌显示

**实时翻译浮窗**：实时显示译文，保留原作画面方便对照。浮窗无边框，可自由拖动、调整大小、字体和透明度。

![实时翻译浮窗与游戏内原文对照效果](assets/screenshots/readme/zh-overlay.webp)

**内嵌模式**：在浮窗工具栏切换到「内嵌模式」后，译文直接显示在游戏原有对话框中，不额外占用画面空间；开启字体适配可贴近原作字体风格，随时可切回浮窗。

![内嵌模式效果，译文直接显示在游戏原有对话框中](assets/screenshots/readme/zh-embedded.webp)

## 📖 上下文、角色管理与剧情预取

- **剧情预取**：阅读当前句时后台提前准备后续译文，支持 Ren’Py 等游戏的分支预测，减少翻页等待。
- **角色与人名表**：结合前文对话与角色设定保持人名、称呼和语气一致；支持自动收录角色与备注，也可在工作台手动修改译名、备注和译文。
- **全文扫描与批量翻译**：扫描支持的游戏剧本后，可在工作台检索、批量翻译和人工校对，支持进度查看、速率限制与取消。

![角色档案与工作台对白校对界面](assets/screenshots/readme/zh-characters.webp)

## 📚 游戏库

扫描本地目录后自动匹配封面和资料，把同一作品的不同版本归在一起，记录游玩时间、上次启动时间与阅读进度。

![游戏库深色界面展示](assets/screenshots/readme/zh-library-dark.webp)

<a id="quick-start"></a>

## 🎮 快速上手

1. **打开软件**：从 [Releases](https://github.com/liuyuan-wen/RenpyLens/releases) 下载完整便携包 `RenpyLens_vX.Y.Z_windows_x64.zip`，完整解压到可写的固定目录，再运行 `RenpyLens.exe`。
2. **拖入游戏**：把游戏拖到「主页」，选好源语言和目标语言，点击**装载 Hook 并启动游戏**（或使用**选择游戏窗口接入**）。
3. **开始阅读**：进游戏后译文会出现在浮窗中（未显示时可点主页的**显示浮窗**），支持内嵌的游戏可在浮窗工具栏切换显示方式。

> **模型建议：** 实时翻译更适合不会输出长篇思维链、或能够关闭思考的模型。如果服务商无法关闭这类输出，翻译延迟会增加，推理内容也可能混入译文。

支持 Windows 10/11 x64（需要 [Microsoft Edge WebView2](https://developer.microsoft.com/en-us/microsoft-edge/webview2/)）；历史 macOS 构建可在 [Releases](https://github.com/liuyuan-wen/RenpyLens/releases) 中获取。

### 如何更新（Windows）

- **首次安装 / 从 v2.0.0 及更早版本升级**：从 [Releases](https://github.com/liuyuan-wen/RenpyLens/releases) 下载完整包 **`RenpyLens_vX.Y.Z_windows_x64.zip`**，全部解压到固定目录后运行 `RenpyLens.exe` 即可。旧版存放在 C 盘的数据会自动迁移到软件目录的 `data/` 文件夹（若旧版目录本身自带 `data/`，直接复制过来再启动）。
- **v2.1.0 及之后版本**：直接在软件内打开 **「关于 → 检查更新」**，点击下载并在完成后 **重启并更新** 即可原地升级（无需手动覆盖，设置、游戏库与人工译文都会保留；若正在翻译游戏，先在软件内断开游戏接入即可，无需关闭游戏）。

> **下载提示：** Releases 里的 `*_app_patch.zip`、`latest.json`、`latest.json.sig` 仅供软件内自动更新使用，手动下载时只需下载 `RenpyLens_vX.Y.Z_windows_x64.zip`。

<a id="engine-support"></a>

## 🎯 引擎支持

当前主要支持 **Ren’Py** 和 **RPG Maker（MV / MZ / VX Ace）**；**KiriKiri 2/Z、Unity、Godot、Artemis、CatSystem2** 等其他常见引擎已初步适配，仍在持续优化中。

遇到暂未适配的游戏或图片里的文字时，可框选区域开启**持续屏幕 OCR**（支持本地与云端识别），画面文字变化时会自动识别翻译。

## 🧩 一切皆插件

RenpyLens 的界面、引擎适配、翻译通道、封面检索、OCR 与游戏内工具均基于同一套插件架构构建，内部功能与第三方插件使用相同的公开接口，无需修改软件本体即可自由扩展：

- **自定义服务与数据源**：接入自己的 HTTP 翻译接口、组合多条翻译路线，或为游戏库新增封面检索源。
- **联动实时对白**：订阅当前对白与译文事件，接入语音朗读（TTS）或记录工具。
- **扩展工作台与界面**：添加文本导入导出、批量检查等命令，并用声明式控件、HTML 或 React 在主页、游戏库、工作台或独立窗口中挂载界面。
- **游戏内工具与底层替换**：像随附的 **Ren’Py 工具**与 **RPGM 工具**（如隐藏原文、自动前进、修改金钱等）一样扩展游戏内交互，有需要时也可替换底层基础服务。

在「插件 → 安装插件」中选择 ZIP 即可安装启用；点击「插件 → 开发文档」可获取独立离线开发包（含 Python / Web SDK、热重载调试工具与示例）。仅使用[插件例外](LICENSE-PLUGIN-EXCEPTION.md)涵盖公开接口的独立插件，可自由选择开源或闭源、免费或收费。

[快速入门](docs/plugin-quickstart.zh-CN.md) · [示例说明](docs/plugin-examples.zh-CN.md) · [SDK 指南](docs/plugin-sdk-guide.zh-CN.md) · [API 参考](docs/plugin-api-reference.zh-CN.md) · [UI SDK](docs/plugin-ui.md) · [示例源码](assets/plugin_examples)

## 📄 开源免费与会员

软件本体基于 [GPLv3](LICENSE) 与 [RenpyLens 插件例外](LICENSE-PLUGIN-EXCEPTION.md) 开源，核心功能全部免费。会员用于支持项目维护，提供更高额度的内置通道以及四项官方扩展（高级剧情预取、自动角色收录、内嵌模式与字体适配，应用内提供一次性 3 天试用）。这些会员功能均仅以可选插件的形式提供——无需会员即可使用完整本体，也可在「插件」页面随时手动关闭它们。[会员页面](https://www-map.h53633179.nyat.app:58385/member) · [组件许可说明](docs/plugin-licensing.md)

<a id="community"></a>

## 💬 社区与支持

[Discord](https://discord.gg/c4putqY5zs) · [问题反馈](https://github.com/liuyuan-wen/RenpyLens/issues) · QQ 交流群 `1058127921`

## 🆕 版本更新

### v2.1.2（最新）

- 新增便携版整包升级自动迁移，支持跨目录记录与同级旧版目录自动发现。
- 迁移时优先继承最新便携版资料并防止回退到旧版 `AppData` 数据，同时跳过无需复制的 WebView 缓存。
- 优化大体积资料迁移速度，新增迁移源目录与实时进度展示、修复弹窗字体回退，并在恢复弹窗新增手动选择旧版目录入口。

<details>
<summary>展开 v2.1.1 至 v1.1.0 的更新记录</summary>

### v2.1.1

- 新增外部 AI 访问能力，提供 `RenpyLensCLI.exe` 命令行、stdio MCP 服务、内置 Skill，以及设置页独立的读取与操作权限开关。
- 扩展离线插件开发包，新增 SDK 命令行工具、实时联调验证、更新版开发文档与设置页本地开发服务开关。
- 新增批量翻译自动拆分与超长单条文本分段处理，并增强批量输出校验。
- 新增启动自动检查更新弹窗，优化关于页更新排版，并改进每日额度升级提示与内置模型兼容。
- 改进 Ren'Py 脚本解析兼容、工作台草稿同步及翻译会话稳定性。

### v2.1.0

- 新增 Windows 原地更新，支持完整包与应用增量包、断点续传、签名校验及失败回滚。
- 改进流式对白与姓名对齐、当前对白请求优先级、剧情预取、首帧内嵌渲染及字体适配稳定性。
- 字体预览支持自定义试句，增加缺字、回退字体及绘制状态反馈。
- 增加每日额度重置时间、内置会员到期提醒，以及重试、升级会员和配置自带 API 的快捷入口。
- 游戏库新增每页 50 项分页，并修复已移除安装仍可选择的问题。
- 人物表支持按最近更新排序，工作台支持搜索游戏名与点击说话人跳转角色档案。
- 清理游戏与批量清理作品新增分阶段进度展示，支持在当前项完成后停止。
- 改进多引擎兼容、OCR、浮窗自动高度、游戏内自动前进与隐藏原文协同、插件同步及启动诊断。
- 新配置默认翻译说话人姓名，已有保存设置保持不变。

### v2.0.0

- 全新桌面界面、游戏库、游戏详情与版本管理。
- 扩展引擎适配，新增支持本地与云端识别的持续屏幕 OCR。
- 重整翻译工作台、浮窗操作与翻译设置。
- 新增插件管理、独立 SDK 和示例，Ren’Py 与 RPGM 工具作为可选插件提供。

### v1.6.0

- **macOS 支持**：新增游戏 `.app` 启动、全局快捷键、翻译浮窗和 `.app` 打包支持，并适配 macOS 界面布局。
- **Ren'Py 翻译与预测**：改进对白与选项提取、文本变量替换，以及 Python 调用和自定义界面的剧情预测。
- **启动体验**：改进重复启动处理、游戏进程跟踪和多语言布局，新增 Windows 和 macOS 启动、打包脚本。

### v1.5.0~v1.5.6

- 新增六种语言界面，更新内置通道与线路延迟测试，扩展自定义 API 通道，并新增 Discord 社区支持。
- 新增角色上下文、Ren'Py 分支感知预测、自适应预取和当前对白重新翻译，优化上下文翻译。
- 新增自定义快捷键、文本复制和可滚动长文本浮窗，改进多显示器布局、编辑及鼠标交互。
- 扩展按游戏保存的 RPG Maker 工具，支持文字速度、对话框透明度、自动翻页、移动、穿墙、遇敌、战斗结果、对话回退和随时保存。
- 改进引擎文本提取、Hook 清理、模型输出校验和本地化 API 错误提示，支持 Windows 快捷方式启动，并完善 Expat 依赖收集与 UPX 打包校验。

### v1.2.0～v1.3.0

- 新增 RPG Maker MV/MZ 适配，并增强 Ren'Py 对白、说话人、选项和连续对白提取。
- 新增翻译工作台、浮窗快捷校对和全游戏批量翻译，支持进度、取消及人工译文缓存。
- 优化预取任务、全游戏扫描时机、启动器与包装 EXE 跟踪，避免重复启动和游戏状态误判。
- 增加 API 超时及批量限制设置、429 限流提示、GitHub Release 下载和自动更新。

### v1.1.0～v1.1.4

- 优化翻译提示词、模型行为、缓存、并发及思维链输出清理。
- 扩大 Ren'Py Hook 与菜单兼容范围，支持当前可见选项翻译。
- 新增说话人、斜体、字体和颜色定制及强制置顶浮窗。
- 改进 OpenAI 兼容接口、运行时引擎切换、试用 API 状态和到期查询。

</details>
