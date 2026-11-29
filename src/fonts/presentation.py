"""Read local font coverage for private loading by game renderers."""
from collections import Counter
from functools import lru_cache
import os
from pathlib import Path
import sys
from fonts.store import catalog, inspect_font, language
from renpylens_semantics.font_coverage import requires_glyph, shaping_fragments


@lru_cache(maxsize=1)
def installed_paths():
    if sys.platform == 'win32':
        import winreg
        paths = []
        for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
            try:
                with winreg.OpenKey(hive, r'SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts') as key:
                    for index in range(winreg.QueryInfoKey(key)[1]):
                        _, value, _ = winreg.EnumValue(key, index)
                        if not isinstance(value,str):
                            continue
                        value = os.path.expandvars(value)
                        path = Path(value)
                        paths.append(path if path.is_absolute() else Path(os.environ['WINDIR'])/'Fonts'/path)
            except FileNotFoundError:
                continue
        return tuple(dict.fromkeys(path for path in paths if path.is_file() and path.suffix.lower() in ('.ttf','.otf','.ttc','.otc')))
    roots = ([Path('/System/Library/Fonts'), Path('/Library/Fonts'), Path.home()/'Library/Fonts']
             if sys.platform == 'darwin' else [Path('/usr/share/fonts'), Path('/usr/local/share/fonts'), Path.home()/'.local/share/fonts'])
    return tuple(path for root in roots if root.is_dir() for path in root.rglob('*')
                 if path.suffix.lower() in ('.ttf','.otf','.ttc','.otc'))


@lru_cache(maxsize=512)
def _metadata(path):
    from fontTools.ttLib import TTFont, TTCollection, TTLibError
    try:
        if path.suffix.lower() in ('.ttc','.otc'):
            with TTCollection(path, lazy=True) as collection:
                count = len(collection.fonts)
        else:
            count = 1
        result = []
        for index in range(count):
            with TTFont(path, fontNumber=index, lazy=True) as font:
                family = font['name'].getDebugName(16) or font['name'].getDebugName(1) or ''
                names = font['name'].names
                aliases = frozenset(name.toUnicode().casefold() for name in names if name.nameID in (1,16))
                styles = frozenset(name.toUnicode().casefold() for name in names if name.nameID in (2,17))
                os2 = font.get('OS/2')
                result.append(dict(face=index, family=family, aliases=aliases, styles=styles,
                    weight=int(os2.usWeightClass) if os2 else 400, italic=bool(font['head'].macStyle & 2)))
        return tuple(result)
    except (OSError, TTLibError):
        return ()


@lru_cache(maxsize=1024)
def _points(path, face=0):
    from fontTools.ttLib import TTFont, TTLibError
    try:
        with TTFont(path, fontNumber=face, lazy=True) as font:
            return frozenset(point for point,glyph in (font.getBestCmap() or {}).items() if glyph != '.notdef')
    except (OSError, TTLibError):
        return frozenset()


def faces(path):
    return tuple((row['face'],row['family'],_points(path,row['face'])) for row in _metadata(path))


def system_fonts(family, style=''):
    matches = [(path,row) for path in installed_paths() for row in _metadata(path)
               if family.casefold() in row['aliases']]
    matches.sort(key=lambda item:(bool(style and style.casefold() not in item[1]['styles']),
                                 item[1]['italic'],abs(item[1]['weight']-400)))
    return [dict(path=str(path),face=row['face'],family=row['family']) for path,row in matches]


@lru_cache(maxsize=128)
def _installed_font_metadata(family, style):
    matches = system_fonts(family, style)
    if not matches and Path(family).suffix.lower() in ('.ttf', '.otf', '.ttc', '.otc'):
        identity = os.path.normcase(os.path.normpath(family))
        matches = [dict(path=str(path),face=0) for path in installed_paths()
                   if identity in (os.path.normcase(str(path)), os.path.normcase(path.name))]
    for row in matches:
        path = Path(row['path'])
        try:
            return inspect_font(path.read_bytes(), row['face'])
        except OSError:
            continue
    return {}


@lru_cache(maxsize=128)
def _game_font_metadata(path, _size, _updated):
    from fontTools.ttLib import TTLibError
    try:
        return inspect_font(path.read_bytes())
    except (OSError, TTLibError, KeyError):
        return {}


def observed_font(reference, game_root=''):
    """Resolve the face reported by the guest using host font metadata."""
    if not isinstance(reference, dict):
        return None
    identity, family, style = (reference.get(key, '') for key in ('id', 'family', 'style'))
    if (not all(isinstance(value, str) and len(value) <= 240 for value in (identity, family, style))
            or not identity or not family):
        return None
    metadata = {}
    relative = reference.get('file', '')
    if game_root and isinstance(relative, str) and relative:
        base = Path(game_root).resolve()
        try:
            path = Path(relative)
            if path.anchor:
                return None
            path = (base/path).resolve()
            if (path.is_relative_to(base) and path.is_file() and
                    path.suffix.lower() in ('.ttf', '.otf', '.woff', '.woff2')):
                stat = path.stat()
                if stat.st_size <= 128 * 1024 * 1024:
                    metadata = _game_font_metadata(path, stat.st_size, stat.st_mtime_ns)
        except (OSError, ValueError, RuntimeError):
            pass
    if not metadata:
        metadata = _installed_font_metadata(family, style)
    if not metadata and identity in ('css:serif', 'css:sans-serif', 'css:cursive', 'css:fantasy'):
        # A CSS generic names a style rather than a particular installed face.
        metadata = {'panose': {'css:serif':[2,2], 'css:sans-serif':[2,11],
                               'css:cursive':[3,0], 'css:fantasy':[4,0]}[identity]}
    return {**metadata, 'id':identity, 'family':metadata.get('family') or family}


@lru_cache(maxsize=256)
def fallback_fonts(text, family='', style=''):
    return _complete(text,system_fonts(family,style) if family else [])


def _complete(text, preferred):
    # A mirror may contain thousands of occurrences of the same fragments.
    # Check each distinct fragment once per face and retain its original
    # frequency when ranking fonts that cover only part of the text.
    fragments = Counter(text[start:end] for start,end in shaping_fragments(text))
    required = Counter()
    for fragment, count in fragments.items():
        points = frozenset(ord(char) for char in fragment if requires_glyph(char))
        if points:
            required[points] += count
    selected = []
    if not required:
        return selected
    for descriptor in preferred:
        points = _points(Path(descriptor['path']),descriptor['face']).difference(map(ord,descriptor.get('exclude','')))
        remaining = {fragment:count for fragment,count in required.items() if not fragment.issubset(points)}
        if len(remaining) < len(required):
            selected.append(descriptor)
            required = remaining
            if not required:
                return selected
    # A covering face is sufficient; avoid opening every installed font for
    # the common case. Mixed scripts still use greedy coverage below.
    candidates = []
    for path in installed_paths():
        for index, family, points in faces(path):
            if all(fragment.issubset(points) for fragment in required):
                return selected + [dict(path=str(path), face=index, family=family)]
            candidates.append((path, index, family, points))
    while required:
        score = lambda item:sum(count for fragment,count in required.items() if fragment.issubset(item[3]))
        best = max(candidates, key=score, default=None)
        if not best or not score(best):
            break
        path, index, family, points = best
        selected.append(dict(path=str(path), face=index, family=family))
        required = {fragment:count for fragment,count in required.items() if not fragment.issubset(points)}
    return selected


def _font_files(descriptors, store, source=None):
    candidates = []
    for row in descriptors:
        kind = row['kind']
        if kind == 'system':
            candidates.extend(system_fonts(row['family'],row['style']))
            continue
        if kind == 'default':
            # Live text already carries the ordinary missing-script fallback.
            continue
        if kind == 'asset':
            path = store.static_path(row['id'],row['weight'])
        elif kind == 'source':
            path = store.source_path(source)
        else:
            raise ValueError('Unknown presentation font descriptor')
        metadata = _metadata(path) if path is not None else ()
        if metadata:
            descriptor = dict(path=str(path),face=0,family=metadata[0]['family'],exclude=row['exclude'],private=True)
            if row.get('exclude_name_prefixes'):
                descriptor['exclude_name_prefixes'] = row['exclude_name_prefixes']
            candidates.append(descriptor)
    return candidates


def translation_fonts(text, config, store):
    """Execute native style descriptors, then ordinary missing-script fallback."""
    if not config.get('font_adaptation',{}).get('enabled') or not store.policy.available:
        return fallback_fonts(text,config['font_family'])
    descriptors = store.policy.call('presentation.candidates',dict(catalog=catalog(),config=config,
        ready={identity:store.ready(identity) for identity in catalog()['assets']}))
    return _complete(text,_font_files(descriptors,store))


def translation_font_styles(config, store, game_id):
    """Prepare reusable renderer candidates keyed by the game's font aliases."""
    settings = config.get('font_adaptation',{})
    policy = store.policy
    if not settings.get('enabled') or not policy.available:
        return {}
    token = policy.capture()
    styles = {}
    ready = {identity:store.ready(identity) for identity in catalog()['assets']}
    for source in store.game_fonts(game_id):
        if not (source['confident'] or source['override']):
            continue
        plan = policy.call('render.candidates',dict(
            catalog=catalog(),ready=ready,settings=settings,text='',reusable=True,
            target_lang=config['target_lang'],category=source['category'],
            rows=[source],reference={'id':source['id']}),token=token)
        rows = plan['candidates'] if isinstance(plan,dict) else plan
        files = _font_files(rows,store,source)
        if files:
            styles.update((alias,files) for alias in source['aliases'])
    return styles


def styled_presentation_units(units, config, store, game_id, game_root=''):
    """Prefer a covering, matched face for each independently rendered unit."""
    settings, policy = config.get('font_adaptation', {}), store.policy
    if not settings.get('enabled') or not policy.available:
        return units
    inputs = [(unit, observed_font((unit.get('typography') or {}).get('font'), game_root))
              for unit in units]
    if not any(font for _, font in inputs):
        return units
    token = policy.capture()
    data = catalog()
    presets = language(config['target_lang'])['presets']
    ready = {identity:store.ready(identity) for identity in data['assets']}
    records = {alias:row for row in store.game_fonts(game_id) for alias in row['aliases']
               if row['confident'] or row['override']}
    resolved = {}
    result = []
    for unit, font in inputs:
        if not font:
            result.append(unit)
            continue
        text = unit.get('translation', '')
        key = (font['id'], text)
        if key not in resolved:
            record = records.get(font['id'])
            category, known = ((record['override'] or record['category'], True) if record else
                policy.call('classify', dict(catalog=data, metadata=font), token=token))
            face = None
            if text and known:
                plan = policy.call('render.candidates', dict(catalog=data, ready=ready,
                    settings=settings, text=text, category=category, target_lang=config['target_lang'],
                    rows=[record] if record else [], reference=font), token=token)
                descriptors = plan['candidates'] if isinstance(plan, dict) else plan
                preferred = _font_files([row for row in descriptors
                    if row['kind'] != 'asset' or row['id'] in presets[category]['assets']], store, record)
                points = {ord(char) for char in text if requires_glyph(char)}
                face = next((row for row in preferred if points and points.issubset(
                    _points(Path(row['path']), row['face']).difference(map(ord, row.get('exclude', ''))))), None)
            resolved[key] = face
        face = resolved[key]
        if face:
            result.append({**unit, 'font_adapted':True, 'fallback_fonts':[face] +
                [row for row in unit.get('fallback_fonts', []) if
                 (row.get('path'), row.get('face')) != (face['path'], face['face'])]})
        else:
            result.append(unit)
    return result
