"""Qt font registration, explicit fallback and previews used by the overlay."""
import base64
import unicodedata
import json
import re
from PyQt5.QtCore import QByteArray, QBuffer, QIODevice, Qt
from PyQt5.QtGui import (QFont, QFontDatabase, QFontInfo, QRawFont, QTextCharFormat, QTextFormat,
                         QTextCursor, QTextDocument, QImage, QPainter, QColor, QAbstractTextDocumentLayout)
from fonts.store import FontStore, catalog, language, required_characters
from fonts.selection import font_segments
from fonts.file_faces import (clear_caches, covered_fragments, file_coverage, installed_signature,
                              prepare_materials, read_face, system_signature)
from renpylens_semantics.font_coverage import needs_sequence_check, requires_glyph, sequence_coverage, variation_supported


def resolve_font_family(font):
    """Bind localized family aliases before Qt matches a later italic style."""
    result = QFont(font)
    family = QFontInfo(result).family()
    if family:
        result.setFamily(family)
    return result


def clusters(text):
    """Keep marks/joiners with their base, and joining scripts in one run."""
    from PyQt5.QtCore import QTextBoundaryFinder
    finder = QTextBoundaryFinder(QTextBoundaryFinder.Grapheme,text)
    # Qt returns UTF-16 positions; wire/storage offsets use code points.
    positions, length = {0:0}, 0
    for index, char in enumerate(text,1):
        length += 2 if ord(char)>0xffff else 1
        positions[length] = index
    start = 0
    finder.toStart()
    while (stop := finder.toNextBoundary()) >= 0:
        end = positions[stop]
        yield text[start:end]
        start = end


def shaping_fragments(text):
    """Never split a Qt grapheme or a shared renderer shaping run."""
    from renpylens_semantics.font_coverage import shaping_fragments as shared_fragments
    boundaries = {end for _,end in shared_fragments(text)}
    start = end = 0
    for piece in clusters(text):
        end += len(piece)
        if end in boundaries:
            yield start,end
            start = end


class NativeFonts:
    def __init__(self, store=None, *, planner=None, compute=None):
        self.store = store or FontStore()
        self.registered, self.coverage, self.family_files = {}, {}, {}
        self.registrations = {}
        self.settings = {'enabled':False,'overrides':{}}
        self.target_lang = 'English'
        self.default_font = QFont()
        self.planner = planner
        self.compute = compute

    def configure(self, config):
        old = getattr(self,'_config_key',None)
        from fonts import overlay_choice
        library = config.get('plugins',{}).get('renpylens.fonts',{})
        library_key = (tuple(library.get('local_files',())), library.get('directory_revision',0))
        if getattr(self,'_library_key',library_key) != library_key:
            if self.compute is not None:
                self.compute.invalidate()
            else:
                clear_caches()
            self.family_files.clear()
            self.coverage.clear()
            for signature, registration in list(self.registrations.items()):
                from pathlib import Path
                path = Path(signature[0])
                if not path.is_file() or path.stat().st_mtime_ns != signature[1]:
                    QFontDatabase.removeApplicationFont(registration)
                    self.registered.pop(signature, None)
                    del self.registrations[signature]
        self._library_key = library_key
        choice = overlay_choice(config)
        overrides = config.get('font_adaptation',{}).get('overrides',{})
        self.settings = {'enabled':choice is None, 'overrides':{k:v for k,v in overrides.items() if not k.startswith('@')}}
        self._config_key = json.dumps([self.settings,choice,config.get('font_family'),config.get('target_lang'),
                                       config.get('font_size'),config.get('font_bold'),library_key],sort_keys=True)
        self.target_lang = config.get('target_lang','English')
        self.default_font = QFont(choice or config.get('font_family',''),config.get('font_size',22))
        self.default_font.setBold(config.get('font_bold',False))
        self.default_font = resolve_font_family(self.default_font)
        if old != self._config_key and self.planner is not None and hasattr(self.planner,'invalidate'):
            self.planner.invalidate()
        return old != self._config_key

    def system(self):
        from fonts.presentation import directory_aliases
        from i18n import manager
        locale = manager().locale
        if self.compute is not None:
            return self.compute.directory(self.store.root, locale)
        return directory_aliases(self.store, locale)

    def font(self, path, face=0):
        if path is None or not path.is_file():
            return None
        signature = (str(path),path.stat().st_mtime_ns,face)
        if signature not in self.registered:
            return self.register_data(signature,self.read_face(signature))
        return QFont(self.registered[signature])

    read_face = staticmethod(read_face)
    installed_signature = staticmethod(installed_signature)
    file_coverage = staticmethod(file_coverage)

    def register_data(self, signature, data):
        if signature not in self.registered:
            identity = QFontDatabase.addApplicationFontFromData(QByteArray(data))
            families = QFontDatabase.applicationFontFamilies(identity)
            if not families:
                return None
            font = QFont(families[0])
            raw = QRawFont(QByteArray(data),22,QFont.PreferDefaultHinting)
            font.setWeight(raw.weight())
            font.setStyle(raw.style())
            font.setStyleName(raw.styleName())
            font.setStyleStrategy(QFont.NoFontMerging)
            self.registrations[signature] = identity
            self.registered[signature] = font
            self.family_files[font.family(),font.styleName()] = signature
            self.family_files.setdefault((font.family(),''),signature)
        return QFont(self.registered[signature])

    def coverage_check(self, font):
        font = QFont(font)
        font.setPointSizeF(self.default_font.pointSizeF())
        raw = QRawFont.fromFont(font)
        return self.raw_coverage(raw,font)

    def raw_coverage(self, raw, font=None):
        signature = (raw.familyName(),raw.styleName(),bytes(raw.fontTable('head')))
        known = self.coverage.setdefault(signature,{})
        def visible(point):
            glyphs = raw.glyphIndexesForString(chr(point))
            return raw.supportsCharacter(point) and bool(glyphs) and all(glyphs) and any(
                not raw.boundingRect(glyph).isEmpty() for glyph in glyphs)
        def shaped(text):
            from PyQt5.QtGui import QTextLayout,QFontMetricsF
            if font is None:
                return None
            layout = QTextLayout(text,font)
            layout.beginLayout()
            line = layout.createLine()
            layout.endLayout()
            runs = line.glyphRuns()
            if not runs or any(self.signature(run.rawFont())!=self.signature(raw) for run in runs):
                return False
            glyphs = [glyph for run in runs for glyph in run.glyphIndexes()]
            if not glyphs or not all(glyphs):
                return False
            if len(glyphs)==1:
                return True
            base = ''.join(c for c in text if not unicodedata.category(c).startswith('M'))
            return bool(base!=text and '\u200d' not in text and
                        abs(line.naturalTextWidth()-QFontMetricsF(font).horizontalAdvance(base))<1)
        def covers(text):
            if text not in known:
                if len(known)>=1024:
                    known.clear()
                known[text] = sequence_coverage(text,visible,
                    lambda b,s:variation_supported(bytes(raw.fontTable('cmap')),b,s),shaped)['covered']
            return known[text]
        return covers

    def covers(self, font, text):
        check = self.coverage_check(font)
        return all(check(text[a:b]) for a,b in shaping_fragments(text))

    def materialize(self, descriptor, game_id=''):
        """Execute a restricted resource descriptor; never accept plugin paths."""
        kind = descriptor['kind']
        if kind == 'default':
            return QFont(self.default_font)
        if self.compute is not None:
            installed = self._qt_system_font(descriptor) if kind == 'system' else None
            return installed if installed is not None else self.planner.local_font(descriptor, game_id)
        if kind == 'system':
            database = QFontDatabase()
            family, style = descriptor['family'],descriptor['style']
            if family.startswith(('system-face:','import:','RL Local ')):
                from pathlib import Path
                signature = self.system_signature(family,style)
                return self.font(Path(signature[0]),signature[2]) if signature else None
            if family not in database.families() or (style and style not in database.styles(family)):
                from pathlib import Path
                from fonts.presentation import system_fonts, system_face_id, _metadata
                rows = system_fonts(family, style, store=self.store)
                if not rows:
                    return None
                row = rows[0]
                path, index = Path(row['path']), row['face']
                if style and style.casefold() not in _metadata(path)[index]['styles']:
                    return None
                return self.materialize(dict(kind='system', family=system_face_id(path,index), style=style))
            font = database.font(family,style,22) if style else QFont(family,22)
            font.setStyleStrategy(QFont.NoFontMerging)
            return font
        if kind == 'asset':
            identity, weight = descriptor['id'],descriptor['weight']
            if identity not in catalog()['assets'] or not isinstance(weight,int):
                raise ValueError('Unknown font resource')
            return self.font(self.store.prepared_path(identity,weight))
        if kind == 'source':
            row = self.store.source(game_id,{'id':descriptor['id']})
            return self.font(self.store.source_path(row))
        raise ValueError('Unknown font descriptor')

    def _qt_system_font(self, row):
        family, style = row['family'], row['style']
        if family.startswith(('system-face:', 'import:', 'RL Local ')):
            return None
        database = QFontDatabase()
        if family not in database.families() or (style and style not in database.styles(family)):
            return None
        font = database.font(family, style, 22) if style else QFont(family, 22)
        font.setStyleStrategy(QFont.NoFontMerging)
        return font

    def prepare_materials(self, candidates, game):
        qt_faces = [row['kind'] == 'system' and self._qt_system_font(row) is not None for row in candidates]
        args = candidates, game, self.default_font.family(), self.family_files.copy(), qt_faces
        if self.compute is not None:
            return self.compute.prepare(self.store.root, *args)
        return prepare_materials(self.store, *args)

    def system_signature(self, family, style):
        return system_signature(self.store, family, style, self.family_files)

    def registered_fonts(self, candidates, materials):
        result = []
        for row, item in zip(candidates, materials):
            if row['kind'] == 'default':
                font = QFont(self.default_font)
            elif item and item[1] is not None:
                font = self.register_data(*item)
            else:
                font = self._qt_system_font(row) if row['kind'] == 'system' else None
            result.append(font)
        return result

    def material_coverage(self, materials, fragments):
        signatures = [item[0] if item else None for item in materials]
        if self.compute is not None:
            return self.compute.coverage(signatures, fragments)
        return covered_fragments(signatures, fragments)

    def facts(self, params, candidates, fonts=None, materials=None):
        if fonts is None:
            fonts = [self.materialize(row,params.get('game_id','')) for row in candidates]
        fragments = list(shaping_fragments(params['text']))
        if materials is not None:
            coverage = self.material_coverage(materials, [params['text'][a:b] for a,b in fragments])
        else:
            checks = [self.coverage_check(font) if font is not None else None for font in fonts]
            coverage = [[check is not None and check(params['text'][a:b]) for check in checks] for a,b in fragments]
        return fonts,dict(text=params['text'],candidates=candidates,fragments=fragments,coverage=coverage)

    def bind(self, fonts, candidates, materials):
        def resolve(text):
            fragments = list(shaping_fragments(text))
            pieces = list(dict.fromkeys(text[a:b] for a,b in fragments))
            coverage = dict(zip(pieces, self.material_coverage(materials, pieces)))
            ranges = font_segments(text,candidates,fragments,lambda index, _, fragment: coverage[fragment][index])
            return [dict(start=row['start'],end=row['end'],identity=row['identity'],font=fonts[row['candidate']],
                         face=materials[row['candidate']][0][2] if materials[row['candidate']] else None)
                    for row in ranges]
        return resolve

    def plan_request(self, text='', *, category='sans', game_id='', reference=None, original=False,
                     target_lang=None, selected=None, group=()):
        return dict(text=text,category=category,game_id=game_id,reference=reference,original=original,
            target_lang=target_lang or self.target_lang,selected=selected,group=list(group))

    def warm(self, game_id, typographies, *, show_original):
        if not self.settings.get('enabled'):
            return
        for typography in typographies:
            group = typography.get('font_group', ())
            references = [(typography.get('font'), group)]
            if typography.get('speaker_font'):
                references.append((typography['speaker_font'], ()))
            references.extend((span.get('font', typography.get('font')), group)
                              for span in typography.get('spans', ()))
            for reference, fallback in references:
                for original in ((False, True) if show_original else (False,)):
                    self.planner.warm(self.plan_request(game_id=game_id, reference=reference,
                                                        original=original, group=fallback))

    def caption_base_font(self, reference):
        font = QFont(self.default_font)
        if not reference:
            return font
        weight = reference.get('weight', 400)
        if weight == 400:
            # A plain Ren'Py Text can report 400 while selecting an ExtraBold
            # file. Use the exposed face name until the resource is available.
            faces = (reference.get('style') or '', (reference.get('name') or '').rsplit('.', 1)[0])
            styles = tuple(re.sub(r'[^a-z]', '', face.lower()).removesuffix('italic').removesuffix('oblique')
                           for face in faces)
            for label, value in (('extrabold', 800), ('ultrabold', 800), ('semibold', 600), ('demibold', 600),
                                 ('black', 900), ('heavy', 900), ('bold', 700), ('medium', 500),
                                 ('extralight', 200), ('ultralight', 200), ('light', 300), ('thin', 100)):
                if any(style.endswith(label) for style in styles):
                    weight = value
                    break
        if isinstance(weight, (int, float)) and 100 <= weight <= 900:
            weights = (QFont.Thin, QFont.ExtraLight, QFont.Light, QFont.Normal, QFont.Medium,
                       QFont.DemiBold, QFont.Bold, QFont.ExtraBold, QFont.Black)
            font.setStyleName('')
            preferred = weights[round(weight / 100) - 1]
            font.setWeight(max(font.weight(), preferred) if self.default_font.bold() else preferred)
        return font

    def segments(self, text, *, caption_base=False, **options):
        params = self.plan_request(text, **options)
        planned = self.planner(params) if self.planner is not None and not caption_base else None
        if planned is None:
            # Ordinary selected font remains usable while preparation is pending
            # or the optional provider is absent. Qt performs its usual fallback.
            font = self.caption_base_font(params['reference']) if caption_base else QFont(self.default_font)
            planned = [dict(start=0,end=len(text),font=font,identity='display-default')] if text else []
        result = []
        for segment in planned:
            font = QFont(segment['font'])
            font.setPointSizeF(self.default_font.pointSizeF())
            file = self.family_files.get((font.family(),font.styleName()))
            result.append(dict(segment,font=font,face=segment.get('face',file[2] if file else None),
                               qt_weight=font.weight(),style=font.styleName(),italic=font.italic()))
        return result

    def formats(self, text, typography, spans, *, game_id='', original=False, category='sans', target_lang=None,
                selected=None, caption_base=False):
        from renpylens_sdk.typography import checked_spans
        typography = typography or {}
        spans = checked_spans(text,spans)
        if spans:
            fragments = list(shaping_fragments(text))
            spans = checked_spans(text,[{**span,
                'start':next(start for start,end in fragments if start<=span['start']<end),
                'end':next(end for start,end in fragments if start<span['end']<=end)} for span in spans])
        ranges, previous = [], 0
        for span in spans:
            if previous < span['start']:
                ranges.append((previous,span['start'],typography.get('font')))
            ranges.append((span['start'],span['end'],span.get('font',typography.get('font'))))
            previous = span['end']
        if previous < len(text):
            ranges.append((previous,len(text),typography.get('font')))
        result = []
        for start,end,reference in ranges:
            for segment in self.segments(text[start:end],category=category,game_id=game_id,reference=reference,
                                         original=original,target_lang=target_lang,selected=selected,
                                         group=typography.get('font_group',()),caption_base=caption_base):
                result.append({**segment,'start':start+segment['start'],'end':start+segment['end']})
        return result

    def insert(self, cursor, text, typography=None, spans=(), *, game_id='', original=False, italic=False,
               category='sans',target_lang=None,selected=None,caption_base=False):
        segments = self.formats(text,typography,spans,game_id=game_id,original=original,
                                category=category,target_lang=target_lang,selected=selected,caption_base=caption_base)
        for segment in segments:
            fmt = QTextCharFormat()
            fmt.setFont(segment['font'])
            if original:
                fmt.clearProperty(QTextFormat.FontPointSize)
                fmt.setProperty(QTextFormat.FontSizeAdjustment, -1)
            if italic:
                fmt.setFontItalic(True)
            cursor.insertText(text[segment['start']:segment['end']],fmt)

        return segments

    def preview(self, params):
        target = params.get('target_lang',self.target_lang)
        text = params.get('text') or language(target)['sample']
        category = params.get('category','sans')
        if category not in catalog()['categories']:
            raise ValueError('Unknown font category')
        document = QTextDocument()
        document.setDefaultFont(self.default_font)
        document.setDocumentMargin(18)
        cursor = QTextCursor(document)
        game_id, reference = params.get('game_id',''), None
        if params.get('font_id'):
            reference = {'id':params['font_id']}
        selected = {'family':params['family'],'style':params.get('style','')} if params.get('family') else None
        planned = [] if selected and params.get('local_only') else self.formats(
            text,{'font':reference},(),game_id=game_id,category=category,target_lang=target,
            original=params.get('original',False),selected=selected)
        if selected and not params.get('original') and all(s['identity']=='display-default' for s in planned):
            font = self.materialize(dict(kind='system',**selected))
            if font and params.get('local_only'):
                font.setStyleStrategy(QFont.PreferDefault)
            planned = [dict(start=0,end=len(text),font=font or self.default_font,
                            identity=selected['family'] if font else 'display-default')]
        expected = {}
        for segment in planned:
            fmt = QTextCharFormat(); fmt.setFont(segment['font'])
            piece = text[segment['start']:segment['end']]
            cursor.insertText(piece,fmt)
            expected[self.signature(QRawFont.fromFont(segment['font']))] = segment['identity']
        document.setTextWidth(600)
        # Query the laid-out glyphs at UTF-16 cursor positions, including Qt's
        # implicit fallback. Keep the original document shaping intact.
        document.size()
        primary = (('system:'+selected['family']+'/'+selected['style']) if selected else
                   (reference or {}).get('id') if params.get('original') else language(target)['presets'][category]['assets'][0])
        gaps, substitutes = [], []
        utf16 = 0
        for segment in planned:
            intended = QRawFont.fromFont(segment['font'])
            secondary = (not params.get('original') and
                (bool(selected) or segment['identity'] in catalog()['assets'] or segment['identity']=='display-default') and
                segment['identity'] not in (primary, selected and selected['family']))
            for cluster in clusters(text[segment['start']:segment['end']]):
                length = len(cluster.encode('utf-16-le')) // 2
                block = document.findBlock(utf16)
                runs = block.layout().glyphRuns(utf16-block.position(),length) if block.isValid() else []
                utf16 += length
                if not any(requires_glyph(c) for c in cluster):
                    continue
                fallback = any(run.rawFont() != intended for run in runs)
                covered = bool(runs) and all(0 not in run.glyphIndexes() for run in runs)
                if covered:
                    covered = all(any(run.rawFont().familyName() and run.rawFont().supportsCharacter(ord(c)) for run in runs)
                                  for c in cluster if requires_glyph(c))
                if covered and needs_sequence_check(cluster):
                    if fallback:
                        actual = runs[0].rawFont()
                        actual_font = QFont(actual.familyName())
                        actual_font.setStyleName(actual.styleName())
                        covered = all(run.rawFont() == actual for run in runs) and self.raw_coverage(actual,actual_font)(cluster)
                    else:
                        covered = self.covers(segment['font'], cluster)
                if not covered:
                    gaps.append(cluster)
                elif secondary or fallback:
                    substitutes.append(cluster)
        if gaps or substitutes:
            # These examples are part of the preview bitmap on legacy clients.
            # Use code points as well so a missing glyph is always identifiable.
            cursor.movePosition(QTextCursor.End)
            for examples, color, marker in ((substitutes,'#ffc46b','↳'),(gaps,'#ff9696','×')):
                if examples:
                    fmt = QTextCharFormat()
                    fmt.setForeground(QColor(color))
                    fmt.setFont(self.default_font)
                    values = list(dict.fromkeys(examples))[:12]
                    summary = ' '.join(values) if marker=='↳' else ' '.join(
                        '+'.join('U+%04X'%ord(c) for c in value) for value in values)
                    cursor.insertBlock()
                    cursor.insertText(marker+' '+summary,fmt)
        image = QImage(600,max(88,int(document.size().height())+12),QImage.Format_ARGB32_Premultiplied)
        image.fill(QColor('#1d2029'))
        painter = QPainter(image)
        palette = document.defaultStyleSheet()
        document.setDefaultStyleSheet(palette)
        context = QAbstractTextDocumentLayout.PaintContext()
        context.palette.setColor(context.palette.Text,QColor('#f1ebe0'))
        document.documentLayout().draw(painter,context)
        painter.end()
        output = QByteArray(); buffer = QBuffer(output); buffer.open(QIODevice.WriteOnly)
        image.save(buffer,'PNG')
        audits, missing, unexpected = [], 0, 0
        block = document.begin()
        while block.isValid() and block.position() < len(text.encode('utf-16-le'))//2:
            layout = block.layout()
            for glyphs in layout.glyphRuns(0,block.length()-1):
                indexes = list(glyphs.glyphIndexes())
                raw = glyphs.rawFont()
                missing += indexes.count(0)
                identity = expected.get(self.signature(raw),'system-fallback')
                unexpected += int(identity=='system-fallback')
                audits.append({'family':raw.familyName(),'style':raw.styleName(),'glyphs':indexes,'font_id':identity})
            block = block.next()
        return {'image':'data:image/png;base64,'+base64.b64encode(bytes(output)).decode('ascii'),
                'glyph_runs':audits,'missing':max(missing,len(gaps)),'text':text,'unexpected_fallback':unexpected,
                'ready':not gaps and not substitutes and not missing and not unexpected and all(s['identity']!='display-default' for s in planned)}

    @staticmethod
    def signature(raw):
        import hashlib
        return hashlib.sha256(b''.join(bytes(raw.fontTable(name)) for name in ('head','maxp','name'))).hexdigest()

    def check(self, params):
        if self.planner is None:
            from renpylens_sdk.contracts import ServiceError
            raise ServiceError('FONT_ADAPTATION_UNAVAILABLE','Font adaptation is unavailable')
        return self.planner.check(params)
