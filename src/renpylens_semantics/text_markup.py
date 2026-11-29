# -*- coding: utf-8 -*-
"""Translate text ranges while keeping native tag values at the display site."""
from __future__ import unicode_literals

import re

TAG = re.compile(r'\{\{|\{([^{}]*)\}')
VISUAL = frozenset(('b','i','u','s','color','size','alpha','font','outlinecolor','k'))
SCOPED = VISUAL | frozenset(('a',))
LITERAL_LABEL = re.compile(r'\[[^\[\]\r\n]+\]\Z')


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


def source_ranges(tokens, text_kind, paragraph_kind, tag_kind):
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
    source = ''.join(parts)
    left = len(source)-len(source.lstrip())
    right = len(source.rstrip())
    return source.strip(), [(max(start,left)-left,min(end,right)-left,style) for start,end,style in runs
                            if max(start,left)<min(end,right)], controls, left, right


def translation_ranges(template, source):
    """Only attach ranges when the template proves the actual source text."""
    tokens = []
    end = 0
    for match in TAG.finditer(template):
        tokens.extend(((1,template[end:match.start()]),
                       (1,'{') if match.group(1) is None else (2,match.group(1))))
        end = match.end()
    tokens.append((1,template[end:]))
    plain,runs,controls,left,right = source_ranges(tokens,1,3,2)
    if plain!=source or len(runs)<2:
        return []
    return [dict(start=start,end=end,source_range=[start,end]) for start,end,style in runs]


def capture_ranges(template, source, typography):
    ranges = translation_ranges(template,source)
    if not ranges:
        return typography
    existing = typography.get('spans',())
    for run in ranges:
        font = next((span['font'] for span in existing if 'font' in span and
                     span['start']<=run['start'] and span['end']>=run['end']),None)
        if font:
            run['font']=font
    return dict(typography,spans=ranges)


def translated_tokens(original, text, alignment, text_kind, paragraph_kind, tag_kind):
    """Return native tokens, or None if an interior control cannot be placed."""
    source,runs,controls,left,right = source_ranges(original,text_kind,paragraph_kind,tag_kind)
    if not runs:
        return None
    common = list(runs[0][2])
    for _,_,stack in runs[1:]:
        while tuple(common)!=stack[:len(common)]:
            common.pop()
    placements = {}
    for item in alignment or ():
        old = item.get('source_range')
        start, end = item.get('start'), item.get('end')
        if (isinstance(old,(tuple,list)) and len(old)==2 and isinstance(start,int)
                and isinstance(end,int) and 0<=start<end<=len(text)):
            placements[tuple(old)]=(start,end)
    for start,end,stack in runs:
        literal = source[start:end]
        is_anchor = LITERAL_LABEL.match(literal) or any(visual_name(tag)=='a' for tag in stack)
        if stack and is_anchor and source.count(literal)==text.count(literal)==1:
            position = text.index(literal)
            placements.setdefault((start,end),(position,position+len(literal)))
    interior = [(offset-left,token) for offset,token in controls if left<offset<right]
    boundaries = {}
    if interior:
        spans = [placements.get((start,end)) for start,end,_ in runs]
        for index in range(1,len(runs)):
            previous, after = spans[index-1:index+1]
            if previous is not None and after is not None and previous[1]==after[0]:
                boundaries[runs[index][0]]=after[0]
        if any(offset not in boundaries for offset,token in interior):
            return None
        previous = 0
        for offset,token in interior:
            boundary = boundaries[offset]
            if boundary<previous or any(span is None or (span[1]>boundary if end<=offset
                    else span[0]<boundary) for (_,end,_),span in zip(runs,spans)):
                return None
            previous = boundary
    styles=[]
    for start,end,stack in runs:
        placed=placements.get((start,end))
        if placed and stack[len(common):]:
            styles.append((placed[0],placed[1],stack[len(common):]))
    styles.sort()
    if any(a[1]>b[0] for a,b in zip(styles,styles[1:])):
        styles=[]
    placed_links = set(tag for tag in common if visual_name(tag)=='a')
    placed_links.update(tag for _,_,tags in styles for tag in tags if visual_name(tag)=='a')
    unplaced_links = []
    for _,_,stack in runs:
        for tag in stack:
            if visual_name(tag)!='a' or tag in placed_links or tag in unplaced_links:
                continue
            # Keep URLs reachable even when an older translation provides no
            # caption alignment. Never move a game action to a new location.
            if not tag.startswith(('a=https://','a=http://')):
                return None
            unplaced_links.append(tag)
    out=[token for offset,token in controls if offset<=left]
    out.extend((tag_kind,tag) for tag in common)

    def append(value):
        for index,line in enumerate(value.split('\n')):
            if index:
                out.append((paragraph_kind,''))
            if line:
                out.append((text_kind,line))

    points={}
    for offset,token in interior:
        points.setdefault(boundaries[offset],[]).append(token)
    for start,end,tags in styles:
        points.setdefault(start,[]).extend((tag_kind,tag) for tag in tags)
        points.setdefault(end,[]).extend((tag_kind,'/'+visual_name(tag)) for tag in reversed(tags))
    position=0
    for endpoint in sorted(points):
        append(text[position:endpoint])
        out.extend(points[endpoint])
        position=endpoint
    append(text[position:])
    out.extend((tag_kind,'/'+visual_name(tag)) for tag in reversed(common))
    for tag in unplaced_links:
        out.extend(((text_kind,' '),(tag_kind,tag),(text_kind,u'↗'),(tag_kind,'/a')))
    out.extend(token for offset,token in controls if offset>=right and offset>left)
    return out
