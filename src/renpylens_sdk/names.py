"""Shared checks for name metadata returned by models and translation plugins."""
import re
from dataclasses import replace

from .translation_types import NameUpdate

ENTITY_TYPES = ('person', 'place', 'organization', 'object', 'term')
GENDERS = ('male', 'female', 'other')
_NAME_MARKER = re.compile(r'</?names(?:>|\s|$)', re.I)
_NAME_APPENDIX = re.compile(r'<names>\s*(.*?)\s*</names>', re.I | re.S)


def response_has_name_updates(text):
    appendix = _NAME_APPENDIX.search(text)
    return bool(appendix and not re.fullmatch(r'\[\s*\]', appendix[1]))


def translation_body(text, *, source=''):
    """Isolate dialogue from name metadata, including orphaned or unfinished markers."""
    # Literal markup in source text (e.g. an OCR/code sample) remains content.
    if _NAME_MARKER.search(source):
        return text
    body = _NAME_MARKER.split(text, maxsplit=1)[0]
    start = body.rfind('<')
    if start >= 0 and any(marker.startswith(body[start:].lower()) for marker in ('<names>', '</names>')):
        body = body[:start]
    return body


def entity_type(profile):
    """Legacy consumers supplied only personal names; explicit unknown stays provisional."""
    return profile.get('entity_type', 'person')


def protected_gender(profile):
    """Legacy context with an established gender predates machine collection."""
    return profile.get('protected_gender', profile.get('gender', 'unknown') not in ('', 'unknown', None))


def name_profile(profiles, source, proposed_type=None):
    from .aliases import matches as alias_matches
    matches = [p for p in profiles if alias_matches(p,source)]
    if proposed_type:
        exact = [p for p in matches if entity_type(p) == proposed_type]
        matches = exact or [p for p in matches if entity_type(p) == 'unknown']
    return matches[0] if len(matches) == 1 else {}


def update_entity_type(update, known):
    if known.get('protected_entity_type'):
        return entity_type(known)
    return update.entity_type or (entity_type(known) if entity_type(known) != 'unknown' else 'person')


def name_key(name):
    return name.strip().casefold()


def is_lexical_name(value):
    """Non-empty names must contain at least one letter or digit (excludes ???, ..., etc.)."""
    return any(char.isalnum() for char in str(value or ''))


def mentions_name(text, name):
    def word_character(char):
        return char == '_' or char.isdecimal() or char.lower() != char.upper()

    if not name:
        return False
    for match in re.finditer(re.escape(name), text, re.IGNORECASE):
        if match.start() and word_character(name[0]) and word_character(text[match.start() - 1]):
            continue
        if match.end() < len(text) and word_character(name[-1]) and word_character(text[match.end()]):
            continue
        return True
    return False


def checked_name_updates(updates, request, accepted=None):
    """Ignore bad auxiliary metadata without rejecting otherwise valid translations."""
    if not request.extract_names:
        return []
    result, seen = [], set()
    for value in updates:
        if isinstance(value, dict):
            try:
                value = NameUpdate(**value)
            except TypeError:
                continue
        if not isinstance(value, NameUpdate) or type(value.index) is not int:
            continue
        if not 0 <= value.index < len(request.entries):
            continue
        index = value.index
        if value.history_index is not None:
            if request.entity_protocol == 'source-v1':
                continue
            if type(value.history_index) is not int or not 0 <= value.history_index < len(request.history):
                continue
            if accepted is not None:
                if not accepted:
                    continue
                if index not in accepted:
                    index = min(accepted)
            entry = request.history[value.history_index]
        else:
            if accepted is not None and index not in accepted:
                # One parent update may describe aliases on several current lines.
                # Rebind only through another successful entry with matching ownership.
                if value.aliases:
                    for target in sorted(accepted):
                        rebound=checked_name_updates([replace(value,index=target)],request,accepted)
                        if rebound:
                            result.extend(rebound)
                            break
                continue
            entry = request.entries[index]
        if value.kind not in ('speaker', 'mention') or not isinstance(value.source, str):
            continue
        source = value.source.strip()
        if not source or any(token in source for token in ('⟦', '⟧', '\n', '\r')) or not is_lexical_name(source):
            continue
        speaker = str(entry.character.get('speaker') or '')
        from .aliases import checked_aliases, matches as alias_matches, spellings
        try:aliases = checked_aliases(value.aliases)
        except ValueError:continue
        alias_entries=[e for i,e in enumerate(request.entries) if accepted is None or i in accepted]
        aliases=[a for a in aliases if is_lexical_name(a['source']) and any(mentions_name(e.source,a['source']) or
                 name_key(e.character.get('speaker',''))==name_key(a['source']) for e in alias_entries)]
        if value.kind == 'speaker':
            if not speaker or (name_key(source) != name_key(speaker) and not (
                    entry.character.get('display_name') == source and alias_matches(entry.character,speaker))):
                continue
        elif not mentions_name(entry.source, source):
            parent=name_profile(entry.character.get('mentioned_characters',()),source,value.entity_type)
            if not parent or not any(mentions_name(entry.source,name) for name in
                    [*spellings(parent),*[a['source'] for a in aliases]]):
                continue
        if value.note is not None and not isinstance(value.note, str):
            continue
        if value.note_mode not in ('append', 'replace'):
            continue
        if value.entity_type is not None and value.entity_type not in ENTITY_TYPES:
            continue
        if value.kind == 'speaker':
            known = entry.character
        else:
            known = name_profile(entry.character.get('mentioned_characters', ()), source, value.entity_type)
        category = update_entity_type(value, known)
        gender = None
        if (category == 'person' and value.gender in GENDERS and not protected_gender(known)
                and value.gender != known.get('gender')
                and (value.history_index is None or known.get('gender', 'unknown') in ('', 'unknown', None))):
            gender = value.gender
        collect_translation = request.collect_name_translations or category != 'person'
        translation = None
        if collect_translation and value.translation is not None:
            if not isinstance(value.translation, str):
                continue
            translation = value.translation.strip()
        if request.entity_protocol == 'source-v1' and known.get('protected_translation'):
            translation = None
        note = value.note.strip() if value.note is not None else None
        type_changed = value.entity_type is not None and category != entity_type(known)
        # History fills missing translations, and may classify provisional legacy entries.
        if request.entity_protocol != 'source-v1' and collect_translation and value.history_index is not None and not type_changed and (
                (known.get('translated_name') or '').strip() or not translation):
            if not gender:
                continue
            translation, note = None, None
        key = (index if value.history_index is None else None, value.history_index, value.kind, name_key(source), category)
        if key in seen:
            continue
        seen.add(key)
        result.append(NameUpdate(index, value.kind, source, translation, note, value.history_index,
                                 category if value.entity_type is not None or category != 'person' else None, gender, value.note_mode, aliases))
    return result


def checked_batch_name_updates(updates, request, accepted=None):
    """Validate against each target's prefix and deduplicate the same history entity."""
    result, seen = [], set()
    for update in updates:
        index = update.get('index') if isinstance(update, dict) else getattr(update, 'index', None)
        if type(index) is not int or not 0 <= index < len(request.entries):
            continue
        history = request.histories[index] if request.histories is not None else request.history
        for checked in checked_name_updates([update], replace(request, history=history), accepted):
            if checked.history_index is None:
                identity = ('current', checked.index)
            else:
                entry = history[checked.history_index]
                identity = ('history', entry.source, entry.character.get('character_id', ''),
                            entry.character.get('speaker', ''))
            key = (identity, checked.kind, name_key(checked.source), checked.entity_type)
            if key not in seen:
                result.append(checked)
                seen.add(key)
    return result


def character_key(character_id: str, speaker: str) -> str:
    if not speaker:
        return ""
    return str(character_id or "").strip() or "name:" + speaker


def resolve_profile(profiles, name, identity='', category=None):
    from .aliases import matches as alias_matches
    exact_identity = identity and not identity.startswith('name:')
    matches = []
    for profile in profiles:
        if exact_identity and (profile['character_id'] == identity or identity in profile.get('variable_ids', ())):
            return profile
        if alias_matches(profile, name) and (category is None or entity_type(profile) in (category, 'unknown')):
            matches.append(profile)
    if category is not None:
        exact = [p for p in matches if entity_type(p) == category]
        if exact:
            matches = exact
    variables = [p for p in matches if not p['character_id'].startswith('name:')]
    if len(matches)>1 and any(name_key(p['display_name'])!=name_key(name) for p in matches):
        return None
    literal = next((p for p in matches if p['character_id'].startswith('name:')), None)
    if len(variables) == 1 and literal is None:
        return variables[0]
    return literal


def context_label_text(value):
    """Keep displayed metadata from introducing transport prefixes."""
    return " ".join(str(value or "").split()).replace("[", "［").replace("]", "］")


def context_layout(characters):
    label_text = context_label_text
    speakers = [(label_text(c.get("speaker", "")), c) for c in characters]
    profiles = speakers + [
        (label_text(profile.get("display_name", "")), profile)
        for character in characters for profile in character.get("mentioned_characters", [])
    ]
    identities = {}
    for name, character in profiles:
        if name:
            identities.setdefault(name, set()).add(character.get("character_id") or name)

    def character_label(name, character):
        if name and len(identities[name]) > 1:
            return name + " (" + label_text(character.get("character_id") or name) + ")"
        return name

    labels = [character_label(name, character) for name, character in speakers]
    return speakers, profiles, labels, character_label


def saved_name_context(characters, keep_original_names):
    """Apply existing names and notes without discovering or changing records."""
    import json
    label_text = context_label_text
    speakers, profiles, labels, character_label = context_layout(characters)
    saved, seen = [], set()
    for name, character in profiles:
        key = character.get("character_id") or name
        label = character_label(name, character)
        if (not name or (key, label) in seen
                or (not is_lexical_name(name) and not (character.get('protected_translation') or character.get('protected_notes')))):
            continue
        seen.add((key, label))
        category = entity_type(character)
        profile = {'source': name, 'entity_type': category}
        if label != name:
            profile['label'] = label
        protected_fields = ['entity_type'] if character.get('protected_entity_type') else []
        gender = character.get("gender", "unknown")
        if gender and gender != "unknown":
            profile['gender'] = label_text(gender)
        translated_name = str(character.get("translated_name") or "").strip()
        if keep_original_names and category == 'person':
            profile['translation'] = name
        elif translated_name:
            profile['translation'] = translated_name
        if protected_fields:
            profile['protected'] = protected_fields
        notes = character.get('protected_notes', character.get('notes', '')) if category == 'unknown' else character.get('notes', '')
        notes = str(notes or '').strip()
        if notes:
            profile['note'] = notes
        saved.append(profile)
    context = ""
    if saved:
        rows = ',\n'.join(json.dumps(profile, ensure_ascii=False, separators=(',', ':')) for profile in saved)
        context = "\nCharacter context:\nSaved names (reference only):\n<names>\n[" + rows + "]\n</names>"
    return labels, context
