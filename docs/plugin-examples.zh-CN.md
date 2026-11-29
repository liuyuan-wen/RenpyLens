# 插件开发示例

[English](plugin-examples.md) · [快速开始](plugin-quickstart.zh-CN.md) · [SDK 指南](plugin-sdk-guide.zh-CN.md)

从最接近需求的示例开始。离线开发包的 `examples/` 目录提供完整源码，可复制到自己的工作目录修改。

| 示例 | 演示内容 |
| --- | --- |
| [应用命令](../assets/plugin_examples/application-command/) | 无需选择游戏，从主页运行命令，读写插件自己的设置和数据 |
| [文本导入导出](../assets/plugin_examples/text-roundtrip/) | 从工作台导出 JSONL，按条目 ID 导回译文并保留人工编辑 |
| [HTTP 翻译引擎](../assets/plugin_examples/http-translator/) | 注册翻译引擎，发送 HTTP 批量请求并返回译文 |
| [当前对白订阅](../assets/plugin_examples/current-text/) | 每次显示只处理一次完整对白，可用于朗读或记录 |
| [封面检索](../assets/plugin_examples/media-source/) | 将 HTTP 图片来源接入游戏库搜索 |
| [声明式文本检查器](../assets/plugin_examples/declarative-panel/) | 用公共控件提供设置、命令和修改预览 |
| [React 文本浏览器](../assets/plugin_examples/react-panel/) | 同一界面用于内嵌页面和独立窗口，并调用有类型的插件服务 |
| [设置服务替换](../assets/plugin_examples/settings-provider/) | 通过内核配置接口验证并提交设置 |

## 在示例上扩展

- 在文本导入导出的基础上，可以[按条件选择翻译引擎并保护写入](plugin-sdk-guide.zh-CN.md#protected-translation)。
- 当前对白订阅可以扩展为[可取消的后台事件任务](plugin-sdk-guide.zh-CN.md#background-tasks)。
- 自定义界面也可以用 [SDK 的纯 HTML 模板](plugin-ui.md#plain-html)起步。
