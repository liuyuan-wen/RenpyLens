"""One interface request owner shared by native and overlay presentation."""
import threading
import uuid
import re
import json
import time
from dataclasses import asdict,replace
from core import logging as journal
from core.game_submission import game_submission_allowed, submission_paused
from core.interface_localization import localized_file_time, ui_name_labels
from core.interface_names import InterfaceNames, effective_name, interface_usage, untranslated_name_echo

from core.presentation_text import has_interface_text, interface_template, resolve_template
from renpylens_sdk.translation_types import BatchRequest
from request_policy import RequestOptions
from translator import create_translator
from renpylens_sdk.interface_text import normalize_interface_entry, numeric_interface_parts
from renpylens_semantics.render_pack import localize_ui_values, shared_ui_id, shared_ui_key, ui_source, ui_values
from renpylens_semantics.text_markup import translation_ranges
from renpylens_sdk.translation_quality import validate_translation
from renpylens_sdk.standard_ui import fixed_ui_translation, official_target_language
from renpylens_sdk.names import name_key


def _names_stamp(config):
    if not config.get('auto_collect_names',True):
        return None
    if config.get('entity_protocol')=='source-v1':
        return '3:original' if config.get('keep_original_names',False) else '3:translated'
    return '1:original' if config.get('keep_original_names',False) else '1:translated'


def _interface_request_policy(request, config):
    stamp=_names_stamp(config)
    source_entities=config.get('entity_protocol')=='source-v1'
    return replace(request,extract_names=stamp is not None,
                    collect_name_translations=source_entities or not config.get('keep_original_names',False),
                    entity_protocol='source-v1' if source_entities else 'legacy')


def _translate_interface_batch(cache,client,request,rows,config,scope,valid,names_changed,texts_changed,on_ready=None,
                               *, names=None):
    stamp=_names_stamp(config)
    request=_interface_request_policy(request,config)
    persist=request.extract_names and config.get('auto_collect_names',True)
    snapshot=cache.characters.snapshot(cache.game_id) if persist else None
    versions={row['id']:cache.entry_version(row['id']) for row in rows}
    started=time.perf_counter()
    with journal.scope(game_id=scope[0], target_lang=scope[1], generation=scope[2]):
        outcome=client.translate_batch(request)
    values=outcome.translations if submission_paused(outcome.error) else outcome.require_values()
    returned=time.perf_counter()
    checked_stamp=stamp if valid() or not outcome.name_updates else None
    accepted={}
    results = []
    for index, (row, text) in enumerate(zip(rows, values)):
        if not text:
            continue
        if names and name_key(text) == name_key(row['source']):
            name = names.association(cache.get_entry(row['id']) or row).get('linked')
            if untranslated_name_echo(row['source'], text, name, config):
                continue
        result = dict(row, translation=text, style_spans=outcome.style_spans.get(index, []))
        if checked_stamp:
            result['interface_names_checked'] = checked_stamp
        results.append(result)
    committed=cache.accept_machine(results,scope=scope,expected_versions=versions,
        replace_machine=True, create_missing=True,
        on_progress=(lambda event:accepted.update(event.get('accepted',{}))) if on_ready else None)
    journal.emit('translation','translation.interface_committed',count=len(committed),
        request_ms=round((returned-started)*1000),commit_ms=round((time.perf_counter()-returned)*1000),
        game_id=cache.game_id,target_lang=config['target_lang'])
    if accepted and valid():
        on_ready(accepted)
    if committed and valid():
        texts_changed()
    if persist and outcome.name_updates and valid():
        updates=[asdict(update) for update in outcome.name_updates
                 if request.entries[update.index].id in committed]
        if updates and cache.commit_names([asdict(entry) for entry in request.entries],updates,snapshot,
                scope=scope,valid=valid,collect_name_translations=request.collect_name_translations):
            names_changed()


def _interface_contexts(cache, rows):
    return [{**context, **{key:row[key] for key in
             ('entry_type','purpose','context_key','template','disambiguation') if key in row}}
            for row,context in zip(rows,cache.translation_context(cache.game_id,rows))]


def _saved_label(cache, source, config, context=None):
    if context is None:
        context = cache.translation_context(cache.game_id,[dict(source=source,entry_type='interface')])[0]
    from renpylens_sdk.aliases import matches as alias_matches, translated_spelling
    matches = [row for row in context.get('mentioned_characters',())
               if alias_matches(row,source)]
    if len(matches) != 1:
        return None
    profile = matches[0]
    if config.get('keep_original_names',False) and profile.get('entity_type') == 'person':
        return source
    return translated_spelling(profile,source) or None


def interface_id(game_id, source):
    return shared_ui_id(game_id, source)


def typed_interface_id(game_id, entry):
    template, _, structure = numeric_interface_parts(entry['source'])
    identity = [game_id, entry['purpose'], entry['context_key'], entry.get('template', template),
                template, structure, entry.get('disambiguation', '')]
    return uuid.uuid5(uuid.NAMESPACE_URL, 'typed-interface:' + json.dumps(identity, ensure_ascii=False)).hex


def typed_bindings(game_id, entries):
    rows, bindings, keys, examples = {}, [], {}, {}
    observed = time.time_ns()
    for raw in entries:
        entry=normalize_interface_entry(raw)
        source, structure, values = shared_ui_key(entry['source'], entry.get('template'))
        identity = typed_interface_id(game_id, entry) if interface_usage(entry) else shared_ui_id(game_id, source, structure)
        if entry['key'] in keys and keys[entry['key']] != identity:
            raise ValueError('A request key cannot identify different interface entries')
        keys[entry['key']] = identity
        tokens = ui_values(structure,values)
        examples.setdefault(identity, tokens)
        rows.setdefault(identity, dict(id=identity, source=source, fingerprint=identity, entry_type='interface',
            _observation_version=observed,
            screen_text=True, purpose=entry['purpose'], context_key=entry['context_key'],
            template=entry.get('template', source), disambiguation=entry['disambiguation'],
            render_example=entry['source'], number_structure=list(structure),
            typography={'spans':translation_ranges(entry.get('template',source),source)}))
        bindings.append((entry, identity, tokens))
    return rows, bindings, examples


def interface_registrations(rows, bindings, names, lookup, config, resolve, identities):
    from renpylens_semantics.ui_bindings import keycap
    result = {}
    for entry, identity, _ in bindings:
        if (identity not in identities or identity in result or not rows[identity]['source'].strip()
                or not has_interface_text(rows[identity]['source'])
                or keycap(entry['source'],entry)):
            continue
        row = rows[identity]
        saved = lookup(identity)
        if saved and saved['entry_type'] != 'interface':
            continue
        name = names.association(saved or row).get('linked')
        result[identity] = {**row, 'translation': resolve(entry, identity) or '',
                            'expected_name_revision': name['revision'] if name else None,
                            'keep_source_name': bool(name and name['entity_type'] == 'person'
                                and config.get('keep_original_names', False))}
    return list(result.values())


def shared_ui_record(game_id, row):
    """Return the storage identity proved by a saved UI row."""
    source = row['source']
    structure = row.get('number_structure') or ()
    if not row.get('purpose') and not structure and row.get('token_values') and row.get('display_text'):
        concrete=resolve_template(source,row['token_values'])
        if concrete == row['display_text'] and concrete != source:
            # Older UI records predate number_structure. Their observed text
            # proves this one caption, not a dynamic-number template. Restore
            # that exact identity so literal years remain literal on first draw.
            row=dict(row,translation=resolve_template(row['translation'],row['token_values']))
            source=concrete
    if interface_usage(row):
        return dict(row, number_structure=list(structure), legacy_id=row['id'])
    example = row.get('render_example')
    if row.get('purpose'):
        template = re.sub(r'\{#[^{}]*\}', '', row.get('template') or source)
        if example is None:
            example = re.sub(r'(?<!\[)\[[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*\](?!\])', '0', template)
        if row['id'] != shared_ui_id(game_id, source, structure):
            if typed_interface_id(game_id, dict(row, source=example)) != row['id']:
                return None
            canonical, structure, values = shared_ui_key(example, template)
            if source != canonical and source != numeric_interface_parts(example)[0]:
                return None
            if source != canonical and row['translation']:
                # A previous typed record tokenized a number now proved literal.
                _, replacements, _ = numeric_interface_parts(example)
                row = dict(row, translation=resolve_template(row['translation'], replacements))
            source = canonical
    identity = shared_ui_id(game_id, source, structure)
    return dict(row, id=identity, source=source, number_structure=list(structure), legacy_id=row['id'])


def shared_ui_rows(game_id, rows, config):
    groups = {}
    stamp = _names_stamp(config)
    for row in rows:
        if row['entry_type'] != 'interface' or not row['translation'] or interface_usage(row):
            continue
        if not row.get('is_manual') and stamp and row.get('interface_names_checked') != stamp:
            continue
        shared = shared_ui_record(game_id, row)
        if shared and validate_translation(shared['source'], shared['translation']).valid:
            groups.setdefault(shared['id'], []).append(dict(shared,is_manual=bool(row.get('is_manual'))))
    selected, conflicts = {}, []
    for identity, candidates in groups.items():
        manual = [row for row in candidates if row['is_manual']]
        active = [row for row in candidates if row['legacy_id']==identity]
        values = {row['translation'] for row in candidates}
        if manual or active or len(values)==1:
            selected[identity] = max(manual or active or candidates,
                key=lambda row: (row.get('updated_at',0), int(row.get('version') or 0), row['legacy_id']))
        if len(values)>1:
            conflicts.append(dict(role='ui', binding={'entry_id':identity}, reason='shared_ui_candidates',
                candidates=sorted(row['legacy_id'] for row in candidates)))
    return selected, conflicts


def typed_local_value(entry, row, game_id, config, context, lookup, *, legacy=False, names=None):
    from renpylens_semantics.ui_bindings import keycap
    if keycap(entry['source'],entry):
        return entry['source']
    saved = lookup(row['id'])
    usage = interface_usage(row)
    structure = row.get('number_structure') or ()
    if not usage and structure and not structure[0].startswith('variable:'):
        exact = lookup(shared_ui_id(game_id, ui_source(entry['source'])))
        if (exact and exact.get('translation') and exact.get('is_manual')
                and not (saved and saved.get('is_manual'))):
            return exact['translation']
    if legacy and not usage and not (saved and saved['is_manual']):
        old = lookup(typed_interface_id(game_id, entry))
        if old and (saved is None or old['is_manual']):
            saved = shared_ui_record(game_id, old) or saved
    facts = {**row, **(saved or {})}
    related = names.association(facts) if names is not None else {}
    if name := related.get('linked'):
        value = effective_name(name, entry['source'], config)
        if value is not None:
            return value
        if saved and saved.get('translation'):
            if saved.get('is_manual') or not untranslated_name_echo(row['source'], saved['translation'], name, config):
                return saved['translation']
            saved = None
    if saved and (saved['is_manual'] or related.get('local') and saved['translation']):
        return saved['translation']
    fixed = fixed_ui_translation(entry['source'], config['target_lang'], entry['purpose'],
                                 entry.get('template'), entry['context_key'], entry['disambiguation'])
    if fixed is None:
        fixed = localized_file_time(entry, config['target_lang'])
    if fixed is not None and (not usage or (row.get('context_key') or '').startswith('rpgmaker/command/')):
        old = lookup(interface_id(game_id,row['source']))
        if old and old['is_manual'] and old['entry_type']=='interface' and 'ui_name_ref' not in old:
            return old['translation']
    official = entry.get('official_translation')
    if (isinstance(official,dict) and official.get('text')
            and official_target_language(official.get('target_lang')) is not None
            and official_target_language(official.get('target_lang'))==official_target_language(config['target_lang'])):
        return official['text']
    if fixed is not None:
        return fixed
    if not name and not usage and 'ui_name_ref' not in facts:
        label = _saved_label(None,entry['source'],config,context)
        if label is not None:
            return label
    if not has_interface_text(row['source']):
        return row['source']
    stamp=_names_stamp(config)
    if saved and saved['translation'] and (not stamp or saved.get('interface_names_checked')==stamp):
        return saved['translation']
    return None


def translate_typed_interfaces(cache, game, config, entries, valid, batch_service, *, cached_only=False,
                               foreground_pages=(), names_changed=lambda:None,texts_changed=lambda:None,on_ready=None):
    if not valid():
        return {}
    started=time.perf_counter()
    from renpylens_sdk.entities import name_policy_stamp
    cache.name_policy=name_policy_stamp(config)
    if cache.target_lang != config['target_lang']:
        cache.set_target_language(config['target_lang'])
    if cache.game_id != game['cache_id']:
        cache.set_game(game['exe_path'], game_id=game['cache_id'], register=False, preload=False)
    scope = cache.scope_token()
    rows, bindings, examples = typed_bindings(game['cache_id'],entries)
    profiles = cache.characters.render_profiles(game_id=game['cache_id'])
    names = InterfaceNames(profiles)
    labels = ui_name_labels(config, profiles)
    if labels:
        for index, (entry, identity, tokens) in enumerate(bindings):
            if tokens and rows[identity]['number_structure'][0].startswith('variable:'):
                _, structure, items = shared_ui_key(entry['source'], entry.get('template'))
                items = localize_ui_values(entry.get('template'), structure, items, labels)
                bindings[index] = (entry, identity, ui_values(structure, items))
    contexts = dict(zip(rows,_interface_contexts(cache,list(rows.values()))))
    reused = set()
    def value(entry, identity):
        local=typed_local_value(entry,rows[identity],game['cache_id'],config,contexts[identity],cache.get_entry,
                                legacy=True, names=names)
        if local is not None:
            return local
        stamp=_names_stamp(config)
        # A generic current screen already owns these exact visible body
        # lines. Reuse its committed UI result for this frame, while leaving
        # typed identities, manual values and meaning hints independent.
        if entry['purpose'] == 'other_ui' and not interface_usage(entry):
            text = _foreground_interface_value(cache, entry['source'], foreground_pages,name_stamp=stamp)
            if text is not None:
                reused.add(identity)
                return text
        return None

    missing = {}
    for entry, identity, _ in bindings:
        if value(entry, identity) is None:
            missing[identity] = rows[identity]
    if missing and not cached_only and valid() and game_submission_allowed():
        client = create_translator(config['translation_engine'], config,
            options=RequestOptions(batch_service=batch_service, purpose='interface',
                                   priority='foreground' if on_ready else 'background'))
        try:
            pending = list(missing.values())
            for offset in range(0, len(pending), 20):
                if not valid() or not game_submission_allowed():
                    break
                batch = pending[offset:offset+20]
                request = BatchRequest.from_texts([row['source'] for row in batch],
                    source_lang=config['source_lang'], target_lang=config['target_lang'],
                    game_title=game['title'], ids=[row['id'] for row in batch],
                    characters=[contexts[row['id']] for row in batch], token_values=[examples[row['id']] for row in batch],
                    typographies=[row.get('typography',{}) for row in batch],
                    collect_name_translations=False)
                journal.emit('translation','translation.interface_request',count=len(batch),
                    prepare_ms=round((time.perf_counter()-started)*1000),
                    game_id=game['cache_id'],target_lang=config['target_lang'])
                def ready(values):
                    on_ready({entry['key']:resolve_template(values[identity],tokens)
                              for entry,identity,tokens in bindings if identity in values})
                _translate_interface_batch(cache,client,request,batch,config,scope,valid,names_changed,texts_changed,
                    on_ready=ready if on_ready else None,names=names)
        finally:
            client.close()
    if not cached_only and valid():
        # Model admission and ready-label display do not depend on durable
        # registration. Keep local controls editable after the remote results
        # have committed; cache-only consumers never start a writer.
        unseen = [row for row in rows.values()
                  if row['source'].strip() and has_interface_text(row['source'])
                  and cache.get_entry(row['id']) is None]
        registration = interface_registrations(
            rows, bindings, names, cache.get_entry, config, value, {row['id'] for row in unseen} | set(missing))
        if registration:
            changed = cache.register_interfaces(items=registration, scope=scope,
                                                collect_names=config.get('auto_collect_names', True))
            if changed['names']:
                names_changed()
                names = InterfaceNames(cache.characters.render_profiles(game_id=game['cache_id']))
            if changed['texts']:
                texts_changed()
    # Successful work remains cached in its captured language; stale consumers
    # receive no values and cannot reopen a dismissed screen.
    if not valid():
        return {}
    result = {entry['key']:resolve_template(text, tokens) for entry,identity,tokens in bindings
              if (text := value(entry, identity)) is not None}
    journal.emit('translation','translation.interface_resolved',cached_only=cached_only,
        count=len(entries),ready_count=len(result),duration_ms=round((time.perf_counter()-started)*1000),
        game_id=game['cache_id'],target_lang=config['target_lang'])
    if reused:
        journal.emit('translation','translation.interface_reused',count=len(reused),
                     game_id=game['cache_id'],target_lang=config['target_lang'])
    return result


def render_interface_binding(row, game_id, config, *, context=None, selected=None, names=None, labels=None):
    """Export a previously translated concrete caption in its typed context."""
    from renpylens_semantics.ui_bindings import ui_binding
    stamp=_names_stamp(config)
    manual = (selected or row).get('is_manual')
    candidate = selected or row
    cached = candidate['translation'] if manual or not stamp or candidate.get('interface_names_checked')==stamp else ''
    # Old rows contain the engine template. It also proves the concrete value
    # for literal numeric captions when it hashes to the original identity.
    example=row.get('render_example') or row.get('template') or row['source']
    example=re.sub(r'\{#[^{}]*\}', '', example)
    binding=ui_binding(row)
    normalized, values, _structure=numeric_interface_parts(example)
    shared = shared_ui_record(game_id, row)
    if not shared:
        return None
    if shared['id']==row['id']:
        _, structure, items = shared_ui_key(example, binding['template'])
        if labels and structure and structure[0].startswith('variable:'):
            items = localize_ui_values(binding['template'], structure, items, labels)
        values = ui_values(structure,items)
    elif normalized!=row['source'] or typed_interface_id(game_id,dict(binding,source=example))!=row['id']:
        literal=row['source']
        if resolve_template(literal,values)==literal and typed_interface_id(
                game_id,dict(binding,source=literal))==row['id']:
            example,values=literal,{}
        elif not row.get('render_example'):
            # A neutral probe recovers numeric structure from an old template.
            # The original typed ID verifies it without evaluating game code.
            probe=re.sub(r'(?<!\[)\[[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*\](?!\])','0',example,flags=re.ASCII)
            normalized,probe_values,_=numeric_interface_parts(probe)
            if (probe==example or not probe_values or normalized!=literal
                    or typed_interface_id(game_id,dict(binding,source=probe))!=row['id']
                    or any(token not in row['translation'] for token in probe_values)):
                return None
            example,values=probe,probe_values
        else:
            return None
    fixed=(None if manual else fixed_ui_translation(example,config['target_lang'],
        binding['purpose'],binding['template'],binding['context_key'],binding['disambiguation']))
    label = None
    facts = {**row, **(selected or {})}
    info = names.association(facts) if names is not None else {}
    if name := info.get('linked'):
        label = effective_name(name, example, config)
        fixed = None
        manual = name['is_manual']
        if not candidate.get('is_manual') and untranslated_name_echo(example, cached, name, config):
            cached = ''
    if (not name and label is None and not manual and not fixed and not values and not interface_usage(row)
            and 'ui_name_ref' not in facts and context):
        label = _saved_label(None, example, config, context)
    value=fixed or label or resolve_template(cached,values)
    if value and not re.search(r'⟦RL_[^⟧]+⟧',value):
        return dict(visit='ui-v1',role='ui',binding=binding,source=example,translation=value,
                    is_manual=bool(manual),local_fixed=bool(fixed or label is not None),
                    numeric_template=cached if values and not fixed and not any(
                        name.startswith('⟦RL_V_') for name in values) else '')


def interface_record(cache, source, token_values=None):
    return _interface_record(cache.game_id,cache.get_entry,source,token_values)


def _interface_line(game_id, source, token_values):
    template, values, structure = numeric_interface_parts(ui_source(source), token_values)
    legacy = interface_id(game_id, template)
    machine = shared_ui_id(game_id, template, structure)
    return dict(machine_id=machine, legacy_id=legacy, source=template,
                token_values=values, number_structure=structure, fingerprint=machine,
                entry_type='interface', screen_text=True)


def _interface_record(game_id, lookup, source, token_values=None):
    record = _interface_line(game_id, source, token_values)
    machine, legacy = record['machine_id'], record['legacy_id']
    current = lookup(machine)
    prior = lookup(legacy) if machine != legacy else current
    record['id'] = legacy if prior and prior['is_manual'] and not (current and current['is_manual']) else machine
    return record


def _interface_value(cache, row, config=None, context=None, name_stamp=None, *, lookup=None, names=None):
    lookup = lookup if lookup is not None else cache.get_entry
    modern = lookup(row['machine_id'])
    if modern and config is not None and names is not None:
        info = names.association(modern)
        if name := info.get('linked'):
            value = effective_name(name, row['source'], config)
            if value is not None:
                return value
            if not modern['is_manual'] and untranslated_name_echo(row['source'], modern['translation'], name, config):
                return None
            return modern['translation'] or None
        if info.get('local') and modern['translation']:
            return modern['translation']
    if modern and modern['is_manual']:
        return modern['translation']
    legacy = lookup(row['legacy_id'])
    if legacy and legacy['is_manual'] and legacy['entry_type'] == 'interface':
        return legacy['translation']
    if config is not None:
        saved = _saved_label(cache,row['source'],config,context) if not modern or 'ui_name_ref' not in modern else None
        if saved is not None:
            return saved
        name_stamp=_names_stamp(config)
    if name_stamp and modern and modern.get('interface_names_checked') != name_stamp:
        return None
    return modern['translation'] if modern and modern['translation'] else None


def _interface_parts(cache, source, token_values=None):
    return _split_interface_records(cache.game_id,cache.get_entry,source,token_values)


def _split_interface_records(game_id, lookup, source, token_values):
    return [(line, _interface_record(game_id,lookup,line.strip(),token_values) if has_interface_text(line) else None)
            for line in re.split(r'(\r\n|\r|\n)', source)]


def _resolve_interface_parts(cache, parts, *, resolve=True, config=None, contexts=None,name_stamp=None,lookup=None,names=None):
    translated = []
    for line, record in parts:
        if record is None:
            translated.append(line)
            continue
        value = _interface_value(cache, record, config,(contexts or {}).get(record['machine_id']),name_stamp,lookup=lookup,names=names)
        if value is None:
            return None
        if resolve:
            value = resolve_template(value, record['token_values'])
        translated.append(line[:len(line)-len(line.lstrip())] + value + line[len(line.rstrip()):])
    return ''.join(translated)


def _foreground_fragments(source, pages):
    lines = source.strip().splitlines()
    if not lines:
        return
    for page in pages:
        parts = re.split(r'(\r\n|\r|\n)', page['source'])
        tokens = page.get('token_values', {})
        for offset in range(0, len(parts), 2):
            fragment = ''.join(parts[offset:offset+2*len(lines)-1])
            if resolve_template(fragment, tokens).strip().splitlines() == lines:
                # Retain the parent's actual placeholder indices. Retokenizing
                # a later widget would restart numbering and read another ID.
                yield fragment, tokens


def foreground_interface_ids(game_id, bindings, pages):
    """Collect the line identities and prior edit keys for matching controls."""
    ids, edits = set(), set()
    for entry, identity, _ in bindings:
        if entry['purpose'] != 'other_ui' or interface_usage(entry):
            continue
        for fragment, tokens in _foreground_fragments(entry['source'], pages):
            edits.update((identity, typed_interface_id(game_id, entry)))
            for line in fragment.splitlines():
                if has_interface_text(line):
                    row = _interface_line(game_id, line, tokens)
                    ids.update((row['machine_id'], row['legacy_id']))
    return ids, edits


def _foreground_interface_value(cache, source, pages,*,name_stamp=None,game_id=None,lookup=None):
    for fragment, tokens in _foreground_fragments(source, pages):
        records=(_interface_parts(cache,fragment,tokens) if lookup is None else
                 _split_interface_records(game_id,lookup,fragment,tokens))
        value = _resolve_interface_parts(cache,records,name_stamp=name_stamp,lookup=lookup)
        if value is not None:
            return value
    return None


def translate_interfaces(cache, game, config, sources, valid, batch_service, *, token_values=None, resolve=True,
                         entries=None,cached_only=False,names_changed=lambda:None,texts_changed=lambda:None):
    """Share line requests while retaining each prepared entry's real identity."""
    if not valid():
        return {}
    from renpylens_sdk.entities import name_policy_stamp
    cache.name_policy=name_policy_stamp(config)
    if cache.target_lang != config['target_lang']:
        cache.set_target_language(config['target_lang'])
    if cache.game_id != game['cache_id']:
        cache.set_game(game['exe_path'], game_id=game['cache_id'], register=False, preload=False)
    scope = cache.scope_token()
    observed = time.time_ns()
    inputs = (entries if entries is not None else [dict(id=source, source=source,
        token_values=(token_values or {}).get(source, {})) for source in sources])
    bindings, rows = [], {}
    for entry in inputs:
        parts = _interface_parts(cache, entry['source'], entry.get('token_values'))
        for _, record in parts:
            if record is not None:
                rows.setdefault(record['machine_id'], record)
        bindings.append((entry['id'], parts))
    contexts = dict(zip(rows,_interface_contexts(cache,list(rows.values()))))
    names = InterfaceNames(cache.characters.render_profiles(game_id=game['cache_id']))
    unseen = [row for row in rows.values() if cache.get_entry(row['id']) is None]
    if unseen and not cached_only:
        cache.observe_sources([dict(row,_observation_version=observed) for row in unseen], scope=scope)
    missing = [row for row in rows.values()
               if _interface_value(cache, row, config,contexts[row['machine_id']],names=names) is None]
    if missing and not cached_only and valid() and game_submission_allowed():
        client = create_translator(config['translation_engine'], config,
            options=RequestOptions(batch_service=batch_service, purpose='interface', priority='background'))
        try:
            for offset in range(0, len(missing), 20):
                if not valid() or not game_submission_allowed():
                    break
                batch = missing[offset:offset+20]
                request = BatchRequest.from_texts([row['source'] for row in batch],
                    source_lang=config['source_lang'], target_lang=config['target_lang'],
                    game_title=game['title'], ids=[row['id'] for row in batch],
                    characters=[contexts[row['machine_id']] for row in batch],
                    token_values=[row['token_values'] for row in batch], collect_name_translations=False)
                _translate_interface_batch(cache,client,request,batch,config,scope,valid,names_changed,texts_changed,
                                           names=names)
        finally:
            client.close()
    if missing:
        registrations = []
        for row in missing:
            saved = cache.get_entry(row['machine_id'])
            if saved and saved['translation'] and (name := names.association(saved).get('linked')):
                registrations.append({**row, 'translation': saved['translation'], 'expected_name_revision': name['revision'],
                                      'keep_source_name': config.get('keep_original_names', False) and name['entity_type'] == 'person'})
        if registrations and valid():
            changed = cache.register_interfaces(items=registrations, scope=scope,
                                                collect_names=config.get('auto_collect_names', True))
            if changed['names']:
                names_changed()
                names = InterfaceNames(cache.characters.render_profiles(game_id=game['cache_id']))
    return {key:_resolve_interface_parts(cache, parts, resolve=resolve,config=config,contexts=contexts,names=names) or ''
            for key,parts in bindings}


class InterfaceTranslations:
    def __init__(self, cache, *, names_changed=lambda:None,texts_changed=lambda:None):
        self.cache = cache
        self.names_changed=names_changed
        self.texts_changed=texts_changed
        self.lock = threading.Lock()
        self._active_page = None

    def owns_page(self, game_id, config, pages, entries):
        # A non-visible control can arrive while the ordered screen request
        # still owns these lines. Its typed path rechecks after that commit.
        active = self._active_page
        if active is None or active[:3] != (game_id, config['target_lang'], _names_stamp(config)):
            return False
        owned = [page for page in pages if page['source'] in active[3]]
        return any(entry['purpose'] == 'other_ui' and not interface_usage(entry)
                   and any(_foreground_fragments(entry['source'], owned)) for entry in entries)

    def translate(self, game, config, sources, valid, batch_service, *, token_values=None, resolve=True,
                  entries=None,cached_only=False):
        # Both display paths use this owner. A queued caller rechecks the
        # repository after the earlier request has committed its values.
        def execute():
            if not valid():
                return {}
            cache = self.cache.fork(config['target_lang'])
            try:
                return translate_interfaces(cache, game, config, sources, valid, batch_service,
                                            token_values=token_values, resolve=resolve, entries=entries,cached_only=cached_only,
                                            names_changed=self.names_changed,texts_changed=self.texts_changed)
            finally:
                cache.close()
        if cached_only:
            return execute()
        with self.lock:
            if entries is None:
                sources = tuple(sources)
                page_sources = sources
            else:
                entries = tuple(entries)
                page_sources = tuple(entry['source'] for entry in entries)
            self._active_page = game['cache_id'], config['target_lang'], _names_stamp(config), page_sources
            try:
                return execute()
            finally:
                self._active_page = None

    def translate_typed(self, game, config, entries, valid, batch_service, *, cached_only=False,
                        foreground_pages=lambda:(),on_ready=None):
        def execute():
            if not valid():
                return {}
            cache = self.cache.fork(config['target_lang'])
            try:
                return translate_typed_interfaces(cache, game, config, entries, valid, batch_service,
                                                  cached_only=cached_only, foreground_pages=foreground_pages(),names_changed=self.names_changed,texts_changed=self.texts_changed,on_ready=on_ready)
            finally:
                cache.close()
        # The shared lock owns remote requests. Local ready values must not wait
        # for an unrelated page's translator while retaining the same priority.
        if cached_only:
            return execute()
        with self.lock:
            return execute()
