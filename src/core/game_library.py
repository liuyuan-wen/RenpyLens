"""Persistent game metadata and bounded, on-demand cover thumbnails. No Qt."""
from __future__ import annotations

import ast
import base64
from contextlib import closing, ExitStack
from dataclasses import asdict, dataclass
from functools import cached_property
import hashlib
from io import BytesIO
from itertools import islice
import json
import os
from pathlib import Path
import pickle
import re
import struct
import sys
import threading
import time
import uuid
import zlib

from engine_adapters import detect_game, ENGINE_FLASH, ENGINE_GODOT
from injector import resolve_game_launch
from i18n import tr
from .game_resources import RpaResource as _RpaResource, iter_rpa_resources, MAX_ARCHIVE_RESOURCE
from .game_metadata import game_version
from core import logging as journal
from core.game_artwork import GameArtwork, IMAGE_SUFFIXES


_STANDALONE_FILE_ENGINES = {ENGINE_FLASH, ENGINE_GODOT}
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif"}
_RPGMAKER_IMAGE_EXTENSIONS = {".rpgmvp", ".png_"}
_RPGMAKER_IMAGE_HEADER = bytes.fromhex("5250474d560000000003010000000000")
_RPGMAKER_SPRITE_DIRECTORIES = {"animations", "characters", "enemies", "faces", "sv_actors", "sv_enemies",
                                "system", "tilesets"}
_VIDEO_EXTENSIONS = {".webm", ".mp4", ".ogv", ".mkv", ".avi"}
_RENPY_SOURCE_EXTENSIONS = {".rpy", ".rpym"}
_SCREENSHOT_DIRECTORIES = {"save", "saves", "savedata", "screenshots"}
_SKIP_DIRECTORIES = {"renpy", "lib", "node_modules", ".git", "cache", "audio", "fonts"} | _SCREENSHOT_DIRECTORIES
_MAX_ARCHIVE_RESOURCE = MAX_ARCHIVE_RESOURCE
_ARTWORK_SAMPLE_SIZE = (1280, 720)
# Recognize legacy JPEG covers while migrating to unmodified originals.
_COVER_FORMAT = b"RenpyLens cover 1280x720 v8"
_COVER_TITLE_FORMAT = _COVER_FORMAT + b" menu-title"


def _image_score(name):
    path = Path(name.lower().replace("\\", "/").replace("-", "_").replace(" ", "_"))
    if any(folder in _SCREENSHOT_DIRECTORIES for folder in path.parts[:-1]):
        return -1000
    # Walkthroughs shipped beside the game are often much larger than its box
    # art. They are documents, not cover fallbacks, regardless of resolution.
    if (re.search(r"(?:^|[/_.])(?:walkthrough|flowchart|guide|manual|readme|strategy)(?:[/_.]|$)", path.as_posix())
            or any(word in path.as_posix() for word in ("攻略", "流程图", "流程圖", "説明書", "说明书", "說明書"))):
        return -1000
    stem, parent = path.stem, path.parent.as_posix()
    folders = path.parts[:-1]
    gallery = any(folder in {"gallery", "galleries", "thumbnails", "thumbs"} for folder in folders)
    # A directory called MainMenu contains buttons and galleries as well as art.
    # Give the filename most of the weight; directory context is only a hint.
    weights = (("cover", 240), ("capsule", 230), ("key_visual", 220), ("poster", 210),
               ("main_menu", 180), ("mainmenu", 180), ("title", 170), ("banner", 130),
               ("splash", 100), ("background", 50), ("封面", 240), ("タイトル", 170))
    score = max((weight for token, weight in weights if token in stem
                 and (token != "cover" or re.search(r"(?:^|_)cover(?:_|\d|$)", stem))), default=0)
    score += 60 if (stem in {"cover", "main_menu", "mainmenu", "title", "key_visual", "poster"}
                    or re.search(r"(?:^|_)(?:title|main_menu|mainmenu)$", stem)) else 0
    # A gallery's cover.jpg is usually a collection thumbnail, not the game's
    # promotional cover. Keep it as a fallback without the dedicated-art bonus.
    score += 320 if stem in {"cover", "key_visual", "poster"} and not gallery else 0
    score += 20 if any(token in parent for token, _ in weights) else 0
    # Custom menus often keep their real background beside the buttons, while
    # gui/main_menu.png remains the engine's unused, solid-colour placeholder.
    if any(folder in {"main_menu", "mainmenu", "mm"} for folder in folders) or "gui/main" in parent:
        score = max(score, 180 if stem in {"bg", "background", "mm", "main"} else 140)
    if any(folder in {"title", "titles", "タイトル"} for folder in folders) and stem in {"bg", "background"}:
        score = max(score, 190)
    if "gui/covers" in parent:
        score = max(score, 220)
    if any(token in str(path) for token in ("button", "sprite", "cursor", "scrollbar", "slider", "overlay")):
        score -= 180
    if gallery or any(token in stem for token in ("icon", "gallery", "codex", "frame", "hover", "idle", "thumb")):
        score -= 140
    if "titlecard" in stem or "transitions" in folders:
        score -= 180
    if ("gui" in folders and score < 100) or "gen_assets" in folders or "icons" in folders:
        score -= 100
    return score


@dataclass(frozen=True)
class _RpgMakerImage:
    path: Path
    key: bytes

    def __str__(self):
        return str(self.path)

    def open(self, mode="rb"):
        # MV and MZ use the same header and XOR only the first 16 image bytes.
        # Decode in memory; never unpack or modify the game's original assets.
        with self.path.open("rb") as handle:
            data = handle.read(_MAX_ARCHIVE_RESOURCE + 1)
        if len(data) > _MAX_ARCHIVE_RESOURCE or len(data) < 32 or data[:16] != _RPGMAKER_IMAGE_HEADER:
            raise ValueError("Invalid or oversized RPG Maker image")
        return BytesIO(bytes(value ^ key for value, key in zip(data[16:32], self.key)) + data[32:])


@dataclass(frozen=True)
class _ArchiveArtwork:
    resource: object

    @property
    def name(self):
        path = Path(self.resource.name.replace("\\", "/"))
        return path.with_suffix(".png").as_posix() if path.suffix.casefold() == ".hg3" else path.as_posix()

    def __str__(self):
        return f"{self.resource.path}::{self.name}"

    def _read(self):
        if self.resource.size > _MAX_ARCHIVE_RESOURCE:
            raise ValueError("Archive artwork is too large")
        return self.resource.read()

    @cached_property
    def size(self):
        # Inspect frame metadata without decompressing every title variant.
        if Path(self.resource.name).suffix.casefold() == ".hg3":
            from .hg3 import largest_frame
            frame = largest_frame(self._read())
            return frame.width, frame.height
        from PIL import Image
        with Image.open(BytesIO(self._read())) as image:
            return image.size

    @cached_property
    def _png(self):
        from .hg3 import read_image
        with read_image(self._read()) as image:
            output = BytesIO()
            image.save(output, "PNG")
            return output.getvalue()

    def open(self, mode="rb"):
        return BytesIO(self._png if Path(self.resource.name).suffix.casefold() == ".hg3" else self._read())


def _catsystem_artwork(target):
    from native_engines.archives import Resource, cat_executable_key, int_resources, int_archive_order, resource_name
    from pefile import PEFormatError
    root = Path(target["root_dir"])
    try:
        key = cat_executable_key(target["exe_path"])
    except (OSError, PEFormatError):
        key = None
    resources = {}
    for path in sorted(root.glob("*.int"), key=int_archive_order):
        try:
            for resource in int_resources(path, key):
                if (Path(resource.name).suffix.casefold() in IMAGE_EXTENSIONS | {".hg3"}
                        and _image_score(resource.name) >= 100 and resource.size <= _MAX_ARCHIVE_RESOURCE):
                    resources[resource_name(resource.name)] = resource
        except (OSError, ValueError, UnicodeError, struct.error):
            continue
    # Loose title assets override archives, just as they do in the engine.
    for path in root.iterdir():
        if path.is_file() and path.suffix.casefold() == ".hg3" and _image_score(path.name) >= 100:
            resources[resource_name(path.name)] = Resource(path, path.name, 0, path.stat().st_size)
    return [(_image_score(name), _ArchiveArtwork(resource)) for name, resource in resources.items()]


def _artemis_artwork(target):
    from native_engines.archives import pfs_resources, resource_name
    root = Path(target["root_dir"])
    resources = {}
    # Match the engine's archive order and loose-file overrides. Read only
    # indexes here; decode selected artwork without extracting the whole game.
    for path in sorted(root.glob("*.pfs*")):
        try:
            for resource in pfs_resources(path):
                name = resource_name(resource.name)
                if (Path(name).suffix in IMAGE_EXTENSIONS and _image_score(name) >= 100
                        and resource.size <= _MAX_ARCHIVE_RESOURCE):
                    resources[name] = resource
        except (OSError, ValueError, UnicodeError, struct.error):
            continue
    return [(_image_score(name), _local_artwork(root, name) or _ArchiveArtwork(resource))
            for name, resource in resources.items()]


@dataclass(frozen=True)
class _SideMaskVideo:
    resource: object

    def __str__(self):
        return str(self.resource)

    def open(self, mode="rb"):
        return self.resource.open(mode)


@dataclass(frozen=True)
class _MenuArtwork:
    background: object
    foreground: object
    title: bool = False
    name = "menu-composite.png"

    def __str__(self):
        return f"{self.background} + {self.foreground}"

    def open(self, mode="rb"):
        # A title logo is often a separate transparent foreground. Combine the
        # two local menu assets for the thumbnail; do not execute the screen.
        from PIL import Image, ImageStat
        with self.background.open("rb") as base_file, Image.open(base_file) as base, \
                self.foreground.open("rb") as front_file, Image.open(front_file) as front:
            if max(base.width * base.height, front.width * front.height) > 40_000_000:
                raise ValueError("Menu artwork is too large")
            if self.title:
                if max(ImageStat.Stat(front.convert("RGBA")).stddev) < 3:
                    raise ValueError("Menu title has no visible artwork")
            elif "A" not in front.getbands() or front.getchannel("A").getextrema()[0] == 255:
                raise ValueError("Menu foreground is not a transparent layer")
            background = base.convert("RGBA")
            foreground = front.convert("RGBA")
            front_size = ((int(background.width * .8), int(background.height * .65)) if self.title else
                          (front.width, front.height))
            foreground.thumbnail(front_size, Image.Resampling.LANCZOS)
            background.alpha_composite(foreground, ((background.width - foreground.width) // 2,
                                                  (background.height - foreground.height) // 2))
            output = BytesIO()
            background.save(output, "PNG")
            output.seek(0)
            return output


def _rpgmaker_title_artwork(target):
    """Resolve the configured title pictures before the bounded directory scan."""
    content = Path(target["content_dir"])
    try:
        with (content / "data" / "System.json").open("rb") as handle:
            data = handle.read(2 * 1024 * 1024 + 1)
        if len(data) > 2 * 1024 * 1024:
            return [], b""
        system = json.loads(data.decode("utf-8-sig"))
        if not isinstance(system, dict):
            return [], b""
    except (OSError, ValueError):
        return [], b""
    key = system.get("encryptionKey", "")
    key = bytes.fromhex(key) if isinstance(key, str) and re.fullmatch(r"[0-9a-fA-F]{32}", key) else b""
    candidates = []
    for layer in (1, 2):
        name = system.get(f"title{layer}Name")
        if not isinstance(name, str) or not name:
            continue
        folder = (content / "img" / f"titles{layer}").resolve()
        for extension in (".png", ".rpgmvp", ".png_"):
            path = (folder / (name.replace("\\", "/") + extension)).resolve()
            if not path.is_relative_to(folder) or not path.is_file():
                continue
            if extension in _RPGMAKER_IMAGE_EXTENSIONS:
                if not key:
                    continue
                source = _RpgMakerImage(path, key)
            else:
                source = path
            candidates.append((501 - layer, source))
    return candidates, key


def _rpa_artwork(path):
    for resource in iter_rpa_resources(path, IMAGE_EXTENSIONS | _VIDEO_EXTENSIONS | _RENPY_SOURCE_EXTENSIONS):
        yield _image_score(resource.name), resource


def _resource_name(path):
    return path.name if isinstance(path, (_RpaResource, _MenuArtwork, _ArchiveArtwork)) else str(path)


def _renpy_title_references(sources):
    """Read literal title-screen resources and aliases, without running game code."""
    definitions, expressions, defaults, logos, label_expressions, side_masks = {}, [], [], [], [], []
    search_prefixes = [""]
    for source in sources:
        for assignment in re.finditer(
                r"(?m)^\s*(?:define\s+)?config\.search_prefixes\s*(\+?=)\s*(\[[^\]]*\])", source):
            try:
                prefixes = ast.literal_eval(assignment[2])
            except (ValueError, SyntaxError):
                continue
            if isinstance(prefixes, list) and all(isinstance(prefix, str) for prefix in prefixes):
                if assignment[1] == "=":
                    search_prefixes = []
                search_prefixes.extend(prefix.replace("\\", "/") for prefix in prefixes)
        lines = source.splitlines()
        screen_indent = label_indent = None
        for index, raw_line in enumerate(lines):
            line = raw_line.expandtabs(4)
            if not line.strip() or line.lstrip().startswith("#"):
                continue
            indent = len(line) - len(line.lstrip())
            definition = re.match(r"\s*(?:(?:define|default)\s+|image\s+)?([\w.]+)\s*=\s*(.+)", line)
            block = re.match(r"\s*(?:image\s+([\w-]+(?:\s+[\w-]+)*)|def\s+([\w]+)\s*\([^)]*\))\s*:", line)
            image_assignment = re.match(r"\s*image\s+([\w-]+(?:\s+[\w-]+)*)\s*=\s*(.+)", line)
            if definition or block or image_assignment:
                definition = image_assignment or definition
                if block:
                    name, expression = block.group(1) or block.group(2), ""
                else:
                    name, expression = definition.groups()
                if block or expression.rstrip().endswith(("[", "(", "{")):
                    body = []
                    for following in lines[index + 1:]:
                        following = following.expandtabs(4)
                        if following.strip() and len(following) - len(following.lstrip()) <= indent:
                            break
                        body.append(following)
                    expression += "\n" + "\n".join(body)
                definitions[name] = expression
                if re.search(r"\bMovie\s*\(", expression) and re.search(r"\bside_mask\s*=\s*True\b", expression):
                    side_masks.append(expression)
                if name in {"gui.main_menu_background", "main_menu_background"}:
                    defaults.append(expression)
            if re.match(r"\s*label\s+main_menu\s*(?:\([^)]*\))?\s*:", line):
                label_indent = indent
            elif label_indent is not None:
                if indent <= label_indent:
                    label_indent = None
                else:
                    display = re.match(r"\s*(?:scene|show)\s+(?!screen\b|expression\b)([\w-]+(?:\s+[\w-]+)*)", line)
                    if display:
                        label_expressions.append(re.split(r"\s+(?:at|with|onlayer|zorder|as|behind)\s+", display[1])[0])
            if re.match(r"\s*(?:init\s+-?\d+\s+)?screen\s+main_menu\s*(?:\([^)]*\))?\s*:", line):
                screen_indent = indent
            elif screen_indent is not None:
                if indent <= screen_indent:
                    screen_indent = None
                else:
                    display = re.match(r"\s*(?:add|background|ground)\s+(.+)", line)
                    if display:
                        expressions.append(display[1])
                    button = re.match(r'''\s*imagebutton\s+auto\s+(["'])(.+?)\1''', line)
                    if button and re.search(r"(?:^|[_\W])(?:logo|title)(?:[_\W]|$)", Path(button[2]).stem, re.I):
                        # Some title logos are clickable, but ordinary navigation
                        # and social buttons must not become cover artwork.
                        logos.append(button[2].replace("%s", "idle").replace("\\", "/").lstrip("/").casefold())

    def resolve(expression, expanded, depth=0):
        alias = expression.strip()
        if alias in definitions:
            # Shared aliases and cycles form a graph, not a tree. Only revisit
            # a definition when a shorter route gives it more depth to resolve.
            if depth >= 8 or expanded.get(alias, 8) <= depth:
                return
            expanded[alias] = depth
            yield from resolve(definitions[alias], expanded, depth + 1)
            return
        for literal in re.findall(r'''(?:"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*')''', expression):
            try:
                name = ast.literal_eval(literal.strip())
            except (ValueError, SyntaxError):
                continue
            if Path(name).suffix.lower() in IMAGE_EXTENSIONS | _VIDEO_EXTENSIONS:
                yield name.replace("\\", "/").lstrip("/").casefold()
            elif name in definitions:
                yield from resolve(name, expanded, depth)
            elif re.fullmatch(r"\w+(?: \w+)+", name):
                # Some games register image names from resource directories.
                yield name.casefold()
        if depth < 8:
            for name in re.findall(r"[A-Za-z_][\w.-]*", expression):
                if name in definitions:
                    yield from resolve(name, expanded, depth)

    def resource_names(name):
        if Path(name).suffix.lower() in IMAGE_EXTENSIONS | _VIDEO_EXTENSIONS:
            for prefix in search_prefixes:
                yield (prefix.rstrip("/") + "/" + name if prefix else name).casefold()
        else:
            yield name

    references = list(dict.fromkeys(resource for expression in label_expressions + expressions + defaults
                                   for name in resolve(expression, {}) for resource in resource_names(name)))
    logos = list(dict.fromkeys(resource for name in logos for resource in resource_names(name)))
    masks = {resource for expression in side_masks for name in resolve(expression, {})
             for resource in resource_names(name)}
    return list(dict.fromkeys(references + logos)), logos, masks


def _local_artwork(root, name):
    """Resolve an explicit menu resource outside the bounded fallback scan."""
    relative = Path(name)
    if relative.is_absolute() or ".." in relative.parts or relative.suffix.lower() not in IMAGE_EXTENSIONS | _VIDEO_EXTENSIONS:
        return None
    root = Path(root).resolve()
    path = root / relative
    try:
        if not path.is_file():
            # Ren'Py resource names are case-insensitive, including on Linux.
            path = root
            for part in relative.parts:
                path = next(child for child in path.iterdir() if child.name.casefold() == part.casefold())
        if path.is_file() and path.resolve().is_relative_to(root):
            return path
    except (OSError, StopIteration):
        pass
    return None


def _renpy_presplash_artwork(target):
    # Ren'Py's launch image is often a complete, branded illustration, while
    # the menu can rotate through unrelated story scenes. Follow the engine's
    # loose-file convention; a nested image with this name is not its presplash.
    root = target["content_dir"]
    resources = {
        name: next((path for suffix in (".png", ".jpg")
                    if (path := _local_artwork(root, name + suffix))), None)
        for name in ("presplash_background", "presplash_foreground")
    }
    if resources["presplash_foreground"] and resources["presplash_background"]:
        # The foreground is the fully loaded picture; the background may be a
        # dimmed copy. Existing size, opacity and detail checks reject UI bars.
        return [(560, resources["presplash_foreground"]), (550, resources["presplash_background"])]
    # A lone splash may be a developer logo or a loading notice. Keep its
    # existing fallback rank instead of automatically replacing the game menu.
    return []


def _video_frame(path):
    # Lazy import: browsing ordinary static covers does not load a media decoder.
    import av
    from PIL import Image, ImageStat
    best, best_score = None, -1
    with path.open("rb") as handle, av.open(handle, mode="r") as video:
        if not video.streams.video:
            raise ValueError("Video has no image stream")
        stream = video.streams.video[0]
        if min(stream.width, stream.height) < 96 or stream.width * stream.height > 40_000_000:
            raise ValueError("Video dimensions are unsuitable for a cover")
        stream.codec_context.thread_count = 1
        # Seek to a few early keyframes instead of decoding the entire movie.
        # This avoids a black opening/fade while keeping work and memory bounded.
        for second in (1, 3, 0):
            video.seek(int(second / stream.time_base), stream=stream)
            frame = None
            for frame in islice(video.decode(stream), 120):
                if frame.time is None or frame.time >= second:
                    break
            if frame is None:
                continue
            image = frame.to_image()
            if isinstance(path, _SideMaskVideo):
                # Ren'Py stores the alpha mask in the right half of side-mask
                # movies. It must not appear as part of the cover artwork.
                half = image.width // 2
                mask = image.crop((half, 0, half * 2, image.height)).convert("L")
                image = image.crop((0, 0, half, image.height)).convert("RGBA")
                image.putalpha(mask)
            try:
                _check_artwork(image)
            except ValueError:
                continue
            sample = image.copy()
            sample.thumbnail((64, 64))
            score = sum(ImageStat.Stat(sample.convert("RGB")).stddev)
            if score > best_score:
                best, best_score = image, score
    if best is None:
        raise ValueError("Video has no readable frame")
    return best


def _artwork_detail(image):
    """Compare fine edges with broad shapes at a consistent display size."""
    from PIL import Image, ImageChops, ImageFilter, ImageStat
    sample = image.copy()
    sample.thumbnail((640, 360), Image.Resampling.LANCZOS)
    rgba = sample.convert("RGBA")
    background = Image.new("RGBA", rgba.size, "#202430")
    sample = Image.alpha_composite(background, rgba).convert("L")
    # Exclude the image boundary, which is not evidence of a sharp picture.
    bounds = (4, 4, sample.width - 4, sample.height - 4)
    return tuple(ImageStat.Stat(ImageChops.difference(
        sample, sample.filter(ImageFilter.GaussianBlur(radius)),
    ).crop(bounds)).mean[0] for radius in (1, 4))


def _check_artwork(image, *, title=False):
    from PIL import Image, ImageStat
    sample = image.copy()
    sample.thumbnail((64, 64))
    rgba = sample.convert("RGBA")
    opaque = sum(rgba.getchannel("A").histogram()[128:])
    if opaque < sample.width * sample.height / 2:
        raise ValueError("Image is a transparent UI layer")
    visible = rgba.getchannel("A").point(lambda alpha: 255 if alpha >= 128 else 0)
    if max(ImageStat.Stat(rgba.convert("RGB"), visible).stddev) < 3:
        raise ValueError("Image is a solid colour or UI mask")
    # A title logo identified in the menu is positive evidence of game branding.
    # Red lettering on black can legitimately have very little luma contrast.
    if title:
        return
    background = Image.new("RGBA", rgba.size, "#202430")
    sample = Image.alpha_composite(background, rgba).convert("RGB")
    spread = max(ImageStat.Stat(sample).stddev)
    histogram = sample.convert("L").histogram()
    total, cumulative, low, high = sample.width * sample.height, 0, None, 255
    for level, count in enumerate(histogram):
        cumulative += count
        if low is None and cumulative >= total * .05:
            low = level
        if cumulative >= total * .95:
            high = level
            break
    # Reject coloured placeholders, flat gradients and almost-black/white
    # frames as well as exact black/white. Detailed dark or monochrome art is
    # valid: the decision depends on contrast, not saturation.
    dominant = max(sum(histogram[start:start + 8]) for start in range(249)) / total
    almost_dark = sum(histogram[:32]) > total * .9
    if spread < 3 or high < 28 or almost_dark:
        raise ValueError("Image has no usable artwork")
    # Embossed titles and line art on white can have little overall contrast.
    # Preserve their real edges instead of mistaking them for flat placeholders.
    if (high - low < 24 and spread < 12) or low > 232 or dominant > .8:
        if low < 200 or _artwork_detail(image)[0] < .8:
            raise ValueError("Image has no usable artwork")


def _folder_games(selected, check=lambda: None, detector=detect_game):
    matches = {}
    for candidate in sorted(selected.iterdir(), key=lambda item: item.name.casefold()):
        check()
        suffix = candidate.suffix.lower()
        if suffix == ".app" and sys.platform != "darwin":
            continue
        if suffix not in {".exe", ".lnk", ".app", ".sh"} and not (
            os.name != "nt" and candidate.is_file() and os.access(candidate, os.X_OK)
        ):
            continue
        launch = resolve_game_launch(str(candidate))
        if launch is None:
            continue
        target = detector(launch.executable)
        if target:
            identity, priority = target.cache_id, 0
            if target.engine == "renpy":
                # Architecture variants share one Ren'Py game, but unrelated launchers remain distinct.
                stem = Path(target.exe_path).stem.casefold()
                variant = re.search(r"-(32|64)$", stem)
                basename = stem[:variant.start()] if variant else stem
                identity = (target.engine, os.path.normcase(target.content_dir), basename)
                if variant:
                    bits = "64" if sys.maxsize > 2**32 else "32"
                    priority = 1 if variant.group(1) == bits else 2
            if identity not in matches or priority < matches[identity][0]:
                matches[identity] = (priority, target, str(candidate))
    return [(target, path) for _, target, path in matches.values()]


def resolve_library_game(path, detector=detect_game):
    """Accept the existing launch formats, plus a game's containing directory."""
    selected = Path(path).expanduser().absolute()
    launch = resolve_game_launch(str(selected))
    target = detector(launch.executable if launch else str(selected))
    if target:
        return target, str(selected)
    if selected.is_dir() and selected.suffix.lower() != ".app":
        matches = _folder_games(selected, detector=detector)
        if len(matches) == 1:
            return matches[0]
        if len(matches) > 1:
            raise ValueError(str(tr("library.multiple_games")))
    raise ValueError(str(tr("dialog.unsupported_game")))


def _scan_library_folder(selected, errors, visited, check, on_directory, detector):
    def scan_error(exc):
        errors.append({"path": str(exc.filename or selected), "message": str(exc)})

    for directory, dirs, _ in os.walk(selected, followlinks=False, onerror=scan_error):
        check()
        current = Path(directory)
        identity = os.path.normcase(str(current.resolve()))
        if identity in visited:
            dirs[:] = []
            continue
        visited.add(identity)
        if on_directory is not None:
            on_directory(str(current))
            check()
        dirs[:] = sorted(name for name in dirs if name.casefold() not in {".git", "node_modules", "__pycache__"}
                         and not (current / name).is_symlink()
                         and (sys.platform == "darwin" or Path(name).suffix.lower() != ".app"))
        try:
            matches = _folder_games(current, check, detector)
        except (OSError, ValueError) as exc:
            errors.append({"path": str(current), "message": str(exc)})
            continue
        # A collection can contain several macOS app bundles. Ambiguous launch
        # files inside one game still require the user to pick its launcher.
        groups = {}
        for target, launch_path in matches:
            identity = (target.cache_id if target.engine in _STANDALONE_FILE_ENGINES
                        else os.path.normcase(target.root_dir))
            groups.setdefault(identity, []).append((target, launch_path))
        for group in groups.values():
            if len(group) == 1:
                yield group[0]
            else:
                errors.append({"path": str(current), "message": str(tr("library.multiple_games"))})
        if any(target.engine not in _STANDALONE_FILE_ENGINES and Path(target.root_dir) == current
               for target, _ in matches):
            # Do not discover bundled Python/NW.js executables as more games.
            dirs[:] = []
        else:
            dirs[:] = [name for name in dirs if Path(name).suffix.lower() != ".app"]


def _discover_library_games(paths, errors, *, check=lambda: None, on_directory=None, detector=detect_game):
    visited, discovered = set(), set()
    for path in paths:
        check()
        try:
            selected = Path(path).expanduser().absolute()
            if selected.is_dir() and selected.suffix.lower() != ".app":
                before = len(errors)
                resolved = selected.resolve()
                previously_scanned = any(Path(directory).is_relative_to(resolved) for directory in visited)
                targets = _scan_library_folder(selected, errors, visited, check, on_directory, detector)
            else:
                before = None
                if on_directory is not None:
                    on_directory(str(selected.parent))
                    check()
                targets = [resolve_library_game(path, detector)]
            found = False
            for target, launch_path in targets:
                check()
                found = True
                if target.cache_id not in discovered:
                    discovered.add(target.cache_id)
                    yield target, launch_path
            if before is not None and not found and len(errors) == before and not previously_scanned:
                errors.append({"path": path, "message": str(tr("library.no_games_found"))})
        except (OSError, ValueError) as exc:
            errors.append({"path": path, "message": str(exc)})


def _game_directory(path):
    """Probe launcher and engine markers without detecting or walking another game."""
    try:
        folders = set()
        with os.scandir(path) as entries:
            for entry in entries:
                name = entry.name.casefold()
                if name.endswith(".exe") and entry.is_file():
                    return True
                if not entry.is_dir(follow_symlinks=False):
                    continue
                if name in {"renpy", "game"}:
                    folders.add(name)
                elif name in {"js", "www"}:
                    scripts = Path(entry.path) if name == "js" else Path(entry.path) / "js"
                    if any((scripts / core).is_file() for core in ("rpg_core.js", "rmmz_core.js")):
                        return True
                elif name.endswith("_data"):
                    if any((Path(entry.path) / marker).is_dir() for marker in ("Managed", "il2cpp_data")):
                        return True
        return folders == {"renpy", "game"}
    except OSError:
        return False


def _shared_artwork_root(root, exe, protected):
    try:
        children = []
        with os.scandir(root) as entries:
            for entry in entries:
                if entry.is_dir(follow_symlinks=False):
                    children.append(Path(entry.path))
                elif entry.name.casefold().endswith(".exe") and Path(entry.path) != exe and entry.is_file():
                    return True
        return any(_game_directory(child) for child in children if child not in protected)
    except OSError:
        return True


class GameLibrary:
    def __init__(self, cache, *, detector=detect_game, source_games=None, game_active=lambda: False):
        self.cache = cache
        self.detector = detector
        self.source_games = source_games
        self.auto_cover_filter = lambda game_id, resource: True
        self.artwork = GameArtwork(cache, game_active=game_active)
        self.cover_dir = self.artwork.root.with_name("game_covers")
        self.artwork.migrate(self.cover_dir)
        self._cover_lock = threading.Lock()
        self._cover_locks = {}
        self._no_cover = set()
        self._checked_covers = set()
        self._version_cache = {}

    def invalidate_version_cache(self, game_id=None):
        if game_id is None:
            self._version_cache.clear()
        else:
            self._version_cache = {k: v for k, v in self._version_cache.items() if k[0] != game_id}

    def list(self, game_ids=None, *, include_version=True):
        # Details already know their installation IDs. Avoid inventorying and
        # reading version scripts for every other game in the library.
        if game_ids is not None:
            game_ids = tuple(dict.fromkeys(game_ids))
            if not game_ids:
                return []
        with self.cache.connection() as conn:
            saved = (' UNION '.join('SELECT ? AS game_id' for _ in game_ids) if game_ids is not None else
                     'SELECT game_id FROM games' if self.source_games else
                     'SELECT game_id FROM games UNION SELECT game_id FROM text_entries UNION SELECT game_id FROM characters')
            rows = conn.execute(
                "WITH saved AS (" + saved + ") "
                "SELECT saved.game_id,COALESCE(NULLIF(g.custom_title,''),g.title,saved.game_id),COALESCE(g.target,''),"
                "COALESCE(g.added_at,0),COALESCE(g.last_launched_at,0),COALESCE(g.cover_version,''),"
                "COALESCE(g.cover_custom,0) FROM saved LEFT JOIN games g USING(game_id) "
                "WHERE saved.game_id<>'' AND COALESCE(g.library_hidden,0)=0 "
                "ORDER BY g.added_at DESC,saved.game_id", game_ids or (),
            ).fetchall()
        result = []
        if self.source_games and game_ids is None:
            present = {row[0] for row in rows}
            with self.cache.connection() as conn:
                hidden = {row[0] for row in conn.execute('SELECT game_id FROM games WHERE library_hidden=1')}
            rows.extend((identifier,identifier,'',0,0,'',0) for identifier in self.source_games() if identifier not in present and identifier not in hidden)
        for game_id, title, raw, added, launched, version, custom in rows:
            target = json.loads(raw) if raw else {}
            path = target.get("exe_path", "")
            if include_version:
                cache_key = (game_id, path)
                if cache_key in self._version_cache:
                    ver = self._version_cache[cache_key]
                else:
                    ver = game_version(target) if target else ""
                    self._version_cache[cache_key] = ver
            else:
                ver = ""
            result.append({
                "game_id": game_id, "title": title, "engine": target.get("engine", ""),
                "game_version": ver,
                "engine_version": target.get("engine_version", ""), "exe_path": path,
                "directory": target.get("root_dir", ""), "available": bool(path and Path(path).is_file()),
                "added_at": added, "last_launched_at": launched,
                "cover_version": version, "custom_cover": bool(custom),
            })
        return result

    def _known_ids(self):
        with self.cache.connection() as conn:
            if self.source_games:
                hidden = {row[0] for row in conn.execute('SELECT game_id FROM games WHERE library_hidden=1')}
                registered = {row[0] for row in conn.execute('SELECT game_id FROM games WHERE library_hidden=0')}
                return (registered | set(self.source_games())) - hidden - {''}
            return {row[0] for row in conn.execute(
                "WITH saved AS (SELECT game_id FROM games UNION SELECT game_id FROM text_entries "
                "UNION SELECT game_id FROM characters) SELECT saved.game_id FROM saved "
                "LEFT JOIN games g USING(game_id) WHERE COALESCE(g.library_hidden,0)=0"
            )}

    def scan(self, paths, *, check=lambda: None, on_directory=None, on_game=None):
        """Discover launch targets without registering games or generating covers."""
        known, games, errors = self._known_ids(), [], []
        for target, launch_path in _discover_library_games(paths, errors, check=check, on_directory=on_directory, detector=self.detector):
            game = {"game_id": target.cache_id, "title": target.title, "engine": target.engine,
                    "engine_version": target.engine_version, "path": launch_path,
                    "already_added": target.cache_id in known}
            games.append(game)
            if on_game is not None:
                on_game(game)
        return {"games": games, "errors": errors}

    def add(self, paths):
        from renpylens_sdk.contracts import check_cancelled
        self.invalidate_version_cache()
        added, errors, known = [], [], self._known_ids()
        for target, launch_path in _discover_library_games(paths, errors, check=check_cancelled, detector=self.detector):
            check_cancelled()
            self.cache.register_game(target.exe_path, target.cache_id, target.title, asdict(target), launch_path)
            if target.cache_id not in known:
                added.append(target.cache_id)
                known.add(target.cache_id)
        return {"added": added, "errors": errors}

    def launch_path(self, game_id):
        with self.cache.connection() as conn:
            row = conn.execute("SELECT launch_path,target FROM games WHERE game_id=?", (game_id,)).fetchone()
        if not row or not row[1]:
            raise ValueError(str(tr("library.path_missing")))
        target = json.loads(row[1])
        if not Path(target["exe_path"]).is_file():
            raise ValueError(str(tr("library.path_missing")))
        return row[0] if row[0] and Path(row[0]).exists() else target.get("bundle_path") or target["exe_path"]

    def rename(self, game_id, title):
        title = title.strip()
        if not title:
            raise ValueError(str(tr("library.name_required")))
        if game_id not in self._known_ids():
            raise ValueError(str(tr("library.game_not_found")))
        self.invalidate_version_cache(game_id)
        with self.cache.transaction() as conn:
            conn.execute(
                "INSERT INTO games(game_id,title,custom_title) VALUES(?,?,?) "
                "ON CONFLICT(game_id) DO UPDATE SET custom_title=excluded.custom_title", (game_id, title, title),
            )
        return {"game_id": game_id, "title": title}

    def directory(self, game_id):
        target = self.cache.get_game_target(game_id)
        path = Path(target["root_dir"]) if target else None
        if path is None or not path.is_dir():
            raise ValueError(str(tr("library.path_missing")))
        return str(path.resolve())

    def record_launch(self, game_id):
        from renpylens_sdk.contracts import call_cancelled
        with self.cache.transaction() as conn:
            cancelled = call_cancelled.get()
            if cancelled and cancelled.is_set():
                return
            conn.execute("UPDATE games SET last_launched_at=? WHERE game_id=?", (int(time.time()), game_id))

    def _cover(self, game_id, connection=None):
        path, legacy = self.artwork.cover(game_id, connection)
        if path and path.is_file():
            return path, legacy
        old = self._legacy_cover_path(game_id)
        original = old.with_suffix(".original")
        return (original, False) if original.is_file() else (old, True)

    def cover_path(self, game_id, *, connection=None):
        return self._cover(game_id, connection)[0]

    def _legacy_cover_path(self, game_id):
        # IDs contain separators on every platform; never use one as a filename.
        return self.cover_dir / (hashlib.sha256(game_id.encode("utf-8")).hexdigest() + ".jpg")

    def original_cover_path(self, game_id):
        path, legacy = self._cover(game_id)
        return self._legacy_cover_path(game_id).with_suffix(".original") if legacy else path

    def cover_lock(self, game_id):
        with self._cover_lock:
            return self._cover_locks.setdefault(game_id, threading.RLock())

    @staticmethod
    def _candidates(target):
        if not (target.get("content_dir") or target.get("root_dir")):
            return []
        folder = Path(target.get("root_dir") or target["content_dir"])
        content = Path(target.get("content_dir") or folder)
        exe = Path(target.get("exe_path") or "")
        protected = {content, *content.parents, *exe.parents}
        standalone = target.get("engine") in _STANDALONE_FILE_ENGINES
        shared = _shared_artwork_root(folder, exe, protected)
        roots = [folder] if standalone else [content]
        if not standalone and content != folder and not (shared and content.is_relative_to(folder)):
            roots.append(folder)
        candidates, archives, scripts, visited, examined = [], [], [], set(), 0
        key = b""
        image_root = None
        if target.get("engine") in {"rpgmaker_mv", "rpgmaker_mz"}:
            candidates, key = _rpgmaker_title_artwork(target)
            image_root = Path(target["content_dir"]) / "img"
        elif target.get("engine") == "catsystem2":
            candidates = _catsystem_artwork(target)
        elif target.get("engine") == "artemis":
            candidates = _artemis_artwork(target)
        elif target.get("engine") == "renpy":
            candidates = _renpy_presplash_artwork(target)
        configured = {path.path if isinstance(path, _RpgMakerImage) else path for _, path in candidates}
        for root in roots:
            if examined >= 6000:
                continue
            for directory, dirs, files in os.walk(root, followlinks=False):
                current = Path(directory)
                if current in visited:
                    dirs[:] = []
                    continue
                visited.add(current)
                depth = len(current.relative_to(root).parts)
                if standalone or depth >= 4:
                    dirs.clear()
                else:
                    skip = _SKIP_DIRECTORIES
                    if current == image_root:
                        skip = skip | _RPGMAKER_SPRITE_DIRECTORIES
                    dirs[:] = sorted((name for name in dirs if name.casefold() not in skip
                                      and not (current / name).is_symlink()
                                      and (current / name in protected or not _game_directory(current / name))),
                                     key=lambda name: ({"scripts": 0, "script": 0, "gui": 1}.get(name.casefold(), 2),
                                                       name.casefold()))
                for name in sorted(files):
                    path = current / name
                    suffix = path.suffix.lower()
                    if shared and current == folder and suffix in IMAGE_EXTENSIONS | _VIDEO_EXTENSIONS:
                        if path.stem.casefold() != exe.stem.casefold() or suffix not in IMAGE_EXTENSIONS:
                            continue
                    if standalone and suffix not in IMAGE_EXTENSIONS:
                        continue
                    examined += 1
                    if examined > 6000:
                        break
                    if path in configured:
                        continue
                    if key and suffix in _RPGMAKER_IMAGE_EXTENSIONS:
                        candidates.append((_image_score(str(path.relative_to(root))), _RpgMakerImage(path, key)))
                    elif suffix in IMAGE_EXTENSIONS | _VIDEO_EXTENSIONS:
                        candidates.append((_image_score(str(path.relative_to(root))), path))
                    elif target.get("engine") == "renpy" and suffix == ".rpa":
                        archives.append(path)
                    elif target.get("engine") == "renpy" and suffix in _RENPY_SOURCE_EXTENSIONS:
                        scripts.append(path)
                if examined > 6000:
                    break
        for path in archives:
            try:
                for score, resource in _rpa_artwork(path):
                    if Path(resource.name).suffix.lower() in _RENPY_SOURCE_EXTENSIONS:
                        scripts.append(resource)
                    else:
                        candidates.append((score, resource))
            except (OSError, ValueError, TypeError, EOFError, pickle.UnpicklingError, zlib.error):
                continue
        sources, remaining = [], 8 * 1024 * 1024
        # Read standard GUI definitions first, then custom screen/image aliases.
        scripts = [path for path in scripts if not re.search(r"(?:^|[/\\])tl[/\\][^/\\]+[/\\]", _resource_name(path))]
        scripts.sort(key=lambda path: (Path(_resource_name(path)).stem not in {"gui", "screens"}, str(path)))
        for path in scripts[:128]:
            try:
                with path.open("rb") as handle:
                    data = handle.read(min(2 * 1024 * 1024, remaining) + 1)
                if len(data) > min(2 * 1024 * 1024, remaining):
                    continue
                sources.append(data.decode("utf-8-sig", errors="replace"))
                remaining -= len(data)
                if remaining <= 0:
                    break
            except (OSError, ValueError, TypeError):
                continue
        menu_references, logos, side_masks = _renpy_title_references(sources)
        references = {name: 500 - min(index, 100) for index, name in enumerate(menu_references)}
        known_loose = {path for _, path in candidates if isinstance(path, Path)}
        for name in menu_references[:128]:
            for root in roots:
                if root:
                    path = _local_artwork(root, name)
                    if path:
                        if path not in known_loose:
                            candidates.append((_image_score(name), path))
                            known_loose.add(path)
                        break
        ranked, referenced_assets = [], {}
        for score, path in candidates:
            if score <= -1000:
                journal.emit("library", "cover.rejected", level="DEBUG", resource=_resource_name(path), score=score, reason="excluded_resource_name")
                continue
            name = _resource_name(path).replace("\\", "/").casefold()
            if Path(name).stem == "icon":
                continue
            # Loose files have absolute names; references are relative to game/.
            names = [name]
            if name.startswith("images/"):
                names.append(str(Path(name[7:]).with_suffix("")).replace("\\", "/").replace("/", " "))
            if not isinstance(path, (_RpaResource, _ArchiveArtwork)):
                loose_path = path.path if isinstance(path, _RpgMakerImage) else path
                for root in roots:
                    if root and loose_path.is_relative_to(root):
                        names.append(loose_path.relative_to(root).as_posix().casefold())
            priority = max((references.get(alias, 0) for alias in names), default=0)
            for alias in names:
                if alias in references:
                    referenced_assets.setdefault(alias, path)
            if Path(name).suffix in _VIDEO_EXTENSIONS and not priority and score < 100:
                continue
            if any(alias in side_masks for alias in names):
                path = _SideMaskVideo(path)
            ranked.append((max(score, priority) if priority else score, path))
        background = next((name for name in menu_references if name not in logos and name in referenced_assets
                           and Path(_resource_name(referenced_assets[name])).suffix.lower() in IMAGE_EXTENSIONS), None)
        if background:
            for logo in logos:
                if logo in referenced_assets:
                    ranked.append((references[background] + 1, _MenuArtwork(
                        referenced_assets[background], referenced_assets[logo], title=True,
                    )))
        return sorted(ranked, key=lambda item: (-item[0], str(item[1])))[:96]

    def iter_local_artwork(self, target):
        from PIL import Image
        ranked = []
        candidates = self._candidates(target)
        presplashes = {path for _, path in candidates if isinstance(path, Path)
                      and target.get("engine") == "renpy" and path.parent == Path(target["content_dir"])
                      and path.stem.casefold() in {"presplash", "presplash_foreground", "presplash_background"}}
        presplash_area = presplash_priority = 0
        full_size_titles = []
        for score, path in list(candidates):
            name = Path(_resource_name(path))
            if score < 400 or name.stem.casefold() not in {"bg", "background"}:
                continue
            for front_score, front in candidates:
                front_name = Path(_resource_name(front))
                if front_score >= 400 and front_name.parent == name.parent and front_name.stem.casefold() in {"fg", "foreground"}:
                    candidates = [*candidates, (score + 1, _MenuArtwork(path, front))]
                    break
        for score, path in candidates:
            name = Path(_resource_name(path))
            if name.suffix.lower() in _VIDEO_EXTENSIONS:
                ranked.append((score + 35, path, False))
                continue
            try:
                if isinstance(path, _ArchiveArtwork):
                    width, height = path.size
                else:
                    with path.open("rb") as handle, Image.open(handle) as image:
                        width, height = image.size
                if min(width, height) < 96 or width * height > 40_000_000:
                    journal.emit("library", "cover.rejected", level="DEBUG", resource=_resource_name(path), width=width, height=height, reason="dimensions")
                    continue
                score += 20 if width >= 480 and height >= 240 else 0
                score += 15 if 1.25 <= width / height <= 2.5 else 0
                ranked.append((score, path, width < 640 or height < 360))
                journal.emit("library", "cover.candidate", level="DEBUG", resource=_resource_name(path), width=width, height=height, score=score)
                if isinstance(path, Path) and path in presplashes:
                    presplash_area = max(presplash_area, width * height)
                    presplash_priority = max(presplash_priority, score)
                elif (name.stem.casefold() in {"main_menu", "mainmenu", "title"}
                      and width >= _ARTWORK_SAMPLE_SIZE[0] and height >= _ARTWORK_SAMPLE_SIZE[1] and 1.25 <= width / height <= 2.5):
                    full_size_titles.append((len(ranked) - 1, width * height))
            except (OSError, ValueError, TypeError, Image.DecompressionBombError) as error:
                journal.emit("library", "cover.rejected", level="DEBUG", resource=_resource_name(path), reason="unreadable", error_code=type(error).__name__)
                continue
        # A small loading illustration must not replace a much clearer, full-size
        # title picture. Blurred/blank/transparent titles still fail the checks
        # below, leaving the launch art ahead of rotating menu scenes.
        if presplash_area:
            for index, area in full_size_titles:
                if area >= presplash_area * 2:
                    score, path, undersized = ranked[index]
                    ranked[index] = (max(score, presplash_priority + 1), path, undersized)
        deferred = []
        for score, path, undersized in sorted(ranked, key=lambda item: (-item[0], str(item[1]))):
            # Decode quality candidates only until a usable cover is found;
            # header inspection above does not decode every full-size asset.
            if score >= 100 and Path(_resource_name(path)).suffix.lower() not in _VIDEO_EXTENSIONS:
                try:
                    with path.open("rb") as handle, Image.open(handle) as image:
                        image.draft("RGB", (640, 360))
                        image.thumbnail((640, 360), Image.Resampling.LANCZOS)
                        _check_artwork(image, title=isinstance(path, _MenuArtwork) and path.title)
                        fine, broad = _artwork_detail(image)
                except (OSError, ValueError, TypeError, Image.DecompressionBombError) as error:
                    reason = str(error) if type(error) is ValueError else type(error).__name__
                    journal.emit("library", "cover.rejected", level="DEBUG", resource=_resource_name(path), reason=reason, error_code=type(error).__name__)
                    continue
                if undersized or (fine < .25 and fine < broad / 8):
                    journal.emit("library", "cover.deferred", level="DEBUG", resource=_resource_name(path), reason="thumbnail" if undersized else "blurred", fine=fine, broad=broad)
                    deferred.append(path)
                    continue
            # Small thumbnails and deliberately blurred menu art remain better
            # fallbacks than arbitrary scenes. Prefer adequate, clear title art.
            if score < 100 and deferred:
                yield from deferred
                deferred.clear()
            yield path
        yield from deferred

    def save_cover(self, game_id, path, *, automatic=False, legacy=False):
        """Cache the selected source without resizing or recompressing it."""
        from PIL import Image, ImageOps
        is_video = Path(_resource_name(path)).suffix.lower() in _VIDEO_EXTENSIONS
        with ExitStack() as stack:
            if is_video:
                image = stack.enter_context(_video_frame(path))
                output = BytesIO()
                image.save(output, "PNG")
                original_bytes = output.getvalue()
            else:
                handle = stack.enter_context(path.open("rb"))
                original_bytes = handle.read(_MAX_ARCHIVE_RESOURCE + 1)
                if len(original_bytes) > _MAX_ARCHIVE_RESOURCE:
                    raise ValueError(str(tr("library.image_too_large")))
                handle.seek(0)
                image = stack.enter_context(Image.open(handle))
            if image.width * image.height > 40_000_000:
                raise ValueError(str(tr("library.image_too_large")))
            suffix = ".png" if is_video else IMAGE_SUFFIXES.get(image.format)
            if not suffix:
                raise ValueError(str(tr("library.invalid_image")))
            original_size = image.size
            image.load()
            if automatic:
                sample = ImageOps.exif_transpose(image)
                sample.thumbnail(_ARTWORK_SAMPLE_SIZE, Image.Resampling.LANCZOS)
                _check_artwork(sample, title=isinstance(path, _MenuArtwork) and path.title)
        with self.cover_lock(game_id), self.artwork.lock:
            stored = self.artwork.put(original_bytes, suffix)
            with self.cache.transaction() as conn:
                previous = self.artwork.bind_cover(conn, game_id, stored, legacy=legacy)
            if previous != stored:
                self.artwork.prune((previous,))
            self._clear_legacy_cover(game_id)
            self._no_cover.discard(game_id)
        journal.emit("library", "cover.selected", game_id=game_id, resource=_resource_name(path), width=original_size[0], height=original_size[1], automatic=automatic)

    def _create_auto_cover(self, game_id, target):
        started = time.monotonic()
        journal.emit("library", "cover.started", game_id=game_id)
        for candidate in self.iter_local_artwork(target):
            try:
                if not self.auto_cover_filter(game_id, candidate):
                    continue
                self.save_cover(game_id, candidate, automatic=True)
                journal.emit("library", "cover.completed", game_id=game_id, found=True, duration_ms=round((time.monotonic()-started)*1000))
                return True
            except (OSError, ValueError) as error:
                journal.emit("library", "cover.rejected", level="DEBUG", resource=_resource_name(candidate), reason="decode_or_quality", error_code=type(error).__name__)
                continue
        journal.emit("library", "cover.completed", game_id=game_id, found=False, duration_ms=round((time.monotonic()-started)*1000))
        return False

    def _clear_legacy_cover(self, game_id):
        legacy = self._legacy_cover_path(game_id)
        if legacy.parent.resolve() != legacy.parent:
            return
        self.artwork._retire(legacy.with_suffix(".original"), (*legacy.parent.glob(legacy.stem + ".thumbnail*.png"), legacy))

    def ensure_cover(self, game_id):
        """Read the cached path. Discovery belongs to the media background job."""
        return self.cover_path(game_id)

    def prepare_cover(self, game_id):
        """Explicit local preparation for background jobs and manual refresh."""
        with self.cover_lock(game_id):
            target = self.cache.get_game_target(game_id)
            path, is_legacy = self._cover(game_id)
            if path.suffix == ".original" and path.is_file() and path.resolve() == path:
                self.save_cover(game_id, path)
                self._checked_covers.add(game_id)
                return self.cover_path(game_id)
            if not target and not path.is_file():
                return path
            if target and is_legacy and path.is_file() and game_id not in self._checked_covers:
                from PIL import Image
                with Image.open(path) as image:
                    marker = image.info.get("comment")
                    legacy = marker not in {_COVER_FORMAT, _COVER_TITLE_FORMAT}
                    try:
                        _check_artwork(image, title=marker == _COVER_TITLE_FORMAT)
                    except ValueError:
                        legacy = True
                if legacy:
                    with self.cache.connection() as conn:
                        custom = conn.execute("SELECT cover_custom FROM games WHERE game_id=?", (game_id,)).fetchone()[0]
                    if not custom:
                        self._create_auto_cover(game_id, target)
                if self.cover_path(game_id) == path and not self.artwork.is_original(path) and path.resolve() == path:
                    self.save_cover(game_id, path, legacy=True)
                self._checked_covers.add(game_id)
            path = self.cover_path(game_id)
            if target and not path.is_file() and game_id not in self._no_cover:
                if not self._create_auto_cover(game_id, target):
                    self._no_cover.add(game_id)
            return self.cover_path(game_id)

    def cover(self, game_id, width=0, height=0):
        # The store publishes complete originals by content hash. Discovery
        # may be waiting on a provider; only a concurrent retirement needs a retry.
        path = self.ensure_cover(game_id)
        try:
            return self._read_cover(path, width, height)
        except FileNotFoundError:
            return self._read_cover(self.ensure_cover(game_id), width, height)

    def _read_cover(self, path, width, height):
        from PIL import Image, ImageOps
        if not path.is_file():
            return {"data_url": ""}
        if width and height:
            size = self.artwork.cover_size(width, height)
            _, data = self.artwork.thumbnail(path, cover_size=size)
            mime = "image/png"
            if size != (width, height):
                output = BytesIO()
                with Image.open(BytesIO(data)) as image:
                    ImageOps.fit(image, (width, height), Image.Resampling.LANCZOS).save(output, "PNG")
                data = output.getvalue()
        else:
            with Image.open(path) as image:
                mime = Image.MIME[image.format]
            data = path.read_bytes()
        return {"data_url": f"data:{mime};base64," + base64.b64encode(data).decode("ascii")}

    def set_cover(self, game_id, path):
        with self.cover_lock(game_id):
            target = self.cache.get_game_target(game_id)
            if not target:
                raise ValueError(str(tr("library.path_missing")))
            if path:
                from PIL import Image
                if Path(path).suffix.lower() not in IMAGE_EXTENSIONS:
                    raise ValueError(str(tr("library.invalid_image")))
                try:
                    self.save_cover(game_id, Path(path))
                except (OSError, ValueError, Image.DecompressionBombError) as exc:
                    raise ValueError(str(tr("library.invalid_image"))) from exc
            elif not self._create_auto_cover(game_id, target):
                if not self.cover_path(game_id).is_file():
                    self._no_cover.add(game_id)
                return {"found": False}
            self._no_cover.discard(game_id)
            with self.cache.transaction() as conn:
                conn.execute("UPDATE games SET cover_version=?,cover_custom=? WHERE game_id=?",
                             (uuid.uuid4().hex, int(bool(path)), game_id))
            return {"found": True}

    def forget_cover(self, game_id):
        with self.cover_lock(game_id), self.artwork.lock:
            with self.cache.transaction() as conn:
                previous = self.artwork.bind_cover(conn, game_id, None)
            self.artwork.prune((previous,))
            self._clear_legacy_cover(game_id)
            self._no_cover.discard(game_id)
            self._checked_covers.discard(game_id)
