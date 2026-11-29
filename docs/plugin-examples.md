# Plugin examples

[简体中文](plugin-examples.zh-CN.md) · [Quickstart](plugin-quickstart.md) · [SDK guide](plugin-sdk-guide.md)

Start with the example closest to your task. Copy its source from the offline development kit's `examples/` directory into your own workspace.

| Example | What it demonstrates |
| --- | --- |
| [Application command](../assets/plugin_examples/application-command/) | Run a Home action without selecting a game, using plugin settings and data |
| [Text round-trip](../assets/plugin_examples/text-roundtrip/) | Export JSONL from Workbench and import translations by entry ID while preserving manual edits |
| [HTTP translator](../assets/plugin_examples/http-translator/) | Register an engine, send batch HTTP requests and return translations |
| [Current text subscriber](../assets/plugin_examples/current-text/) | Process completed dialogue once per display for tasks like speech or logging |
| [Artwork search](../assets/plugin_examples/media-source/) | Connect an HTTP image source to the library's existing search |
| [Declarative text checker](../assets/plugin_examples/declarative-panel/) | Use shared controls for settings, commands and change previews |
| [React text browser](../assets/plugin_examples/react-panel/) | Reuse a page in an embedded view and a separate window, with typed plugin service calls |
| [Settings service replacement](../assets/plugin_examples/settings-provider/) | Validate and commit settings through the kernel configuration service |

## Extend an example

- Build on the text round-trip to [choose providers and save protected results](plugin-sdk-guide.md#protected-translation).
- Extend the dialogue subscriber with [cancellable background tasks](plugin-sdk-guide.md#background-tasks).
- Use the [SDK's plain HTML template](plugin-ui.md#plain-html) for custom UI without a frontend build.
