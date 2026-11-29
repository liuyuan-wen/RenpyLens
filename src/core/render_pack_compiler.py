"""Compile full render projections in an isolated CPU worker."""
from pathlib import Path
from itertools import islice
import json
import subprocess
import sys
import tempfile
import time

from cache import ENTRY_TYPE_CHOICE
from core.dialogue_identity import reuse_fingerprint, visible_entry_id
from characters import character_context
from core.interface_translation import _names_stamp, render_interface_binding, shared_ui_record, shared_ui_rows
from core.interface_names import InterfaceNames, effective_name, interface_usage, untranslated_name_echo
from core.interface_localization import translated_speaker
from renpylens_semantics.render_pack import STABLE, binding_key, numeric_key, story_binding, ui_pack_binding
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
    typed_rows = [row for row in by_id.values() if row.get('purpose') and row['entry_type']=='interface']
    contexts = character_context(profiles, typed_rows) if profiles else [{}] * len(typed_rows)
    names = InterfaceNames(profiles)
    projected = []
    for row in by_id.values():
        if row['entry_type'] != 'interface':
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
    for key in list(pack_by_id):
        if key.startswith('shared-ui:'):
            del pack_by_id[key]
    for row, context in zip(typed_rows, contexts):
        identity = row['id']
        units_by_id.pop(identity, None)
        pack_by_id.pop(identity, None)
        shared = shared_ui_record(game_id, row)
        if not shared:
            continue
        winner = selected.get(shared['id'])
        unit = render_interface_binding(row, game_id, config, context=context, selected=winner, names=names)
        if unit:
            if not winner and not unit['local_fixed'] and shared['id'] in conflicted:
                unit['legacy_only'] = True
            units_by_id[identity] = dict(unit,entry_id=identity,entry_version=row['version'])
            if unit['numeric_template'] and not interface_usage(row):
                template,structure,_=numeric_key(unit['source'])
                pack_by_id[identity]=({**units_by_id[identity],'role':'numeric_ui',
                    'binding':dict(unit['binding'],number_structure=structure),
                    'source':template,'translation':unit['numeric_template']},'')
            if (not interface_usage(row) and not winner and unit['local_fixed'] and
                    not shared.get('number_structure') and unit['translation']!=unit['source']):
                selected[shared['id']] = dict(shared,translation=unit['translation'])
    for identity, row in selected.items():
        unit = dict(role='shared_ui',binding=ui_pack_binding(row['number_structure']),source=row['source'],
                    translation=row['translation'],is_manual=bool(row.get('is_manual')),entry_id=identity,
                    entry_version=row['version'], interface_names_checked=row.get('interface_names_checked'),
                    style_spans=row.get('style_spans',[]) if not row['number_structure'] else [])
        pack_by_id['shared-ui:'+identity] = (unit, '')
    return conflicts


def compile_pack(game_id, config, rows, names, previous=None, changes=(), *, profiles=()):
    by_id, units_by_id, pack_by_id = (dict(part) for part in previous) if previous else ({}, {}, {})
    interfaces_changed = any(by_id.get(identity, {}).get('entry_type')=='interface' for identity in changes)
    for identity in changes:
        by_id.pop(identity, None)
        units_by_id.pop(identity, None)
        pack_by_id.pop(identity, None)
    for row in rows:
        if row['entry_type']=='interface':
            by_id[row['id']]=row
            interfaces_changed = True
            continue
        role='choice' if row['entry_type']==ENTRY_TYPE_CHOICE else 'dialogue'
        path=row.get('choice_path') or []
        binding=({'node_id':row.get('node_id','')} if role=='dialogue' else
                 {'menu_id':path[-1][0],'choice_index':path[-1][1]} if path and len(path[-1])==2 else {})
        who, character_id = row.get('speaker',''), row.get('character_id','')
        saved_name = row.get('speaker_translation')
        current_name = names.get((who, character_id), '')
        speaker = dict(source=who, character_id=character_id,
                       translation=translated_speaker(saved_name,who,character_id) or current_name)
        if (binding and next(iter(binding.values()),'') and not row.get('screen_text')
                and (row.get('render_graph') or row.get('is_manual') or row.get('fingerprint')==reuse_fingerprint(
                    row,row.get('context') or [],config))):
            unit=dict(role=role,binding=story_binding(role,binding,speaker),speaker=speaker,
                source=display_text(row['source'], row).strip(),
                translation=display_text(row['translation'], row),
                is_manual=bool(row.get('is_manual')),entry_id=row['id'],entry_version=row['version'],
                style_spans=display_alignment(row))
            if unit['source'] and unit['translation']:
                pack_by_id[row['id']]=(unit,row.get('pack_context',''))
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
        row['display_speaker']=speaker['translation']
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
    ui_conflicts = compile_interfaces(game_id, config, by_id, units_by_id, pack_by_id, profiles) if interfaces_changed else []
    indexed=[(identity,unit) for identity,unit in units_by_id.items()]
    indexed.extend((identity,{**unit,'visit':by_id[identity]['render_context']})
                   for identity,unit in units_by_id.items()
                   if unit['role']=='dialogue' and by_id[identity].get('render_context'))
    def key(unit):return (unit['visit'],unit['binding'].get('node_id'),unit['source'])
    legacy_manual={key(unit) for identity,unit in indexed
                   if unit['visit'].startswith('context-v1:') and by_id[identity].get('is_manual')}
    units=[unit for identity,unit in indexed if by_id[identity].get('is_manual') or key(unit) not in legacy_manual]
    groups={}
    for unit, contextual in pack_by_id.values():
        for visit in (STABLE,contextual) if contextual else (STABLE,):
            groups.setdefault((visit,unit['role'],binding_key(unit['binding']),unit['source']),[]).append(unit)
    conflicts=ui_conflicts
    verified=[]
    for (visit,role,binding,source),group in groups.items():
        candidates=[unit for unit in group if unit['is_manual']] or group
        if len({(unit['translation'], unit.get('speaker', {}).get('translation','')) for unit in candidates})!=1:
            conflict=dict(role=role,binding=json.loads(binding),reason='conflicting_translations',
                          candidates=sorted(unit['entry_id'] for unit in candidates))
            conflicts.append(conflict)
            exact=[]
            if visit != STABLE and role in ('dialogue','choice') and not candidates[0]['is_manual']:
                for candidate in candidates:
                    identity = candidate['entry_id']
                    row = by_id.get(identity)
                    if not row or row.get('pack_context') != visit or not row.get('render_graph'):
                        continue
                    index = candidate['binding'].get('choice_index')
                    node = row.get('node_id') or candidate['binding'].get('menu_id')
                    if identity == visible_entry_id(game_id, config['target_lang'], row['render_graph'], node,
                            row.get('speaker',''), row.get('character_id',''), row['source'],
                            row.get('display_text') or row['source'], row.get('token_values',{}), visit, index):
                        exact.append(candidate)
            if len(exact) != 1:
                continue
            candidates=exact
            conflict['resolved_entry']=exact[0]['entry_id']
        unit={**candidates[0],'visit':visit}
        units.append(unit)
        if visit==STABLE and role in ('dialogue','choice'):
            verified.append((role,binding,source))
    return by_id, units_by_id, pack_by_id, units, dict(binding_count=len(groups), conflicts=conflicts), verified


def compile_in_worker(game_id, config, rows, names, profiles=()):
    return run_render_worker('compile', [game_id, config, rows, list(names.items()), profiles])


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
            records = iter(group.items() if isinstance(group, dict) else group)
            for _ in range(0, len(group), _PROJECTION_CHUNK):
                stream.write(encode(list(islice(records, _PROJECTION_CHUNK))) + '\n')


def read_worker_projection(path):
    # Decode bounded records so returning a full projection cannot monopolize
    # the interpreter while a current-page result is waiting to publish.
    groups = [{}, {}, {}, [], {}, []]
    with path.open(encoding='ascii') as stream:
        sizes = json.loads(stream.readline())
        for group, total in zip(groups, sizes, strict=True):
            add = group.update if isinstance(group, dict) else group.extend
            for _ in range(0, total, _PROJECTION_CHUNK):
                add(json.loads(stream.readline()))
            if len(group) != total:
                raise ValueError('Incomplete render worker projection')
        if stream.read(1):
            raise ValueError('Unexpected data after render worker projection')
    return groups


def run_render_worker(operation, data, *, encoded=False):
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
        subprocess.run([*command, str(request), str(result)], check=True, timeout=90,
                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                       creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
        if operation == 'compile':
            started = time.perf_counter()
            projection = read_worker_projection(result)
            if len(data[2])>_PROJECTION_CHUNK:
                from core import logging as journal
                journal.emit('translation','presentation.pack_worker_output',unit_count=len(projection[3]),
                             duration_ms=round((time.perf_counter()-started)*1000,2))
            return projection
        payload = result.read_text(encoding='ascii')
        return payload if encoded else json.loads(payload)


def main(arguments):
    request, result = map(Path, arguments)
    operation, data = json.loads(request.read_text(encoding='ascii'))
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
