"""SACT text-sprite contracts derived from the installed public query/draw API."""
from collections import Counter
import hashlib
from pathlib import Path
import re
import struct

from native_engines.pe_contracts import entry_contract


class System39Scenario:
    """Verified single-line literal pages in the selected S380 script archive."""

    def __init__(self, data):
        self.pages = {}
        for match in re.finditer(b'S380', data):
            start = match.start()
            if start + 18 > len(data):
                continue
            header, size, page, name_length = struct.unpack_from('<IIIH', data, start + 4)
            if not 18 + name_length <= header < size <= 1_048_576 or start + size > len(data):
                continue
            if page in self.pages:
                self.pages.clear()
                break
            program = data[start:start + size]
            self.pages[page] = (header, hashlib.sha256(program).hexdigest(), program)

    def identities(self):
        return {page: {'size': len(data), 'sha256': digest}
                for page, (_, digest, data) in self.pages.items()}

    @staticmethod
    def literal(data, position, encoding):
        if data[position:position + 2] != b'\x2f\x21':
            return None
        end = data.find(b'\0', position + 2, position + 1026)
        if end <= position + 2 or data[end + 1:end + 2] != b'A':
            return None
        try:
            source = data[position + 2:end].decode(encoding, 'strict')
        except UnicodeError:
            return None
        if not source.strip() or re.search(r'[\x00-\x1f\x7f\ue000-\uf8ff\ufffd]', source):
            return None
        return source.strip(), end + 2

    def route(self, cursor, source, encoding, limit):
        if encoding not in {'cp932', 'gbk'} or not isinstance(cursor, dict) or not limit:
            return None
        page, first, position = (cursor.get(key) for key in ('page', 'first', 'position'))
        if any(type(value) is not int for value in (page, first, position)) or page not in self.pages:
            return None
        header, digest, data = self.pages[page]
        if cursor.get('sha256') != digest or not header <= first < position <= len(data):
            return None
        if self.literal(data, first, encoding) != (source, position):
            return None
        location = {'resource': 'SCO', 'page': page, 'position': position - 1}
        successors = []
        for _ in range(limit):
            line = self.literal(data, position, encoding)
            if not line:
                break
            text, position = line
            successors.append({'source': text, 'display_text': text,
                               'location': {**location, 'position': position - 1}, 'screen_text': True})
        return location, successors


def system39_scenario(executable):
    """Use the verified stock VM ABI and a single installed scenario archive."""
    executable = Path(executable)
    try:
        with executable.open('rb') as stream:
            if hashlib.file_digest(stream, 'sha256').hexdigest() != '11f78dbeb198c4014e89ced95410fca79574e5d2238a3b78ffc1775df78c45c9':
                return None, None
        archives = [path for path in executable.parent.iterdir() if path.name.casefold().endswith('sa.ald') and path.is_file()]
        if len(archives) != 1 or archives[0].stat().st_size > 32 * 1024 * 1024:
            return None, None
        program = System39Scenario(archives[0].read_bytes())
    except OSError:
        return None, None
    if not program.pages:
        return None, None
    return program, {'module': executable.name, 'pages': program.identities(),
                     'fetch': {'rva': 0x5fee0, 'entry_bytes': '8b41388b513c8a04108b54240488028b413c4089413cb001c20400'},
                     'literal': {'rva': 0xb950, 'entry_bytes': '6aff68a830480064a100000000506489250000000083ec0c',
                                 'entry_mask': 'ff' * 3 + '00' * 4 + 'ff' * 17},
                     'wait': {'rva': 0xeda0, 'entry_bytes': '515356578bf98bb730bc00008a8e9400000084c90f94c3'}}


def _calls(data, rva):
    for match in re.finditer(b'\xe8', data):
        offset=match.start()
        if offset+5<=len(data):
            yield rva+offset, rva+offset+5+struct.unpack_from('<i',data,offset+1)[0]


def _one(values, label):
    values=list(values)
    if len(values)!=1:
        raise ValueError('A unique SACT '+label+' contract was not found')
    return values[0]


def _layout(pe):
    if pe.FILE_HEADER.Machine!=0x14c:
        raise ValueError('SACT text capture requires its verified ia32 ABI')
    pe.parse_data_directories(directories=[0,1])
    exports={x.name.decode('ascii'):x.address for x in pe.DIRECTORY_ENTRY_EXPORT.symbols if x.name}
    required=('MessageOutput','MessageNewLine','MessageClear','CreateTextSprite','CreateSprite',
              'Delete','SpriteDeleteCount','QuerySpriteShow','QuerySpritePos','QuerySpriteInfo',
              'Draw','DrawEffect','DrawEffectAlphaMap')
    if any(name not in exports for name in required):
        raise ValueError('The public SACT text-sprite API is incomplete')
    starts=sorted(set(exports.values()))
    def body(name):
        start=exports[name]
        end=next((x for x in starts if x>start),start+8192)
        return pe.get_data(start,min(end-start,8192))
    def field(pattern, data, label):
        return struct.unpack('<I',_one(re.findall(pattern,data,re.S),label))[0]
    show=field(rb'\x8a\x88(.{4})\x84\xc9',body('QuerySpriteShow'),'show flag')
    alpha=field(rb'\x8b\x88(.{4})\x33\xd2',body('QuerySpriteShow'),'opacity')
    positions=[struct.unpack('<I',x)[0] for x in re.findall(rb'\x8b\x88(.{4})',body('QuerySpritePos'),re.S)]
    if len(positions)!=2 or positions[1]!=positions[0]+4 or alpha!=show+4:
        raise ValueError('SACT sprite query fields disagree')
    kind=field(rb'\x8b\xa8(.{4})',body('QuerySpriteInfo'),'sprite type')
    clear=body('MessageClear')
    compare=re.search(rb'\x83\xbf'+re.escape(struct.pack('<I',kind))+rb'(.)',clear,re.S)
    if not compare:
        raise ValueError('SACT text type is not checked by MessageClear')
    text_type=struct.unpack('<b',compare[1])[0]
    clear_match=_one(re.finditer(rb'\x8b\xcf\xe8(.{4})\x8b\x07\x8b\xcf\xff\x50\x04',clear,re.S),'clear invocation')
    clear_call=exports['MessageClear']+clear_match.start()+2
    clear_target=clear_call+5+struct.unpack('<i',clear_match[1])[0]
    strlen={x.address for lib in pe.DIRECTORY_ENTRY_IMPORT for x in lib.imports if x.name==b'lstrlenA'}
    if len(strlen)!=1:
        raise ValueError('SACT byte-string measurement API is unavailable')
    strlen_call=b'\xff\x15'+struct.pack('<I',next(iter(strlen)))
    candidates=[]
    for target,count in Counter(target for _,target in _calls(body('MessageOutput'),exports['MessageOutput'])).items():
        if count>=2 and strlen_call in pe.get_data(target,64):
            candidates.append(target)
    renderer=_one(candidates,'processed text renderer')
    renderer_body=pe.get_data(renderer,2048)
    anchor=_one(re.finditer(rb'\x8b\x44\x24.\x8b\x8f(.{4})\x8b\x97(.{4})\x8b\x5c\x24.\x50\x51\x8b\x4c\x24.\x52\x53\xe8(.{4})',renderer_body,re.S),'text paint coordinates')
    cursor_y,cursor_x=struct.unpack('<I',anchor[1])[0],struct.unpack('<I',anchor[2])[0]
    if cursor_y!=cursor_x+4:
        raise ValueError('SACT text cursor fields disagree')
    anchor_call=renderer+anchor.end()-5
    # The factory reached by CreateTextSprite constructs and registers the
    # native object. Its stores must agree with all three independent queries.
    factory_calls=list(_calls(body('CreateTextSprite'),exports['CreateTextSprite']))
    factories=[target for _,target in factory_calls if b'\x68\x04\x01\x00\x00' in pe.get_data(target,64)]
    factory=_one(factories,'text factory')
    constructors=[]
    for _,target in _calls(pe.get_data(factory,256),factory):
        code=pe.get_data(target,512)
        marker=b'\xc7\x86'+struct.pack('<II',kind,text_type)
        index=code.find(marker)
        if index<0:
            continue
        before=code[max(0,index-64):index]
        ids=re.findall(rb'\x89\x8e(.{4})',before,re.S)
        priorities=re.findall(rb'\x89\x96(.{4})',before,re.S)
        if not ids or not priorities:
            continue
        identity,priority=struct.unpack('<I',ids[-1])[0],struct.unpack('<I',priorities[-1])[0]
        if (identity+4!=kind or priority!=kind+4 or
                b'\xc6\x86'+struct.pack('<I',show)+b'\x01' not in code or
                b'\xc7\x86'+struct.pack('<II',alpha,255) not in code or
                b'\x89\x86'+struct.pack('<I',positions[0]) not in code or
                b'\x89\x8e'+struct.pack('<I',positions[1]) not in code):
            continue
        constructors.append((identity,priority))
    identity,priority=_one(constructors,'text object layout')
    renderer_calls=[];clear_calls=[]
    for section in pe.sections:
        if not section.Characteristics&0x20000000:
            continue
        for site,target in _calls(section.get_data(),section.VirtualAddress):
            if target==renderer:renderer_calls.append(site)
            if target==clear_target:clear_calls.append(site)
    if not renderer_calls or not clear_calls:
        raise ValueError('SACT actual text/clear call sites are unavailable')
    draw_calls=list(_calls(body('Draw'),exports['Draw']))
    if len(draw_calls)!=3:
        raise ValueError('SACT Draw submission calls disagree')
    presenter=draw_calls[-1][1]
    draw_targets={target for name in ('Draw','DrawEffect','DrawEffectAlphaMap')
                  for _,target in _calls(body(name),exports[name])}
    presenter_end=min((target for target in draw_targets if target>presenter),default=presenter+512)
    presenter_code=pe.get_data(presenter,presenter_end-presenter)
    if not re.search(rb'\x8b\x2d.{4}',presenter_code[:32],re.S):
        raise ValueError('SACT Draw does not select the native graphics interface')
    copy=_one(re.finditer(re.escape(b'\xff\x52\x2c'),presenter_code),'native graphics submission')
    copy_call=presenter+copy.start()
    if presenter_code[copy.start()-2:copy.start()]!=b'\x8b\xcd':
        raise ValueError('SACT graphics target preparation differs')
    copy_prepare=copy_call-2
    presenter_calls=list(_calls(presenter_code,presenter))
    if len(presenter_calls)!=2:raise ValueError('SACT dirty composition calls disagree')
    composition=presenter_calls[1][1]
    update=draw_calls[1][1]
    update_code=pe.get_data(update,512)
    update_end=re.search(rb'\x5f\x5e\x5d\xb0\x01\x5b\x83\xc4.\xc3',update_code,re.S)
    if not update_end:raise ValueError('SACT update-loop function boundary is unavailable')
    update_code=update_code[:update_end.end()]
    update_copy=_one(re.finditer(re.escape(b'\xff\x52\x2c'),update_code),'update-loop graphics submission')
    update_call=update+update_copy.start()
    normal_graphics=_one(re.findall(rb'\x8b\x2d(.{4})',presenter_code[:32],re.S),'normal graphics receiver')
    update_graphics=_one(re.findall(rb'\x8b\x1d(.{4})',update_code,re.S),'update-loop graphics receiver')
    update_targets={target for _,target in _calls(update_code,update)}
    if (normal_graphics!=update_graphics or composition not in update_targets or
            presenter_calls[0][1] not in update_targets or
            update_code[update_copy.start()-2:update_copy.start()]!=b'\x8b\xcb'):
        raise ValueError('SACT update-loop composition/graphics target differs')
    loop=pe.get_data(update_call+3,5)
    if loop[0]!=0xe9 or not update<=update_call+8+struct.unpack_from('<i',loop,1)[0]<update_call:
        raise ValueError('SACT graphics submission does not return to the update loop')
    composition_body=pe.get_data(composition,1024)
    paint=_one([target for _,target in _calls(composition_body,composition)
        if b'\x83\xbe'+struct.pack('<I',kind)+b'\xff' in pe.get_data(target,96)],'sprite composition consumer')
    paint_body=pe.get_data(paint,1024)
    operations=[];completions=set()
    for site,target in _calls(paint_body,paint):
        after=pe.get_data(site+5,3)
        if after[:2]==b'\x83\xc4' and after[2] in (32,36,44,48):
            operations.append(dict(call=site,target=target))
            following=site+8;branch=pe.get_data(following,5)
            if branch[0]==0xe9:following+=5+struct.unpack_from('<i',branch,1)[0]
            elif branch[0]==0xeb:following+=2+struct.unpack_from('<b',branch,1)[0]
            completions.add(following)
    if len(operations)!=6:raise ValueError('SACT clipped sprite copy branches disagree')
    operation_complete=_one(completions,'common completed sprite copy')
    if pe.get_data(operation_complete,4)!=b'\x8b\x13\x8b\xcb':
        raise ValueError('SACT sprite copy completion does not release its source interface')
    paint_return=paint_body.find(b'\xc2\x14\x00')
    if paint_return<0:raise ValueError('SACT sprite consumer return is unavailable')
    composition_calls=[]
    for section in pe.sections:
        if section.Characteristics&0x20000000:
            composition_calls.extend(site for site,target in _calls(section.get_data(),section.VirtualAddress) if target==composition)
    if not composition_calls:raise ValueError('SACT dirty composition callers unavailable')
    metric=_one(re.finditer(rb'\xff\x50\x24\x89\x44\x24.\x0f\xaf\xc5',renderer_body,re.S),'actual font height result')
    font_height=renderer+metric.start()+3
    entries={name:{'rva':exports[name],**entry_contract(pe,exports[name])} for name in required}
    return dict(module='SACT.dll',renderer=dict(rva=renderer,**entry_contract(pe,renderer)),
        renderer_calls=renderer_calls,anchor_call=anchor_call,
        clear=dict(rva=clear_target,**entry_contract(pe,clear_target)),clear_calls=clear_calls,
        copy_call=copy_call,copy_prepare=copy_prepare,font_height=font_height,composition=dict(rva=composition,**entry_contract(pe,composition)),
        update_presenter=dict(rva=update,size=len(update_code),copy_call=update_call,copy_prepare=update_call-2,**entry_contract(pe,update)),
        composition_calls=composition_calls,operations=operations,
        operation_complete=dict(rva=operation_complete,**entry_contract(pe,operation_complete)),
        sprite_paint=dict(rva=paint,size=paint_return+3,**entry_contract(pe,paint)),exports=entries,layout=dict(identity=identity,priority=priority,kind=kind,
            text_type=text_type,show=show,alpha=alpha,x=positions[0],y=positions[1],
            cursor_x=cursor_x,cursor_y=cursor_y))


def _presentation(source, sact):
    import pefile

    table = {entry.name: entry.address for entry in sact.DIRECTORY_ENTRY_EXPORT.symbols if entry.name}
    show = table.get(b'SetShow')
    menu = {name: table.get(name.encode('ascii')) for name in ('MenuAdd', 'MenuOpen', 'MenuClear')}
    if not show or not all(menu.values()):
        return None
    code = sact.get_data(show, 128)
    if code[5:12] != b'\x8b\x44\x24\x0c\x83\xf8\x02' or b'\x8b\x4c\x24\x08\x8b\x54\x24\x04' not in code:
        return None
    factory = pefile.PE(str(source), fast_load=True)
    try:
        if factory.FILE_HEADER.Machine != 0x14c:
            return None
        head = bytes.fromhex('895e30895e34895e38895e3cc706')
        hits = []
        for section in factory.sections:
            if not section.Characteristics & 0x20000000:
                continue
            hits.extend((section.VirtualAddress + match.start(), struct.unpack('<I', match[1])[0])
                        for match in re.finditer(re.escape(head) + rb'(.{4})\x88\x5e\x1c\x88\x5e\x1d', section.get_data(), re.S))
        if len(hits) != 1:
            return None
        rva, table_va = hits[0]
        vtable = table_va - factory.OPTIONAL_HEADER.ImageBase
        section = factory.get_section_by_rva(vtable)
        if not section or not section.Characteristics & 0x40000000 or section.Characteristics & 0x80000000:
            return None
        return {'factory': {'module': source.name, 'vtable':vtable, 'rva':rva, **entry_contract(factory,rva)},
                'set_show': {'rva':show, **entry_contract(sact,show)},
                'menu': {name: {'rva':value, **entry_contract(sact,value)} for name,value in menu.items()}}
    finally:
        factory.close()


def system39_contract(executable):
    import pefile
    module=Path(executable).parent/'DLL/SACT.dll'
    if not module.is_file():
        raise ValueError('SACT.dll is required for System3.9 text-sprite capture')
    pe=pefile.PE(str(module),fast_load=True)
    try:
        contract = _layout(pe)
        factory = module.with_name('SurfaceFactory.dll')
        if factory.is_file():
            try:
                presentation = _presentation(factory, pe)
            except (OSError, ValueError, pefile.PEFormatError):
                presentation = None
            if presentation:
                contract['presentation'] = presentation
        return contract
    finally:
        pe.close()
