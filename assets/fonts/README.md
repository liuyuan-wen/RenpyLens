# Translation fonts

`catalog.json` is the versioned runtime catalog: six styles for each of the 22
translation languages. Each resource pins an immutable download, checksum,
size, face, instance axes and license file. The application only downloads fonts
in response to a download action. Resources are shared by content hash and
registered privately in the Qt process; they are not installed in the OS.

`coverage/*.txt` are frozen common-character repertoires. Their hashes and CLDR
snapshot hashes are recorded in `coverage/manifest.json`. They include primary
CLDR exemplars, case variants, Latin letters, digits and common punctuation.
Chinese adds GB2312 / Big5 Han separately, Japanese adds EUC-JP Han, and Korean
includes all 11,172 modern Hangul syllables. This is not a claim of all Unicode
coverage. Font coverage includes nonempty outlines, not just cmap entries.

`previews/` contains fixed native-rendered specimens. Before download the UI uses
these images; after download it uses the same Qt renderer as the overlay.
Thai and Arabic pixel presets are explicitly body-style substitutes. The final
WenKai TC fallback in the traditional Chinese fantasy chain has a calmer style.

License texts live in `licenses/`. Nanum Wild uses NAVER's separate handwriting
terms, Chill Bitmap uses its own permissive terms, and Unifont uses the offered
OFL branch. Variable fonts are instantiated locally at catalog axes under private
derived family names. Source fonts observed in games stay on the user's machine
and are never added to this distributable directory.

Maintainer tools:

- `scripts/generate_font_catalog.py`: import the reviewed research. `--pin`
  explicitly resolves upstream commits and downloads license texts.
- `scripts/verify_font_catalog.py`: check every fixed repertoire and inspect
  actual Qt glyph sources; `--download` is an explicit network run.
- `scripts/benchmark_font_translation.py`: send real built-in requests and keep
  bodies, raw responses, parsed styles and streaming results.
- `scripts/render_font_benchmark.py`: render those unchanged results with the
  actual overlay, including narrow-window and DPI runs.
- `scripts/capture_game_fonts.py`: isolated original-node/screen replay,
  private saves and restoration of any pre-existing Hook files.

Public typography ranges are Unicode code-point half-open intervals. Text and
cache bodies stay plain. Only local styled ranges add paired LLM markers; marker
errors discard styles while preserving valid translated text. See the typography
and fonts section in `docs/plugin-sdk-guide.md` for the service and plugin contract.
