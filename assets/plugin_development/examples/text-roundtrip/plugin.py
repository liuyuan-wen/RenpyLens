"""ID-based, streaming JSONL interchange. Never writes to SQLite directly."""

import json
import os
from pathlib import Path
import tempfile
import sqlite3
from contextlib import closing

from renpylens_sdk import CommandPlugin, PluginError, TranslationResult, to_dict


class Plugin(CommandPlugin):
    def run(self, command_id, context):
        if command_id == "export":
            return self.export(context)
        if command_id == "import":
            return self.import_translations(context)
        raise PluginError(f"Unknown command: {command_id}")

    def export(self, context):
        path = context.choose_file(save=True, title="Export texts", filter="JSONL (*.jsonl)")
        if not path:
            return
        scope = context.settings["scope"]
        minimum = context.settings["min_length"]
        count = 0
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=Path(path).parent,
                                             prefix=".renpylens-", delete=False) as stream:
                temporary = Path(stream.name)
                header = {"format": "renpylens-translations", "version": 1,
                          "game_id": context.game_id, "target_lang": context.target_lang,
                          "source_lang": context.source_lang, "scope": scope}
                stream.write(json.dumps(header, ensure_ascii=False) + "\n")
                for batch in context.texts.iter_entries(scope):
                    for entry in batch:
                        if len(entry.source) >= minimum:
                            stream.write(json.dumps(to_dict(entry), ensure_ascii=False) + "\n")
                            count += 1
                    context.progress(count, 0, f"Exported {count}")
            context.check_cancelled()
            os.replace(temporary, path)
            context.log(f"Exported {count} texts to {path}")
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    def import_translations(self, context):
        path = context.choose_file(title="Import translations", filter="JSONL (*.jsonl)")
        if not path:
            return
        with tempfile.TemporaryDirectory(prefix="renpylens-import-") as directory, \
                closing(sqlite3.connect(str(Path(directory) / "identity.sqlite"))) as identity, \
                open(path, encoding="utf-8") as stream:
            header = json.loads(stream.readline())
            if (header.get("format") != "renpylens-translations" or header.get("version") != 1
                    or header.get("game_id") != context.game_id or header.get("target_lang") != context.target_lang
                    or header.get("scope") not in {"full", "cached"}):
                raise PluginError("File format, game or target language does not match")
            identity.execute("CREATE TABLE texts (id TEXT PRIMARY KEY, source TEXT, seen INTEGER DEFAULT 0)")
            for batch in context.texts.iter_entries(header["scope"]):
                context.check_cancelled()
                identity.executemany("INSERT OR IGNORE INTO texts(id,source) VALUES (?,?)",
                                     ((entry.id, entry.source) for entry in batch))
            results = []
            totals = {"written": 0, "skipped": 0, "rejected": 0}

            def apply():
                if results:
                    counts = context.translations.apply(results)
                    for key in totals:
                        totals[key] += counts[key]
                    results.clear()
                    context.progress(sum(totals.values()), 0, str(totals))

            for line in stream:
                context.check_cancelled()
                if not line.strip():
                    continue
                row = json.loads(line)
                key = row.get("id")
                match = identity.execute("SELECT source,seen FROM texts WHERE id=?", (key,)).fetchone()
                if (match is None or match[1] or row.get("source") != match[0]
                        or not isinstance(row.get("translation"), str)):
                    totals["rejected"] += 1
                    continue
                identity.execute("UPDATE texts SET seen=1 WHERE id=?", (key,))
                if row["translation"]:
                    results.append(TranslationResult(key, row["translation"], row["source"]))
                else:
                    totals["skipped"] += 1
                if len(results) >= 500:
                    apply()
            apply()
            context.log(f"Import finished: {totals}")
            return totals
