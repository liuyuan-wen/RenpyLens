"""Collect scoped pack candidates from committed and pending text rows."""
from contextlib import closing
from pathlib import Path
import sqlite3

from cache import TEXT_FIELDS, matches_translation_policy, normalize_text_entry


def collect_render_rows(connection, game, language, graph, policy, hot, deleted, ids=None):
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
                cursor = conn.execute(f"SELECT {TEXT_FIELDS} FROM text_entries "
                    "WHERE game_id=? AND target_lang=? AND "
                    "((entry_type='interface' AND (translation<>'' OR json_extract(metadata,'$.purpose') IS NOT NULL "
                    "OR json_extract(metadata,'$.ui_name_ref') IS NOT NULL)) "
                    "OR (translation<>'' AND entry_type IN ('dialogue','choice') AND "
                    "(json_extract(metadata,'$.render_graph')=? OR (fingerprint<>'' AND json_extract(metadata,'$.node_id')<>'' "
                    "AND coalesce(json_extract(metadata,'$.render_graph'),'')=''))))" + where,
                    (game, language, graph, *(batch or ())))
                for row in cursor:
                    normalized = normalize_text_entry(row)
                    rows[normalized['id']] = normalized
    rows.update(hot)
    fields = ('id','source','translation','entry_type','speaker','speaker_translation','character_id','version','is_manual','updated_at',
              'render_visit','render_graph','render_context','pack_context','node_id','choice_path','position','token_values','display_text',
              'display_prefix','display_suffix','style_spans','typography','purpose','context_key',
              'template','disambiguation','interface_names_checked','render_example','number_structure','ui_name_ref')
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
            if render_graph != graph and not legacy:
                continue
        else:
            continue
        candidate = {name:row[name] for name in fields if name in row}
        if legacy:
            candidate.update(context=row.get('context',[]),fingerprint=row['fingerprint'],
                             screen_text=row.get('screen_text',False))
        result.append(candidate)
    return result


def read_render_rows(database, game, language, graph, policy, hot, deleted):
    uri = Path(database).resolve().as_uri() + '?mode=ro'
    return collect_render_rows(lambda:sqlite3.connect(uri, uri=True, timeout=30),
                               game, language, graph, policy, hot, set(deleted))
