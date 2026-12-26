---
name: renpylens-plugin-development
description: Develop, test, verify and install a custom RenpyLens plugin using only the public development kit.
---

# RenpyLens plugin development

## Find the SDK

Work in an author-owned directory. Normal plugin development does not require the host source tree. In a Windows portable installation, prefer `runtime/RenpyLensCLI.exe`; invoke it as `runtime/RenpyLensCLI.exe sdk <command>`. In a source or standalone SDK environment, use `python -m renpylens_sdk <command>`. The Python entry omits the `sdk` prefix. Both expose the same commands below.

Run `sdk doctor --json` with the portable CLI, or `python -m renpylens_sdk doctor --json`. Check the reported SDK version, interpreter/ABI, test worker, documentation, examples and Skill location. Select the intended running instance with `--config-dir <profile>` on connection commands; never guess a profile from the current working directory. An unavailable host does not prevent offline discovery or unit tests. Do not print or copy the local connection descriptor or its credentials.

Before live `dev`, `verify --live` or `session`, ask the user to open **Settings → Game connection → Local development tools**
and turn on **Enable local plugin development service** (off by default). This opens a local code
execution endpoint. Mount only trusted plugins. Offline checks need no service. Turn it off after debugging or at any time to
close the development port and clear installation permission.

## Inspect public capabilities

Start small: `inspect --summary --json`. Without a host use `inspect --offline --summary --json`. Query a single capability with `inspect library.media.source --json` or `inspect --event session.text --json`. Read its parameters, result, related definitions, context and provider availability before coding. `--all` includes public infrastructure capabilities; it does not grant extra authority. Avoid dumping every schema into an AI prompt.

Treat the shipped public contracts as the interface. A declared service can be unavailable on a running host; required providers and compatible versions must exist before live verification. Do not invent methods, parse private application files, or depend on undocumented behavior. Custom services need a namespaced ID and an explicit contract.

## Choose a template

Use `create my-tool --id author.my-tool --template application` for a command that works without a selected game. Choose `text` for selected text operations, `background` for session subscriptions, `translator` for an engine, `service` for a capability provider, or `web` for a separate page. `--template service --service library.media.source` scaffolds a public cover provider. Check `create --help` and the examples for the smallest fit.

Create into a new directory. Preserve other authors' plugins, existing drafts, notes and human translations. Keep plugin resources separate from writable plugin data. Use the SDK's scoped clients rather than reconstructing application behavior from files.

## Implement and test

Write observable behavior assertions before changing the generated implementation. Run `check my-tool --json` for static manifest, syntax and resource checks, then `test my-tool --json` for isolated behavior tests. The generated `test_plugin.py` uses `PluginTestCase`; contract-checked mocks and the public `scenarios` module let you test without a game or network service. Add expected command results and a failure case, not just successful imports.

For subscriptions, test streaming updates on one display, refresh deduplication, identical source text on a different display, session/language changes and cleanup. Key work by the event's game, session, display and language identity, not source text alone. Test cancellation and release resources on stop. For writes, preserve manual translations and respect scope and revision. After custom contract changes regenerate `types my-tool`, then rerun `check` and `test`.

## Verify against a running host

Start RenpyLens normally. Use `verify my-tool --live --command run --config-dir <profile> --json` for an application command. Pass JSON objects using `--inputs` and `--context` only when the command requires them. `verify --live` checks, tests, mounts, runs the command, observes the task and unmounts using the same authenticated connection. A background plugin can be verified without `--command`; activation alone does not prove event processing.

Read the validation stages, task state/result and bounded diagnostics. `completed`, `failed` and `cancelled` are terminal states; a task ID or progress update is not completion. Use a finite `--timeout`. Synthetic scenarios prove contract behavior; live mounting proves host integration. Neither proves normal gameplay or player-visible results in a real game. Report these levels separately and mark unrun real-game acceptance explicitly.

## Debug over one connection

Run `RenpyLensCLI.exe sdk session my-tool --config-dir <profile> --json` for a
long-lived NDJSON session. Wait for `ready`, then send one JSON request per
line on stdin and match responses by `id`. For example, send
`{"id":1,"method":"command","params":{"command_id":"run","inputs":{}}}`.

- Use `task` with the returned `task_id` to check completion. Use `status` to
  check the active generation and log window.
- Use `logs` with `generation` and `after` (last sequence seen). The window is
  bounded by 200 entries and 128 KiB. Report `gap=true` as missing evidence.
- Use `reload` after edits. Failed preflight keeps the previous generation
  running. Check `status` after activation errors and track each generation separately.
- Send `{"id":2,"method":"stop","params":{}}` to unload and exit.
  EOF on stdin also unloads the temporary plugin automatically.

## Package and install

Python plugins run with the current user's system permissions. Run only trusted code. Keep credentials outside source, tests and ZIP files; never embed API keys or connection tokens. Review `package my-tool --dry-run --json`, including warnings and exclusions. Build the actual archive with `package my-tool output/my-tool.zip --verify --json`. Keep output outside the plugin directory and retain its SHA-256 for comparison. Verification checks the extracted archive, not just the source manifest.

Installation requires the local development service to be on. Ask the user to also enable **Allow local development tools to install and enable plugins** in the same group before `install output/my-tool.zip --enable --config-dir <profile> --json`. Never bypass the switch or enable it through a plugin. It controls installation, updates and enablement. Turning it off leaves installed plugins in place. Resolve ID conflicts with the owner. For an authorized update, confirm the installed version and pass `--replace-version <version>`.

## Confirm the loaded plugin

Run `status author.my-tool --config-dir <profile> --json`. Confirm installed/enabled state, ready state, loaded version, generation, entry hashes and `matches_installed`. A disk manifest or ZIP hash alone does not prove which code runs. Respect `restart_pending` and unavailable evidence. After an agreed host restart query status again to verify persistence and fresh loading. Keep a concise record of commands, results, archive hash and untested behavior without copying secrets.

## Handle failures and cleanup

Machine commands accept `--json` and return `{ok, command, data, error}`. Check both exit status and `ok`; inspect error code, stage, retryability and details. Fix validation/test failures locally before reconnecting. An unsupported host capability needs a compatible host/SDK, not a hidden fallback. On timeout, installation may have completed: query `status` before retrying. Report partial installation/enablement accurately.

For a runtime failure read returned logs and their generation/sequence window, repair the cause, then repeat the failed scenario. Do not erase evidence or weaken assertions. Check `validation.cleanup` even on failure; report an unconfirmed cleanup and any required restart. Interactive `dev my-tool --watch` is available for editing; `q` or Ctrl+C releases its temporary mount. Use explicit `--replace` only for an authorized temporary replacement. Close only your own development sessions and remove only your own temporary artifacts.

## Reference

Use the kit's `docs/plugin-quickstart.md`, `docs/plugin-sdk-guide.md`, generated API reference, `examples/` and public `protocol/` schemas. The distributed Skill is `skills/renpylens-plugin-development/SKILL.md`; `doctor --json` reports its resolved location. Consult command `--help` for precise options and the matching SDK guide for UI, storage and service contracts.
