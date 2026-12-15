"""Collect scoped pack candidates from committed and pending text rows."""
from contextlib import closing
from pathlib import Path
import sqlite3

from cache import TEXT_FIELDS, matches_translation_policy, normalize_text_entry
from renpylens_semantics.story_identity import compatible_story_record
from renpylens_sdk.render_payload import read_render_scope


def collect_render_rows(connection, game, language, graph, policy, hot, deleted, ids=None):
    graph, content, translation_policy = read_render_scope(graph)
    if ids is None:
        batches = [None]
    else:
        missing = list(set(ids) - hot.keys() - deleted)
        batches = [missing[index:index+500] for index in range(0, len(missing), 500)]
    rows = {}
    if batches:
        with closing(connection()) as conn:
            for batch in batches:
                where = '' if batch is None else ' AND id IN (' + ','.join('?' for _ in batch) + ')'
                story_filter = ("json_extract(metadata,'$.content_graph')=? AND "
                                "json_extract(metadata,'$.translation_policy')=?") if content else (
                    "json_extract(metadata,'$.render_graph')=? OR (fingerprint<>'' AND json_extract(metadata,'$.node_id')<>'' "
                    "AND coalesce(json_extract(metadata,'$.render_graph'),'')='')")
                cursor = conn.execute(f"SELECT {TEXT_FIELDS} FROM text_entries "
                    "WHERE game_id=? AND target_lang=? AND "
                    "((entry_type='interface' AND (translation<>'' OR json_extract(metadata,'$.purpose') IS NOT NULL "
                    "OR json_extract(metadata,'$.ui_name_ref') IS NOT NULL)) "
                    "OR (translation<>'' AND entry_type IN ('dialogue','choice') AND "
                    "(" + story_filter + ")))" + where,
                    (game, language, *((content, translation_policy) if content else (graph,)), *(batch or ())))
                for row in cursor:
                    normalized = normalize_text_entry(row)
                    rows[normalized['id']] = normalized
    rows.update(hot)
    fields = ('id','source','translation','entry_type','speaker','speaker_translation','character_id','version','is_manual','updated_at',
              'render_visit','render_graph','render_context','pack_context','node_id','choice_path','position','token_values','display_text',
              'display_prefix','display_suffix','style_spans','typography','purpose','context_key',
              'template','disambiguation','interface_names_checked','render_example','number_structure','ui_name_ref',
              'story_scope','story_slot','story_key','story_machine_policy')
    fields += ('location','screen_text','content_graph','translation_policy','render_confirmed','route_context',
               'menu_location','prompt_identity','choice_source','choice_index','menu_id')
    result = []
    for identity, row in rows.items():
        if identity in deleted or not matches_translation_policy(row, policy):
            continue
        if row['entry_type'] == 'interface':
            if not (row.get('purpose') or row.get('translation') or 'ui_name_ref' in row):
                continue
            legacy = False
        elif row['entry_type'] in ('dialogue','choice') and row.get('translation'):
            render_graph = row.get('render_graph')
            legacy = not render_graph and row.get('fingerprint') and row.get('node_id')
            if content:
                # A matching random graph is insufficient when a persistent
                # selector was requested. Apply the same rule to hot rows.
                if row.get('content_graph') != content or row.get('translation_policy') != translation_policy:
                    continue
            elif render_graph != graph and not legacy:
                continue
        else:
            continue
        candidate = {name:row[name] for name in fields if name in row}
        if (content and row['entry_type'] == 'interface'
                and (row.get('content_graph'),row.get('translation_policy')) != (content,translation_policy)):
            # Unknown-policy UI rows can supply their typed identity to the
            # fixed-label resolver, never an unproven historical translation.
            if row.get('is_manual'):
                # Keep the user's value available to the actual visible UI.
                # It acquires current content provenance only when that typed
                # occurrence is confirmed, never merely during compilation.
                candidate['_render_unproven'] = True
            elif not row.get('purpose'):
                continue
            else:
                candidate.update(translation='',is_manual=False)
        # RPG Maker forecasts use the script location instead of a node ID.
        # Preserve their reuse proof for the compiler on hot and SQLite reads.
        if legacy or (content and row['entry_type'] == 'dialogue' and not row.get('render_graph')
                      and row.get('fingerprint')):
            candidate.update(context=row.get('context',[]),fingerprint=row['fingerprint'],
                             screen_text=row.get('screen_text',False))
        result.append(candidate)
    return result


def read_render_rows(database, game, language, graph, policy, hot, deleted):
    uri = Path(database).resolve().as_uri() + '?mode=ro'
    return collect_render_rows(lambda:sqlite3.connect(uri, uri=True, timeout=30),
                               game, language, graph, policy, hot, set(deleted))


def scoped_candidates(rows, graph, story_scope, legacy_policy=None):
    scope = tuple(story_scope)
    result = []
    for row in rows:
        if row.get('story_slot') == 'speaker':
            continue
        recorded = tuple(row.get('story_scope') or ())
        if not recorded or recorded == scope:
            result.append(row)
        elif (scope and legacy_policy and graph == scope[2]
              and compatible_story_record(row, recorded, scope, legacy_policy)):
            # Keep the editable entry ID. Only offer the old rendition at
            # bindings with recorded visit or prefix evidence.
            if any(row.get(key) for key in ('render_visit', 'render_context', 'pack_context')):
                result.append(dict(row, _story_exact=True))
    return result
