"""Validated legacy Alice runtime identities and display contracts."""
from __future__ import annotations

from collections import defaultdict
from configparser import ConfigParser, Error as ConfigError
import hashlib
from pathlib import Path
import re
import struct

from native_engines.coff import function_symbols
from native_engines.pe_contracts import entry_contract


TEXTHOOK_SYMBOLS = ("_texthook_message", "_texthook_newline", "_texthook_nextpage", "_texthook_keywait")
SYSTEM3_SDL_UTF8_SHA256 = 'cfc24b5317a6020ba52b6b0bec79bd035e4d08f1f47bac9be8d455d30b005d7a'
SYSTEM3_LITERAL = re.compile(rb"(['\"])([^'\\\x00-\x1f]{1,196}?)\1")
SYSTEM3_FULLWIDTH = {code: code + 0xFEE0 for code in range(0x21, 0x7f)}
SYSTEM3_FULLWIDTH.update(str.maketrans({" ": "　", '"': "”", "'": "’", "\\": "￥", "`": "‘"}))


def _imports(pe):
    pe.parse_data_directories(directories=[1])
    return {entry.name: entry.address for library in getattr(pe, "DIRECTORY_ENTRY_IMPORT", [])
            for entry in library.imports if entry.name}


def _direct_call_candidates(code, start):
    """Candidate rel32 calls; probes verify instruction boundaries at runtime."""
    for match in re.finditer(b"\xe8", code):
        offset = match.start()
        if offset + 5 <= len(code):
            yield start + offset, start + offset + 5 + struct.unpack_from("<i", code, offset + 1)[0]


def _functions(image, sections):
    """MSVC x86 function entries with an EBP frame and aligned CC padding."""
    result = []
    for section in sections:
        if not section.Characteristics & 0x20000000:
            continue
        begin, end = section.VirtualAddress, section.VirtualAddress + section.Misc_VirtualSize
        for match in re.finditer(b"\x55\x8b\xec", image[begin:end]):
            start = begin + match.start()
            if start % 16 == 0 and image[start - 1:start] == b"\xcc":
                result.append(start)
    return result


def _system3_layout(image, entries, renderer):
    """Recover the old AGS text contexts and erasure ABI from their accesses."""
    body = image[renderer:renderer + 1024]
    menu = re.search(rb"\x80\xbe(.{4})\x00\x74.\x8b\x86(.{4})\xbb\x02\x00\x00\x00\x8b\x96(.{4})\x8b\xbe(.{4})", body, re.S)
    text = re.search(rb"\x8b\x86(.{4})\x8b\x9e(.{4})\x8b\x96(.{4})\x8b\xbe(.{4})", body, re.S)
    if menu is None or text is None:
        raise ValueError("System3 text context layout was not found")
    draw_menu, menu_y, menu_font, menu_x = [struct.unpack("<I", value)[0] for value in menu.groups()]
    text_y, screen, text_font, text_x = [struct.unpack("<I", value)[0] for value in text.groups()]
    if not (menu_y == menu_x + 4 and menu_font == menu_x + 8 and
            text_y == text_x + 4 and text_font == text_x + 12 and
            draw_menu == menu_x + 17 and screen < text_x):
        raise ValueError("System3 text context accesses are inconsistent")
    clears = []
    for start, end in zip(entries, entries[1:]):
        code = image[start:end]
        # clear_text_window(index, erase) writes the verified cursor fields,
        # resets maximum line height, and uses sy + 2 (unlike open/close).
        tail = (b"\x89\xbe" + struct.pack("<I", text_x) + b"\x8d\x43\x02\x5f\x89\x86" +
                struct.pack("<I", text_y) + b"\xc7\x86" + struct.pack("<I", text_x + 20) + b"\0" * 4)
        head = re.search(rb"\x69\x45\x08(.{4})\x80\x7d\x0c\x00", code, re.S)
        rect = re.search(rb"\x8b\xbc\x30(.{4})\x8b\x9c\x30(.{4})\x8b\x8c\x30(.{4})\x8b\x94\x30(.{4})", code, re.S)
        if tail in code and head and rect and b"\xc2\x08\0" in code:
            stride = struct.unpack("<I", head[1])[0]
            offsets = [struct.unpack("<I", value)[0] for value in rect.groups()]
            if stride > 16 and offsets == [offsets[0] + i * 4 for i in range(4)]:
                clears.append({"address": start, "stride": stride, "rect": offsets[0]})
    menu_clear = (b"\x0f\xb6\x81" + struct.pack("<I", menu_font + 6) +
                  b"\x68\x00\xc0\x12\x00\x50\x8b\x41\x14\xff\x70\x14\xe8")
    matches = [match.start() for match in re.finditer(re.escape(menu_clear), image)]
    if len(clears) != 1 or len(matches) != 1:
        raise ValueError("Unique System3 text/menu erasure boundaries were not found")
    stride = clears[0]["stride"]
    menu_rect = clears[0]["rect"] - 10 * stride
    opened, closed = [], []
    for start, end in zip(entries, entries[1:]):
        code = image[start:end]
        indexed = re.search(rb"\x69[\x45\x4d\x55\x5d\x65\x6d\x75\x7d]\x08" + re.escape(struct.pack("<I", stride)), code)
        if indexed is None or b"\xc2\x04\0" not in code:
            continue
        pointer = struct.pack("<I", menu_rect + 20)
        if pointer not in code:
            continue
        if struct.pack("<I", menu_y) in code and struct.pack("<I", menu_font + 7) in code:
            opened.append(start)
        elif (b"\x83\xba" + pointer + b"\0" in code and
              b"\x80\xba" + struct.pack("<I", menu_rect + 17) + b"\0" in code):
            closed.append(start)
    if len(opened) != 1 or len(closed) != 1:
        raise ValueError("Unique System3 menu visibility boundaries were not found")
    menu_body = image[opened[0]:opened[0] + 128]
    menu_fixed = menu_font + 7
    # The offscreen menu buffer is copied only through the native window's
    # rectangle. Confirm its three common coordinates and both bottom branches.
    pack = lambda value: struct.pack("<I", value)
    menu_accesses = (b"\x80\xbe" + pack(menu_fixed) + b"\0",
                     b"\x8b\x93" + pack(menu_rect) + b"\x8b\xbb" + pack(menu_rect + 4) +
                     b"\x8b\x83" + pack(menu_rect + 8),
                     b"\x8b\x8b" + pack(menu_rect + 12),
                     b"\x8b\x8e" + pack(menu_y) + b"\x49\x03\xcf")
    if not all(access in menu_body for access in menu_accesses):
        raise ValueError("System3 menu copied-rectangle accesses are inconsistent")
    windows = _system3_windows(image, entries, clears[0], text_x, text_y)
    return {"draw_menu": draw_menu, "screen": screen, "text_x": text_x, "text_y": text_y,
            "text_font": text_font, "menu_x": menu_x, "menu_y": menu_y, "menu_font": menu_font,
            "clear_text": clears[0], "clear_menu": matches[0], "open_menu": opened[0], "close_menu": closed[0],
            "menu_rect": menu_rect, "menu_fixed": menu_fixed, "text_windows": windows}


def _system3_windows(image, entries, clear, text_x, text_y):
    """Verify the paired screen/content buffers used by text-window restore."""
    stride, base = clear["stride"], clear["rect"]
    # Four coordinates, two bools and padding precede two equal saved-image
    # records (pointer, rectangle and palette). Confirm both directions below.
    saved_screen = 20
    saved_window = (stride + saved_screen) // 2
    if saved_window % 4 or saved_window <= saved_screen or 2 * saved_window - saved_screen != stride:
        raise ValueError("Unsupported System3 saved-window layout")
    candidates = {saved_screen: [], saved_window: []}
    pack = lambda value: struct.pack("<I", value)
    indexed = rb"\x69[\x45\x4d\x55\x5d\x65\x6d\x75\x7d]\x08" + re.escape(pack(stride))
    for start, end in zip(entries, entries[1:]):
        code = image[start:end]
        if not (re.search(indexed, code[:48]) and b"\xc2\x08\0" in code and
                pack(text_x) in code and pack(text_y) in code and pack(base + 17) in code):
            continue
        for saved, restored in ((saved_screen, saved_window), (saved_window, saved_screen)):
            stores = all(re.search(rb"\x89[\x86\x8e\x96\x9e\xa6\xae\xb6\xbe]" + re.escape(pack(base + saved + offset)), code)
                         for offset in range(0, 20, 4))
            loads = re.search(rb"(?:\x8b[\x86\x8e\x96\x9e\xa6\xae\xb6\xbe]|\x83\xbe)" +
                              re.escape(pack(base + restored)), code)
            if stores and loads:
                candidates[saved].append(start)
    if any(len(value) != 1 for value in candidates.values()):
        raise ValueError("Unique System3 text-window save/restore boundaries were not found")
    return {"open": candidates[saved_screen][0], "close": candidates[saved_window][0],
            "frame": 16, "push": 17, "screen": saved_screen, "window": saved_window}


def system3_contract(executable: str | Path) -> dict:
    """Discover the byte-string renderer through both SDL glyph paths.

    This compiler emits incremental-linker E9 thunks. Resolving them is part
    of the call graph, rather than treating each thunk as a renderer.
    """
    import bisect
    import pefile

    pe = pefile.PE(str(executable), fast_load=True)
    try:
        if pe.FILE_HEADER.Machine != 0x14C:
            raise ValueError("System3 SDL requires a 32-bit player")
        imports = _imports(pe)
        required = (b"TTF_RenderGlyph_Solid", b"TTF_RenderGlyph_Shaded")
        if not all(name in imports for name in required):
            raise ValueError("System3 SDL glyph imports are absent")
        image = pe.get_memory_mapped_image()
        entries = _functions(image, pe.sections)

        def resolve(address):
            seen = set()
            while 0 <= address <= len(image) - 5 and image[address] == 0xE9:
                if address in seen:
                    return -1
                seen.add(address)
                address += 5 + struct.unpack_from("<i", image, address + 1)[0]
            return address

        callers = defaultdict(set)
        for section in pe.sections:
            if not section.Characteristics & 0x20000000:
                continue
            begin, end = section.VirtualAddress, section.VirtualAddress + section.Misc_VirtualSize
            for match in re.finditer(b"\xe8", image[begin:end]):
                call = begin + match.start()
                if call + 5 > end:
                    continue
                target = resolve(call + 5 + struct.unpack_from("<i", image, call + 1)[0])
                index = bisect.bisect_right(entries, call) - 1
                if index >= 0:
                    callers[target].add(entries[index])
        wrappers = []
        for name in required:
            thunk = image.find(b"\xff\x25" + struct.pack("<I", imports[name]))
            direct = image.find(b"\xff\x15" + struct.pack("<I", imports[name]))
            owners = set(callers.get(thunk, ())) if thunk >= 0 else set()
            if direct >= 0:
                index = bisect.bisect_right(entries, direct) - 1
                if index >= 0:
                    owners.add(entries[index])
            wrappers.append({caller for owner in owners for caller in callers.get(owner, ())})
        common = set.intersection(*wrappers)
        supported = []
        for start in common:
            next_index = bisect.bisect_right(entries, start)
            end = entries[next_index] if next_index < len(entries) else start + 4096
            body = image[start:end]
            # Verified old AGS::draw_text(const char*, bool): two stack
            # arguments, scans the incoming byte string, and terminates ret 8.
            if b"\xc2\x08\x00" not in body or not re.search(b"\x8b[\x40-\x7f]\x08", body):
                continue
            supported.append(start)
        if len(supported) != 1:
            raise ValueError("A unique System3 byte-string renderer was not found")
        address = supported[0]
        layout = _system3_layout(image, entries, address)
        contract = {"family": "system3_sdl", "module": Path(executable).name, "renderer": address, "text_argument": 0,
                    "layout": layout, **entry_contract(pe, address)}
        if presentation := _system3_presentation(image, entries, layout, imports, resolve):
            contract['presentation'] = presentation
            if hashlib.sha256(pe.__data__).hexdigest() == SYSTEM3_SDL_UTF8_SHA256:
                contract['route'] = {'prompt_return': [0x259e9, 0x2a169, 0x2e969],
                                     'program': 0x24, 'length': 0x28, 'position': 0x2c,
                                     'halfwidth': 0x12f6ac}
        return contract
    finally:
        pe.close()


def _system3_presentation(image, entries, layout, imports, resolve):
    names = ('SDL_RenderClear', 'SDL_RenderCopy', 'SDL_RenderPresent')
    required = (*names, 'SDL_UpdateTexture', 'SDL_Delay')
    if not all(name.encode() in imports for name in required):
        return None
    pack = lambda value: struct.pack('<I', value)
    clear = layout['clear_text']
    bounds = re.compile(rb'\x8b\x9c\x38'+re.escape(pack(clear['rect']+8))+
                        rb'\x8d\x77\x5c\x8b\x8c\x38'+re.escape(pack(clear['rect']+12))+
                        rb'\x83\xeb\x10\x83\xe9\x10')
    prompts = [start for start,end in zip(entries,entries[1:])
               if image[start+4:start+11] == b'\x69\x45\x08'+pack(clear['stride'])
               and bounds.search(image[start:end]) and b'\x6a\x10\x6a\x10' in image[start:end]
               and b'\xc2\x04\x00' in image[start:end]]
    if len(prompts)!=1:
        return None
    # This renderer commits the entire streaming texture within one native
    # batch, with no intervening crop, extra layer or grading operation.
    pattern = rb'\x56\x8b\xf1\x80\xbe.{4}\x00\x74\x29\xff\x76\x04(\xe8.{4})' \
              rb'\x6a\x00\x6a\x00\xff\x76\x08\xff\x76\x04(\xe8.{4})\xff\x76\x04(\xe8.{4})' \
              rb'\x83\xc4\x18\xc6\x86.{4}\x00\x5e\xc3'
    commits = []
    for match in re.finditer(pattern,image,re.S):
        for index,name in enumerate(names,1):
            target = resolve(match.end(index)+struct.unpack('<i',match[index][1:])[0])
            if image[target:target+6] != b'\xff\x25'+pack(imports[name.encode()]):
                break
        else:
            commits.append({'prompt':prompts[0],'copy_return':match.end(2),'present_return':match.end(3)})
    return commits[0] if len(commits)==1 else None


class System3DiskPages:
    def __init__(self, program):
        self.program = program

    def runtime(self):
        matches = defaultdict(dict)
        for page, data in self.program.items():
            digest = hashlib.sha256(data).hexdigest()
            bucket = matches[len(data)]
            bucket[digest] = None if digest in bucket else page
        return {length: {digest: page for digest, page in pages.items() if page is not None}
                for length, pages in matches.items()}

    @staticmethod
    def _visible_text(literal):
        try:
            text = literal.decode('utf-8')
        except UnicodeDecodeError:
            return None
        if any(0xff61 <= ord(char) <= 0xff9f or 0xe000 <= ord(char) <= 0xf8ff or ord(char) > 0xffff
               for char in text):
            return None
        return text.translate(SYSTEM3_FULLWIDTH)

    def matches_current(self, page, position, rows):
        data = self.program.get(page, b'')
        if not rows or not 2 <= position < len(data) or data[position:position+1] != b'A':
            return False
        cursor = position - (data[position-1:position] == b'R')
        for index, row in enumerate(reversed(rows)):
            quote = data[cursor-1:cursor] if cursor >= 4 else b''
            if quote not in (b"'", b'"'):
                return False
            start = data.rfind(quote, max(2, cursor-198), cursor-1)
            literal = SYSTEM3_LITERAL.fullmatch(data, start, cursor) if start >= 2 else None
            if not literal or self._visible_text(literal[2]) != row:
                return False
            cursor = start
            if index+1 < len(rows):
                if data[cursor-1:cursor] != b'R':
                    return False
                cursor -= 1
        return True

    def successors(self, page, position, count, max_rows):
        data = self.program.get(page, b'')
        if not 2 <= position < len(data) or data[position:position+1] != b'A':
            return []
        cursor = position + 1
        items = []
        for _ in range(count):
            lines = []
            for _ in range(max_rows):
                literal = SYSTEM3_LITERAL.match(data, cursor)
                if not literal:
                    return items
                line = self._visible_text(literal[2])
                if not line or not line.strip() or literal[1] in literal[2]:
                    return items
                lines.append(line)
                cursor = literal.end()
                if data[cursor:cursor+1] != b'R':
                    break
                cursor += 1
                if data[cursor:cursor+1] == b'A':
                    break
            if not lines or data[cursor:cursor+1] != b'A':
                break
            source = '\n'.join(lines).strip()
            items.append(dict(source=source,display_text=source,
                              location={'resource':'ADISK.DAT','page':page,'position':cursor}))
            cursor += 1
        return items


def system3_disk_pages(executable):
    root = Path(executable).parent
    try:
        config = ConfigParser(interpolation=None)
        config.read(root/'system3.ini', encoding='utf-8-sig')
        if config.get('config', 'encoding', fallback='').strip().casefold() != 'utf-8':
            return None
        disk = (root/'ADISK.DAT').read_bytes()
        link, first = struct.unpack_from('<HH', disk)
    except (OSError, UnicodeError, ConfigError, struct.error):
        return None
    start, stop = (link-1)*256, (first-1)*256
    if not 4 <= start < stop <= len(disk):
        return None
    result = {}
    for page, pos in enumerate(range(start, stop, 2)):
        number, index = disk[pos:pos+2]
        if number != 1 or not 2 <= index*2 <= start-4:
            continue
        first, last = struct.unpack_from('<HH', disk, index*2)
        begin, end = (first-1)*256, (last-1)*256
        if stop <= begin < end <= len(disk):
            result[page] = disk[begin:end]
    return System3DiskPages(result) if result else None


def xsystem35_contract(executable: str | Path) -> dict:
    required = TEXTHOOK_SYMBOLS + ("_sdl_drawString", "_ags_fillRectangle", "_sel_select", "_sl_jmpNear",
                                  "_ags_drawString", "_encloseElement", "_sdl_copyArea", "_sdl_updateArea",
                                  "_sdl_updateScreen", "_SDL_RenderPresent")
    symbols = function_symbols(executable, required)
    contract = {"family": "xsystem35", "module": Path(executable).name,
                "symbols": {name.removeprefix("_texthook_"): symbols[name]["rva"]
                                                  for name in TEXTHOOK_SYMBOLS}}
    # This SDL ABI returns SDL_Rect by value through a hidden first pointer;
    # the UTF-8 text is the fourth stack argument. Verify the actual wrapper.
    import pefile
    pe = pefile.PE(str(executable), fast_load=True)
    try:
        address = symbols["_sdl_drawString"]["rva"]
        body = pe.get_data(address, 80)
        if not (body.startswith(bytes.fromhex("565383ec248b7424308b5c2440")) and
                bytes.fromhex("8b44243c") in body and bytes.fromhex("89f05b5ec3") in body):
            raise ValueError("Unsupported xsystem35 SDL text-render ABI")
        selection = symbols["_sel_select"]["rva"]
        selection_end = symbols["_sl_jmpNear"]["rva"]
        draw = symbols["_ags_drawString"]["rva"]
        boundary_callers = {name: [] for name in ("nextpage", "keywait")}
        starts = sorted({symbol["rva"] for symbol in symbols.values()})
        for start, end in zip(starts, starts[1:]):
            calls = {target for _, target in _direct_call_candidates(pe.get_data(start, end - start), start)}
            for name in boundary_callers:
                if symbols["_texthook_" + name]["rva"] in calls:
                    boundary_callers[name].append([start, end])
        if not all(boundary_callers.values()):
            raise ValueError("xsystem35 notification call sites were not found")
        render_present = symbols["_SDL_RenderPresent"]["rva"]
        present_ranges = []
        for name, symbol in symbols.items():
            start = symbol["rva"]
            if not name.startswith("_sdl_") or start == starts[-1]:
                continue
            end = min(value for value in starts if value > start)
            if render_present in {target for _, target in _direct_call_candidates(pe.get_data(start, end-start), start)}:
                present_ranges.append([start, end])
        if not present_ranges:
            raise ValueError("xsystem35 native screen commit was not found")
        graphics = {"copy": symbols["_sdl_copyArea"]["rva"], "stage": symbols["_sdl_updateArea"]["rva"],
                    "present_ranges": sorted(present_ranges), "render_present": render_present}
        graphics["entries"] = {name: entry_contract(pe, graphics[name]) for name in ("copy", "stage")}
        callers = []
        for name in ("_sel_select", "_encloseElement"):
            start = symbols[name]["rva"]
            end = min(value["rva"] for value in symbols.values() if value["rva"] > start)
            code = pe.get_data(start, end - start)
            calls = {target for _, target in _direct_call_candidates(code, start)}
            if start == selection and selection_end not in calls:
                raise ValueError("Unsupported xsystem35 selection-exit contract")
            if draw not in calls:
                raise ValueError("Unsupported xsystem35 selection-render contract")
            callers.append([start, end])
        contract.update({"renderer": address, "erase": symbols["_ags_fillRectangle"]["rva"],
                         "draw": draw, "menu_callers": callers, "selection_end": selection_end,
                         "boundary_callers": boundary_callers,
                         "graphics": graphics,
                         "entry_bytes": body[:16].hex()})
        presentation_calls = ('msg_putMessage', 'msg_nextPage', 'msg_hitAnyKey', 'msg_openWindow',
                              'msg_setFontSize',
                              'ags_fillRectangle', 'SDL_UpperBlit', 'SDL_UpdateTexture',
                              'SDL_RenderCopy', 'SDL_RenderClear', 'SDL_RenderPresent', 'SDL_Delay',
                              'SDL_FreeSurface', 'SDL_DestroyTexture', 'SDL_DestroyRenderer')
        if all('_' + name in symbols for name in presentation_calls):
            contract['presentation'] = {name: symbols['_' + name]['rva'] for name in presentation_calls}
            if route := _xsystem35_route_contract(pe, symbols, starts):
                contract['route'] = route
    finally:
        pe.close()
    return contract


def _xsystem35_route_contract(pe, symbols, starts):
    """Verify the scenario globals and the dispatcher's explicit page wait."""
    names = ('sl_getPage', 'sl_getIndex', 'sl_getc', 'check_command', 'commands2F7C', 'sl_getadr',
             'sys_addMsg', 'sys_hit_any_key', 'msg_nextPage', 'sl_jmpNear', 'sl_jmpFar', 'sl_jmpFar2')
    if any('_' + name not in symbols for name in names):
        return None
    rvas = {name: symbols['_' + name]['rva'] for name in names}
    image_base = pe.OPTIONAL_HEADER.ImageBase

    def global_rva(raw):
        value = struct.unpack('<I', raw)[0] - image_base
        return value if any(s.Characteristics & 0x80000000 and
                            s.VirtualAddress <= value <= s.VirtualAddress + s.Misc_VirtualSize - 4
                            for s in pe.sections) else None

    addresses = []
    for name in ('sl_getPage', 'sl_getIndex'):
        code = pe.get_data(rvas[name], 6)
        if not re.fullmatch(rb'\xa1.{4}\xc3', code, re.S):
            return None
        addresses.append(global_rva(code[1:5]))
    page, position = addresses
    code = pe.get_data(rvas['sl_getc'], 25)
    fetch = re.fullmatch(rb'\xa1(.{4})\x8d\x50\x01\x89\x15\1\x8b\x15(.{4})\x0f\xb6\x04\x02\xc3', code, re.S)
    program = global_rva(fetch[2]) if fetch and global_rva(fetch[1]) == position else None
    if None in (page, position, program) or len({page, position, program}) != 3:
        return None
    begin = rvas['check_command']
    end = next((start for start in starts if start > begin), begin)
    dispatch = pe.get_data(begin, end - begin)
    # In the validated 32-bit build the A branch waits, then tail-calls
    # msg_nextPage(true). The auto-wrap wait belongs to a different caller.
    sites = []
    for pc, target in _direct_call_candidates(dispatch, begin):
        if target != rvas['sys_hit_any_key']:
            continue
        tail = pe.get_data(pc + 5, 20)
        if (re.fullmatch(rb'\xc7\x44\x24.\x01\0\0\0\x83\xc4.[\x58-\x5f]{4}\xe9.{4}', tail, re.S)
                and pc + 25 + struct.unpack_from('<i', tail, 16)[0] == rvas['msg_nextPage']):
            sites.append(pc)
    if len(sites) != 1:
        return None
    messages = rvas['commands2F7C']
    handler = pe.get_data(messages, 60)
    # The literal-message command reads a 32-bit MSGI index and passes that
    # entry to the same native message path used by the visible text.
    access = re.search(rb'(\xe8.{4})\x89\xc3\xa1(.{4})\x39\x98(.{4})\x7e.'
                       rb'\x8b\x80(.{4})\x8b\x04\x98\x89\x04\x24(\xe8.{4})', handler, re.S)
    if not access or any(messages + access.end(i) + struct.unpack('<i', access[i][1:])[0] != rvas[name]
                         for i, name in ((1, 'sl_getadr'), (5, 'sys_addMsg'))):
        return None
    owner = global_rva(access[2])
    count, table = (struct.unpack('<I', access[i])[0] for i in (3, 4))
    if owner is None or not 0 < count < table < 0x10000:
        return None
    add = rvas['sys_addMsg']
    add_code = pe.get_data(add, 29)
    mode_access = re.match(rb'\x56\x53\x83\xec\x14\xa1(.{4})\x8b\x74\x24\x20\x83\xf8\x01\x74.\x83\xf8\x02', add_code, re.S)
    mode = global_rva(mode_access[1]) if mode_access else None
    if mode is None:
        return None
    wait = sites[0]
    result = {'page': page, 'position': position, 'program': program,
              'wait': {'rva': wait, **entry_contract(pe, wait, 25)},
              'messages': {'rva': messages, 'owner': owner, 'count': count, 'table': table,
                           **entry_contract(pe, messages, 58)},
              'mode': {'rva': add, 'field': mode, **entry_contract(pe, add, 22)},
              'navigation': [rvas[name] for name in ('sl_jmpNear', 'sl_jmpFar', 'sl_jmpFar2')]}
    inline_symbols = ('_commands2F21', '_sys_getString', '_sys_setCharacterEncoding')
    if all(name in symbols for name in inline_symbols):
        inline, read_string, set_encoding = (symbols[name]['rva'] for name in inline_symbols)
        code = pe.get_data(inline, 27)
        setter = re.fullmatch(rb'\x8b\x54\x24\x04\xa1(.{4})\x89\x50(.)\xc3',
                              pe.get_data(set_encoding, 13), re.S)
        read_code = pe.get_data(read_string, 52)
        read_calls = [target for _, target in _direct_call_candidates(read_code, read_string)]
        # 2F21 reads a zero-terminated string using the same byte fetcher,
        # then passes it to the same message path used by the AIN handler.
        if (setter and global_rva(setter[1]) == owner and 4 <= setter[2][0] <= 0x40 and
                read_calls == [rvas['sl_getc']] and b'\x39\xc6\x75' in read_code and
                re.fullmatch(rb'\x83\xec\x1c\xc7\x04\x24\0{4}\xe8.{4}\x89\x04\x24\xe8.{4}\x83\xc4\x1c\xc3', code, re.S) and
                [target for _, target in _direct_call_candidates(code, inline)] == [read_string, add]):
            result['inline'] = {'command': {'rva': inline, **entry_contract(pe, inline, len(code))},
                                'reader': {'rva': read_string, **entry_contract(pe, read_string, len(read_code))},
                                'encoding': {'rva': set_encoding, 'field': setter[2][0],
                                             **entry_contract(pe, set_encoding, 13)}}
    return result


def detect_alice_legacy(executable: str | Path):
    import pefile

    path = Path(executable)
    if path.suffix.casefold() != ".exe":
        return None
    try:
        with path.open("rb") as source:
            header = source.read(64)
            if len(header) < 64 or header[:2] != b"MZ":
                return None
            source.seek(struct.unpack_from("<I", header, 60)[0])
            if source.read(6) != b"PE\0\0\x4c\x01":
                return None
        pe = pefile.PE(str(path), fast_load=True)
        try:
            image = pe.__data__
            if pe.FILE_HEADER.NumberOfSymbols and image.find(b"xsystem35") >= 0:
                xsystem35_contract(path)
                return "xsystem35", path.parent.resolve(), ""
            if (path.parent / "SDL2_ttf.dll").is_file() and image.find(b"This is save data for System3") >= 0:
                system3_contract(path)
                return "system3_sdl", path.parent.resolve(), ""
            pe.parse_data_directories(directories=[2])
            for group in getattr(pe, "FileInfo", []) or []:
                for info in group:
                    for table in getattr(info, "StringTable", []):
                        if table.entries.get(b"InternalName") == b"System39":
                            return "system39", path.parent.resolve(), table.entries.get(b"FileVersion", b"").decode("ascii")
        finally:
            pe.close()
    except (OSError, ValueError, pefile.PEFormatError):
        return None
    return None
