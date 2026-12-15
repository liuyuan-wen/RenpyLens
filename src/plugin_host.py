"""Plugin processes and host-owned text/translation services."""

from __future__ import annotations

import threading
import time
import uuid
import itertools
from dataclasses import asdict
from concurrent.futures import CancelledError

from characters import character_context
from translation_batch import RequestItems
from renpylens_sdk.translation_types import NameUpdate
from core.snapshots import TextSnapshot
from core import logging as journal
from plugin_manager import PluginRegistry, split_provider_id
from renpylens_sdk import PluginCancelled, PluginError, TextEntry, entry_id, to_dict


from request_policy import RequestPolicy, RequestOptions
from translation_batch import BatchTranslator
from renpylens_sdk.translation_types import BatchRequest



class HostServices:
    """One immutable game/language scope per command or translation call."""

    def __init__(self, config, *, game_id="", game_title="", cache=None, current_source="",
                 full_scan=None, ui=None, valid=None, cancel=None, registry=None, media=None, options=None):
        self.config = config
        self.request_options = options or RequestOptions(cancel_event=cancel)
        self.plugin_id = ""
        self.registry = registry or self.request_options.plugin_registry or PluginRegistry()
        self.game_id = game_id
        self.game_title = game_title
        self.target_lang = config.get("target_lang", "")
        self.cache = cache
        self.write_scope = cache.scope_token() if cache is not None else None
        self.media = media
        self._media_roots = None
        self.current_source = current_source
        self.full_scan = full_scan
        self.ui = ui
        self.valid = valid or (lambda: True)
        self.cancel = cancel or threading.Event()
        self.snapshots = {}
        self.entries = {}
        self._entry_store = TextSnapshot()
        self._operation_lock = threading.RLock()
        self.characters = cache.characters.list(game_id) if cache is not None else []

    def check(self):
        if self.cancel.is_set() or not self.valid():
            raise PluginCancelled("Plugin task is no longer active")

    def metadata(self, manifest, translator_id="", characters=None):
        self.plugin_id = manifest.id
        for field in manifest.settings:
            if field.get("type") == "password":
                journal.register_secrets(manifest.values(self.config).get(field["id"], ""), sensitive=True)
        data_dir = self.registry.data_directory(manifest.id)
        data_dir.mkdir(parents=True, exist_ok=True)
        self._media_roots = (manifest.path, data_dir)
        return {
            "settings": manifest.values(self.config), "game_id": self.game_id,
            "game_title": self.game_title, "source_lang": self.config.get("source_lang", ""),
            "target_lang": self.target_lang, "translator_id": translator_id,
            "characters": self.characters if characters is None else characters,
            "interactive": self.ui is not None,
            "capabilities": {"full_scan": self.full_scan is not None, "media_submit": self.media is not None},
            "resource_dir": str(manifest.path), "data_dir": str(data_dir),
            "timeout": max(10, float(self.config.get("api_timeout_seconds", 120))),
            'translation_options':{'priority':self.request_options.priority,'purpose':self.request_options.purpose,
                'quota':{'id':self.request_options.quota.id,'rpm':round(60/self.request_options.quota.interval)} if self.request_options.quota else None},
        }

    def register_entries(self, rows):
        rows = list(rows)
        output = []
        for item, character in zip(rows, character_context(self.characters, rows, reference_texts=(self.game_title,))):
            value = dict(item)
            value.setdefault("character", character)
            source = str(value.get("source", ""))
            if not value.get('id'):value['id'] = entry_id(self.game_id, self.target_lang)
            value = to_dict(TextEntry.from_dict(value))
            output.append(value)
        self._entry_store.extend(output)
        return output

    def _register_stream(self, rows):
        iterator = iter(rows)
        while batch := list(itertools.islice(iterator, 2000)):
            yield from self.register_entries(batch)

    def handle(self, method, params):
        self.check()
        if method == "media.submit":
            if self.media is None or self._media_roots is None or not self.game_id:
                raise PluginError("Media submission is unavailable in this context")
            return self.media.submit(self.game_id, self.plugin_id, params["candidates"],
                                     resource_dir=self._media_roots[0], data_dir=self._media_roots[1], check=self.check)
        if method == "log":
            level = params.get("level", "INFO")
            if level not in {"DEBUG", "INFO", "WARNING", "ERROR"}:
                level = "INFO"
            journal.emit("plugins", "plugin.message", params.get("message", ""), level=level,
                         body=bool(params.get("body")), plugin_id=self.plugin_id, process="plugin")
            return None
        if method.startswith("ui."):
            if self.ui is None:
                raise PluginError("UI services are available only to workbench commands")
            return self.ui(method[3:], params)
        raise PluginError(f"Unknown host capability: {method}")

    def snapshot_open(self, params):
        self.check()
        scope = params['scope']
        if scope == 'full':
            if self.full_scan is None:
                raise PluginError('Full-text scanning is unavailable for this game')
            rows = self.full_scan(self.cancel)
        elif scope == 'cached':
            rows = self.cache.iter_scope(self.game_id, self.target_lang)
        else:
            identities = getattr(self, 'current_ids', ()) or getattr(self,'current_sources',[self.current_source])
            rows = [row for identity in identities if (row := self.cache.get_entry(identity))]
        snapshot = TextSnapshot(self._register_stream(rows))
        snapshot_id = uuid.uuid4().hex
        self.snapshots[snapshot_id] = snapshot
        return {'id':snapshot_id,'count':len(snapshot)}

    def command_call(self, method, params):
        with self._operation_lock:
            if method!='snapshot_close':self.check()
            return getattr(self,method)(params)

    def snapshot_read(self, params):
        self.check()
        return self.snapshots[params['snapshot']].read(params['offset'],params['limit'])

    def snapshot_close(self, params):
        snapshot = self.snapshots.pop(params['snapshot'],None)
        if snapshot is not None:snapshot.close()

    def apply(self, params):
        if self.cache is None:
            from renpylens_sdk.contracts import ServiceError
            raise ServiceError('CONTEXT_REQUIRED', 'Translation writes require a text repository')
        from renpylens_sdk.results import apply_results
        self.check()
        return apply_results(params['results'], mode=params.get('mode','fill_missing'),
            lookup=lambda result:self._entry_store.get(result.get('id')) or self.entries.get(result.get('id')),
            commit=lambda rows,replace:self.cache.commit_machine(rows, scope=self.write_scope,
                replace_machine=replace,valid=self.valid,
                expected_versions={row['id']:row['version'] for row in rows if row.get('version')}))

    def close(self):
        self.cancel.set()
        for snapshot in self.snapshots.values():
            snapshot.close()
        self.snapshots.clear()
        self._entry_store.close()


class PluginTranslator(BatchTranslator):
    """Structured plugin requests within the shared batch workflow."""
    _structured_typography = True

    def __init__(self, engine, config, *, options=None):
        self.config = config
        self.engine = engine
        self._keep_names = config.get('keep_original_names', False)
        from config import AUTO_SOURCE_LANGUAGE, DEFAULT_CONFIG
        self.source_lang = config.get("source_lang", AUTO_SOURCE_LANGUAGE)
        self.target_lang = config.get("target_lang", DEFAULT_CONFIG["target_lang"])
        self.api_timeout_seconds = max(10, float(config.get("api_timeout_seconds", 120)))
        self.policy = RequestPolicy(options)
        self.services = None
        self.last_timing = {}
        self._lock = threading.RLock()
        self._generation = 0


    @journal.plugin_translation
    def _request_items(self, request: BatchRequest, *, on_progress=None):
        texts = [entry.source for entry in request.entries]
        characters = [entry.character for entry in request.entries]
        source_lang, target_lang, game_title = request.source_lang, request.target_lang, request.game_title
        with self._lock:
            generation = self._generation
            started = time.monotonic()
            plugin_id, translator_id = split_provider_id(self.engine)
            registry = self.policy.options.plugin_registry or PluginRegistry()
            manifest = registry.require(self.config, plugin_id)
            if not any(item["id"] == translator_id for item in manifest.translators):
                raise PluginError(f"Plugin translator is unavailable: {self.engine}")
            characters = list(characters) if characters is not None else [{} for _ in texts]
            if len(characters) != len(texts):
                raise PluginError("Character metadata must match the batch length")
            if self.services:
                self.services.close()
            config = dict(self.config)
            config["source_lang"] = source_lang or self.source_lang
            config["target_lang"] = target_lang or self.target_lang
            self.services = HostServices(config, game_id=registry.game_id, game_title=game_title, options=self.policy.options, registry=registry)
            rows = self.services.register_entries([
                {"id":entry.id or uuid.uuid4().hex, "source": str(text), "character": character or {},
                 "typography":entry.typography, "token_values":entry.token_values,
                 "speaker": (character or {}).get("speaker", ""),
                 "character_id": (character or {}).get("character_id", ""),
                 "entry_type": (character or {}).get("entry_type", "dialogue")}
                for entry, text, character in zip(request.entries, texts, characters)
            ])
            unique_rows = rows
            if len({row['id'] for row in rows}) != len(rows):
                raise PluginError('Translation entry IDs must be unique within a request')
            def request_items():
                self.policy.admit(request_kind="plugin")
                if generation != self._generation:
                    raise CancelledError("Plugin translation was stopped")
                try:
                    return registry.invoke(manifest, "translate", {
                        "entries": unique_rows,
                        "context": {**self.services.metadata(manifest, translator_id, characters),
                                    "history": [asdict(entry) for entry in request.history],
                                    "histories": [[asdict(entry) for entry in history] for history in request.histories] if request.histories is not None else [],
                                    "extract_names": request.extract_names,
                                    "collect_name_translations": request.collect_name_translations,
                                    "entity_protocol": request.entity_protocol},
                    }, handler=self.services.handle, timeout=self.api_timeout_seconds, cancel=self.policy.options.cancel_event)
                except PluginCancelled as error:
                    raise CancelledError(str(error)) from error
            results = self.policy.run(request_items)
            expected = {row["id"]: row["source"] for row in unique_rows}
            mapped = {}
            names = {}
            styles = {}
            duplicates = set()
            if not isinstance(results, list):
                raise PluginError("Plugin translations must be a list")
            for result in results:
                if not isinstance(result, dict):
                    continue
                key = result.get("id")
                if not isinstance(key, str) or key not in expected:
                    continue
                if key in mapped:
                    duplicates.add(key)
                if (key in duplicates
                        or not isinstance(result.get("translation"), str)
                    or (result.get("source") and result["source"] != expected[key])):
                    mapped.pop(key, None)
                    continue
                mapped[key] = result["translation"]
                names[key] = result.get('name_updates', []) if isinstance(result.get('name_updates', []), list) else []
                styles[key] = result.get('style_spans', [])
            self.last_timing = {"total_ms": (time.monotonic() - started) * 1000}
            updates = []
            for index, row in enumerate(rows):
                if row['id'] not in mapped:
                    continue
                for value in names.get(row['id'], []):
                    if isinstance(value, dict):
                        updates.append(NameUpdate(index, value.get('kind'), value.get('source'),
                                                  value.get('translation'), value.get('note'), value.get('history_index'),
                                                  value.get('entity_type'), value.get('gender'),
                                                  value.get('note_mode', 'replace'), value.get('aliases', [])))
            return RequestItems({index + 1: mapped[row["id"]] for index, row in enumerate(rows)
                                 if row["id"] in mapped}, updates,
                                {index:styles.get(row['id'],[]) for index,row in enumerate(rows)})

    def close(self):
        # Do not wait for the translation lock: a hung call must be interruptible.
        self._generation += 1
        if self.services:
            self.services.close()
