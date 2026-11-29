# 原生插件

Python 原生扩展复用公开 SDK 的工作进程、服务、取消、安装和生命周期。在
`plugin.json` 声明平台与 CPython ABI，以匹配的 `.pyd` 或 `.so` 作为入口模块。
作者源码放在安装目录之外；扩展缺失或不兼容时，该可选服务不可用。

## 构建扩展

开发资料包含 `tools/build_native_plugins.py` 和固定版本的编译依赖。使用目标
CPython 解释器，在独立目录安装工具；作者目录包含 `plugin.json` 及入口模块
（例如 `my_algorithm.py`）：

```text
python -m pip install --target .native-build -r tools/requirements-native-build.txt
python tools/build_native_plugins.py author/my.plugin output/my.plugin --tools .native-build
python -m renpylens_sdk package output/my.plugin output/my.plugin.zip
```

输出包括扩展、清单及源码／二进制摘要，不构建主程序。目前已验证 Windows x64 /
CPython 3.12；其它 Windows 架构会被拒绝。其它平台需匹配的编译器、解释器和独立
验证。运行时不编译，也不回退源码。输出目录不得带生成 C、作者源码、调试文件或
凭据。用干净配置验证安装包，并检查禁用、重载、更新、卸载和取消。

## 内置通道与会员核验

通过公共 `translation` 服务读取可用渠道。内置通道不可用时，保留其他已配置渠道。
会员权益由宿主管理。是否启用官方功能入口，以宿主报告的可用状态为准。基础翻译和第三方插件无需官方会员权益。插件无需读取用户密钥或自行核验会员。

## 可选高级功能

- **基础剧情预取**在 Ren’Py 和 RPG Maker MV/MZ 中随本体提供，算法源自 GPL v3 许可的 RenpyLens v1.6.0。高级剧情预取通过同一会话接管预测。把预取条数设为 0 即可停止两种模式。
- 当前对白以 `session.text` 为准。预取结果不能当作实际阅读记录。
- **自动收录专名**不可用时，已存译名和人工资料仍可使用。翻译插件转发请求和结果时，应保留收录开关与类型化更新。
- **字体适配**不可用时，继续使用选定的字体。通过公共 `fonts` 服务查询字体和预览。
- **内嵌翻译**取决于当前游戏的支持情况。通过 `translation.presentation` 读取实际模式和可用状态。内嵌不可用时保留普通浮窗。

## 基础 FES 按钮分类

`engines.fes.capture` 由本体的普通 Python 引擎服务提供，无需安装二进制或高级预取插件。
声明依赖后，使用 `renpylens_sdk.fes_capture.FesCapture.from_context(context)`，传入解析后的
FES、实际 button/object_index、观测变量、资源 revision 和校验回调。调用前后须核对
同一资源及当前会话；SDK 同时核对返回 revision 与按钮身份。离仓工具可直接使用
`FesCapture()`，共享分析实现位于公开 SDK 的 `renpylens_sdk.fes`。

返回仅含当前按钮的 story／system／unknown 分类和停止原因，不返回模拟变量、未来
文本或路线前文。保留真实 caption，包括图片按钮的合法空文本，不补成内部对象名；
动态未知分支保持 unknown。关闭剧情预取后，当前按钮分类仍可使用。

## 游戏端原生组件的兼容性

- Ren’Py 和 RPG Maker MV/MZ 的可选游戏端组件需要匹配实际运行时、平台和架构。Ren’Py 的 Python ABI 可能与宿主 Python 不同。NW.js 兼容性不能只凭游戏引擎名称或版本号判断。
- 组件随所属功能包安装、更新及卸载，由宿主处理。开发游戏扩展时使用公开 SDK，避免自行加载或覆盖官方组件。
- 更新已加载的游戏端组件后，重启游戏再验证。组件缺失或不兼容时，保留基础取字、翻译和浮窗。
