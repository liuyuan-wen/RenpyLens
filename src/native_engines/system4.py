"""System4 message pages and explicitly displayed string arguments."""
from __future__ import annotations

from collections import defaultdict
from pathlib import Path
import re

from .ain import AinFile, normalize


class System4Index:
    def __init__(self, path, check=lambda: None, progress=lambda *args: None):
        self.ain = AinFile(path, check)
        self.check = check
        self.progress = lambda done: progress(done, len(self.ain.code), Path(path).name)
        self.codec = self.ain.codec
        self.rows = []
        self.by_text = defaultdict(list)
        self.fragments = defaultdict(list)
        self.name_calls = {}
        self.choice_calls = {}
        self.line_calls, self.page_calls = set(), set()
        self._vm_pages, self._vm_messages = {}, {}
        functions = self.ain.functions
        # Names here describe the engine's script API and parameter contract,
        # rather than any particular game's characters or executable names.
        for i, function in enumerate(functions):
            names = [n.decode(self.codec, errors='replace').casefold() for n, _ in function.arguments]
            if 'name' in names and any('nameplate' in n or n == 'viewname' for n in names):
                self.name_calls[i] = names.index('name')
            if re.search(r'(?:選択肢|选择肢|choice).*(?:登録|注册|add|register)|^(?:選択肢|选择肢)$', function.name, re.I):
                candidates = [j for j, (n, t) in enumerate(function.arguments)
                              if t == 12 and n.decode(self.codec, errors='replace').casefold() in
                              {'text', 'caption', '文本', 'テキスト', '文字列'}]
                if len(candidates) == 1:
                    self.choice_calls[i] = candidates[0]
            if re.search(r'^(?:message::detail::)?R$', function.name):
                self.line_calls.add(i)
            if re.search(r'^(?:A|AFL_Message_A|message::detail::A)$', function.name):
                self.page_calls.add(i)
        self._scan()
        for row in self.rows:
            self.by_text[row['source']].append(row)
            for index, fragment in enumerate(row.get('fragments', [])):
                self.fragments[normalize(fragment)].append((row, index))

    def _scan(self):
        chunks, fragments, who, function, start = [], [], '', -1, 0
        stack = []
        linear, last_message = True, None

        def literal(value):
            try:
                return normalize(value.decode(self.codec)) if value is not None else ''
            except UnicodeDecodeError as exc:
                raise ValueError(f'Cannot decode displayed AIN string with {self.codec}') from exc

        def flush(boundary=None):
            nonlocal chunks, fragments, linear, last_message
            source = normalize(''.join(chunks))
            if source:
                row = dict(source=source, entry_type='dialogue', speaker=who,
                           character_id='system4:' + who if who else '',
                           address=start, function=function, fragments=fragments[:])
                self.rows.append(row)
                if boundary is not None and linear and last_message and self.ain.version == 4:
                    pc, index = last_message
                    page = (row, index, boundary + 6)
                    self._vm_messages[pc] = self._vm_pages[start] = page
            chunks, fragments = [], []
            linear, last_message = True, None

        for address, opcode, args in self.ain.instructions():
            if address % 16384 < 8:
                self.progress(address)
            if fragments and opcode != 0x59 and not (
                    opcode == 0x30 and (args[0] in self.line_calls or args[0] in self.page_calls)):
                linear = False
            if opcode == 0x61:  # FUNC
                flush(); function = args[0]; who = ''; stack = []
            elif opcode in {0x2f, 0x7e}:  # RETURN / ENDFUNC
                flush(); who = ''; stack = []
            elif opcode == 0x59:  # MSG
                if not 0 <= args[0] < len(self.ain.messages):
                    raise ValueError(f'Invalid AIN message index at {address:#x}')
                value = normalize(self.ain.messages[args[0]])
                if not chunks:
                    start = address
                elif not fragments:
                    linear = False
                chunks.append(value); fragments.append(value)
                last_message = (address, args[0])
            elif opcode == 0x41:  # S_PUSH
                if not 0 <= args[0] < len(self.ain.strings):
                    raise ValueError(f'Invalid AIN string index at {address:#x}')
                stack.append(self.ain.string_bytes[args[0]])
            elif opcode == 0:
                stack.append(None)
            elif opcode == 0x30:  # CALLFUNC
                callee = args[0]
                if not 0 <= callee < len(self.ain.functions):
                    raise ValueError(f'Invalid AIN function index at {address:#x}')
                n = len(self.ain.functions[callee].arguments)
                arguments = stack[-n:] if n and len(stack) >= n else [None] * n
                if callee in self.name_calls:
                    flush()
                    who = literal(arguments[self.name_calls[callee]])
                elif callee in self.choice_calls:
                    value = literal(arguments[self.choice_calls[callee]])
                    if value:
                        self.rows.append(dict(source=value, entry_type='choice', speaker='',
                                              character_id='', address=address, function=function))
                elif callee in self.line_calls:
                    chunks.append('\n')
                elif callee in self.page_calls:
                    flush(address if not n else None)
                # This scanner deliberately tracks only proven immediate
                # literals. Unknown stack effects invalidate that evidence.
                stack = []
            elif opcode in {0x2c, 0x2d, 0x2e, 0x5f, 0x60}:
                flush(); stack = []; who = ''
            elif opcode not in {0x59}:
                stack = []
        flush()

    def vm_anchor(self, pc, index, opcode):
        page = self._vm_messages.get(pc)
        if page and page[1] == index and opcode == list(self.ain.code[pc:pc+6]):
            return page
        return None

    def prefetch(self, page, count):
        result = []
        function = page[0]['function']
        following = page[2]
        for _ in range(count):
            candidate = self._vm_pages.get(following)
            if candidate is None or candidate[0]['function'] != function:
                break
            row, _, following = candidate
            result.append(dict(source=row['source'],display_text=row['source'],who=row['speaker'],
                               character_id=row['character_id'],location=self.vm_location(row)))
        return result

    @staticmethod
    def vm_location(row):
        return {'position':row['address'], 'function':row['function']}

    def runtime_config(self):
        libraries, sprite_presentation = [], []
        replay_api = {'SP_Create': [10] * 7, 'SP_TextCopy': [10, 10], 'SP_SetTextPos': [10, 10, 10],
                      'SP_SetTextCharSpace': [10, 10], 'SP_GetUnuseNum': [10], 'Update': []}
        parts = []
        for library, functions in self.ain.libraries:
            signatures = {name: [kind for _, kind in args] for name, args in functions}
            if (signatures.get('SP_TextDraw') == [10, 12, 13]
                    and signatures.get('SP_TextClear') == [10]):
                libraries.append(library)
                if self.codec == 'gbk' and all(signatures.get(name) == kinds for name, kinds in replay_api.items()):
                    sprite_presentation.append(library)
            # The public names, not the library label, identify this API
            # family. PartsEngine retained Parts_* text/state names while
            # replacing its visibility accessor with IsComponentShow.
            show = next((name for name in ('Parts_GetPartsShow', 'IsComponentShow')
                         if signatures.get(name) == [10]), None)
            state, text = 'Parts_GetInputState', 'Parts_SetText'
            if (show is None or signatures.get(state) != [10]
                    or signatures.get(text) != [10, 12, 10]):
                continue
            apis = [dict(name=text, string_arg=1, state_arg=2, append=False)]
            add = 'Parts_AddPartsText'
            if signatures.get(add) == [10, 12, 10]:
                apis.append(dict(name=add, string_arg=1, state_arg=2, append=True))
            release = 'Release'
            update = 'UpdateInputState' if signatures.get('UpdateInputState') == [10] else None
            layout = dict(left='Parts_GetPartsUpperLeftPosX', top='Parts_GetPartsUpperLeftPosY',
                          width='Parts_GetPartsWidth', height='Parts_GetPartsHeight',
                          parent='Parts_GetParentPartsNumber')
            if not update or not all(signatures.get(name) == ([10] if key == 'parent' else [10, 10])
                                     for key, name in layout.items()):
                layout = None
            construction = None
            # The two documented public families differ in their actual names;
            # use their signatures rather than the library label or game build.
            for prefix in ('Parts_', ''):
                clear, build = prefix+'ClearPartsConstructionProcess', prefix+'BuildPartsConstructionProcess'
                if not layout or signatures.get(clear) != [10, 10] or signatures.get(build) != [10, 10]:
                    continue
                text_signature = [10, 10, 10, 12, 10, 10, 10, 10, 10, 11, 10, 10, 10, 11, 10, 10, 10]
                text_apis = [dict(name=prefix+'Add'+operation+'TextToPartsConstructionProcess',
                                 string_arg=3, state_arg=16, construction=True)
                             for operation in ('Copy', 'Draw')
                             if signatures.get(prefix+'Add'+operation+'TextToPartsConstructionProcess') == text_signature]
                if text_apis:
                    construction = dict(clear=clear, build=build, text=text_apis,
                        create=[prefix+name for name in ('AddCreateToPartsConstructionProcess',
                                                         'AddCreatePixelOnlyToPartsConstructionProcess')
                                if signatures.get(prefix+name) == [10, 10, 10, 10]])
                    break
            presentation = None
            if (layout and signatures.get('Save') == [22] and signatures.get('Load') == [22]
                    and signatures.get(release) == [10] and self.ain.version == 6 and self.codec == 'gbk'):
                # The GUIEngine saves its own Parts state. Original text must
                # be restored before this state is read, copied or replaced.
                presentation = {
                    'save': [name for name in ('Save','SaveWithoutHideParts') if signatures.get(name) == [22]],
                    'load': ['Load'],
                    'read': [name for name, kinds in signatures.items() if kinds == [10, 20]
                             and re.fullmatch(r'Get(?:Label|Button|CheckBox|TextBox|MultiTextBox|ComboBox)Text', name)],
                    'replace': [name for name, kinds in signatures.items() if kinds and kinds[0] == 10
                                and (name in {'Parts_SetPartsCG','Parts_SetLoopCG','Parts_SetPartsFlat',
                                              'Parts_DeletePartsTopTextLine'}
                                     or re.fullmatch(r'Set(?:Label|Button|CheckBox|TextBox|MultiTextBox|ComboBox)Text', name))],
                    'style': [name for name, kinds in signatures.items() if kinds and kinds[0] == 10
                              and (name.startswith(('Parts_SetPartsFont','Parts_SetPartsText','Parts_AddPartsTextHighlight',
                                                   'Parts_ClearPartsTextHighlight'))
                                   or name in {'Parts_SetFont','Parts_SetTextCharSpace','Parts_SetTextLineSpace'})],
                }
            parts.append(dict(library=library, show=show, state=state, text=apis,
                              change=[name for name, kinds in signatures.items()
                                      if name in {'Parts_SetShow', 'SetComponentShow',
                                                  'Parts_SetInputState', 'Parts_SetParentPartsNumber'}
                                      and kinds in ([10, 47], [10, 10])],
                              reset=[name for name, kinds in signatures.items()
                                     if name in {'ReleaseAll', 'ReleaseAllWithoutSystem'}
                                     and kinds in ([], [22])],
                              update=update, layout=layout, construction=construction,
                              release=release if signatures.get(release) == [10] else None,
                              presentation=presentation))
        return {'sprite_libraries': libraries, 'parts_libraries': parts,
                'sprite_presentation_libraries': sprite_presentation}

    def scan(self):
        from core.dialogue_identity import script_entry
        for row in self.rows:
            self.check()
            yield script_entry(row, 'system4', {'address':row['address'], 'function':row['function']})
