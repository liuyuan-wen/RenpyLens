"""Pinned, cancellable resources and local game-font observations. No Qt."""
from copy import deepcopy
from io import BytesIO
from functools import lru_cache
import base64
import hashlib
import json
import os
from pathlib import Path
from statistics import median
import threading
from weakref import WeakValueDictionary
import zipfile
import httpx
from application_paths import application_data_dir, resource_path

_locks = WeakValueDictionary()
_guard = threading.Lock()


@lru_cache(maxsize=1)
def catalog():
    return json.loads(resource_path('assets','fonts','catalog.json').read_text(encoding='utf-8'))


def language(value):
    return next((row for row in catalog()['languages'] if value in (row['id'],row['language'])),
                next(row for row in catalog()['languages'] if row['id']=='en'))


def required_characters(value):
    return resource_path('assets','fonts','coverage',language(value)['id']+'.txt').read_text(encoding='utf-8')


def digest(data):
    return hashlib.sha256(data).hexdigest()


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
                'bitmap':bitmap,'family_class':family_class,'outline_serif':bool(outline_serif)}


def _private_names(font, alias):
    names = font['name']
    names.names = [record for record in names.names if record.nameID not in (1,2,3,4,6,16,17)]
    for number, text in ((1,alias),(2,'Regular'),(3,alias),(4,alias),(6,alias.replace(' ','')),(16,alias),(17,'Regular')):
        names.setName(text,number,3,1,0x409)
        names.setName(text,number,1,0,0)
    if 'CFF ' in font:
        top = font['CFF '].cff.topDictIndex[0]
        top.FamilyName = top.FullName = alias
        font['CFF '].cff.fontNames = [alias.replace(' ','')]


class FontStore:
    def __init__(self, root=None, *, policy=None):
        self.root = Path(root or Path(application_data_dir())/'fonts')
        with _guard:
            self.lock = _locks.setdefault(str(self.root.resolve()), threading.RLock())
            self.download_lock = _locks.setdefault(str(self.root.resolve())+'/downloads', threading.RLock())
        self._verified = {}
        from renpylens_sdk.font_adaptation import FontPolicy
        self.policy = policy or FontPolicy()

    def path(self, identity):
        asset = catalog()['assets'][identity]
        return self.root/'resources'/(asset['sha256']+asset['suffix'])

    def ready(self, identity):
        path = self.path(identity)
        try:
            stat = path.stat()
        except OSError:
            return False
        signature = (identity,stat.st_size,stat.st_mtime_ns)
        if signature not in self._verified:
            self._verified[signature] = digest(path.read_bytes()) == catalog()['assets'][identity]['sha256']
        return self._verified[signature]

    def ensure(self, identities, cancel, progress=lambda *_:None):
        while not self.download_lock.acquire(timeout=.1):
            if cancel.is_set():
                raise InterruptedError()
        try:
            self.root.joinpath('resources').mkdir(parents=True,exist_ok=True)
            for identity in dict.fromkeys(identities):
                if cancel.is_set():
                    raise InterruptedError()
                if self.ready(identity):
                    continue
                asset, path = catalog()['assets'][identity], self.path(identity)
                partial = path.with_suffix('.part')
                try:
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
                    if checksum.hexdigest() != asset['download_sha256']:
                        raise ValueError('Font download checksum mismatch: '+asset['name'])
                    if asset['member']:
                        with zipfile.ZipFile(partial) as archive:
                            data = archive.read(asset['member'])
                        if digest(data) != asset['sha256']:
                            raise ValueError('Font file checksum mismatch: '+asset['name'])
                        partial.write_bytes(data)
                    os.replace(partial,path)
                    progress(identity,asset['size'],asset['size'])
                finally:
                    partial.unlink(missing_ok=True)
        finally:
            self.download_lock.release()

    def static_path(self, identity, weight=400):
        asset = catalog()['assets'][identity]
        path = self.path(identity)
        if not self.ready(identity):
            return None
        # Private family aliases avoid matching an unrelated system version.
        # NAVER's original static file remains unmodified under its own terms.
        if asset['license'] not in ('OFL-1.1','ChillBitmap-permissive'):
            return path
        target = self.root/'static'/(asset['sha256']+f'-{weight}-v1.ttf')
        with self.lock:
            if target.exists():
                return target
            from fontTools.ttLib import TTFont
            from fontTools.varLib.instancer import instantiateVariableFont
            with TTFont(path) as source:
                font = source
                if 'fvar' in source:
                    axes = {**asset['axes']}
                    if 'wght' in axes:
                        axes['wght'] = weight
                    font = instantiateVariableFont(source, axes, inplace=False)
                alias = 'RenpyLens '+asset['sha256'][:16]+' '+str(weight)
                _private_names(font, alias)
                target.parent.mkdir(parents=True,exist_ok=True)
                temporary = target.with_suffix('.part')
                font.save(temporary)
                os.replace(temporary,target)
                if font is not source:
                    font.close()
        return target

    def prepared_path(self, identity, weight=400):
        """Read an already materialized resource; drawing never creates faces."""
        asset = catalog()['assets'][identity]
        path = (self.root/'static'/(asset['sha256']+f'-{weight}-v1.ttf')
                if asset['license'] in ('OFL-1.1','ChillBitmap-permissive') else self.path(identity))
        return path if path.is_file() else None

    def prepare(self, identities, cancel=None):
        """Materialize only the native resource plan on a background thread."""
        plan = self.policy.call('resources',dict(catalog=catalog(),operation='prepare',identities=list(identities)))
        for row in plan:
            if cancel is not None and cancel.is_set():
                raise InterruptedError()
            self.static_path(row['id'],row['weight'])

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

    def _plan_records(self, operation, game_id, *, valid=lambda:True, **params):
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
                if plan['rows'] != before:
                    games[game_id] = plan['rows']
                    self._save_games(games)
                return plan

    def observe(self, game_id, typography, sample='', speaker='', *, valid=lambda:True):
        if not game_id or not self.policy.available:
            return []
        return self._plan_records('observe',game_id,typography=typography,sample=sample,speaker=speaker,valid=valid)['result']

    def ingest(self, game_id, identity, data, face=0, *, valid=lambda:True):
        metadata = inspect_font(data,face)
        # Immutable content-addressed storage is a public resource operation.
        path = self.root/'game-resources'/metadata['sha256']
        with self.lock:
            path.parent.mkdir(parents=True,exist_ok=True)
            if not path.exists():
                path.write_bytes(data)
        plan = self._plan_records('ingest',game_id,id=identity,metadata=metadata,valid=valid)
        if plan['result']:
            self.prepare_source(plan['source'])
        return plan['result']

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
        if target is None or target.exists():
            return
        from fontTools.ttLib import TTFont
        source = self.root/'game-resources'/row['sha256']
        with self.lock, TTFont(source,fontNumber=row['face']) as font:
            _private_names(font,'RenpyLens Game '+row['sha256'][:20]+' '+str(row['face']))
            target.parent.mkdir(parents=True,exist_ok=True)
            partial = target.with_suffix('.part')
            font.save(partial)
            os.replace(partial,target)

    def presets(self, target_lang):
        result = self.policy.call('resources',dict(catalog=catalog(),operation='presets',target_lang=target_lang,
            ready={identity:self.ready(identity) for identity in catalog()['assets']}))
        for category,preset in result['presets'].items():
            preview = resource_path('assets','fonts','previews',result['id']+'-'+category+'.png')
            preset['preview'] = ('data:image/png;base64,'+base64.b64encode(preview.read_bytes()).decode('ascii')) if preview.exists() else ''
        return result
