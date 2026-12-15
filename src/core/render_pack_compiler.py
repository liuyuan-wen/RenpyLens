"""Compile full render projections in an isolated CPU worker."""
from collections import defaultdict
from collections.abc import Mapping
from contextvars import ContextVar
from pathlib import Path
from itertools import islice
import json
import subprocess
import sys
import tempfile
import time

from cache import ENTRY_TYPE_CHOICE
from core.dialogue_identity import reuse_fingerprint, visible_entry_id, rpgmaker_render_binding, rpgmaker_message_location
from characters import character_context
from core.interface_translation import _names_stamp, render_interface_binding, shared_ui_record, shared_ui_rows
from core.interface_names import InterfaceNames, effective_name, interface_usage, untranslated_name_echo
from core.interface_localization import exact_speaker, speaker_label, ui_name_labels
from renpylens_semantics.render_pack import STABLE, binding_key, mirror_units, numeric_key, story_binding, ui_pack_binding
from renpylens_semantics.ui_bindings import context_visit
from renpylens_sdk.typography import checked_spans, replace_tokens


def pack_settings(config):
    keys = ('source_lang', 'target_lang', 'history_count', 'entity_protocol',
            'keep_original_names', 'batch_prompt', 'auto_collect_names')
    return {key: config[key] for key in keys if key in config}


def display_text(text, row):
    value = str(text or "")
    for token, replacement in row.get('token_values', {}).items():
        value = value.replace(str(token), str(replacement if replacement is not None else ""))
    return row.get('display_prefix', '') + value + row.get('display_suffix', '') if value else value


def display_alignment(row):
    def source_range(span):
        value=span.get('source_range')
        return (isinstance(value,(list,tuple)) and len(value)==2 and
                all(type(position) is int for position in value) and 0<=value[0]<value[1]<=len(row['source']))
    spans = [span for span in checked_spans(row['translation'],row.get('style_spans',())) if source_range(span)]
    if not spans:
        return []
    values = row.get('token_values',{})
    prefix, suffix = row.get('display_prefix',''), row.get('display_suffix','')
    _, target = replace_tokens(row['translation'],spans,values,prefix=prefix,suffix=suffix)
    _, source = replace_tokens(row['source'],
        [dict(start=span['source_range'][0],end=span['source_range'][1]) for span in spans],
        values,prefix=prefix,suffix=suffix)
    if len(source)!=len(target):
        return []
    # The provider may reorder the styled runs.
    source_by_range = dict(zip(sorted({tuple(span['source_range']) for span in spans}),
                               [(span['start'],span['end']) for span in source]))
    return [dict(span,source_range=list(source_by_range[tuple(span['source_range'])])) for span in target]


def compile_interfaces(game_id, config, by_id, units_by_id, pack_by_id, profiles):
    typed_rows = [row for _,row in sorted(by_id.items()) if row.get('purpose') and row['entry_type']=='interface']
    contexts = character_context(profiles, typed_rows) if profiles else [{}] * len(typed_rows)
    names = InterfaceNames(profiles)
    labels = ui_name_labels(config, profiles)
    projected = []
    for row in by_id.values():
        if row['entry_type'] != 'interface':
            continue
        if row.get('_render_unproven'):
            continue
        name = names.association(row).get('linked')
        if name and (value := effective_name(name, row['source'], config)):
            row = dict(row, translation=value, is_manual=name['is_manual'], style_spans=[],
                       interface_names_checked=_names_stamp(config))
        elif not row.get('is_manual') and untranslated_name_echo(row['source'], row['translation'], name, config):
            continue
        projected.append(row)
    selected, conflicts = shared_ui_rows(game_id, projected, config)
    conflicted = {report['binding']['entry_id'] for report in conflicts}
    for row, context in zip(typed_rows, contexts):
        identity = row['id']
        units_by_id.pop(identity, None)
        pack_by_id.pop(identity, None)
        if row.get('_render_unproven'):
            continue
        shared = shared_ui_record(game_id, row)
        if not shared:
            continue
        winner = selected.get(shared['id'])
        unit = render_interface_binding(row, game_id, config, context=context, selected=winner, names=names, labels=labels)
        if unit:
            if not winner and not unit['local_fixed'] and shared['id'] in conflicted:
                unit['legacy_only'] = True
            units_by_id[identity] = dict(unit,entry_id=identity,entry_version=row['version'])
            if unit['numeric_template']:
                template,structure,_=numeric_key(unit['source'])
                from renpylens_semantics.render_pack import valid_numeric_template
                if valid_numeric_template(template, unit['numeric_template'], structure):
                    pack_by_id[identity]=({**units_by_id[identity],'role':'numeric_ui',
                        'binding':dict(unit['binding'],number_structure=list(structure)),
                        'source':template,'translation':unit['numeric_template']},'')
            if (not interface_usage(row) and not winner and unit['local_fixed'] and
                    not shared.get('number_structure') and unit['translation']!=unit['source']):
                selected[shared['id']] = dict(shared,translation=unit['translation'])
    for identity, row in selected.items():
        from renpylens_semantics.render_pack import valid_numeric_template
        if (row['number_structure'] and not row['number_structure'][0].startswith('variable:')
                and not valid_numeric_template(row['source'],row['translation'],row['number_structure'])):
            continue
        unit = dict(role='shared_ui',binding=ui_pack_binding(row['number_structure']),source=row['source'],
                    translation=row['translation'],is_manual=bool(row.get('is_manual')),entry_id=identity,
                    entry_version=row['version'], interface_names_checked=row.get('interface_names_checked'),
                    style_spans=row.get('style_spans',[]) if not row['number_structure'] else [])
        pack_by_id['shared-ui:'+identity] = (unit, '')
    return conflicts


def compile_entries(game_id, config, rows, names):
    by_id, units_by_id, pack_by_id = {}, {}, {}
    for row in rows:
        if row['entry_type']=='interface':
            by_id[row['id']]=row
            continue
        role='choice' if row['entry_type']==ENTRY_TYPE_CHOICE else 'dialogue'
        rpg = (bool(row.get('content_graph')) or rpgmaker_message_location(row.get('location'))
               or rpgmaker_message_location(row.get('menu_location'))
               or str(row.get('node_id','')).startswith('rpgmaker'))
        forecast = False
        if rpg:
            binding = rpgmaker_render_binding(row, role)
            confirmed = (row.get('render_confirmed') is True or
                         'render_confirmed' not in row and bool(row.get('render_graph')))
            # Forecasts have no visit graph. Even a manual translation needs
            # the exact request fingerprint until the slot has been observed.
            forecast = (role == 'dialogue' and 'render_confirmed' not in row
                        and not row.get('render_graph') and all(
                            config.get(key) and row.get(key) == config[key]
                            for key in ('content_graph', 'translation_policy')))
            if binding is None or row.get('screen_text') or not (confirmed or forecast):
                continue
        path=row.get('choice_path') or []
        binding=binding if rpg else ({'node_id':row.get('node_id','')} if role=='dialogue' else
                 {'menu_id':path[-1][0],'choice_index':path[-1][1]} if path and len(path[-1])==2 else {})
        who, character_id = row.get('speaker',''), row.get('character_id','')
        saved_name = row.get('speaker_translation')
        current_name = names.get((who, character_id), '')
        speaker = dict(source=who, character_id=character_id,
                       translation=speaker_label(who, character_id, row.get('manual_speaker'),
                                                 current_name if current_name != who else '', saved_name, current_name))
        if (binding and next(iter(binding.values()),'') and not row.get('screen_text')
                and (row.get('render_graph') or (row.get('is_manual') and not forecast)
                     or row.get('fingerprint') == reuse_fingerprint(row, row.get('context') or [], config))):
            unit=dict(role=role,binding=story_binding(role,binding,speaker),speaker=speaker,
                source=(row.get('display_text') if rpg and row.get('display_text') else display_text(row['source'], row)).strip(),
                translation=display_text(row['translation'], row),
                is_manual=bool(row.get('is_manual')),entry_id=row['id'],entry_version=row['version'],
                style_spans=display_alignment(row))
            if unit['source'] and unit['translation']:
                pack_by_id[row['id']]=(dict(unit, _story_exact=True) if row.get('_story_exact') else unit,
                                       row.get('pack_context',''))
        if rpg:
            # Runtime visits from an earlier guest are never projected onto a
            # new guest. Only the complete stable binding crosses a restart.
            by_id[row['id']] = dict(row, display_speaker=speaker['translation'])
            continue
        if not row.get('render_visit'):
            prefix=row.get('context') or []
            # Legacy rows have no confirmed choice digest. Only bind
            # dialogue with a complete request window and matching policy.
            if (role!='dialogue' or config.get('history_count',8)>8 or len(prefix)!=8 or row.get('screen_text')
                    or row.get('choice_path') or any(item.get('choice_path') for item in prefix)
                    or row['fingerprint']!=reuse_fingerprint(row,prefix,config)):
                continue
            visit=context_visit(dict(aligned=True,entries=prefix))
            if not visit:continue
            row={**row,'render_visit':visit}
        row = dict(row, display_speaker=speaker['translation'])
        by_id[row['id']]=row
        role='choice' if row['entry_type']==ENTRY_TYPE_CHOICE else 'dialogue'
        if role=='dialogue':binding={'node_id':row.get('node_id','')}
        else:
            path=row.get('choice_path') or []
            if not path:continue
            binding={'menu_id':path[-1][0],'choice_index':path[-1][1]}
        if not next(iter(binding.values()),''):continue
        units_by_id[row['id']]=dict(visit=row['render_visit'],role=role,binding=binding,
            source=display_text(row['source'], row).strip(),
            translation=display_text(row['translation'], row),
            speaker=speaker,
            entry_id=row['id'],entry_version=row['version'],style_spans=display_alignment(row))
    return by_id, units_by_id, pack_by_id


class _Buckets(Mapping):
    """Copy only the dictionary shards affected by a published delta."""

    def __init__(self, values=(), *, buckets=None):
        self.buckets = buckets if buckets is not None else tuple({} for _ in range(64))
        if buckets is None:
            for key, value in dict(values).items():
                self.buckets[hash(key) % len(self.buckets)][key] = value

    def __getitem__(self, key):
        return self.buckets[hash(key) % len(self.buckets)][key]

    def __iter__(self):
        for bucket in self.buckets:
            yield from bucket

    def __len__(self):
        return sum(map(len, self.buckets))

    def items(self):
        for bucket in self.buckets:
            yield from bucket.items()

    def values(self):
        for bucket in self.buckets:
            yield from bucket.values()

    def patch(self, removed, added):
        buckets, changed = list(self.buckets), {}
        for key in removed | added.keys():
            index = hash(key) % len(buckets)
            if index not in changed:
                changed[index] = buckets[index] = buckets[index].copy()
            if key in added:
                buckets[index][key] = added[key]
            else:
                buckets[index].pop(key, None)
        return _Buckets(buckets=tuple(buckets))

    def changes(self, previous):
        for current, old in zip(self.buckets, previous.buckets):
            if current is not old:
                yield from (key for key in current.keys() | old.keys()
                            if current.get(key) != old.get(key))


def _ui_groups(game, rows):
    for identity, row in rows.items():
        if row['entry_type'] == 'interface':
            if shared := shared_ui_record(game, row):
                yield shared['id'], identity, row


def _stable_groups(rows):
    for identity, (unit, contextual) in rows.items():
        if unit.get('_story_exact'):
            if contextual:
                yield (contextual, unit['role'], binding_key(unit['binding']), unit['source']), identity, {
                    key:value for key,value in unit.items() if key != '_story_exact'}
        else:
            for visit in (STABLE, contextual) if contextual else (STABLE,):
                yield (visit, unit['role'], binding_key(unit['binding']), unit['source']), identity, unit


def _legacy_groups(by_id, rows):
    for identity, unit in rows.items():
        row = by_id[identity]
        for variant, visit in enumerate((unit['visit'], row.get('render_context'))):
            if not visit or variant and unit['role'] != 'dialogue':
                continue
            key = (visit, unit['binding'].get('node_id', ''), unit['source'])
            yield key, (identity, variant), unit if not variant else dict(unit, visit=visit)


def _page_groups(rows):
    for identity, row in rows.items():
        if row['entry_type'] == 'interface' or not row.get('render_visit'):
            continue
        yield row['render_visit'], (identity, 0), row
        if row.get('render_context'):
            yield row['render_context'], (identity, 1), row


def _index(members):
    result = defaultdict(dict)
    for group, key, value in members:
        result[group][key] = value
    return _Buckets(result)


def _change_groups(index, removed, added):
    edits = {}
    def group(key):
        if key not in edits:
            edits[key] = dict(index.get(key, ()))
        return edits[key]
    for key, member, _ in removed:
        group(key).pop(member, None)
    for key, member, value in added:
        group(key)[member] = value
    return index.patch(set(edits), {key: rows for key, rows in edits.items() if rows}), edits


def arbitrate_binding(game, config, key, group, by_id):
    visit, role, binding, source = key
    members = [group[key] for key in sorted(group)]
    candidates = [unit for unit in members if unit['is_manual']] or members
    conflict = None
    if len({(unit['translation'], unit.get('speaker', {}).get('translation','')) for unit in candidates}) != 1:
        conflict = dict(role=role, binding=json.loads(binding), reason='conflicting_translations',
                        candidates=sorted(unit['entry_id'] for unit in candidates))
        exact = []
        if visit != STABLE and role in ('dialogue','choice') and not candidates[0]['is_manual']:
            for candidate in candidates:
                identity = candidate['entry_id']
                row = by_id.get(identity)
                if not row or row.get('pack_context') != visit or not row.get('render_graph'):
                    continue
                index = candidate['binding'].get('choice_index')
                node = row.get('node_id') or candidate['binding'].get('menu_id')
                if identity == visible_entry_id(game, config['target_lang'], row['render_graph'], node,
                        row.get('speaker',''), row.get('character_id',''), row['source'],
                        row.get('display_text') or row['source'], row.get('token_values',{}), visit, index):
                    exact.append(candidate)
        if len(exact) != 1:
            return None, conflict
        candidates = exact
        conflict['resolved_entry'] = exact[0]['entry_id']
    return dict(candidates[0], visit=visit), conflict


def _legacy_units(key, rows, by_id):
    manual = [(member, unit) for member, unit in rows.items() if by_id[member[0]].get('is_manual')]
    chosen = manual if manual and key[0].startswith('context-v1:') else rows.items()
    return tuple(unit for _, unit in sorted(chosen))


def _wire_members(legacy, winners):
    for groups in (legacy, winners):
        for key, units in groups.items():
            for ordinal, unit in enumerate(units):
                wire_key = unit['visit'], unit['role'], binding_key(unit['binding']), unit['source']
                yield wire_key, (groups is winners, key, ordinal), unit


def _winning_units(winners):
    return {key: (unit,) for key, (unit, _) in winners.items() if unit is not None}


def _wire_group(group, align=None):
    rows = [group[key] for key in sorted(group)]
    return next(iter(mirror_units(align(rows) if align else rows, True).values()))


class RenderProjection:
    """Immutable row and binding indexes retained between scoped revisions."""

    def __init__(self, game, config, tables, *, ui_conflicts=()):
        self.tables = tuple(_Buckets(table) for table in tables)
        by_id, legacy, stable = self.tables
        self.ui = _index(_ui_groups(game, by_id))
        self.legacy = _index(_legacy_groups(by_id, legacy))
        self.stable = _index(_stable_groups(stable))
        self.pages = _index(_page_groups(by_id))
        self.ui_conflicts = _Buckets((row['binding']['entry_id'], row) for row in ui_conflicts)
        self.legacy_units = _Buckets((key, _legacy_units(key, group, by_id))
                                     for key, group in self.legacy.items())
        self.winners = _Buckets((key, arbitrate_binding(game, config, key, group, by_id))
                                for key, group in self.stable.items())
        self.interfaces = _Buckets((key, row) for key, row in by_id.items() if row['entry_type'] == 'interface')
        self.shared_ui = _Buckets((key, unit) for key, (unit, _) in self.winners.items()
                                  if key[1] == 'shared_ui' and unit is not None)
        self.wire_groups = _index(_wire_members(self.legacy_units, _winning_units(self.winners)))
        self.mirror = _Buckets((key, _wire_group(group)) for key, group in self.wire_groups.items())

    def update(self, game, config, rows, names, changes, profiles):
        before_by_id, before_legacy, before_stable = self.tables
        changed = set(changes) | {row['id'] for row in rows}
        if not changed:
            return self
        by_id, legacy, stable = compile_entries(game, config, rows, names)
        old = {key: before_by_id[key] for key in changed if key in before_by_id}
        ui, ui_edits = _change_groups(self.ui, _ui_groups(game, old), _ui_groups(game, by_id))
        affected = changed.copy()
        pack_removed = changed.copy()
        ui_conflicts = {}
        for key, group in ui_edits.items():
            previous = self.ui.get(key, {})
            affected.update(previous)
            affected.update(group)
            pack_removed.update(previous)
            pack_removed.update(group)
            pack_removed.add('shared-ui:' + key)
            local_rows = dict(sorted(group.items()))
            for conflict in compile_interfaces(game, config, local_rows, legacy, stable, profiles):
                ui_conflicts[conflict['binding']['entry_id']] = conflict
        current_by_id = before_by_id.patch(changed, by_id)
        old_legacy = {key: before_legacy[key] for key in affected if key in before_legacy}
        old_stable = {key: before_stable[key] for key in pack_removed if key in before_stable}
        next_legacy, legacy_edits = _change_groups(self.legacy, _legacy_groups(before_by_id, old_legacy),
                                                   _legacy_groups(current_by_id, legacy))
        next_stable, stable_edits = _change_groups(self.stable, _stable_groups(old_stable), _stable_groups(stable))
        next_pages, _ = _change_groups(self.pages, _page_groups(old), _page_groups(by_id))
        result = object.__new__(RenderProjection)
        result.tables = (current_by_id, before_legacy.patch(affected, legacy), before_stable.patch(pack_removed, stable))
        result.ui, result.legacy, result.stable, result.pages = ui, next_legacy, next_stable, next_pages
        result.ui_conflicts = self.ui_conflicts.patch(set(ui_edits), ui_conflicts)
        legacy_units = {
            key: _legacy_units(key, group, current_by_id) for key, group in legacy_edits.items() if group
        }
        winners = {
            key: arbitrate_binding(game, config, key, group, current_by_id)
            for key, group in stable_edits.items() if group
        }
        result.legacy_units = self.legacy_units.patch(set(legacy_edits), legacy_units)
        result.winners = self.winners.patch(set(stable_edits), winners)
        result.interfaces = self.interfaces.patch(changed, {
            key: row for key, row in by_id.items() if row['entry_type'] == 'interface'
        })
        result.shared_ui = self.shared_ui.patch({key for key in stable_edits if key[1] == 'shared_ui'},
            {key: unit for key, (unit, _) in winners.items() if key[1] == 'shared_ui' and unit is not None})
        old_legacy = {key: self.legacy_units[key] for key in legacy_edits if key in self.legacy_units}
        old_winners = {key: self.winners[key] for key in stable_edits if key in self.winners}
        result.wire_groups, wire_edits = _change_groups(self.wire_groups,
            _wire_members(old_legacy, _winning_units(old_winners)),
            _wire_members(legacy_units, _winning_units(winners)))
        result.mirror = self.mirror.patch(set(wire_edits),
            {key: _wire_group(group) for key, group in wire_edits.items() if group})
        return result

    def aligned_mirror(self, align):
        # Alignment only augments shared interface bindings.
        rows = align(self.shared_ui.values())
        replacements = {}
        for row in rows:
            key = row['visit'], row['role'], binding_key(row['binding']), row['source']
            if row is not self.shared_ui[key]:
                replacements[key] = _wire_group(self.wire_groups[key], align)
        return self.mirror.patch(set(), replacements) if replacements else self.mirror

    def verified(self, role, binding, source):
        return self.winners.get((STABLE, role, binding, source), (None, None))[0] is not None

    def export(self):
        units = [unit for key in sorted(self.legacy_units) for unit in self.legacy_units[key]]
        conflicts = [self.ui_conflicts[key] for key in sorted(self.ui_conflicts)]
        verified = []
        for key in sorted(self.winners):
            unit, conflict = self.winners[key]
            if conflict:
                conflicts.append(conflict)
            if unit:
                units.append(unit)
                if key[0] == STABLE and key[1] in ('dialogue','choice'):
                    verified.append(key[1:])
        return units, dict(binding_count=len(self.stable), conflicts=conflicts), verified

    def get(self, visit, default=None):
        group = self.pages.get(visit)
        return group.values() if group else default


def compile_projection(game, config, rows, names, *, profiles=()):
    tables = compile_entries(game, config, rows, names)
    conflicts = compile_interfaces(game, config, *tables, profiles)
    return RenderProjection(game, config, tables, ui_conflicts=conflicts)


def compile_pack(game_id, config, rows, names, previous=None, changes=(), *, profiles=()):
    if previous is None:
        projection = compile_projection(game_id, config, rows, names, profiles=profiles)
    else:
        # Compatibility for callers supplying only the three portable tables.
        by_id, legacy, stable = (dict(table) for table in previous)
        conflicts = compile_interfaces(game_id, config, by_id, legacy, stable, profiles)
        projection = RenderProjection(game_id, config, (by_id, legacy, stable), ui_conflicts=conflicts)
        projection = projection.update(game_id, config, rows, names, changes, profiles)
    return (*projection.tables, *projection.export())


def compile_in_worker(game_id, config, rows, names, profiles=()):
    return run_render_worker('compile', [game_id, config, rows, list(names.items()), profiles])


def speaker_names(config, rows, profiles, *, catalog=None):
    from core.interface_localization import localized_notice_heading
    from characters import CharacterContextIndex
    from renpylens_sdk.names import character_key
    names = {}
    for row in rows:
        who, identity = row.get('speaker', ''), row.get('character_id', '')
        if who and (who, identity) not in names:
            if catalog is None:
                catalog = CharacterContextIndex(profiles)
            profile = catalog.resolve(who, character_key(identity, who), 'person') or {}
            if config.get('keep_original_names', False) and profile.get('entity_type', 'person') == 'person':
                value = who
            else:
                value = exact_speaker(profile, who)
                value = value or localized_notice_heading(who, config.get('target_lang'), profile) or who
            names[who, identity] = value
    return names


_compile_collection = ContextVar('render_worker_compilation', default=None)


def compile_repository(cache, graph, config, profiles, story_scope):
    """Reuse the selected SQLite reader's worker to compile its own snapshot."""
    from core.render_candidates import scoped_candidates
    from core.texts import TextRepository
    from renpylens_sdk.render_payload import render_scope_selector
    selector = render_scope_selector(graph, config.get('content_graph',''), config.get('translation_policy',''))
    collected = []
    token = _compile_collection.set((cache.game_id, cache.target_lang, selector, config, profiles, story_scope, collected))
    try:
        if isinstance(cache, TextRepository) and cache._connection_factory is None:
            rows = cache.render_rows(graph_id=selector, local_worker=True)
        else:
            rows = cache.render_rows(graph_id=selector)
    finally:
        _compile_collection.reset(token)
    if collected:
        return collected[0]
    rows = scoped_candidates(rows, graph, story_scope, config.get('legacy_story_policy'))
    names = speaker_names(config, rows, profiles)
    if graph and rows:
        return compile_in_worker(cache.game_id, config, rows, names, profiles)
    return compile_pack(cache.game_id, config, rows, names, profiles=profiles)


_PROJECTION_CHUNK = 128


def write_worker_request(path, operation, data):
    encode = json.JSONEncoder(ensure_ascii=True, allow_nan=False, separators=(',', ':')).encode
    if operation != 'compile':
        path.write_text(encode([operation, data]), encoding='ascii')
        return
    game, config, rows, names, profiles = data
    # Bound each visit to the GIL while the live request lane is publishing
    # current text. A single json.dumps over thousands of histories can hold
    # it long enough to delay delivery to the game.
    with path.open('w', encoding='ascii') as stream:
        stream.write('["compile",[' + encode(game) + ',' + encode(config) + ',[')
        for offset in range(0, len(rows), _PROJECTION_CHUNK):
            chunk = encode(rows[offset:offset+_PROJECTION_CHUNK])
            stream.write((',' if offset else '') + chunk[1:-1])
        stream.write('],' + encode(names) + ',' + encode(profiles) + ']]')


def write_worker_projection(path, projection):
    encode = json.JSONEncoder(ensure_ascii=True, allow_nan=False, separators=(',', ':')).encode
    with path.open('w', encoding='ascii') as stream:
        stream.write(encode([len(group) for group in projection]) + '\n')
        for group in projection:
            records = iter(group.items() if isinstance(group, Mapping) else group)
            for _ in range(0, len(group), _PROJECTION_CHUNK):
                stream.write(encode(list(islice(records, _PROJECTION_CHUNK))) + '\n')


def read_worker_projection(path):
    # Decode bounded records so returning a full projection cannot monopolize
    # the interpreter while a current-page result is waiting to publish.
    groups = [{}, {}, {}, [], {}, []]
    with path.open(encoding='ascii') as stream:
        sizes = json.loads(stream.readline())
        for group, total in zip(groups, sizes, strict=True):
            add = group.update if isinstance(group, Mapping) else group.extend
            for _ in range(0, total, _PROJECTION_CHUNK):
                add(json.loads(stream.readline()))
            if len(group) != total:
                raise ValueError('Incomplete render worker projection')
        if stream.read(1):
            raise ValueError('Unexpected data after render worker projection')
    return groups


def run_render_worker(operation, data, *, encoded=False):
    compilation = _compile_collection.get()
    if (compilation and operation in ('collect', 'collect_public')
            and tuple(data[1:4]) == compilation[:3]):
        config, profiles, story_scope, parts = compilation[3:]
        parts.append(run_render_worker('collect_compile', [data, config, profiles, story_scope]))
        if encoded:
            from renpylens_sdk.render_payload import encode_render_rows
            return encode_render_rows([])
        return []
    command = [sys.executable]
    if not getattr(sys, 'frozen', False):
        command.append(str(Path(__file__).resolve().parents[1] / 'runtime.py'))
    command.append('--compile-render-pack')
    with tempfile.TemporaryDirectory(prefix='renpylens-compile-') as directory:
        request = Path(directory) / 'input.json'
        result = Path(directory) / 'output.json'
        started = time.perf_counter()
        write_worker_request(request, operation, data)
        if operation=='compile' and len(data[2])>128:
            from core import logging as journal
            journal.emit('translation','presentation.pack_worker_input',row_count=len(data[2]),
                         duration_ms=round((time.perf_counter()-started)*1000,2))
        dispatched = time.monotonic()
        try:
            # Background projection must yield CPU and filesystem scheduling
            # to the foreground game, renderer and library writer on Windows.
            flags = getattr(subprocess, 'CREATE_NO_WINDOW', 0) | getattr(subprocess, 'BELOW_NORMAL_PRIORITY_CLASS', 0)
            subprocess.run([*command, str(request), str(result)], check=True, timeout=90,
                           stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                           creationflags=flags)
        finally:
            elapsed = time.monotonic() - dispatched
            if elapsed >= .05:
                from core import logging as journal
                journal.emit('translation', 'presentation.pack_worker_timing',
                             rpc_exec_ms=round(elapsed*1000))
        if operation in ('compile', 'collect_compile'):
            started = time.perf_counter()
            projection = read_worker_projection(result)
            if len(projection[3])>_PROJECTION_CHUNK:
                from core import logging as journal
                journal.emit('translation','presentation.pack_worker_output',unit_count=len(projection[3]),
                             duration_ms=round((time.perf_counter()-started)*1000,2))
            return projection
        payload = result.read_text(encoding='ascii')
        return payload if encoded else json.loads(payload)


def main(arguments):
    request, result = map(Path, arguments)
    operation, data = json.loads(request.read_text(encoding='ascii'))
    if operation == 'collect_compile':
        from core.render_candidates import read_render_rows, scoped_candidates
        source, config, profiles, story_scope = data
        from renpylens_sdk.render_payload import read_render_scope
        game, graph = source[1], read_render_scope(source[3])[0]
        rows = scoped_candidates(read_render_rows(*source), graph, story_scope, config.get('legacy_story_policy'))
        output = compile_pack(game, config, rows, speaker_names(config, rows, profiles), profiles=profiles)
        write_worker_projection(result, output)
        return 0
    if operation in ('collect','collect_public'):
        from core.render_candidates import read_render_rows
        output = read_render_rows(*data)
        if operation == 'collect_public':
            from core.serialization import public_value
            from renpylens_sdk.render_payload import encode_render_rows
            result.write_text(encode_render_rows(public_value(output)), encoding='ascii')
            return 0
    elif operation == 'compile':
        game_id, config, rows, names, profiles = data
        output = compile_pack(game_id, config, rows, {tuple(key): value for key, value in names}, profiles=profiles)
        write_worker_projection(result, output)
        return 0
    else:
        raise ValueError('Unknown render worker operation')
    result.write_text(json.dumps(output, ensure_ascii=True, allow_nan=False, separators=(',', ':')), encoding='ascii')
    return 0
