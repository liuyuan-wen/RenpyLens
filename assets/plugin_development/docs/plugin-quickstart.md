# Your first RenpyLens plugin

[简体中文](plugin-quickstart.zh-CN.md) · [Plugin examples](plugin-examples.md) · [SDK guide](plugin-sdk-guide.md) · [API reference](plugin-api-reference.md)

A simple plugin needs `plugin.json` and `plugin.py`. Write code in your own directory and attach it to the running application. Python, public services and shared UI controls are supplied by RenpyLens.

## Automated development with the public kit

On Windows portable installations prefer `runtime/RenpyLensCLI.exe sdk <command>`.
The compatible Python entry is `python -m renpylens_sdk <command>` (without `sdk`).
Normal development needs only the public kit, not the host source tree.
The public Skill is `skills/renpylens-plugin-development/SKILL.md` in the kit;
its documentation source is `docs/skills/renpylens-plugin-development/SKILL.md`.
`doctor --json` reports the resolved Skill, docs, examples, interpreter and host.

Before live `dev`, `verify --live` or `session`, open **Settings → Game connection → Local development tools**
and turn on **Enable local plugin development service** (off by default). This lets local tools temporarily
mount and run trusted plugin code. Offline checks need no service. You can turn it off at any time to
close the development port and clear installation permission.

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

Write behavior tests before implementation. Generated tests use `PluginTestCase`;
`renpylens_sdk.scenarios` supplies synthetic `session.text` sequences for streaming,
refresh deduplication, repeated source on another display, session and language changes.
Test cancellation and cleanup too. Synthetic acceptance is separate from live host
integration and real-game acceptance. `verify --live` uses one connection for mounting,
command/task results, bounded diagnostics and cleanup; check each validation stage.
For background plugins omit `--command`; activation alone does not verify subscriptions.

Machine commands return `{ok, command, data, error}` with `--json`. Check the exit code
and `ok`; read error code/stage and task terminal state (`completed`, `failed`, `cancelled`).
Fix failures and rerun; a timeout can leave installation outcome unknown, so query status
before retrying. Report partial success and cleanup failures. `dev --watch` remains the
interactive editing entry; quit with `q` or Ctrl+C.

For permanent installation in the current profile, the user must also enable **Allow local development tools to install and
enable plugins** in the same group (`allow_local_plugin_install`, off by default).
Do not bypass it. Python plugins run with the current user's system permissions.
Never include credentials in source, tests or ZIP files. Review package warnings and
retain the verified archive hash. An authorized update requires `--replace-version VERSION`.
Preserve other plugins, drafts and manual translations. Turning the switch off leaves
already installed plugins enabled. `status` distinguishes installed files from loaded code:
check ready state, loaded version/generation, entry hashes and `matches_installed`, then
repeat after an agreed host restart. Missing evidence or restart pending is not a pass.


## Prepare the development kit

**Plugins → Development docs** opens the local quickstart. Follow **Development kit** at the top and copy the entire directory into your workspace.

| Directory | Contents |
| --- | --- |
| `python-sdk/` | Independently installable Python SDK and CLI |
| `examples/` | [Plugin examples](plugin-examples.md), from application commands to custom UI |
| `docs/` | Local Markdown/HTML guides and generated API reference |
| `packages/` | Web SDK, shared UI and prebuilt declarative renderer |
| `plugins/` | Full Ren’Py and RPGM tools sources |
| `protocol/` | Manifest, service, event, UI and capability definitions |

In your Python 3.11+ environment, run from the kit root:

```bash
python -m pip install ./python-sdk
python -m renpylens_sdk --help
```

This installs authoring tools. It does not replace the application runtime or require the application source tree.

## Create a command that works without a game

```bash
python -m renpylens_sdk create my-tool --id author.my-tool --template application
python -m renpylens_sdk check my-tool
python -m renpylens_sdk test my-tool
```

`plugin.json` declares an application command and a Home action:

```json
{
  "id": "author.my-tool",
  "name": "My tool",
  "version": "1.0.0",
  "requires_host": ">=2.0.0,<3.0.0",
  "entrypoint": "plugin:Plugin",
  "commands": [{"id":"run", "name":"Run", "scope":"application"}],
  "ui": {"actions":[{"id":"run", "name":"Run", "placement":"home", "command":"run"}]}
}
```

Implement `plugin.py`:

```python
class Plugin:
    def run(self, command_id, context):
        context.log("My tool is running")
        context.progress(1, 1, "Done")
        return {"done": True}
```

`test_plugin.py` uses `renpylens_sdk.testing.PluginTestCase`. Generated types come from the manifest; run `types my-tool` after changing custom contracts.

## Attach, edit and reload

Start RenpyLens and enable the local plugin development service, then run:

```bash
python -m renpylens_sdk doctor my-tool
python -m renpylens_sdk dev my-tool --watch
```

Run the new Home button without selecting a game. The terminal shows plugin logs and lifecycle errors. Edit and save the message: `--watch` checks and reloads it. Without watching, enter `r` to reload. Enter `q` or press Ctrl+C to stop; the mount and its actions disappear while the source remains.

Syntax or manifest check failures preserve the active version. Fix activation errors and reload again. Cleanup errors block further reloads and report when a restart is needed. Build custom Web frontends separately; the watcher observes generated resources.

The authenticated channel binds only to localhost. CLI tools use the normal user configuration directory; pass `--config-dir PATH` to `doctor`, `inspect` and `dev` for another profile. They never launch a second application instance.

An installed ID is rejected by default. Use `--replace` only for an explicit temporary replacement of a reloadable external plugin. Stopping restores the installed code and original enabled state. Development settings/data live under `plugin_development/<id>/` in the profile and are separate from installed settings/data.

Manual installation also works: **Plugins → More → Open plugins directory**, add a folder containing `plugin.json`, refresh and enable. Edit the installed files and click **Reload**. This workflow executes the files in the installation directory.

## Choose a template

Run `python -m renpylens_sdk create --help` to see templates for commands, translators, background tasks and web UI. To implement an existing capability, use `--template service --service library.media.source` to scaffold a cover provider.

## Inspect capabilities and test

```bash
python -m renpylens_sdk inspect --offline
python -m renpylens_sdk inspect library.media.source
python -m renpylens_sdk inspect --all
python -m renpylens_sdk types my-tool
python -m renpylens_sdk test my-tool
```

`inspect` shows business services by default; `--all` includes infrastructure replacements. Online results include running providers and contract versions. `doctor` checks host compatibility, required dependency versions and resources. `check` is static; `test` executes your unittest tests, with mock services, HTTP, events, cancellation and temporary data helpers.

Start with `context.config`, `context.session`, `context.tasks`, `context.ui`, `context.texts`, `context.translations` and `context.ocr`. Declare business dependencies as shown in the [full guide](plugin-sdk-guide.md). No whole-application configuration copying or low-level RPC handling is needed.

| Symptom | Next action |
| --- | --- |
| No running application | Start RenpyLens, enable the local plugin development service and check `--config-dir` |
| `PLUGIN_CONFLICT` | Stop the other mount or explicitly use `--replace` |
| `UNDECLARED_DEPENDENCY` | Add the service to `requires`, or `optional_requires` for an optional source |
| Provider absent/incompatible | Inspect live providers, enable one or correct the version range |
| `CONTEXT_REQUIRED` | Select a game/text, or declare independent commands as application scope |
| Loading failure | Read terminal file/line and call chain, fix and reload |
| Imports work only in tests | Bundle extra packages in the plugin’s `vendor/` directory |

## UI and dependencies

Declarative panels reuse host controls. For React, run `pnpm install` at the kit root, followed by `pnpm --filter renpylens-react-panel-example build`. This writes `panel/`; attach that example with `dev`. The kit is an independent workspace.

Python standard library, `renpylens_sdk` and `httpx` are available. Bundle other pure-Python packages in `vendor/`, which the plugin runner loads automatically:

```bash
python -m pip install --target my-tool/vendor some-package
```

Native dependencies must match the runtime platform, architecture and Python ABI. Recipients do not run pip.

## Package and distribute

```bash
python -m renpylens_sdk check my-tool
python -m renpylens_sdk test my-tool
python -m renpylens_sdk package my-tool dist/my-tool.zip
```

Packaging includes code, resources, `vendor/` and built UI, excluding frontend dependency trees, virtual environments and caches. Recipients choose **Install plugin**, read instructions, configure and enable. New installations are disabled by default.

**Stop development** removes only the mount. **Uninstall** deletes installed files and local changes but preserves settings and separate data. Reinstalled plugins remain disabled.
