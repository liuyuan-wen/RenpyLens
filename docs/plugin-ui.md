# RenpyLens Plugin UI SDK

[Plugin SDK Guide](plugin-sdk-guide.md) · [插件 SDK 中文指南](plugin-sdk-guide.zh-CN.md)

The Python and Web SDKs use one shared plugin contract. UI metadata
is optional and discovery reads only `plugin.json`; it does not execute plugin
Python code.

Use a declarative page when shared controls and task results are sufficient. Use
an isolated iframe sidebar page or a separate WebView for custom HTML/React. Both use the same SDK; custom pages do not receive the main document DOM or general Tauri permissions.

## Declarative pages

Declare settings or command inputs, then compose a
page from host-rendered nodes:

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
        {"type": "command", "label": "Run"},
        {"type": "progress"},
        {"type": "results"}
      ]
    }]
  }
}
```

Layout nodes are `group`, `row`, `column`, `collapse`, and `tabs`. Content nodes
are `field`, `command`, `cancel`, `summary`, `progress`, `texts`, `results`, and
`preview`. Use `ui.pages` for sidebar pages and `ui.panels` for Workbench panels.
The [`declarative-panel`](../assets/plugin_examples/declarative-panel) example
needs no frontend build.

## Custom Web windows

Built HTML, JavaScript, and CSS live inside the plugin directory:

```json
{
  "ui": {
    "windows": [{
      "id": "editor",
      "name": "My editor",
      "entry": "panel/index.html",
      "capabilities": ["texts.read", "changes.preview", "changes.write"]
    }]
  }
}
```

Each window is a separate restricted WebView. It cannot use arbitrary local
files, processes, application commands, or direct network access. Use the Web
SDK for Workbench operations and the Python plugin for HTTP and file work. The
host binds every call to the installed, enabled plugin and declared window.

Capabilities grant only their matching APIs:

| Capability | API |
| --- | --- |
| `settings.read` | `host.settings.get()` |
| `settings.write` | `host.settings.patch()`; also requires `settings.read` |
| `commands.run` | `host.commands.run()` and `host.tasks.*` |
| `texts.read` | `host.texts.query()` and `host.texts.locate()` |
| `changes.preview` | `host.changes.preview()` |
| `changes.write` | `host.changes.commit()` |
| `services.call` | `host.services.require(service).call(method, params)` |
| `events.subscribe` | `host.events.subscribe(name, callback)` |

Query text in pages of at most 2000 entries. Tasks and previews are scoped to the
current plugin, game, target language, and data generation. A scope change makes
old tasks and previews unusable. Show users a preview before committing changes;
`fill_missing` preserves existing translations and `replace_machine` still
preserves manual edits.

<a id="plain-html"></a>

## Plain HTML

Generate a page with the SDK's `web` template:

```bash
python -m renpylens_sdk create my-panel --id author.my-panel --template web
```

The template includes the browser SDK in `panel/vendor/`. Import `host` from
`./vendor/index.js` in the page's JavaScript module. Use `host.context()`,
`host.subscribe()` and `host.followTheme()` for lifecycle updates. To browse texts,
declare `texts.read` for the window or page and call `host.texts.query({ limit: 200 })`.

`theme.css`, `tokens.css`, and `controls.css` provide the same colors and control
states as the host. Common classes include `button`, `button-primary`,
`button-ghost`, `input`, `textarea`, `dropdown-trigger`, and `dropdown-arrow`.

## React

The [`react-panel`](../assets/plugin_examples/react-panel) example uses the
workspace packages `@renpylens/ui` and `@renpylens/web-sdk`:

```jsx
import { createRoot } from "react-dom/client";
import { PluginProvider, DeclarativePanel } from "@renpylens/web-sdk/react";
import "@renpylens/ui/styles.css";
import definition from "./definition.json";

createRoot(document.getElementById("root")).render(
  <PluginProvider definition={definition}>
    <DeclarativePanel />
  </PluginProvider>,
);
```

`PluginProvider` follows theme, locale, scope, tasks, and settings, and handles
debounced saves and close guards. Custom layouts can use `SettingsForm`,
`SettingControl`, `usePluginSettings`, `useCommand`, `useTexts`, and `useChanges`.
Data tables and virtual lists are exported from `@renpylens/ui/data`. Use
`createMockHost` from `@renpylens/web-sdk/mock` for browser development only.

`ImagePreview` accepts optional `caption` and `actions` nodes in its footer.
Keep image-specific operations in the caller; the shared preview handles layout,
keyboard navigation, loading, and retry.

The shared React `Tabs` component accepts optional `value` and `onValueChange`
props for keeping the selected section across data reloads. Omitting them keeps
its existing internal selection behavior.

`ResizableTable` from `@renpylens/ui/data` accepts optional `sort` on each
column: `direction` (`ascending` or `descending`), `ascendingLabel`,
`descendingLabel`, and `onChange(direction)`. It renders two direct direction
buttons and exposes `aria-sort`; the caller sorts its displayed rows and retains
their stable keys. Omit `sort` for columns that should not be sortable.
Set `variant="underline"` for tabs with an active underline, as used in game
details. The default `"buttons"` appearance remains available.

## Python backend and lifecycle

Implement custom algorithms as a manifest-declared service registered by `activate(context)`. Generate its frontend declaration with `python -m renpylens_sdk types path/to/plugin --language typescript --output path/to/frontend/services.d.ts`, import it, and call through `host.services`. Add `services.call` to the page/window capabilities. `ServiceError` preserves `code`, `message` and `details` over both transports. No untyped custom backend dispatcher is used.

For an embedded custom page, use `ui.pages` with `entry` instead of `content`. The host supplies a sandboxed iframe and binds its `MessageChannel` to the exact iframe window, instance and plugin generation. Page reload invalidates its channel; disabling/reloading a plugin revokes native resource grants, old calls and windows. Pages and windows use unique IDs across the manifest. UI settings sections, Workbench toolbar buttons and shortcuts are also runtime contributions (`ui.settings`, `ui.toolbar`, `ui.shortcuts`). All save handlers have distinct section/page identities.

Use `host.onClose()`, `host.guardClose()`, and `host.close()` for native window
closing. Keep keyboard navigation, focus states, compact windows, long text, and
light/dark themes usable.

## Build and package

Plain HTML and declarative pages need no frontend build. For React, copy the
bundled development kit into your workspace, run `pnpm install` at its root,
then run `pnpm --filter renpylens-react-panel-example build`. This workspace
includes both public packages and does not require the application source.
Package with the independently installed Python SDK:

```bash
python -m renpylens_sdk package path/to/my.plugin dist/my.plugin.zip
```

The package must contain built `panel/` assets, not `frontend/`, `node_modules`,
source maps, caches, secrets, or development tools. Users install the ZIP from
the Plugins page and do not need Node, pip, or a separate Python installation.

The source schema is
[`protocol/plugin-ui.json`](../protocol/plugin-ui.json). It defines fields, pages, windows and UI context. See the [plugin manifest](../protocol/public-plugin.json) and [public services and events](../protocol/public-services.json) for the rest of the authoring contract.
