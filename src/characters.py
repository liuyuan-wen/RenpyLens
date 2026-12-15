"""Game-local character identities and editable translation context."""

from collections import defaultdict
from contextlib import closing, contextmanager, nullcontext
from copy import deepcopy
import json
import secrets

from renpylens_sdk.aliases import checked_aliases, spellings, translated_spelling
from renpylens_sdk.contracts import EditConflictError, ServiceError
from renpylens_sdk.entities import entity_context
from renpylens_sdk.names import ENTITY_TYPES, entity_type, mentions_name as _mentions_name, name_key, character_key, resolve_profile as _resolve

_UNSET = object()


class CharacterContextIndex:
    """Match source and localized references against one committed character catalog."""

    def __init__(self, profiles):
        self.profiles = tuple({row['character_id']: row for row in profiles}.values())
        self.identities = {}
        self.aliases = defaultdict(list)
        self.prefixes = defaultdict(list)
        self.spellings = []
        self.reference_spellings = []
        for index, row in enumerate(self.profiles):
            for key in (row['character_id'], *row.get('variable_ids', ())):
                self.identities.setdefault(key, row)
            aliases = tuple(dict.fromkeys(value for value in spellings(row) if value))
            self.spellings.append(aliases)
            references = tuple(dict.fromkeys((*aliases, row.get('translated_name', ''),
                *(alias.get('translation', '') for alias in row.get('aliases', ()) if isinstance(alias, dict)),
                *row.get('observed_name_translations', {}).values())))
            self.reference_spellings.append(tuple(value for value in references if value))
            for key in dict.fromkeys(map(name_key, aliases)):
                self.aliases[key].append(row)
            for prefix in {self._fold(value[:2]) for value in references if value}:
                self.prefixes[prefix].append(index)

    @staticmethod
    def _fold(text):
        # Match Python's Unicode IGNORECASE candidates. The final check uses
        # the SDK's original word-boundary rules and regex semantics.
        return ''.join('i' if char == '\u0131' else char.casefold()[0] for char in text)

    def resolve(self, name, key='', category=None):
        if key and not key.startswith('name:'):
            profile = self.identities.get(key)
            if profile is not None:
                return profile
        return _resolve(self.aliases.get(name_key(name), ()), name, category=category)

    def has_alias(self, name):
        return name_key(name) in self.aliases

    def mentions(self, source, *, translated=False):
        text = self._fold(source)
        possible = set()
        for offset, letter in enumerate(text):
            possible.update(self.prefixes.get(letter, ()))
            possible.update(self.prefixes.get(text[offset:offset + 2], ()))
        for index in sorted(possible):
            names = self.reference_spellings if translated else self.spellings
            if any(_mentions_name(source, alias) for alias in names[index]):
                yield self.profiles[index]

    def references(self, texts, profiles):
        """Follow names in the serialized reference fields until identities stop growing."""
        found = {row['character_id']:row for row in profiles}
        pending = [*texts, json.dumps(entity_context(profiles), ensure_ascii=False)]
        for text in pending:
            for row in self.mentions(text, translated=True):
                chosen = self.resolve(row['display_name'], category=entity_type(row))
                if chosen is not None and chosen['character_id'] not in found:
                    found[chosen['character_id']] = chosen
                    pending.append(json.dumps(entity_context([chosen]), ensure_ascii=False))
        return list(found.values())


_CHARACTER_CONTEXT_FIELDS = frozenset({
    'character_id', 'display_name', 'translated_name', 'gender', 'notes',
    'game_id', 'created_at', 'updated_at', 'speaker', 'entry_type',
    'mentioned_characters', 'screen_text', 'protected_notes', 'machine_notes',
    'promoted_from', 'entity_type', 'protected_entity_type', 'protected_gender',
    'protected_translation', 'protected_spellings', 'manual_notes', 'auto_notes',
    'aliases', 'revision', 'primary_translation',
})


def _mentioned_profile(profile):
    copied = deepcopy(profile)
    copied.pop('observed_name_translations', None)
    copied.pop('variable_locked', None)
    return copied


def character_context(profiles, items, *, reference_texts=()):
    """Resolve identities and names referenced anywhere in the request's user content."""
    index = profiles if isinstance(profiles, CharacterContextIndex) else CharacterContextIndex(profiles)
    resolve = index.resolve
    result = []
    for item in items:
        speaker = str(item.get("who") or item.get("speaker") or "").strip()
        key = character_key(item.get("character_id", ""), speaker)
        profile = resolve(speaker, key, 'person') if speaker else None
        base = {k: deepcopy(v) for k, v in (profile or {}).items() if k in _CHARACTER_CONTEXT_FIELDS}
        context = {**base, "character_id": (profile or {}).get('character_id', key), "speaker": speaker,
                   "entry_type": item.get("entry_type", "dialogue")}
        if profile and name_key(speaker) != name_key(profile['display_name']):
            context['primary_translation']=profile.get('translated_name','')
            context['translated_name']=translated_spelling(profile,speaker)
        source = str(item.get("source") or item.get("what") or "")
        mentioned = []
        seen_mentioned = []
        if source:
            for candidate in index.mentions(source):
                chosen = resolve(candidate['display_name'], category=entity_type(candidate))
                if chosen is not None and chosen not in seen_mentioned:
                    seen_mentioned.append(chosen)
                    mentioned.append(_mentioned_profile(chosen))
        texts = [*reference_texts, *(str(item.get(field) or '') for field in (
            'source', 'what', 'display_text', 'who', 'speaker', 'translation', 'resolved_translation',
            'template', 'disambiguation', 'context_key', 'purpose')),
            json.dumps(item.get('token_values') or {}, ensure_ascii=False)]
        known = ([profile] if profile else []) + seen_mentioned
        for related in index.references(texts, known):
            if related not in known:
                seen_mentioned.append(related)
                mentioned.append(_mentioned_profile(related))
        if mentioned:
            context["mentioned_characters"] = mentioned
        result.append(context)
    return result


def _merge_character_profiles(primary, variant):
    """Combine compatible saved data, leaving conflicting manual profiles separate."""
    if primary['entity_type'] != variant['entity_type'] or primary['entity_type'] != 'person':
        return None
    fields = ('display_name', 'notes', 'translated_name', 'promoted_from')
    if any(primary[key] and variant[key] and primary[key] != variant[key] for key in fields):
        return None
    if (primary['gender_source'] == variant['gender_source'] == 'manual'
            and primary['gender'] != variant['gender']):
        return None
    legacy = primary['translated_name'] or variant['translated_name']
    translations = deepcopy(primary['name_translations'])
    for language, names in variant['name_translations'].items():
        target = translations.setdefault(language, {})
        for spelling, value in names.items():
            saved = target.get(spelling)
            if saved and value['origin'] == saved['origin'] == 'manual' and value != saved:
                return None
            if not saved or value['origin'] == 'manual':
                target[spelling] = value
    display_name = primary['display_name'] or variant['display_name']
    if legacy and any((value := names.get(name_key(display_name))) and value['value'] != legacy
                      for names in translations.values()):
        return None
    name_source = max((primary['name_source'], variant['name_source']),
                      key=('machine', 'static', 'runtime', 'manual').index)
    gender = variant if variant['gender_source'] == 'manual' or primary['gender'] == 'unknown' else primary
    return dict(
        display_name=display_name, name_source=name_source,
        gender=gender['gender'], gender_source=gender['gender_source'],
        notes=primary['notes'] or variant['notes'],
        auto_notes='\n'.join(dict.fromkeys(
            line for row in (primary, variant) for line in row['auto_notes'].splitlines() if line.strip())),
        translated_name=legacy, name_translations=translations,
        promoted_from=primary['promoted_from'] or variant['promoted_from'],
        entity_type_source='manual' if variant['entity_type_source'] == 'manual' else primary['entity_type_source'],
        aliases=list(dict.fromkeys(primary['aliases'] + variant['aliases'])),
        revision=secrets.token_hex(12), variable_locked=1,
    )


class CharacterRepository:
    """Uses the translation database, independently of translation cache lifetime."""

    def __init__(self, connect, target_language=lambda: None, *, names_policy=None, guard_factory=None,
                 initialize=True, context_reads=None, write_guard=None):
        from renpylens_sdk.automatic_names import NamesPolicy
        self.names_policy = names_policy or NamesPolicy()
        self._guard_factory = guard_factory or (lambda:lambda:nullcontext(True))
        self._write_guard = write_guard if write_guard is not None else nullcontext()
        self._connect = connect
        self._target_language = target_language
        self._context_reads = {} if context_reads is None else context_reads
        if initialize:
            self._init_db()

    def invalidate_context(self, game_id):
        self._context_reads.pop(game_id,None)

    @contextmanager
    def _profile_write(self, conn, game_id):
        try:
            with conn:
                yield
        finally:
            self.invalidate_context(game_id)

    def _context_snapshot(self, game_id):
        # Readers can keep the last committed profile set while a background
        # edit is writing. A concurrent commit discards any older read.
        slot = self._context_reads.setdefault(game_id,[None])
        if slot[0] is not None:
            return slot[0]
        if len(self._context_reads)>8:
            oldest=next(iter(self._context_reads))
            if oldest!=game_id:
                self.invalidate_context(oldest)
        with closing(self._connect()) as conn:
            conn.execute('BEGIN')
            snapshot = self._freeze(conn,game_id)
            snapshot['observed_spellings'] = self._observed_spellings(conn, game_id, snapshot)
            snapshot['by_id'] = {row['character_id']: row for row in snapshot['rows']}
        slot[0] = snapshot
        return snapshot

    @staticmethod
    def _observed_spellings(conn, game_id, snapshot):
        """Recover source spellings for saved translations detached by older edits."""
        missing = {}
        for profile in snapshot['rows']:
            if profile['entity_type'] != 'person':
                continue
            recorded = {key for names in profile['name_translations'].values() for key in names}
            represented = {name_key(source) for source in (profile['display_name'], *profile['aliases'])}
            if detached := recorded - represented:
                missing[profile['character_id']] = detached
        if not missing or not conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type='table' AND name='text_entries'").fetchone():
            return {}
        columns = {row[1] for row in conn.execute('PRAGMA table_info(text_entries)')}
        if not {'game_id', 'entry_type', 'character_id', 'speaker'} <= columns:
            return {}
        observed = {}
        bindings = snapshot['bindings']
        for variable, source in conn.execute(
                "SELECT DISTINCT character_id, speaker FROM text_entries "
                "WHERE game_id=? AND entry_type='dialogue' AND character_id!='' AND speaker!='' "
                "ORDER BY character_id, speaker", (game_id,)):
            identity = bindings.get(variable, variable)
            if identity in missing and name_key(source) in missing[identity]:
                observed.setdefault(identity, []).append(source)
        return observed

    def _init_db(self):
        connect = self._connect
        with closing(connect()) as conn, conn:
            conn.execute('BEGIN IMMEDIATE')
            conn.execute(
                "CREATE TABLE IF NOT EXISTS characters ("
                "game_id TEXT NOT NULL, character_id TEXT NOT NULL, "
                "display_name TEXT NOT NULL, gender TEXT NOT NULL DEFAULT 'unknown', "
                "notes TEXT NOT NULL DEFAULT '', PRIMARY KEY (game_id, character_id))"
            )
            columns = {row[1] for row in conn.execute("PRAGMA table_info(characters)")}
            if "name_source" not in columns:
                # Existing profiles were all discovered at runtime.
                conn.execute("ALTER TABLE characters ADD COLUMN name_source TEXT NOT NULL DEFAULT 'runtime'")
            if "translated_name" not in columns:
                conn.execute("ALTER TABLE characters ADD COLUMN translated_name TEXT NOT NULL DEFAULT ''")
            for column, default in (('auto_notes', "''"), ('name_translations', "'{}'"), ('revision', "''"), ('promoted_from', "''"), ('aliases', "'[]'")):
                if column not in columns:
                    conn.execute(f"ALTER TABLE characters ADD COLUMN {column} TEXT NOT NULL DEFAULT {default}")
            if 'entity_type' not in columns:
                conn.execute("ALTER TABLE characters ADD COLUMN entity_type TEXT NOT NULL DEFAULT 'unknown'")
                conn.execute("UPDATE characters SET entity_type='person' WHERE name_source!='machine'")
            if 'entity_type_source' not in columns:
                conn.execute("ALTER TABLE characters ADD COLUMN entity_type_source TEXT NOT NULL DEFAULT ''")
            if 'gender_source' not in columns:
                conn.execute("ALTER TABLE characters ADD COLUMN gender_source TEXT NOT NULL DEFAULT ''")
                conn.execute("UPDATE characters SET gender_source='manual' WHERE gender!='unknown' AND trim(gender)!=''")
            if 'variable_locked' not in columns:
                conn.execute('ALTER TABLE characters ADD COLUMN variable_locked INTEGER NOT NULL DEFAULT 1')
                # A display-name edit can change name_source. Keep the variable's
                # provenance separate, and retain locks on legacy adopted identities.
                conn.execute("UPDATE characters SET variable_locked=0 WHERE name_source='manual' AND promoted_from=''")
            if 'updated_at' not in columns:
                conn.execute('ALTER TABLE characters ADD COLUMN updated_at INTEGER NOT NULL DEFAULT 0')
            # Stamp new profiles and content revisions in the same transaction as the write.
            # Zero preserves unknown dates on profiles from earlier versions.
            stamp = ("UPDATE characters SET updated_at=strftime('%s','now')*1000+substr(strftime('%f','now'),4) "
                     "WHERE game_id=NEW.game_id AND character_id=NEW.character_id;")
            conn.execute('CREATE TRIGGER IF NOT EXISTS character_updated_at_insert AFTER INSERT ON characters '
                         'WHEN NEW.updated_at=0 BEGIN ' + stamp + ' END')
            conn.execute('CREATE TRIGGER IF NOT EXISTS character_updated_at_revision AFTER UPDATE OF revision ON characters '
                         'WHEN NEW.revision IS NOT OLD.revision BEGIN ' + stamp + ' END')
            conn.execute('CREATE TABLE IF NOT EXISTS character_epochs (game_id TEXT PRIMARY KEY, revision TEXT NOT NULL)')
            conn.execute('CREATE TABLE IF NOT EXISTS character_variables ('
                         'game_id TEXT NOT NULL, variable TEXT NOT NULL, profile_id TEXT NOT NULL, '
                         'PRIMARY KEY (game_id, variable))')

    @staticmethod
    def _bindings(conn, game_id):
        return dict(conn.execute('SELECT variable, profile_id FROM character_variables '
                                 'WHERE game_id=? ORDER BY variable', (game_id,)))

    def _sync_bindings(self, conn, game_id, previous, proposed):
        changed = False
        detached = [variable for variable, profile_id in previous.items() if proposed.get(variable) != profile_id]
        if detached:
            conn.executemany('DELETE FROM character_variables WHERE game_id=? AND variable=?',
                             [(game_id, variable) for variable in detached])
            changed = True
        if proposed.items() - previous.items():
            rows = {row['character_id']: row for row in self._rows(conn, game_id)}
            for variable, profile_id in proposed.items():
                if previous.get(variable) == profile_id:
                    continue
                merge = _merge_character_profiles(rows[profile_id], rows[variable])
                if merge is None:
                    continue
                rows[profile_id].update(merge)
                values = [json.dumps(value, ensure_ascii=False) if key in ('name_translations', 'aliases') else value
                          for key, value in merge.items()]
                conn.execute('UPDATE characters SET ' + ','.join(key + '=?' for key in merge)
                             + ' WHERE game_id=? AND character_id=?', (*values, game_id, profile_id))
                conn.execute('INSERT INTO character_variables VALUES (?,?,?)', (game_id, variable, profile_id))
                conn.execute('DELETE FROM characters WHERE game_id=? AND character_id=?', (game_id, variable))
                changed = True
        if changed:
            self._edited(conn, game_id)
        return changed

    @staticmethod
    def _rows(conn, game_id, *, include_edit_metadata=False):
        fields = ('character_id', 'display_name', 'gender', 'notes', 'translated_name',
                  'auto_notes', 'name_translations', 'revision', 'name_source', 'promoted_from',
                  'entity_type', 'entity_type_source', 'gender_source', 'aliases')
        if include_edit_metadata:
            fields += ('variable_locked', 'updated_at')
        rows = conn.execute('SELECT ' + ','.join(fields) + ' FROM characters WHERE game_id=? ORDER BY rowid',
                            (game_id,)).fetchall()
        result = [dict(zip(fields, row)) for row in rows]
        for row in result:
            row['aliases']=json.loads(row['aliases'])
            if row['entity_type'] != 'person':
                row['gender'], row['gender_source'] = 'unknown', ''
            row['translated_name'] = str(row['translated_name'] or '').strip()
            # set_spelling stores an exact empty manual value to clear a
            # legacy translation. Whitespace-only legacy values are not clears.
            row['name_translations'] = {
                language: {name:{**value, 'value':str(value.get('value') or '').strip()} for name, value in names.items()
                           if str(value.get('value') or '').strip()
                           or (value.get('origin') == 'manual' and value.get('value') == '')}
                for language, names in json.loads(row['name_translations']).items()}
            if not (row['notes'] or '').strip():
                row['notes'] = ''
        return result

    @staticmethod
    def _edited(conn, game_id):
        conn.execute('INSERT INTO character_epochs VALUES (?,?) ON CONFLICT(game_id) DO UPDATE SET revision=excluded.revision',
                     (game_id, secrets.token_hex(12)))

    @staticmethod
    def _translation(profile, language, source=None):
        value = profile['name_translations'].get(language or '', {}).get(name_key(source or profile['display_name']))
        return value['value'] if value is not None else ('' if source and name_key(source)!=name_key(profile['display_name']) else profile['translated_name'])

    def _profiles(self, game_id, target_lang=None, *, internal=False):
        with closing(self._connect()) as conn:
            conn.execute('BEGIN')
            rows = self._rows(conn, game_id, include_edit_metadata=not internal)
            bindings = self._bindings(conn, game_id)
        language = self._target_language() if target_lang is None else target_lang
        return self._profile_rows(rows, language, bindings, internal=internal)

    def _profile_rows(self, rows, language, bindings, *, internal=False, observed_spellings=None):
        variables = {}
        for variable, profile_id in bindings.items():
            variables.setdefault(profile_id, [profile_id]).append(variable)
        result = []
        for row in rows:
            item = {key: row[key] for key in ('character_id', 'display_name', 'gender', 'entity_type')}
            spellings = row['aliases']
            observed = (observed_spellings or {}).get(row['character_id'], ())
            if observed:
                spellings = list(spellings)
                known = {name_key(value) for value in spellings}
                for source in observed:
                    key = name_key(source)
                    if key not in known:
                        spellings.append(source)
                        known.add(key)
                item['observed_name_translations'] = {source: self._translation(row, language, source)
                                                      for source in observed}
            item.update(notes='\n'.join(v for v in (row['notes'], row['auto_notes']) if v),
                        translated_name=self._translation(row, language),
                        manual_notes=row['notes'],auto_notes=row['auto_notes'],revision=row['revision'],
                        aliases=[dict(source=alias,translation=self._translation(row,language,alias)) for alias in spellings])
            if row['promoted_from']:
                item['promoted_from'] = row['promoted_from']
            if row['character_id'] in variables:
                item['variable_ids'] = variables[row['character_id']]
            if internal:
                item.update(protected_notes=row['notes'], machine_notes=row['auto_notes'],
                            protected_entity_type=row['entity_type_source'] == 'manual',
                            protected_gender=row['gender_source'] == 'manual')
                saved=row['name_translations'].get(language or '',{}).get(name_key(row['display_name']),{})
                item['protected_translation']=bool(row['translated_name']) or saved.get('origin')=='manual'
                item['protected_spellings'] = [
                    key for key, value in row['name_translations'].get(language or '', {}).items()
                    if value.get('origin') == 'manual']
                if row['translated_name'] and name_key(row['display_name']) not in item['protected_spellings']:
                    item['protected_spellings'].append(name_key(row['display_name']))
            else:
                item['variable_locked'] = bool(row['variable_locked'])
                if row['updated_at']:
                    item['updated_at'] = row['updated_at']
            result.append(item)
        return result

    def import_static(self, game_id, items, *, guard=None):
        for _ in range(3):
            result = self._automatic(game_id, 'import_static', dict(items=items), guard=guard)
            if result is not None:
                return result
        return False

    def observe(self, game_id, items, *, current=False, guard=None):
        self._automatic(game_id, 'observe', dict(items=items, current=current), guard=guard)

    def list(self, game_id, target_lang=None):
        return self._profiles(game_id, target_lang)

    def set_spelling(self, conn, game_id, language, name, translation, *, manual):
        """Update a primary name or alias inside the caller's transaction."""
        if not manual and name['is_manual']:
            raise EditConflictError('The shared name has a manual translation')
        current = next(row for row in self._rows(conn, game_id) if row['character_id'] == name['character_id'])
        key = name_key(name['source'])
        translation = translation.strip()
        if any(mark in translation for mark in ('\n', '\r', '⟦', '⟧')):
            raise ValueError('Invalid name translation')
        translations = current['name_translations']
        names = translations.setdefault(language, {})
        legacy = current['translated_name']
        if translation:
            names[key] = dict(value=translation, origin='manual' if manual else 'machine')
        elif legacy and key == name_key(current['display_name']):
            names[key] = dict(value='', origin='manual')
        else:
            names.pop(key, None)
        conn.execute('UPDATE characters SET name_translations=?, translated_name=?, revision=? '
                     'WHERE game_id=? AND character_id=?',
                     (json.dumps(translations, ensure_ascii=False), legacy, secrets.token_hex(12),
                      game_id, name['character_id']))
        if manual:
            self._edited(conn, game_id)

    def register_interface_profile(self, conn, game_id, identity, source, category, *, manual=False):
        revision = secrets.token_hex(12)
        cursor = conn.execute(
            "INSERT INTO characters (game_id,character_id,display_name,name_source,entity_type,entity_type_source,"
            "revision,variable_locked) VALUES (?,?,?,?,?,?,?,?) ON CONFLICT DO NOTHING",
            (game_id, identity, source, 'manual' if manual else 'static', category,
             '' if manual and category == 'unknown' else 'manual' if manual else 'machine', revision, not manual))
        if manual and cursor.rowcount:
            self._edited(conn, game_id)
        return bool(cursor.rowcount)

    def update(self, game_id, character_id, gender=_UNSET, notes=_UNSET, *, translated_name=_UNSET,
               display_name="", new_character_id="", target_lang=None, entity_type=None, manual_notes=_UNSET,
               auto_notes=_UNSET, aliases=_UNSET, removed_aliases=(), expected_revision=None, aliases_manual=False):
        legacy_notes=notes is not _UNSET
        if legacy_notes and manual_notes is not _UNSET:
            raise ValueError('Use either notes or manual_notes')
        if manual_notes is not _UNSET:
            notes=manual_notes
        alias_updates = None if aliases is _UNSET else checked_aliases(aliases)
        if not isinstance(removed_aliases,(list,tuple)) or any(not isinstance(v,str) for v in removed_aliases):
            raise ValueError('Invalid alias removals')
        auto_notes = None if auto_notes is _UNSET else str(auto_notes or '').strip()
        if entity_type is not None and entity_type not in (*ENTITY_TYPES, 'unknown'):
            raise ValueError('Invalid proper-name type')
        translated_name = None if translated_name is _UNSET else str(translated_name or '').strip()
        notes = None if notes is _UNSET else str(notes or '')
        if notes is not None and not notes.strip():
            notes = ''
        gender = None if gender is _UNSET else gender.strip()
        if gender == '':
            raise ValueError("Character gender cannot be empty")
        display_name = display_name.strip() or None
        requested_id = character_id
        new_character_id = new_character_id.strip() or character_id
        with self._write_guard, closing(self._connect()) as conn, self._profile_write(conn, game_id):
            conn.execute('BEGIN IMMEDIATE')
            rows = self._rows(conn, game_id, include_edit_metadata=True)
            bindings = self._bindings(conn, game_id)
            character_id = bindings.get(character_id, character_id)
            current = next((p for p in rows if p['character_id'] == character_id), None)
            if current is None:
                current = next((p for p in rows if p['promoted_from'] == character_id), None)
            if current is None:
                raise ValueError('Character not found')
            if expected_revision is not None and current['revision'] != expected_revision:
                raise EditConflictError('This character has changed; reload before saving')
            character_id = current['character_id']
            if new_character_id == requested_id:
                new_character_id = character_id
            if current['variable_locked'] and new_character_id != character_id:
                raise EditConflictError('The variable name of an automatically detected entry is read-only')
            if new_character_id in bindings:
                raise EditConflictError('This variable already belongs to a character')
            gender_source = current['gender_source'] if gender is None else ('manual' if gender != 'unknown' else '')
            gender = current['gender'] if gender is None else gender
            if (entity_type or current['entity_type']) != 'person':
                gender, gender_source = 'unknown', ''
            translations = current['name_translations']
            alias_sources={name_key(value):value for value in current['aliases']}
            for alias in removed_aliases:
                key=name_key(alias)
                if key not in alias_sources:continue
                if any(names.get(key,{}).get('origin')=='manual' for names in translations.values()):
                    raise EditConflictError('This alias translation is protected')
                alias_sources.pop(key)
                for names in translations.values():names.pop(key,None)
            for alias in alias_updates or []:
                if name_key(alias['source'])==name_key(display_name or current['display_name']):
                    raise ValueError('An alias must differ from the primary name')
                key=name_key(alias['source']);alias_sources[key]=alias['source']
                names=translations.setdefault(target_lang if target_lang is not None else self._target_language() or '',{})
                if names.get(key,{}).get('origin')=='manual' and not aliases_manual:
                    raise EditConflictError('This alias translation is protected')
                if alias['translation']:names[key]=dict(value=alias['translation'],origin='manual' if aliases_manual else 'machine')
                else:names.pop(key,None)
            if display_name and (entity_type or current['entity_type']) == 'person':
                previous_name = current['display_name']
                previous_key = name_key(previous_name)
                new_key = name_key(display_name)
                if previous_key and previous_key != new_key and (
                        current['name_source'] in ('runtime', 'static') or
                        current['translated_name'] or
                        any(previous_key in names for names in translations.values())):
                    if previous_key not in {name_key(source) for source in removed_aliases}:
                        alias_sources.setdefault(previous_key, previous_name)
                        language = target_lang if target_lang is not None else self._target_language()
                        if language and current['translated_name']:
                            translations.setdefault(language, {}).setdefault(previous_key, {
                                'value': current['translated_name'], 'origin': 'manual'})
                alias_sources.pop(new_key, None)
            legacy_translation = translated_name
            if target_lang is not None and translated_name is not None:
                names = translations.setdefault(target_lang, {})
                source_key = name_key(display_name or current['display_name'])
                if translated_name:
                    names[source_key] = {'value': translated_name, 'origin': 'manual'}
                    legacy_translation = None
                else:
                    names.pop(source_key, None)
                    legacy_translation = ''
            result = conn.execute(
                "UPDATE characters SET name_source=CASE "
                "WHEN COALESCE(?, display_name)!=display_name OR ?!=character_id "
                "THEN 'manual' ELSE name_source END, "
                "character_id=?, display_name=COALESCE(?, display_name), "
                "gender=?, gender_source=?, notes=COALESCE(?, notes), auto_notes=COALESCE(?, CASE WHEN ? IS NULL THEN auto_notes ELSE '' END), "
                "translated_name=COALESCE(?, translated_name), name_translations=?, aliases=?, revision=?, "
                "entity_type=COALESCE(?, entity_type), entity_type_source=CASE WHEN ? IS NULL THEN entity_type_source WHEN ?='unknown' THEN '' ELSE 'manual' END "
                "WHERE game_id=? AND character_id=?",
                (display_name, new_character_id, new_character_id, display_name,
                 gender, gender_source, notes, auto_notes, notes if legacy_notes else None, legacy_translation, json.dumps(translations, ensure_ascii=False), json.dumps(list(alias_sources.values()),ensure_ascii=False),
                 secrets.token_hex(12), entity_type, entity_type, entity_type, game_id, character_id),
            )
            if not result.rowcount:
                raise ValueError("Character not found")
            if new_character_id != character_id and conn.execute(
                    "SELECT 1 FROM sqlite_master WHERE type='table' AND name='text_entries'").fetchone():
                conn.execute("UPDATE text_entries SET metadata=json_set(metadata,'$.ui_name_ref',?) "
                             "WHERE game_id=? AND entry_type='interface' AND json_extract(metadata,'$.ui_name_ref')=?",
                             (new_character_id, game_id, character_id))
            self._edited(conn, game_id)

    def delete(self, game_id, character_id):
        with self._write_guard, closing(self._connect()) as conn, self._profile_write(conn, game_id):
            conn.execute('BEGIN IMMEDIATE')
            rows = self._rows(conn, game_id)
            profile = next((p for p in rows if p['character_id'] == character_id), None)
            profile = profile or next((p for p in rows if p['promoted_from'] == character_id), None)
            if profile:
                conn.execute('DELETE FROM characters WHERE game_id=? AND character_id=?', (game_id, profile['character_id']))
                conn.execute('DELETE FROM character_variables WHERE game_id=? AND profile_id=?',
                             (game_id, profile['character_id']))
            self._edited(conn, game_id)

    def _clear(self, conn, game_id, *, include_manual=False):
        """Clear whole game-local profiles within the caller's text transaction."""
        if include_manual:
            conn.execute('DELETE FROM characters WHERE game_id=?', (game_id,))
        else:
            automatic = []
            for profile in self._rows(conn, game_id):
                manual = (profile['name_source'] == 'manual' or profile['notes'] or profile['translated_name']
                          or profile['gender_source'] == 'manual' or profile['entity_type_source'] == 'manual'
                          or any(value['origin'] == 'manual' for names in profile['name_translations'].values()
                                 for value in names.values()))
                if not manual:
                    automatic.append((game_id, profile['character_id']))
            conn.executemany('DELETE FROM characters WHERE game_id=? AND character_id=?', automatic)
        conn.execute('DELETE FROM character_variables WHERE game_id=? AND profile_id NOT IN '
                     '(SELECT character_id FROM characters WHERE game_id=?)', (game_id, game_id))
        # Even an empty table can have a name request in flight.
        self._edited(conn, game_id)

    def add(self, game_id, character_id, display_name, gender, notes, *, translated_name="", target_lang=None, entity_type='person'):
        """Insert a manual profile without replacing an existing character."""
        translated_name = str(translated_name or '').strip()
        if entity_type not in (*ENTITY_TYPES, 'unknown'):
            raise ValueError('Invalid proper-name type')
        notes = str(notes or '')
        if not notes.strip():
            notes = ''
        gender = gender.strip()
        if not gender:
            raise ValueError("Character gender cannot be empty")
        if entity_type != 'person':
            gender = 'unknown'
        with self._write_guard, closing(self._connect()) as conn, self._profile_write(conn, game_id):
            conn.execute('BEGIN IMMEDIATE')
            if character_id in self._bindings(conn, game_id):
                raise EditConflictError('This variable already belongs to a character')
            inserted = conn.execute(
                "INSERT INTO characters (game_id, character_id, display_name, gender, notes, translated_name, name_source, entity_type, entity_type_source, gender_source, variable_locked) "
                "VALUES (?, ?, ?, ?, ?, ?, 'manual', ?, ?, ?, 0) ON CONFLICT(game_id, character_id) DO NOTHING",
                (game_id, character_id, display_name, gender, notes, translated_name if target_lang is None else '', entity_type,
                 '' if entity_type == 'unknown' else 'manual', '' if gender == 'unknown' else 'manual'),
            )
            if not inserted.rowcount:
                return
            if target_lang is not None and translated_name:
                names = {target_lang: {name_key(display_name): {'value': translated_name, 'origin': 'manual'}}}
                conn.execute("UPDATE characters SET name_translations=? WHERE game_id=? AND character_id=? AND name_translations='{}'",
                             (json.dumps(names, ensure_ascii=False), game_id, character_id))
            self._edited(conn, game_id)

    def _render_context_index(self, snapshot, language):
        catalogs = snapshot.setdefault('catalogs', {})
        catalog = catalogs.get(language)
        if catalog is None:
            profiles = self._profile_rows(snapshot['rows'], language, snapshot['bindings'], internal=True,
                                          observed_spellings=snapshot['observed_spellings'])
            catalog = catalogs.setdefault(language, CharacterContextIndex(profiles))
        return catalog

    def context(self, game_id, items, *, reference_texts=()):
        language = self._target_language()
        snapshot = self._context_snapshot(game_id)
        context = character_context(self._render_context_index(snapshot, language), items,
                                    reference_texts=reference_texts)
        # The observed display name can differ from the repository's latest name.
        for item in context:
            profile = snapshot['by_id'].get(item['character_id'])
            if profile:
                item['translated_name'] = self._translation(profile, language, item['speaker'])
        return context

    def render_profiles(self, game_id):
        snapshot = self._context_snapshot(game_id)
        return list(deepcopy(self._render_context_index(snapshot, self._target_language()).profiles))

    def snapshot(self, game_id):
        provider_generation = self.names_policy.capture()[0]
        snapshot = self._context_snapshot(game_id)
        return {'epoch':snapshot['epoch'], 'provider_generation':provider_generation,
                'versions':{row['character_id']:row['revision'] for row in snapshot['rows']}}

    def apply_machine(self, game_id, target_lang, entries, updates, snapshot, *, collect_name_translations=True, guard=None):
        from dataclasses import asdict
        from renpylens_sdk.names import checked_name_updates
        from renpylens_sdk.translation_types import BatchRequest, TranslationEntry
        request = BatchRequest(tuple(TranslationEntry(**entry) for entry in entries), extract_names=True,
            collect_name_translations=collect_name_translations)
        checked = [asdict(row) for row in checked_name_updates(updates, request)]
        return self._automatic(game_id, 'machine', dict(target_lang=target_lang, entries=entries,
            updates=checked, snapshot=snapshot, collect_name_translations=collect_name_translations), guard=guard)

    def _automatic(self, game_id, operation, params, *, guard=None):
        """Freeze, call optional policy without storage locks, then atomically check and apply."""
        if not game_id or not self.names_policy.available:
            return False
        token = self.names_policy.capture()
        guard = guard or self._guard_factory()
        with guard() as valid:
            if not valid:
                return False
        # The write phase checks both the scope and this exact snapshot again.
        # Taking the read under the write guard blocks realtime cache lookups.
        with closing(self._connect()) as conn:
            conn.execute('BEGIN')
            frozen = self._freeze(conn, game_id)
        expected = params.get('snapshot')
        if expected is not None and (expected['epoch'] != frozen['epoch'] or
                expected.get('provider_generation', token[0]) != token[0]):
            return False
        bindings = frozen['bindings']
        proposed = None
        if operation == 'import_static' and params['items'] and all(
                item.get('store_snapshot') for item in params['items']):
            # Live objects carry no source adjacency evidence. Keep the source
            # scanner's bindings and never recreate a bound variant as a person.
            params = dict(items=[dict(character_id=item['character_id'], who=item['who'])
                                 for item in params['items'] if item['character_id'] not in bindings])
        elif operation == 'import_static' and params['items']:
            # A complete scan can supersede an earlier pairing after script changes.
            proposed = {item['character_id']: item['profile_id'] for item in params['items'] if item.get('profile_id')}
            kept = bindings.items() & proposed.items()
            bound = {variable for variable, _ in kept}
            params = dict(items=[item for item in params['items'] if item['character_id'] not in bound])
        elif operation == 'observe' and bindings:
            params = {**params, 'items': [
                {**item, 'character_id': bindings[item['character_id']]}
                if item.get('character_id') in bindings else item for item in params['items']]}
        plan = self.names_policy.call('machine.plan', dict(operation=operation, rows=frozen['rows'], **params), token=token)
        if plan is None or not (plan['upserts'] or plan['deletes'] or
                                (proposed is not None and proposed != bindings)):
            return False
        # All related identities are one read set. Never apply half an adoption.
        import time
        import sqlite3
        with closing(self._connect()) as conn:
            timeout=conn.execute('PRAGMA busy_timeout').fetchone()[0]
            conn.execute('PRAGMA busy_timeout=0')
            deadline=time.monotonic()+timeout/1000
            while True:
                with guard() as valid, self._write_guard, self.names_policy.guard(token) as current:
                    if not valid or not current:return False
                    try:
                        conn.execute('BEGIN IMMEDIATE')
                    except (sqlite3.OperationalError, ServiceError) as error:
                        busy = (
                            isinstance(error, sqlite3.OperationalError) and (
                                (getattr(error,'sqlite_errorcode',0)&255) in (sqlite3.SQLITE_BUSY,sqlite3.SQLITE_LOCKED)
                                or str(error).lower() in ('database is locked','database table is locked','database schema is locked'))
                            or isinstance(error, ServiceError) and error.code == 'STORAGE_UNAVAILABLE'
                            and any(word in str(error).lower() for word in ('locked','busy','checkpoint')))
                        if not busy or time.monotonic()>=deadline:
                            raise
                    else:
                        with self._profile_write(conn, game_id):
                            if self._freeze(conn, game_id) != frozen:
                                return None if operation == 'import_static' else False
                            changed = self._commit_plan(conn, game_id, frozen['rows'], plan)
                            paired = proposed is not None and self._sync_bindings(conn, game_id, bindings, proposed)
                            return changed or paired
                # Keep the revision guard for the commit, not for the wait
                # for an independent SQLite writer.
                time.sleep(.025)

    def _freeze(self, conn, game_id):
        epoch = conn.execute('SELECT revision FROM character_epochs WHERE game_id=?', (game_id,)).fetchone()
        return dict(epoch=epoch[0] if epoch else '', rows=self._rows(conn, game_id),
                    bindings=self._bindings(conn, game_id))

    @staticmethod
    def _commit_plan(conn, game_id, rows, plan):
        """Validate typed changes and protected data before the first database write."""
        from renpylens_sdk.contracts import validate
        from renpylens_sdk.services_generated import SERVICES
        validate(plan, SERVICES['translation.names']['methods']['machine.plan']['result'],
            SERVICES['translation.names']['$defs'])
        before = {row['character_id']:row for row in rows}
        for row in plan['upserts']:
            row.setdefault('aliases',before.get(row['character_id'],{}).get('aliases',[]))
        upserts = {row['character_id']:row for row in plan['upserts']}
        deleted = set(plan['deletes'])
        if len(upserts) != len(plan['upserts']) or len(deleted) != len(plan['deletes']) or deleted & upserts.keys():
            raise ValueError('Duplicate automatic profile changes')
        destinations = {}
        for key in deleted:
            targets = [row for row in upserts.values() if row['promoted_from'] == key]
            if key not in before or not key.startswith('name:') or len(targets) != 1 or targets[0]['character_id'].startswith('name:'):
                raise ValueError('Invalid profile adoption')
            destinations[key] = targets[0]
        for key, old in before.items():
            new = destinations.get(key, upserts.get(key, old))
            if old['notes'] and new['notes'] != old['notes']:
                raise ValueError('Automatic change would replace protected notes')
            if old['translated_name'] and new['translated_name'] != old['translated_name']:
                raise ValueError('Automatic change would replace protected translation')
            for field in ('entity_type', 'gender'):
                if old[field + '_source'] == 'manual' and (new[field] != old[field] or new[field + '_source'] != 'manual'):
                    raise ValueError('Automatic change would replace a protected field')
            if old['name_source'] == 'manual' and new['display_name'] != old['display_name']:
                raise ValueError('Automatic change would replace a manual identity')
            for language, names in old['name_translations'].items():
                for name, value in names.items():
                    if value['origin'] == 'manual' and new['name_translations'].get(language, {}).get(name) != value:
                        raise ValueError('Automatic change would replace a manual spelling')
        fields = ('display_name','gender','notes','translated_name','auto_notes','name_translations',
            'name_source','promoted_from','entity_type','entity_type_source','gender_source','aliases')
        for key, row in upserts.items():
            values = [json.dumps(row[field], ensure_ascii=False) if field in ('name_translations','aliases') else row[field] for field in fields]
            conn.execute('INSERT INTO characters (game_id,character_id,' + ','.join(fields) + ',revision) VALUES (' +
                ','.join('?' for _ in range(len(fields)+3)) + ') ON CONFLICT(game_id,character_id) DO UPDATE SET ' +
                ','.join(field+'=excluded.'+field for field in (*fields, 'revision')),
                (game_id, key, *values, secrets.token_hex(12)))
        conn.executemany('DELETE FROM characters WHERE game_id=? AND character_id=?', [(game_id,key) for key in deleted])
        return bool(upserts or deleted)
