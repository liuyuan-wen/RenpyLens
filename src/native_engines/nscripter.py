"""Inspect the stock NScripter x86 message window and its public drawing API."""
import re
import struct
import hashlib
from pathlib import Path

from native_engines.onscripter import ONScripterPages
from native_engines.pe_contracts import entry_contract


STOCK_CURSOR_SHA256 = '8eea52f35dfa8228940e0f09f64dbbb279f99eb7fd189f912126d6bd43624ed5'
NSCRIPTER_LITERAL_PAGE = re.compile(rb'((?:[\x81-\x9f\xe0-\xfc][\x40-\x7e\x80-\xfc])+?)\\\n')


class NScripterPages(ONScripterPages):
    @staticmethod
    def page_source(line):
        match = NSCRIPTER_LITERAL_PAGE.fullmatch(line)
        if match:
            try:
                return match[1].decode('cp932').strip()
            except UnicodeDecodeError:
                pass
        return ''

    def runtime(self):
        # The NScripter display call has already consumed the wait byte.
        # Its cursor is at the LF on these validated, single-line pages.
        return {'length':len(self.script),'sha256':hashlib.sha256(self.script).hexdigest(),
                'positions':{row['end']-1: start for start,row in self.pages.items()}}


def nscripter_pages(executable):
    path = Path(executable)
    try:
        if (path.parent/'0.txt').is_file() or (path.parent/'00.txt').is_file():
            return None
        if hashlib.sha256(path.read_bytes()).hexdigest() != STOCK_CURSOR_SHA256:
            return None
        source = path.with_name('nscript.dat').read_bytes()
    except OSError:
        return None
    script = source.translate(bytes(value^0x84 for value in range(256)))
    if NScripterPages.has_text_callback(script):
        return None
    pages=NScripterPages(script)
    return pages if any(row['following'] is not None for row in pages.pages.values()) else None


def nscripter_message_window(executable):
    import pefile

    try:
        pe = pefile.PE(str(executable), fast_load=True)
        try:
            pe.parse_data_directories(directories=[0, 1])
            exports = {item.name: item.address for item in pe.DIRECTORY_ENTRY_EXPORT.symbols}
            names = (b'NScrGetSrcDC', b'NScrGetDestDC', b'NScrGetWindow', b'NScrRefreshWindow')
            if any(name not in exports for name in names):
                return None
            imports = {item.name: item.address for library in pe.DIRECTORY_ENTRY_IMPORT
                       if library.dll.lower() == b'gdi32.dll' for item in library.imports}
            text = struct.pack('<I', imports[b'TextOutA'])
            blit = b'\xff\x15' + struct.pack('<I', imports[b'BitBlt'])
            dest = pe.get_data(exports[b'NScrGetDestDC'], 6)
            source = pe.get_data(exports[b'NScrGetSrcDC'], 6)
            if any(code[:1] != b'\xa1' or code[-1:] != b'\xc3' for code in (source, dest)):
                return None
            dest, source = dest[1:5], source[1:5]
            body_pattern = re.compile(
                rb'\x8b\x3d' + re.escape(text) + rb'(.{1,96}?)\xff\xd7\x39\x35.{4}\x74\x2c'
                rb'.{42}\xff\xd7\x8b\x6c\x24\x14', re.S)
            commit_pattern = re.compile(
                rb'\x8b\x15(.{4})\x8b\x0d(.{4})\xa1' + re.escape(dest) +
                rb'\x68\x20\x00\xcc\x00\x52\x51\x50\xa1(.{4})\x2b\xc2\x40\x50'
                rb'\xa1(.{4})\x2b\xc1\x40\x50\x52\x51\x8b\x8c\x24\x84\x00\x00\x00\x51' +
                re.escape(blit), re.S)
            clear_pattern = re.compile(
                rb'\xa1' + re.escape(source) + rb'\x8b\x4c\x24\x40\x8b\x54\x24\x4c'
                rb'\x68\x20\x00\xcc\x00\x53\x57\x50\xa1' + re.escape(dest) +
                rb'\x51\x52\x53\x57\x50' + re.escape(blit), re.S)
            incremental_pattern = re.compile(
                rb'\x51\x50\x8b\x84\x24\x84\x00\x00\x00\x50(' + re.escape(blit) +
                rb')\x8b\x84\x24\x40\x04\x00\x00\x85\xc0\x0f\x85')
            def locate(pattern):
                return [(s.VirtualAddress, m) for s in pe.sections if s.Characteristics & 0x20000000
                        for m in pattern.finditer(s.get_data())]

            bodies, commits, clears = map(locate, (body_pattern, commit_pattern, clear_pattern))
            if len(bodies) != 1 or not commits or len(clears) != 1:
                return None
            box_fields = {match.groups() for _, match in commits}
            if len(box_fields) != 1:
                return None
            # Plain line redraw shares the copy geometry. The page-wait
            # branch also stores the interpreter's wait state (2).
            waiting = [(base, match) for base, match in commits
                       if re.search(rb'\xc7\x05.{4}\x02\x00\x00\x00',
                                    pe.get_data(base+match.end(), 48), re.S)]
            if len(waiting) != 1:
                return None
            body_base, body = bodies[0]
            clear_base, clear = clears[0]
            # The same text function checks the starting coordinate against
            # its window and adds the configured glyph dimensions.
            prefix = pe.get_data(body_base+body.start()-384, 384)
            width = re.search(rb'\xa1(.{4})\x8d\x0c\x18\x3b\x0d', prefix, re.S)
            height = re.search(rb'\xa1(.{4})\x03\xc2\x3b\x05', prefix, re.S)
            if not width or not height:
                return None
            def field(raw):
                return struct.unpack('<I', raw)[0] - pe.OPTIONAL_HEADER.ImageBase

            def site(rva, size):
                return dict(rva=rva, **entry_contract(pe, rva, size))

            glyph = body_base + body.end(1)
            bold = body_base + body.end() - 6
            coords = box_fields.pop()
            wait_base, wait = waiting[0]
            # Incremental rendering submits the glyph's rectangle in the same
            # native text routine, before control or page-wait handling.
            incremental = incremental_pattern.search(pe.get_data(bold, 2048))
            return dict(glyph=site(glyph, 8), bold=site(bold, 6),
                        commit=site(wait_base+wait.end()-6, 6),
                        clear=site(clear_base+clear.end()-6, 6),
                        incremental=site(bold+incremental.start(1), 6) if incremental else None,
                        box=[field(coords[index]) for index in (1, 0, 3, 2)],
                        glyph_width=field(width[1]), glyph_height=field(height[1]),
                        refresh=site(exports[b'NScrRefreshWindow'], 16))
        finally:
            pe.close()
    except (KeyError, OSError, ValueError, pefile.PEFormatError, AttributeError):
        return None
