"""Adjacent complete text pages on the verified ONScripter interpreter."""
import hashlib
from pathlib import Path
import re


PLAYER_SHA256 = '0ed51229436df5eb8da2078bf49e3a8846254fc3b6236b94593b416469206f11'
PAGE = re.compile(rb"`([A-Za-z0-9 ,.'?():;\-]+)\\\n")
TEXT_CALLBACK = re.compile(rb'\b(?:pretextgosub|textgosub)\b',re.I)


class ONScripterPages:
    def __init__(self,script, *, predictive=True):
        self.script = script
        self.predictive = predictive
        self.pages = {}
        position = 0
        previous = None
        for line in script.splitlines(keepends=True):
            if source := self.page_source(line):
                self.pages[position] = dict(source=source,end=position+len(line),following=None)
                if previous is not None:
                    self.pages[previous]['following'] = position
                previous = position
            elif line.strip() and not line.lstrip().startswith(b';'):
                previous = None
            position += len(line)

    @staticmethod
    def page_source(line):
        match = PAGE.fullmatch(line)
        return match[1].decode('ascii').strip() if match else ''

    @classmethod
    def has_text_callback(cls, script):
        for line in script.splitlines(keepends=True):
            if not line.lstrip().startswith(b';') and TEXT_CALLBACK.search(line) and not cls.page_source(line):
                return True
        return False

    def runtime(self):
        return {'length':len(self.script),'sha256':hashlib.sha256(self.script).hexdigest(),
                'pages':{pc:[page['end'],ord(page['source'][0]),page['source']] for pc,page in self.pages.items()},
                'predictive':self.predictive}


    @staticmethod
    def presentation_font(text, candidates):
        from unicodedata import bidirectional, category
        from fonts.presentation import faces
        from renpylens_semantics.font_coverage import requires_glyph

        # The legacy SDL_ttf player does not shape bidirectional text, join
        # combining runs or render supplementary codepoints.
        if not isinstance(text, str) or any(ord(char) > 0xffff or
                (category(char)[0] in 'CM' and char not in '\n\t') or
                bidirectional(char) in ('R', 'AL') for char in text):
            return None
        points = {ord(char) for char in text if requires_glyph(char)}
        for candidate in candidates:
            file = Path(candidate['path'])
            if not file.is_absolute() or not file.is_file():
                continue
            index = candidate.get('face', 0)
            excluded = {ord(char) for char in candidate.get('exclude', '')}
            if points & excluded:
                continue
            if any(face == index and points <= glyphs for face, _, glyphs in faces(file)):
                return {'path':str(file), 'face':index}
        return None

    @staticmethod
    def location(position):
        return {'resource':'nscript.dat','position':position}

    def successors(self,position,count):
        result = []
        if not self.predictive:
            return result
        following = self.pages[position]['following']
        while following is not None and len(result)<count:
            page = self.pages[following]
            result.append(dict(source=page['source'],display_text=page['source'],who='',character_id='',
                               location=self.location(following)))
            following = page['following']
        return result


def onscripter_pages(executable, *, for_presentation=False):
    path = Path(executable)
    try:
        if hashlib.sha256(path.read_bytes()).hexdigest()!=PLAYER_SHA256:
            return None
        if (path.parent/'0.txt').is_file() or (path.parent/'00.txt').is_file():
            return None
        source = path.with_name('nscript.dat').read_bytes()
    except OSError:
        return None
    script = source.translate(bytes(i^0x84 for i in range(256)))
    predictive = not ONScripterPages.has_text_callback(script)
    if not predictive and not for_presentation:
        return None
    pages = ONScripterPages(script, predictive=predictive)
    if for_presentation and pages.pages:
        return pages
    return pages if any(row['following'] is not None for row in pages.pages.values()) else None
