"""Pinned, cancellable resources and local game-font observations. No Qt."""
from contextlib import contextmanager
from copy import deepcopy
from io import BytesIO
from functools import lru_cache
import asyncio
import base64
import hashlib
import json
import os
from pathlib import Path
from statistics import median
import threading
import tempfile
import shutil
import struct
from urllib.parse import quote
from weakref import WeakValueDictionary
import zipfile
import httpx
from application_paths import application_data_dir, resource_path

_locks = WeakValueDictionary()
_guard = threading.Lock()
FONT_RESOURCE_LIMIT = 128 * 1024 * 1024
FONT_CHUNK_BYTES = 256 * 1024
FONT_CHUNK_ENCODED_BYTES = ((FONT_CHUNK_BYTES + 2) // 3) * 4


@lru_cache(maxsize=1)
def catalog():
    return json.loads(resource_path('assets','fonts','catalog.json').read_text(encoding='utf-8'))


def catalog_language(directory, value):
    tag = str(value).strip().casefold().replace('_', '-')
    for row in directory['languages']:
        if tag in (row['id'].casefold().replace('_', '-'), row['language'].casefold()):
            return row
    parts = tag.split('-')
    if not all(part.isascii() and part.isalnum() and 1 <= len(part) <= 8 for part in parts):
        raise ValueError('Unknown font catalog language: ' + str(value))
    key = parts[0]
    if key == 'zh' and ('hant' in parts or ('hans' not in parts and set(parts) & {'tw','hk','mo'})):
        key = 'zh_Hant'
    for row in directory['languages']:
        if row['id'] == key:
            return row
    raise ValueError('Unknown font catalog language: ' + str(value))


def language(value):
    return catalog_language(catalog(), value)


def required_characters(value):
    return resource_path('assets','fonts','coverage',language(value)['id']+'.txt').read_text(encoding='utf-8')


def digest(data):
    return hashlib.sha256(data).hexdigest()


class FontResourceError(ValueError):
    """Stable reason code for a received resource that cannot be prepared."""
    def __init__(self, code):
        super().__init__(code)
        self.code = code


class FontTransfer:
    """Assemble one bounded transfer on the font worker."""
    def __init__(self, transfer_id, deadline, attempt):
        self.transfer_id, self.deadline, self.attempt = transfer_id, deadline, attempt
        self.parts = {}
        self.received = 0
        self.total = self.face = None

    def clear(self):
        self.parts.clear()
        self.received = 0

    def add(self, message):
        offset, total, face = message.get('offset'), message.get('total'), message.get('face', 0)
        data = message.get('data', '')
        if (type(total) is not int or not 0 < total <= FONT_RESOURCE_LIMIT
                or type(offset) is not int or not 0 <= offset < total
                or type(face) is not int or face < 0
                or not isinstance(data, str) or not 0 < len(data) <= FONT_CHUNK_ENCODED_BYTES
                or self.total is not None and (total, face) != (self.total, self.face)):
            raise FontResourceError('invalid-font-chunk')
        try:
            chunk = base64.b64decode(data, validate=True)
        except ValueError as error:
            raise FontResourceError('invalid-font-chunk') from error
        if not chunk or offset + len(chunk) > total or len(chunk) > FONT_CHUNK_BYTES:
            raise FontResourceError('invalid-font-chunk')
        previous = self.parts.get(offset)
        if previous is not None:
            if previous != chunk:
                raise FontResourceError('invalid-font-chunk')
            return None
        if self.received + len(chunk) > total or len(self.parts) >= 1024:
            raise FontResourceError('invalid-font-chunk')
        self.total, self.face = total, face
        self.parts[offset] = chunk
        self.received += len(chunk)
        if self.received != total:
            return None
        cursor = 0
        parts = []
        for start, part in sorted(self.parts.items()):
            if start != cursor:
                raise FontResourceError('invalid-font-chunk')
            cursor += len(part)
            parts.append(part)
        self.clear()
        return b''.join(parts)


def normalize_sfnt(data):
    """Return SFNT bytes for a web font; preserve raw SFNT and collections."""
    if data[:4] not in (b'wOFF', b'wOF2'):
        return data
    from fontTools.ttLib import TTFont
    if data[:4] == b'wOF2':
        from fontTools.ttLib.woff2 import haveBrotli
        if not haveBrotli:
            raise FontResourceError('missing-woff2-decoder')
    try:
        with TTFont(BytesIO(data), recalcTimestamp=False) as font:
            output = BytesIO()
            font.flavor = None
            font.save(output)
            return output.getvalue()
    except Exception as error:
        raise FontResourceError('invalid-font-container') from error


def classify(metadata, policy=None):
    from renpylens_sdk.font_adaptation import FontPolicy
    return tuple((policy or FontPolicy()).call('classify',dict(catalog=catalog(),metadata=metadata)))


def _serif_outlines(data, face):
    """Look for terminal overhangs on two otherwise straight capitals."""
    from PIL import ImageFont
    try:
        font = ImageFont.truetype(BytesIO(data), size=160, index=face)
    except OSError:
        return False
    for letter in 'HI':
        pixels = font.getmask(letter, mode='L')
        width, height = pixels.size
        spans = []
        for y in range(height):
            ink = [x for x in range(width) if pixels[y*width+x] >= 80]
            if ink:
                spans.append(ink[-1] - ink[0] + 1)
        if len(spans) < 20:
            return False
        edge = len(spans) // 10
        middle = median(spans[edge*2:-edge*2])
        overhang = max(3, len(spans)*.035)
        if min(max(spans[:edge]), max(spans[-edge:])) < middle + overhang:
            return False
    return True


def inspect_font(data, face=0):
    from fontTools.ttLib import TTFont
    from renpylens_semantics.font_coverage import read_symbol_font
    data = normalize_sfnt(data)
    with TTFont(BytesIO(data), fontNumber=face, lazy=True) as font:
        names = font['name']
        os2 = font.get('OS/2')
        panose = os2.panose if os2 else None
        family_class = (int(os2.sFamilyClass) & 0xFFFF) >> 8 if os2 else 0
        known_style = panose and (panose.bFamilyType in (3,4,5) or
            panose.bFamilyType == 2 and 2 <= panose.bSerifStyle <= 15)
        cmap = font.getBestCmap() or {}
        bitmap = any(table in font for table in ('EBDT','CBDT','sbix'))
        if bitmap:
            # Embedded strikes can supplement scalable outlines at small sizes.
            glyphs = font.get('glyf')
            has_outlines = 'CFF ' in font or 'CFF2' in font or (
                glyphs is not None and any(glyphs[name].numberOfContours for name in dict.fromkeys(cmap.values())
                                           if name != '.notdef'))
            bitmap = not has_outlines
        outline_serif = (not bitmap and not known_style and not family_class and
            all(ord(letter) in cmap for letter in 'HI') and _serif_outlines(data,face))
        return {'sha256':digest(data), 'family':names.getDebugName(16) or names.getDebugName(1) or '',
                'style':names.getDebugName(17) or names.getDebugName(2) or '', 'face':face,
                'weight':int(os2.usWeightClass) if os2 else 400,
                'panose':[panose.bFamilyType,panose.bSerifStyle] if panose else [0,0],
                'bitmap':bitmap,'family_class':family_class,'outline_serif':bool(outline_serif),
                'symbol_map':read_symbol_font(BytesIO(data),face)}


def _private_names(font, alias, style='Regular'):
    names = font['name']
    names.names = [record for record in names.names if record.nameID not in (1,2,3,4,6,16,17)]
    for number, text in ((1,alias),(2,style),(3,alias),(4,alias),(6,alias.replace(' ','')),(16,alias),(17,style)):
        names.setName(text,number,3,1,0x409)
        try:
            text.encode('mac_roman')
        except UnicodeEncodeError:
            continue
        names.setName(text,number,1,0,0)
    if 'CFF ' in font:
        top = font['CFF '].cff.topDictIndex[0]
        top.FamilyName = top.FullName = alias
        font['CFF '].cff.fontNames = [alias.replace(' ','')]


def prepared_faces(store, directory=None):
    # Older resource providers accept a single boolean per asset. The native
    # provider also consumes the precise weight keys for partially built faces.
    directory = directory or catalog()
    lookup = getattr(store, 'prepared_path', None)
    if lookup is None:
        return {key:store.ready(key) for key in directory['assets']}
    result = {}
    for row in directory['languages']:
        for preset in row['presets'].values():
            weight = preset['weight']
            for identity in preset['assets']:
                key = identity+'@'+str(weight)
                if key not in result:
                    result[key] = bool(lookup(identity, weight))
                    result[identity] = result.get(identity,True) and result[key]
    return result


class FontStore:
    def __init__(self, root=None, *, policy=None):
        self.root = Path(root or Path(application_data_dir())/'fonts')
        with _guard:
            self.lock = _locks.setdefault(str(self.root.resolve()), threading.RLock())
            self.prepare_lock = _locks.setdefault(str(self.root.resolve())+'/prepare', threading.RLock())
            self.download_lock = _locks.setdefault(str(self.root.resolve())+'/downloads', threading.RLock())
        self._verified = {}
        self._presentation_lock = threading.Lock()
        self._presentation_resources = None
        self._presentation_candidates = {}
        from renpylens_sdk.font_adaptation import FontPolicy
        self.policy = policy or FontPolicy()

    def presentation_ready_faces(self):
        with self._presentation_lock:
            return self._presentation_ready_faces()

    def _presentation_ready_faces(self):
        stamps = []
        for folder in (self.root/'resources', self.root/'static'):
            try:
                stamps.append(folder.stat().st_mtime_ns)
            except FileNotFoundError:
                stamps.append(None)
        stamp = tuple(stamps)
        if self._presentation_resources is None or self._presentation_resources[0] != stamp:
            self._presentation_resources = stamp, prepared_faces(self)
            self._presentation_candidates.clear()
        return self._presentation_resources[1]

    def invalidate_presentation_fonts(self):
        with self._presentation_lock:
            self._presentation_resources = None
            self._presentation_candidates.clear()

    def presentation_candidates(self, inputs, load):
        from renpylens_sdk.contracts import ServiceError
        with self._presentation_lock:
            token = self.policy.capture()
            if not self.policy.current(token):
                raise ServiceError('FONT_ADAPTATION_UNAVAILABLE','Font adaptation is unavailable')
            ready = self._presentation_ready_faces()
            key = token[0], inputs
            if key not in self._presentation_candidates:
                result = load(ready, token)
                if len(self._presentation_candidates) >= 16:
                    self._presentation_candidates.pop(next(iter(self._presentation_candidates)))
                self._presentation_candidates[key] = result
            return self._presentation_candidates[key]

    def path(self, identity):
        asset = catalog()['assets'][identity]
        return self.root/'resources'/(asset['sha256']+asset['suffix'])

    @lru_cache(maxsize=256)
    def renderer_face(self, path, index, size, modified, *, private=False):
        """Extract the verified collection member into the profile font cache."""
        # Installed faces are immutable for this path/size/mtime signature.
        # Cache the content identity separately from the long extraction lock.
        fingerprint = self._renderer_fingerprint(path, size, modified)
        target = self.root/'renderer-faces'/(fingerprint+'-'+str(index)+('-qt' if private else '')+'.ttf')
        if target.is_file():
            return target
        from fontTools.ttLib import TTFont
        with self.lock:
            if not target.is_file():
                target.parent.mkdir(parents=True,exist_ok=True)
                with tempfile.NamedTemporaryFile(dir=target.parent,delete=False) as stream:
                    temporary = Path(stream.name)
                try:
                    raw = path.read_bytes()
                    if digest(raw) != fingerprint:
                        raise FontResourceError('font-changed-during-preparation')
                    with TTFont(BytesIO(normalize_sfnt(raw)),fontNumber=index) as font:
                        if private:
                            _private_names(font, 'RL Face '+fingerprint[:18]+' '+str(index),
                                           font['name'].getBestSubFamilyName() or 'Regular')
                        font.save(temporary)
                    os.replace(temporary,target)
                finally:
                    temporary.unlink(missing_ok=True)
        return target

    @lru_cache(maxsize=256)
    def _renderer_fingerprint(self, path, size, modified):
        return digest(path.read_bytes())

    def raw_ready(self, identity):
        path = self.path(identity)
        try:
            stat = path.stat()
        except OSError:
            return False
        signature = (identity,stat.st_size,stat.st_mtime_ns)
        if signature not in self._verified:
            self._verified[signature] = digest(path.read_bytes()) == catalog()['assets'][identity]['sha256']
        return self._verified[signature]

    async def _receive(self, asset, partial, cancel, progress):
        async def transfer():
            checksum = hashlib.sha256()
            done = 0
            async with httpx.AsyncClient(follow_redirects=True, timeout=60) as client:
                async with client.stream('GET', asset['url']) as response:
                    response.raise_for_status()
                    total = int(response.headers.get('content-length') or asset['size'] or 0)
                    progress(0, total)
                    with partial.open('wb') as output:
                        async for chunk in response.aiter_bytes():
                            output.write(chunk)
                            checksum.update(chunk)
                            done += len(chunk)
                            progress(done, total)
            return checksum.hexdigest()
        request = asyncio.create_task(transfer())
        try:
            while not cancel.is_set():
                if (await asyncio.wait([request], timeout=.05))[0]:
                    return request.result()
            raise InterruptedError()
        finally:
            if not request.done():
                request.cancel()
                await asyncio.gather(request, return_exceptions=True)

    def ensure(self, identities, cancel, progress=lambda *_:None, *, interruptible=False, verifying=lambda:None):
        while not self.download_lock.acquire(timeout=.1):
            if cancel.is_set():
                raise InterruptedError()
        try:
            self.root.joinpath('resources').mkdir(parents=True,exist_ok=True)
            for identity in dict.fromkeys(identities):
                if cancel.is_set():
                    raise InterruptedError()
                if self.raw_ready(identity):
                    size = catalog()['assets'][identity]['size']
                    progress(identity, size, size)
                    continue
                asset, path = catalog()['assets'][identity], self.path(identity)
                partial = path.with_suffix('.part')
                try:
                    if interruptible:
                        checksum_hex = asyncio.run(self._receive(asset, partial, cancel,
                            lambda done,total:progress(identity,done,total)))
                    else:
                        checksum_hex = self._receive_sync(asset, partial, cancel, progress, identity)
                    verifying()
                    if cancel.is_set():
                        raise InterruptedError()
                    if checksum_hex != asset['download_sha256']:
                        raise ValueError('Font download checksum mismatch: '+asset['name'])
                    if asset['member']:
                        with zipfile.ZipFile(partial) as archive:
                            data = archive.read(asset['member'])
                        if digest(data) != asset['sha256']:
                            raise ValueError('Font file checksum mismatch: '+asset['name'])
                        partial.write_bytes(data)
                    if cancel.is_set():
                        raise InterruptedError()
                    os.replace(partial,path)
                finally:
                    partial.unlink(missing_ok=True)
        finally:
            self.download_lock.release()

    @staticmethod
    def _receive_sync(asset, partial, cancel, progress, identity):
        done, checksum = 0, hashlib.sha256()
        with httpx.stream('GET',asset['url'],follow_redirects=True,timeout=60) as response:
            response.raise_for_status()
            total = int(response.headers.get('content-length',asset['size']))
            progress(identity,0,total)
            with partial.open('wb') as stream:
                for chunk in response.iter_bytes(256*1024):
                    if cancel.is_set():
                        raise InterruptedError()
                    stream.write(chunk); checksum.update(chunk); done += len(chunk)
                    progress(identity,done,total)
        return checksum.hexdigest()

    def download_task(self, identities, cancel, report, *, weights=None, on_ready=None):
        identities = list(dict.fromkeys(identities))
        assets = catalog()['assets']
        totals = {key:assets[key]['size'] for key in identities}
        counts = dict.fromkeys(identities, 0)
        failures = []
        usable = False
        for key in identities:
            if cancel.is_set():
                raise InterruptedError()
            def stage(state):
                report(state, key, sum(counts.values()), sum(totals.values()) if all(totals.values()) else 0)
            def progress(_, done, total):
                counts[key] = max(counts[key], done)
                totals[key] = max(total, counts[key]) if total else 0
                stage('downloading')
            try:
                selected_weights = sorted((weights or {}).get(key, [400]))
                if all(self.prepared_path(key, weight) for weight in selected_weights):
                    counts[key] = totals[key]
                    stage('verifying')
                    usable = True
                    continue
                stage('downloading')
                self.ensure([key], cancel, progress, interruptible=True, verifying=lambda:stage('verifying'))
                stage('preparing')
                newly_ready = False
                for weight in selected_weights:
                    if cancel.is_set():
                        raise InterruptedError()
                    try:
                        newly_ready |= self.prepare_face(key, weight, cancel)
                        usable = True
                    except InterruptedError:
                        raise
                    except Exception as error:
                        failures.append(f"{assets[key]['name']} ({weight}): {error}")
                if newly_ready and on_ready:
                    on_ready()
            except InterruptedError:
                raise
            except Exception as error:
                failures.append(f"{assets[key]['name']}: {error}")
        if cancel.is_set():
            raise InterruptedError()
        state = ('partial' if usable else 'failed') if failures else 'ready'
        return state, '\n'.join(failures)

    def prepare_face(self, identity, weight, cancel=None):
        while not self.prepare_lock.acquire(timeout=.05):
            if cancel is not None and cancel.is_set():
                raise InterruptedError()
        try:
            if cancel is not None and cancel.is_set():
                raise InterruptedError()
            if self.prepared_path(identity, weight):
                return False
            self.static_path(identity, weight)
            if not self.prepared_path(identity, weight):
                raise FontResourceError('invalid-prepared-face')
            return True
        finally:
            self.prepare_lock.release()

    def static_path(self, identity, weight=400):
        asset = catalog()['assets'][identity]
        path = self.path(identity)
        existing = self.prepared_path(identity,weight)
        if existing:
            return existing
        if not self.raw_ready(identity):
            return None
        # Private family aliases avoid matching an unrelated system version.
        # NAVER's original static file remains unmodified under its own terms.
        if asset['license'] not in ('OFL-1.1','ChillBitmap-permissive'):
            return path
        target = self.root/'static'/(asset['sha256']+f'-{weight}-v1.ttf')
        with self.prepare_lock:
            if self.prepared_path(identity, weight):
                return target
            from fontTools.ttLib import TTFont
            from fontTools.varLib.instancer import instantiateVariableFont
            with TTFont(path) as source:
                font = source
                if 'fvar' in source:
                    axes = {axis.axisTag:axis.defaultValue for axis in source['fvar'].axes}
                    axes.update(asset['axes'])
                    if 'wght' in axes:
                        axes['wght'] = weight
                    font = instantiateVariableFont(source, axes, inplace=False)
                alias = 'RenpyLens '+asset['sha256'][:16]+' '+str(weight)
                _private_names(font, alias)
                target.parent.mkdir(parents=True,exist_ok=True)
                temporary = target.with_suffix('.part')
                try:
                    font.save(temporary)
                    os.replace(temporary,target)
                finally:
                    temporary.unlink(missing_ok=True)
                    if font is not source:
                        font.close()
        return target

    def prepared_path(self, identity, weight=400):
        """Read an already materialized resource; drawing never creates faces."""
        asset = catalog()['assets'][identity]
        path = (self.root/'static'/(asset['sha256']+f'-{weight}-v1.ttf')
                if asset['license'] in ('OFL-1.1','ChillBitmap-permissive') else self.path(identity))
        try:
            stat = path.stat()
            key = (str(path), stat.st_size, stat.st_mtime_ns)
            if key not in self._verified:
                from fontTools.ttLib import TTFont, TTLibError
                try:
                    with path.open('rb') as stream, TTFont(stream, lazy=True) as font:
                        family = font['name'].getBestFamilyName()
                        valid = (self.raw_ready(identity) if path == self.path(identity) else
                                 family == 'RenpyLens '+asset['sha256'][:16]+' '+str(weight))
                        self._verified[key] = valid and 'fvar' not in font and bool(font.getBestCmap() and font['head'])
                except (TTLibError, KeyError, ValueError, EOFError, struct.error):
                    self._verified[key] = False
            return path if self._verified[key] else None
        except OSError:
            return None

    def ready(self, identity):
        weights = {preset['weight'] for row in catalog().get('languages', [])
                   for preset in row['presets'].values() if identity in preset['assets']}
        if not weights:
            return self.raw_ready(identity)
        return any(self.prepared_path(identity, weight) for weight in weights)

    def prepare(self, identities, cancel=None):
        """Materialize only the native resource plan on a background thread."""
        plan = self.policy.call('resources',dict(catalog=catalog(),operation='prepare',identities=list(identities)))
        for row in plan:
            if cancel is not None and cancel.is_set():
                raise InterruptedError()
            self.prepare_face(row['id'],row['weight'],cancel)

    def imported_faces(self):
        path = self.root/'imported.json'
        with self.lock:
            return json.loads(path.read_text(encoding='utf-8')) if path.is_file() else {}

    def _save_imported(self, faces):
        self.root.mkdir(parents=True, exist_ok=True)
        pending = self.root/'imported.part'
        pending.write_text(json.dumps(faces, ensure_ascii=False), encoding='utf-8')
        os.replace(pending, self.root/'imported.json')

    @contextmanager
    def prepare_import(self, filename):
        """Validate every face and prepare private copies in a temporary directory."""
        from fontTools.ttLib import TTFont, TTCollection
        from fonts.presentation import face_names
        path = Path(filename)
        if path.suffix.lower() not in ('.ttf','.otf','.ttc','.otc'):
            raise FontResourceError('unsupported-font-format')
        try:
            raw = path.read_bytes()
        except (OSError, ValueError) as error:
            raise FontResourceError('font-file-unreadable') from error
        if raw[:4] not in (b'\x00\x01\x00\x00', b'OTTO', b'ttcf', b'true'):
            raise FontResourceError('invalid-font-file')
        fingerprint = digest(raw)
        with tempfile.TemporaryDirectory() as temporary:
            imported = {}
            try:
                count = 1
                if raw[:4] == b'ttcf':
                    with TTCollection(BytesIO(raw), lazy=True) as collection:
                        count = len(collection.fonts)
                for index in range(count):
                    key = 'import:'+quote(os.path.normcase(str(path.absolute())), safe='')+'#'+str(index)
                    with TTFont(BytesIO(raw), fontNumber=index) as font:
                        if not font.getBestCmap():
                            raise ValueError('missing cmap')
                        names = face_names(font['name'])
                        if not names['family']:
                            raise ValueError('missing family')
                        alias = f'RL Local {fingerprint[:18]} {index}'
                        _private_names(font, alias, names['style'] or 'Regular')
                        basename = f'{fingerprint}-{index}.ttf'
                        font.save(Path(temporary)/basename)
                        imported[key] = dict(names, id=key, family_key=alias, face=index,
                            source='import', origin=str(filename), filename=path.name, format=path.suffix[1:].upper(),
                            path=str(Path(temporary)/basename))
            except OSError as error:
                raise FontResourceError('font-file-unreadable') from error
            except Exception as error:
                raise FontResourceError('invalid-font-file') from error
            if not imported:
                raise FontResourceError('invalid-font-file')
            yield imported

    def import_file(self, filename):
        directory = self.root/'imported'
        with self.lock, self.prepare_import(filename) as imported:
            faces = self.imported_faces()
            directory.mkdir(parents=True, exist_ok=True)
            for row in imported.values():
                source = Path(row['path'])
                target = directory/source.name
                if not target.is_file():
                    with tempfile.NamedTemporaryFile(dir=directory, delete=False) as stream:
                        pending = Path(stream.name)
                    try:
                        shutil.copyfile(source, pending)
                        os.replace(pending, target)
                    finally:
                        pending.unlink(missing_ok=True)
                row['path'] = str(target)
            faces.update(imported)
            self._save_imported(faces)
            return list(imported)

    def remove_import(self, identity):
        with self.lock:
            faces = self.imported_faces()
            row = faces.pop(identity, None)
            if row:
                self._save_imported(faces)
                # Only our generated single-face copy belongs to the library.
                target = Path(row['path'])
                if (target.resolve().parent == (self.root/'imported').resolve()
                        and target.resolve() != Path(row['origin']).resolve()
                        and not any(target.resolve() in (Path(other['path']).resolve(),Path(other['origin']).resolve())
                                    for other in faces.values())):
                    target.unlink(missing_ok=True)
            return row

    def sync_imports(self, paths):
        """Reconcile the player's library with its validated private copies."""
        with self.lock:
            rows = self.imported_faces()
            changed = False
            sources = {Path(path).absolute() for path in paths if isinstance(path, str) and path}
            existing = {Path(row['origin']).absolute() for row in rows.values() if Path(row['path']).is_file()}
            for path in sources - existing:
                try:
                    self.import_file(path)
                except FontResourceError:
                    # Legacy settings can contain a bad or temporarily offline source.
                    continue
                changed = True
            for identity, row in rows.items():
                if Path(row['origin']).absolute() not in sources:
                    self.remove_import(identity)
                    changed = True
            return changed

    def _games(self):
        path = self.root/'games.json'
        return json.loads(path.read_text(encoding='utf-8')) if path.exists() else {}

    def _save_games(self, value):
        self.root.mkdir(parents=True,exist_ok=True)
        partial = self.root/'games.part'
        partial.write_text(json.dumps(value,ensure_ascii=False),encoding='utf-8')
        os.replace(partial,self.root/'games.json')

    def game_fonts(self, game_id):
        with self.lock:
            return list(deepcopy(self._games().get(game_id,{})).values())

    @staticmethod
    def _presentation_sources(rows):
        # These fields feed translation_font_styles and its reusable native
        # candidates. Samples and workbench metadata do not change that plan.
        return {
            alias: (row['override'] or row['category'], row['confident'],
                    (row.get('sha256'), row.get('face'), row.get('family')) if row.get('available') else None)
            for row in rows.values() if not row.get('symbol_map') and (row['confident'] or row['override'])
            for alias in row['aliases']
        }

    def _plan_records(self, operation, game_id, *, valid=lambda:True, compare_presentation=False, **params):
        token = self.policy.capture()
        while True:
            if not valid():
                from renpylens_sdk.contracts import ServiceError
                raise ServiceError('CANCELLED','Font observation scope changed')
            with self.lock:
                games = self._games()
                before = deepcopy(games.get(game_id,{}))
            # Never retain the file/data lock across native IPC.
            plan = self.policy.call('records.'+operation,dict(catalog=catalog(),rows=before,**params),token=token)
            with self.lock, self.policy.lock:
                if not self.policy.current(token) or not valid():
                    from renpylens_sdk.contracts import ServiceError
                    raise ServiceError('CANCELLED','Font adaptation provider changed')
                games = self._games()
                if games.get(game_id,{}) != before:
                    continue
                plan['changed'] = plan['rows'] != before
                if compare_presentation:
                    plan['presentation_changed'] = (plan['changed'] and
                        self._presentation_sources(plan['rows']) != self._presentation_sources(before))
                if plan['changed']:
                    games[game_id] = plan['rows']
                    self._save_games(games)
                return plan

    def observe(self, game_id, typography, sample='', speaker='', *, valid=lambda:True, changed=None):
        if not game_id or not self.policy.available:
            return []
        plan = self._plan_records('observe',game_id,typography=typography,sample=sample,speaker=speaker,valid=valid)
        restored = False
        with self.lock:
            statuses = self._statuses()
            entries = statuses.get(game_id,{})
            for identity in plan['result']:
                if entries.get(identity) == ['archived',''] and valid():
                    entries.pop(identity)
                    restored = True
            if restored:
                self._save_statuses(statuses)
        if (plan['changed'] or restored) and changed:
            changed()
        return plan['result']

    def _statuses(self):
        path = self.root/'observation-status.json'
        return json.loads(path.read_text(encoding='utf-8')) if path.is_file() else {}

    def _save_statuses(self, statuses):
        pending = self.root/'observation-status.part'
        pending.write_text(json.dumps(statuses, ensure_ascii=False), encoding='utf-8')
        os.replace(pending, self.root/'observation-status.json')

    def observation_state(self, game, identity, state, reason='', *, valid=lambda:True):
        with self.lock:
            if not valid() or not any(identity == row['id'] or identity in row['aliases']
                                      for row in self._games().get(game, {}).values()):
                return False
            statuses = self._statuses()
            entries = statuses.setdefault(game,{})
            if entries.get(identity) == [state, reason]:
                return False
            entries[identity] = [state, reason]
            self._save_statuses(statuses)
            return True

    def observation_rows(self, game, *, enabled, reading=False, loading_ids=None):
        with self.lock:
            rows = self.game_fonts(game)
            statuses = self._statuses().get(game,{})
        visible = []
        for row in rows:
            states = [statuses.get(key, ('metadata_only','')) for key in row['aliases']]
            if states and all(state == 'archived' for state,_ in states):
                continue
            state, reason = next(((state, reason) for state, reason in states if state != 'archived'), ('metadata_only',''))
            path = self.source_path(row)
            if state not in ('failed','loading'):
                state = 'previewable' if path and path.is_file() else 'metadata_only'
            if loading_ids is not None and not loading_ids.isdisjoint(row['aliases']):
                state, reason = 'loading', ''
            elif state == 'loading' and (not reading or loading_ids is not None):
                state = 'pending'
            row.update(state=state if enabled else 'adaptation_disabled', reason=reason)
            visible.append(row)
        return visible

    def clear_observations(self, game, *, corrections=False):
        with self.lock:
            games = self._games()
            if game in games:
                games[game] = {key:row for key,row in games[game].items()
                               if row.get('override') and not corrections}
                for row in games[game].values():
                    row['sample'] = ''
                self._save_games(games)
                statuses = self._statuses()
                statuses[game] = {alias:['archived',''] for row in games[game].values() for alias in row['aliases']}
                self._save_statuses(statuses)

    def ingest(self, game_id, identity, data, face=0, *, valid=lambda:True, presentation_changed=None):
        if not valid():
            from renpylens_sdk.contracts import ServiceError
            raise ServiceError('CANCELLED','Font observation scope changed')
        normalized = normalize_sfnt(data)
        try:
            metadata = inspect_font(normalized,face)
        except Exception as error:
            raise FontResourceError('invalid-font-metadata') from error
        if normalized is not data:
            # Re-observing a pre-normalization upload must retain its fingerprint
            # and any manual classification. Its private copy is upgraded below.
            legacy = digest(data)
            if (self.root/'game-resources'/legacy).is_file():
                metadata['sha256'] = legacy
        # Immutable content-addressed storage is a public resource operation.
        path = self.root/'game-resources'/metadata['sha256']
        with self.lock:
            path.parent.mkdir(parents=True,exist_ok=True)
            if not path.exists():
                partial = path.with_suffix('.part')
                partial.write_bytes(normalized)
                os.replace(partial,path)
        self.prepare_source(dict(metadata, available=True))
        plan = self._plan_records('ingest',game_id,id=identity,metadata=metadata,valid=valid,
                                  compare_presentation=True)
        ingested = plan['result']
        if ingested:
            self.observation_state(game_id,identity,'previewable',valid=valid)
            if plan['presentation_changed'] and presentation_changed:
                presentation_changed()
        return ingested

    def correct(self, game_id, identity, category):
        return self._plan_records('correct',game_id,id=identity,category=category)['result']

    def source(self, game_id, reference):
        identity = (reference or {}).get('id','')
        return next((r for r in self.game_fonts(game_id) if identity in r['aliases'] or identity==r['id']),None)

    def source_path(self, row):
        return self.root/'game-faces'/(row['sha256']+'-'+str(row['face'])+'-v1.ttf') if row and row.get('available') else None

    def prepare_source(self, row):
        """Local-only copy: each file/face has its own Qt family identity."""
        target = self.source_path(row)
        if target is None:
            return
        from fontTools.ttLib import TTFont
        source = self.root/'game-resources'/row['sha256']
        with self.lock:
            if target.is_file():
                with target.open('rb') as stream:
                    if stream.read(4) not in (b'wOFF', b'wOF2'):
                        return
            data = normalize_sfnt(source.read_bytes())
            target.parent.mkdir(parents=True,exist_ok=True)
            partial = target.with_suffix('.part')
            try:
                with TTFont(BytesIO(data),fontNumber=row['face']) as font:
                    _private_names(font,'RenpyLens Game '+row['sha256'][:20]+' '+str(row['face']))
                    font.save(partial)
                os.replace(partial,target)
            except OSError:
                raise
            except Exception as error:
                raise FontResourceError('invalid-font-face') from error
            finally:
                partial.unlink(missing_ok=True)

    def presets(self, target_lang):
        result = self.policy.call('resources',dict(catalog=catalog(),operation='presets',target_lang=target_lang,
            ready={identity+'@'+str(preset['weight']):bool(self.prepared_path(identity, preset['weight']))
                   for preset in language(target_lang)['presets'].values() for identity in preset['assets']}))
        for category,preset in result['presets'].items():
            preview = resource_path('assets','fonts','previews',result['id']+'-'+category+'.png')
            preset['preview'] = ('data:image/png;base64,'+base64.b64encode(preview.read_bytes()).decode('ascii')) if preview.exists() else ''
        return result
