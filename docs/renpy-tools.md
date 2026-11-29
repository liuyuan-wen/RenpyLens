# Ren’Py Tools

Ren’Py Tools is the external plugin `renpylens-tools.renpy`, disabled by default.
Its [source package](../plugins/renpylens-tools.renpy/) contains the host
controller, game implementation, locales and independent settings window. Enable
it on Plugins, then open its Home button. Translation does not depend on it.
The game toolbar contains gallery unlock/restore, dialogue-opacity and auto-advance controls.
The host's generic `game.extensions` transport schedules changes on the game
thread; see the local [SDK guide](plugin-sdk-guide.md#game-extensions-and-home-buttons).

Game controls share `assets/ui/game-tools.json` with RPGM. Run
`python scripts/generate_theme.py` after changing it; `--check` verifies both
the game SDK's CSS and the native nine-slice skins. `GameToolsUI` adapts these
controls to Ren’Py; feature code supplies labels, actions and state only.
The native adapter uses logical window coordinates (DPI is applied by the
renderer), the engine's neutral style and system font faces. Skin scaling stays
in the renderer to preserve translucent borders.

Drag the header to move the toolbar within the game. Its menu stays below the
header and inside the window; tall menus scroll. Hover restores full opacity,
and setting feedback appears to the left for 1.6 seconds (on the right if needed).
Hover the header to open the menu; leaving the toolbar closes it after 0.6 seconds.
Returning cancels the delay, and dragging the header or a slider keeps it open.
Click the header, click outside or press Esc to close the menu. Positions
last for the current process; losing focus releases native mouse capture.
`game_tools_overlay.py` implements these behaviors without polling.

## Service API

Declare `renpy.tools` in a plugin's service dependencies. Generated Python and
Web SDK clients expose:

| Method | Parameters | Result |
| --- | --- | --- |
| `renpy.tools.status` | `game_id` | Discover gallery adapters and read runtime state |
| `renpy.tools.gallery` | `game_id`, `enabled` | Enable or restore temporary gallery checks |
| `renpy.tools.opacity` | `game_id`, `value` (0–100) | Preview dialogue background opacity |

All methods return `RenpyToolsStatus`. `opacity` is the saved setting;
`applied_opacity` is the last acknowledged runtime value, or `null` before an
acknowledgement. Gallery support is `unknown`, `supported`, `partial`, or
`unsupported`. Counts describe detected entries and adapter sites, not a promise
that every custom gallery is covered.

Persist opacity through `settings.patch`:

```json
{"fields":{"plugins":{"renpylens-tools.renpy":{"enabled":true,"settings":{"games":{"installation-id":{"dialogue_opacity":60}}}}}}}
```

Each game's options also accept `enabled` (default `false`) and `features`
(`gallery`, `dialogue_opacity` and `auto_advance`, all default `true`), and
`auto_advance_speed` (0–100, default `50`; higher is faster). Merge the map with
existing games. Disabling tools restores their effects while retaining the
opacity value. Enabling the gallery control does not unlock the gallery.

The game slider applies immediately, sends coalesced updates about every 120 ms,
and saves through the plugin's public settings service. Reset returns to 100%. Actual
gallery unlock state is never persisted. The public `game.extensions.event` notification updates
the plugin window without polling. Language changes update the game toolbar.
Click the dialogue percentage button to expand or collapse the slider and reset
control. The Home entry appears while the external plugin is running, matching RPGM Tools.

Click **Auto** to start native auto-forward and expand its speed slider. Moving
right is faster. Leaving the slider collapses it; clicking Auto while it is
active reopens the slider, and another click stops playback, matching RPGM.
Only speed is saved per game; enabling the feature does not start playback.
The game's Auto control and normal click-to-stop behavior remain effective.
The plugin uses native `Preference`/`SetField` actions for `afm_enable` and
`afm_time` (30–0.1 seconds per 250 characters), retaining native text/voice
timing and modal handling. Disabling or reloading releases owned preferences
and preserves later changes made in the game's settings.

## Runtime adapters

- Native Gallery button/image checks and Replay sensitivity use reversible
  wrappers. Disabling a retained wrapper makes it inert, including when another
  mod wraps it later.
- Custom adapters reuse the read-only catalog analyzer. They clone relevant SL2
  screens and replace proven unlock terms in visibility, sensitivity, and image
  catalog filters. Page/category predicates remain intact. Clones bypass the
  engine's disk screen cache.
- Unknown action implementations and predicates with side effects remain
  unchanged. Add generic adapter fixtures before extending recognition.
- Dialogue opacity wraps the background of an identified dialogue Window. It
  does not apply alpha to the Window's text. Tagged, unique transforms prevent
  repeated alpha multiplication and allow reset after screen reconstruction.

Tool state belongs to imported runtime modules, outside the game store.
Unlocking does not write persistent progress; genuine progress is retained.

## Control protocol and tests

Hook capability `renpy_tools: 2` includes the game directory and process session
ID. The host checks the selected installation, correlates request IDs, rejects
expired requests and ignores old notifications using the Hook event sequence.
Transport success alone never confirms an operation. Old Hooks require reload.

The fixed `configure` operation synchronizes enabled tools, opacity and labels.
`renpy_tools_setting` carries game-side opacity changes;
`renpy_tools_action` reports gallery operations. Notifications retain the same
session and sequence checks as command replies. The toolbar is an always-shown,
nonmodal native screen; its labels are excluded from translation capture.

Run host tests with `python -m unittest discover -s tests -p test_renpy_tools.py`.
Set `RENPYLENS_TEST_RENPY` to an existing Ren’Py executable and run
`test_renpy_tools_runtime.py` for isolated engine checks. Repeat with Ren’Py 7
and 8. Fixtures and saves use temporary directories, never installed game data.

Validated isolated fixtures: Ren’Py 7.6.3 and 8.1.0, including save/load,
rollback, screen reconstruction, native toolbar rendering/actions, disabling
tools and coexistence with a later method wrapper. Native focus/pointer tests also
cover dragging, bounds, click suppression, slider capture, feedback expiry,
scrolling and lost-release recovery. Fixture assertions are converted to explicit
checks so optimized Python distributions still execute them. The engine fixture uses SDL's
dummy video driver and software rendering; it does not open a game window.
On Windows, set `RENPYLENS_TEST_RENDERER=gl2` for an offscreen graphics window;
`RENPY_HIGHDPI=1`, `1.5` or `2` selects DPI for rendering and resize checks.
`RENPYLENS_TEST_ARTIFACTS` selects an existing directory for six-language PNGs.
The browser counterpart is `desktop/tests/e2e/game-tools.spec.ts`.
