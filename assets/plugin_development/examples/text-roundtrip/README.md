# Text round-trip

Enable this plugin and choose a game in Workbench. Use **Export texts (JSONL)** in Extensions, fill the `translation` fields and run **Import translations (JSONL)** for the same game and target language.

The plugin streams entries by ID and fills missing translations through the public SDK. It preserves manual edits and rejects rows whose ID or source no longer matches.
