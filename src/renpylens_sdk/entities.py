"""Ground source-only model updates in a request before using existing SDK contracts."""
import logging
import re

from .names import ENTITY_TYPES, entity_type, mentions_name
from .translation_types import NameUpdate


def name_policy_stamp(config):
    protocol=config.get('entity_protocol','legacy')
    return protocol+(':aliases-v1' if protocol=='source-v1' else '')+(':original' if config.get('keep_original_names',True) else ':translated')


def entity_context(characters):
    profiles,seen=[],set()
    for character in characters:
        pairs=[(character.get('display_name') or character.get('speaker',''),character)]
        pairs.extend((p.get('display_name',''),p) for p in character.get('mentioned_characters',()))
        for source,p in pairs:
            identity=(p.get('character_id') or source,source,entity_type(p))
            if not source or source=='UI Context' or identity in seen:
                continue
            seen.add(identity)
            row=dict(source=source,entity_type=dict(value=entity_type(p),protected=True) if p.get('protected_entity_type') else entity_type(p))
            if p.get('aliases'):row['aliases']=p['aliases']
            translation=p.get('primary_translation',p.get('translated_name')) or ''
            if translation:
                row['translation']=dict(value=translation,protected=True) if p.get('protected_translation') else translation
            if p.get('gender') in ('male','female','other'):
                row['gender']=dict(value=p['gender'],protected=True) if p.get('protected_gender') else p['gender']
            if p.get('machine_notes'):
                row['writable_note']=p['machine_notes']
            protected=p.get('protected_notes',p.get('notes',''))
            if protected:
                row['protected_note']=protected
            profiles.append(row)
    return profiles


def _occurrences(text, source):
    # Exact spelling, with the SDK's word boundaries for alphabetic names.
    return [m for m in re.finditer(re.escape(source),text) if mentions_name(text[max(0,m.start()-1):m.end()+1],source)]


def bind_entities(values, request):
    """Infer coordinates only when source/type/known identities determine one entity."""
    result=[]
    grouped={}
    for value in values:
        if not isinstance(value,dict):
            continue
        source=value.get('source');category=value.get('entity_type')
        if not isinstance(source,str) or not source.strip() or category not in ENTITY_TYPES:
            continue
        source=source.strip()
        if source=='UI Context' or any(c in source for c in ('\n','\r','⟦','⟧')):
            continue
        grouped.setdefault((source,category),[]).append(value)
    for (source,category),duplicates in grouped.items():
        value=duplicates[0]
        if any(v!=value for v in duplicates[1:]):
            logging.getLogger(__name__).warning('entity_update_rejected reason=conflicting_duplicates')
            continue
        from .aliases import checked_aliases, matches
        try:aliases=checked_aliases(value.get('aliases', []))
        except ValueError:continue
        candidates=[]
        for index,entry in enumerate(request.entries):
            c=entry.character
            speaker=c.get('speaker','')
            known=[p for p in [c,*c.get('mentioned_characters',())]
                   if (p.get('display_name') or p.get('speaker'))==source
                   and entity_type(p) in (category,'unknown')]
            if category=='person' and (speaker==source or any(matches(p,speaker) for p in known)):
                candidates.append((index,'speaker',c.get('character_id') or 'name:'+source))
            alias_in_current=any(_occurrences(entry.source,a['source']) for a in aliases)
            known_alias_in_current=any(_occurrences(entry.source,a.get('source',''))
                                      for p in known for a in p.get('aliases',()) if isinstance(a,dict))
            if _occurrences(entry.source,source) or (known and alias_in_current) or known_alias_in_current:
                for profile in known or [{}]:
                    candidates.append((index,'mention',profile.get('character_id','')))
        identities={c[2] for c in candidates if c[2] and not c[2].startswith('name:')}
        if not candidates or len(identities)>1:
            logging.getLogger(__name__).warning('entity_update_rejected reason=%s',
                'ambiguous_identity' if candidates else 'source_not_present')
            continue
        index,kind,_=min(candidates,key=lambda c:(c[1]!='speaker',c[0]))
        translation=value.get('translation')
        if translation is not None and not isinstance(translation,str):
            continue
        note,mode=None,'replace'
        operation=value.get('writable_note')
        if operation is not None:
            if not isinstance(operation,dict) or operation.get('mode') not in ('append','replace') or not isinstance(operation.get('value'),str):
                continue
            note,mode=operation['value'],operation['mode']
        gender=value.get('gender')
        if gender is not None and gender not in ('male','female','other'):
            continue
        result.append(NameUpdate(index,kind,source,translation,note,None,category,gender,mode,aliases))
    return result


def project_person_names(text, spans, entry, updates):
    """Project localized person names to original spellings without guessing spans."""
    mappings={}
    from .aliases import spellings
    from .names import name_key
    profiles=[entry.character,*entry.character.get('mentioned_characters',())]
    owners={}
    canonical={p.get('display_name') or p.get('speaker'):p.get('character_id') or p.get('display_name') or p.get('speaker') for p in profiles}
    for p in profiles:
        if entity_type(p)=='person':
            for source in spellings(p):
                owners.setdefault(name_key(source),set()).add(p.get('character_id') or p.get('display_name') or p.get('speaker'))
    for u in updates:
        if (u.entity_type or 'person')=='person':
            for source in [u.source,*[a['source'] for a in u.aliases]]:
                owners.setdefault(name_key(source),set()).add(canonical.get(u.source) or u.source)
    def add(source,target):
        if source and target and source!=target and _occurrences(entry.source,source) and len(owners.get(name_key(source),()))<=1:
            mappings.setdefault(target,set()).add(source)
    for source,p in [(entry.character.get('speaker',''),entry.character),
                     *((p.get('display_name',''),p) for p in entry.character.get('mentioned_characters',()))]:
        if entity_type(p)=='person':
            add(source,p.get('translated_name',''))
            for alias in p.get('aliases',()):add(alias['source'],alias.get('translation',''))
    for update in updates:
        if (update.entity_type or 'person')=='person':
            add(update.source,update.translation)
            for alias in update.aliases:add(alias['source'],alias.get('translation',''))
    edits=[]
    for target,sources in sorted(mappings.items(),key=lambda v:-len(v[0])):
        if len(sources)!=1:
            continue
        source=next(iter(sources));found=_occurrences(text,target)
        if len(found)>len(_occurrences(entry.source,source)):
            continue
        for match in found:
            if not any(match.start()<end and match.end()>start for start,end,_ in edits):
                edits.append((match.start(),match.end(),source))
    edits.sort()
    for start,end,value in reversed(edits):
        text=text[:start]+value+text[end:]
    def shifted(position,end=False):
        offset=0
        for start,stop,value in edits:
            if position>=stop:
                offset+=len(value)-(stop-start)
            elif position>start:
                return start+offset+(len(value) if end else 0)
        return position+offset
    spans=[{**span,'start':shifted(span['start']),'end':shifted(span['end'],True)} for span in spans]
    return text,spans
