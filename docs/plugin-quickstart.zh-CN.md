# 写出第一个 RenpyLens 插件

[English](plugin-quickstart.md) · [插件开发示例](plugin-examples.zh-CN.md) · [SDK 指南](plugin-sdk-guide.zh-CN.md) · [API 参考](plugin-api-reference.zh-CN.md)

简单插件只需要 `plugin.json` 和 `plugin.py`。软件提供 Python 运行环境、公共能力和界面控件，作者可以在自己的目录里写代码，再连接当前软件测试。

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

先正常打开 RenpyLens，再运行：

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
| 找不到运行中的软件 | 先启动软件；核对 `--config-dir` 与实际配置目录 |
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
