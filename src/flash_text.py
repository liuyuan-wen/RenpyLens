"""Read static Flash timeline text for lookahead without playing future frames."""

from __future__ import annotations

from bisect import bisect_left
from collections import defaultdict, OrderedDict
from concurrent.futures import CancelledError
from renpylens_sdk.contracts import call_cancelled
from dataclasses import dataclass, replace
from html.parser import HTMLParser
from pathlib import Path
import hashlib
import json
import struct

from flash_bridge import decode_swf
from flash_avm1 import CONTROL_LABEL_MARKER, is_display_marker_action, is_probe_action


def _u16(data, pos=0):
    return struct.unpack_from("<H", data, pos)[0]


class _Bits:
    def __init__(self, data, byte=0):
        self.data = data
        self.pos = byte * 8

    def get(self, count):
        value = 0
        for _ in range(count):
            value = (value << 1) | ((self.data[self.pos // 8] >> (7 - self.pos % 8)) & 1)
            self.pos += 1
        return value

    def signed(self, count):
        value = self.get(count)
        return value - (1 << count) if count and value & (1 << (count - 1)) else value

    @property
    def byte(self):
        return (self.pos + 7) // 8


def _rect_end(data, pos):
    return pos + (5 + 4 * (data[pos] >> 3) + 7) // 8


def _matrix_end(data, pos):
    return _matrix(data, pos)[1]


def _matrix(data, pos):
    bits = _Bits(data, pos)
    a = d = 1
    b = c = 0
    if bits.get(1):
        count = bits.get(5)
        a, d = bits.signed(count) / 65536, bits.signed(count) / 65536
    if bits.get(1):
        count = bits.get(5)
        b, c = bits.signed(count) / 65536, bits.signed(count) / 65536
    count = bits.get(5)
    return (a, b, c, d, bits.signed(count), bits.signed(count)), bits.byte


def _point(matrix, x, y):
    a, b, c, d, tx, ty = matrix
    return a * x + c * y + tx, b * x + d * y + ty


def _tags(data, pos):
    while pos + 2 <= len(data):
        header = _u16(data, pos)
        code, length = header >> 6, header & 63
        pos += 2
        if length == 63:
            length = struct.unpack_from("<I", data, pos)[0]
            pos += 4
        if pos + length > len(data):
            raise ValueError("Truncated SWF tag")
        yield code, data[pos:pos + length]
        pos += length
        if code == 0:
            break


def _font_codes(code, data):
    font_id = _u16(data)
    if code in (48, 75):  # DefineFont2 / DefineFont3
        flags = data[2]
        pos = 5 + data[4]
        count = _u16(data, pos)
        base = pos + 2
        width = 4 if flags & 8 else 2
        offset = struct.unpack_from("<I" if width == 4 else "<H", data, base + count * width)[0]
        pos = base + offset
        wide, shift_jis = bool(flags & 4), bool(flags & 64)
    else:  # DefineFontInfo / DefineFontInfo2
        pos = 3 + data[2]
        flags = data[pos]
        pos += 2 if code == 62 else 1
        wide, shift_jis = bool(flags & 1), bool(flags & 16)
        count = (len(data) - pos) // (2 if wide else 1)
    values = [_u16(data, pos + index * 2) if wide else data[pos + index] for index in range(count)]
    if shift_jis:
        return font_id, [value.to_bytes(2 if value > 255 else 1, "big").decode("cp932") for value in values]
    return font_id, [chr(value) for value in values]


def _static_glyphs(code, data, fonts):
    matrix, pos = _matrix(data, _rect_end(data, 2))
    glyph_bits, advance_bits = data[pos:pos + 2]
    pos += 2
    font_id, result = None, []
    x = y = height = 0
    while data[pos]:
        flags = data[pos]
        pos += 1
        if flags & 8:
            font_id = _u16(data, pos)
            pos += 2
        if flags & 4:
            pos += 4 if code == 33 else 3
        if flags & 1:
            x = struct.unpack_from("<h", data, pos)[0]
            pos += 2
        if flags & 2:
            y = struct.unpack_from("<h", data, pos)[0]
            pos += 2
        if flags & 8:
            height = _u16(data, pos)
            pos += 2
        count = data[pos]
        bits = _Bits(data, pos + 1)
        for _ in range(count):
            glyph = bits.get(glyph_bits)
            advance = bits.signed(advance_bits)
            chars = fonts.get(font_id, [])
            if glyph >= len(chars):
                return []
            gx, gy = _point(matrix, x, y)
            result.append((chars[glyph], gx, gy, height * abs(matrix[3])))
            x += advance
        pos = bits.byte
    return result


def _join_glyphs(glyphs, text=None):
    text = "".join(char for char, _x, _y, _height in glyphs) if text is None else text
    result, previous, start = [], None, 0
    for index, (_char, x, y, height) in enumerate(glyphs):
        if previous is not None and abs(y - previous[0]) > max(height, previous[1]) / 2:
            result.extend((text[start:index], "\n"))
            start = index
        previous = y, height
    result.append(text[start:])
    return "".join(result)


def _static_text(code, data, fonts):
    return _join_glyphs(_static_glyphs(code, data, fonts))


class _TextHTML(HTMLParser):
    def __init__(self):
        super().__init__()
        self.parts = []

    def handle_data(self, data):
        self.parts.append(data)

    def handle_starttag(self, tag, attrs):
        if tag == "br":
            self.parts.append("\r")

    def handle_endtag(self, tag):
        if tag == "p":
            self.parts.append("\r")


@dataclass(frozen=True)
class _EditText:
    text: str
    was_static: bool


def _edit_text(data):
    pos = _rect_end(data, 2)
    flags = _u16(data, pos)
    pos += 2
    if flags & 1:  # HasFont
        pos += 2
    if flags & 0x8000:  # HasFontClass
        pos = data.index(0, pos) + 1
    if flags & 1:
        pos += 2
    if flags & 4:  # HasTextColor
        pos += 4
    if flags & 2:  # HasMaxLength
        pos += 2
    if flags & 0x2000:  # HasLayout
        pos += 9
    pos = data.index(0, pos) + 1  # VariableName
    text = data[pos:data.index(0, pos)].decode("utf-8") if flags & 128 else ""
    if flags & 0x0200:  # HTML
        parser = _TextHTML()
        parser.feed(text)
        parser.close()
        text = "".join(parser.parts)
    # TextField.text uses CR, including the final HTML paragraph terminator.
    # Keep it until the whole screen is normalized, so CR + join LF stays one break.
    return _EditText(text.replace("\r\n", "\r").replace("\n", "\r"), bool(flags & 0x0400))


@dataclass(frozen=True)
class _Placement:
    symbol: int
    first_frame: int
    alpha: bool = True
    visible: bool = True
    matrix: tuple = (1, 0, 0, 1, 0, 0)


def _timeline(tags):
    frames, display = [], {}
    frame = 1
    for code, data in tags:
        if code in (4, 26, 70):  # PlaceObject / PlaceObject2 / PlaceObject3
            if code == 4:
                depth = _u16(data, 2)
                display[depth] = _Placement(_u16(data), frame, matrix=_matrix(data, 4)[0])
                continue
            flags = data[0]
            extra = data[1] if code == 70 else 0
            depth = _u16(data, 2 if code == 70 else 1)
            pos = 4 if code == 70 else 3
            if extra & 8 or (extra & 16 and flags & 2):
                pos = data.index(0, pos) + 1  # Class name
            previous = display.get(depth)
            if flags & 2:
                symbol = _u16(data, pos)
                pos += 2
                placement = _Placement(symbol, frame)
            elif previous is not None:
                placement = previous
            else:
                continue
            if flags & 4:
                matrix, pos = _matrix(data, pos)
                placement = replace(placement, matrix=matrix)
            if flags & 8:
                bits = _Bits(data, pos)
                has_add, has_multiply, count = bits.get(1), bits.get(1), bits.get(4)
                multiply = [bits.signed(count) for _ in range(4)] if has_multiply else [256] * 4
                addition = [bits.signed(count) for _ in range(4)] if has_add else [0] * 4
                placement = replace(placement, alpha=multiply[3] != 0 or addition[3] != 0)
                pos = bits.byte
            # PlaceObject3's filter list precedes its visibility flag. Most
            # AVM1 content uses PlaceObject2; do not guess an unknown filter size.
            if code == 70 and extra & 32 and not extra & 1:
                if flags & 16:
                    pos += 2
                if flags & 32:
                    pos = data.index(0, pos) + 1
                if flags & 64:
                    pos += 2
                if extra & 2:
                    pos += 1
                if extra & 4:
                    pos += 1
                placement = replace(placement, visible=bool(data[pos]))
            display[depth] = placement
        elif code in (5, 28):
            display.pop(_u16(data, 2 if code == 5 else 0), None)
        elif code == 1:
            frames.append(dict(display))
            frame += 1
    return frames


def _normalize(text):
    return text.replace("\r\n", "\n").replace("\r", "\n").strip()


def _timelines(data):
    timelines = {0: list(_tags(data, _rect_end(data, 8) + 4))}
    pending = [0]
    while pending:
        for code, payload in timelines[pending.pop()]:
            if code == 39:
                symbol = _u16(payload)
                timelines[symbol] = list(_tags(payload, 4))
                pending.append(symbol)
    return timelines


def _timeline_branch_frames(tags):
    # Playback changes, branches, and calls into opaque ActionScript code.
    boundary_actions = {
        0x04, 0x05, 0x20, 0x2A, 0x2D, 0x3D, 0x40, 0x52, 0x53,
        0x81, 0x83, 0x8A, 0x8B, 0x8C, 0x8D, 0x8F, 0x94, 0x99, 0x9A, 0x9D, 0x9E, 0x9F,
    }
    frame, boundaries = 0, set()
    for code, payload in tags:
        if code == 1:
            frame += 1
        elif code == 12 and not (is_probe_action(payload) or is_display_marker_action(payload)):
            offset = 0
            while offset < len(payload):
                action = payload[offset]
                offset += 1
                if not action:
                    break
                if action in boundary_actions:
                    boundaries.add(frame)
                    break
                if action >= 0x80:
                    if offset + 2 > len(payload):
                        boundaries.add(frame)
                        break
                    size = _u16(payload, offset)
                    end = offset + 2 + size
                    if end > len(payload) or (action in (0x8E, 0x9B) and size < 2):
                        boundaries.add(frame)
                        break
                    # A function definition's body follows its action record;
                    # defining it does not run its internal branches.
                    offset = end + (_u16(payload, end - 2) if action in (0x8E, 0x9B) else 0)
                    if offset > len(payload):
                        boundaries.add(frame)
                        break
    return boundaries


def _control_labels(timelines):
    """Find static captions belonging to a group of timeline buttons.

    A label must appear/disappear with at least two nearby buttons. Text content
    and language play no part in identifying these control groups.
    """
    frames = {symbol: _timeline(tags) for symbol, tags in timelines.items()}
    buttons, text_bounds = set(), {}
    for tags in timelines.values():
        for code, payload in tags:
            if code in (7, 34):
                buttons.add(_u16(payload))
            elif code in (11, 33):
                bits = _Bits(payload, 2)
                count = bits.get(5)
                text_bounds[_u16(payload)] = tuple(bits.signed(count) for _ in range(4))

    def bounds(symbol, active=frozenset()):
        if symbol in text_bounds:
            return text_bounds[symbol]
        timeline = frames.get(symbol, [])
        if symbol in active or len(timeline) != 1:
            return None
        if any((code == 12 and payload != CONTROL_LABEL_MARKER) or code == 59 or (code in (26, 70) and payload[0] & 128)
               for code, payload in timelines[symbol]):
            return None
        points = []
        for item in timeline[0].values():
            if item.symbol in buttons:
                return None
            box = bounds(item.symbol, active | {symbol})
            if box is not None:
                points.extend(_point(item.matrix, x, y) for x in box[:2] for y in box[2:])
        if points:
            return min(x for x, y in points), max(x for x, y in points), min(y for x, y in points), max(y for x, y in points)
        return None

    labels = set()
    for timeline in frames.values():
        occurrences = defaultdict(list)
        for frame, display in enumerate(timeline):
            for depth, item in display.items():
                if item.visible and item.alpha:
                    occurrences[depth, item.symbol].append(frame)
        controls = [(depth, symbol, present) for (depth, symbol), present in occurrences.items() if symbol in buttons]
        for (depth, symbol), present in occurrences.items():
            if symbol not in frames or len(present) < 2:
                continue
            peers = [control_depth for control_depth, _, control_frames in controls if control_frames == present]
            if len(peers) < 2:
                continue
            box = bounds(symbol)
            if box is None:
                continue
            for frame in present:
                display = timeline[frame]
                points = [_point(display[depth].matrix, x, y) for x in box[:2] for y in box[2:]]
                left, right = min(x for x, y in points), max(x for x, y in points)
                top, bottom = min(y for x, y in points), max(y for x, y in points)
                padding = 3 * (bottom - top)
                nearby = sum(left - padding <= display[peer].matrix[4] <= right + padding
                             and top - padding <= display[peer].matrix[5] <= bottom + padding for peer in peers)
                if nearby < 2:
                    break
            else:
                labels.add(symbol)
    return labels


def control_label_symbols(data):
    return _control_labels(_timelines(data))


class FlashTextIndex:
    """Match a live screen and return subsequent distinct timeline screens."""

    def __init__(self, exe_path, *, policy=None):
        self.prefetch_policy = policy
        self.exe_path = Path(exe_path)
        self._file_revision = None
        self._predictions = OrderedDict()
        self._screens = None
        self._occurrences = defaultdict(list)

    @staticmethod
    def _check():
        signal = call_cancelled.get()
        if signal is not None and signal.is_set():
            raise CancelledError('Flash forecast changed')

    def _revision(self):
        stat = self.exe_path.stat()
        return stat.st_size, stat.st_mtime_ns

    def _load(self):
        revision = self._revision()
        data = self.exe_path.read_bytes()
        if data[:2] == b"MZ":
            size = struct.unpack_from("<I", data, len(data) - 4)[0]
            data = data[-8-size:-8]
        data = decode_swf(data)
        timelines = _timelines(data)
        fonts, text, edit_text = {}, {}, {}
        for tags in timelines.values():
            for code, payload in tags:
                self._check()
                if code in (13, 62, 48, 75):
                    symbol, chars = _font_codes(code, payload)
                    fonts[symbol] = chars
        for tags in timelines.values():
            for code, payload in tags:
                self._check()
                if code in (11, 33):
                    text[_u16(payload)] = _static_glyphs(code, payload, fonts)
                elif code == 37:
                    edit_text[_u16(payload)] = _edit_text(payload)
        frames = {symbol: _timeline(tags) for symbol, tags in timelines.items()}
        branch_frames = {symbol: _timeline_branch_frames(tags) for symbol, tags in timelines.items()}
        controls = _control_labels(timelines)

        def render(symbol, frame, active):
            self._check()
            if symbol in active or symbol in controls:
                return "", False
            if symbol in edit_text:
                return edit_text[symbol].text, False
            timeline = frames.get(symbol, [])
            if not timeline:
                return "", False
            ordinal = (frame - 1) % len(timeline)
            boundary = ordinal in branch_frames[symbol]
            display = timeline[ordinal]
            direct, snapshot_parts, children = [], [], []
            for depth, item in sorted(display.items()):
                if not item.alpha or not item.visible:
                    continue
                if item.symbol in text:
                    direct.extend((char, *_point(item.matrix, x, y), height * abs(item.matrix[3]))
                                  for char, x, y, height in text[item.symbol])
                    snapshot_parts.extend(char for char, _x, _y, _height in text[item.symbol])
                elif item.symbol in edit_text and edit_text[item.symbol].was_static:
                    # WasStatic fields contribute text, but no getTextRunInfo glyphs.
                    snapshot_parts.append(edit_text[item.symbol].text)
                elif item.symbol in frames or item.symbol in edit_text:
                    children.append((depth, item))
            parts = [_join_glyphs(direct, "".join(snapshot_parts))]
            # Native AVM1 enumeration visits newer child instances first.
            for _depth, item in sorted(children, key=lambda pair: (pair[1].first_frame, pair[0]), reverse=True):
                child, obstructed = render(item.symbol, frame - item.first_frame + 1, active | {symbol})
                parts.append(child)
                boundary = boundary or obstructed
            return "\n".join(part for part in parts if part), boundary

        pages, boundaries, occurrences = {}, {}, defaultdict(list)
        for symbol, timeline in frames.items():
            rows = [render(symbol, index + 1, set()) for index in range(len(timeline))]
            pages[symbol] = [_normalize(source) for source, _ in rows]
            boundaries[symbol] = [index for index, (_, boundary) in enumerate(rows) if boundary]
        fingerprint = hashlib.sha256(json.dumps([pages, boundaries], ensure_ascii=False,
            sort_keys=True).encode('utf-8')).hexdigest()
        for symbol, screens in pages.items():
            for index, source in enumerate(screens):
                if source:
                    occurrences[source].append((symbol, index))
        self._check()
        if revision != self._revision():
            raise ValueError('Flash resource changed during indexing')
        self._screens, self._branch_frames, self._occurrences = pages, boundaries, occurrences
        self.resource_revision, self._file_revision = fingerprint, revision
        self._predictions.clear()

    def native_resource(self, request):
        if self._screens is None:
            self._load()
        if request['kind'] == 'flash.meta':
            root = self._screens.get(0, [])
            frame = int(request['frame'])
            return dict(current=root[frame-1] if 0 < frame <= len(root) else None,
                        root_count=len(root), occurrences=self._occurrences.get(request['source'], []))
        if request['kind'] == 'flash.screens':
            symbol, start = int(request['symbol']), int(request['start'])
            if symbol not in self._screens or start < 0:
                raise ValueError('Unknown Flash resource position')
            screens = self._screens[symbol]
            boundaries = self._branch_frames[symbol]
            index = bisect_left(boundaries, start - 1)
            end = boundaries[index] if index < len(boundaries) else len(screens)
            return dict(items=screens[start:min(start+256, end)], total=end)
        raise ValueError('Unknown Flash resource request')

    def lookahead(self, source: str, root_frame: int, count: int) -> list[dict]:
        if not count or self.prefetch_policy is None or not self.prefetch_policy.available:
            return []
        if self._file_revision != self._revision():
            self._load()
        key = self.prefetch_policy.generation, _normalize(source), root_frame, count
        if key not in self._predictions:
            result = self.prefetch_policy.engine('flash', dict(source=key[1], frame=root_frame, count=count),
                self.resource_revision, self.native_resource, self._check)
            self._check()
            if result is None or self._file_revision != self._revision():
                return []
            self._predictions[key] = result
            if len(self._predictions) > 32:
                self._predictions.popitem(last=False)
        return self._predictions[key]

    def all_texts(self):
        if self._screens is None:
            self._load()
        yield from self._occurrences
