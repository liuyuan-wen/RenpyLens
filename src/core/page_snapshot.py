"""Freeze display and engine bindings once, before notifying consumers."""
from copy import copy, deepcopy
from types import SimpleNamespace


class FailedPreview(str):
    """Failure text scoped to the same visible request as an ordinary preview."""


def _alignment_row(host, item, translation):
    row = item
    if row.get('translation') != translation:
        row = host.cache.get_entry(item['id']) or {}
    if row.get('translation') == translation and row.get('source',row.get('what')) == item['what']:
        return dict(item,source=item['what'],translation=translation,style_spans=row.get('style_spans',()))
    return dict(source=item['what'],translation=translation,style_spans=[])


def freeze_page(host, text, partial, *, packed=False):
    data=deepcopy(host.last_displayed_data)
    state=host.current_hook_state
    units=[]
    visible={}
    alignment={}
    completed=[]
    from core.render_pack_compiler import display_alignment
    from core.dialogue_identity import dialogue_binding
    current=host.current_dialogue_item
    if current and data.get('id')==current['id']:
        source=host.resolve_runtime_tokens(current['what'],current['id'],item=current)
        cached=host.page_translation(current) if hasattr(host,'page_translation') else host.cache.get(current['id'])
        translation=host.resolve_runtime_tokens(cached or '',current['id'],item=current)
        # A repaint can reuse old formatted text after a background cache write.
        # Only the value used for this frame can establish completed delivery.
        rendered = data.get('translation')
        completed.append(bool(translation) and type(rendered) is str and rendered in (cached, translation))
        visible[source.strip()]=translation
        if current.get('node_id'):
            units.append(dict(role='dialogue',binding=dialogue_binding(current),
                source=source.strip() if packed else source,translation=translation))
            if current.get('render_cached'):
                units[-1]['render_cached'] = True
            if current.get('version') is not None:
                units[-1].update(entry_id=current['id'],entry_version=str(current['version']),is_manual=bool(current.get('is_manual')))
            alignment['dialogue']=display_alignment(_alignment_row(host,current,cached or ''))
    for index,row in enumerate(host.current_choice_items):
        menu=row.get('menu_id') or ((row.get('choice_path') or [['']])[-1][0])
        number=row.get('choice_index')
        if number is None and row.get('choice_path'):
            number = row['choice_path'][-1][1]
        source=host.resolve_runtime_tokens(row['what'],row['id'],item=row)
        cached = host.choice_translation(row)
        translation=host.resolve_runtime_tokens(cached,row['id'],item=row)
        values = data.get('choice_translations', ())
        rendered = values[index] if index < len(values) else None
        completed.append(bool(translation) and type(rendered) is str and rendered in (cached, translation))
        visible[source.strip()]=translation
        if menu and type(number) is int:
            units.append(dict(role='choice',binding={'menu_id':menu,'choice_index':number},
                source=source.strip() if packed else source,translation=translation))
            if row.get('render_cached'):
                units[-1]['render_cached'] = True
            if row.get('version') is not None:
                units[-1].update(entry_id=row['id'],entry_version=str(row['version']),is_manual=bool(row.get('is_manual')))
            alignment[str(number)]=display_alignment(_alignment_row(host,row,cached))
    if alignment:
        data['text_alignment']=alignment
    data['page_progress'] = 'ready' if all(completed) else 'partial' if any(completed) else 'waiting'
    if host.game_submission.paused:
        data['translation_paused'] = True
    runs=list(deepcopy(host.formatted_overlay_runs))
    speaker=next((run.get('speaker','') for run in runs[1] if run.get('key')==['dialogue',-1]),'')
    return dict(sequence=getattr(host,'_page_sequence',0)+1,generation=host.text_generation,
        game_id=host.cache.game_id,target_lang=host.config['target_lang'],
        story=dict(session_id=str(state[0]) if state else '',graph_id=host.latest_hook_graph,
                   state_version=state[1] if state and type(state[1]) is int else -1,units=units),
        speaker=dict(source=data.get('who',''),character_id=(current or {}).get('character_id',''),translation=speaker),
        text=text,data=data,runs=runs,visible_translations=visible,screen_text=bool(host.screen_text_active),is_partial=bool(partial))


def cached_page(host, event, pages, *, body_identity='', body_version=None,
                live_body=None, live_choices=None, pending_text=None):
    """Project the latest page without consulting history or storage."""
    from renpylens_semantics.ui_bindings import context_visit, page_visit
    history=event.get('native_history')
    visit=page_visit(history)
    candidates=pages.get(visit,()) if visit else ()
    portable=pages.get(context_visit(history),())
    segment=event.get('current_segment') or {}
    if event.get('render_pack')==1:
        segment={**segment,'who':segment.get('who') or event.get('who',''),
                 'character_id':segment.get('character_id') or event.get('character_id','')}
    source=str(segment.get('source',segment.get('display_text','')) or '').strip()
    choices=event.get('choice_segments') or []
    def match(role,binding,text):
        matches=[]
        for row in candidates:
            if (row.get('entry_type')=='choice')!=(role=='choice'):continue
            actual=({'node_id':row.get('node_id')} if role=='dialogue' else
                    {'menu_id':row['choice_path'][-1][0],'choice_index':row['choice_path'][-1][1]}
                    if row.get('choice_path') else {})
            if actual==binding and host.resolve_runtime_tokens(row['source'],row['id'],item=row).strip()==text:
                matches.append(row)
        if matches:return matches[0] if len(matches)==1 else None
        if role!='dialogue':return None
        matches=[row for row in portable if row.get('node_id')==binding['node_id']
                 and row.get('speaker','')==segment.get('who','')
                 and row.get('character_id','')==segment.get('character_id','')
                 and host.resolve_runtime_tokens(row['source'],row['id'],item=row).strip()==text]
        matches=[row for row in matches if row.get('is_manual')] or matches
        if matches and len({row['translation'] for row in matches})==1:return matches[0]
    def target(raw):
        return str(raw.get('display_text') or raw.get('source') or '').strip()

    def fallback(text, raw, **binding):
        layout={key:raw[key] for key in ('token_values','display_prefix','display_suffix','typography') if key in raw}
        return dict(id='', source=text, speaker=raw.get('who',''), character_id=raw.get('character_id',''),
                    **layout, **binding)

    node=segment.get('node_id') or event['node_id']
    body=live_body if live_body is not None else match('dialogue',{'node_id':node},target(segment)) if source else None
    if source and body is None:
        body=fallback(source,segment,node_id=node)
        if event.get('render_pack')==1 and event.get('resolved_body'):
            body.update(id=body_identity or 'pack-current',translation=event['resolved_body'],
                        display_speaker=event.get('resolved_speaker',''))
            if body_version is not None:
                body['version']=body_version
    selected=[] if live_choices is None else live_choices
    choices=choices if live_choices is None else []
    for index,choice in enumerate(choices):
        text=str(choice.get('source',choice.get('display_text','')) or '').strip()
        if not text:continue
        menu=event.get('node_id') or event.get('menu_id','')
        number=choice.get('choice_index',index)
        row=match('choice',{'menu_id':menu,'choice_index':number},target(choice))
        if row is None:
            row=fallback(text,choice,choice_path=[[menu,number]])
            if event.get('render_pack')==1 and choice.get('resolved_translation'):
                row.update(id='pack-choice-%s'%number,translation=choice['resolved_translation'])
        selected.append(row)
    rows=([body] if body else [])+selected
    def item(row):
        return {**row,'what':row['source'],'who':row.get('speaker',''),
                'choice_index':row['choice_path'][-1][1] if row.get('choice_path') else None,
                'menu_id':row['choice_path'][-1][0] if row.get('choice_path') else ''}
    view=copy(host)
    view.last_displayed_data={}
    view.current_dialogue_item=item(body) if body else None
    view.current_choice_items=[item(row) for row in selected]
    view.current_hook_state=(event['session_id'],event['state_version'])
    view.latest_hook_graph=event.get('graph_id',host.latest_hook_graph)
    view.screen_text_active=False
    view.translation_previews={}
    entries={row['id']:row for row in rows if row['id']}
    partial=any(not row.get('translation') for row in rows)
    view.cache=SimpleNamespace(game_id=host.cache.game_id,get_entry=entries.get,
        get=lambda identity:(entries.get(identity) or {}).get('translation'))
    view.display_speaker=lambda who,source:(body or {}).get('display_speaker') or who
    if partial and not host.game_submission.paused:
        from i18n import tr
        wait_fn = getattr(view, 'waiting_text', None)
        if callable(wait_fn):
            dialogue_waiting = wait_fn(True, is_choice=False)
            choice_waiting = wait_fn(True, is_choice=True)
        else:
            dialogue_waiting = str(tr('status.translating'))
            choice_waiting = str(tr('status.choice_translating'))
    else:
        dialogue_waiting=choice_waiting=''
    text=view.format_display((body or {}).get('speaker',''),(body or {}).get('source',''),
        ((body.get('translation') or body.get('preview') or pending_text or dialogue_waiting or body['source']) if body else ''),
        bool((event.get('current_segment') or {}).get('italic')),
        choices=[row['source'] for row in selected],
        choice_translations=[row.get('translation') or row.get('preview') or choice_waiting or row['source'] for row in selected])
    return freeze_page(view,text,partial,packed=event.get('render_pack')==1)
