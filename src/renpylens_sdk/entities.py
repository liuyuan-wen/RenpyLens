"""Ground source-only model updates in a request before using existing SDK contracts."""
import logging
import re

from .names import ENTITY_TYPES, entity_type, is_lexical_name, mentions_name
from .translation_types import NameUpdate


def name_policy_stamp(config):
    protocol=config.get('entity_protocol','legacy')
    return protocol+(':aliases-v1' if protocol=='source-v1' else '')+(':original' if config.get('keep_original_names',False) else ':translated')


def entity_context(characters):
    profiles,seen=[],set()
    for character in characters:
        pairs=[(character.get('display_name') or character.get('speaker',''),character)]
        pairs.extend((p.get('display_name',''),p) for p in character.get('mentioned_characters',()))
        for source,p in pairs:
            identity=(p.get('character_id') or source,source,entity_type(p))
            if (not source or source=='UI Context' or identity in seen
                    or (not is_lexical_name(source) and not (p.get('protected_translation') or p.get('protected_notes')))):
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
        if source=='UI Context' or any(c in source for c in ('\n','\r','⟦','⟧')) or not is_lexical_name(source):
            continue
        grouped.setdefault((source,category),[]).append(value)
    for (source,category),duplicates in grouped.items():
        value=duplicates[0]
        if any(v!=value for v in duplicates[1:]):
            logging.getLogger(__name__).warning('entity_update_rejected reason=conflicting_duplicates')
            continue
        from .aliases import checked_aliases, matches
        try:aliases=[a for a in checked_aliases(value.get('aliases', [])) if is_lexical_name(a['source'])]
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
    return _apply_name_edits(text, spans, edits)


def _apply_name_edits(text, spans, edits):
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


def localize_entity_names(text, spans, source, character, updates=(), *, speaker_translation=''):
    """Apply validated names to the label and to recognizable mentions in this line."""
    from .aliases import spellings, translated_spelling
    from .names import name_key

    who = character.get('speaker', '')
    profiles = (character, *character.get('mentioned_characters', ()))
    saved, appendix, protected, owners = {}, {}, set(), {}

    def add(mapping, key, spelling, translation):
        value = (translation or '').strip()
        if value and not any(c in value for c in '\n\r⟦⟧{}'):
            mapping.setdefault(key, set()).add((spelling, value))

    for profile in profiles:
        category = entity_type(profile)
        identity = profile.get('character_id') or profile.get('display_name') or profile.get('speaker')
        names = spellings(profile)
        if profile is character and who:
            names.append(who)
        for spelling in filter(None, names):
            key = category, name_key(spelling)
            owners.setdefault(key, set()).add(identity)
            value = (profile.get('translated_name', '') if profile is character and spelling == who
                     else translated_spelling(profile, spelling))
            if spelling != who and spelling == profile.get('display_name'):
                value = profile.get('primary_translation', value)
            manual_spellings = profile.get('protected_spellings')
            is_manual = bool(value and (key[1] in manual_spellings if manual_spellings is not None
                                        else profile.get('protected_translation')))
            if not is_lexical_name(spelling) and not is_manual:
                continue
            add(saved, key, spelling, value)
            if is_manual:
                protected.add(key)

    for update in updates:
        if update.history_index is not None:
            continue
        category = update.entity_type or 'person'
        main = category, name_key(update.source)
        if is_lexical_name(update.source):
            add(appendix, main, update.source, update.translation)
        for alias in update.aliases:
            spelling = alias['source']
            if not is_lexical_name(spelling):
                continue
            key = category, name_key(spelling)
            if owners.get(main) and owners.get(key) and owners[main] != owners[key]:
                continue
            add(appendix, key, spelling, alias['translation'])

    label_key = entity_type(character), name_key(who)
    alternatives = {}
    keep_ranges = []
    for key in saved.keys() | appendix.keys():
        if len(owners.get(key, ())) > 1:
            continue
        names = saved.get(key, set())
        proposed = appendix.get(key, set()) if key not in protected else set()
        targets = {value for _, value in proposed or names}
        if len(targets) != 1:
            continue
        target, = targets
        if who and key == label_key and (proposed or not speaker_translation
                                        or name_key(speaker_translation) == name_key(who)):
            speaker_translation = target
        count = max((len(_occurrences(source, spelling)) for spelling, _ in names | proposed), default=0)
        if not count or not text:
            continue
        occurrences = _occurrences(text, target)
        keep_ranges.extend((m.start(), m.end()) for m in occurrences)
        for spelling, old in names | proposed:
            for form in (spelling, old) if proposed else (spelling,):
                if form != target:
                    alternatives.setdefault(form, set()).add((key, target, count - len(occurrences)))

    if not alternatives:
        return text, spans, speaker_translation
    keep_ranges.extend((m.start(), m.end()) for m in re.finditer(r'⟦[^⟧]*⟧|\{[^}]*\}', text))
    edits = []
    budget = {}
    for form, matches in sorted(alternatives.items(), key=lambda row: (-len(row[0]), row[0])):
        if len(matches) != 1:
            continue
        (key, target, limit), = matches
        occurrences = [m for m in _occurrences(text, form)
                       if not any(m.start() < end and m.end() > start for start, end in keep_ranges)]
        limit = budget.get(key, limit)
        if 0 < len(occurrences) <= limit:
            for m in occurrences:
                edits.append((m.start(), m.end(), target))
                keep_ranges.append((m.start(), m.end()))
            budget[key] = limit - len(occurrences)
    value, spans = _apply_name_edits(text, spans, edits) if edits else (text, spans)
    return value, spans, speaker_translation
