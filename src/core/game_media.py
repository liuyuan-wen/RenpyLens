"""Host-owned game artwork, source bindings, originals and background discovery."""
from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
from collections import OrderedDict
from contextlib import closing, contextmanager, nullcontext
from copy import deepcopy
import hashlib
from io import BytesIO
import json
from pathlib import Path
import re
import threading
import time
import uuid

from PIL import Image

from core import logging as journal
from core.game_artwork import IMAGE_SUFFIXES
from core.game_library import _resource_name, _VIDEO_EXTENSIONS, _video_frame, _check_artwork, _MenuArtwork
from core.media_providers import (MediaCancelled, MediaDeferred, MediaHttp, VndbProvider,
                                  SteamProvider, MAX_IMAGE_BYTES, normalized_title, edition_signature, external_id,
                                  title_search_queries)
from renpylens_sdk.contracts import check_cancelled

_TITLE_MATCH_REVISION = 4


class MediaRemoved(MediaCancelled):
    """A candidate was dismissed while discovery or a download was running."""


def media_order(item):
    """Keep arrival order within each artwork category, after deduplication."""
    if item["selected"]:
        return -1
    kinds = set(item["kinds"])
    if any(source != "local" for source in item["sources"]):
        if "cover" in kinds:
            return 0
        if "release_cover" in kinds:
            return 1
    if "screenshot" not in kinds or kinds & {"cover", "release_cover", "local_menu"}:
        return 2
    return 3


def local_steam_id(target):
    roots = dict.fromkeys(Path(target[key]) for key in ("root_dir", "content_dir") if target.get(key))
    for root in roots:
        path = root / "steam_appid.txt"
        if path.is_file() and path.stat().st_size < 100:
            value = path.read_text(encoding="utf-8-sig").strip()
            if value.isdecimal():
                return value
    root = Path(target.get("root_dir", "")).resolve()
    # A manifest is evidence only when its install directory contains this game.
    for parent in root.parents:
        if parent.name.casefold() != "common" or parent.parent.name.casefold() != "steamapps":
            continue
        for manifest in parent.parent.glob("appmanifest_*.acf"):
            if manifest.stat().st_size > 1024 * 1024:
                continue
            text = manifest.read_text(encoding="utf-8-sig", errors="replace")
            app = re.search(r'"appid"\s+"(\d+)"', text)
            folder = re.search(r'"installdir"\s+"([^"\r\n]+)"', text)
            if app and folder and root.is_relative_to((parent / folder[1]).resolve()):
                return app[1]
        break
    return ""


class GameMedia:
    def __init__(self, library, config, publish=lambda *_: None, *, http=None, providers=None):
        self.library, self.cache, self.config, self.publish = library, library.cache, config, publish
        self.artwork = library.artwork
        self.root = self.artwork.root
        self.http = http or MediaHttp()
        self.providers = providers if providers is not None else {"vndb": VndbProvider(self.http), "steam": SteamProvider(self.http)}
        self._lock = threading.RLock()
        self._generation = {}
        self._running = {}
        self._pending = {False: OrderedDict(), True: OrderedDict()}
        self._workers = {False: 0, True: 0}
        self._order = {}
        self._download_locks = {}
        self.on_change = lambda _: None
        self.referenced = lambda _: False
        self._closed = False
        # Keep two batch workers and one slot for the game the user opens.
        # MediaHttp still bounds all online traffic to two concurrent requests.
        self._pool = ThreadPoolExecutor(max_workers=3, thread_name_prefix="game-media")
        self._local_pool = ThreadPoolExecutor(max_workers=3, thread_name_prefix="game-media-local")
        self.library.auto_cover_filter = self._allow_local_cover

    def providers_list(self):
        return [{k:v for k,v in row.items() if k != 'owner'} for row in self.providers.available().values()]

    def _directory(self, game_id):
        return self.root / hashlib.sha256(game_id.encode()).hexdigest()

    def state(self, game_id):
        with self.cache.connection() as conn:
            row = conn.execute("SELECT data FROM game_media_state WHERE game_id=?", (game_id,)).fetchone()
        state = {"bindings": {}, "sources": {}, "selected_id": ""}
        if row and row[0]:
            state.update(json.loads(row[0]))
            state.pop("cover_file", None)
            state.pop("cover_legacy", None)
        return state

    def _save_state(self, game_id, state):
        with self.cache.transaction() as conn:
            self.artwork.save_gallery_state(conn, game_id, state)

    def _media_item(self, item, *, storing=False):
        item = dict(item)
        for field in ('file', 'thumbnail_file'):
            if not item.get(field):
                continue
            path = Path(item[field])
            if storing:
                try:
                    item[field] = path.relative_to(self.root).as_posix()
                except ValueError:
                    pass
            elif not path.is_absolute():
                item[field] = str(self.root / path)
        return item

    def _items(self, game_id):
        with self.cache.connection() as conn:
            return [self._media_item(json.loads(row[0])) for row in conn.execute("SELECT data FROM game_media WHERE game_id=? ORDER BY rowid", (game_id,))]

    def _item(self, game_id, candidate_id):
        with self.cache.connection() as conn:
            row = conn.execute("SELECT data FROM game_media WHERE game_id=? AND id=?", (game_id, candidate_id)).fetchone()
        if not row:
            raise ValueError("Image is not in this game's gallery")
        return self._media_item(json.loads(row[0]))

    def _save_item(self, game_id, item):
        item = self._media_item(item, storing=True)
        with self.artwork.lock:
            with self.cache.transaction() as conn:
                previous = conn.execute("SELECT data FROM game_media WHERE game_id=? AND id=?",
                                        (game_id, item["id"])).fetchone()
                conn.execute("INSERT INTO game_media VALUES(?,?,?) ON CONFLICT(game_id,id) DO UPDATE SET data=excluded.data",
                             (game_id, item["id"], json.dumps(item, ensure_ascii=False)))
            if previous:
                old = json.loads(previous[0])
                self.artwork.prune(old.get(field) for field in ("file", "thumbnail_file") if old.get(field) != item.get(field))

    @staticmethod
    def _identities(item):
        return {f"{field}:{item[field]}" for field in ("id", "url", "digest") if item.get(field)}

    @staticmethod
    def _exclusion_scopes(state):
        excluded = state.get("excluded_images", {})
        # Older galleries stored one flat list shared by every source.
        return {"*": excluded} if isinstance(excluded, list) else excluded

    def _excluded(self, game_id, item):
        scopes = self._exclusion_scopes(self.state(game_id))
        excluded = scopes.get(item.get("source", "local"), scopes.get("*", []))
        return bool(self._identities(item).intersection(excluded))

    def _allow_local_cover(self, game_id, resource):
        scopes = self._exclusion_scopes(self.state(game_id))
        excluded = scopes.get("local", scopes.get("*", []))
        return not excluded or "digest:" + hashlib.sha256(self._bytes(resource)).hexdigest() not in excluded

    def _exists(self, game_id):
        with self.cache.connection() as conn:
            row = conn.execute("SELECT library_hidden FROM games WHERE game_id=?", (game_id,)).fetchone()
        return bool(row and not row[0])

    def _check(self, game_id, generation):
        if self._closed or generation != self._generation.get(game_id, 0) or not self._exists(game_id):
            raise MediaCancelled()

    def _image_check(self, game_id, generation):
        # Archived installations retain artwork referenced by a library work.
        if (not self._closed and generation == self._generation.get(game_id, 0)
                and self.referenced(game_id)):
            return
        self._check(game_id, generation)

    def notify_changed(self, game_id):
        self.publish("game_media", {"game_id": game_id})
        self.on_change(game_id)

    def list(self, game_id):
        state = self.state(game_id)
        items = self._items(game_id)
        selected = state.get("selected_id", "")
        # Content duplicates retain all source and release attribution.
        merged, keys = [], {}
        def combine(other, item):
            other["sources"] = list(dict.fromkeys([*other["sources"], *item["sources"]]))
            other["releases"] = list({release["id"]: release for release in [*other["releases"], *item["releases"]]}.values())
            other["kinds"] = list(dict.fromkeys([*other["kinds"], *item.get("kinds", [item["kind"]])]))
            other["selected"] = other["selected"] or item.get("selected", False) or item["id"] == selected
            other["original_available"] = other["original_available"] or item["original_available"]
            for dimension in ("width", "height"):
                if not other[dimension]:
                    other[dimension] = item[dimension]
        for item in items:
            identities = [item["id"], *filter(None, (item.get("digest"), item.get("url")))]
            linked = list({id(keys[key]): keys[key] for key in identities if key in keys}.values())
            if linked:
                other = linked[0]
                # A newly cached digest can join two groups previously known
                # only by different URLs.
                for duplicate in linked[1:]:
                    combine(other, duplicate)
                    merged.remove(duplicate)
                    for key, value in keys.items():
                        if value is duplicate:
                            keys[key] = other
                combine(other, item)
                for key in identities:
                    keys[key] = other
                continue
            item = deepcopy(item)
            item.setdefault("kinds", [item["kind"]])
            item["selected"] = item["id"] == selected
            item.pop("file", None)
            item.pop("thumbnail_file", None)
            for key in identities:
                keys[key] = item
            merged.append(item)
        with self._lock:
            running = game_id in self._running
        return {"items": sorted(merged, key=media_order), "bindings": list(state["bindings"].values()),
                "sources": [{"provider": provider, **value} for provider, value in state["sources"].items()],
                "running": running, "selected_id": selected,
                "manual": self._manual(game_id)}

    def _manual(self, game_id):
        with self.cache.connection() as conn:
            row = conn.execute("SELECT cover_custom FROM games WHERE game_id=?", (game_id,)).fetchone()
        return bool(row and row[0])

    @staticmethod
    def _bytes(resource):
        if Path(_resource_name(resource)).suffix.lower() in _VIDEO_EXTENSIONS:
            with _video_frame(resource) as image:
                output = BytesIO()
                image.save(output, "PNG")
                return output.getvalue()
        with resource.open("rb") as handle:
            data = handle.read(MAX_IMAGE_BYTES + 1)
        if len(data) > MAX_IMAGE_BYTES:
            raise ValueError("Image file is too large")
        return data

    def _store(self, game_id, data, check):
        if len(data) > MAX_IMAGE_BYTES:
            raise ValueError("Image file is too large")
        with Image.open(BytesIO(data), formats=list(IMAGE_SUFFIXES)) as image:
            if image.width * image.height > 40_000_000:
                raise ValueError("Image dimensions are too large")
            width, height = image.size
            image.load()
            suffix = IMAGE_SUFFIXES[image.format]
        with self.library.cover_lock(game_id), self.artwork.lock:
            path = self.artwork.put(data, suffix, check)
        return {"file": str(path), "digest": path.stem, "width": width, "height": height}

    @contextmanager
    def _stored(self, game_id, data, check):
        with self.library.cover_lock(game_id), self.artwork.lock:
            item = self._store(game_id, data, check) if data is not None else {}
            try:
                yield item
            except BaseException:
                self.artwork.prune((item.get("file"),))
                raise

    def _register(self, game_id, source, external, raw, check):
        key = raw.get("key") or raw.get("url") or raw.get("digest")
        identifier = hashlib.sha256(f"{source}\0{external}\0{key}".encode()).hexdigest()
        item = {"id": identifier, "source": source, "sources": [source], "external_id": external,
                "kind": raw.get("kind", "cover"), "label": raw.get("label", ""), "url": raw.get("url", ""),
                "thumbnail_url": raw.get("thumbnail_url", ""), "width": raw.get("width", 0), "height": raw.get("height", 0),
                "releases": raw.get("releases", []), "original_available": raw.get("original_available", True),
                **{key: raw[key] for key in ("file", "digest") if key in raw}}
        with self.library.cover_lock(game_id):
            check()
            if self._excluded(game_id, item):
                self._prune_files([item])
                return None
            with self.cache.connection() as conn:
                existing = conn.execute('SELECT data FROM game_media WHERE game_id=? AND id=?', (game_id, identifier)).fetchone()
            existing = self._media_item(json.loads(existing[0])) if existing else None
            if existing:
                item["kinds"] = list(dict.fromkeys([*existing.get("kinds", [existing["kind"]]), item["kind"]]))
                if "cover" in item["kinds"]:
                    item["kind"] = "cover"
                for key in ("file", "digest", "thumbnail_file"):
                    if key in existing and item["url"] == existing["url"]:
                        item.setdefault(key, existing[key])
                item["releases"] = list({release["id"]: release for release in [*existing["releases"], *item["releases"]]}.values())
            self._save_item(game_id, item)
        return item

    def import_current(self, game_id, *, manual=None, check=None):
        generation = self._generation.get(game_id, 0)
        check = check or (lambda: self._check(game_id, generation))
        with self.library.cover_lock(game_id):
            check()
            path, legacy = self.library._cover(game_id)
            if not path.is_file():
                return None
            with self._stored(game_id, self._bytes(path), check) as stored:
                if manual:
                    state = self.state(game_id)
                    if state.get("excluded_images"):
                        current_id = hashlib.sha256(f"local\0\0current:{stored['digest']}".encode()).hexdigest()
                        scopes = self._exclusion_scopes(state)
                        scopes["local"] = sorted(set(scopes.get("local", scopes.get("*", [])))
                                                 - self._identities({**stored, "id": current_id}))
                        state["excluded_images"] = scopes
                        self._save_state(game_id, state)
                item = self._register(game_id, "local", "", {"key": "current:" + stored["digest"],
                                      "kind": "cover", "label": "", "original_available": not legacy, **stored}, check)
            if not item:
                return None
            state = self.state(game_id)
            state["selected_id"] = item["id"]
            self._save_state(game_id, state)
            if manual is not None:
                with self.cache.transaction() as conn:
                    conn.execute("UPDATE games SET cover_custom=? WHERE game_id=?", (int(manual), game_id))
            return item

    def _local(self, game_id, check, force=False):
        with self.library.cover_lock(game_id):
            check()
            state = self.state(game_id)
            if state.get("local_loaded") and not force:
                return
            if not state.get("selected_id") and self.library.cover_path(game_id).is_file():
                self.import_current(game_id, check=check)
        target = self.cache.get_game_target(game_id)
        found, kept = 0, set()
        for resource in self.library.iter_local_artwork(target):
            check()
            try:
                data = self._bytes(resource)
                with Image.open(BytesIO(data), formats=list(IMAGE_SUFFIXES)) as image:
                    if image.width * image.height > 40_000_000:
                        continue
                    image.draft("RGB", (1280, 720))
                    image.thumbnail((1280, 720), Image.Resampling.LANCZOS)
                    _check_artwork(image, title=isinstance(resource, _MenuArtwork) and resource.title)
                if self._excluded(game_id, {"digest": hashlib.sha256(data).hexdigest()}):
                    continue
                with self._stored(game_id, data, check) as stored:
                    item = self._register(game_id, "local", "", {"key": str(resource), "kind": "local_menu",
                                          "label": Path(_resource_name(resource)).name, **stored}, check)
                if not item:
                    continue
                kept.add(item["id"])
                self.select(game_id, item["id"], manual=False, check=check)
                found += 1
                if found == 6:
                    break
            except (MediaRemoved, OSError, ValueError, Image.DecompressionBombError):
                continue
        with self.library.cover_lock(game_id):
            check()
            state = self.state(game_id)
            if not state["selected_id"] and self.library.cover_path(game_id).is_file():
                self.import_current(game_id, check=check)
                state = self.state(game_id)
            stale = [item for item in self._items(game_id) if item["source"] == "local" and item["kind"] == "local_menu"
                     and item["id"] not in kept | {state["selected_id"]}]
            self._remove_items(game_id, stale)
            state["local_loaded"] = True
            self._save_state(game_id, state)
            if not self.library.cover_path(game_id).is_file():
                self.library._no_cover.add(game_id)
        self.notify_changed(game_id)

    def _scan_local(self, game_id, check, force, priority):
        with nullcontext() if priority else self.artwork.background(check):
            return self._local(game_id, check, force)

    def refresh(self, game_id, *, provider="", force=True, automatic=False, priority=True):
        if provider and provider not in self.providers:
            raise ValueError("Unknown image provider")
        if automatic and not force and self.artwork.defer_discovery(self.library.cover_path(game_id)):
            return {"running": False}
        with self._lock:
            if not self._exists(game_id):
                if automatic and not priority:
                    return {"running": False}
                raise ValueError("Game is not in the library")
            if self._closed:
                raise MediaCancelled()
            if game_id not in self._running:
                generation = self._generation.get(game_id, 0)
                self._running[game_id] = generation
                self._pending[priority][game_id] = (generation, provider, force, automatic)
            elif priority and game_id in self._pending[False]:
                self._pending[True][game_id] = self._pending[False].pop(game_id)
            if priority and game_id in self._pending[True]:
                # The latest opened game leads other waiting foreground jobs.
                self._pending[True].move_to_end(game_id, last=False)
            limit = 1 if priority else 2
            for _ in range(min(len(self._pending[priority]), limit - self._workers[priority])):
                self._workers[priority] += 1
                self._pool.submit(self._drain, priority)
        return {"running": True}

    def reorder(self, game_ids):
        """Follow the view's actual collation, filters and sort selection."""
        with self._lock:
            self._order = {game_id: index for index, game_id in enumerate(game_ids)}

    def _drain(self, priority):
        while True:
            with self._lock:
                if self._closed or not self._pending[priority]:
                    self._workers[priority] -= 1
                    return
                pending = self._pending[priority]
                if not priority and self._order:
                    game_id = min(pending, key=lambda game: self._order.get(game, len(self._order)))
                    arguments = pending.pop(game_id)
                else:
                    game_id, arguments = pending.popitem(last=False)
            self._refresh(game_id, *arguments, priority=priority)

    def _refresh(self, game_id, generation, only, force, automatic, *, priority=True):
        check = lambda: self._check(game_id, generation)
        started = time.monotonic()
        local = None
        try:
            if not automatic:
                with self.library.cover_lock(game_id):
                    check()
                    state = self.state(game_id)
                    if "excluded_images" in state:
                        if only:
                            # Searching online may recover that source's images;
                            # local discoveries still respect previous deletions.
                            scopes = self._exclusion_scopes(state)
                            scopes[only] = []
                            state["excluded_images"] = scopes
                        else:
                            state.pop("excluded_images")
                        self._save_state(game_id, state)
                        force = True
            if not only:
                local = self._local_pool.submit(self._scan_local, game_id, check, force, priority)
            if automatic and not self.config.get("library_online_media", True):
                return
            # Steam evidence can resolve VNDB via an exact external link.
            target = self.cache.get_game_target(game_id)
            steam_id = local_steam_id(target) if not only else ""
            for name in ([only] if only else list(self.providers)):
                check()
                state = self.state(game_id)
                previous = state["sources"].get(name, {})
                if previous.get("retry_at", 0) > time.time():
                    journal.emit("library", "media.cache_hit", game_id=game_id, provider=name)
                    continue
                try:
                    unmatched = previous.get("status") in {"not_found", "needs_match"}
                    current_match = state.get("title_match_versions", {}).get(name) == _TITLE_MATCH_REVISION
                    if (not force and previous.get("expires_at", 0) > time.time()
                            and (not unmatched or current_match)):
                        journal.emit("library", "media.cache_hit", game_id=game_id, provider=name)
                        if previous.get("status") == "ready":
                            self._cache_source(game_id, name, check)
                            self._auto_select(game_id, check)
                        continue
                    binding = state["bindings"].get(name)
                    if not binding:
                        matches = []
                        if name == "steam" and steam_id:
                            matches = self.providers[name].search(steam_id, check)
                        elif name == "vndb" and steam_id:
                            matches = self.providers[name].from_steam(steam_id, check)
                        if len(matches) != 1:
                            matches = self._exact_matches(game_id, name, check)
                        if len(matches) != 1:
                            self._source_state(game_id, name, {"status": "needs_match" if matches else "not_found",
                                               "expires_at": time.time() + 86400, "error": ""}, check)
                            continue
                        binding = {**matches[0], "confirmed": False}
                    match, items, linked_steam = self.providers[name].fetch(binding["external_id"], check)
                    with self.library.cover_lock(game_id):
                        check()
                        state = self.state(game_id)
                        state["bindings"][name] = {**match, "confirmed": binding.get("confirmed", False)}
                        self._save_state(game_id, state)
                    for item in items:
                        self._register(game_id, name, binding["external_id"], item, check)
                    if name == "vndb" and len(linked_steam) == 1 and not steam_id:
                        steam_id = linked_steam[0]
                    self._source_state(game_id, name, {"status": "ready", "expires_at": time.time() + 7 * 86400, "error": ""}, check)
                    self.notify_changed(game_id)
                    self._cache_source(game_id, name, check)
                    self._auto_select(game_id, check)
                    journal.emit("library", "media.matched", game_id=game_id, provider=name,
                                 external_id=binding["external_id"], candidates=len(items))
                except MediaDeferred as error:
                    self._source_state(game_id, name, {"status": "error", "error": str(error), "retry_at": error.retry_at}, check)
                except MediaCancelled:
                    raise
                except Exception as error:
                    self._source_state(game_id, name, {"status": "error", "error": str(error), "expires_at": time.time() + 3600}, check)
                    journal.emit("library", "media.failed", level="WARNING", game_id=game_id,
                                 provider=name, error_code=type(error).__name__)
                self.notify_changed(game_id)
        except MediaCancelled:
            pass
        except Exception as error:
            journal.exception("library", "media.failed", error, game_id=game_id)
        finally:
            try:
                if local is not None:
                    local.result()
                check()
                self._auto_select(game_id, check)
            except MediaCancelled:
                pass
            except Exception as error:
                journal.exception("library", "media.failed", error, game_id=game_id)
            with self._lock:
                if self._running.get(game_id) == generation:
                    self._running.pop(game_id, None)
            if not self._closed:
                self.notify_changed(game_id)
            journal.emit("library", "media.finished", game_id=game_id,
                         duration_ms=round((time.monotonic() - started) * 1000))

    def _cache_source(self, game_id, provider, check):
        """Download originals during discovery, including previously lazy candidates."""
        error = None
        for item in self._items(game_id):
            if item["source"] != provider:
                continue
            check()
            try:
                self._cached(game_id, item, check)
                if item["kind"] in {"cover", "release_cover"}:
                    self._auto_select(game_id, check)
            except MediaRemoved:
                continue
            except (MediaCancelled, MediaDeferred):
                raise
            except Exception as failure:
                error = failure
                journal.emit("library", "media.download_failed", level="WARNING", game_id=game_id,
                             provider=provider, error_code=type(failure).__name__)
        if error:
            self._source_state(game_id, provider, {"status": "error", "error": str(error),
                                                 "expires_at": time.time() + 3600}, check)
        self.notify_changed(game_id)

    def _source_state(self, game_id, name, value, check):
        with self.library.cover_lock(game_id):
            check()
            state = self.state(game_id)
            state["sources"][name] = value
            if value["status"] in {"not_found", "needs_match"}:
                state.setdefault("title_match_versions", {})[name] = _TITLE_MATCH_REVISION
            self._save_state(game_id, state)

    def _exact_matches(self, game_id, provider, check):
        game = self.library.list(game_ids=[game_id], include_version=False)[0]
        # Display-name overrides must not hide the original detected title.
        with self.cache.connection() as conn:
            row = conn.execute("SELECT target FROM games WHERE game_id=?", (game_id,)).fetchone()
        target = json.loads(row[0]) if row and row[0] else {}
        bindings = list(self.state(game_id)["bindings"].values())
        directory_title = Path(target["root_dir"]).name if target.get("root_dir") else ""
        local_title = target.get("title", "")
        # When detection fell back to an executable name such as GAME, the
        # installation directory is usually the more useful search term.
        if local_title.casefold() == Path(target.get("exe_path", "")).stem.casefold():
            local_title = directory_title or local_title
        titles = list(dict.fromkeys([game["title"], local_title,
                                    *(alias for binding in bindings for alias in [binding["title"], *binding.get("aliases", [])])]))
        known_titles = [(normalized_title(title).replace(" ", ""), edition_signature(title))
                        for title in titles if title]
        local_edition = edition_signature(local_title)
        developers = {normalized_title(name) for binding in bindings for name in binding.get("developers", [])}
        matches = {}
        for title in filter(None, titles):
            for match in self._search(provider, title, check):
                match_titles = {normalized_title(value).replace(" ", "")
                                for value in [match["title"], *match["aliases"]] if value}
                edition = edition_signature(match["title"])
                # A short search can return a series; the full installation
                # title can still identify one of those results exactly.
                if (any(key in match_titles and signature == edition for key, signature in known_titles)
                        and (not local_edition or local_edition == edition)
                        and (match.get("app_type") != "demo" or edition.intersection({"demo", "trial", "体験版", "试玩版"}))
                        and (not developers or not match.get("developers") or developers.intersection(normalized_title(name) for name in match["developers"]))):
                    matches[match["external_id"]] = match
        return list(matches.values())

    def _search(self, provider, query, check):
        queries = ([query] if provider in {"vndb", "steam"} and external_id(provider, query)
                   else title_search_queries(query))
        for term in queries:
            check()
            matches = self.providers[provider].search(term, check)
            if matches:
                return matches
        return []

    def search(self, game_id, provider, query):
        if not self._exists(game_id) or provider not in self.providers:
            raise ValueError("Unknown game or image provider")
        generation = self._generation.get(game_id, 0)
        return {"matches": self._search(provider, query, lambda: self._check(game_id, generation))}

    def bind(self, game_id, provider, identifier):
        if provider not in self.providers or not identifier.strip():
            raise ValueError("Invalid game identifier")
        identifier = external_id(provider, identifier) if provider in {"vndb","steam"} else identifier.strip()
        # Validate before replacing a working binding; no network inside a lock.
        generation = self._generation.get(game_id, 0)
        matches = self.providers[provider].search(identifier, lambda: self._check(game_id, generation))
        if len(matches) != 1 or matches[0]["external_id"] != identifier:
            raise ValueError("Game entry unavailable")
        with self.library.cover_lock(game_id):
            self._check(game_id, generation)
            with self._lock:
                self._generation[game_id] = generation + 1
                self._running.pop(game_id, None)
                for pending in self._pending.values():
                    pending.pop(game_id, None)
            state = self.state(game_id)
            old = state["bindings"].get(provider, {}).get("external_id")
            state["bindings"][provider] = {**matches[0], "confirmed": True}
            state["sources"].pop(provider, None)
            stale_sources = {provider}
            if old != identifier:
                for other, binding in list(state["bindings"].items()):
                    if other != provider and not binding.get("confirmed"):
                        state["bindings"].pop(other)
                        state["sources"].pop(other, None)
                        stale_sources.add(other)
            self._save_state(game_id, state)
            # Keep an explicitly selected old image; remove other stale candidates.
            if old != identifier:
                stale = [item for item in self._items(game_id) if item["source"] in stale_sources
                         and item["id"] != state["selected_id"]]
                self._remove_items(game_id, stale)
        self.refresh(game_id, provider=provider)
        self.notify_changed(game_id)
        return {"bound": True}

    def _cached(self, game_id, item, check):
        parent_check = check
        identifier = item["id"]
        def check():
            parent_check()
            with self.cache.connection() as conn:
                exists = conn.execute("SELECT 1 FROM game_media WHERE game_id=? AND id=?", (game_id, identifier)).fetchone()
            if not exists:
                raise MediaRemoved("Image was removed from the gallery")
        key = item.get("url") or item["id"]
        with self._lock:
            lock = self._download_locks.setdefault(("url", key), threading.Lock())
        with lock:
            check()
            item = self._item(game_id, item["id"])
            if item.get("file") and Path(item["file"]).is_file():
                return item
            # A duplicate URL already downloaded for another candidate is reusable.
            duplicate = self._downloaded(item["url"])
            data = duplicate if duplicate else self.http.request("GET", item["url"], image=True, check=check)
            with self.library.cover_lock(game_id):
                check()
                if self._excluded(game_id, {**item, "digest": hashlib.sha256(data).hexdigest()}):
                    self._remove_items(game_id, [item])
                    raise MediaRemoved("Image was removed from the gallery")
                with self._stored(game_id, data, check) as stored:
                    item.update(stored)
                    self._save_item(game_id, item)
            return item

    def _downloaded(self, url):
        if not url:
            return None
        with self.cache.connection() as conn:
            rows = conn.execute("SELECT game_id,data FROM game_media WHERE json_extract(data,'$.url')=? OR json_extract(data,'$.thumbnail_url')=?", (url, url)).fetchall()
        for source_game, raw in rows:
            item = self._media_item(json.loads(raw))
            with self.library.cover_lock(source_game):
                for address, field in (("url", "file"), ("thumbnail_url", "thumbnail_file")):
                    if item.get(address) == url and item.get(field) and Path(item[field]).is_file():
                        return self._bytes(Path(item[field]))
        return None

    def image(self, game_id, candidate_id="", *, thumbnail=False):
        generation = self._generation.get(game_id, 0)
        check = lambda: self._image_check(game_id, generation)
        check()
        if not candidate_id:
            candidate_id = self.state(game_id).get("selected_id", "")
            if not candidate_id:
                self.library.ensure_cover(game_id)
                item = self.import_current(game_id, check=check)
                if not item:
                    return {"path": "", "width": 0, "height": 0, "original_available": False}
                candidate_id = item["id"]
        item = self._item(game_id, candidate_id)
        parent_check = check
        def check():
            check_cancelled()
            parent_check()
            with self.cache.connection() as conn:
                exists = conn.execute("SELECT 1 FROM game_media WHERE game_id=? AND id=?", (game_id, candidate_id)).fetchone()
            if not exists:
                raise MediaRemoved("Image was removed from the gallery")
        if not thumbnail:
            item = self._cached(game_id, item, check)
            path = Path(item["file"])
        else:
            while True:
                with self.artwork.background(check), self.library.cover_lock(game_id):
                    check()
                    item = self._item(game_id, candidate_id)
                    remote_thumb = item.get("thumbnail_url") if not item.get("file") else ""
                    source = item.get("thumbnail_file" if remote_thumb else "file")
                    if source and Path(source).is_file():
                        path, _ = self.artwork.thumbnail(Path(source))
                        break
                # Fetch outside both locks, then resolve the current file again.
                if remote_thumb:
                    self._cache_thumbnail(game_id, candidate_id, remote_thumb, check)
                else:
                    self._cached(game_id, item, check)
        check()
        return {"path": str(path), "width": item["width"], "height": item["height"],
                "original_available": item["original_available"]}

    def _cache_thumbnail(self, game_id, candidate_id, url, check):
        with self._lock:
            lock = self._download_locks.setdefault(("url", url), threading.Lock())
        with lock:
            check()
            item = self._item(game_id, candidate_id)
            if (item.get("file") or item.get("thumbnail_url") != url
                    or (item.get("thumbnail_file") and Path(item["thumbnail_file"]).is_file())):
                return
            data = self._downloaded(url) or self.http.request("GET", url, image=True, check=check)
            with self.library.cover_lock(game_id):
                check()
                item = self._item(game_id, candidate_id)
                if not item.get("file") and item.get("thumbnail_url") == url:
                    with self._stored(game_id, data, check) as stored:
                        item["thumbnail_file"] = stored["file"]
                        self._save_item(game_id, item)

    def select(self, game_id, candidate_id, *, manual=True, check=None, replace=False):
        generation = self._generation.get(game_id, 0)
        check = check or (lambda: self._image_check(game_id, generation) if manual else self._check(game_id, generation))
        self._cached(game_id, self._item(game_id, candidate_id), check)
        with self.library.cover_lock(game_id):
            check()
            item = self._item(game_id, candidate_id)
            state = self.state(game_id)
            path = Path(item["file"])
            if not manual:
                if self._manual(game_id):
                    return {"found": True}
                current = self.library.cover_path(game_id)
                if current.is_file():
                    same_id = state["selected_id"] == candidate_id
                    if (same_id and current == path) or (not same_id and not replace):
                        return {"found": True}
            state["selected_id"] = candidate_id
            data = None if self.artwork.is_original(path) else self._bytes(path)
            with self._stored(game_id, data, check) as stored:
                if stored:
                    item.update(stored)
                    self._save_item(game_id, item)
                    path = Path(stored["file"])
                with self.cache.transaction() as conn:
                    previous = self.artwork.bind_cover(conn, game_id, path)
                    self.artwork.save_gallery_state(conn, game_id, state)
                    conn.execute("UPDATE games SET cover_custom=?,cover_version=? WHERE game_id=?",
                                 (int(manual), uuid.uuid4().hex, game_id))
                if previous != path:
                    self.artwork.prune((previous,))
                self.library._clear_legacy_cover(game_id)
                self.library._checked_covers.add(game_id)
                self.library._no_cover.discard(game_id)
        self.notify_changed(game_id)
        return {"found": True}

    def _auto_select(self, game_id, check, *, replace_local=False):
        state = self.state(game_id)
        if self._manual(game_id):
            return
        items = self._items(game_id)
        online = [item for item in items if item["source"] in self.providers
                  and item["kind"] in {"cover", "release_cover"}
                  and item["external_id"] == state["bindings"].get(item["source"], {}).get("external_id")
                  and item.get("file") and Path(item["file"]).is_file()]
        online.sort(key=lambda item: item["kind"] != "cover")
        candidates = online
        current = next((item for item in items if item['id'] == state['selected_id']), None)
        if not candidates and (replace_local or (current and current['source'] == 'local')
                               or not self.library.cover_path(game_id).is_file()):
            candidates = sorted((item for item in items if item["source"] == "local"),
                                key=lambda item: item["kind"] != "local_menu")
        for item in candidates:
            try:
                self.select(game_id, item["id"], manual=False, check=check, replace=True)
                return
            except MediaRemoved:
                continue
            except MediaCancelled:
                raise
            except Exception as error:
                journal.emit("library", "media.download_failed", level="WARNING", game_id=game_id,
                             provider=item["source"], error_code=type(error).__name__)

    def restore(self, game_id):
        generation = self._generation.get(game_id, 0)
        check = lambda: self._check(game_id, generation)
        with self.library.cover_lock(game_id):
            check()
            with self.cache.transaction() as conn:
                conn.execute("UPDATE games SET cover_custom=0 WHERE game_id=?", (game_id,))
        self._auto_select(game_id, check, replace_local=True)
        self.refresh(game_id, force=False, automatic=True)
        self.notify_changed(game_id)
        return {"found": self.library.cover_path(game_id).is_file()}

    def remove(self, game_id, candidate_id, *, related_game_ids=()):
        """Keep removed artwork out of automatic discovery until an explicit refresh."""
        item = self._item(game_id, candidate_id)
        identities = self._identities(item)
        games = list(dict.fromkeys([game_id, *related_game_ids]))
        # Expand the same identity graph as the gallery's merged tiles.
        records = {owner: self._items(owner) for owner in games}
        while True:
            expanded = identities | set().union(*(self._identities(row) for rows in records.values()
                                                 for row in rows if identities & self._identities(row)))
            if expanded == identities:
                break
            identities = expanded
        cleared = []
        for owner in games:
            with self.library.cover_lock(owner):
                generation = self._generation.get(owner, 0)
                self._image_check(owner, generation)
                rows = [row for row in self._items(owner) if identities & self._identities(row)]
                state = self.state(owner)
                scopes = self._exclusion_scopes(state)
                for source in {"*", *scopes}:
                    scopes[source] = sorted(set(scopes.get(source, [])) | identities)
                state["excluded_images"] = scopes
                if state["selected_id"] in {row["id"] for row in rows}:
                    state["selected_id"] = ""
                    cleared.append(owner)
                    self.library.forget_cover(owner)
                    self.library._no_cover.add(owner)
                    with self.cache.transaction() as conn:
                        conn.execute("UPDATE games SET cover_custom=0,cover_version=? WHERE game_id=?", (uuid.uuid4().hex, owner))
                self._remove_items(owner, rows)
                self._save_state(owner, state)
        for owner in cleared:
            generation = self._generation.get(owner, 0)
            self._auto_select(owner, lambda: self._image_check(owner, generation))
        return {"removed": True, "cleared_covers": cleared}

    def _prune_files(self, removed):
        self.artwork.prune(row.get(field) for row in removed for field in ("file", "thumbnail_file"))

    def _remove_items(self, game_id, items):
        if not items:
            return
        with self.artwork.lock:
            with self.cache.transaction() as conn:
                conn.executemany("DELETE FROM game_media WHERE game_id=? AND id=?", [(game_id, item["id"]) for item in items])
            self._prune_files(items)

    def submit(self, game_id, plugin_id, candidates, *, resource_dir, data_dir, check):
        if not isinstance(candidates, list) or not 0 <= len(candidates) <= 100:
            raise ValueError("Submit at most 100 images")
        generation = self._generation.get(game_id, 0)
        def valid():
            check()
            self._check(game_id, generation)
        items = []
        for raw in candidates:
            valid()
            if not isinstance(raw, dict) or any(not isinstance(value, str) for value in raw.values()):
                raise ValueError("Image candidate fields must be strings")
            if set(raw) - {"id", "url", "path", "location", "kind", "label"}:
                raise ValueError("Unknown image candidate field")
            if raw.get("location", "resources") not in {"resources", "data"}:
                raise ValueError("Unknown plugin image location")
            kind = raw.get("kind", "cover")
            if kind not in {"cover", "release_cover", "screenshot", "local_menu"}:
                raise ValueError("Unknown image type")
            url, path = raw.get("url", ""), raw.get("path", "")
            if bool(url) == bool(path):
                raise ValueError("Provide one HTTPS URL or relative plugin image path")
            data = None
            if url:
                from urllib.parse import urlparse
                if urlparse(url).scheme != "https" or not urlparse(url).hostname:
                    raise ValueError("Image URL must use HTTPS")
            else:
                relative = Path(path)
                if relative.is_absolute():
                    raise ValueError("Plugin image path must be relative")
                root = Path(data_dir if raw.get("location", "resources") == "data" else resource_dir).resolve()
                candidate = (root / relative).resolve()
                if not candidate.is_relative_to(root):
                    raise ValueError("Image is outside the plugin directory")
                data = self._bytes(candidate)
            with self._stored(game_id, data, valid) as stored:
                item = self._register(game_id, "plugin:" + plugin_id, "", {"key": raw.get("id") or url or path,
                                      "url": url, "kind": kind, "label": str(raw.get("label", "")), **stored}, valid)
            if item:
                items.append(item["id"])
        self.notify_changed(game_id)
        return {"ids": items, "submitted": len(items)}

    def forget(self, game_id):
        with self.library.cover_lock(game_id):
            with self._lock:
                self._generation[game_id] = self._generation.get(game_id, 0) + 1
                self._running.pop(game_id, None)
                for pending in self._pending.values():
                    pending.pop(game_id, None)
            if self.referenced(game_id):
                return
            with self.artwork.lock:
                items = self._items(game_id)
                with self.cache.transaction() as conn:
                    conn.execute("DELETE FROM game_media WHERE game_id=?", (game_id,))
                    conn.execute("DELETE FROM game_media_state WHERE game_id=? AND json_extract(nullif(data,''),'$.cover_file') IS NULL",
                                 (game_id,))
                    conn.execute("UPDATE game_media_state SET data=json_patch('{}',json_object('cover_file',json_extract(data,'$.cover_file'), "
                                 "'cover_legacy',json_extract(data,'$.cover_legacy'))) WHERE game_id=?",
                                 (game_id,))
                self._prune_files(items)

    def close(self):
        with self._lock:
            self._closed = True
            for pending in self._pending.values():
                pending.clear()
            self._running.clear()
        self.http.close()
        self._pool.shutdown(wait=True, cancel_futures=True)
        self._local_pool.shutdown(wait=True, cancel_futures=True)
