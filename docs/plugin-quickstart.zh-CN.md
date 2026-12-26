# 写出第一个 RenpyLens 插件

[English](plugin-quickstart.md) · [插件开发示例](plugin-examples.zh-CN.md) · [SDK 指南](plugin-sdk-guide.zh-CN.md) · [API 参考](plugin-api-reference.zh-CN.md)

简单插件只需要 `plugin.json` 和 `plugin.py`。软件提供 Python 运行环境、公共能力和界面控件，作者可以在自己的目录里写代码，再连接当前软件测试。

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


## 准备开发包

**插件 → 开发文档**打开随软件分发的本地入门页。点顶部的**开发资料目录**，将整个目录复制到自己的工作目录。

| 目录 | 内容 |
| --- | --- |
| `python-sdk/` | 可独立安装的 Python SDK 与开发命令 |
| `examples/` | [插件开发示例](plugin-examples.zh-CN.md)，从应用命令到自定义界面 |
| `docs/` | 本地 Markdown／HTML 指南及生成的 API 参考 |
| `packages/` | 公共 Web SDK、UI 和预构建声明式页面 |
| `plugins/` | Ren’Py、RPGM 工具的完整源码 |
| `protocol/` | 清单、服务、事件、界面及能力目录定义 |

在自己的 Python 3.11+ 环境中，从开发包根目录执行：

```bash
python -m pip install ./python-sdk
python -m renpylens_sdk --help
```

这只安装开发工具，不会更换软件运行环境。无需下载应用源码。

## 创建一个不需要游戏的命令

```bash
python -m renpylens_sdk create my-tool --id author.my-tool --template application
python -m renpylens_sdk check my-tool
python -m renpylens_sdk test my-tool
```

生成的 `plugin.json` 声明应用级命令和主页按钮：

```json
{
  "id": "author.my-tool",
  "name": "我的工具",
  "version": "1.0.0",
  "requires_host": ">=2.0.0,<3.0.0",
  "entrypoint": "plugin:Plugin",
  "commands": [{"id":"run", "name":"运行", "scope":"application"}],
  "ui": {"actions":[{"id":"run", "name":"运行", "placement":"home", "command":"run"}]}
}
```

在 `plugin.py` 中实现：

```python
class Plugin:
    def run(self, command_id, context):
        context.log("我的工具开始运行")
        context.progress(1, 1, "完成")
        return {"done": True}
```

`test_plugin.py` 使用 `renpylens_sdk.testing.PluginTestCase`；生成的类型文件来自清单，修改自定义服务后运行 `types my-tool` 更新它们。

## 连接当前软件，修改后重载

打开 RenpyLens 并启用本地插件开发服务后，运行以下命令。

```bash
python -m renpylens_sdk doctor my-tool
python -m renpylens_sdk dev my-tool --watch
```

主页现在出现“运行”按钮，无需选择游戏。终端显示该插件的日志和加载错误。在源码中修改日志后保存，`--watch` 自动检查并重载；不使用监听时输入 `r` 后回车。输入 `q` 或 Ctrl+C 结束开发，按钮和开发挂载随之移除，源码保留。

语法或清单检查失败时，当前运行版本继续使用；激活失败时修复后再次重载。资源清理失败会阻止继续重载，按错误提示重启软件。Web 前端需运行自己的构建命令，监听的是生成资源。

连接使用本机认证通道，默认查找当前用户配置目录；使用其他配置目录时给 `doctor`、`inspect` 和 `dev` 加 `--config-dir 路径`。命令不会启动第二个应用实例。

同 ID 已安装时默认拒绝挂载。明确需要临时替换时加 `--replace`，仅支持可热重载的外部插件。结束开发后恢复安装版本及原启用状态。开发设置和数据存于配置目录的 `plugin_development/<id>/`，与正式安装隔离。

也可以手动安装测试：打开**插件 → 更多 → 打开插件目录**，放入包含 `plugin.json` 的文件夹，刷新列表并启用。直接修改该目录的代码后点击**重新加载**。这种方式运行的是安装目录中的代码。

## 根据需求选模板

运行 `python -m renpylens_sdk create --help` 可查看命令、翻译引擎、后台任务和 Web 界面的模板。为已有能力注册服务时，可以用 `--template service --service library.media.source` 生成封面来源的骨架。

## 查询能力与测试

```bash
python -m renpylens_sdk inspect --offline
python -m renpylens_sdk inspect library.media.source
python -m renpylens_sdk inspect --all
python -m renpylens_sdk types my-tool
python -m renpylens_sdk test my-tool
```

`inspect` 默认显示业务能力；`--all` 才包含基础服务替换。在线查询还会列出实际运行的提供者及契约版本。`doctor` 检查宿主兼容、强依赖版本与资源。`check` 只作静态检查；`test` 执行插件自己的 unittest 测试，提供服务、HTTP、事件、取消和临时数据工具。

优先使用 `context.config`、`context.session`、`context.tasks`、`context.ui`、`context.texts`、`context.translations` 和 `context.ocr`。按[完整指南](plugin-sdk-guide.zh-CN.md)声明业务依赖；无需复制整个应用配置或管理底层 RPC。

| 现象 | 如何处理 |
| --- | --- |
| 找不到运行中的软件 | 启动软件并启用本地插件开发服务，核对 `--config-dir` 与实际配置目录 |
| `PLUGIN_CONFLICT` | 结束已有开发挂载，或明确使用 `--replace` |
| `UNDECLARED_DEPENDENCY` | 将业务服务加入 `requires`；可选服务用 `optional_requires` |
| 没有可用提供者／版本不符 | 通过 `inspect` 检查，启用提供者或修正版本范围 |
| `CONTEXT_REQUIRED` | 选择游戏／文本，或将独立操作声明为 application |
| 加载失败 | 查看终端文件、行号与调用链；修复后重载 |
| 测试能运行，软件里找不到包 | 将额外依赖放进插件 `vendor/` |

## 界面与额外依赖

声明式界面使用软件公共控件。自定义 React 时在开发包根目录 `pnpm install`，然后运行 `pnpm --filter renpylens-react-panel-example build`。产物写入示例的 `panel/`；用 `dev` 连接该示例即可测试。开发包本身是独立工作区。

软件提供 Python 标准库、`renpylens_sdk` 与 `httpx`。其他纯 Python 包可用以下方式随插件携带，运行器自动加载 `vendor/`：

```bash
python -m pip install --target my-tool/vendor some-package
```

原生依赖需匹配运行平台、架构和 Python ABI。安装插件的用户无需运行 pip。

## 打包与分发

```bash
python -m renpylens_sdk check my-tool
python -m renpylens_sdk test my-tool
python -m renpylens_sdk package my-tool dist/my-tool.zip
```

打包包含代码、资源、`vendor/` 与已构建界面，排除前端源码依赖、虚拟环境和缓存。接收者选择**安装插件**、查看说明和配置后启用；新安装默认停用。

**停止开发**只移除挂载。**卸载**会删除安装目录及其中的本地修改，保留设置与独立数据。重新安装后仍为停用状态。
