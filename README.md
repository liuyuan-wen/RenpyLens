[![简体中文](https://img.shields.io/badge/Language-简体中文-4a9eff)](README.zh-CN.md)

# <img src="assets/app-icon.png" width="44" align="absmiddle"/> RenpyLens

**RenpyLens** is a beginner-friendly, drag-and-drop LLM game translator. No complicated setup—just drop in your game to translate dialogue, character names, and choices into virtually any language in real time.

The interface is available in English, Simplified Chinese, Traditional Chinese, Japanese, Korean, and Russian.

[Download](https://github.com/liuyuan-wen/RenpyLens/releases) · [Quick start](#quick-start) · [Engine support](#engine-support) · [Plugin SDK](docs/plugin-quickstart.md) · [Community & support](#community)

<img src="assets/screenshots/readme/en-hero.webp" alt="RenpyLens · AI Game Companion" width="100%">

## ✨ Highlights

- **Drag-and-drop launch, window attach & safe Hook removal**: Drop the game’s `.exe` onto Home to launch with the translation Hook, or attach to an already-running window. Uninstall the Hook cleanly anytime.
- **Built-in Channel + BYOK**:
  - **Built-in Channel**: Ready to use out of the box with China mainland and global routes.
  - **BYOK cloud & local models**: Supports **OpenAI, Gemini, Anthropic Claude, DeepSeek, OpenRouter, Groq, MiniMax, SiliconFlow, Moonshot / Kimi, xAI, Alibaba Qwen, Volcengine, Zhipu AI**, offline **Ollama**, and any **OpenAI-compatible endpoint**.
- **Context-aware LLM translation & local cache**: Uses LLMs for natural phrasing instead of stiff word-for-word output, and caches translations in SQLite while preserving manual edits to reduce repeat requests.

![Home drop zone and game launch controls](assets/screenshots/readme/en-drop-dark.webp)

## 🖥️ Overlay and Embedded Mode

**Live overlay**: Shows real-time translations while keeping the original screen visible. Borderless, movable, resizable, and customizable in font and opacity.

![Live translation overlay positioned over original Japanese game dialogue](assets/screenshots/readme/en-overlay.webp)

**Embedded Mode**: Switch to **Embed translations** from the overlay toolbar to render translations directly inside the game’s dialogue box instead of using extra screen space. Font adaptation matches the style closer to the original typography, and you can switch back to the overlay anytime.

![Embedded Mode rendering translated dialogue directly inside the game’s dialogue box](assets/screenshots/readme/en-embedded.webp)

## 📖 Context, Characters, and Prefetch

- **Story prefetch**: Prepares upcoming translations in the background while you read, including branch-aware prediction on games like Ren’Py to cut down page-turn waits.
- **Characters & profiles**: Uses earlier dialogue and character notes to keep names, pronouns, and tone consistent. Supports automatic character collection and manual editing of names, notes, and lines in the Workbench.
- **Script scan & batch translation**: Scan supported scripts, search text, batch-translate with progress tracking, rate limits, and cancellation, and edit lines manually.

![Character profiles and Workbench dialogue editor](assets/screenshots/readme/en-characters.webp)

## 📚 Game Library

Scan folders to organize covers and metadata, group different builds or versions of the same title, and track playtime, last launched dates, and reading progress.

![Dark-themed Game Library showing game cards and launch controls](assets/screenshots/readme/en-library-dark.webp)

<a id="quick-start"></a>

## 🎮 Quick start

1. **Open RenpyLens**: Download the full portable package `RenpyLens_vX.Y.Z_windows_x64.zip` from [Releases](https://github.com/liuyuan-wen/RenpyLens/releases), fully extract it to a writable, permanent folder, and run `RenpyLens.exe`.
2. **Drop in your game**: Drag the game onto **Home**, pick the source and target languages, and click **Load Hook and Start Game** (or **Attach by window**).
3. **Start playing**: View translations in the overlay (click **Show overlay** on Home if hidden), or switch to Embedded Mode from the overlay toolbar where supported.

> **Model tip:** Real-time translation works best with models that do not emit long chain-of-thought output, or where thinking can be disabled. When a provider cannot turn it off, latency increases and reasoning text may appear in translations.

Targets Windows 10/11 x64 and requires [Microsoft Edge WebView2](https://developer.microsoft.com/en-us/microsoft-edge/webview2/); legacy macOS builds are also available in [Releases](https://github.com/liuyuan-wen/RenpyLens/releases).

### Updating on Windows

- **First-time install / upgrading from v2.0.0 or earlier**: Download the full package **`RenpyLens_vX.Y.Z_windows_x64.zip`** from [Releases](https://github.com/liuyuan-wen/RenpyLens/releases), extract it to a permanent folder, and run `RenpyLens.exe`. Existing data in `AppData` migrates automatically into the app's `data/` folder (if your old folder already has a `data/` subfolder, copy it over before launching).
- **Upgrading from v2.1.0 onward**: Open **About → Check for updates** inside the app, download the update, and click **Restart and update**. Your settings, game library, and manual translations are preserved (if a game is connected, disconnect it in RenpyLens first—the game itself can stay open).

> **Download note:** `*_app_patch.zip`, `latest.json`, and `latest.json.sig` in Releases are only for the built-in updater. For manual downloads, always use `RenpyLens_vX.Y.Z_windows_x64.zip`.

<a id="engine-support"></a>

## 🎯 Engine support

RenpyLens currently focuses on **Ren’Py** and **RPG Maker (MV / MZ / VX Ace)**; other common engines such as **KiriKiri 2/Z, Unity, Godot, Artemis, and CatSystem2** have preliminary support and are still being refined.

For unsupported games or text baked into images, select a screen region to enable **continuous screen OCR** (local or cloud), which translates automatically when on-screen text changes.

## 🧩 Everything is a plugin

RenpyLens’s UI, engine adapters, translation channels, artwork search, OCR, and game tools all run on the same plugin architecture, using the same public interfaces available to third-party authors without modifying the host:

- **Custom services & data sources**: Add HTTP translation backends, route across providers, or connect new artwork search sites to the Game Library.
- **React to live dialogue**: Subscribe to dialogue and translation events to connect text-to-speech (TTS) or logging tools.
- **Workbench & UI extensions**: Add text import/export or batch check commands, and mount panels into Home, Library, Workbench, or standalone windows with declarative controls, HTML, or React.
- **In-game tools & core overrides**: Build engine-specific in-game tools like the bundled **Ren’Py tools** and **RPGM tools**, or replace underlying core services when needed.

Install plugins from a ZIP in **Plugins → Install plugin**, or open **Plugins → Developer docs** for the standalone offline kit (Python & Web SDKs, live-reload tools, and examples). Independent plugins using only public interfaces under the [plugin exception](LICENSE-PLUGIN-EXCEPTION.md) can be open or closed source, free or commercial.

[Quickstart](docs/plugin-quickstart.md) · [Examples guide](docs/plugin-examples.md) · [SDK guide](docs/plugin-sdk-guide.md) · [API reference](docs/plugin-api-reference.md) · [UI SDK](docs/plugin-ui.md) · [Example code](assets/plugin_examples)

## 📄 Open source and membership

The desktop core is open source under [GNU GPLv3](LICENSE) with the [RenpyLens Plugin Exception](LICENSE-PLUGIN-EXCEPTION.md), and all core features are free. Membership supports development and provides higher built-in rate limits along with four official add-ons (Advanced Story Prefetching, Automatic Character Collection, Embedded Mode, and Font Adaptation; a 3-day Plus trial is available in-app). All membership features are shipped strictly as optional plugins—the open-source core works without them, and you can disable them anytime on the **Plugins** page. [Membership](https://www-map.h53633179.nyat.app:58385/member) · [Component licenses](docs/plugin-licensing.md)

<a id="community"></a>

## 💬 Community and support

[Discord](https://discord.gg/c4putqY5zs) · [Report an issue](https://github.com/liuyuan-wen/RenpyLens/issues) · QQ group `1058127921`

## 🆕 Release notes

### v2.1.3 (Latest)

- Improved real-time translation responsiveness and prefetch priority during fast page turns and live game cleanup.
- Prevented punctuation-only speaker placeholders from entering character profiles and improved speaker label formatting.
- Improved Ren'Py embedded rendering, overlay text outline readability, light-theme contrast, resume redraws, and font loading stability.
- Improved standalone Godot game scanning, local cover isolation in shared folders, Steam cover deduplication, SQLite compatibility, and interface wording.

<details>
<summary>Show changes from v2.1.2 back to v1.1.0</summary>

### v2.1.2

- Added automatic portable profile migration across full-package installs using a local profile index and sibling folder detection.
- Prevented newer portable profiles from rolling back to older `AppData` data and skipped disposable WebView cache during migration.
- Accelerated large profile migration with streaming verification, live progress and source folder display, improved dialog fonts, and a manual old-folder picker on recovery.

### v2.1.1

- Added external AI access through `RenpyLensCLI.exe` with local CLI, stdio MCP server, built-in skills, and separate read and control switches in Settings.
- Expanded the offline plugin development kit with CLI tooling, live verification, updated developer guides, and local development service controls in Settings.
- Added automatic batch splitting and long-text chunking with stricter output validation for bulk and long-entry translation.
- Added startup update check prompts, refined the About update layout, and improved daily quota upgrade prompts and built-in model handling.
- Improved Ren'Py script parsing compatibility, workbench draft synchronization, and translation session stability.

### v2.1.0

- Added Windows in-place updates with full and application patch packages, resumable downloads, signature verification, and rollback on failure.
- Improved streamed dialogue and speaker alignment, foreground request priority, prefetching, first-frame embedded rendering, and font adaptation stability.
- Added custom text for font previews, with missing-glyph, fallback-font, and rendering status feedback.
- Added daily quota reset times, built-in key expiry prompts, and shortcuts to retry, upgrade membership, or configure your own API.
- Added 50-item Game Library pages and fixed removed installations remaining selectable.
- Added recent-update sorting for characters, Workbench game search, and direct speaker jumps from the Workbench.
- Added staged progress and stop-after-current controls for game cleanup.
- Improved engine compatibility, OCR, auto-height overlay display, in-game tool coordination for auto-advance and text hiding, plugin synchronization, and startup diagnostics.
- New profiles translate speaker names by default; existing saved preferences are preserved.

### v2.0.0

- New desktop interface, game library, game details and version management.
- More engine adapters and continuous screen OCR with local and cloud recognition.
- Reworked translation workbench, overlay controls and translation settings.
- Plugin management and standalone SDK with examples; optional Ren’Py and RPGM tools.

### v1.6.0

- **macOS support:** Added game `.app` launching, global shortcuts, overlay window handling, and `.app` packaging with layouts adapted for macOS.
- **Ren'Py translation and prediction:** Improved dialogue and choice extraction, text interpolation, and prediction of Python calls and custom screens.
- **Startup experience:** Improved repeated-launch handling, game process tracking, and multilingual layouts, and added launch and build scripts for Windows and macOS.

### v1.5.0~v1.5.6

- Added six-language interfaces, refreshed built-in routes and latency testing, expanded custom API channels, and introduced Discord support.
- Improved contextual translation with character profiles, branch-aware Ren'Py prediction, adaptive prefetching, and current-dialogue retranslation.
- Added configurable shortcuts, text copying, and scrollable long-text overlays; improved multi-display layout, editing, and pointer interactions.
- Expanded per-game RPG Maker tools with text speed, dialogue opacity, automatic advance, movement, collision, encounters, battle outcomes, dialogue rollback, and save-anywhere controls.
- Improved engine text extraction, Hook cleanup, model-output validation, localized API error guidance, Windows shortcut launching, and portable packaging with Expat dependency collection and UPX validation.

### v1.2.0–v1.3.0

- Added RPG Maker MV/MZ support and improved Ren'Py dialogue, speaker, choice, and continuation extraction.
- Introduced the translation workbench, overlay editing, whole-game batch translation, progress tracking, and manual translation caching.
- Improved prefetching, scan timing, launcher and wrapper executable tracking, and duplicate-launch prevention.
- Added API timeout and batch controls, clearer HTTP 429 feedback, and GitHub Release download and automatic update support.

### v1.1.0–v1.1.4

- Improved translation prompts, model behavior, caching, concurrency, and thinking-output cleanup.
- Expanded Ren'Py Hook and menu compatibility, including visible-choice translation.
- Added speaker names, italics, customizable fonts and colors, and always-on-top overlay behavior.
- Improved OpenAI-compatible endpoints, runtime provider switching, trial API status, and expiration checks.

</details>
