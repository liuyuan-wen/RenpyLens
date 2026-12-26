# RenpyLens Plugin SDK Guide

[简体中文](plugin-sdk-guide.zh-CN.md) · [Plugin UI SDK](plugin-ui.md)

New authors should start with the [quickstart](plugin-quickstart.md): two files,
loading, editing, reloading and packaging. These guides, SDKs, examples and
protocol definitions ship with the application; Development docs opens a local copy.

RenpyLens plugins can add translation engines, Workbench commands, host-rendered
pages, and separate Web windows. All launchers use the same service contracts and public SDK defined in this guide.

Choose a runnable starting point from the [plugin examples](plugin-examples.md).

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


## Choose the public extension point

Use the [generated API reference](plugin-api-reference.md) or `python -m renpylens_sdk inspect --offline` before choosing a service. Online `inspect` also lists actual providers and versions. Business services come first; `--all` includes foundational replacements.

| Need | Public entry | Starting point |
| --- | --- | --- |
| Application action with no selected game | application command + ui.actions | [application-command](../assets/plugin_examples/application-command/) |
| Add a cover-search website | library.media.source, multiplicity many | [media-source](../assets/plugin_examples/media-source/) |
| Route texts to different engines | context.translations + fixed text repository | [Provider selection and protected writes](#protected-translation) |
| Observe visible dialogue, e.g. for TTS | context.session + session.text | [current-text](../assets/plugin_examples/current-text/) |
| Custom translator API | translators + translate_batch | [http-translator](../assets/plugin_examples/http-translator/) |
| Add native/game integration | scoped host service, then SDK client | game.extensions and the two tools in plugins/ |

Add ordinary behavior through existing contracts and UI contributions. Extend a host service when native windows, filesystem ownership or game transport is required. Keep business policy in plugins. Infrastructure replacement is for changing an entire implementation and may require restart.

## Contexts, tasks and UI placements

A command's `scope` is `application`, `game`, `text` or `workbench`. Application commands work without a game. Game/text actions capture their game, language and selected source texts when triggered, before an input dialog opens. They cannot write into a newly focused game. Missing scope preserves legacy Workbench selection and cancellation semantics. Explicit `context.texts.open(game_id, language)` repositories also keep their target.

`context.tasks.run(command_id, game_id=..., target_lang=..., sources=...)` returns a handle with `id`, `snapshot()`, `cancel()` and `wait()`. Its task state/progress/result are independent of Workbench and other plugins. Each plugin retains serial execution: return from the callback that starts a command before waiting for that same plugin to execute it. Do not wait for a new command from inside its own active command. For long subscriptions, use `context.spawn`, check cancellation, and register releases with `defer`. Stop/reload cancels and drains owned work; late results cannot write.

Use `context.ui.choose_file(save=False, title='Choose input', filter='*.txt')` for a native dialog; cancellation returns an empty path. `context.progress(done,total,message)` reports to the invoking task. No direct native RPC is needed.

Declare generic actions and sections, referencing commands, windows or panels already in the manifest:

```json
{
  "ui": {
    "actions": [{"id":"inspect", "name":"Inspect", "placement":"library.game", "command":"inspect"}],
    "sections": [{"id":"details", "placement":"library.details", "panel":"details"}]
  }
}
```

Placements are `home`, `library.game`, `library.details`, `workbench`, `texts`, `translation.services` and `settings`. Actions needing missing game/text context are hidden. Sections reuse declarative controls or isolated HTML resources. Old toolbar/home_actions and panel declarations adapt into this rendering path; pages do not identify individual plugins. A stopped/failed plugin loses its actions, panels and windows.

## Own configuration without copying application settings

`context.config.get()` reads defaults plus saved fields. `patch({'field':value})` changes only declared fields, using the same commit and password storage path as settings forms. `update(transform)` retries revision conflicts; return the fields to patch. `subscribe(callback)` reads your new values after a committed change.

```python
values = context.config.get()
context.config.patch({'label': 'My label'})  # label is declared in settings
per_game = context.config.for_game(context.game_id)
per_game.patch({'enabled': True})
stop_listening = per_game.subscribe(lambda values: context.log('Game settings changed'))
```

Declare `game_settings_schema` for business validation of per-game JSON. Patches merge fields and keep other plugins/games intact. Own configuration, session, UI, tasks and capabilities clients are implicit host services. `context.settings` remains the invocation snapshot for compatibility. `context.config.shortcuts()` reads this plugin's declared shortcut bindings, preserving an explicitly cleared key. Ren’Py/RPGM tools use these clients.

## Optional providers and translation composition

Declare `services.requires` for strong dependencies. Use `services.optional_requires` with a version range for optional sources. `context.require(name).providers()` returns compatible, running provider plugin IDs; `.call(method, params, provider=id)` targets one. Subscribe to `services.providers_changed` to discover again after activation, failure, stopping or reload. Losing an optional provider does not stop the consumer; catch unavailable/failed calls. Strong dependencies continue to block activation or stop dependents when their source fails. This is the same registry and lifecycle used by built-in modules.

VNDB, Steam and external artwork sources implement `library.media.source` (`info`, `search`, `fetch`). New providers appear in the existing media search. Persist your source's own external ID; return candidates through the canonical media types. The media-source example includes mocked HTTP and a test.

Use `context.translations.providers()`, `.open(provider_id)` and `.status(provider_id)` for composition; declare `translation`, `translation.batch`, `translation.schedule` and `settings` as used. Provider connection settings are read by the SDK. The host isolates cooldown by connection/credential identity; models using the same connection/key share necessary limits. Delegated calls inherit cancellation, priority, deadline and task budget. The original task's total quota still applies across routes. Errors remain `ServiceError` with `code`, `message`, `details` (including retry_after/pause), and batch results preserve valid siblings and per-item failures. Call status before retrying a cooled route. Policy such as route order, file translation and long-sentence filtering belongs to the plugin.

## Current dialogue and display identity

Use `context.session.snapshot()` for scope/current text and `games()` for saved games. Declare `session.text` in `subscribes` and use `context.session.subscribe_text(callback)`.

Events include game_id, session_id, display_id, sequence, source, translation, speaker, choices, target_lang, kind, state, reason and origin. A new game display gets a new display_id even when source text repeats. Stream fragments update the same display; cached results can immediately be complete. `reason=refresh` redraws the same instance, and `state=cleared` removes it. `origin` distinguishes game/cache/translation/stream/refresh. Prefetch results never represent current dialogue. The current-text example handles one complete display once, providing a starting point for TTS or other background consumers.

## Overlay and embedded translation

Declare `translation.presentation` in `services.requires`. Call `snapshot({})`
to read `game_id`, actual `mode` (`overlay` or `embedded`), `preferred_mode`,
`available`, `switching` and `error`. `available` becomes true after the connected
game confirms its text presentation runtime. `set_mode({"mode":"embedded"})`
completes after game execution is acknowledged and remembers a successful choice
for that game. Failed switches preserve the active mode. Subscribe to
`translation.presentation.changed` and read a snapshot when opening your view.

The host controls native windows. Overlay body visibility is independent of the
presentation mode. Keep dialogue, speaker labels and UI text distinct.

Use `translation.live.interfaces_typed({game_id, entries})` for interface text.
Field definitions are in the [API reference](plugin-api-reference.md). Use
`cached_only: true` for ready results and handle omitted keys. Keep each widget’s
identity even when several widgets share the same source text. UI text does not
add to reading history.

## Test and attach from your own directory

Automatic live translation can use `store.texts.texts.accept_machine` (service
1.2+) through `RepositoryClient.accept_machine`. It validates the same scope,
entry versions and manual-translation protection as `commit_machine`, publishes
accepted values in memory, and queues persistence. Acceptance does not confirm
durability; an abnormal exit can lose pending automatic cache values. This method
cannot replace manual translations. Existing `commit_machine` and manual-edit
methods retain their durable completion semantics.

`context.http` reuses generation-owned connections. Each call retains its own
cookies (including redirects); response cookies are cleared before another
invocation reuses the connection. Requests keep their existing timeout,
cancellation and proxy behavior, and the worker closes its pool on stop.
Explicit provider intervals, task quotas and server cooldowns still apply;
foreground admission has no additional fixed half-second delay.

Bind display updates to the active game, language and display identity. Discard
results for displays that have been cleared or replaced.

See the [quickstart](plugin-quickstart.md) for the full loop. `check` is static; `test` runs your tests using `renpylens_sdk.testing`, with contract-checked mocks, real httpx transports, controlled events/cancellation and temporary data. `doctor` compares host/SDK compatibility, resources and required provider versions. `dev DIRECTORY` directly mounts source in the running app; `--watch` reloads generated resources after checks. Neither command launches another application.

The local authenticated descriptor is stored in `data` beside RenpyLens on every platform. An explicit `--config-dir` takes priority over `RENPYLENS_CONFIG_DIR`. Source checkouts can set `data_dir` in `.renpylens-dev.json`, relative to the checkout. Pass `--config-dir PATH` or set `RENPYLENS_CONFIG_DIR` when using another profile. `--replace` temporarily replaces only a reloadable external installation with the same ID. Development settings/data are isolated under plugin_development/id. Exit/disconnect stops the mount and restores the original installation/enablement without deleting source. Save failures preserve the active generation; cleanup failures block replacement/removal and report restart requirements. Static check failures preserve active code; activation failures can be fixed and retried.

Templates are `application`, `text`, `translator`, `service`, `background`, `web` and the `command` alias. `create --template service --service library.media.source` inserts the canonical contract and typed method skeletons. `create` generates types and a test; `types` regenerates custom interfaces from the manifest. Bundled vendor/ packages are loaded automatically by the worker.

## Develop with the standalone SDK

### Load and test in RenpyLens

Open **Plugins → More → Open plugins directory**. Put your plugin folder there,
with `plugin.json` directly inside it, then choose **Refresh list**. Select the
plugin, configure it if needed, and enable it. New plugins are disabled by default.

Edit files in that folder and click the plugin's **Reload** to test changes. Use
**Open folder** to return to its source. Disabling a plugin stops it; **Uninstall**
removes its files, including local code changes, while keeping settings and the
separate plugin data directory. Back up edited code before uninstalling. Reinstalled
plugins remain disabled until you enable them again. Plugins marked as requiring a
restart apply changes after restarting RenpyLens. A plugin still used by another
module or selected as a service provider must be released before uninstalling.

To distribute a plugin, ZIP its directory with `plugin.json` at the archive root
or inside one top-level folder. Recipients can use **Install plugin** to install it.

### Create and check a project

In your own Python 3.11+ environment, run `python -m pip install ./python-sdk`
from the bundled development kit root. The SDK runs independently of the application.

```bash
python -m renpylens_sdk create my-tool --id author.my-tool --template command
python -m renpylens_sdk types my-tool
python -m renpylens_sdk check my-tool
python -m renpylens_sdk package my-tool dist/my-tool.zip
```

Templates are `application`, `text`, `translator`, `service`, `background`, `web` and `command`. `types` generates both `services_generated.py` and `services.d.ts`; use `--language python|typescript` and optional `--output` for another location. `check` validates the manifest, dependency ranges, entry point, UI resources and existing generated types without importing or running plugin code. Runtime contracts are exercised separately. The tool does not install plugin dependencies.

Canonical service parameters, results, progress and events are generated from `services.json` and shipped with `py.typed`. `context.require('store.texts')` infers its method signatures. For custom Python services, import the generated `Services` facade and use `Services(context).require('author.my-tool.service')`. Web consumers import the generated declaration. Both outputs come from the manifest, with no second handwritten schema.

Custom events use `Services(context).subscribe('author.my-tool.event', callback)` so their payload type also comes from the manifest.

## Game extensions and Home buttons

The optional [Ren’Py tools](../plugins/renpylens-tools.renpy/) and
[RPG Maker MV/MZ tools](../plugins/renpylens-tools.rpgmaker/) are complete
external plugin sources, including controllers, game scripts, locales and React
windows. On first launch, the portable release installs both tools in the profile's `plugins` directory with their toggles off.
Host upgrades update verified, unmodified official copies and preserve local edits and uninstall choices.
You can also import a plugin ZIP to update an existing installation. The offline kit includes
both source examples under `plugins/`. Install the kit's workspace dependencies
and build each example frontend to generate its `ui/` files.

Add the following to an otherwise complete manifest:

```json
{
  "game_extensions": [{"id":"tools", "engines":["renpy"], "root":"game", "entry":"main.py"}],
  "ui": {
    "windows": [{"id":"settings", "name":"My tools", "entry":"ui/index.html", "capabilities":["services.call", "events.subscribe"]}],
    "home_actions": [{"id":"tools", "name":"My tools", "window":"settings"}]
  },
  "services": {"requires":{"game.extensions":">=1.0.0,<2.0.0", "settings":">=1.0.0,<2.0.0"}}
}
```

Use `rpgmaker_mv` and/or `rpgmaker_mz` with a JavaScript entry for RPGM. An
extension uses one engine runtime. The host validates resources inside the
declared directory, stages fresh source and chooses the active game transport.
Home buttons come from running contributions and reference declared windows.
Stopping or failing a plugin removes its buttons and closes its windows.

An action in `ui.actions` or `ui.home_actions` can declare
`"state":{"game_setting":"enabled"}` to display “My tools: On/Off”. The field
must be a boolean in `game_settings_schema`. The label follows the saved setting
for the action's game, updates after configuration changes and game selection,
and shows Off when there is no selected game or saved value. It represents the
configured switch; game execution still requires an acknowledgement.

`context.require('game.extensions')` exposes:

| Method | Parameters | Result |
| --- | --- | --- |
| `snapshot` | `{}` | Selected `game`, `connection` (`disconnected`, `legacy`, `ready`), `session_id` |
| `load` | `extension_id`, `game_id` | `{handle}` owned by this plugin generation and game session |
| `call` | `handle`, `method`, `params` | Game entry's JSON result after execution |
| `unload` | `handle` | Final JSON result after cleanup |

Wait for `ready`, and reconcile on `game.extensions.changed`. `legacy` requires
updating the Hook and restarting the game. The host directly receives execution
acknowledgements, independently of the serialized plugin worker. Calls time out
after five seconds; expired requests, old sessions and old handles are rejected.
`game.extensions.event` carries `{plugin_id,handle,name,payload}`; filter owner
and handle. The host discards events older than the last acknowledged sequence.
Treat `session_id` as an opaque connection key. Reattaching releases previous
game extensions and changes this key, even when the game process stays alive.

A Python entry implements `activate(context)` returning an object with
`call(method,params)` and `close()`. JavaScript exports `activate` returning the
same interface. Execution runs on the game thread. Ren’Py exposes `context.renpy`;
import shared UI/theme and read-only analysis through
`renpylens_semantics.game_sdk`. RPGM runs in the game renderer with engine globals
and a separate relative-module cache for each generation. Both contexts offer
`defer(release)` and `emit(name,payload)`. RPGM also offers `theme`, child `scope()`,
`listen(target,event,callback,capture)` and `replace(target,key,callback)`.
Close the child scope before reconfiguring. Released wrappers become inert even
if retained by another mod. Release screens/DOM, timers, listeners and temporary
effects. Cleanup errors block reload/uninstall and retain files until restart.

For a native Ren’Py toolbar, use `GameToolsUI` and `create_overlay` from the game
SDK. They provide shared idle fading, hover/pressed states, pointer and drag cursors,
and pointer capture. The header opens on hover; leaving the header, panel and their
connecting gap closes the menu after `THEME['behavior']['collapse_delay']` (0.6 seconds).
Reentry or a captured drag cancels the close. Call `overlay.dismiss()` when removing the toolbar to release
its cursor registrations and mouse grab; the game's cursor settings are preserved.

The Ren’Py tools' `game/renpy_auto_advance.py` shows how to control native
auto-forward with `Preference`/`SetField`, retaining text/voice timing. Its toolbar
reuses the shared button and slider controls, saves speed through a game event,
and releases owned preferences on stop/reload without overwriting later game changes.

Both tool plugins save `hide_name` and `hide_dialogue` in their per-game settings.
The Home tool console selects feature availability (`features.text_visibility`
for Ren’Py, `features.textVisibility` for RPGM); the in-game buttons update each
choice independently through game events. Disabling the feature removes both
buttons and restores the text, keeping the saved choices. Ren’Py's `game/renpy_text_visibility.py`
and RPGM's `game/text_visibility.js` hide rendering while preserving source text
and native dialogue processing, and restore it when the plugin stops or reloads.

The public `renpylens_sdk.game_plugin.GameExtensionPlugin` helper manages a
single extension and connection changes. See the two tool packages for its
control service/event declarations. Validate your business fields in `options`.
The `config` passed to `payload(game_id, config)` already contains this plugin's
settings; read per-game values directly from `config.get('games', {}).get(game_id, {})`.
Save changes through `context.config.for_game(game_id).patch(...)`; this preserves
other games and plugins. Saved configuration is applied only after a game acknowledgement. Old tool options and
explicitly unbound shortcuts migrate once; migration does not enable plugins.

Declare commands and `ui.shortcuts` with `"scope":"game"` to use shared shortcut
settings and conflict checks. The desktop does not dispatch these commands;
read bindings with `context.config.shortcuts()` and pass them to the game entry.
Keys in the returned mapping are local shortcut IDs; an empty string means unbound. Ctrl/Meta keep
their literal meaning on macOS. The optional `renpy.tools` contract is supplied
by the external Ren’Py plugin; startup does not depend on it.

Copy into the plugins directory → refresh → enable → select a connected game.
Edit controller/game source and reload to test. Rebuild the package's `ui/` after
frontend edits. Verify that connecting a game applies saved options and shortcut
bindings; enabling while disconnected does not exercise `payload`. Test repeated
disable/reload, then package and install a ZIP.
Uninstall retains settings/data; reinstall stays disabled. Each package README
contains its frontend build command. Translation and prefetch run independently.

## Dialogue context in translation requests

`BatchRequest.history` is an optional sequence of `TranslationHistoryEntry(source, translation='', character={})`.
Pass it with `BatchRequest.from_texts(..., history=history)`. It is reference context and does not add items to the
result or progress indices. The shared batch service preserves it through splitting, recovery and screen-text
processing. Translation plugins receive these entries as `context.history`; plugins may choose how to use them.

`TranslationEntry.id` identifies an individual occurrence, including equal text. Supply `ids=` to preserve
host identities; plain-text requests allocate separate local IDs. `BatchRequest.histories` optionally supplies
one frozen prefix per item (`context.histories` in translator plugins); otherwise the batch uses `history`.
Recovery starts with the prefix of its first remaining item, including intervening cached dialogue.
Forward IDs and per-item histories when delegating. A returned `history_index` refers to its owner's prefix.

Treat the supplied history as fixed context for its item. Keep route histories
separate and keep predicted lines out of reading history. Offline bulk translation,
arbitrary Workbench entries and standalone OCR do not inherit live history.

Use the captured game, language, text ID and version for edits and deletes.
Workbench text commands receive the selection in `context.ids`. Use
`texts.delete_entry` with the entry ID and version so a late write cannot restore
the deleted entry.

## Translation typography and fonts

`TranslationEntry.token_values` (also `TextEntry.token_values`) defaults to `{}`. It maps source tokens to current example values so providers can understand dynamic text while returning the original tokens. Use `BatchRequest.from_texts(..., token_values=[...])` to forward these examples; values are per item and are never part of the output.

`TranslationEntry.typography` defaults to `{}`. It carries a base `font`, an optional
`speaker_font`, `font_group` fallback references, and `spans` with `start`, `end`, and
`font`. Font references use opaque host IDs. Every range is a Unicode code-point
half-open interval, including across supplementary characters; convert offsets
when using JavaScript strings or Qt cursors. Text and translations remain plain text.

Pass `typographies=` to `BatchRequest.from_texts`. Results expose
`BatchResult.style_spans[index]`; progress and plugin `TranslationResult` accept
`style_spans` too. Forward these fields with IDs, histories and name updates.
Old providers can return only text: the host then applies the base font.
Repository writes use the captured text version; manual edits discard local ranges.
Font configuration does not change translation cache identities.

Preserve dynamic placeholders. If local styles are unavailable, return otherwise
valid translations and let the host use its base font.

The public `fonts` service provides `fonts.catalog`, `fonts.download`, `fonts.cancel`, `fonts.status`,
`fonts.system`, `fonts.check`, `fonts.preview`, `fonts.game_fonts` and `fonts.classify`. Declare the service
dependency to use it. Call `fonts.download` only after a user action; the host controls
pinned URLs, hashes, licenses and storage. `fonts.preview` uses the overlay's Qt renderer
and reports actual glyph sources and readiness. `fonts.check` verifies the fixed target
language set and the declared fallback chain, not all Unicode. System selections
contain family and face names from `fonts.system`; game resources and classifications use
font IDs, never arbitrary paths. `fonts.classify` saves a per-game correction (`""` restores
automatic classification). `fonts.changed` invalidates resource and preview state.
See [the pinned catalog](../assets/fonts/catalog.json) and its adjacent licenses.

## Automatic proper names

If automatic collection is unavailable, saved mappings and manual profiles remain
available. Translation plugins receive `context.extract_names` and
`context.collect_name_translations` and may return typed
`TranslationResult.name_updates` for successful items. When forwarding a request
or result, keep these flags, `entity_protocol` and its item and history indices.
Indices are zero based. Respect the original-name preference for personal names
when collection of their translations is disabled. Text-only providers remain
supported.

Use the character API to edit profiles. Send only changed fields and validate
the expected revision, especially when editing aliases or manual notes. Preserve
a user's newer changes if a response arrives against an old version.

Workbench `texts.clear` enables `include_names` by default; disabling it preserves the glossary.
The storage SDK's `repository.clear(include_names=True)` opts into the same cleanup; omitting the flag
keeps its existing text-only behavior. Glossary cleanup removes whole automatic profiles for the game,
including all language translations and notes. Profiles with manual names, translations, notes, gender
or classification remain unless `include_manual=True`. Requests started before cleanup cannot
recreate removed profiles. Text cleanup remains scoped to the selected target language.

## Process texts in a page or command

To trigger text processing from an embedded page, add the `commands.run` capability to the [React text browser](../assets/plugin_examples/react-panel/) and call `host.commands.run(commandId)` for a declared command. The command can declare `workbench` in `services.requires`, iterate `context.texts.iter_entries('cached')` and save through `context.translations.apply`, as in the [Workbench text round-trip](../assets/plugin_examples/text-roundtrip/). The host captures the game, language and scope generation when the command starts. `current`, `cached` and `full` snapshots use that captured context. Full scans remain a Workbench and engine capability. Legacy commands cancel on game or language changes. Explicitly captured commands retain their original target.

An ordinary service, event callback or background task opens its target explicitly:

```python
from renpylens_sdk import TranslationResult

with context.texts.open('installation-id', 'Chinese') as texts:
    for rows in texts.iter_entries(batch_size=100):
        results = [TranslationResult(row['id'], 'New translation', row['source']) for row in rows]
        texts.apply(results)
```

Declare `store.texts`. The SDK owns the repository and snapshot handles, adds entry IDs and character context, and obtains the write scope. This repository remains on its fixed target when the UI switches. `texts.characters` exposes the same character service methods used by bundled features. Selected-entry helpers need a command context. Native file dialogs are available independently through context.ui; opening a repository does not select a game in the UI.

Use `texts.missing_entry_ids(ids)` to check up to 2,000 exact occurrence IDs in one call without loading their source/context records. The result contains the absent IDs in that repository's game and language.

<a id="protected-translation"></a>

## Translate and save protected results

Extend a Workbench command by declaring `settings`, `translation.batch` and `store.texts`. Keep the entry IDs and versions captured before requesting translation.

```python
from renpylens_sdk import TranslationResult
from renpylens_sdk.translation_types import BatchRequest

with context.texts.open(context.game_id, context.target_lang) as texts, context.translations.open('openai') as translator:
    for rows in texts.iter_entries(batch_size=100):
        versions = {row['id']: row['version'] for row in rows}
        request = BatchRequest.from_texts(
            [row['source'] for row in rows], target_lang=context.target_lang,
            characters=[row['character'] for row in rows], ids=[row['id'] for row in rows])
        result = translator.translate_batch(request, on_progress=lambda value: context.log(value.state))
        accepted = [TranslationResult(row['id'], value, row['source'])
                    for index, (row, value) in enumerate(zip(rows, result.translations))
                    if value and index not in result.failures and index not in result.pending]
        texts.apply(accepted, expected_versions=versions)
```

The only batch operation is `translate_batch(request, *, on_progress=None) -> BatchResult`. Its translations, failures and pending indices retain input correspondence; a request error may coexist with valid results. Preserve successful entries. Quality and placeholder rules are shared with the host, and failed entries cannot become cached translations. `fill_missing` preserves existing translations; `replace_machine` can replace machine values. Manual edits remain protected, and stale expected versions return `EDIT_CONFLICT`.

`context.translations.providers()` requires `translation` and lists built-in, configured and enabled plugin providers. To route by sentence length, group entries by the desired provider and call `context.translations.translate_batch(request, provider_id=...)` for each group. Match results back to the original entry IDs. When trying a fallback provider, forward the same entry metadata and retry only entries that did not complete. Preserve successful translations and their name updates and style spans. Direct and indirect self-delegation return `REENTRANT_CALL`.

For a newly captured interface entry, `store.texts` supports `texts.commit_machine(..., create_missing=True, expected_versions={entry_id: None})`: atomically create the record with the completed translation only if the ID is still absent. Existing or deleted entries, stale scopes and manual edits remain protected. This avoids requiring a source-only disk commit before starting a request.

An optional `on_progress` callback opts into `notify_accepted` and receives `{"accepted": {entry_id: translation}}` after complete values pass quality/version checks and their SQL writes succeed, before the durable commit finishes. Direct JSON callers set `notify_accepted=True`. `translation.live.interfaces_typed` forwards these as `{"ready": {request_key: translation}}` for immediate display. These are complete results, not model stream fragments; the method still waits for persistence and reports any write failure. Never treat this notification as a successful disk commit.

## Recognize an image

Declare `ocr.recognition` and `kernel.resources`:

```python
blocks = context.ocr.recognize(png_bytes, settings, progress=lambda done, total, message: context.log(message))
```

The public OCR client creates and releases the scoped image handle, converts results to `OcrBlock`, and preserves structured service errors (`OCR_ERROR` becomes `OcrError`). It also accepts a cancellation signal. Resource reads return one bounded base64 block; there is no offset/limit resource protocol.

<a id="background-tasks"></a>

## Subscribe and run background work

For dialogue-specific work, start from the [current text subscriber](../assets/plugin_examples/current-text/). To process another event, declare it in `subscribes`, enqueue its payload with `context.subscribe('session.message', callback)` and process it in the task context supplied by `context.spawn(operation)`. Tasks belong to the plugin generation. Open an explicit repository inside a task when writing game data, and check `task.cancelled` in long loops. `spawn` returns a cancellation function. Register file handles and other cleanup with `context.defer`. The host drains tasks before calling `deactivate` and running deferred releases once in reverse order, including after another cleanup fails.

## Cancel and observe service requests

Python clients share `.service`, `.providers()` and `call(method, params, *, provider=None, cancel=None, on_progress=None)`. `cancel` only needs `is_set()`, such as `threading.Event`. Progress values follow the method contract; provider handlers can send them with `context.report_progress(value)`. Workbench task progress uses `context.progress(done, total, message)`.

Web clients use the same service and method names:

```typescript
const controller = new AbortController();
await host.services.require('translation.batch').call('translate_batch', params, {
  signal: controller.signal,
  onProgress(value) { console.log(value.index, value.text); }
});
```

`provider` selects a multi-provider extension. Signals and callbacks stay outside JSON parameters. Requests belong to the authenticated plugin generation and page instance. Closing a page, stopping a plugin or timing out cancels its calls and removes progress listeners; late messages are discarded. Callbacks execute outside the RPC reader and global locks and may call another service. If a Python progress callback raises, the request is cancelled and drained before the error is returned. An unresponsive worker is reclaimed after the cancellation grace period. Errors expose `code`, `message` and `details` through `ServiceError`.

## Runtime and public services

The host is a small kernel plus bundled and external plugins. Bundled plugins are enabled by default and can run in-process; external plugins always use one supervised process per plugin generation. Both use the same service schemas, dependency resolution and lifetime rules. External plugins can explicitly replace foundational services as well as extend providers and tools.

See the [plugin manifest](../protocol/public-plugin.json), [public services and events](../protocol/public-services.json) and [UI schema](../protocol/plugin-ui.json). Read the [wire protocol](plugin-protocol.md) for native implementations and the [licensing notes](plugin-licensing.md) before distributing code.

```json
{
  "id":"author.tool", "name":"My tool", "version":"1.0.0",
  "entrypoint":"plugin:Plugin", "requires_host":">=2.0.0,<3.0.0",
  "services": {
    "provides":{"author.tool.inspect":{"version":"1.0.0","methods":{
      "length":{"params":{"type":"object","properties":{"text":{"type":"string"}},"required":["text"],"additionalProperties":false},"result":{"type":"integer"}}
    }}},
    "requires":{}
  }
}
```

```python
class Plugin:
    def activate(self, context):
        context.provide('author.tool.inspect', {'length':lambda p:len(p['text'])})
        context.defer(self.release)
    def release(self):
        pass
    def deactivate(self):
        pass
```

Use `context.require(service).call(method, params)` for declared dependencies, `context.emit`/`subscribe` for typed events and `context.spawn` for cancellable background work. JSON values only cross services. The host validates parameters/results and binds caller identity, request generation and resource handles. A completed request is not a background capability.

For a canonical service, declare its name with `{}` under `services.provides`; the host uses its exact current contract. Foundational service replacement is an advanced integration: bindings are kernel-managed configuration, and the normal plugin page does not expose a binding editor. Stage a binding through the kernel management interface, then restart. Migration and health checks confirm it; failure opens recovery with the previous binding/data retained. Reloadable providers/tools stop tasks and release resources before replacement.

If task draining or a resource release fails, `PLUGIN_CLEANUP` blocks repeated reload, re-enable, dependent activation and replacement installation until restart. Releases run once and remaining releases are still attempted. Restart after fixing the resource owner; the host does not retry a failed cleanup in the same run.

### Replacing settings

Require `kernel.configuration` and use its `snapshot` and `commit` methods for the host configuration. Keep business validation and `locale.get` in your provider. Never maintain or write another complete `config.json` snapshot:

```python
configuration = context.require('kernel.configuration')
snapshot = configuration.call('snapshot')
result = configuration.call('commit', {
    'fields': {'ui_theme': 'light'},
    'expected_revision': snapshot['revision'],
})
```

Both methods return `{values, revision}`. `CONFIG_CONFLICT` means the snapshot is stale: read again and reconcile the fields. A failed write changes nothing. The binding fields `plugin_service_bindings`, `plugin_pending_bindings` and `plugin_binding_error` are kernel-only (`CONFIG_READ_ONLY`). `settings.changed` belongs to the kernel, with committed `{fields, revision}`; do not emit it yourself or synchronously reread settings inside a subscriber. Apply the event fields to your local snapshot. Revisions reset when the host restarts. The `settings-provider` example is independently runnable through the public SDK and intentionally uses minimal validation and English locale metadata; production replacements supply their complete validation and catalogs.

`settings.patch` also accepts optional `expected_revision`; a replacement forwards it unchanged to `commit` when supplied. Existing callers can keep submitting only `fields`. Plugin management uses the revision to avoid overwriting a concurrently edited plugin configuration map; desktop command names and result structures stay the same.

Source plugins use `runtime.kind: "python"` (the default). Python native extensions use that same worker and declare `python_abi` and supported `platforms`. Rust/C++ plugins use `runtime.kind: "executable"` and platform-keyed `targets` containing package-relative programs. No shell or automatic dependency installation is involved. See the [native plugin guide](plugin-native.md) for build requirements and the [protocol guide](plugin-protocol.md) for conformance tests.

Generate custom Web service types with:

```bash
python -m renpylens_sdk types path/to/plugin --language typescript --output path/to/frontend/services.d.ts
```

Import that declaration, then call `host.services.require("author.tool.inspect").call("length", {text:"Hello"})`. Parameters and results are inferred from the manifest; callers cannot assert another return type. Web errors expose `ServiceError.code`, `.message` and `.details`.

## Plugin layout

```text
my.plugin/
  plugin.json
  plugin.py
  resources/          # optional bundled assets
  panel/              # optional built frontend
```

Use a stable, namespaced plugin ID. It must start with a letter or number and may
also contain `.`, `_`, and `-`. The entry point is `module:Class`; its class must
have a no-argument constructor.

```json
{
  "id": "author.my-plugin",
  "name": "My plugin",
  "version": "1.0.0",
  "entrypoint": "plugin:Plugin",
  "description": "Translate dialogue through my service.",
  "usage": "Configure the endpoint, enable the plugin, then select its engine.",
  "translators": [{ "id": "main", "name": "My service" }],
  "commands": [{ "id": "process", "name": "Process texts" }],
  "services": {"requires": {"workbench": ">=1.0.0"}},
  "settings": [
    { "id": "endpoint", "label": "Endpoint", "type": "text", "default": "" },
    { "id": "api_key", "label": "API key", "type": "password", "default": "" }
  ]
}
```

`description`, `usage`, `template`, `locales`, `translators`,
`commands`, `settings`, and `ui` are optional. Discovery reads only `plugin.json`;
it does not import Python code. Declare only features implemented by the
entry-point class; a single class may inherit both `TranslatorPlugin` and
`CommandPlugin`.

Localized manifest text belongs under `locales.<locale>`. Supported keys include
`name`, `description`, `usage`, and `settings.<field-id>.label`.

## Translation engines

Declare each engine in `translators`. Its full host ID becomes
`plugin:<plugin-id>:<translator-id>`.

```python
from renpylens_sdk import TranslatorPlugin, TranslationResult, to_dict


class Plugin(TranslatorPlugin):
    def translate_batch(self, entries, context):
        response = context.http.post(
            context.settings["endpoint"],
            headers={"Authorization": f"Bearer {context.settings['api_key']}"},
            json={
                "source_lang": context.source_lang,
                "target_lang": context.target_lang,
                "game_title": context.game_title,
                "entries": [to_dict(entry) for entry in entries],
            },
        )
        return [
            TranslationResult(row["id"], row["translation"])
            for row in response.json()["translations"]
        ]
```

Return exactly one result for every input ID. Do not change IDs, merge entries,
or remove RenpyLens placeholders such as `⟦RL_V_1⟧`. Results pass the host's
placeholder and quality checks.

`TextEntry` provides `id`, `source`, `translation`, `speaker`, `entry_type`,
`character_id`, and `character`. `TranslationResult` provides `id`,
`translation`, and optional `source`.

`character` contains the speaker profile and optional `mentioned_characters`, a
list of profiles whose original names appear in this entry's source. These
profiles provide types, translations and notes for people, places, organizations,
named objects and terms; they do not change the entry's speaker.

## Workbench commands

The example below uses the legacy Workbench scope. New commands can declare `application`, `game` or `text` scope as described above; implement the same `run` method:

```python
from renpylens_sdk import CommandPlugin, TranslationResult


class Plugin(CommandPlugin):
    def run(self, command_id, context):
        if command_id != "process":
            raise ValueError(f"Unknown command: {command_id}")

        suffix = str(context.inputs.get("suffix", ""))
        written = 0
        for batch in context.texts.iter_entries("cached", batch_size=200):
            context.check_cancelled()
            results = [
                TranslationResult(entry.id, entry.translation + suffix, entry.source)
                for entry in batch
                if entry.translation
            ]
            if results:
                written += context.translations.apply(
                    results, mode="replace_machine"
                )["written"]
            context.progress(written, 0, f"Updated {written}")
        return {"written": written}
```

Text snapshot scopes:

| Scope | Contents |
| --- | --- |
| `current` | Selected Workbench entry |
| `cached` | All cached entries for the current game and target language |
| `full` | Full supported-game scan plus cached translations |

`iter_entries()` returns an immutable snapshot in batches of 1–2000 entries.
Check `context.capabilities["full_scan"]` before relying on `full`.

Use `context.translations.providers()` to list built-in, configured and plugin providers. Call `translate_batch(request, provider_id=...)` to select one without changing the active engine. Declare `translation`, `settings` and `translation.batch` for these operations. Commands using implicit snapshots and writes also declare `workbench`.

Use `apply(results, mode)` to write validated results. `fill_missing` is the
default; `replace_machine` may replace machine translations. Manual edits are
always preserved. A single call accepts at most 2000 results.

## Plugin context

RenpyLens creates `PluginContext` for each operation:

| Member | Purpose |
| --- | --- |
| `settings`, `inputs` | Saved settings and temporary command inputs |
| `game_id`, `game_title` | Current game identity |
| `source_lang`, `target_lang` | Current language scope |
| `characters` | Current character metadata |
| `translator_id` | Selected translator declared by this plugin |
| `resource_dir` | Path to installed plugin files; treat it as read-only |
| `data_dir` | Persistent private data directory |
| `timeout` | Host API timeout in seconds |
| `cancelled`, `check_cancelled()` | Cooperative cancellation |
| `http.get/post/request()` | Synchronous HTTP with bounded timeout |
| `config`, `config.for_game(id)` | Read, patch and subscribe to this plugin's own settings |
| `session` | Games, current session and visible-text state/events |
| `tasks` | Start commands and inspect/cancel independent task handles |
| `ui.choose_file()` | Host file dialog, available independently of Workbench |
| `choose_file()` | Legacy interactive-command file dialog; prefer `ui.choose_file()` |
| `progress()` | Task progress update |
| `log()` | Structured application log entry |
| `media.submit(candidates)` | Submit artwork candidates for the current game's gallery |

Use `context.data_dir` for persistent plugin data. Do not write into the install
directory or access the RenpyLens database directly.

`game_id` identifies one installation version. Grouping installations under a
library work does not merge translation caches, character data, or plugin
contexts. Media submitted for the current installation appears in the work’s
gallery with its version attribution; grouping grants no additional access.

### Cover and gallery candidates

Commands and UI Python backends can submit up to 100 `MediaCandidate` objects per
call. The host assigns the plugin source and current game, validates images and
stores originals and thumbnails. Submission does not change the cover or source
bindings. The user selects a candidate in **Details → Gallery**. Users can also
delete an image there; refreshing or resubmitting a dismissed candidate does not restore it.

```python
from renpylens_sdk import MediaCandidate

context.media.submit([
    MediaCandidate(url="https://example.org/cover.jpg", kind="cover", label="Cover"),
    MediaCandidate(path="images/menu.png", location="resources", kind="local_menu"),
    MediaCandidate(path="screenshots/scene.png", location="data", kind="screenshot"),
])
```

Use exactly one HTTPS `url` or relative `path`. Paths are restricted to this
plugin's resource or data directory. Supported kinds are `cover`, `release_cover`,
`screenshot`, and `local_menu`. An optional stable `id` updates only that plugin's
candidate. Cancelled or expired contexts reject submissions.
Check `context.capabilities["media_submit"]` before submitting media in this context.

Mark source text, translations, prompts, or response bodies as sensitive logs:

```python
context.log(response_text, level="DEBUG", body=True)
context.log("Service ready", event="service.ready", details={"count": 3})
```

Levels are `DEBUG`, `INFO`, `WARNING`, and `ERROR`.
Ordinary errors retain content-free code locations by default. `body=True` and
`DEBUG` records are collected only during the host's temporary ten-minute detail
recording session; saved legacy diagnostic preferences do not start recording.
The host supplies plugin identity and invocation correlation. Keep dialogue,
prompts, responses, and other free-form content out of ordinary `details`.
Use **Export diagnostics** in the log page to export the selected and previous
run, including state snapshots, independently of the current viewing filters.
Import and raise `PluginError` for an expected failure that should be shown to
the user; unexpected exceptions are logged by the host.

## Settings and command inputs

Plugin fields support `text`, `password`, `integer`, `number`, `boolean`, `choice`,
`textarea`, `multiselect`, `slider`, and `managed_choice`. Numeric fields accept
`min`, `max`, and `step`; fields may also define `required`, `hint`, and `options`.

Persistent values belong in top-level `settings`. Temporary values belong in
`commands[].inputs` and are available through `context.inputs` only while that
command runs.

```json
{
  "commands": [{
    "id": "process",
    "name": "Process texts",
    "inputs": [
      { "id": "suffix", "label": "Suffix", "type": "text", "default": "" }
    ]
  }]
}
```

## Declarative UI

Use a declarative page when standard controls and task results are sufficient.
It runs inside the main window and requires no JavaScript build.

```json
{
  "ui": {
    "pages": [{
      "id": "tools",
      "name": "My tools",
      "capabilities": ["settings.read", "settings.write", "commands.run"],
      "command": "process",
      "content": [
        { "type": "group", "label": "Options", "children": [
          { "type": "field", "field": "endpoint" },
          { "type": "field", "source": "inputs", "field": "suffix" }
        ]},
        { "type": "row", "children": [
          { "type": "command", "label": "Run" },
          { "type": "cancel" }
        ]},
        { "type": "progress" },
        { "type": "results" }
      ]
    }]
  }
}
```

Available layout nodes are `group`, `row`, `column`, `collapse`, and `tabs`.
Content nodes are `field`, `command`, `cancel`, `summary`, `progress`, `texts`,
`results`, and `preview`. `visibleWhen` and `disabledWhen` compare a setting or
command input with a literal value; arbitrary expressions are not supported.

Use `ui.pages` for sidebar pages and `ui.panels` for Workbench panels. Both use
the same content nodes. Use `ui.toolbar` for command shortcuts.

## Custom Web windows

Custom HTML/React can appear in a sidebar page using an isolated iframe (`ui.pages` with `entry`) or a restricted independent WebView (`ui.windows`). Both use the same Web SDK and shared UI. Interface IDs are unique across pages, panels and windows.

```json
{
  "ui": {
    "windows": [{
      "id": "editor",
      "name": "My editor",
      "entry": "panel/index.html",
      "capabilities": ["texts.read", "settings.read"]
    }]
  }
}
```

Window capabilities:

| Capability | APIs |
| --- | --- |
| `settings.read` | `host.settings.get()` |
| `settings.write` | `host.settings.patch()`; also requires `settings.read` |
| `commands.run` | `host.commands.run()`, `host.tasks.*` |
| `texts.read` | `host.texts.query()`, `host.texts.locate()` |
| `changes.preview` | `host.changes.preview()` |
| `changes.write` | `host.changes.commit()` |
| `services.call` | `host.services.require(service).call(method, params)` |
| `events.subscribe` | `host.events.subscribe(name, callback)` |

The host binds every call to the installed plugin and window. Tasks and previews
cannot be accessed across plugins or interfaces.

Use `host.context()`, `host.describe()`, `host.subscribe()`, and
`host.followTheme()` for context and lifecycle updates. `host.onClose()`,
`host.guardClose()`, and `host.close()` coordinate native window closing.

For React, use `@renpylens/ui` and `@renpylens/web-sdk/react`:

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

`PluginProvider` follows theme, locale, scope, tasks, and settings; it also
handles debounced saves and close guards. For custom layouts, use
`SettingsForm`, `SettingControl`, `usePluginSettings`, `useCommand`, `useTexts`,
and `useChanges`. Heavy table and virtual-list components are exported from
`@renpylens/ui/data`.

For browser development, use `createMockHost` from
`@renpylens/web-sdk/mock`. It is a development transport, not a production
fallback. Plain HTML may use the small `host` API directly or mount the prebuilt
declarative renderer from `vendor/runtime/panel.js`.

Custom UI backends are declared services registered in `activate(context)`. Call them through `host.services`, using generated types. Declare `services.call` on the page/window. HTTP, filesystem and compiled algorithm work belong in the worker.

## Lifecycle and compatibility

See [Native plugins](plugin-native.md) for extension builds, optional built-in
channel calls and cancellation of asynchronous operations.

- Plugin Python runs in a separate worker with the current user's permissions.
  Process isolation is not a security sandbox; install only trusted plugins.
- Keep imports and constructors cheap. Put network and file work inside actual
  operations.
- Check cancellation in long loops. Switching scope, deleting data, disabling,
  reloading, or quitting can cancel work and reject late writes.
- Instance state lasts for one worker generation. Persist restart state in `data_dir`.
- RenpyLens provides Python 3.11+, `renpylens_sdk`, and `httpx`. You may vendor
  pure-Python modules that do not require unsupported native dependencies.
  Native extensions must match the declared platform, architecture and Python ABI; runtime pip installation is not supported.
- Set `version` to your plugin's release version.

## Test, package, and distribute

The plugin manager lists plugins you install or load for development under **Custom plugins**.
The optional manifest field `category` describes their purpose. Its values are
`capture`, `translation`, `display`, `tools`, `library`, `core`, and `other`.

During development, copy the plugin folder into the RenpyLens plugin directory,
enable it, then use **Reload** for reloadable providers/tools after edits. Foundation changes require restart. Settings and `plugin_data/<id>` survive updates.

Validate and package with the installed SDK from your working directory:

```bash
python -m renpylens_sdk package path/to/my.plugin dist/my.plugin.zip
```

The packager validates `plugin.json`, checks custom-window frontend output, and
excludes development folders such as `node_modules`, `.git`, `frontend`, and
`__pycache__`. Users install the resulting ZIP from the Plugins page; they do not
need Node, pip, or a separate Python installation.

Before publishing:

- Test enable, disable, reload, cancellation, invalid settings, and offline
  failures.
- Test every declared capability and reject stale scope data.
- Verify light/dark themes, keyboard use, compact windows, and long translations.
- Do not include secrets, local paths, caches, source maps, or development tools.

Detailed custom-window and shared UI contracts are in
[`plugin-ui.md`](plugin-ui.md), with accompanying schemas for the [manifest](../protocol/public-plugin.json), [public services](../protocol/public-services.json) and [UI](../protocol/plugin-ui.json).

### Settings destinations

Declare `ui.settings` as `{id, name, fields}` (application page by default). Optional `page` is `application` or `translation`. Instead of `fields`, reference exactly one existing `panel` or `window` from the same manifest. Fields must be nonempty declared IDs. For example: `{"id":"preferences","name":"Preferences","page":"translation","window":"preferences"}`. Declare the referenced window normally with its existing entry and capabilities. The host merges declarations for one owner into one group per page, hides unavailable owners and supplies a settings shortcut. Localize names with `ui.settings.<id>.name` in `locales`. Disabling a plugin retains its settings. Do not add settings declarations for a plugin without configuration.
