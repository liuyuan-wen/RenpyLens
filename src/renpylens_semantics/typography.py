# -*- coding: utf-8 -*-
"""Read-only Ren'Py typography. Compatible with the game's Python runtime."""
import hashlib
import math
import re
from types import CodeType
import unicodedata
from io import BytesIO
from weakref import WeakKeyDictionary

from .font_coverage import codepoints, shaping_fragments, read_symbol_font
from .text_markup import SCOPED, TAG, visual_name

try:
    string_types = (basestring,)
except NameError:
    string_types = (str,)

_resources = {}


def _language(renpy):
    return getattr(getattr(getattr(renpy,'game',None),'preferences',None),'language',None)


_points = codepoints


def _length(text):
    return sum(1 for _ in _points(text))


def layout_policy(values=None):
    """Normalize game layout preferences. Sizes and additive line spacing are pixels."""
    values = values if isinstance(values,dict) else {}
    def number(key, default, low, high):
        value = values.get(key)
        if type(value) not in (int,float) or type(value) is float and (math.isnan(value) or math.isinf(value)):
            return default
        return min(high,max(low,value))
    return dict(min_size_ratio=number('min_size_ratio',0.75,0.25,1),
                min_size_px=int(math.ceil(number('min_size_px',12,8,96))),
                font_scale=number('font_scale',1.0,0.5,3),
                line_spacing=number('line_spacing',0,-12,48))


def _text_face(layout):
    # Ignore spaces, images and short inline ornaments.
    runs = ((segment, value) for paragraph in getattr(layout, 'paragraphs', ())
            for segment, value in paragraph if hasattr(segment, 'font')
            and isinstance(value, string_types) and value.strip())
    return max(runs, key=lambda run: len(run[1].strip()))


def _ink_height(segment, layout, sample):
    glyphs = segment.glyphs(sample, layout)
    if not glyphs or segment.size <= 0:
        return 0
    # Ren'Py bounds unions the input rectangle with the glyph ink and
    # returns extrema, not a width/height. Do not include the baseline.
    _, top, _, bottom = segment.bounds(glyphs, (32767, 32767, -32767, -32767), layout)
    return max(0, bottom - top) / float(segment.size)


def visual_font_size(size, original, replacement):
    """Calibrate the em before scaling or applying the readable size floor."""
    return visual_font_metrics(size, original, replacement)[0]


def visual_font_metrics(size, original, replacement, heading_viewport=None, nameplate=False):
    """Return calibrated size and optical descent within the original line box."""
    try:
        source, label = _text_face(original)
        target, value = _text_face(replacement)
        if source.font == target.font or not re.search(u'[a-z]', label):
            return size, 0
        sample = u''.join(c for c in value if _east_asian(ord(c)) and c.isalpha())[:6]
        if not sample and not re.search(u'[a-z]', value):
            return size, 0
        x = _ink_height(source, original, u'x')
        cap = _ink_height(source, original, u'H')
        if not 0 < x < cap:
            return size, 0
        # A normal Latin x-height is roughly 60% of a full CJK glyph.
        # Keep ordinary body faces at the authored size despite hinting.
        height = _ink_height(target, replacement, sample or u'x')
        reference = height * .60 if sample else height
        if not reference:
            return size, 0
        # At small sizes hinting can put a CJK run over one em tall.
        # An ordinary Latin body face must not then acquire a second,
        # lower readability floor just because the fallback is tall.
        if sample and x >= .50 and x >= .65 * cap:
            return size, 0
        ratio = x / reference
        offset = 0
        if sample and x < .55 * cap:
            # Match the visible mixed-case silhouette. A fixed em cap
            # gives different results at different renderer pixel ratios.
            ink = _ink_height(source, original, label.strip()[:64]) or cap
            silhouette = .65 * ink + .25 * cap + .10 * x
            # Dense CJK nameplates sit directly above the body. Reserve
            # the stronger display weight for headings.
            ratio = min(1., (.68 if nameplate else .85) * silhouette / height)
            # Estimate the ink center relative to a cap-centered line.
            # Weight letters by height so a large capital has more influence
            # than a single short lowercase glyph.
            body = x * sum(c.islower() for c in label)
            capitals = cap * sum(c.isupper() for c in label)
            # The usual x-height (about three quarters of cap height)
            # is already accounted for by centering the two line boxes.
            deficit = max(0, .75 - x / cap)
            offset = .5 * size * deficit * (body / (body + capitals)) ** 2
            if heading_viewport and heading_viewport > 0:
                # Large display titles often sit on decorative backgrounds
                # with no clip rect. Above one fifteenth of the viewport,
                # grow the ink area linearly instead of quadratically.
                ratio = min(ratio, math.sqrt(heading_viewport / (15. * size)))
        if ratio >= .9 and not offset:
            return size, 0
        return max(1, int(round(size * ratio))), int(round(offset))
    except (AttributeError, TypeError, ValueError, NotImplementedError):
        # Image fonts and custom segments may not expose outline metrics.
        return size, 0


def centered_orphan(layout, text, align):
    """Only an automatic break with a very short, visible CJK tail."""
    if (align != .5 or len(layout.lines) < 2 or '\n' in text
            or len(getattr(layout, 'paragraphs', ())) != 1):
        return False
    def count(line):
        return sum(1 for glyph in getattr(line, 'glyphs', ()) if glyph.width > 0)
    tail = count(layout.lines[-1])
    if not 1 <= tail <= 3 or count(layout.lines[-2]) < 4 * tail:
        return False
    end = text.rstrip()[-tail:]
    letters = [c for c in end if not unicodedata.category(c).startswith('P')]
    return 1 <= len(letters) <= 2 and all(_east_asian(ord(c)) and c.isalpha() for c in letters)


def ink_rows(layout, rendered_height):
    """Positioned, outlined ink for simple labels with one run per line."""
    try:
        if (not layout.outlines or layout.displayable_blits or
                len(layout.lines) != len(layout.paragraphs)):
            return []
        scale = float(rendered_height) / layout.size[1]
        start = layout.yoffset + min(dy - radius for radius, _, _, dy in layout.outlines)
        end = layout.yoffset + max(dy + radius for radius, _, _, dy in layout.outlines)
        rows = []
        for index, paragraph in enumerate(layout.paragraphs):
            if len(paragraph) != 1:
                return []
            segment, value = paragraph[0]
            if not isinstance(value, string_types) or segment.underline or segment.strikethrough:
                return []
            glyphs = layout.paragraph_glyphs[index]
            # 6.99 shares FT_Face across sizes. bounds() can populate the
            # glyph cache without setup(); glyphs() selects the size even
            # for an empty run. _ink_height already shapes its own sample.
            if hasattr(segment, 'glyphs'):
                segment.glyphs(u'', layout)
            # Legacy FreeType builds preserve negative right/bottom sentinels
            # instead of growing them. Start at the native layout origin.
            _, top, _, bottom = segment.bounds(glyphs, (32767, 32767, 0, 0), layout)
            if top >= bottom:
                return []
            rows.append(((top + start) * scale, (bottom + end) * scale))
        return rows
    except (AttributeError, IndexError, TypeError, ValueError, NotImplementedError, ZeroDivisionError):
        return []


def single_line_ink_fits(layout, rendered_height, limit):
    rows = ink_rows(layout, rendered_height)
    return len(rows) == 1 and 0 <= rows[0][0] and rows[0][1] <= limit


def heading_spacing(rows, height):
    """Reclaim only excess leading, leaving separation between all ink rows."""
    if len(rows) < 2:
        return None
    separation = max(2, int(round(.08 * height / len(rows))))
    spare = min(b[0] - a[1] for a, b in zip(rows, rows[1:])) - separation
    if spare < 0 or rows[-1][1] - rows[0][0] - int(spare) * (len(rows)-1) > height:
        return None
    return -int(spare)


def size_floor(original_px, policy, largest_px=None):
    # An absolute readability floor may limit shrinking, never force growth.
    ceiling = max(original_px, int(round(original_px * policy['font_scale'])))
    ratio = int(math.ceil((largest_px or original_px) * policy['min_size_ratio']))
    return min(ceiling, max(policy['min_size_px'], ratio))


def fit_layout(original_px, fits, policy=None):
    """fits(size_px, extra_line_spacing_px) measures the actual slot or all peer slots."""
    policy = layout_policy(policy)
    floor = size_floor(original_px, policy)
    ceiling = max(floor,int(round(original_px*policy['font_scale'])))
    low, high, best = floor, ceiling, None
    while low <= high:
        size = (low+high)//2
        if fits(size,policy['line_spacing']):
            best, low = size,size+1
        else:
            high = size-1
    return dict(font_size=best or floor,min_size_px=floor,line_spacing=policy['line_spacing'],
                min_size_reached=best is None or best==floor,overflow=best is None)


_OPEN = u'（〔［｛〈《「『【〖〘〚“‘([{'
_CLOSE = u'）〕］｝〉》」』】〗〙〛”’、。，．！？：；…％）!?.,:;%)]}'


def _east_asian(point):
    return (0x2e80<=point<=0x9fff or 0xac00<=point<=0xd7af or 0xf900<=point<=0xfaff or
            0xff00<=point<=0xffef or 0x20000<=point<=0x323af or 0x1100<=point<=0x11ff)


def line_break_offsets(text):
    """Legal soft breaks in one paragraph, as Unicode scalar offsets including its end."""
    offsets, pos, previous = [], 0, ''
    for start,end in shaping_fragments(text):
        cluster = text[start:end]
        if previous and previous[-1] not in _OPEN and cluster[0] not in _CLOSE and not cluster.isspace():
            before = next(codepoints(previous))[2]
            after = next(codepoints(cluster))[2]
            if (previous.isspace() and previous[-1]!=u'\xa0' or previous[-1] in u'-‐/' or
                    _east_asian(before) or _east_asian(after) or previous[-1] in _CLOSE and cluster[0] in _OPEN):
                if previous[-1]!=u'\xa0' and cluster[0]!=u'\xa0':
                    offsets.append(pos)
        previous = cluster
        pos += _length(cluster)
    if pos:
        offsets.append(pos)
    return offsets


def text_layout_plan(text, policy=None):
    """Serializable break opportunities for guests using their own font measurement."""
    soft,hard,offset = [],[],0
    for index,paragraph in enumerate(text.split('\n')):
        if index:
            offset += 1
            hard.append(offset)
        breaks = line_break_offsets(paragraph)
        soft.extend(offset+p for p in breaks[:-1])
        offset += breaks[-1] if breaks else 0
    return dict(policy=layout_policy(policy),soft_breaks=soft,hard_breaks=hard,offset_unit='unicode-scalar')


def wrap_lines(text, width, measure):
    """Wrap with renderer advances. An indivisible oversized token keeps its full text."""
    lines, overflow = [], False
    for paragraph in text.split('\n'):
        offsets = [0]+[end for _,end,_ in codepoints(paragraph)]
        line, start = '', 0
        for point in line_break_offsets(paragraph):
            end = offsets[point]
            token = paragraph[start:end]
            if line and measure((line+token).rstrip(' '))>width:
                lines.append(line)
                line = ''
            line += token
            overflow = overflow or measure(line.rstrip(' '))>width
            start = end
        lines.append(line)
    return dict(lines=lines,overflow=overflow)


def _font_face(renpy, value, bold, italic):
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
    return value, face, bold, italic


def reference(renpy, value, bold=False, italic=False):
    font = _font_face(renpy, value, bold, italic)
    if font is None:
        return None
    value, face, bold, italic = font
    locale = _language(renpy)
    key = value+'\0'+str(face)+'\0'+str(locale or '')
    if bold or italic:
        key += '\0%d%d' % (bold,italic)
    identity = hashlib.sha256(key.encode('utf-8')).hexdigest()
    _resources[identity] = (value,face,locale)
    result = {'id':identity,'name':value.rsplit('/',1)[-1],'face':face,'weight':700 if bold else 400,
              'style':'italic' if italic else 'normal'}
    if symbol_font(renpy,value,face):
        result['symbol_map'] = True
    return result


def symbol_font(renpy, path, face=0):
    if not getattr(renpy,'loader',None):
        return False
    cache = getattr(renpy,'_renpylens_symbol_fonts',None)
    if cache is None:
        cache = renpy._renpylens_symbol_fonts = {}
    key = path,face,_language(renpy)
    if key not in cache:
        try:
            with open_font(renpy,path) as stream:
                try:
                    cache[key] = read_symbol_font(stream,face)
                except (IOError,AttributeError):
                    with open_font(renpy,path) as sequential:
                        cache[key] = read_symbol_font(BytesIO(sequential.read()),face)
        except (IOError,OSError,ValueError,AttributeError,KeyError,IndexError):
            cache[key] = False
    return cache[key]


def is_symbol_text(renpy, widget, source):
    """A whole pictogram control has no linguistic text to translate."""
    if not getattr(renpy,'store',None):
        return False
    value,bold,italic = base_font(renpy, widget=widget)
    font = _font_face(renpy, value, bold, italic)
    support = getattr(getattr(renpy,'text',None),'textsupport',None)
    tag_kind = getattr(renpy,'TEXT_TAG',getattr(support,'TAG',-2))
    source_tokens = getattr(renpy,'_renpylens_source_tokens',None)
    tokens = source_tokens(widget) if source_tokens is not None else None
    tokens = tuple(getattr(widget,'tokens',None) or ()) if tokens is None else tuple(tokens)
    has_font_tags = any(kind == tag_kind and (tag in ('b','i','plain') or tag.startswith(('font=','=')))
                        for kind,tag in tokens)
    if not has_font_tags and not isinstance(getattr(resolve(renpy, value), 'map', None), dict):
        return bool(font and symbol_font(renpy, font[0], font[1]))
    cache = getattr(renpy, '_renpylens_symbol_text', None)
    if cache is None:
        cache = renpy._renpylens_symbol_text = WeakKeyDictionary()
    signature = (source, tokens, value, font, _language(renpy))
    try:
        previous = cache.get(widget)
    except TypeError:
        cache = None
    else:
        if previous is not None and previous[0] == signature:
            return previous[1]
    info = capture(renpy,source,source,widget=widget)
    is_symbol = bool((info.get('font') or {}).get('symbol_map') and all(
        (span.get('font') or {}).get('symbol_map') for span in info.get('spans',())))
    if cache is not None:
        cache[widget] = signature, is_symbol
    return is_symbol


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


def source_font_fragments(renpy, raw, source, base=None, bold=False, italic=False, size=None):
    """Guest-local runs. Offsets count scalars; char_map keys survive a JSON round trip."""
    return parse(renpy,raw,source,base,bold,italic,details=True,size=size).get('fragments',[])


_INLINE_COVERAGE_UNSET = object()


def preserve_source_font(fragment, covered, replace_style=False, inline_covered=_INLINE_COVERAGE_UNSET):
    """Use the entire inline span's coverage when preserving its font."""
    if fragment.get('icon'):
        return True
    if fragment.get('inline_font'):
        return (covered if inline_covered is _INLINE_COVERAGE_UNSET else inline_covered) is True
    return bool(covered and not replace_style)


def parse(renpy, raw, source, base=None, bold=False, italic=False, prefix='', suffix='',details=False,size=None):
    """Flatten the already-resolved font state, with code-point offsets."""
    base = resolve(renpy,base)
    group = getattr(base,'map',None)
    default = group.get(None) if isinstance(group,dict) else base
    primary = reference(renpy,default,bold,italic)
    stack, chunks, runs, previous = [('',base,bold,italic,size)], [], [], 0
    groups, refs, icons = [], {}, []
    image_fonts = getattr(getattr(getattr(renpy,'text',None),'font',None),'image_fonts',{})

    def append(value):
        if not value:
            return
        _,font,weight,slant,run_size = stack[-1]
        font = resolve(renpy,font)
        mapping = getattr(font,'map',None)
        if isinstance(mapping,dict) and font not in groups:
            groups.append(font)
        origin = sum(len(part) for part in chunks)
        for offset,stop,point in _points(value):
            selected = mapping.get(point,mapping.get(None)) if isinstance(mapping,dict) else font
            key = (selected if isinstance(selected,string_types) else None,weight,slant)
            if key not in refs:
                refs[key] = reference(renpy,selected,weight,slant)
            ref = refs[key]
            target = getattr(font,'char_map',{}).get(point,point)
            if ref and target!=point:
                ref = dict(ref,symbol_map=True)
            facts = dict(font=ref)
            if details:
                replacement = getattr(renpy.config,'font_replacement_map',{}).get(key,key)
                image_key = (replacement[0],run_size,replacement[1],replacement[2])
                image = image_fonts.get(image_key)
                if not isinstance(selected,string_types):
                    image = selected if hasattr(selected,'width') else image
                glyph = _mapped_char(target)
                facts.update(style_stack=[row[0] for row in stack[1:]],font_group=isinstance(mapping,dict),
                             inline_font=any(row[0].startswith(('font=','=')) for row in stack[1:]),
                             char_map={str(point):target} if target!=point else {},image_font=image is not None,
                             icon=bool(ref and ref.get('symbol_map')) or target!=point or
                                  image is not None and glyph in getattr(image,'width',{}))
            start = origin+offset
            if runs and runs[-1]['facts']==facts and runs[-1]['end']==start and not (icons and icons[-1][0]==start):
                runs[-1]['end'] += stop-offset
            else:
                runs.append({'start':start,'end':start+stop-offset,'facts':facts})
        chunks.append(value)

    for match in TAG.finditer(raw):
        append(raw[previous:match.start()])
        tag = match.group(1)
        if match.group(0)=='{{':
            append('{')
        elif details and tag.startswith('image='):
            icons.append((sum(len(part) for part in chunks),dict(icon=True,image=tag[6:],
                          font=None,style_stack=[row[0] for row in stack[1:]])))
        elif tag.startswith('/'):
            for index in range(len(stack)-1,0,-1):
                if visual_name(stack[index][0])==tag[1:]:
                    del stack[index:]
                    break
        elif visual_name(tag) in SCOPED or tag.startswith('='):
            _,font,weight,slant,run_size = stack[-1]
            key = tag.split('=',1)[0]
            if key=='font':
                font = tag[5:]
            elif tag=='b':
                weight = True
            elif tag=='i':
                slant = True
            elif key=='size':
                arg = tag.partition('=')[2]
                try:
                    if arg.startswith(('+','-')):
                        run_size = run_size+int(arg) if run_size is not None else None
                    elif arg.startswith('*'):
                        run_size = int(float(arg[1:])*run_size) if run_size is not None else None
                    else:
                        run_size = int(arg)
                except (ValueError,OverflowError):
                    run_size = None
            elif tag.startswith('='):
                style = getattr(getattr(renpy.store,'style',None),tag[1:],None)
                font = getattr(style,'font',font)
                weight = getattr(style,'bold',weight)
                slant = getattr(style,'italic',slant)
                run_size = getattr(style,'size',run_size)
            stack.append((tag,font,weight,slant,run_size))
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
    if details and not (prefix or suffix) and plain == source:
        left = 0
    combined = []
    for span in runs:
        start,end = max(0,span['start']-left),min(len(source),span['end']-left)
        if start<end:
            combined.append(dict(span['facts'],start=start,end=end))
    if len(combined)==1:
        result['font'] = combined[0]['font']
    else:
        result['spans'] = [span for span in combined if span['font'] and span['font']!=primary]
    if groups:
        result['font_group'] = list(dict((font['id'],font) for group in groups for font in
            (reference(renpy,path,bold,italic) for path in set(p for p in group.map.values()
                                                               if isinstance(p,string_types))) if font).values())
    positions = dict((start,index) for index,(start,end,point) in enumerate(_points(source)))
    positions[len(source)] = _length(source)
    if details:
        result['fragments'] = [dict(span,start=positions[span['start']],end=positions[span['end']])
                               for span in combined]
        for offset,icon in icons:
            if offset-left in positions:
                index = positions[offset-left]
                result['fragments'].append(dict(icon,start=index,end=index))
        result['fragments'].sort(key=lambda run:(run['start'],run['end']))
    result['spans'] = [dict(span,start=positions[span['start']],end=positions[span['end']])
                       for span in result['spans'] if span['start'] in positions and span['end'] in positions]
    return result


def _mapped_char(point):
    try:
        return unichr(point)
    except NameError:
        return chr(point)
    except ValueError:  # narrow Python 2
        point -= 0x10000
        return unichr(0xd800+(point>>10))+unichr(0xdc00+(point&1023))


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
        source_tokens = getattr(renpy,'_renpylens_source_tokens',None)
        tokens = source_tokens(widget) if source_tokens is not None else None
        if tokens is None:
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
                    parts.append(text.replace('{','{{'))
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
        ranges = [span for span in segment.get('typography', {}).get('spans', ()) if 'source_range' in span]
        typography = capture(renpy,raw or segment['source'],segment['source'],statement,widget,
            segment.get('display_prefix',''),segment.get('display_suffix',''))
        if ranges:
            from .text_markup import aligned_typography
            typography = aligned_typography(typography, ranges)
        segment['typography'] = typography
        who = get_widget(screen,'who')
        if who is not None:
            value,bold,italic = base_font(renpy,statement,who,True)
            segment['typography']['speaker_font'] = reference(renpy,value,bold,italic)
        break
    return segment


def open_font(renpy, path):
    """Use the same resource lookup as the engine's font renderer."""
    loader = renpy.loader.load
    function = getattr(loader, '__func__', loader)
    code = getattr(function, '__code__', getattr(function, 'func_code', None))
    # CO_VARKEYWORDS also accepts the modern loader's keyword.
    if isinstance(code, CodeType) and not code.co_flags & 0x08:
        arguments = code.co_argcount + getattr(code, 'co_kwonlyargcount', 0)
        if 'directory' not in code.co_varnames[:arguments]:
            return loader(path)
    return loader(path, directory='fonts')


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
        try:
            with open_font(renpy, path) as stream:
                data = stream.read()
        except (IOError,OSError):
            yield identity,face,b''
            continue
        yield identity,face,data
