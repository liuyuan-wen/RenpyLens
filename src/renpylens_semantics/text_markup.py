# -*- coding: utf-8 -*-
"""Translate text ranges while keeping native tag values at the display site."""
from __future__ import unicode_literals

import re
import unicodedata
from .font_coverage import codepoints, shaping_fragments

TAG = re.compile(r'\{\{|\{([^{}]*)\}')
VISUAL = frozenset(('b','i','u','s','color','size','alpha','font','outlinecolor','k'))
SCOPED = VISUAL | frozenset(('a',''))  # {=named_style} ... {/}
LITERAL_LABEL = re.compile(r'\[[^\[\]\r\n]+\]\Z')


# Opaque controls exist only between native expansion and font projection.
NATIVE_INSERT = object()


def mark_inserts(tokens, tag_kind, single, paired):
    """Bracket native expansions without evaluating game callbacks a second time."""
    result, stack = [], []
    for token in tokens:
        kind, value = token
        if kind == tag_kind:
            name = value.partition('=')[0]
            if name in paired:
                stack.append('/' + name)
            elif stack and name == stack[-1]:
                stack.pop()
            elif not stack and name in single:
                # Paired callbacks own their contents and can rewrite them.
                result.extend(((NATIVE_INSERT, True), token, (NATIVE_INSERT, False)))
                continue
        result.append(token)
    return result


def split_inserts(tokens, text_kind):
    """Separate engine tokens (for sizing/restore) from logical source controls."""
    native, logical = [], []
    start = None
    for token in tokens:
        kind, value = token
        if kind is NATIVE_INSERT:
            if value:
                start = len(native)
            else:
                expansion = native[start:]
                if any(k == text_kind and v for k, v in expansion):
                    logical.append((NATIVE_INSERT, tuple(expansion)))
                else:
                    logical.extend(expansion)
                start = None
        else:
            native.append(token)
            if start is None:
                logical.append(token)
    # A stripped caption can have native separators between multiple
    # decorations. Attach each such separator to exactly one insert.
    words = [i for i, (k, v) in enumerate(logical) if k == text_kind and v.strip()]
    if words:
        for i, (kind, value) in enumerate(logical):
            if kind is not NATIVE_INSERT:
                continue
            if i < words[0] and logical[i+1][0] == text_kind:
                body = logical[i+1][1]
                space = body[:len(body)-len(body.lstrip())]
                if space:
                    logical[i] = (kind, value + ((text_kind, space),))
                    logical[i+1] = (text_kind, body.lstrip())
            elif i > words[-1] and logical[i-1][0] == text_kind:
                body = logical[i-1][1]
                space = body[len(body.rstrip()):]
                if space:
                    logical[i] = (kind, ((text_kind, space),) + value)
                    logical[i-1] = (text_kind, body.rstrip())
    return native, logical


def visual_name(value):
    return value.lstrip('/').split('=',1)[0]


def plain_template(value):
    def strip(match):
        tag = match.group(1)
        if tag is None:
            return '{'
        if tag.startswith('#') or visual_name(tag) in VISUAL:
            return ''
        return match.group(0)
    return TAG.sub(strip,value)


def source_ranges(tokens, text_kind, paragraph_kind, tag_kind, control_stacks=None):
    runs, stack, controls, parts = [], [], [], []
    offset = 0
    for kind, value in tokens:
        if kind == tag_kind and value.startswith('#'):
            # Ren'Py's localization comments carry identity, not behavior.
            continue
        if kind == tag_kind and visual_name(value) in SCOPED:
            if value.startswith('/'):
                # The engine pops the active style, even when a custom tag
                # closes nested styles in a different name order.
                if stack:
                    stack.pop()
                else:
                    controls.append((offset,(kind,value)))
                    if control_stacks is not None:
                        control_stacks.append(tuple(stack))
            else:
                stack.append(value)
        elif kind in (text_kind,paragraph_kind):
            text = value if kind==text_kind else '\n'
            if text:
                end = offset + len(text)
                key = tuple(stack)
                if runs and runs[-1][1]==offset and runs[-1][2]==key and not (
                        controls and controls[-1][0]==offset):
                    runs[-1] = (runs[-1][0],end,key)
                else:
                    runs.append((offset,end,key))
                parts.append(text)
                offset = end
        else:
            controls.append((offset,(kind,value)))
            if control_stacks is not None:
                control_stacks.append(tuple(stack))
    source = ''.join(parts)
    left = len(source)-len(source.lstrip())
    right = len(source.rstrip())
    return source.strip(), [(max(start,left)-left,min(end,right)-left,style) for start,end,style in runs
                            if max(start,left)<min(end,right)], controls, left, right


def markup_tokens(template, text_kind=1, tag_kind=2):
    """Tokenize Ren'Py template text once. Backslashes remain literal."""
    tokens = []
    end = 0
    for match in TAG.finditer(template):
        tokens.extend(((text_kind,template[end:match.start()]),
                       (text_kind,'{') if match.group(1) is None else (tag_kind,match.group(1))))
        end = match.end()
    tokens.append((text_kind,template[end:]))
    return tokens


def translation_ranges(template, source):
    """Only attach ranges when the template proves the actual source text."""
    tokens = markup_tokens(template)
    plain,runs,controls,left,right = source_ranges(tokens,1,3,2)
    if plain!=source or len(runs)<2:
        return []
    positions = {offset:i for i,(offset,_,_) in enumerate(codepoints(source))}
    positions[len(source)] = len(positions)
    return [dict(start=positions[start],end=positions[end],source_range=[positions[start],positions[end]])
            for start,end,style in runs]


def capture_ranges(template, source, typography):
    ranges = translation_ranges(template,source)
    if not ranges:
        return typography
    return aligned_typography(typography, ranges)


def aligned_typography(typography, ranges):
    existing = typography.get('spans',())
    aligned = []
    for span in ranges:
        start,end = span['start'],span['end']
        edges = sorted(set([start,end]+[edge for row in existing for edge in (row['start'],row['end'])
                                         if start<edge<end]))
        for a,b in zip(edges,edges[1:]):
            run = dict(span,start=a,end=b,source_range=[a,b])
            font = next((row.get('font') for row in existing if row['start']<=a and b<=row['end']),None)
            if font:
                run['font']=font
            aligned.append(run)
    return dict(typography,spans=aligned)


def heading_pause_boundary(source, text, offset, token, tag_kind):
    # A unique heading delimiter identifies the existing boundary even for
    # cached translations that predate range alignment. Only pause tags can
    # use this rule. Interactive actions still require exact alignment.
    if token[0] != tag_kind or token[1].split('=', 1)[0] not in ('w', 'p', '_start', '_end'):
        return None
    colons = u':：'
    if source[:offset].rstrip()[-1:] not in tuple(colons):
        return None
    if sum(source.count(colon) for colon in colons) != 1:
        return None
    anchors = [index + 1 for index, char in enumerate(text) if char in colons]
    if len(anchors) == 1 and text[:anchors[0]-1].strip() and text[anchors[0]:].strip():
        return anchors[0]
    return None


def boundary_reason(tokens, tag_kind):
    names = set(visual_name(value) for kind,value in tokens if kind == tag_kind)
    if names.intersection(('rb','rt','art')):
        return 'ruby-alignment'
    if 'a' in names:
        return 'link-alignment'
    return 'control-alignment'


def translated_tokens(original, text, alignment, text_kind, paragraph_kind, tag_kind, _anchors=None, _issues=None):
    """Return native tokens, or None if an interior control cannot be placed."""
    control_stacks = []
    source,runs,controls,left,right = source_ranges(original,text_kind,paragraph_kind,tag_kind,control_stacks)
    if not runs:
        return None
    common = list(runs[0][2])
    for _,_,stack in runs[1:]:
        while tuple(common)!=stack[:len(common)]:
            common.pop()
    placements = {}
    source_units = [0]+[end for _,end,_ in codepoints(source)]
    target_units = [0]+[end for _,end,_ in codepoints(text)]
    legal = set([0]+[end for _,end in shaping_fragments(text)])
    for item in alignment or ():
        if not isinstance(item,dict):
            continue
        old = item.get('source_range')
        start, end = item.get('start'), item.get('end')
        if (isinstance(old,(tuple,list)) and len(old)==2 and all(type(n) is int for n in old)
                and 0<=old[0]<old[1]<len(source_units) and type(start) is int
                and type(end) is int and 0<=start<end<len(target_units)
                and target_units[start] in legal and target_units[end] in legal):
            key = (source_units[old[0]],source_units[old[1]])
            if key in placements:
                placements = {}
                break
            placements[key]=(target_units[start],target_units[end])
    ordered = sorted(placements.values())
    if any(a[1]>b[0] for a,b in zip(ordered,ordered[1:])):
        placements.clear()
    for start,end,stack in runs:
        literal = source[start:end]
        # Cached story rows can precede span metadata. An unchanged, unique
        # symbol in a dedicated inline face already identifies its own range.
        symbol = (any(visual_name(tag)=='font' for tag in stack)
                  and any(unicodedata.category(c).startswith('S') for c in literal)
                  and not any(c.isalnum() for c in literal))
        is_anchor = symbol or LITERAL_LABEL.match(literal) or any(visual_name(tag)=='a' for tag in stack)
        if text==source:
            placements[(start,end)]=(start,end)
        elif stack and is_anchor and source.count(literal)==text.count(literal)==1:
            position = text.index(literal)
            placements.setdefault((start,end),(position,position+len(literal)))
    # A FontGroup may introduce finer anchors within one markup run.
    # Keep the parent style on every independently aligned piece.
    split_runs = []
    edges = sorted(set(p for pair in placements for p in pair))
    for start,end,stack in runs:
        bounds = [start]+[edge for edge in edges if start<edge<end]+[end]
        split_runs.extend((a,b,stack) for a,b in zip(bounds,bounds[1:]))
    runs = split_runs
    if _anchors is not None:
        old_positions = dict((p,i) for i,p in enumerate(source_units))
        new_positions = dict((p,i) for i,p in enumerate(target_units))
        for a,b,_ in runs:
            if (a,b) in placements:
                x,y = placements[a,b]
                _anchors.append(dict(source_range=[old_positions[a],old_positions[b]],
                                     start=new_positions[x],end=new_positions[y]))
    interior = [(offset-left,token,stack) for (offset,token),stack in zip(controls,control_stacks) if left<offset<right]
    boundaries = {}
    anchored_boundaries = set()
    if interior:
        # DialogueTextTags has already consumed {fast}. Text layout treats it
        # as inert, and _start only controls slow reveal. For an unaligned
        # completed extend, reveal the entire translated line immediately;
        # never guess a word boundary or move a real pause/action.
        names = {value.split('=',1)[0] for kind,value in original if kind==tag_kind}
        pauses = {token[1].split('=',1)[0] for _,token,_ in interior if token[0]==tag_kind}
        complete_extend = {'fast','_start'}.issubset(names) and not pauses.intersection(('_end','w','p'))
        spans = [placements.get((start,end)) for start,end,_ in runs]
        for index in range(1,len(runs)):
            previous, after = spans[index-1:index+1]
            if previous is not None and after is not None and previous[1]==after[0]:
                boundaries[runs[index][0]]=after[0]
        previous = 0
        blocked = False
        for offset,token,_ in interior:
            boundary = boundaries.get(offset)
            anchored = boundary is None or offset in anchored_boundaries
            if boundary is None:
                boundary = heading_pause_boundary(source, text, offset, token, tag_kind)
                if token[0] is NATIVE_INSERT and not any(
                        at == offset and other[0] is not NATIVE_INSERT for at, other, _ in interior):
                    # Never infer the position of a co-located pause or action.
                    # Without alignment, keep a decoration between complete
                    # shaping units whenever the translation permits it.
                    inner = legal - {0, len(text)}
                    boundary = min(inner or legal, key=lambda p: (abs(p * len(source) - offset * len(text)), p))
                if boundary is None and complete_extend and token[0]==tag_kind and token[1] in ('fast','_start'):
                    boundary = len(text)
                if boundary is not None:
                    anchored_boundaries.add(offset)
            if boundary is None or boundary < previous or any(
                    (span is None and not anchored) or (span is not None and (span[1]>boundary if end<=offset
                    else span[0]<boundary)) for (_,end,_),span in zip(runs,spans)):
                if _issues is None:
                    return None
                _issues.append(dict(source_offset=source_units.index(offset),token=token))
                blocked = True
                continue
            boundaries[offset] = boundary
            previous = boundary
        if blocked:
            return None
    styles=[]
    for start,end,stack in runs:
        placed=placements.get((start,end))
        if placed and stack[len(common):]:
            styles.append((placed[0],placed[1],stack[len(common):]))
    styles.sort()
    if any(a[1]>b[0] for a,b in zip(styles,styles[1:])):
        styles=[]
    unplaced_links = []
    for start,end,stack in runs:
        for tag in stack:
            if (visual_name(tag)!='a' or tag in common or tag in unplaced_links or
                    any(tag in tags and placements.get((start,end))==(a,b) for a,b,tags in styles)):
                continue
            # Keep URLs reachable even when an older translation provides no
            # caption alignment. Never move a game action to a new location.
            if not tag.startswith(('a=https://','a=http://')):
                if _issues is not None:
                    _issues.append(dict(source_offset=source_units.index(start),token=(tag_kind,tag)))
                return None
            unplaced_links.append(tag)
    out=[]
    active = []
    def transition(stack):
        keep = 0
        while keep<min(len(active),len(stack)) and active[keep]==stack[keep]:
            keep += 1
        out.extend((tag_kind,'/'+visual_name(tag)) for tag in reversed(active[keep:]))
        out.extend((tag_kind,tag) for tag in stack[keep:])
        active[:] = stack
    for (offset,token),stack in zip(controls,control_stacks):
        if offset<=left:
            transition(stack)
            out.append(token)

    def append(value):
        for index,line in enumerate(value.split('\n')):
            if index:
                out.append((paragraph_kind,''))
            if line:
                out.append((text_kind,line))

    points={}
    for offset,token,stack in interior:
        points.setdefault(boundaries[offset],[]).append((stack,token))
    starts,ends = {},set()
    for start,end,tags in styles:
        starts[start] = list(common)+list(tags)
        ends.add(end)
    position,stack = 0,common
    for endpoint in sorted(set(points)|set(starts)|ends|{len(text)}):
        if endpoint>position:
            transition(stack)
        append(text[position:endpoint])
        for original_stack,token in points.get(endpoint,()):
            transition(original_stack)
            out.append(token)
        stack = starts.get(endpoint,common if endpoint in ends else stack)
        position = endpoint
    transition([])
    for tag in unplaced_links:
        out.extend(((text_kind,' '),(tag_kind,tag),(text_kind,u'↗'),(tag_kind,'/a')))
    for (offset,token),stack in zip(controls,control_stacks):
        if offset>=right and offset>left:
            transition(stack)
            out.append(token)
    transition([])
    return out


def anchored_layout(original, text, alignment=(), text_kind=1, paragraph_kind=3, tag_kind=2):
    """Dialogue/choice layout in scalar offsets. Text tokens are never parsed as markup.

    A blocked plan leaves the original controls to the engine. Its full translation
    remains available in text. Fragments carry the original, ordered native tags.
    """
    original = list(original)
    source,runs,controls,left,right = source_ranges(original,text_kind,paragraph_kind,tag_kind)
    def records(value,ranges):
        offsets = {start:i for i,(start,_,_) in enumerate(codepoints(value))}
        offsets[len(value)] = len(offsets)
        return [dict(start=offsets[a],end=offsets[b],text=value[a:b],style_stack=list(tags))
                for a,b,tags in ranges]
    result = dict(source=source,text=text,source_fragments=records(source,runs),fragments=[],anchors=[],
                  controls=[],unmapped_controls=[],tokens=None,status='blocked')
    tokens = translated_tokens(original,text,alignment,text_kind,paragraph_kind,tag_kind,
                               result['anchors'],result['unmapped_controls'])
    if tokens is None:
        result['reason'] = boundary_reason([row['token'] for row in result['unmapped_controls']] or original,tag_kind)
        return result
    # Consume the exact output tokens (including edge spaces, paragraphs and URL affordances).
    tags,offset = [],0
    anchors = sorted(result['anchors'],key=lambda row:row['start'])
    for kind,value in tokens:
        if kind in (text_kind,paragraph_kind):
            piece = value if kind==text_kind else '\n'
            end = offset+sum(1 for _ in codepoints(piece))
            units = [0]+[b for _,b,_ in codepoints(piece)]
            edges = sorted(set([offset,end]+[p for row in anchors for p in (row['start'],row['end']) if offset<p<end]))
            for a,b in zip(edges,edges[1:]):
                anchor = next((row['source_range'] for row in anchors if row['start']<=a and b<=row['end']),None)
                result['fragments'].append(dict(start=a,end=b,text=piece[units[a-offset]:units[b-offset]],
                                                style_stack=list(tags),source_range=anchor))
            offset = end
        elif kind==tag_kind and visual_name(value) in SCOPED:
            if value.startswith('/'):
                if tags:
                    tags.pop()
            else:
                tags.append(value)
        else:
            result['controls'].append(dict(offset=offset,token=(kind,value)))
    result.update(status='ready',tokens=tokens)
    return result
