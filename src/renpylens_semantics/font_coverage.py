# -*- coding: utf-8 -*-
"""Small cmap reader for the injected Python 2/3 runtime (no game dependency)."""
from __future__ import unicode_literals
from collections import OrderedDict
import re
import struct
from threading import Condition, Thread
import unicodedata
import zlib


def codepoints(value):
    """Yield scalar values with offsets into either UTF-16 or wide Unicode."""
    index = 0
    while index < len(value):
        start, point = index, ord(value[index])
        index += 1
        if 0xd800 <= point <= 0xdbff and index < len(value):
            low = ord(value[index])
            if 0xdc00 <= low <= 0xdfff:
                point = 0x10000 + ((point-0xd800)<<10) + low-0xdc00
                index += 1
        yield start, index, point


def codepoint(char):
    return next(codepoints(char))[2]


def font_excludes(char, excluded, name_prefixes):
    if char in excluded:
        return True
    if not name_prefixes:
        return False
    if len(char) == 1:
        name = unicodedata.name(char, '')
    else:
        # Narrow Python 2 cannot ask unicodedata for supplementary ideographs.
        name = 'CJK UNIFIED IDEOGRAPH' if 0x20000 <= codepoint(char) < 0x34000 else ''
    return name.startswith(name_prefixes)


def requires_glyph(char):
    """Selectors and formatting controls have no separate visible glyph."""
    point = codepoint(char)
    return not (char.isspace() or unicodedata.category(char[0]) in ('Cf','Cc')
                or 0x180b <= point <= 0x180d or point == 0x180f
                or 0xfe00 <= point <= 0xfe0f or 0xe0100 <= point <= 0xe01ef
                or point == 0xe0001 or 0xe0020 <= point <= 0xe007f)


_SAMPLE_TOKEN = re.compile(r'⟦RL_([A-Z]+)(?:_(\d+))?⟧')


def font_sample_text(text):
    """Expand numeric slots for coverage without loading the host SDK in a guest."""
    def sample(match):
        return '0123456789' if match.group(1) == 'NUMBER' and match.group(2) is not None else ''
    return _SAMPLE_TOKEN.sub(sample, text)


def shaping_fragments(value):
    """Keep marks, joined emoji and adjoining RTL letters in one font run."""
    start, previous, regional, previous_rtl = 0, None, 0, False
    for index, end, point in codepoints(value):
        # On narrow Python 2, Unicode's category API only accepts code units.
        # Supplementary selectors must still stay with their base character.
        char = value[index]
        mark = unicodedata.category(char).startswith('M') or 0xe0100 <= point <= 0xe01ef
        rtl = unicodedata.bidirectional(char) in ('AL','R') or 0x600 <= point <= 0x8ff
        flag = 0x1f1e6 <= point <= 0x1f1ff
        attached = (mark or point in (0x200c,0x200d) or previous == 0x200d
                    or 0x1f3fb <= point <= 0x1f3ff
                    or (flag and regional % 2 == 1)
                    or (rtl and previous_rtl))
        if index and not attached:
            yield start,index
            start = index
        regional = regional+1 if flag else 0
        previous, previous_rtl = point, rtl
    if value:
        yield start,len(value)


def _web_cmap(data):
    """Inflate just the cmap from a web font."""
    cmap = None
    if data[:4] == b'wOFF':
        count = struct.unpack_from('>H', data, 12)[0]
        for index in range(count):
            tag, offset, packed, size = struct.unpack_from('>4sIII', data, 44 + 20*index)
            if tag != b'cmap':
                continue
            if packed > size or offset + packed > len(data):
                break
            cmap = data[offset:offset + packed]
            if packed < size:
                cmap = zlib.decompressobj().decompress(cmap, size + 1)
            if len(cmap) != size:
                cmap = None
            break
    else:
        # Injected games need no dependencies for SFNT or WOFF 1.
        try:
            from io import BytesIO
            from fontTools.ttLib import TTLibError
            from fontTools.ttLib.woff2 import WOFF2Reader, haveBrotli
        except ImportError:
            return None
        if not haveBrotli:
            return None
        from fontTools.ttLib.woff2 import brotli
        try:
            cmap = WOFF2Reader(BytesIO(data))['cmap']
        except (TTLibError, KeyError, brotli.error):
            return None
    return cmap


def cmap_bytes(data, face=0):
    return _read_cmap(data,face)


def read_coverage(stream, face=0):
    """Read an SFNT directory and its cmap without loading the whole font."""
    def read(offset, size):
        stream.seek(offset)
        data = stream.read(size)
        if len(data) != size:
            raise ValueError('truncated font table')
        return data

    head = read(0, 12)
    start = 0
    if head[:4] == b'ttcf':
        if not 0 <= face < struct.unpack_from('>I', head, 8)[0]:
            return b''
        start = struct.unpack('>I', read(12 + face * 4, 4))[0]
        head = read(start, 12)
    elif face:
        return b''
    elif head[:4] in (b'wOFF', b'wOF2'):
        stream.seek(0)
        return _web_cmap(stream.read()) or b''
    count = struct.unpack_from('>H', head, 4)[0]
    tables = read(start + 12, count * 16)
    for offset in range(0, len(tables), 16):
        if tables[offset:offset + 4] == b'cmap':
            position, size = struct.unpack_from('>II', tables, offset + 8)
            return read(position, size)
    return b''


def read_symbol_font(stream, face=0):
    """Identify encoded pictograms from SFNT facts, never a face-name guess."""
    def read(offset, size):
        stream.seek(offset)
        value = stream.read(size)
        if len(value)!=size:
            raise ValueError('truncated font table')
        return value
    head = read(0,12)
    start = 0
    if head[:4]==b'ttcf':
        if not 0<=face<struct.unpack_from('>I',head,8)[0]:
            return False
        start = struct.unpack('>I',read(12+face*4,4))[0]
        head = read(start,12)
    elif face or head[:4] not in (b'\0\1\0\0',b'OTTO',b'true'):
        return False
    directory = read(start+12,struct.unpack_from('>H',head,4)[0]*16)
    tables = {}
    for offset in range(0,len(directory),16):
        tag = directory[offset:offset+4]
        if tag in (b'OS/2',b'cmap'):
            tables[tag] = struct.unpack_from('>II',directory,offset+8)
    os2 = read(tables[b'OS/2'][0],min(tables[b'OS/2'][1],86)) if b'OS/2' in tables else b''
    if len(os2)>=42 and (struct.unpack_from('B',os2,32)[0]==5 or
                          struct.unpack_from('>H',os2,30)[0]>>8==12):
        return True
    if b'cmap' not in tables:
        return False
    position,size = tables[b'cmap']
    header = read(position,4)
    records = read(position+4,struct.unpack_from('>H',header,2)[0]*8)
    encodings = [struct.unpack_from('>HH',records,offset) for offset in range(0,len(records),8)]
    return (3,0) in encodings and (not any(platform==0 or platform==3 and encoding in (1,10)
        for platform,encoding in encodings) or len(os2)>=82 and bool(struct.unpack_from('>I',os2,78)[0]&0x80000000))


class FaceCoverageCache(object):
    """A bounded set of face cmap tables loaded on a single background thread."""

    def __init__(self, load, limit=24):
        self.load, self.limit = load, limit
        self.ready, self.pending = OrderedDict(), OrderedDict()
        self.revision = 0
        self._wake = Condition()
        self._worker = None
        self._closed = False

    def get(self, path, face):
        key = path, face
        with self._wake:
            if key in self.ready:
                cmap = self.ready.pop(key)
                self.ready[key] = cmap
                return cmap
            if not self._closed:
                self.pending[key] = None
                if len(self.pending) > self.limit:
                    self.pending.popitem(last=False)
                if self._worker is None:
                    self._worker = Thread(target=self._run, name='renpylens-font-coverage')
                    self._worker.daemon = True
                    self._worker.start()
                self._wake.notify()

    def close(self):
        with self._wake:
            self._closed = True
            self.pending.clear()
            self._wake.notify()

    def get_immediate(self, path, face):
        """Check only the cmap when the first draw has no confirmed face."""
        key = path, face
        with self._wake:
            if key in self.ready:
                return self.ready[key]
            if self._closed:
                return None
        cmap = self._load(key)
        with self._wake:
            if not self._closed and key not in self.ready:
                self._publish(key, cmap)
        return cmap

    def _load(self, key):
        try:
            with self.load(key[0]) as stream:
                try:
                    return read_coverage(stream, key[1])
                except (IOError, AttributeError):
                    # Some Ren'Py archives expose an unseekable reader.
                    with self.load(key[0]) as sequential:
                        return cmap_bytes(sequential.read(), key[1])
        except (IOError, OSError, ValueError, struct.error, IndexError, KeyError, zlib.error):
            return b''

    def _publish(self, key, cmap):
        self.pending.pop(key, None)
        self.ready[key] = cmap
        if len(self.ready) > self.limit:
            self.ready.popitem(last=False)
        self.revision += 1

    def _run(self):
        while True:
            with self._wake:
                while not self.pending and not self._closed:
                    self._wake.wait()
                if self._closed:
                    return
                key = next(iter(self.pending))
            cmap = self._load(key)
            with self._wake:
                if self._closed:
                    return
                if key not in self.ready:
                    self._publish(key, cmap)


def _read_cmap(data, face):
    if face < 0 or (face and data[:4] != b'ttcf'):
        return b''
    if data[:4] in (b'wOFF', b'wOF2'):
        return _web_cmap(data) or b''
    start = 0
    if data[:4] == b'ttcf':
        if face >= struct.unpack_from('>I', data, 8)[0]:
            return b''
        start = struct.unpack_from('>I', data, 12+face*4)[0]
    for index in range(struct.unpack_from('>H', data, start+4)[0]):
        record = start+12+index*16
        if data[record:record+4] == b'cmap':
            offset,size = struct.unpack_from('>II', data, record+8)
            return data[offset:offset+size]
    return b''


def contains(data, point, face=0):
    try:
        cmap = cmap_bytes(data, face)
        return bool(cmap) and _contains(cmap, point, 0)
    except (ValueError, struct.error, zlib.error):
        return False


def variation_supported(cmap, base, selector):
    """Check the exact default/non-default UVS entry in an OpenType cmap."""
    def u24(offset):
        return struct.unpack_from('>I', b'\0'+cmap[offset:offset+3])[0]
    try:
        for index in range(struct.unpack_from('>H',cmap,2)[0]):
            platform,encoding,table = struct.unpack_from('>HHI',cmap,4+8*index)
            if (platform,encoding)!=(0,5) or struct.unpack_from('>H',cmap,table)[0]!=14:
                continue
            for row in range(struct.unpack_from('>I',cmap,table+6)[0]):
                offset = table+10+11*row
                if u24(offset)!=selector:
                    continue
                defaults,specials = struct.unpack_from('>II',cmap,offset+3)
                for relative,stride in ((specials,5),(defaults,4)):
                    if not relative:
                        continue
                    start = table+relative
                    for n in range(struct.unpack_from('>I',cmap,start)[0]):
                        entry = start+4+n*stride
                        point = u24(entry)
                        if point>base:
                            break
                        if stride==5 and point==base:
                            return bool(struct.unpack_from('>H',cmap,entry+3)[0])
                        if stride==4 and base<=point+struct.unpack_from('B',cmap,entry+3)[0]:
                            return _contains(cmap,base,0)
                return False
    except (ValueError,struct.error):
        pass
    return False


def _scalar(point):
    return struct.pack('>I',point).decode('utf-32-be')


def _sequence_sensitive(point):
    return (point==0x200d or 0xfe00<=point<=0xfe0f or 0xe0100<=point<=0xe01ef or
            0x1f3fb<=point<=0x1f3ff or 0x1f1e6<=point<=0x1f1ff)


def needs_exact_sequence(text):
    return any(_sequence_sensitive(point) for _,_,point in codepoints(text))


def needs_sequence_check(text):
    return any(_sequence_sensitive(point) or unicodedata.category(text[start]).startswith('M')
               for start,_,point in codepoints(text))


def sequence_coverage(text, has_glyph, variation=None, shape=None, char_map=None):
    """Check one cluster on one face. Callbacks use mapped scalar values.

    shape(mapped_text) returns True/False for that face or None if unverified.
    char_map accepts Ren'Py integer keys or their JSON string equivalents.
    """
    mapping = char_map or {}
    points = [mapping.get(p,mapping.get(str(p),p)) for _,_,p in codepoints(text)]
    mapped = ''.join(_scalar(p) for p in points)
    missing = [p for p in points if requires_glyph(_scalar(p)) and not has_glyph(p)]
    unresolved = list(missing)
    status = 'covered'
    for n,point in enumerate(points):
        if 0xfe00<=point<=0xfe0f or 0xe0100<=point<=0xe01ef:
            if not n or not variation or not variation(points[n-1],point):
                status = 'unsupported-variation'
                break
            if points[n-1] in unresolved:
                unresolved.remove(points[n-1])
    else:
        status = 'missing' if unresolved else 'covered'
        complex_run = (0x200d in points or len(points)>1 and any(
            0x1f3fb<=p<=0x1f3ff or 0x1f1e6<=p<=0x1f1ff or unicodedata.category(_scalar(p)[0]).startswith('M')
            and not (0xfe00<=p<=0xfe0f or 0xe0100<=p<=0xe01ef) for p in points))
        if complex_run:
            composed = unicodedata.normalize('NFC',mapped)
            if len(list(codepoints(composed)))==1 and has_glyph(codepoint(composed)):
                status = 'covered'
            elif not unresolved:
                verified = shape(mapped) if shape else None
                status = ('covered' if verified else 'unsupported-sequence' if verified is False
                          else 'unverified-sequence')
    return dict(covered=status=='covered',status=status,missing_points=sorted(set(missing)),mapped_points=points)


def covers_fragment(data, text, face=0, char_map=None, shape=None):
    """Check all shaping runs in one semantic span on the same mapped face."""
    try:
        return covers_summary(cmap_bytes(data, face), text, char_map, shape)
    except (ValueError, struct.error, zlib.error):
        return covers_summary(b'', text, char_map, shape)


def covers_summary(cmap, text, char_map=None, shape=None):
    try:
        if not cmap:
            raise ValueError('missing cmap')
        mapping = char_map or {}
        points = [mapping.get(p,mapping.get(str(p),p)) for _,_,p in codepoints(text)]
        mapped = ''.join(_scalar(p) for p in points)
        has_glyph = lambda point:_contains(cmap,point,0)
        variation = lambda base,selector:variation_supported(cmap,base,selector)
        missing, status = set(),'covered'
        for start,end in shaping_fragments(mapped):
            run = sequence_coverage(mapped[start:end],has_glyph,variation,shape)
            missing.update(run['missing_points'])
            if not run['covered'] and (status == 'covered' or status == 'unverified-sequence'):
                status = run['status']
        return dict(covered=status=='covered',status=status,missing_points=sorted(missing),mapped_points=points)
    except (ValueError,struct.error,zlib.error):
        return dict(covered=False,status='invalid-font',missing_points=[],mapped_points=[])


def has_confirmed_gap(coverage):
    """An unverified shaping sequence may render using its available glyphs."""
    return coverage['status'] not in ('covered', 'unverified-sequence')


def _contains(data, point, cmap):
    def u16(offset):
        return struct.unpack_from('>H', data, offset)[0]
    def u32(offset):
        return struct.unpack_from('>I', data, offset)[0]
    for index in range(u16(cmap+2)):
        record = cmap+4+index*8
        platform, encoding = u16(record), u16(record+2)
        if platform != 0 and (platform != 3 or encoding not in (1,10)):
            continue
        table = cmap+u32(record+4)
        kind = u16(table)
        if kind == 12:
            low, high = 0, u32(table+12)-1
            while low <= high:
                middle = (low+high)//2
                group = table+16+middle*12
                first, last = u32(group), u32(group+4)
                if point < first:
                    high = middle-1
                elif point > last:
                    low = middle+1
                else:
                    return u32(group+8)+point-first != 0
        elif kind == 4 and point <= 0xffff:
            count = u16(table+6)//2
            low, high = 0, count
            while low < high:
                segment = (low+high)//2
                if u16(table+14+segment*2) < point:
                    low = segment+1
                else:
                    high = segment
            if low == count:
                continue
            begin = u16(table+16+count*2+low*2)
            if begin <= point:
                delta = u16(table+16+count*4+low*2)
                offset = table+16+count*6+low*2
                distance = u16(offset)
                glyph = u16(offset+distance+2*(point-begin)) if distance else point
                return bool((glyph+delta)&0xffff) if glyph or not distance else False
    return False
