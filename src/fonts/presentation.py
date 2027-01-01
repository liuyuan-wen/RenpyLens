"""Read local font coverage for private loading by game renderers."""
from collections import Counter
from copy import deepcopy
from functools import lru_cache
import os
from pathlib import Path
import sys
from threading import RLock
from time import monotonic_ns
from urllib.parse import quote, unquote
import struct
from fonts.store import FontStore, FontResourceError, catalog, inspect_font, language, prepared_faces
from renpylens_sdk.contracts import ServiceError, call_cancelled
from renpylens_sdk.translation_quality import PLACEHOLDER_PATTERN
from renpylens_semantics.font_coverage import (font_sample_text,
    font_excludes, has_confirmed_gap, needs_exact_sequence, needs_sequence_check, requires_glyph,
    sequence_coverage, shaping_fragments, variation_supported,
)

_directory_lock = RLock()


@lru_cache(maxsize=1)
def registered_font_paths():
    if sys.platform != 'win32':
        return installed_paths()
    import winreg
    paths = []
    system = Path(os.environ['WINDIR'])/'Fonts'
    local = os.environ.get('LOCALAPPDATA')
    for hive in (winreg.HKEY_CURRENT_USER, winreg.HKEY_LOCAL_MACHINE):
        try:
            with winreg.OpenKey(hive, r'SOFTWARE\Microsoft\Windows NT\CurrentVersion\Fonts') as key:
                for index in range(winreg.QueryInfoKey(key)[1]):
                    _, value, _ = winreg.EnumValue(key, index)
                    if not isinstance(value,str):
                        continue
                    path = Path(os.path.expandvars(value))
                    if not path.is_absolute() and hive == winreg.HKEY_CURRENT_USER and local:
                        user_font = Path(local)/'Microsoft/Windows/Fonts'/path
                        if user_font.is_file():
                            path = user_font
                    path = system/path
                    if path.is_file() and path.suffix.lower() in ('.ttf','.otf','.ttc','.otc'):
                        paths.append(path)
        except FileNotFoundError:
            continue
    return tuple(dict.fromkeys(paths))


@lru_cache(maxsize=1)
def installed_paths():
    if sys.platform == 'win32':
        paths = list(registered_font_paths())
        for folder in (Path(os.environ['WINDIR'])/'Fonts',
                       Path(os.environ['LOCALAPPDATA'])/'Microsoft/Windows/Fonts' if os.environ.get('LOCALAPPDATA') else None):
            if folder and folder.is_dir():
                paths.extend(folder.iterdir())
        return tuple(dict.fromkeys(path for path in paths if path.is_file() and path.suffix.lower() in ('.ttf','.otf','.ttc','.otc')))
    roots = ([Path('/System/Library/Fonts'), Path('/Library/Fonts'), Path.home()/'Library/Fonts']
             if sys.platform == 'darwin' else [Path('/usr/share/fonts'), Path('/usr/local/share/fonts'),
                                               Path.home()/'.fonts', Path.home()/'.local/share/fonts'])
    return tuple(path for root in roots if root.is_dir() for path in root.rglob('*')
                 if path.suffix.lower() in ('.ttf','.otf','.ttc','.otc'))


def _file_stamp(path):
    try:
        stat = path.stat()
        return stat.st_size, stat.st_mtime_ns
    except OSError:
        return None


def _metadata(path):
    return _read_metadata(path, _file_stamp(path))


def face_names(table):
    from fontTools.ttLib.tables._n_a_m_e import _WINDOWS_LANGUAGES, _MAC_LANGUAGES
    localized, aliases = {}, []
    for name in sorted(table.names, key=lambda record: record.nameID):
        if name.nameID not in (1,16):
            continue
        try:
            value = name.toUnicode().strip()
        except UnicodeError:
            continue
        if not value:
            continue
        if value not in aliases:
            aliases.append(value)
        languages = _WINDOWS_LANGUAGES if name.platformID == 3 else _MAC_LANGUAGES if name.platformID == 1 else {}
        tag = languages.get(name.langID)
        if tag:
            localized[tag] = value
    return dict(family=table.getBestFamilyName() or '', style=table.getBestSubFamilyName() or '',
                aliases=aliases, localized=localized)


@lru_cache(maxsize=512)
def _read_metadata(path, stamp):
    from fontTools.ttLib import TTFont, TTCollection, TTLibError
    try:
        if path.suffix.lower() in ('.ttc','.otc'):
            with path.open('rb') as stream, TTCollection(stream, lazy=True) as collection:
                count = len(collection.fonts)
        else:
            count = 1
        result = []
        for index in range(count):
            with path.open('rb') as stream, TTFont(stream, fontNumber=index, lazy=True) as font:
                family = font['name'].getDebugName(16) or font['name'].getDebugName(1) or ''
                names = font['name'].names
                aliases = frozenset(name.toUnicode().casefold() for name in names if name.nameID in (1,16))
                styles = frozenset(name.toUnicode().casefold() for name in names if name.nameID in (2,17))
                os2 = font.get('OS/2')
                result.append(dict(face=index, family=family, names=face_names(font['name']), aliases=aliases, styles=styles,
                    weight=int(os2.usWeightClass) if os2 else 400, italic=bool(font['head'].macStyle & 2)))
        return tuple(result)
    except (OSError, TTLibError, KeyError, ValueError, EOFError, struct.error):
        return ()


def _points(path, face=0):
    return _read_points(path, face, _file_stamp(path))


@lru_cache(maxsize=1024)
def _read_points(path, face, stamp):
    from fontTools.ttLib import TTFont, TTLibError
    try:
        with TTFont(path, fontNumber=face, lazy=True) as font:
            return frozenset(point for point,glyph in (font.getBestCmap() or {}).items() if glyph != '.notdef')
    except (OSError, TTLibError):
        return frozenset()


def faces(path):
    return tuple((row['face'],row['family'],_points(path,row['face'])) for row in _metadata(path))


@lru_cache(maxsize=1024)
def _fallback_faces(path):
    return faces(path)


@lru_cache(maxsize=1)
def _system_inventory(paths):
    return tuple((path,row) for path in paths for row in _metadata(path))


def font_directory(store=None):
    rows = []
    with _directory_lock:
        inventory = _system_inventory(tuple(installed_paths()))
    for path,row in inventory:
        identity = system_face_id(path, row['face'])
        rows.append(dict(row['names'], id=identity, source='system', format=path.suffix[1:].upper(),
                         filename=path.name, face=row['face'], family_key=identity))
    rows.extend({k:v for k,v in row.items() if k != 'path'} for row in (store or FontStore()).imported_faces().values())
    return rows


def directory_aliases(store, locale):
    # The system directory has one wire row per searchable family alias.
    # Aliases of the same file and face share an ID; the localized name leads.
    tag = locale.replace('_','-').lower()
    result = []
    for face in font_directory(store):
        names = {key.lower():value for key,value in face['localized'].items()}
        local = names.get(tag) or names.get({'zh-cn':'zh','zh-tw':'zh-hant'}.get(tag, tag.split('-')[0]))
        for family in dict.fromkeys([local, face['family'], *face['aliases']]):
            if family:
                result.append(dict(id=face['id'], family=family, style=face['style']))
    return result


def system_face_id(path, face):
    return 'system-face:'+quote(os.path.normcase(str(path.absolute())),safe='')+'#'+str(face)


def refresh_directory():
    with _directory_lock:
        for cached in (installed_paths, registered_font_paths, _read_metadata, _read_points, _installed_font_metadata,
                       _sequence_face, resolve_fonts, _fallback_faces, _system_inventory):
            cached.cache_clear()
    invalidate_default_fonts()


def system_fonts(family, style='', *, store=None):
    if family.startswith(('RL Local ', 'import:')):
        for row in (store or FontStore()).imported_faces().values():
            if family in (row['id'], row['family_key']):
                path = Path(row['path'])
                metadata = _metadata(path)
                if metadata:
                    return [dict(path=str(path), face=0, family=row['family_key'], private=True,
                                 weight=metadata[0]['weight'], style='italic' if metadata[0]['italic'] else 'normal')]
        return []
    if family.startswith('system-face:'):
        name, _, index = family.removeprefix('system-face:').rpartition('#')
        path = Path(unquote(name))
        if not index.isdecimal() or len(index)>5 or path not in installed_paths():
            return []
        metadata = _metadata(path)
        if int(index) >= len(metadata):
            return []
        row = metadata[int(index)]
        return [dict(path=str(path),face=row['face'],family=row['family'],weight=row['weight'],
                     style='italic' if row['italic'] else 'normal')]
    with _directory_lock:
        inventory = _system_inventory(tuple(installed_paths()))
    folded = family.casefold()
    matches = [(path,row) for path,row in inventory if folded in row['aliases']]
    matches.sort(key=lambda item:(bool(style and style.casefold() not in item[1]['styles']),
                                 item[1]['italic'],abs(item[1]['weight']-400)))
    return [dict(path=str(path),face=row['face'],family=row['family'],weight=row['weight'],
                 style='italic' if row['italic'] else 'normal') for path,row in matches]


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
    except (OSError, TTLibError, KeyError, FontResourceError):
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
def resolve_fonts(text, family='', style=''):
    """Resolve a drawable chain, its coverage, and the best whole-text face."""
    return _resolve_fragments(_fragments(text), system_fonts(family,style) if family else [])


def _launch_fonts(plan, scope):
    rows = list(plan['fonts'])
    if rows:
        # The descriptor carries scoped font metadata into the first draw.
        rows[0] = dict(rows[0], layout_policy=plan['layout_policy'], launch_plan=dict(
            scope=list(scope), generation=plan['font_generation'], source_fonts=plan['source_fonts']))
    return rows


def fallback_fonts(text, family='', style=''):
    """Resolve a legacy list, including the active game's launch settings when available."""
    with _policy_lock:
        launch_inputs = _launch_inputs
    if launch_inputs and not style:
        inputs = launch_inputs()
        if inputs is not None:
            game,values = inputs
            if family == values['font_family']:
                from fonts import embedded_config
                plan = startup_font_plan([text],embedded_config(values,game),game)
                rows = _launch_fonts(plan, (game, values['target_lang']))
                if rows:
                    return rows
    return resolve_fonts(text, family, style)['fonts']


def renderer_font_plan(text, rows, store, policy=None):
    """Bind browser descriptors to exact faces and the fragments each covers."""
    from fontTools.ttLib import TTLibError
    from renpylens_semantics.typography import text_layout_plan
    layout = text_layout_plan(text,policy or (rows[0].get('layout_policy') if rows else None))
    fragments = set(_fragments(text))
    wanted = {ord(c) for part in fragments for c in part if requires_glyph(c)}
    prepared, present = [],set()
    for row in rows:
        path, index = Path(row['path']), row.get('face',0)
        metadata = _metadata(path)
        if not 0 <= index < len(metadata):
            continue
        face = metadata[index]
        covered = _covered(row,wanted)
        supported = _supported_fragments(row,fragments,covered)
        system_family = face['family'] if path in installed_paths() and not row.get('private') else ''
        if path.suffix.lower() in ('.ttc','.otc','.woff','.woff2'):
            try:
                stat = path.stat()
                path = store.renderer_face(path,index,stat.st_size,stat.st_mtime_ns)
            except (OSError,FontResourceError,TTLibError):
                continue
        present.update(covered)
        prepared.append(dict(row,path=str(path),face=0,weight=face['weight'],system_family=system_family,
            style='italic' if face['italic'] else 'normal', covered_fragments=sorted(supported)))
    missing = {part for part in fragments if any(requires_glyph(c) for c in part)}
    for row in prepared:
        missing.difference_update(row['covered_fragments'])
    summary = dict(needs_fallback=bool(missing),missing_chars=[chr(p) for p in sorted(wanted-present)])
    if any(needs_sequence_check(part) for part in missing):
        summary['missing_fragments'] = sorted(missing)
    if prepared:
        # The current MV/MZ transport forwards the face list. Keep one copy
        # of the measured text's break coordinates alongside those faces.
        prepared[0]['text_layout'] = layout
    return dict(fonts=prepared,coverage=summary,text_layout=layout)


def _fragments(text):
    return Counter(text[start:end] for start,end in shaping_fragments(text))


def _translation_fragments(text):
    # Request markers are expanded before rendering. A numeric marker needs
    # digit coverage, independently of the number in this particular instance.
    return _fragments(font_sample_text(text))


def _covered(row, wanted):
    points = wanted.intersection(_points(Path(row['path']),row.get('face',0)))
    excluded = row.get('exclude','')
    prefixes = tuple(row.get('exclude_name_prefixes',()))
    if excluded or prefixes:
        points = {p for p in points if not font_excludes(chr(p), excluded, prefixes)}
    return frozenset(points)


def _coverage(wanted, present):
    missing = [chr(p) for p in sorted(wanted - present)]
    return dict(required_count=len(wanted), covered_count=len(wanted)-len(missing),
                missing_chars=missing, needs_fallback=bool(missing))


def _active_lookups(font, tag, text, features):
    from fontTools.unicodedata import script, ot_tags_from_script
    if tag not in font:
        return []
    table = font[tag].table
    scripts = {r.ScriptTag:r.Script for r in table.ScriptList.ScriptRecord}
    writing_system = next((s for s in map(script,text) if s not in ('Zyyy','Zinh')),'Zyyy')
    selected = next((scripts[s] for s in ot_tags_from_script(writing_system) if s in scripts),scripts.get('DFLT'))
    lang = selected.DefaultLangSys if selected else None
    if not lang:
        return []
    indices = set()
    for i in list(lang.FeatureIndex)+[lang.ReqFeatureIndex]:
        if i==65535:
            continue
        feature = table.FeatureList.FeatureRecord[i]
        if i==lang.ReqFeatureIndex or feature.FeatureTag in features:
            indices.update(feature.Feature.LookupListIndex)
    return [table.LookupList.Lookup[i] for i in sorted(indices)]


def _simple_opentype_shape(font, text):
    """Prove a direct ligature or mark-to-base pair; leave contextual shaping to the renderer."""
    from unicodedata import category
    cmap = font.getBestCmap() or {}
    glyphs = [cmap.get(ord(c)) for c in text]
    if not all(glyphs):
        return None
    for lookup in _active_lookups(font,'GSUB',text,('ccmp','rlig','liga','rclt','calt','locl')):
        if lookup.LookupFlag:
            return None
        for table in lookup.SubTable:
            table = getattr(table,'ExtSubTable',table)
            if not hasattr(table,'ligatures'):
                return None
            ligatures = table.ligatures
            match = next((lig for lig in ligatures.get(glyphs[0],[]) if glyphs[1:]==lig.Component),None)
            if match:
                glyphs = [match.LigGlyph]
                break
            if any(g in ligatures for g in glyphs):
                return None
    if len(glyphs)==1:
        return glyphs[0]!='.notdef'
    if len(glyphs)==2 and category(text[-1]).startswith('M'):
        for lookup in _active_lookups(font,'GPOS',text,('mark',)):
            for table in lookup.SubTable:
                table = getattr(table,'ExtSubTable',table)
                if not hasattr(table,'BaseCoverage') or not hasattr(table,'MarkCoverage'):
                    continue
                if glyphs[0] in table.BaseCoverage.glyphs and glyphs[1] in table.MarkCoverage.glyphs:
                    base = table.BaseArray.BaseRecord[table.BaseCoverage.glyphs.index(glyphs[0])]
                    mark = table.MarkArray.MarkRecord[table.MarkCoverage.glyphs.index(glyphs[1])]
                    if mark.MarkAnchor and base.BaseAnchor[mark.Class]:
                        return True
    return None


@lru_cache(maxsize=24)
def _sequence_face(path, face, stamp):
    from fontTools.ttLib import TTFont, TTLibError
    try:
        with TTFont(path,fontNumber=face,lazy=True) as font:
            cmap = font.reader['cmap']
    except (OSError,TTLibError,KeyError):
        return b'',None
    try:
        import uharfbuzz as hb
    except ImportError:
        @lru_cache(maxsize=128)
        def shape(text):
            with TTFont(path,fontNumber=face,lazy=True) as font:
                return _simple_opentype_shape(font,text)
        return cmap,shape
    @lru_cache(maxsize=1)
    def shaper():
        return hb.Font(hb.Face(path.read_bytes(),face))

    def shape(text):
        buffer = hb.Buffer()
        buffer.add_str(text)
        buffer.guess_segment_properties()
        hb.shape(shaper(),buffer)
        glyphs = buffer.glyph_infos
        if not glyphs or any(g.codepoint==0 for g in glyphs):
            return False
        if len(glyphs)==1:
            return True
        import unicodedata
        return ('\u200d' not in text and any(unicodedata.combining(c) for c in text) and
                any(pos.x_advance==0 and pos.y_advance==0 for pos in buffer.glyph_positions))
    return cmap,shape


def file_sequence_coverage(path, face, fragment, visible=None):
    path = Path(path)
    def face_data():
        return _sequence_face(path,face,_file_stamp(path))
    return sequence_coverage(fragment,visible or _points(path,face).__contains__,
                             lambda b,s:variation_supported(face_data()[0],b,s),
                             lambda text: shape(text) if (shape := face_data()[1]) else None)


def _supported_fragments(row, fragments, points):
    supported = set()
    for fragment in fragments:
        if needs_sequence_check(fragment):
            if any(font_excludes(c,row.get('exclude',''),tuple(row.get('exclude_name_prefixes',()))) for c in fragment):
                continue
            coverage = file_sequence_coverage(row['path'],row.get('face',0),fragment)
            if coverage['covered'] or (not has_confirmed_gap(coverage) and not needs_exact_sequence(fragment)):
                supported.add(fragment)
        elif all(not requires_glyph(c) or ord(c) in points for c in fragment):
            supported.add(fragment)
    return frozenset(supported)


def _face_coverage(wanted,points,fragments,supported):
    summary = _coverage(wanted,points)
    gaps = sorted(fragments-supported)
    summary.update(missing_fragments=gaps,uncovered_fragment_count=len(gaps),needs_fallback=bool(gaps))
    return summary


def select_single_face(text, fonts):
    """Prefer complete shaped runs, breaking equal scores by scalar coverage and original order."""
    fragments = {f for f in _fragments(text) if any(requires_glyph(c) for c in f)}
    wanted = {ord(c) for f in fragments for c in f if requires_glyph(c)}
    best,score = None,(-1,-1)
    for row in fonts:
        points = _covered(row,wanted)
        supported = _supported_fragments(row,fragments,points)
        rank = (len(supported),len(points))
        if rank>score:
            best,score = dict(row,coverage=_face_coverage(wanted,points,fragments,supported)),rank
        if supported==fragments:
            break
    return best


def _resolve_fragments(fragments, preferred, *, paths=None, seek_single_face=True):
    counts = {f:n for f,n in fragments.items() if any(requires_glyph(c) for c in f)}
    required = set(counts)
    wanted = {ord(c) for part in counts for c in part if requires_glyph(c)}

    def searchable(part):
        # Keep noncharacters visible in the coverage report. System fonts
        # cannot supply text glyphs for these reserved Unicode values.
        return not any(0xfdd0 <= point <= 0xfdef or point & 0xffff >= 0xfffe
                       for point in map(ord, part))

    def candidates():
        for row in preferred:
            yield row,_covered(row,wanted),True
        if not any(searchable(part) for part in required):
            return
        if paths is None:
            with _directory_lock:
                fallback_paths = installed_paths()
        else:
            fallback_paths = paths
        for path in fallback_paths:
            if paths is None:
                # lru_cache alone lets every cold caller decode the same cmap.
                with _directory_lock:
                    inventory = _fallback_faces(path)
            else:
                inventory = faces(path)
            for index,family,points in inventory:
                yield dict(path=str(path),face=index,family=family),wanted.intersection(points),False

    selected,choices = [],{}
    for row,points,preferred_face in candidates() if required else ():
        supported = _supported_fragments(row,counts,points)
        key = supported,frozenset(points)
        if (not supported and not points) or key in choices:
            continue
        choices[key] = row
        if required.intersection(supported) and (preferred_face or required<=supported):
            selected.append(key)
            required.difference_update(supported)
        if len(supported)==len(counts) or not required and not seek_single_face:
            break
    while required and choices:
        best = max(choices,key=lambda key:sum(counts[f] for f in required.intersection(key[0])))
        if not required.intersection(best[0]):
            break
        selected.append(best)
        required.difference_update(best[0])
    best = max(choices,key=lambda key:(len(key[0]),len(key[1])),default=None)
    if best is not None and best not in selected:
        selected.append(best)
    present = set().union(*(points for _,points in selected))
    for key in choices:
        if key[1]-present:
            selected.append(key)
            present.update(key[1])
    all_fragments = set(counts)
    rows = [dict(choices[key],coverage=_face_coverage(wanted,key[1],all_fragments,key[0])) for key in selected]
    for row in rows:
        if 'weight' not in row:
            metadata = _metadata(Path(row['path']))
            if 0<=row.get('face',0)<len(metadata):
                face = metadata[row.get('face',0)]
                row.update(weight=face['weight'],style='italic' if face['italic'] else 'normal')
    summary = _face_coverage(wanted,present,all_fragments,all_fragments-required)
    summary['uncovered_fragment_count'] = sum(counts[f] for f in required)
    return dict(fonts=rows,coverage=summary,single_face=rows[selected.index(best)] if best else None)


def _complete(text, preferred):
    return _resolve_fragments(_fragments(text), preferred)['fonts']


def resolve_font_samples(samples, family='', style=''):
    """Assess independent startup strings without creating synthetic shaping runs."""
    fragments = Counter()
    for sample in samples:
        fragments.update(_translation_fragments(sample))
    return _resolve_fragments(fragments, system_fonts(family,style) if family else [])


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
            store.prepare_source(source)
            path = store.source_path(source)
        else:
            raise ValueError('Unknown presentation font descriptor')
        metadata = _metadata(path) if path is not None else ()
        if metadata:
            descriptor = dict(path=str(path),face=0,family=metadata[0]['family'],exclude=row['exclude'],private=True,
                              weight=metadata[0]['weight'],style='italic' if metadata[0]['italic'] else 'normal')
            if row.get('exclude_name_prefixes'):
                descriptor['exclude_name_prefixes'] = row['exclude_name_prefixes']
            candidates.append(descriptor)
    return candidates


# Startup packs and the presentation service share the active host policy.
_policy_lock = RLock()
_active_store = None
_launch_inputs = None
_generations = {}
_default_fonts = {}


def _default_font_key(config, store):
    settings = config.get('font_adaptation') or {}
    enabled = bool(settings.get('enabled'))
    override = (settings.get('overrides',{}).get(language(config['target_lang'])['id'],{}).get('sans') or {}
                if enabled else {})
    return (config['target_lang'], config['font_family'], config.get('embedded_font_style',''),
            enabled, override.get('family'), override.get('style'), bool(enabled and store and store.policy.available))


def invalidate_default_fonts():
    global _default_fonts
    with _policy_lock:
        _default_fonts = {}


def warm_default_fonts(config, text):
    """Resolve startup faces through the same policy as per-line plans."""
    with _policy_lock:
        cache, store = _default_fonts, _active_store
    key = _default_font_key(config,store)
    rows = (translation_fonts(text,config,store) if key[-1]
            else resolve_fonts(text,key[1],key[2])['fonts'])
    with _policy_lock:
        if cache is _default_fonts:
            if len(cache) >= 8 and key not in cache:
                cache.pop(next(iter(cache)))
            cache[key] = rows
    return rows


def ready_default_fonts(config, game):
    """Read a warm plan only. An empty list leaves the game's font available."""
    with _policy_lock:
        store, cache = _active_store, _default_fonts
    key = _default_font_key(config,store)
    with _policy_lock:
        rows = cache.get(key, ()) if cache is _default_fonts else ()
    if not rows:
        return []
    plan = dict(fonts=deepcopy(rows), layout_policy=config['layout_policy'], source_fonts={},
                font_generation=font_generation(game, config))
    return _launch_fonts(plan, (game, key[0]))

def attach_store(store, launch_inputs):
    global _active_store, _launch_inputs
    with _policy_lock:
        invalidate_default_fonts()
        _active_store, _launch_inputs = store, launch_inputs
    def detach():
        global _active_store, _launch_inputs
        with _policy_lock:
            if _active_store is store:
                invalidate_default_fonts()
                _active_store, _launch_inputs = None, None
    return detach


def font_generation(game, config, *, renew=False, minimum=0):
    from fonts import embedded_config, game_layout_policy
    if 'embedded_font_style' not in config:
        config = embedded_config(config,game)
    signature = (config['target_lang'],config['font_family'],config['embedded_font_style'],config['font_adaptation'],
                 config.get('layout_policy') or game_layout_policy(config,game))
    with _policy_lock:
        previous = _generations.get(game)
        if renew or previous is None or previous[0] != signature:
            _generations[game] = signature,max(minimum,previous[1]+1 if previous else 0,monotonic_ns() // 1000)
        elif minimum > previous[1]:
            _generations[game] = signature,minimum
        return _generations[game][1]


def startup_font_plan(samples, config, game):
    from fonts import game_layout_policy
    epoch = font_generation(game,config)
    fragments = Counter()
    for sample in samples:
        fragments.update(_translation_fragments(sample))
    # Publishing a pack also prepares the fallback used before any per-line
    # asynchronous font request. Do this once at compilation, not per paint.
    warm_default_fonts(config, ''.join(sorted(set(''.join(
        PLACEHOLDER_PATTERN.sub('', sample) for sample in samples)))))
    with _policy_lock:
        store = _active_store
    return dict(_translation_plan(fragments,config,store),
                source_fonts=translation_font_styles(config,store,game) if store else {},
                font_generation=epoch,layout_policy=config.get('layout_policy') or game_layout_policy(config,game))


def resolve_translation_fonts(text, config, store):
    from renpylens_semantics.typography import layout_policy
    return dict(_translation_plan(_translation_fragments(text),config,store),
                layout_policy=layout_policy(config.get('layout_policy')))


def _translation_plan(fragments, config, store, *, seek_single_face=True):
    """Execute native style descriptors, then ordinary missing-script fallback."""
    settings = config.get('font_adaptation',{})
    if not any(requires_glyph(c) for part in fragments for c in part):
        return _resolve_fragments(fragments, ())
    if settings.get('enabled') and store:
        try:
            override = settings.get('overrides',{}).get(language(config['target_lang'])['id'],{}).get('sans') or {}
            inputs = (config['target_lang'], config['font_family'], override.get('family'), override.get('style',''))
            preferred = store.presentation_candidates(inputs, lambda ready, token: _font_files(
                store.policy.call('presentation.candidates', dict(catalog=catalog(), config={
                    'target_lang':config['target_lang'], 'font_family':config['font_family'],
                    'font_adaptation':settings}, ready=ready), token=token), store))
            return _resolve_fragments(fragments, preferred, seek_single_face=seek_single_face)
        except ServiceError as error:
            if not _is_optional_font_error(error):
                raise
    return _resolve_fragments(fragments,system_fonts(config['font_family'],config.get('embedded_font_style','')),
                              seek_single_face=seek_single_face)


OPTIONAL_FONT_ERRORS = ('FONT_ADAPTATION_UNAVAILABLE','FEATURE_UNAVAILABLE','MEMBERSHIP_REQUIRED',
                        'SERVICE_UNAVAILABLE','PLUGIN_STOPPED')


def _is_optional_font_error(error):
    if error.code in OPTIONAL_FONT_ERRORS:
        return True
    # Provider invalidation and caller cancellation share the same RPC code.
    caller = call_cancelled.get()
    return error.code == 'CANCELLED' and not (caller is not None and caller.is_set())


def translation_fonts(text, config, store):
    return _translation_plan(_translation_fragments(text),config,store,seek_single_face=False)['fonts']


def translation_font_styles(config, store, game_id):
    """Prepare reusable renderer candidates keyed by the game's font aliases."""
    settings = config.get('font_adaptation',{})
    policy = store.policy
    choices = settings.get('overrides',{}).get(language(config['target_lang'])['id'],{})
    automatic = settings.get('enabled') and policy.available
    if not choices and not automatic:
        return {}
    token = policy.capture() if automatic else None
    styles = {}
    ready = store.presentation_ready_faces() if automatic else {}
    for source in store.game_fonts(game_id):
        if source.get('symbol_map'):
            continue
        if not (source['confident'] or source['override']):
            continue
        selected = choices.get(source['override'] or source['category'])
        files = system_fonts(**selected) if selected else []
        if automatic:
            try:
                plan = policy.call('render.candidates',dict(
                    catalog=catalog(),ready=ready,settings=settings,text='',reusable=True,
                    target_lang=config['target_lang'],category=source['category'],
                    rows=[source],reference={'id':source['id']}),token=token)
                files = _font_files(plan['candidates'] if isinstance(plan,dict) else plan,store,source)
            except ServiceError as error:
                if not _is_optional_font_error(error):
                    raise
                automatic = False
        if files:
            styles.update((alias,files) for alias in source['aliases'])
    return styles


def styled_presentation_units(units, config, store, game_id, game_root='', *, engine=''):
    """Prefer a covering, matched face for each independently rendered unit."""
    system_only = engine in ('kirikiri2', 'flash_avm1')
    paths = registered_font_paths() if system_only else ()
    registered = set(paths)

    def usable(fonts):
        return ([font for font in fonts if not font.get('private') and font.get('path') and Path(font['path']) in registered]
                if system_only else fonts)

    # Legacy host plans can carry an unscored list or reuse a batch-wide
    # list. Bind the score to the actual unit before it crosses into a guest.
    def with_single_face(unit):
        if ((unit.get('typography') or {}).get('font') or {}).get('symbol_map'):
            return dict(unit,fallback_fonts=[])
        if not unit.get('translation') or ('fallback_fonts' not in unit and not system_only):
            return unit
        fonts = unit.get('fallback_fonts', [])
        text = unit['translation']
        if system_only:
            reference = (unit.get('typography') or {}).get('font') or {}
            family = reference.get('family') or reference.get('name')
            candidates = usable(fonts)
            if not candidates and family:
                candidates = usable(system_fonts(family))
            face = _resolve_fragments(_fragments(text), candidates, paths=paths)['single_face']
            unit = dict(unit, fallback_fonts=[face] if face else [])
        else:
            face = select_single_face(text, fonts)
        if face:
            return dict(unit, single_face=face, **({'coverage':face['coverage']} if system_only else {}))
        wanted = {ord(c) for c in set(text) if requires_glyph(c)}
        return {**unit, 'single_face':None, 'coverage':_coverage(wanted,set())}

    from fonts import game_layout_policy
    layout = config.get('layout_policy') or game_layout_policy(config,game_id)
    def with_layout(unit):
        unit = dict(unit,layout_policy=layout)
        if unit.get('fallback_fonts'):
            first,*rest = unit['fallback_fonts']
            unit['fallback_fonts'] = [dict(first,layout_policy=layout)]+rest
        return unit
    units = [with_single_face(unit) for unit in units]
    settings, policy = config.get('font_adaptation', {}), store.policy
    choices = settings.get('overrides',{}).get(language(config['target_lang'])['id'],{})
    automatic = settings.get('enabled') and policy.available
    if not automatic and not choices:
        return [with_layout(u) for u in units]
    inputs = [(unit, observed_font((unit.get('typography') or {}).get('font'), game_root))
              for unit in units]
    if not any(font for _, font in inputs):
        return [with_layout(u) for u in units]
    token = policy.capture() if automatic else None
    data = catalog()
    presets = language(config['target_lang'])['presets']
    ready = prepared_faces(store, catalog())
    records = {alias:row for row in store.game_fonts(game_id) for alias in row['aliases']
               if row['confident'] or row['override']}

    def adapt(method, params):
        nonlocal automatic
        try:
            return policy.call(method, params, token=token)
        except ServiceError as error:
            if not _is_optional_font_error(error):
                raise
            automatic = False
            return None

    resolved = {}
    result = []
    for unit, font in inputs:
        if not font or font.get('symbol_map'):
            result.append(unit)
            continue
        text = unit.get('translation', '')
        key = (font['id'], text)
        if key not in resolved:
            record = records.get(font['id'])
            if record:
                category, known = record['override'] or record['category'], True
            else:
                classification = adapt('classify', dict(catalog=data, metadata=font)) if automatic else None
                category, known = classification or (
                    {'css:serif':'serif','css:fantasy':'fantasy','css:cursive':'hand'}.get(font['id'],'sans'), True)
            face = None
            selected = choices.get(category)
            if text and selected:
                face = select_single_face(text,usable(system_fonts(**selected)))
                if face and face['coverage']['needs_fallback']:
                    face = None
            if text and known and automatic and not face:
                plan = adapt('render.candidates', dict(catalog=data, ready=ready,
                    settings=settings, text=text, category=category, target_lang=config['target_lang'],
                    rows=[record] if record else [], reference=font))
                if automatic:
                    descriptors = plan['candidates'] if isinstance(plan, dict) else plan
                    preferred = _font_files([row for row in descriptors
                        if (not system_only or row['kind'] == 'system') and
                        (row['kind'] != 'asset' or row['id'] in presets[category]['assets'])], store, record)
                    candidate = select_single_face(text, usable(preferred))
                    if candidate and candidate['coverage']['required_count'] and not candidate['coverage']['needs_fallback']:
                        face = candidate
            resolved[key] = face
        face = resolved[key]
        if face:
            if system_only:
                unit = dict(unit, coverage=face['coverage'])
            result.append({**unit, 'font_adapted':True, 'single_face':face, 'fallback_fonts':[face] +
                [row for row in unit.get('fallback_fonts', []) if
                 (row.get('path'), row.get('face')) != (face['path'], face['face'])]})
        else:
            result.append(unit)
    return [with_layout(u) for u in result]
