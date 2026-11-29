"""Read CatSystem2 HG-3 title artwork without extracting game resources.

The HG-3 delta/bit-plane format is documented by GARbro's ImageHG3.cs:
https://github.com/morkt/GARbro/blob/master/ArcFormats/CatSystem/ImageHG3.cs
The decoder below adapts that format description. Its MIT notice follows.

Copyright (C) 2014-2015 by morkt

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to
deal in the Software without restriction, including without limitation the
rights to use, copy, modify, merge, publish, distribute, sublicense, and/or
sell copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in
all copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING
FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS
IN THE SOFTWARE.
"""
from dataclasses import dataclass
from io import BytesIO
import re
import struct
import zlib


MAX_PIXEL_BYTES = 64 * 1024 * 1024


@dataclass(frozen=True)
class Frame:
    width: int
    height: int
    bpp: int
    sections: dict


def largest_frame(data):
    """A single HG-3 may contain the background and dozens of menu buttons."""
    if len(data) < 20 or data[:4] != b"HG-3":
        raise ValueError("Invalid HG-3 header")
    offset = struct.unpack_from("<I", data, 4)[0]
    largest = None
    while 12 <= offset <= len(data) - 8:
        advance = struct.unpack_from("<I", data, offset)[0]
        end = offset + advance if advance else len(data)
        if end > len(data) or end <= offset + 8:
            raise ValueError("Invalid HG-3 frame bounds")
        cursor, sections = offset + 8, {}
        while cursor <= end - 16:
            name, next_tag, size = struct.unpack_from("<8sII", data, cursor)
            if cursor + 16 + size > end:
                raise ValueError("Truncated HG-3 section")
            sections[name.rstrip(b"\0")] = (cursor + 16, size)
            if not next_tag:
                break
            if next_tag < 16 + size:
                raise ValueError("Invalid HG-3 section offset")
            cursor += next_tag
        info = sections.get(b"stdinfo")
        if info and info[1] >= 12:
            width, height, bpp = struct.unpack_from("<III", data, info[0])
            if bpp in {24, 32} and width and height and width * height * (bpp // 8) <= MAX_PIXEL_BYTES:
                if largest is None or width * height > largest.width * largest.height:
                    largest = Frame(width, height, bpp, sections)
        if not advance:
            break
        offset = end
    if largest is None:
        raise ValueError("HG-3 has no supported artwork")
    return largest


def _inflate(data, size):
    if not 0 <= size <= MAX_PIXEL_BYTES:
        raise ValueError("HG-3 stream is too large")
    decoder = zlib.decompressobj()
    try:
        output = decoder.decompress(data, size + 1)
    except zlib.error as exc:
        raise ValueError("Invalid HG-3 compression") from exc
    if len(output) != size or not decoder.eof:
        raise ValueError("Invalid HG-3 stream size")
    return output


class _Bits:
    def __init__(self, data):
        self.data, self.position = data, 0

    def bit(self):
        if self.position >= len(self.data) * 8:
            raise ValueError("Truncated HG-3 control stream")
        value = (self.data[self.position // 8] >> (self.position % 8)) & 1
        self.position += 1
        return value

    def length(self):
        zeros = 0
        while not self.bit():
            zeros += 1
            if zeros >= 32:
                raise ValueError("Invalid HG-3 run length")
        value = 1
        for _ in range(zeros):
            value = (value << 1) | self.bit()
        return value


def _pixels(data, section, width, height, bpp):
    offset, size = section
    if size < 24:
        raise ValueError("Truncated HG-3 image header")
    row, rows, packed, unpacked, control_packed, control_size = struct.unpack_from("<6I", data, offset)
    if row != 0 or rows != height:
        raise ValueError("Sliced HG-3 images are unsupported")
    if packed + control_packed != size - 24:
        raise ValueError("Invalid HG-3 image streams")
    start = offset + 24
    encoded = _inflate(data[start:start + packed], unpacked)
    bits = _Bits(_inflate(data[start + packed:start + packed + control_packed], control_size))
    copy, length = bits.bit(), bits.length()
    stride = width * (bpp // 8)
    expected = stride * height
    if not expected <= length <= expected + 3 or length % 4:
        raise ValueError("HG-3 pixels do not match dimensions")
    planes = bytearray(length)
    source = destination = 0
    while destination < length:
        count = bits.length()
        if destination + count > length or (copy and source + count > len(encoded)):
            raise ValueError("Invalid HG-3 pixel run")
        if copy:
            planes[destination:destination + count] = encoded[source:source + count]
            source += count
        destination += count
        copy = not copy
    # Four streams hold successive two-bit planes of each group of four bytes.
    spread = [sum(((value >> (2 * index)) & 3) << (8 * index) for index in range(4)) for value in range(256)]
    tables = [[value << shift for value in spread] for shift in (6, 4, 2, 0)]
    plane = length // 4
    output = bytearray(length)
    for index in range(plane):
        value = (tables[0][planes[index]] | tables[1][planes[index + plane]] |
                 tables[2][planes[index + plane * 2]] | tables[3][planes[index + plane * 3]])
        output[index * 4:index * 4 + 4] = value.to_bytes(4, "little")
    output = output.translate(bytes((value >> 1) ^ (255 if value & 1 else 0) for value in range(256)))
    pixel_size = bpp // 8
    for index in range(pixel_size, stride):
        output[index] = (output[index] + output[index - pixel_size]) & 255
    for index in range(stride, expected):
        output[index] = (output[index] + output[index - stride]) & 255
    return bytes(output[:expected])


def read_image(data):
    from PIL import Image
    frame = largest_frame(data)
    sections = frame.sections
    if b"img0000" in sections:
        if any(re.fullmatch(rb"img\d{4}", name) and name != b"img0000" for name in sections):
            raise ValueError("Sliced HG-3 images are unsupported")
        pixels = _pixels(data, sections[b"img0000"], frame.width, frame.height, frame.bpp)
        mode, raw = ("RGBA", "BGRA") if frame.bpp == 32 else ("RGB", "BGR")
        return Image.frombytes(mode, (frame.width, frame.height), pixels, "raw", raw, 0, -1)
    name = next((name for name in (b"img_jpg", b"img_wbp") if name in sections), None)
    if name is None:
        raise ValueError("Unsupported HG-3 image encoding")
    offset, size = sections[name]
    with Image.open(BytesIO(data[offset:offset + size])) as source:
        if source.size != (frame.width, frame.height):
            raise ValueError("HG-3 image dimensions do not match")
        image = source.convert("RGBA")
    if b"imgmode" in sections:
        red, green, blue, alpha = image.split()
        image = Image.merge("RGBA", (blue, green, red, alpha))
    if b"img_al" in sections:
        offset, size = sections[b"img_al"]
        if size < 8:
            raise ValueError("Truncated HG-3 alpha stream")
        packed, unpacked = struct.unpack_from("<II", data, offset)
        if packed != size - 8 or unpacked != frame.width * frame.height:
            raise ValueError("Invalid HG-3 alpha size")
        image.putalpha(Image.frombytes("L", image.size, _inflate(data[offset + 8:offset + size], unpacked)))
    return image
