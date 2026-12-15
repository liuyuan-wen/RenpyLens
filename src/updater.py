# -*- coding: utf-8 -*-
"""Signed desktop updates and compatible manual GitHub release checks."""

from __future__ import annotations

from packaging.version import InvalidVersion, Version
from dataclasses import dataclass

import httpx

import contextlib
import hashlib
import json
import os
from pathlib import Path
import re
import socket
import threading
import time
from email.utils import parsedate_to_datetime
from urllib.parse import urljoin, urlsplit
from urllib.request import proxy_bypass_environment, getproxies_environment

from update_crypto import verify_signature, validate_trust
from update_manifest import checked_stat, json_bytes, read_json, validate_latest

OFFICIAL_REPO = 'liuyuan-wen/RenpyLens'


class UpdateError(RuntimeError):
    def __init__(self, reason):
        self.reason = reason
        super().__init__(reason)


class Cancellation:
    def __init__(self):
        self.event = threading.Event()
        self.lock = threading.Lock()
        self.closer = None

    def check(self):
        if self.event.is_set():
            raise UpdateError('cancelled')

    def cancel(self):
        self.event.set()
        with self.lock:
            closer = self.closer
        if closer:
            with contextlib.suppress(OSError, RuntimeError):
                closer()

    def bind(self, closer):
        with self.lock:
            self.closer = closer
        self.check()

    def wait(self, seconds):
        if self.event.wait(seconds):
            raise UpdateError('cancelled')


def production_trust():
    from application_paths import resource_path
    return read_json(resource_path('assets', 'update-trust.json').read_bytes())


def safe_url(url):
    if not isinstance(url, str) or not url.startswith('https://') or any(ord(c) < 33 or c == '\\' for c in url):
        raise UpdateError('unsafe_url')
    parsed = urlsplit(url)
    if not parsed.hostname or parsed.username is not None or parsed.password is not None or parsed.fragment:
        raise UpdateError('unsafe_url')
    return url


def windows_proxy(url):
    """Read the active user's static/PAC settings without modifying system state."""
    if os.name != 'nt':
        return None
    import ctypes as c
    from ctypes import wintypes as w
    class Config(c.Structure):
        _fields_ = [('auto', w.BOOL), ('pac', c.c_void_p), ('proxy', c.c_void_p), ('bypass', c.c_void_p)]
    class Options(c.Structure):
        _fields_ = [('flags', w.DWORD), ('detect', w.DWORD), ('url', w.LPCWSTR), ('reserved', c.c_void_p),
                    ('reserved_flags', w.DWORD), ('autologon', w.BOOL)]
    class Info(c.Structure):
        _fields_ = [('access', w.DWORD), ('proxy', c.c_void_p), ('bypass', c.c_void_p)]
    api = c.WinDLL('winhttp', use_last_error=True)
    api.WinHttpOpen.restype = c.c_void_p
    api.WinHttpOpen.argtypes = [w.LPCWSTR, w.DWORD, w.LPCWSTR, w.LPCWSTR, w.DWORD]
    api.WinHttpCloseHandle.argtypes = [c.c_void_p]
    api.WinHttpSetTimeouts.argtypes = [c.c_void_p, c.c_int, c.c_int, c.c_int, c.c_int]
    api.WinHttpGetProxyForUrl.argtypes = [c.c_void_p, w.LPCWSTR, c.POINTER(Options), c.POINTER(Info)]
    config = Config()
    if not api.WinHttpGetIEProxyConfigForCurrentUser(c.byref(config)):
        return None
    free = c.windll.kernel32.GlobalFree
    free.argtypes = [c.c_void_p]
    def text(pointer):
        return c.wstring_at(pointer) if pointer else ''
    try:
        proxy, bypass = text(config.proxy), text(config.bypass)
        if config.pac or config.auto:
            session = api.WinHttpOpen('RenpyLens-Updater', 1, None, None, 0)
            if not session:
                raise UpdateError('proxy_error')
            info = Info()
            try:
                api.WinHttpSetTimeouts(session, 2000, 8000, 8000, 8000)
                options = Options((2 if config.pac else 0) | (1 if config.auto else 0), 3,
                                  text(config.pac) or None, None, 0, False)
                if api.WinHttpGetProxyForUrl(session, url, c.byref(options), c.byref(info)):
                    proxy, bypass = text(info.proxy), text(info.bypass)
                    if info.access == 1:
                        return None
                elif config.pac:
                    raise UpdateError('proxy_error')
            finally:
                for pointer in (info.proxy, info.bypass):
                    if pointer: free(pointer)
                api.WinHttpCloseHandle(session)
        host = urlsplit(url).hostname
        import fnmatch
        for rule in bypass.split(';'):
            if rule and (rule == '<local>' and '.' not in host or fnmatch.fnmatch(host.lower(), rule.lower())):
                return None
        choices = dict(part.split('=', 1) for part in proxy.split(';') if '=' in part)
        selected = choices.get('https', '') if choices else proxy.split(';')[0]
        if not selected:
            return None
        return selected if '://' in selected else 'http://' + selected
    finally:
        for pointer in (config.pac, config.proxy, config.bypass):
            if pointer: free(pointer)


def proxy_for_url(url, environ=None):
    environ = os.environ if environ is None else environ
    explicit = environ.get('RENPYLENS_UPDATE_PROXY')
    if explicit:
        return None if explicit.lower() == 'direct' else explicit
    proxies = getproxies_environment() if environ is os.environ else {
        key[:-6].lower(): value for key, value in environ.items() if key.lower().endswith('_proxy')}
    if proxy_bypass_environment(urlsplit(url).hostname, proxies):
        return None
    selected = proxies.get('https') or proxies.get('all')
    return selected if selected else windows_proxy(url)


def _abort_response(response):
    stream = response.extensions.get('network_stream')
    if stream:
        sock = stream.get_extra_info('socket')
        if sock:
            with contextlib.suppress(OSError):
                sock.shutdown(socket.SHUT_RDWR)
    response.close()


@contextlib.contextmanager
def request_stream(url, *, allowed, headers=None, cancel=None, client_factory=None):
    cancel = cancel or Cancellation()
    if url not in allowed:
        raise UpdateError('unauthorized_url')
    safe_url(url)
    factory = client_factory or httpx.Client
    for _ in range(6):
        cancel.check()
        # Only these headers may cross an HTTPS redirect. No origin credentials are copied.
        outgoing = {'User-Agent': 'RenpyLens-Updater', 'Accept-Encoding': 'identity'}
        for name in ('Range', 'If-Range', 'Accept'):
            if headers and name in headers:
                outgoing[name] = headers[name]
        with factory(timeout=httpx.Timeout(20, connect=8, write=8, pool=8), trust_env=False,
                     follow_redirects=False, proxy=proxy_for_url(url)) as client:
            cancel.bind(client.close)
            with client.stream('GET', url, headers=outgoing) as response:
                cancel.bind(lambda: _abort_response(response))
                try:
                    if response.is_redirect:
                        target = response.headers.get('location')
                        if not target:
                            raise UpdateError('unsafe_url')
                        url = safe_url(urljoin(url, target))
                        continue
                    if response.headers.get('content-encoding', 'identity') != 'identity':
                        raise UpdateError('content_encoding')
                    yield response
                    return
                finally:
                    cancel.bind(None)
    raise UpdateError('redirect_limit')


def _metadata(url, cancel, client_factory):
    try:
        with request_stream(url, allowed={url}, cancel=cancel, client_factory=client_factory) as response:
            response.raise_for_status()
            raw = bytearray()
            for chunk in response.iter_raw():
                cancel.check()
                raw.extend(chunk)
                if len(raw) > 16 * 1024 * 1024:
                    raise UpdateError('metadata_too_large')
            return bytes(raw)
    except httpx.HTTPError as error:
        cancel.check()
        raise UpdateError('network_error') from error


def fetch_signed_latest(*, trust=None, cancel=None, client_factory=None):
    cancel = cancel or Cancellation()
    trust = production_trust() if trust is None else trust
    if not validate_trust(trust):
        raise UpdateError('untrusted_release')
    raw = _metadata(f'{GITHUB_API_BASE}/repos/{OFFICIAL_REPO}/releases/latest', cancel, client_factory)
    release = read_json(raw)
    if not isinstance(release, dict) or not isinstance(release.get('assets'), list):
        raise UpdateError('invalid_release')
    tag = release.get('tag_name')
    if release.get('draft') or release.get('prerelease'):
        raise UpdateError('release_mismatch')
    assets = {}
    for name in ('latest.json', 'latest.json.sig'):
        found = [item for item in release['assets'] if isinstance(item, dict) and item.get('name') == name]
        expected = f'https://github.com/{OFFICIAL_REPO}/releases/download/{tag}/{name}'
        if len(found) != 1 or found[0].get('browser_download_url') != expected:
            raise UpdateError('manual_release')
        assets[name] = _metadata(expected, cancel, client_factory)
    try:
        verify_signature('latest', assets['latest.json'], assets['latest.json.sig'], trust)
    except ValueError as error:
        raise UpdateError('signature_invalid') from error
    latest = validate_latest(read_json(assets['latest.json']))
    if latest['version'] != tag:
        raise UpdateError('release_mismatch')
    return {'latest': latest, 'raw': assets['latest.json'], 'signature': assets['latest.json.sig']}


def cache_root():
    return Path(os.environ.get('LOCALAPPDATA', Path.home()/'AppData/Local'))/'RenpyLens/updates/downloads'


def safe_directory(path):
    path = Path(path).absolute()
    for part in reversed([path, *path.parents]):
        if not part.exists():
            part.mkdir()
        checked_stat(part)
        if not part.is_dir():
            raise UpdateError('unsafe_path')
    return path


@contextlib.contextmanager
def download_lock(directory):
    directory = safe_directory(directory)
    path = directory/'download.lock'
    if path.exists(): checked_stat(path)
    with path.open('a+b') as stream:
        import msvcrt
        if not stream.tell(): stream.write(b'1'); stream.flush()
        stream.seek(0)
        try:
            msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
        except OSError as error:
            raise UpdateError('download_busy') from error
        try:
            yield directory
        finally:
            stream.seek(0)
            msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)


def _atomic_json(path, value):
    temporary = path.with_suffix(path.suffix + '.next')
    for item in (path, temporary):
        if item.exists(): checked_stat(item)
    with temporary.open('wb') as stream:
        stream.write(json_bytes(value)); stream.flush(); os.fsync(stream.fileno())
    temporary.replace(path)


def _archive_matches(path, package, cancel):
    if not path.exists(): return False
    checked_stat(path)
    if path.stat().st_size != package['size']: return False
    digest = hashlib.sha256()
    with path.open('rb') as stream:
        for chunk in iter(lambda: stream.read(65536), b''):
            cancel.check(); digest.update(chunk)
    return digest.hexdigest() == package['sha256']


def retire_archive(path, package):
    """Retire a verified download once its independent staged payload is ready."""
    path = Path(path)
    if (path.name != 'archive.zip' or path.parent.name != package['sha256'] or
            not re.fullmatch(r'[0-9a-f]{64}', package['sha256'])):
        return False
    if not path.parent.exists(): return True
    allowed = {'archive.zip', 'archive.part', 'resume.json', 'resume.json.next', 'download.lock'}
    with download_lock(path.parent):
        files = list(path.parent.iterdir())
        for file in files:
            checked_stat(file)
            if file.name not in allowed or not file.is_file(): raise UpdateError('unsafe_path')
        if path.exists() and not _archive_matches(path, package, Cancellation()):
            raise UpdateError('package_hash_mismatch')
        for file in files:
            if file.name != 'download.lock': file.unlink()
    # Keep the shared lock inode stable for other instances waiting on it.
    return True


def retry_delay(value, attempt):
    if value:
        try:
            seconds = float(value) if value.isdigit() else parsedate_to_datetime(value).timestamp() - time.time()
            return max(0, min(seconds, 30))
        except (ValueError, TypeError, OverflowError):
            pass
    return 0.5 * (2 ** attempt)


def download_archive(package, *, cancel=None, progress=None, root=None, client_factory=None):
    cancel = cancel or Cancellation()
    progress = progress or (lambda *_: None)
    directory = (Path(root) if root is not None else cache_root())/package['sha256']
    with download_lock(directory):
        complete, partial, sidecar = directory/'archive.zip', directory/'archive.part', directory/'resume.json'
        if _archive_matches(complete, package, cancel): return complete
        for file in (partial, sidecar, complete):
            if file.exists(): checked_stat(file)
        state = read_json(sidecar.read_bytes()) if sidecar.exists() else {}
        for attempt in range(3):
            cancel.check()
            url = package['urls'][min(attempt // 2, len(package['urls']) - 1)]
            safe_url(url)
            identity = {'sha256':package['sha256'], 'size':package['size'], 'url':url}
            if any(state.get(k) != v for k,v in identity.items()):
                if partial.exists(): partial.unlink()
                state = identity
            offset = partial.stat().st_size if partial.exists() else 0
            if offset > package['size']:
                partial.unlink(); offset = 0
            headers = {}
            if offset:
                headers['Range'] = f'bytes={offset}-'
                if state.get('etag') and not state['etag'].startswith('W/'):
                    headers['If-Range'] = state['etag']
            retry_after = None
            try:
                with request_stream(url, allowed=set(package['urls']), headers=headers, cancel=cancel,
                                    client_factory=client_factory) as response:
                    if response.status_code == 429 or response.status_code >= 500:
                        retry_after = response.headers.get('retry-after')
                        raise UpdateError('retryable_http')
                    if response.status_code == 416:
                        if offset == package['size'] and _archive_matches(partial, package, cancel):
                            partial.replace(complete); return complete
                        if partial.exists(): partial.unlink()
                        raise UpdateError('range_mismatch')
                    response.raise_for_status()
                    etag = response.headers.get('etag')
                    if response.status_code == 206:
                        match = re.fullmatch(r'bytes (\d+)-(\d+)/(\d+)', response.headers.get('content-range', ''))
                        if (not match or int(match[1]) != offset or int(match[3]) != package['size'] or
                                int(match[2]) != package['size'] - 1 or
                                state.get('etag') and etag and state['etag'] != etag):
                            if partial.exists(): partial.unlink()
                            raise UpdateError('range_mismatch')
                    elif response.status_code == 200:
                        offset = 0
                    else:
                        raise UpdateError('unexpected_http')
                    state = {**identity, 'etag':etag if etag and not etag.startswith('W/') else None}
                    _atomic_json(sidecar, state)
                    expected = package['size'] - offset
                    length = response.headers.get('content-length')
                    if length is not None and (not length.isascii() or not length.isdigit() or int(length) != expected):
                        raise UpdateError('range_mismatch')
                    with partial.open('ab' if offset else 'wb') as stream:
                        count = offset
                        for chunk in response.iter_raw():
                            cancel.check()
                            if count + len(chunk) > package['size']:
                                raise UpdateError('oversized_download')
                            stream.write(chunk); count += len(chunk); progress(count, package['size'])
                        stream.flush(); os.fsync(stream.fileno())
                    if count != package['size']:
                        raise UpdateError('incomplete_download')
                    if not _archive_matches(partial, package, cancel):
                        partial.unlink()
                        raise UpdateError('package_hash_mismatch')
                    partial.replace(complete)
                    return complete
            except (httpx.HTTPError, OSError, UpdateError) as error:
                cancel.check()
                if isinstance(error, UpdateError) and error.reason in ('package_hash_mismatch','oversized_download','unsafe_url','redirect_limit','content_encoding'):
                    raise
                if attempt == 2:
                    raise UpdateError(error.reason if isinstance(error, UpdateError) else 'network_error') from error
                cancel.wait(retry_delay(retry_after, attempt))
    raise UpdateError('network_error')


def verify_and_stage(archive_path, release, install_dir, kind, transaction_id, *, trust=None,
                     cancel=None, progress=None, staging=None):
    import uuid
    import zipfile
    from update_archive import verify_archive, package_members
    from update_manifest import MANIFEST, METADATA, is_runtime_dependency
    cancel = cancel or Cancellation()
    trust = production_trust() if trust is None else trust
    progress = progress or (lambda *_: None)
    if str(uuid.UUID(transaction_id)) != transaction_id:
        raise UpdateError('invalid_transaction')
    latest = release['latest']
    verify_signature('latest', release['raw'], release['signature'], trust)
    if read_json(release['raw']) != latest:
        raise UpdateError('release_mismatch')
    manifest = verify_archive(archive_path, latest, kind, trust, cancel=cancel)
    if staging: staging()
    records = {item['path']:item for item in manifest['files']}
    required = {'RenpyLens.exe', 'renpylens-updater.exe', 'runtime/RenpyLensRuntime.exe',
                'WebView2Loader.dll', 'runtime/_internal/PyQt5/Qt5/plugins/platforms/qwindows.dll'}
    if not required.issubset(records):
        raise UpdateError('incomplete_payload')
    install_dir = Path(install_dir).absolute()
    if any((parent/'.git').exists() for parent in (install_dir, *install_dir.parents)):
        raise UpdateError('source_mode')
    safe_directory(install_dir)
    parent = safe_directory(install_dir/'.update-stage')
    stage = parent/transaction_id
    stage.mkdir()  # An existing or linked transaction is never reused.
    payload = stage/'payload'
    payload.mkdir()
    owned = []
    try:
        prefix = latest['archive_root'] + '/'
        with zipfile.ZipFile(archive_path) as archive:
            members = package_members(manifest, kind)
            for index, name in enumerate(members):
                cancel.check()
                destination = payload/name
                safe_directory(destination.parent)
                digest = hashlib.sha256()
                count = 0
                limit = records[name]['size'] if name in records else 16 * 1024 * 1024
                with archive.open(prefix + name) as source, destination.open('xb') as target:
                    owned.append(destination)
                    for chunk in iter(lambda: source.read(65536), b''):
                        cancel.check()
                        count += len(chunk)
                        if count > limit:
                            raise UpdateError('oversized_archive')
                        digest.update(chunk); target.write(chunk)
                    target.flush(); os.fsync(target.fileno())
                if name in records and (count != limit or digest.hexdigest() != records[name]['sha256']):
                    raise UpdateError('package_hash_mismatch')
                progress(index + 1, len(members))
        raw = (payload/MANIFEST).read_bytes()
        if hashlib.sha256(raw).hexdigest() != latest['manifest_sha256']:
            raise UpdateError('manifest_hash_mismatch')
        verify_signature('manifest', raw, (payload/(MANIFEST + '.sig')).read_bytes(), trust)
        for name, content in (('latest.json', release['raw']), ('latest.json.sig', release['signature'])):
            path = stage/name
            with path.open('xb') as stream:
                owned.append(path); stream.write(content); stream.flush(); os.fsync(stream.fileno())
        return stage
    except BaseException:
        for path in reversed(owned):
            checked_stat(path); path.unlink()
        # Only empty directories created inside this exclusive stage are eligible.
        for path in sorted(stage.rglob('*'), key=lambda p: len(p.parts), reverse=True):
            checked_stat(path)
            if path.is_dir(): path.rmdir()
        stage.rmdir()
        raise


def discard_stage(stage, trust):
    """Remove a verified private stage, preserving any unrecognized content."""
    from update_archive import package_members
    from update_manifest import MANIFEST, validate_manifest
    stage = Path(stage)
    if stage.parent.name != '.update-stage': raise UpdateError('unsafe_path')
    checked_stat(stage); checked_stat(stage.parent)
    checked_stat(stage/'payload')
    for name in (MANIFEST,MANIFEST+'.sig'): checked_stat(stage/'payload'/name)
    raw = (stage/'payload'/MANIFEST).read_bytes()
    verify_signature('manifest',raw,(stage/'payload'/(MANIFEST+'.sig')).read_bytes(),trust)
    manifest = validate_manifest(read_json(raw))
    expected = set('payload/'+item['path'] for item in manifest['files'])
    expected.update({'payload/'+MANIFEST,'payload/'+MANIFEST+'.sig','latest.json','latest.json.sig'})
    present = set()
    directories = []
    for directory,folders,files in os.walk(stage,followlinks=False):
        for name in folders:
            path=Path(directory,name);checked_stat(path);directories.append(path)
        for name in files:
            path=Path(directory,name);checked_stat(path);present.add(path.relative_to(stage).as_posix())
    if not present.issubset(expected): raise UpdateError('unsafe_path')
    allowed_dirs={str(Path(name).parent).replace('\\','/') for name in expected}
    allowed_dirs.update('/'.join(name.split('/')[:i]) for name in expected for i in range(1,len(name.split('/'))))
    if any(path.relative_to(stage).as_posix() not in allowed_dirs for path in directories): raise UpdateError('unsafe_path')
    for name in present: (stage/name).unlink()
    for path in sorted(directories,key=lambda p:len(p.parts),reverse=True): path.rmdir()
    stage.rmdir()


GITHUB_API_BASE = "https://api.github.com"


@dataclass
class ReleaseInfo:
    tag_name: str
    html_url: str
    body: str
    published_at: str


def is_newer_version(latest: str, current: str) -> bool:
    try:
        return Version(latest) > Version(current)
    except InvalidVersion:
        return False


def fetch_latest_release(repo: str, timeout_sec: float = 8.0) -> tuple[ReleaseInfo | None, str | None]:
    repo = str(repo or "").strip().strip("/")
    if not repo or "/" not in repo:
        return None, "Invalid GitHub repo. Expected format: owner/repo"

    url = f"{GITHUB_API_BASE}/repos/{repo}/releases/latest"
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "RenpyLens-Updater",
    }

    try:
        with httpx.Client(timeout=timeout_sec, follow_redirects=True) as client:
            resp = client.get(url, headers=headers)
            resp.raise_for_status()
            data = resp.json()
    except httpx.TimeoutException:
        return None, "TIMEOUT: Failed to fetch latest release from GitHub"
    except httpx.NetworkError as e:
        return None, f"NETWORK: Failed to fetch latest release from GitHub: {e}"
    except Exception as e:
        return None, f"Failed to fetch latest release: {e}"

    tag_name = str(data.get("tag_name", "") or "")
    html_url = str(data.get("html_url", "") or "")
    body = str(data.get("body", "") or "")
    published_at = str(data.get("published_at", "") or "")

    if not tag_name:
        return None, "Latest release does not contain tag_name"
    if not html_url:
        return None, "Latest release does not contain html_url"

    return ReleaseInfo(
        tag_name=tag_name,
        html_url=html_url,
        body=body,
        published_at=published_at,
    ), None
