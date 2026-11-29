# Native plugins

Python extension plugins use the same public SDK worker, services, cancellation,
installation and lifecycle as source plugins. Declare the platform and CPython
ABI in `plugin.json`. A matching `.pyd` or `.so` contains the entrypoint module;
the authoring source belongs outside the installed directory. A missing or
incompatible binary leaves that optional service unavailable.

## Building an extension

The development kit includes `tools/build_native_plugins.py` and pinned build
dependencies. With the target CPython interpreter, prepare an isolated compiler
directory and build an authoring folder containing `plugin.json` and the
entrypoint module, such as `my_algorithm.py` (or `.pyx` for Cython syntax):

```text
python -m pip install --target .native-build -r tools/requirements-native-build.txt
python tools/build_native_plugins.py author/my.plugin output/my.plugin --tools .native-build
python -m renpylens_sdk package output/my.plugin output/my.plugin.zip
```

The build writes the extension, manifest and a source/binary hash record.
Cython `include` files are recorded recursively as source inputs; keep them with
the authoring source, outside the installed directory. It
does not build the application. Its verified target is Windows x64 / CPython
3.12; Windows targets other than x64 are rejected. Other platforms need a matching
compiler, interpreter and their own validation. There is no runtime compiler or
source fallback. Keep generated C, authoring source, debug files and credentials
out of the output directory. Test the packaged binary in a clean profile,
including disable, reload, update, uninstall and cancelled requests.

## Built-in channel and membership

Use the public `translation` service to list available channels. Keep other
configured channels available if the built-in channel is unavailable. The host
manages membership access. Use its reported feature availability to enable
controls. Basic translation and third-party plugins do not require official
membership. Plugins do not need user keys or their own membership checks.

## Optional advanced features

- **Basic story prefetch** is included for Ren’Py and RPG Maker MV/MZ, based on
  the GPL v3 RenpyLens v1.6.0 algorithms. Advanced Story Prefetching takes over
  the same session when available. Set the count to 0 to turn both modes off.
- Use `session.text` for visible dialogue and keep predictions out of reading history.
- **Automatic name collection** can be unavailable while saved names and manual
  profiles remain usable. Forward the collection flags and typed updates with translations.
- **Font adaptation** can be unavailable while the selected font remains usable.
  Use the public `fonts` service to look up fonts and previews.
- **Embedded translation** depends on support in the connected game. Use
  `translation.presentation` for the active mode and availability. Keep the
  overlay available when embedded mode is unavailable.

## Base FES button capture

`engines.fes.capture` is provided by the host's ordinary Python engine service.
It requires neither a native plugin nor the optional story provider. Declare the
dependency and use `renpylens_sdk.fes_capture.FesCapture.from_context(context)`.
Supply the parsed FES snapshot, actual button/object indices, observed variables,
a resource revision and a validation callback. Validate the same resource and
current session before and after the call; the SDK also checks returned identities.
Standalone tools can use `FesCapture()` directly. The shared, ordinary analysis
implementation is public SDK source in `renpylens_sdk.fes`.

Results classify current buttons as story, system or unknown and give a stop
reason, without simulated flags, future text or route history. Keep real captions,
including empty image-button captions. Unknown dynamic branches stay unknown.
Current-button classification remains available when story prefetch is disabled.

## Game-side native compatibility

- Ren’Py and RPG Maker MV/MZ game components must match the actual game runtime,
  platform and architecture. Ren’Py’s Python ABI can differ from the host’s ABI.
  An engine name or version alone cannot establish NW.js compatibility.
- The host manages installation, updates and removal alongside the owning feature.
  Use the public SDK for game extensions and leave official native files to the host.
- Restart the game after updating an already loaded component. If a component is
  missing or incompatible, keep basic text capture, translation and the overlay available.
