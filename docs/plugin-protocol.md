# Plugin service and process protocol

[SDK guide](plugin-sdk-guide.md) · [中文指南](plugin-sdk-guide.zh-CN.md) · [Licensing](plugin-licensing.md)

The development kit includes the [plugin manifest](../protocol/public-plugin.json), [public service and event schemas](../protocol/public-services.json) and [UI schema](../protocol/plugin-ui.json). The generated Python and TypeScript SDK types follow these schemas.

## Launch and framing

Python source and Python native extensions use the bundled Python worker. `entrypoint` is `module:Class`, with a no-argument constructor. Native extension packages declare their supported `platforms` and `runtime.python_abi` (`cp311`, for example, or `abi3` when actually built for the stable ABI). Dependencies and compatible binaries must already be in the package; RenpyLens never builds or installs them on the user's machine.

Executable plugins declare `runtime.kind: "executable"` and a `targets` map keyed by `windows-x64`, `macos-arm64`, `linux-x64`, etc. Each target has a package-relative `path` and optional string `args`. The host starts that program directly, without a shell. The Rust and C++ examples use only the wire protocol and their language's JSON/network libraries.

The host passes `RENPYLENS_PLUGIN_PORT`, `RENPYLENS_PLUGIN_TOKEN`, `RENPYLENS_PLUGIN_ROOT` and `RENPYLENS_PLUGIN_ENTRYPOINT` in the child environment. Connect to `127.0.0.1:<port>` and send this first frame:

```json
{"token":"<environment token>","protocol":1}
```

Every frame has a four-byte unsigned big-endian byte length, followed by UTF-8 JSON. The current maximum is 32 MiB. The token is a per-launch credential and must not be logged. Both peers use request IDs for responses and request-level cancellation:

```json
{"kind":"request","id":1,"method":"service","params":{"service":"author.tool","method":"inspect","params":{"text":"Hello"},"context":{}}}
{"kind":"response","id":1,"result":{"length":5}}
{"kind":"response","id":1,"error":{"code":"INVALID_VALUE","message":"Expected text","details":null}}
{"kind":"progress","id":1,"value":{"done":1,"total":2}}
{"kind":"cancel","id":1}
{"kind":"event","method":"log","params":{"message":"Ready"}}
```

`params.context` is supplied by the host: resource/data directories, settings, timeout, invocation capability, plugin ID, generation and originating caller. Return only finite JSON values. Locks, callbacks, Python instances and database connections cannot cross the boundary.

## Lifecycle and operations

The host sends `activate`, then verifies the returned `services` map exactly matches the manifest's provided methods. Activation returns `{"ready":true,"services":{"author.tool":["inspect"]}}`. Register every method before reporting ready. The Python SDK exposes `activate(context)`, `context.provide`, `context.require`, `context.subscribe`, `context.emit`, `context.defer` and `context.spawn`; optional `deactivate()` releases plugin resources.

After activation, host-to-worker operations are `service`, `event`, `translate`, `command` and `deactivate`. `service` carries the declared service and method. `event` carries an event name/payload. `translate` carries structured entries/context and returns ID-matched translations. `command` carries a declared command ID and its validated inputs. `deactivate` stops background tasks, calls the plugin's deactivation function and drains registered releases.

Worker-to-host calls use `services.call`, `services.providers`, `events.emit` and `events.subscribe`. The SDK attaches the active invocation capability. Explicit background tasks use a separate generation capability. A completed or cancelled request cannot acquire background privileges by dropping its ID. Identity comes from the authenticated connection and host-owned invocation; payload fields cannot impersonate another plugin or generation.

Custom services declare method `params`/`result` and optional `progress` JSON schemas plus local `$defs`. Use `{"services":{"provides":{"store.texts":{}}}}` to select a canonical contract without duplicating its schema. Custom service IDs are namespaced, and custom events belong to the plugin or its provided service namespace. Dependencies declare service version ranges such as `>=1.0.0,<2.0.0`; single services are selected through persistent host bindings. Multi-provider services require an explicit provider ID on each call.

Service methods return a result or a structured error (`code`, `message`, `details`). Worker and desktop adapters preserve these fields; the Web SDK exposes `ServiceError`. The host validates method parameters and results against the canonical contract for either launcher. Python consumers use `call(method, params, *, provider=None, cancel=None, on_progress=None)`; Web uses `call(method, params, {provider, signal, onProgress})`. Cancellation and callbacks never enter the JSON payload. Progress frames share the request ID and are delivered outside the reader thread. Page calls reserve a host request ID before execution; that ID is bound to the plugin generation and interface instance, so another page cannot cancel it. A serialized worker cannot recursively wait for another call into itself; this fails with `REENTRANT_CALL` instead of deadlocking.

Timeout or cancellation first sends a request cancellation frame. An unresponsive peer is disconnected after the two-second grace period and its process tree is terminated. A declared application error does not kill an otherwise healthy provider. A process crash invalidates its services and dependents; writes are never replayed automatically. Stopping a generation revokes pages, subscriptions, handles and pending results. Foundation changes require restart; reloadable tools/providers are drained before a new worker starts.

The first cleanup result belongs to its generation. A drain timeout or failed release blocks further activation, reload, re-enable and replacement installation for that generation and affected dependents until the host restarts. Other releases still run once. Repeated closes return the original result; cleanup is not retried. `PLUGIN_CLEANUP` includes `details.plugins` (each with `plugin_id`, `generation`, `reasons`) and `restart_required: true`. Successful cleanup after a process fault still allows reload.

## Host configuration

`kernel.configuration` is the only writer of the host's existing `config.json`. Declare it in `services.requires`. `snapshot({})` returns `{values, revision}`; `commit({fields, expected_revision})` atomically merges fields and returns the committed snapshot. Revisions are local to one host run. A stale revision returns `CONFIG_CONFLICT` with the expected and current revision; read a fresh snapshot and reconcile the requested fields. A failed persistence attempt changes neither state nor revision and emits no event.

The kernel exclusively manages `plugin_service_bindings`, `plugin_pending_bindings` and `plugin_binding_error`. Public commits touching them return `CONFIG_READ_ONLY`. The selected settings provider validates business fields and implements localization, but does not persist its own host configuration snapshot. `settings.changed` is published only by `kernel.configuration` after a successful commit, with `{fields, revision}`; providers must not emit it. Consumers apply those fields without synchronously calling back into a settings worker during event delivery. See the standalone `settings-provider` example.

The existing `settings.patch` command accepts optional `expected_revision`. Forward it unchanged to the kernel commit when present; otherwise use the revision read before validation. Names and result shapes remain unchanged. Management uses it to reject stale plugin configuration maps instead of silently replacing a concurrent edit.

## Data and resources

`translation.batch` keeps one batch workflow for all entrypoints. Provider plugins return structured translations; common quality rules, partial-success handling and protected writes remain at the host boundary. Use `store.texts/texts.commit_machine` for machine writes, with the declared scope and expected versions. Do not write a translation database directly from another plugin.

Batch entries carry optional occurrence IDs; equal sources remain independent. Optional `histories` aligns one
frozen prefix with each entry and overrides batch `history` for that entry. Splits, retries and screen fields
preserve this association, including `NameUpdate.history_index`. Text writes, previews and deletion use ID
and version. Source-only compatibility operations require a unique match. New text records use the
`text_entries` collection and never import the old source-keyed translation cache.

Portable storage contracts cover texts, characters, installations, works, artwork, reading and playtime. Startup-only snapshot export/import uses bounded pages, row counts and SHA-256 digests; see `services.json` for the exact collection fields. `row_version` is a decimal string to preserve full integer precision. The default SQLite adapter additionally supports SQL-compatible database transfer and existing schema migration.

Large text lists use pages/batches. Images use `kernel.resources` handles instead of unbounded message bodies. Handles are bound to their owner or explicitly granted caller, resource kind and generation; `read({handle})` returns one bounded `{data: "<base64>"}` block. It has no offset/limit fields. Releasing a page or scope invalidates its handles. Cleanup methods may release existing resources during cancellation, but stale generations remain invalid.

## Game text presentation

For display controls, use `translation.presentation`. Read `snapshot` when
opening a view and subscribe to `translation.presentation.changed`. Embedded
mode depends on the connected game and a successful switch. Leave the active mode
in place on failure and keep the overlay available.

Keep current dialogue, speaker labels and interface text distinct. When rendering
a translation, use the current game, language and display identity. Discard stale
results after a page or session change. Preserve the original game text and
restore any display changes on teardown.

## Conformance tests

The application source contains four fixtures for the same contract across Python source, a Python native extension, Rust and C++. Run `python scripts/check_native_plugins.py` in the source checkout to compile and test host callbacks, events, translation, cancellation and errors. The harness supplies their `example.host` dependency. For a runnable application plugin that exposes a typed service, see the [React text browser](../assets/plugin_examples/react-panel/).

## Command scopes and public Python clients

Commands declare `application`, `game`, `text` or legacy `workbench` scope. Application commands need no game. Game/text commands capture the game, language and selected sources when invoked; changing focus cannot redirect their writes. Missing scope preserves legacy Workbench behavior. `plugin.tasks` owns independent task handles, progress, results and cancellation; each plugin still executes serially.

Interactive text commands receive an opaque `command_context`. The `workbench` service owns `command.texts.open/read/close` and `command.translations.apply`; the Python convenience methods attach the capability automatically. It is bound to the authenticated command plugin generation, captured game/language and task lifetime. These methods require a declared `workbench` dependency. Ordinary services, events and background tasks open an explicit `store.texts` repository instead. File dialogs use the independent `plugin.ui` service through `context.ui.choose_file()`; only the legacy `context.choose_file()` helper requires an interactive command.

`renpylens_sdk.repository`, `.batch`, `.recognition` and `.clients` are the shared public clients for bundled and external Python consumers. They own paging, handles and value conversion, while providers retain persistence, native operations and scheduling. `translate_batch` returns successes, failures and unfinished indices in the original order. The SDK package includes generated canonical types, `py.typed`, and `python -m renpylens_sdk create|types|check|test|doctor|inspect|dev|package`; `types` supports Python and TypeScript from the same manifest, and static checks never execute plugin code.
