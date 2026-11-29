"""Profile-wide artwork files. Selections and gallery entries own references."""
import hashlib
from io import BytesIO
import json
from pathlib import Path
import re
import tempfile
import threading
from weakref import WeakValueDictionary

from PIL import Image, ImageOps

from core import logging as journal


IMAGE_SUFFIXES = {"JPEG": ".jpg", "PNG": ".png", "WEBP": ".webp", "BMP": ".bmp", "GIF": ".gif"}
_HASH = re.compile(r"[0-9a-f]{64}")
_COVER_WIDTHS = (112, 140, 168, 224, 320, 480, 640, 720, 960, 1280)
_COVER_ASPECTS = (4 / 3, 16 / 9, 11 / 5)
_locks = WeakValueDictionary()
_guard = threading.Lock()


class GameArtwork:
    def __init__(self, cache):
        self.cache = cache
        self.root = Path(cache.database_path).resolve().parent / "game_media"
        self.originals = self.root / "originals"
        self.thumbnails = self.root / "thumbnails"
        with _guard:
            self.lock = _locks.setdefault(self.root, threading.RLock())

    def path(self, value):
        return self.root / Path(value)

    @staticmethod
    def _write(path, data, check):
        if path.resolve() != path:
            raise ValueError("Artwork file is outside the managed store")
        path.parent.mkdir(parents=True, exist_ok=True)
        staging = None
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent, suffix=".tmp", delete=False) as output:
                staging = Path(output.name)
                output.write(data)
            check()
            staging.replace(path)
        finally:
            if staging:
                staging.unlink(missing_ok=True)

    def is_original(self, path):
        return (path.parent == self.originals and bool(_HASH.fullmatch(path.stem))
                and path.suffix in IMAGE_SUFFIXES.values() and path.resolve() == path)

    def put(self, data, suffix, check=lambda: None, *, verify=False):
        """The caller holds the artwork lock until its reference is published."""
        path = self.originals / (hashlib.sha256(data).hexdigest() + suffix)
        check()
        if path.resolve() != path:
            raise ValueError("Artwork file is outside the managed store")
        if not path.is_file():
            self._write(path, data, check)
        if verify and path.read_bytes() != data:
            raise OSError("Artwork migration could not verify the original")
        return path

    def cover(self, game_id, connection=None):
        if connection is None:
            with self.cache.connection() as conn:
                return self.cover(game_id, conn)
        row = connection.execute("SELECT json_extract(nullif(data,''),'$.cover_file'), "
                                 "json_extract(nullif(data,''),'$.cover_legacy') FROM game_media_state WHERE game_id=?",
                                 (game_id,)).fetchone()
        if row and isinstance(row[0], str) and row[0]:
            path = self.path(row[0])
            if self.is_original(path):
                return path, bool(row[1])
        return None, False

    def bind_cover(self, conn, game_id, path, *, legacy=False):
        previous, _ = self.cover(game_id, conn)
        if path is None:
            conn.execute("UPDATE game_media_state SET data=json_remove(data,'$.cover_file','$.cover_legacy') WHERE game_id=? AND data<>''",
                         (game_id,))
            conn.execute("DELETE FROM game_media_state WHERE game_id=? AND data='{}'", (game_id,))
        else:
            if not self.is_original(path) or not path.is_file():
                raise ValueError("Cover original is outside the managed store or no longer exists")
            relative = path.relative_to(self.root).as_posix()
            conn.execute("INSERT INTO game_media_state VALUES(?,json_object('cover_file',?,'cover_legacy',?)) "
                         "ON CONFLICT(game_id) DO UPDATE SET data=json_patch(coalesce(nullif(game_media_state.data,''),'{}'),excluded.data)",
                         (game_id, relative, int(legacy)))
        return previous

    def save_gallery_state(self, conn, game_id, state):
        conn.execute("INSERT INTO game_media_state VALUES(?,?) ON CONFLICT(game_id) DO UPDATE SET data="
                     "json_patch(excluded.data,json_object('cover_file',json_extract(nullif(game_media_state.data,''),'$.cover_file'), "
                     "'cover_legacy',json_extract(nullif(game_media_state.data,''),'$.cover_legacy')))",
                     (game_id, json.dumps(state, ensure_ascii=False)))

    def _legacy_media_file(self, path):
        return (path.parent.parent == self.root and _HASH.fullmatch(path.parent.name)
                and _HASH.fullmatch(path.stem) and path.suffix in IMAGE_SUFFIXES.values())

    def _references(self):
        with self.cache.connection() as conn:
            rows = conn.execute(
                "SELECT json_extract(nullif(data,''),'$.file') FROM game_media "
                "UNION SELECT json_extract(nullif(data,''),'$.thumbnail_file') FROM game_media "
                "UNION SELECT json_extract(nullif(data,''),'$.cover_file') FROM game_media_state"
            )
            return {self.path(value) for (value,) in rows if isinstance(value, str) and value}

    def prune(self, paths):
        candidates = {self.path(value) for value in paths if value}
        if not candidates:
            return
        with self.lock:
            for path in candidates - self._references():
                shared = self.is_original(path)
                if not (shared or self._legacy_media_file(path)) or path.resolve() != path:
                    continue
                variants = (list(self.thumbnails.glob(path.stem + ".*.png"))
                            if shared and self.thumbnails.resolve() == self.thumbnails else [])
                self._retire(path, [*variants, path.with_suffix(".thumb.png")])

    @staticmethod
    def _retire(path, variants):
        try:
            for variant in variants:
                variant.unlink(missing_ok=True)
            path.unlink(missing_ok=True)
            return True
        except OSError as error:
            journal.emit("storage", "artwork.cleanup_failed", level="WARNING", error_code=type(error).__name__)
            return False

    def migrate(self, legacy_covers):
        """Publish verified originals, then commit references before retiring old copies."""
        directories = [path for path in self.root.iterdir() if _HASH.fullmatch(path.name)
                       and path.is_dir() and path.resolve() == path] if self.root.is_dir() else []
        has_legacy_covers = legacy_covers.is_dir() and legacy_covers.resolve() == legacy_covers
        if not directories and not has_legacy_covers:
            return
        replacements = {}
        old_covers = {}

        def copy(path, suffix):
            if path not in replacements:
                data = path.read_bytes()
                replacements[path] = self.put(data, suffix, verify=True)
            return replacements[path]

        with self.lock:
            with self.cache.transaction() as conn:
                conn.execute("BEGIN IMMEDIATE")
                for game_id, identity, raw in conn.execute("SELECT game_id,id,data FROM game_media").fetchall():
                    if not raw:
                        continue
                    item = json.loads(raw)
                    changed = False
                    for field in ("file", "thumbnail_file"):
                        value = item.get(field)
                        if not isinstance(value, str) or not value:
                            continue
                        path = self.path(value)
                        if self._legacy_media_file(path) and path.is_file() and path.resolve() == path:
                            item[field] = copy(path, path.suffix).relative_to(self.root).as_posix()
                            changed = True
                    if changed:
                        conn.execute("UPDATE game_media SET data=? WHERE game_id=? AND id=?",
                                     (json.dumps(item, ensure_ascii=False), game_id, identity))
                if has_legacy_covers:
                    games = conn.execute("SELECT game_id FROM games UNION SELECT game_id FROM game_media_state "
                                         "UNION SELECT game_id FROM library_versions").fetchall()
                    for (game_id,) in games:
                        old = legacy_covers / (hashlib.sha256(game_id.encode()).hexdigest() + ".original")
                        if not old.is_file():
                            old = old.with_suffix(".jpg")
                        if not old.is_file() or old.resolve() != old:
                            continue
                        try:
                            with Image.open(old) as image:
                                suffix = IMAGE_SUFFIXES.get(image.format)
                        except Image.UnidentifiedImageError:
                            continue
                        if not suffix:
                            continue
                        current, _ = self.cover(game_id, conn)
                        if current and current.is_file():
                            if current.read_bytes() != old.read_bytes():
                                continue
                        else:
                            current = copy(old, suffix)
                            self.bind_cover(conn, game_id, current, legacy=old.suffix == ".jpg")
                        old_covers[old] = current

            references = self._references()
            retired = 0
            for directory in directories:
                for path in directory.iterdir():
                    if path in references or not self._legacy_media_file(path) or path.resolve() != path or not path.is_file():
                        continue
                    destination = replacements.get(path, self.originals / path.name)
                    if destination in references and destination.is_file() and path.read_bytes() == destination.read_bytes():
                        retired += self._retire(path, [path.with_suffix(".thumb.png")])
                if not any(directory.iterdir()):
                    directory.rmdir()
            for path, destination in old_covers.items():
                if path not in references and path.resolve() == path and destination in references and destination.is_file():
                    if path.read_bytes() == destination.read_bytes():
                        retired += self._retire(path, list(legacy_covers.glob(path.stem + ".thumbnail*.png")))
            if has_legacy_covers and not any(legacy_covers.iterdir()):
                legacy_covers.rmdir()
            if replacements or retired:
                journal.emit("storage", "artwork.migrated", originals=len(set(replacements.values())), retired=retired)

    @staticmethod
    def cover_size(width, height):
        for aspect in _COVER_ASPECTS:
            if abs(width - height * aspect) <= 1.5:
                for preset in _COVER_WIDTHS:
                    size = (preset, round(preset / aspect))
                    if size[0] >= width and size[1] >= height:
                        return size
        return width, height

    def thumbnail(self, source, *, cover_size=None):
        key = source.stem if source.parent == self.originals else hashlib.sha256(source.read_bytes()).hexdigest()
        variant = f"thumbnail.{cover_size[0]}x{cover_size[1]}" if cover_size else "thumb"
        path = self.thumbnails / f"{key}.{variant}.png"
        if path.resolve() != path:
            raise ValueError("Artwork thumbnail is outside the managed store")
        with self.lock:
            if path.is_file():
                if cover_size:
                    path.touch()
                return path, path.read_bytes() if cover_size else None
        with Image.open(source) as original:
            image = ImageOps.exif_transpose(original)
            if cover_size:
                image = ImageOps.fit(image, cover_size, Image.Resampling.LANCZOS)
                if image.mode != "RGB":
                    rgba = image.convert("RGBA")
                    image = Image.new("RGB", rgba.size, "#202430")
                    image.paste(rgba, mask=rgba.getchannel("A"))
            else:
                image = image.convert("RGBA")
                image.thumbnail((400, 225), Image.Resampling.LANCZOS)
            output = BytesIO()
            image.save(output, "PNG")
        data = output.getvalue()
        with self.lock:
            if not path.is_file():
                self._write(path, data, lambda: None)
                if cover_size:
                    variants = sorted(self.thumbnails.glob(f"{key}.thumbnail.*.png"),
                                      key=lambda p: p.stat().st_mtime_ns, reverse=True)
                    for obsolete in variants[4:]:
                        obsolete.unlink(missing_ok=True)
        return path, data if cover_size else None
