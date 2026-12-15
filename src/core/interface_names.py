"""Resolve a standalone interface label against the game's name catalogue."""
import re
from unicodedata import name as unicode_name

from renpylens_sdk.aliases import spellings, translated_spelling
from renpylens_sdk.names import name_key
from renpylens_sdk.standard_ui import fixed_ui_translation, official_target_language


_RPGMAKER_ENTITY = re.compile(r'rpgmaker/(actor|map)/([1-9][0-9]*)(/distinct)?')
_NON_LATIN_TARGETS = frozenset(('简体中文', '繁體中文', '日本語', '한국어', 'Русский', 'Українська', 'العربية', 'ไทย'))


def interface_usage(row):
    context = row.get('context_key') or ''
    hint = row.get('disambiguation') or ''
    if context.startswith('rpgmaker/') or hint:
        return (row.get('purpose', ''), context, hint)
    return ()


def entity_evidence(row):
    match = _RPGMAKER_ENTITY.fullmatch(row.get('context_key') or '')
    if not match:
        return None
    role, identifier, distinct = match.groups()
    category = 'person' if role == 'actor' else 'place'
    return category, f'rpgmaker/{role}/{identifier}', bool(distinct)


def usable_name_text(text):
    return bool(text.strip()) and not any(mark in text for mark in '\r\n⟦⟧')


class InterfaceNames:
    def __init__(self, profiles):
        self.by_spelling = {}
        self.by_id = {}
        self.promotions = {}
        for profile in profiles:
            self.by_id[profile['character_id']] = profile
            self.promotions.update(dict.fromkeys(profile.get('variable_ids', ()), profile['character_id']))
            if profile.get('promoted_from'):
                self.promotions[profile['promoted_from']] = profile['character_id']
            for source in {name_key(source) for source in spellings(profile) if source}:
                self.by_spelling.setdefault(source, []).append(profile)

    def candidates(self, row, *, explicit=False):
        if row.get('entry_type') != 'interface' or row.get('number_structure'):
            return []
        evidence = entity_evidence(row)
        if (row.get('context_key') or '').startswith('rpgmaker/command/') and not (explicit or row.get('ui_name_ref')):
            return []
        source = row['source']
        key = name_key(source)
        matches = self.by_spelling.get(key, ())
        if evidence:
            category, identity, distinct = evidence
            matches = [profile for profile in matches if profile.get('entity_type') == category]
            exact = [profile for profile in matches if profile['character_id'] == identity]
            matches = exact or ([] if distinct else matches)
        return [self._match(profile, source) for profile in matches]

    @staticmethod
    def _match(profile, source):
        return dict(character_id=profile['character_id'], display_name=profile['display_name'],
                    entity_type=profile.get('entity_type', 'unknown'), revision=profile.get('revision', ''),
                    source=source, translation=translated_spelling(profile, source),
                    is_manual=name_key(source) in profile.get('protected_spellings', ()))

    def association(self, row):
        if row.get('entry_type') != 'interface':
            return {}
        candidates = self.candidates(row)
        flags = dict(candidates=candidates, local=False, conflict=False)
        reference = row.get('ui_name_ref')
        if reference == '':
            return {**flags, 'local': True}
        if reference is not None:
            reference = self.promotions.get(reference, reference)
            confirmed = next((name for name in candidates if name['character_id'] == reference), None)
            if not confirmed and (profile := self.by_id.get(reference)):
                confirmed = self._match(profile, profile['display_name'])
                flags['candidates'] = [*candidates, confirmed]
            return {**flags, 'linked': confirmed} if confirmed else flags
        if len(candidates) != 1:
            return flags
        candidate = candidates[0]
        if not entity_evidence(row) and (
                candidate['entity_type'] == 'unknown' or fixed_ui_translation(
                    row['source'], 'English', row.get('purpose') or 'button_label',
                    row.get('template'), row.get('context_key') or '', row.get('disambiguation') or '')):
            return flags
        if row.get('is_manual') and row['translation'] != candidate['translation']:
            return {**flags, 'conflict': True}
        return {**flags, 'linked': candidate}

    def project(self, row, association=None):
        if row.get('entry_type') != 'interface':
            return row
        info = self.association(row) if association is None else association
        return project_interface_name(row, info)


def project_interface_name(row, info):
    name = info.get('linked')
    if name:
        row = {**row, 'translation': name['translation'], 'is_manual': name['is_manual'],
               'style_spans': []}
    return {**row, 'interface_name': info}


def effective_name(name, source, config):
    if config.get('keep_original_names', False) and name['entity_type'] == 'person':
        return source
    value = name['translation']
    return None if not value or untranslated_name_echo(source, value, name, config) else value


def untranslated_name_echo(source, value, name, config):
    """Recognize a Latin spelling echoed for a person who needs a non-Latin rendering."""
    if (not name or name['entity_type'] != 'person' or name['is_manual']
            or config.get('keep_original_names', False) or not value
            or name_key(value) != name_key(source)
            or official_target_language(config['target_lang']) not in _NON_LATIN_TARGETS):
        return False
    letters = [char for char in source if char.isalpha()]
    return bool(letters) and all(unicode_name(char, '').startswith('LATIN ') for char in letters)
