# RenpyLens Plugin Exception

Additional permission under section 7 of the GNU General Public License,
version 3 only (GPLv3).

## Covered material

This exception applies to the GPLv3-licensed RenpyLens desktop host, the
published plugin interface definitions, the RenpyLens Python SDK, the
`@renpylens/web-sdk` and `@renpylens/ui` packages, and the RenpyLens shared
compatibility code identified below, to the extent that the copyright
holders of that material grant this permission or have authorized its grant.
It grants no rights over third-party material or separately licensed
components. Keep their existing notices and comply with their licenses.

## Permission

The copyright holders granting this exception permit you to link, load,
use or combine the covered material with an Independent Plugin that
interoperates solely through the Published Plugin Interfaces, and to
distribute that combination under GPLv3 for the covered material and under
the license of your choice for the Independent Plugin. This applies
whether they are distributed together or separately. The permission also
applies when the combination includes copies of the covered SDK or UI
libraries, or their compiled or bundled forms.

An Independent Plugin is a separately authored module whose own
implementation is not based on the covered material. Using its interfaces,
or combining it with separately identifiable copies of the covered SDK or
UI libraries, does not by itself make a module ineligible for this
permission. Material copied or adapted from RenpyLens remains under its
applicable license.

GPLv3 continues to apply to the covered material, including any
modifications to it. Keep its license and copyright notices and provide
its Corresponding Source as GPLv3 requires, including for covered libraries
included in plugin bundles. This exception removes an obligation to license
or provide the Independent Plugin's own source under GPLv3 solely because
of the permitted combination. It gives no right to a copy of an official
proprietary plugin or to any hosted service.

If you modify the covered material, you may carry this exception forward
for your version or remove it as provided by GPLv3. Permission to use a
different interface must come from the applicable copyright holders.

## Published Plugin Interfaces

- The extension points exposed to plugin authors in the RenpyLens Plugin
  SDK Guide, Plugin API Reference, Plugin Protocol and Native Plugins
  documentation, including the public manifest, service, event, plugin
  UI and native guest contracts.
- The interfaces exported for plugin use by the published
  `renpylens_sdk`, `@renpylens/web-sdk` and `@renpylens/ui` libraries.
- The shared compatibility imports in the following list. Each is part of
  this exception for the published version that provides it. Its inclusion
  here supplies permission to use it and does not promise long-term API or
  ABI stability.

| Module | Interface |
| --- | --- |
| `fonts.selection` | `font_excludes`, `font_segments` |
| `renpylens_semantics.call_semantics` | `CallPlanError`, `evaluate_call`, `formal_entries`, `plan_call` |
| `renpylens_semantics.evaluation` | `make_evaluation` |
| `renpylens_semantics.file_time` | `render_file_time` |
| `renpylens_semantics.font_coverage` | `contains`, `font_excludes`, `requires_glyph`, `shaping_fragments`, `codepoint`, `codepoints` |
| `renpylens_semantics.function_effects` | `BoundFunction`, `UnknownEffects`, `summarize_call` |
| `renpylens_semantics.presentation` | `method_function` |
| `renpylens_semantics.render_index` | `RenderIndex` |
| `renpylens_semantics.render_pack` | `VERSION`, `STABLE`, `binding_key`, `localize_ui_values`, `mirror_units`, `numeric_key`, `render_numbers`, `render_ui_values`, `shared_ui_key`, `story_binding`, `ui_name_key`, `ui_pack_binding` |
| `renpylens_semantics.runtime_compat` | `string_types`, `text`, `unparse` |
| `renpylens_semantics.story_identity` | `story_key` |
| `renpylens_semantics.text_markup` | `translated_tokens` |
| `renpylens_semantics.text_sources` | `character_properties`, `filtered_text`, `say_segment` |
| `renpylens_semantics.typography` | `widget_reference` |
| `renpylens_semantics.ui_bindings` | `token_text`, `visible_token_count`, `template_metadata`, `choice_index`, `contains_action`, `official_candidate` |

Host internals, private service contracts and commercial server interfaces
are outside the Published Plugin Interfaces.

The SPDX license reference
`LicenseRef-RenpyLens-GPL-3.0-Plugin-Exception` identifies GPLv3 only together
with this additional permission. A copy of GPLv3 is provided in `LICENSE`.
