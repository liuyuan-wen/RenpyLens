"""Online artwork providers and their shared, bounded HTTP transport. No GUI."""
from __future__ import annotations

from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
import re
import threading
import time
import unicodedata
from html import unescape
from html.parser import HTMLParser
from urllib.parse import quote, urlparse

import httpx

from core import logging as journal

MAX_IMAGE_BYTES = 64 * 1024 * 1024


def plain_description(value):
    class Text(HTMLParser):
        def __init__(self):
            super().__init__()
            self.parts, self.hidden = [], 0
        def handle_starttag(self, tag, attrs):
            if tag in {'script', 'style'}:
                self.hidden += 1
            elif tag in {'br', 'p', 'div', 'li'}:
                self.parts.append('\n')
        def handle_endtag(self, tag):
            if tag in {'script', 'style'}:
                self.hidden = max(0, self.hidden - 1)
            elif tag in {'p', 'div', 'li'}:
                self.parts.append('\n')
        def handle_data(self, data):
            if not self.hidden:
                self.parts.append(data)
    parser = Text()
    parser.feed(str(value or ''))
    text = unescape(''.join(parser.parts))
    text = re.sub(r'\[/?(?:b|i|u|s|quote|spoiler|url)(?:=[^\]]*)?\]', '', text, flags=re.I)
    return re.sub(r'\n\s*\n\s*\n+', '\n\n', text).strip()


class MediaCancelled(Exception):
    pass


class MediaDeferred(Exception):
    def __init__(self, retry_at):
        self.retry_at = retry_at
        super().__init__("Service is cooling down; try again later")


def _title_query(value):
    value = unicodedata.normalize("NFKC", value).replace("_", " ")
    value = re.sub(r"(?<=[a-z0-9])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", value)
    value = re.sub(r"\bv\d+(?:\.\d+)+\b", "", value, flags=re.I)
    # Installation names may append a dotted version without a 'v' or space.
    version = re.search(r"(?<![\d.])\d+(?:\.\d+)+\s*$", value)
    if version and re.search(r"[^\W\d_]", value[:version.start()]):
        value = value[:version.start()].rstrip(" .-")
    value = re.sub(r"(?<=[^\W\d_])(?=\d)|(?<=\d)(?=[^\W\d_])", " ", value)
    return " ".join(value.split())


def title_search_queries(value):
    value = value.strip()
    if re.match(r"https?://", value, flags=re.I):
        return [value]
    return list(dict.fromkeys([value, _title_query(value)]))


def normalized_title(value):
    # Keep edition words and sequel/chapter numbers when removing versions.
    return " ".join(re.findall(r"\w+", _title_query(value).casefold()))


def edition_signature(value):
    tokens = normalized_title(value).split()
    signature = {token for token in tokens if token.isdecimal() or token in {
        "demo", "trial", "prologue", "epilogue", "chapter", "episode",
        "ii", "iii", "iv", "vi", "vii", "viii", "ix", "体験版", "试玩版", "序章",
    }}
    pluses = unicodedata.normalize("NFKC", value).count("+")
    if pluses:
        signature.add("+" * pluses)
    return signature


def external_id(provider, value):
    value = value.strip()
    if provider == "vndb":
        match = re.fullmatch(r"(?:https://(?:www\.)?vndb\.org/)?(v\d+)/?", value)
    else:
        match = re.fullmatch(r"(?:https://store\.steampowered\.com/app/)?(\d+)(?:/[^?]*)?(?:\?.*)?", value)
    return match.group(1) if match else ""


class MediaHttp:
    def __init__(self, *, transport=None):
        self.transport = transport
        self.stopped = threading.Event()
        self._slots = threading.BoundedSemaphore(2)
        self._lock = threading.Lock()
        self._next_vndb = 0
        self._cooldown = {}
        self._client = None
        self._client_transport = None
        self._active = 0

    def check(self, check):
        if self.stopped.is_set():
            raise MediaCancelled()
        check()

    def wait(self, seconds, check):
        deadline = time.monotonic() + seconds
        while time.monotonic() < deadline:
            self.check(check)
            self.stopped.wait(min(.1, max(0, deadline - time.monotonic())))
        self.check(check)

    def request(self, method, url, *, check=lambda: None, json=None, image=False):
        if urlparse(url).scheme != "https":
            raise ValueError("Image services require HTTPS")
        origin = urlparse(url).hostname
        while not self._slots.acquire(timeout=.1):
            self.check(check)
        client = None
        started = time.monotonic()
        try:
            self.check(check)
            with self._lock:
                if self._client and not self._active and self._client_transport is not self.transport:
                    self._client.close()
                    self._client = None
                if self._client is None:
                    def https_only(request):
                        if request.url.scheme != 'https':
                            raise ValueError('Image services require HTTPS')
                    self._client = httpx.Client(timeout=20, follow_redirects=True, transport=self.transport,
                                                event_hooks={'request':[https_only]})
                    self._client_transport = self.transport
                client = self._client
                self._active += 1
            for attempt in range(3):
                self.check(check)
                with self._lock:
                    delay = max(0, self._cooldown.get(origin, 0) - time.time())
                    if delay > 5:
                        raise MediaDeferred(self._cooldown[origin])
                    if origin == "api.vndb.org":
                        delay = max(delay, self._next_vndb - time.monotonic())
                        self._next_vndb = time.monotonic() + delay + 1.6
                self.wait(delay, check)
                # Another in-flight request may have received 429 while this
                # request was waiting for its VNDB slot.
                while True:
                    with self._lock:
                        retry_at = self._cooldown.get(origin, 0)
                    delay = max(0, retry_at - time.time())
                    if delay > 5:
                        raise MediaDeferred(retry_at)
                    if not delay:
                        break
                    self.wait(delay, check)
                try:
                    journal.emit("network", "media.request", host=origin, attempt=attempt + 1, image=image)
                    with client.stream(method, url, json=json) as response:
                        if response.status_code == 429:
                            raw = response.headers.get("Retry-After", "3")
                            try:
                                delay = max(0, float(raw))
                            except ValueError:
                                try:
                                    delay = max(0, (parsedate_to_datetime(raw) - datetime.now(timezone.utc)).total_seconds())
                                except (TypeError, ValueError):
                                    delay = 3
                            with self._lock:
                                self._cooldown[origin] = max(self._cooldown.get(origin, 0), time.time() + delay)
                            if delay > 5:
                                raise MediaDeferred(time.time() + delay)
                        response.raise_for_status()
                        if image:
                            if int(response.headers.get("Content-Length", "0")) > MAX_IMAGE_BYTES:
                                raise ValueError("Image file is too large")
                            data = bytearray()
                            for chunk in response.iter_bytes():
                                self.check(check)
                                data.extend(chunk)
                                if len(data) > MAX_IMAGE_BYTES:
                                    raise ValueError("Image file is too large")
                            result = bytes(data)
                        else:
                            response.read()
                            result = response.json()
                    self.check(check)
                    journal.emit("network", "media.completed", host=origin, attempts=attempt + 1,
                                 image=image, bytes=len(result) if image else 0,
                                 duration_ms=round((time.monotonic() - started) * 1000))
                    return result
                except (httpx.TransportError, httpx.HTTPStatusError) as error:
                    retryable = not isinstance(error, httpx.HTTPStatusError) or error.response.status_code in {408, 429, 500, 502, 503, 504}
                    if not retryable or attempt == 2:
                        raise
                    self.wait(2 ** attempt, check)
            raise RuntimeError("Request did not complete")
        finally:
            with self._lock:
                if client is not None:
                    self._active -= 1
                if self.stopped.is_set() and not self._active and self._client:
                    self._client.close()
            self._slots.release()

    def close(self):
        self.stopped.set()
        with self._lock:
            if not self._active and self._client:
                self._client.close()


class VndbProvider:
    name = "vndb"

    def __init__(self, http):
        self.http = http

    def query(self, endpoint, filters, fields, check, **kwargs):
        return self.http.request("POST", "https://api.vndb.org/kana/" + endpoint, check=check,
                                 json={"filters": filters, "fields": fields, **kwargs})

    def search(self, query, check=lambda: None):
        identifier = external_id(self.name, query)
        filters = ["id", "=", identifier] if identifier else ["search", "=", query]
        rows = self.query("vn", filters, "title,alttitle,aliases,titles.title,developers.name", check, results=10)["results"]
        if rows or identifier:
            return [self.match(row) for row in rows]
        # Installation titles may name a release rather than the parent work.
        # Resolve that relation from VNDB instead of guessing which suffix to drop.
        releases = self.query("release", ["search", "=", query],
                              "title,alttitle,vns.id,vns.title,vns.alttitle,vns.aliases,vns.titles.title,vns.developers.name",
                              check, results=100)["results"]
        matches = {}
        for release in releases:
            for row in release["vns"]:
                match = matches.setdefault(row["id"], self.match(row))
                match["aliases"] = list(dict.fromkeys([
                    *match["aliases"], release["title"], release.get("alttitle") or "",
                ]))
        return list(matches.values())

    @staticmethod
    def match(row):
        return {"provider": "vndb", "external_id": row["id"], "title": row["title"],
                "aliases": list(dict.fromkeys([row.get("alttitle") or "", *row.get("aliases", []),
                                               *(item["title"] for item in row.get("titles", []))])),
                "developers": [item["name"] for item in row.get("developers", [])], "app_type": "game"}

    def from_steam(self, app_id, check):
        rows = self.query("release", ["extlink", "=", ["steam", app_id]],
                          "vns.id,vns.title,vns.alttitle,vns.aliases,vns.developers.name", check, results=100)["results"]
        matches = {row["id"]: self.match(row) for release in rows for row in release["vns"]}
        return list(matches.values())

    def fetch(self, identifier, check=lambda: None):
        fields = "title,alttitle,aliases,titles.title,developers.name,description,released,languages,tags.name,image{id,url,dims,thumbnail},screenshots{id,url,dims,thumbnail},extlinks{name,id}"
        rows = self.query("vn", ["id", "=", identifier], fields, check, results=1)["results"]
        if not rows:
            raise ValueError("VNDB entry not found")
        row, items = rows[0], []
        def add(image, kind, release=None):
            if not image:
                return
            items.append({"key": image["id"], "kind": kind, "url": image["url"],
                          "thumbnail_url": image.get("thumbnail", image["url"]),
                          "width": image["dims"][0], "height": image["dims"][1],
                          "label": (release or {}).get("title", row["title"]),
                          "releases": [release] if release else []})
        add(row.get("image"), "cover")
        for image in row.get("screenshots", []):
            add(image, "screenshot")
        page = 1
        while True:
            data = self.query("release", ["vn", "=", ["id", "=", identifier]],
                              "title,languages.lang,vns.id,vns.rtype,producers{name,publisher},images{id,url,dims,thumbnail,type,vn,photo},extlinks{name,id}",
                              check, results=100, page=page, sort="id")
            for release in data["results"]:
                kind = next((vn.get("rtype", "") for vn in release["vns"] if vn["id"] == identifier), "")
                info = {"id": release["id"], "title": release["title"], "type": kind,
                        "languages": [lang["lang"] for lang in release.get("languages", [])]}
                for image in release.get("images", []):
                    if image.get("type") in {"dig", "pkgfront"} and image.get("vn") in {None, identifier}:
                        add(image, "release_cover", info)
                row.setdefault("extlinks", []).extend(release.get("extlinks", []))
                row.setdefault('publishers', []).extend(p['name'] for p in release.get('producers', []) if p.get('publisher'))
            if not data.get("more") or not data["results"]:
                break
            page += 1
        links = [str(link["id"]) for link in row.get("extlinks", []) if link.get("name") == "steam"]
        match = self.match(row)
        match['metadata'] = {'description': plain_description(row.get('description', '')),
                             'developers': match['developers'], 'publishers': list(dict.fromkeys(row.get('publishers', []))),
                             'release_date': row.get('released', ''), 'languages': row.get('languages', []),
                             'genres': list(dict.fromkeys(tag['name'] for tag in row.get('tags', [])))}
        return match, items, list(dict.fromkeys(links))


class SteamProvider:
    name = "steam"

    def __init__(self, http):
        self.http = http

    def details(self, identifier, check):
        data = self.http.request("GET", "https://store.steampowered.com/api/appdetails?appids=" + identifier + "&l=english", check=check)
        item = data.get(identifier, {})
        if not item.get("success"):
            raise ValueError("Steam entry unavailable")
        return item["data"]

    @staticmethod
    def match(row):
        return {"provider": "steam", "external_id": str(row["steam_appid"]), "title": row["name"],
                "aliases": [], "developers": row.get("developers", []), "app_type": row.get("type", "")}

    def search(self, query, check=lambda: None):
        identifier = external_id(self.name, query)
        hits = ([{"appid": identifier}] if identifier else self.http.request(
            "GET", "https://steamcommunity.com/actions/SearchApps/" + quote(query, safe=""), check=check)[:5])
        result = []
        for hit in hits:
            try:
                item = self.details(str(hit["appid"]), check)
                if item.get("type") in {"game", "demo"}:
                    result.append(self.match(item))
            except (ValueError, httpx.HTTPStatusError):
                continue
        return result

    def fetch(self, identifier, check=lambda: None):
        row = self.details(identifier, check)
        if row.get("type") not in {"game", "demo"}:
            raise ValueError("Steam entry is not a game")
        items = []
        fields = ("header_image", "capsule_image")
        if not row.get("capsule_image"):
            fields += ("capsule_imagev5",)
        for field in fields:
            if row.get(field):
                items.append({"key": field, "kind": "cover", "url": row[field],
                              "label": row["name"], "releases": []})
        for image in row.get("screenshots", []):
            items.append({"key": "screenshot:" + str(image["id"]), "kind": "screenshot",
                          "url": image["path_full"], "thumbnail_url": image["path_thumbnail"],
                          "label": row["name"], "releases": []})
        match = self.match(row)
        languages = plain_description(row.get('supported_languages', '')).split('\n')[0]
        match['metadata'] = {'description': plain_description(row.get('short_description') or row.get('detailed_description', '')),
                             'developers': row.get('developers', []), 'publishers': row.get('publishers', []),
                             'release_date': row.get('release_date', {}).get('date', ''),
                             'genres': [g['description'] for g in row.get('genres', [])],
                             'languages': [name.strip().rstrip('*').strip() for name in languages.split(',') if name.strip()]}
        return match, items, []
