"""Qt font registration, explicit fallback and previews used by the overlay."""
from functools import lru_cache
import base64
import unicodedata
import json
from PyQt5.QtCore import QByteArray, QBuffer, QIODevice, Qt
from PyQt5.QtGui import (QFont, QFontDatabase, QFontInfo, QRawFont, QTextCharFormat, QTextFormat,
                         QTextCursor, QTextDocument, QImage, QPainter, QColor, QAbstractTextDocumentLayout)
from fonts.store import FontStore, catalog, language, required_characters
from fonts.selection import font_segments
from renpylens_semantics.font_coverage import requires_glyph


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


def joining(text):
    return any(unicodedata.bidirectional(char) in ('AL','R') or 0x600 <= ord(char) <= 0x8ff
               for char in text)


def shaping_fragments(text):
    """Keep each grapheme and contiguous Arabic joining sequence together."""
    previous, start, end, arabic = '', 0, 0, False
    for piece in clusters(text):
        attached = joining(piece) and not piece.isspace()
        if previous and not (arabic and attached):
            yield start,end
            start = end
            previous = ''
        previous += piece
        end += len(piece)
        arabic = attached
    if previous:
        yield start,end


class NativeFonts:
    def __init__(self, store=None, *, planner=None):
        self.store = store or FontStore()
        self.registered, self.coverage = {}, {}
        self.settings = {'enabled':False,'overrides':{}}
        self.target_lang = 'English'
        self.default_font = QFont()
        self.planner = planner

    def configure(self, config):
        old = getattr(self,'_config_key',None)
        self._config_key = json.dumps({key:config.get(key) for key in
            ('font_adaptation','target_lang','font_family','font_size','font_bold')},sort_keys=True)
        self.settings = config.get('font_adaptation',{'enabled':False,'overrides':{}})
        self.target_lang = config.get('target_lang','English')
        self.default_font = QFont(config.get('font_family',''),config.get('font_size',22))
        self.default_font.setBold(config.get('font_bold',False))
        self.default_font = resolve_font_family(self.default_font)
        if old != self._config_key and self.planner is not None and hasattr(self.planner,'invalidate'):
            self.planner.invalidate()
        return old != self._config_key

    def system(self):
        database = QFontDatabase()
        return [{'id':family+'\n'+style,'family':family,'style':style}
                for family in sorted(database.families(), key=str.casefold) if not family.startswith('RenpyLens ')
                for style in database.styles(family)]

    def font(self, path, face=0):
        if path is None or not path.is_file():
            return None
        signature = (str(path),path.stat().st_mtime_ns,face)
        if signature not in self.registered:
            data = path.read_bytes()
            if face or data[:4] == b'ttcf':
                from fontTools.ttLib import TTFont
                from io import BytesIO
                with TTFont(BytesIO(data),fontNumber=face) as source:
                    output = BytesIO(); source.save(output); data = output.getvalue()
            identity = QFontDatabase.addApplicationFontFromData(QByteArray(data))
            families = QFontDatabase.applicationFontFamilies(identity)
            if not families:
                return None
            font = QFont(families[0])
            font.setStyleStrategy(QFont.NoFontMerging)
            self.registered[signature] = font
        return QFont(self.registered[signature])

    def coverage_check(self, font):
        font = QFont(font)
        font.setPointSizeF(self.default_font.pointSizeF())
        raw = QRawFont.fromFont(font)
        signature = (raw.familyName(),raw.styleName(),bytes(raw.fontTable('head')))
        known = self.coverage.setdefault(signature,{})
        def covers(text):
            for char in text:
                if char not in known:
                    if not requires_glyph(char):
                        known[char] = True
                    else:
                        glyphs = raw.glyphIndexesForString(char)
                        known[char] = (raw.supportsCharacter(ord(char)) and bool(glyphs) and all(glyphs)
                                       and any(not raw.boundingRect(glyph).isEmpty() for glyph in glyphs))
                if not known[char]:
                    return False
            return True
        return covers

    def covers(self, font, text):
        return self.coverage_check(font)(text)

    def materialize(self, descriptor, game_id=''):
        """Execute a restricted resource descriptor; never accept plugin paths."""
        kind = descriptor['kind']
        if kind == 'default':
            return QFont(self.default_font)
        if kind == 'system':
            database = QFontDatabase()
            family, style = descriptor['family'],descriptor['style']
            if family not in database.families() or style not in database.styles(family):
                return None
            font = database.font(family,style,22)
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

    def facts(self, params, candidates):
        fonts = [self.materialize(row,params.get('game_id','')) for row in candidates]
        fragments = list(shaping_fragments(params['text']))
        checks = [self.coverage_check(font) if font is not None else None for font in fonts]
        return fonts,dict(text=params['text'],candidates=candidates,fragments=fragments,
            coverage=[[check is not None and check(params['text'][start:end]) for check in checks]
                for start,end in fragments])

    def bind(self, params, candidates):
        fonts = [self.materialize(row,params.get('game_id','')) for row in candidates]
        checks = [self.coverage_check(font) if font is not None else None for font in fonts]
        @lru_cache(maxsize=2)
        def ranges(text):
            # Caption preflight and composition use the same text.
            return font_segments(text, candidates, shaping_fragments(text),
                lambda index, _, fragment: checks[index] is not None and checks[index](fragment))
        def resolve(text):
            return [dict(start=row['start'],end=row['end'],identity=row['identity'],
                         font=fonts[row['candidate']]) for row in ranges(text)]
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

    def segments(self, text, **options):
        params = self.plan_request(text, **options)
        planned = self.planner(params) if self.planner is not None else None
        if planned is None:
            # Ordinary selected font remains usable while preparation is pending
            # or the optional provider is absent. Qt performs its usual fallback.
            planned = [dict(start=0,end=len(text),font=QFont(self.default_font),identity='display-default')] if text else []
        for segment in planned:
            segment['font'] = QFont(segment['font'])
            segment['font'].setPointSizeF(self.default_font.pointSizeF())
            if self.default_font.bold():
                segment['font'].setBold(True)
        return planned

    def formats(self, text, typography, spans, *, game_id='', original=False, category='sans', target_lang=None, selected=None):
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
                                         original=original,target_lang=target_lang,selected=selected,group=typography.get('font_group',())):
                result.append({**segment,'start':start+segment['start'],'end':start+segment['end']})
        return result

    def insert(self, cursor, text, typography=None, spans=(), *, game_id='', original=False, italic=False,
               category='sans',target_lang=None,selected=None):
        for segment in self.formats(text,typography,spans,game_id=game_id,original=original,
                                    category=category,target_lang=target_lang,selected=selected):
            fmt = QTextCharFormat()
            fmt.setFont(segment['font'])
            if original:
                fmt.clearProperty(QTextFormat.FontPointSize)
                fmt.setProperty(QTextFormat.FontSizeAdjustment, -1)
            fmt.setFontItalic(italic)
            cursor.insertText(text[segment['start']:segment['end']],fmt)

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
        planned = self.formats(text,{'font':reference},(),game_id=game_id,category=category,
                    target_lang=target,original=params.get('original',False),
                    selected={'family':params['family'],'style':params.get('style','')} if params.get('family') else None)
        expected = {}
        for segment in planned:
            fmt = QTextCharFormat(); fmt.setFont(segment['font'])
            cursor.insertText(text[segment['start']:segment['end']],fmt)
            expected[self.signature(QRawFont.fromFont(segment['font']))] = segment['identity']
        document.setTextWidth(600)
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
        while block.isValid():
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
                'glyph_runs':audits,'missing':missing,'text':text,'unexpected_fallback':unexpected,
                'ready':not missing and not unexpected and all(s['identity']!='display-default' for s in planned)}

    @staticmethod
    def signature(raw):
        import hashlib
        return hashlib.sha256(b''.join(bytes(raw.fontTable(name)) for name in ('head','maxp','name'))).hexdigest()

    def check(self, params):
        if self.planner is None:
            from renpylens_sdk.contracts import ServiceError
            raise ServiceError('FONT_ADAPTATION_UNAVAILABLE','Font adaptation is unavailable')
        return self.planner.check(params)
