# -*- coding: utf-8 -*-
"""Read-only Ren'Py typography. Compatible with the game's Python runtime."""
import hashlib
import re

try:
    string_types = (basestring,)
except NameError:
    string_types = (str,)

_resources = {}


def _language(renpy):
    return getattr(getattr(getattr(renpy,'game',None),'preferences',None),'language',None)


def _points(text):
    # Windows Ren'Py 7 may use a narrow Python 2 Unicode build. Wire offsets
    # still count a supplementary-plane character once, just as the host does.
    offset = 0
    while offset < len(text):
        point, size = ord(text[offset]), 1
        if 0xd800 <= point <= 0xdbff and offset+1 < len(text):
            low = ord(text[offset+1])
            if 0xdc00 <= low <= 0xdfff:
                point = 0x10000 + ((point-0xd800)<<10) + low-0xdc00
                size = 2
        yield offset,offset+size,point
        offset += size


def _length(text):
    return sum(1 for _ in _points(text))


def reference(renpy, value, bold=False, italic=False):
    if not isinstance(value,string_types) or not value:
        return None
    aliases = getattr(renpy.config,'font_name_map',{})
    value = aliases.get(value,value)
    if not isinstance(value,string_types):
        return None
    replacement = getattr(renpy.config,'font_replacement_map',{}).get((value,bold,italic),(value,bold,italic))
    value,bold,italic = replacement
    if not isinstance(value,string_types):
        return None
    face = 0
    # Ren'Py collection syntax: "0@font.ttc".
    if re.match(r'^\d+@',value):
        part,value = value.split('@',1)
        face = int(part)
    locale = _language(renpy)
    identity = hashlib.sha256((value+'\0'+str(face)+'\0'+str(locale or '')).encode('utf-8')).hexdigest()
    _resources[identity] = (value,face,locale)
    return {'id':identity,'name':value.rsplit('/',1)[-1],'face':face,'weight':700 if bold else 400}


def base_font(renpy, statement=None, widget=None, speaker=False):
    style = getattr(widget,'style',None)
    properties = {}
    if style is None and statement is not None:
        character = getattr(renpy.store,'__dict__',{}).get(getattr(statement,'who',None) or 'narrator')
        properties = getattr(character,'__dict__',{}).get('who_args' if speaker else 'what_args',{}) or {}
        style_name = properties.get('style','say_label' if speaker else 'say_dialogue')
        if isinstance(style_name,string_types):
            style = getattr(getattr(renpy.store,'style',None),style_name,None)
    value = properties.get('font',getattr(style,'font',None))
    bold = bool(properties.get('bold',getattr(style,'bold',False)))
    italic = bool(properties.get('italic',getattr(style,'italic',False)))
    if value is None:
        value = getattr(getattr(getattr(renpy.store,'style',None),'default',None),'font',None)
    return value,bold,italic


def resolve(renpy, value):
    return getattr(renpy.config,'font_name_map',{}).get(value,value) if isinstance(value,string_types) else value


def widget_reference(renpy, widget, source):
    """Resolve the font of a whole control, including a single-font group run."""
    value,bold,italic = base_font(renpy,widget=widget)
    value = resolve(renpy,value)
    mapping = getattr(value,'map',None)
    if isinstance(mapping,dict):
        default = mapping.get(None)
        faces = {mapping.get(point,default) for start,end,point in _points(source)
                 if not source[start:end].isspace()}
        font = next(iter(faces)) if len(faces) == 1 else default
        ref = reference(renpy,font,bold,italic)
        if ref and any(getattr(value,'char_map',{}).get(point) not in (None,point)
                       for _,_,point in _points(source)):
            ref['symbol_map'] = True
        return ref
    return reference(renpy,value,bold,italic)


def parse(renpy, raw, source, base=None, bold=False, italic=False, prefix='', suffix=''):
    """Flatten the already-resolved font state, with code-point offsets."""
    base = resolve(renpy,base)
    group = getattr(base,'map',None)
    default = group.get(None) if isinstance(group,dict) else base
    primary = reference(renpy,default,bold,italic)
    stack, chunks, runs, length, previous = [('',base,bold,italic)], [], [], 0, 0
    groups = []

    def append(value):
        if not value:
            return
        _,font,weight,slant = stack[-1]
        font = resolve(renpy,font)
        mapping = getattr(font,'map',None)
        if isinstance(mapping,dict):
            groups.append(font)
        for offset,stop,point in _points(value):
            selected = mapping.get(point,mapping.get(None)) if isinstance(mapping,dict) else font
            ref = reference(renpy,selected,weight,slant)
            if ref and getattr(font,'char_map',{}).get(point) not in (None,point):
                ref['symbol_map'] = True
            start = sum(len(part) for part in chunks)+offset
            if runs and runs[-1]['font']==ref and runs[-1]['end']==start:
                runs[-1]['end'] += stop-offset
            else:
                runs.append({'start':start,'end':start+stop-offset,'font':ref})
        chunks.append(value)

    for match in re.finditer(r'\{\{|\{([^{}]*)\}',raw):
        append(raw[previous:match.start()])
        tag = match.group(1)
        if match.group(0)=='{{':
            append('{')
        elif tag.startswith('/'):
            for index in range(len(stack)-1,0,-1):
                if stack[index][0]==tag[1:]:
                    del stack[index:]
                    break
        elif tag.startswith('font=') or tag in ('b','i') or tag.startswith('='):
            _,font,weight,slant = stack[-1]
            key = tag.split('=',1)[0]
            if key=='font':
                font = tag[5:]
            elif tag=='b':
                weight = True
            elif tag=='i':
                slant = True
            else:
                style = getattr(getattr(renpy.store,'style',None),tag[1:],None)
                font = getattr(style,'font',font)
                weight = getattr(style,'bold',weight)
                slant = getattr(style,'italic',slant)
            stack.append((key,font,weight,slant))
        previous = match.end()
    append(raw[previous:])
    plain = ''.join(chunks)
    left = len(plain)-len(plain.lstrip())
    result = {'font':primary,'spans':[]}
    expected = prefix + source + suffix
    if plain.strip() == expected.strip():
        # Character affixes are outside the translation identity. Locate the
        # exact body, rather than guessing offsets from relative lengths.
        left += len(prefix) - (len(expected) - len(expected.lstrip()))
    elif plain.strip()!=source:
        return result
    combined = []
    for span in runs:
        start,end = max(0,span['start']-left),min(len(source),span['end']-left)
        if start<end:
            combined.append({'start':start,'end':end,'font':span['font']})
    if len(combined)==1:
        result['font'] = combined[0]['font']
    else:
        result['spans'] = [span for span in combined if span['font'] and span['font']!=primary]
    if groups:
        result['font_group'] = list(dict((font['id'],font) for group in groups for font in
            (reference(renpy,path,bold,italic) for path in set(group.map.values())) if font).values())
    positions = dict((start,index) for index,(start,end,point) in enumerate(_points(source)))
    positions[len(source)] = _length(source)
    result['spans'] = [dict(span,start=positions[span['start']],end=positions[span['end']])
                       for span in result['spans'] if span['start'] in positions and span['end'] in positions]
    return result


def combine(lines, typographies, separator='\n'):
    """Join actual screen widgets without losing their independent fonts."""
    base = next((typographies.get(line,{}).get('font') for line in lines if typographies.get(line,{}).get('font')),None)
    result,offset = {'font':base,'spans':[]},0
    for line in lines:
        typography = typographies.get(line,{})
        spans = typography.get('spans') or [{'start':0,'end':_length(line),'font':typography.get('font')}]
        if typography.get('font') and typography.get('font')!=base:
            boundaries = sorted(set([0,_length(line)]+[p for span in spans for p in (span['start'],span['end'])]))
            spans = [{'start':start,'end':end,'font':next((span['font'] for span in spans
                if span['start']<=start and span['end']>=end),typography['font'])}
                for start,end in zip(boundaries,boundaries[1:])]
        result['spans'].extend({'start':offset+span['start'],'end':offset+span['end'],'font':span['font']}
            for span in spans if span.get('font') and span['font']!=base)
        offset += _length(line)+_length(separator)
    return result


def capture(renpy, raw, source, statement=None, widget=None, prefix='', suffix=''):
    value,bold,italic = base_font(renpy,statement,widget)
    if widget is not None:
        tokens = getattr(widget,'tokens',None)
        if tokens:
            # These tokens have already passed through game custom tags.
            parts = []
            support = getattr(getattr(renpy,'text',None),'textsupport',None)
            text_kind = getattr(renpy,'TEXT_TEXT',getattr(support,'TEXT',-1))
            tag_kind = getattr(renpy,'TEXT_TAG',getattr(support,'TAG',-2))
            paragraph_kind = getattr(support,'PARAGRAPH',None)
            for kind,text in tokens:
                if kind==text_kind:
                    parts.append(text)
                elif kind==tag_kind:
                    parts.append('{'+text+'}')
                elif kind==paragraph_kind:
                    parts.append('\n')
            if parts:
                raw = ''.join(parts)
    result = parse(renpy,raw,source,value,bold,italic,prefix,suffix)
    if statement is not None and getattr(statement,'who',None):
        value,bold,italic = base_font(renpy,statement,speaker=True)
        result['speaker_font'] = reference(renpy,value,bold,italic)
    return result


def runtime(renpy, segment, statement=None):
    if not getattr(renpy,'_renpylens_fonts_enabled',False):
        return segment
    screens = ['say','multiple_say','nvl']
    context = getattr(renpy,'_renpylens_display_context',None)
    if context is None:
        context = getattr(getattr(renpy,'exports',None),'_renpylens_display_context',None)
    if context and context[2]:
        screens.insert(0,context[2])
    get_widget = getattr(renpy,'get_widget',None) or getattr(getattr(renpy,'exports',None),'get_widget',None)
    if get_widget is None:
        return segment
    for screen in screens:
        try:
            widget = get_widget(screen,'what')
        except (AttributeError,KeyError):
            continue
        if widget is None:
            continue
        text = getattr(widget,'text',None)
        raw = ''.join(v for v in text if isinstance(v,string_types)) if isinstance(text,(list,tuple)) else text
        segment['typography'] = capture(renpy,raw or segment['source'],segment['source'],statement,widget,
            segment.get('display_prefix',''),segment.get('display_suffix',''))
        who = get_widget(screen,'who')
        if who is not None:
            value,bold,italic = base_font(renpy,statement,who,True)
            segment['typography']['speaker_font'] = reference(renpy,value,bold,italic)
        break
    return segment


def resources(renpy, identities):
    for identity in identities:
        if identity not in _resources:
            continue
        path,face,locale = _resources[identity]
        if locale != _language(renpy):
            yield identity,face,b''
            continue
        # Match the engine's font lookup (game root, then its fonts directory),
        # including archive and translation overrides.
        loader = renpy.loader.load
        try:
            with loader(path,directory='fonts') as stream:
                data = stream.read()
        except (IOError,OSError):
            yield identity,face,b''
            continue
        yield identity,face,data
