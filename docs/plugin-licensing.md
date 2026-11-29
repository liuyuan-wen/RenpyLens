# 插件与商业许可 / Plugin and commercial licensing

## 中文

| 组件 | 许可 |
| --- | --- |
| RenpyLens 本体及适用的公开接口 | [GPLv3](../LICENSE) 加 [RenpyLens 插件例外](../LICENSE-PLUGIN-EXCEPTION.md) |
| 公共 Python SDK、Web SDK 和 UI 库 | GPLv3 加同一插件例外。独立分发的 SDK 随附两份许可文件。 |
| 免费的 Ren’Py 和 RPG Maker 工具 | GPLv3 |
| 四个官方付费插件 | 按[官方二进制插件许可](../assets/licenses/RenpyLens-Official-Plugins.txt)分发。包括高级剧情预翻译、自动人名收集、嵌入式翻译和字体适配。 |
| 内置翻译通道 | 随官方便携包提供的必需组件，适用[官方二进制插件许可](../assets/licenses/RenpyLens-Official-Plugins.txt)。托管服务的使用条件另行适用。 |
| 商业后端 | 私有部署。公开仓库提供客户端接入所需的公开资料。 |

**第三方插件可以选择自己的许可证。** 独立开发的插件只通过例外列明的公开接口接入时，可以开源或闭源，也可以免费或收费。使用 SDK 或将其公开库打入插件包时，SDK 本身及对它的修改仍适用 GPLv3，包括保留许可声明和在适用时提供对应源码。第三方依赖保留各自的许可。

具体范围以英文许可例外为准。通过公开 SDK 使用宿主提供的能力。使用兼容接口时请核对目标版本与 ABI，并处理功能不可用的情况。已经按 GPLv3 获得的软件版本继续适用当时的许可。

公开源码和二进制发行包的内容会有差别。官方原生插件的分发目录附有各自适用的许可，GPL 组件的对应源码按 GPLv3 提供。

## English

| Component | License |
| --- | --- |
| RenpyLens desktop host and covered published interfaces | [GPLv3](../LICENSE) with the [RenpyLens Plugin Exception](../LICENSE-PLUGIN-EXCEPTION.md) |
| Public Python SDK, Web SDK, and UI library | GPLv3 with the same exception. Standalone SDK distributions include both license texts. |
| Free Ren’Py and RPG Maker tools | GPLv3 |
| Four official paid plugins | Distributed under the [Official Binary Plugins License](../assets/licenses/RenpyLens-Official-Plugins.txt). These are Advanced Story Prefetch, Automatic Name Collection, Embedded Translation, and Font Adaptation. |
| Built-in Translation Channel | A required component shipped with the official portable distribution under the [Official Binary Plugins License](../assets/licenses/RenpyLens-Official-Plugins.txt). Hosted service terms apply separately. |
| Commercial backend | Privately deployed. The public repository provides the published material needed for client integration. |

**Third-party plugin authors can choose their own license.** An independently authored plugin that uses only the interfaces specified in the exception may be open or closed source, and free or paid. Using or bundling the public SDK libraries leaves the SDK itself and modifications to it under GPLv3. Keep its license notices and provide its Corresponding Source where required. Third-party dependencies retain their respective licenses.

The scope of the exception is defined in the linked English license text. Use the public SDK for capabilities provided by the host. Check the target version and ABI when using a compatibility interface and handle unavailable features. Versions already received under GPLv3 remain available on their original terms.

The public source tree and binary distribution contain different components. Official native plugin directories carry their applicable license. Corresponding Source for GPL-covered components is provided as required by GPLv3.
