# -*- coding: utf-8 -*-
"""Small cmap reader for the injected Python 2/3 runtime (no game dependency)."""
from __future__ import unicode_literals
import struct
import unicodedata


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


def contains(data, point, face=0):
    def u16(offset):
        return struct.unpack_from('>H', data, offset)[0]
    def u32(offset):
        return struct.unpack_from('>I', data, offset)[0]
    start = u32(12+face*4) if data[:4] == b'ttcf' else 0
    cmap = None
    for index in range(u16(start+4)):
        record = start+12+index*16
        if data[record:record+4] == b'cmap':
            cmap = u32(record+8)
            break
    if cmap is None:
        return False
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
            for segment in range(count):
                end = u16(table+14+segment*2)
                begin = u16(table+16+count*2+segment*2)
                if begin <= point <= end:
                    delta = u16(table+16+count*4+segment*2)
                    offset = table+16+count*6+segment*2
                    distance = u16(offset)
                    glyph = u16(offset+distance+2*(point-begin)) if distance else point
                    return bool((glyph+delta)&0xffff) if glyph or not distance else False
    return False
