"""Plain-text speaker formatting shared by the overlay and translation service."""
from copy import deepcopy
from renpylens_semantics.font_coverage import shaping_fragments
from renpylens_sdk.typography import slice_typography


def reveal_end(context):
    end = context.get('reveal_source_end')
    source = context.get('what') or ''
    return end if type(end) is int and 0 <= end < len(source) else None


def aligned_reveal_end(source, translation, end, spans):
    """Only reveal proven alignment boundaries; never estimate inside a phrase."""
    if not translation or not spans or not end:
        return None
    previous_source = previous_target = 0
    boundary = None
    for span in sorted(spans,key=lambda row:row.get('start',-1)):
        old = span.get('source_range')
        start, stop = span.get('start'), span.get('end')
        if (not isinstance(old,(tuple,list)) or len(old)!=2 or
                any(type(n) is not int for n in (*old,start,stop)) or
                not 0 <= old[0] < old[1] <= len(source) or
                not 0 <= start < stop <= len(translation) or
                old[0] < previous_source or start < previous_target or
                source[previous_source:old[0]].strip() or translation[previous_target:start].strip()):
            return None
        previous_source, previous_target = old[1],stop
        if old[1] == end:
            boundary = stop
    if (source[previous_source:].strip() or translation[previous_target:].strip() or
            boundary not in {stop for _,stop in shaping_fragments(translation)}):
        return None
    return boundary


def reveal_caption(payload):
    """Project the visible subtitle without changing its full edit/cache context."""
    context = payload.get('context') or {}
    end = reveal_end(context)
    if end is None or payload.get('is_status'):
        return payload
    runs = payload.get('runs') or []
    dialogue = next((run for run in runs if run.get('key') == ['dialogue',-1]),{})
    spans = (context.get('text_alignment') or {}).get('dialogue') or dialogue.get('style_spans')
    full = context.get('translation') or dialogue.get('text','')
    target_end = aligned_reveal_end(context.get('what',''),full,end,spans)
    if target_end is None:
        return payload
    result = deepcopy(payload)
    # Only replace the dialogue, leaving speaker prefixes and choice runs intact.
    for run in result.get('runs',()):
        if run.get('key') == ['dialogue',-1] and run.get('text') in (full,full[:target_end]):
            run['text'] = full[:target_end]
            run['style_spans'] = slice_typography({'spans':run.get('style_spans',())},0,target_end)['spans']
    text = result.get('text','')
    if text.endswith(full):
        result['text'] = text[:-len(full)] + full[:target_end]
    return result


def reveal_original(context):
    end = reveal_end(context)
    if end is None:
        return context
    result = dict(context,what=context['what'][:end],
                  typography=slice_typography(context.get('typography'),0,end))
    runs = deepcopy(context.get('original_runs') or [])
    for index,run in enumerate(runs):
        if run.get('key') == ['dialogue',-1] or index == 0 and run.get('text') == context['what']:
            run['text'] = run['text'][:end]
            run['typography'] = slice_typography(run.get('typography'),0,end)
            run['style_spans'] = slice_typography({'spans':run.get('style_spans',())},0,end)['spans']
    result['original_runs'] = runs
    return result


def speaker_prefix(speaker):
    return f'【{speaker}】 ' if speaker else ''


def original_display(context, names):
    source = str(context.get('what') or '')
    choices = context.get('choices') or []
    caption = bool(source and choices and source.strip() == str(choices[0]).strip())
    speaker = str(context.get('who') or '')
    prefix = speaker_prefix(speaker) if names and not caption else ''
    lines = [prefix + source] if source else []
    start = 1 if caption else 0
    lines.extend(f'[{i + 1 - start}] {text}' for i, text in enumerate(choices) if i >= start)
    return '\n'.join(lines)
