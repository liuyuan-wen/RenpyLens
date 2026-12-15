"""Scope versions committed in the same transaction as their source rows."""
from contextlib import nullcontext

# Cleanups of a few hundred rows also benefit from one revision write per scope.
BULK_DELETE_MIN_ROWS = 128

TEXT_COLUMNS = ('game_id', 'target_lang', 'id', 'source', 'translation', 'entry_type', 'speaker',
                'is_manual', 'character_id', 'fingerprint', 'context', 'metadata', 'updated_at', 'row_version')
CHARACTER_COLUMNS = ('game_id', 'character_id', 'display_name', 'gender', 'notes', 'name_source',
                     'translated_name', 'auto_notes', 'name_translations', 'revision', 'promoted_from',
                     'aliases', 'entity_type', 'entity_type_source', 'gender_source', 'variable_locked')


def render_candidate(row):
    return (f"(({row}.entry_type IN ('dialogue','choice','interface') AND {row}.translation<>'') "
            f"OR ({row}.entry_type='interface' AND (json_extract({row}.metadata,'$.purpose') IS NOT NULL "
            f"OR json_extract({row}.metadata,'$.ui_name_ref') IS NOT NULL)))")


def _triggers(conn, name, table, columns, update, *, eligible=None, events=('INSERT', 'UPDATE', 'DELETE')):
    text = table == 'text_entries'
    owner_changed = 'OLD.game_id IS NOT NEW.game_id'
    if text:
        owner_changed += ' OR OLD.target_lang IS NOT NEW.target_lang'
    changed = ' OR '.join(f'OLD.{column} IS NOT NEW.{column}' for column in columns)
    for event in events:
        trigger = f'{name}_{table}_{event.lower()}'
        conn.execute(f'DROP TRIGGER IF EXISTS {trigger}')
        row = 'OLD' if event == 'DELETE' else 'NEW'
        action = event
        body = update(row, '1')
        condition = ''
        if event == 'UPDATE':
            action += ' OF ' + ','.join(columns)
            condition = f'({changed})'
            body += update('OLD', owner_changed)
        if eligible:
            relevant = eligible(row)
            if event == 'UPDATE':
                relevant = f"({relevant} OR {eligible('OLD')})"
            condition = f'{condition} AND {relevant}' if condition else relevant
        if text and event == 'DELETE':
            guard = ('NOT EXISTS (SELECT 1 FROM text_bulk_delete_scopes '
                     'WHERE game_id=OLD.game_id AND target_lang=OLD.target_lang)')
            condition = f'({condition}) AND {guard}' if condition else guard
        when = f'WHEN {condition} ' if condition else ''
        conn.execute(f'CREATE TRIGGER {trigger} AFTER {action} ON {table} {when}BEGIN {body} END')


def initialize(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS render_pack_source (
        game_id TEXT NOT NULL, target_lang TEXT NOT NULL, revision TEXT NOT NULL,
        PRIMARY KEY (game_id,target_lang))""")
    current = "SELECT 1 FROM render_pack_source WHERE game_id='' AND target_lang=':schema' AND revision='4'"
    if conn.execute(current).fetchone():
        return
    conn.execute('BEGIN IMMEDIATE')
    if conn.execute(current).fetchone():
        return
    conn.execute("""CREATE TABLE IF NOT EXISTS text_bulk_delete_scopes (
        game_id TEXT NOT NULL, target_lang TEXT NOT NULL,
        PRIMARY KEY (game_id,target_lang))""")
    previous = conn.execute("SELECT revision FROM render_pack_source WHERE game_id='' AND target_lang=':schema'").fetchone()
    if previous and previous[0] == '3':
        # The old schema is otherwise complete. Replace only the two DELETE
        # triggers, preserving every historical revision and the global anchor.
        for name in ('text_list_revision', 'render_pack_source'):
            trigger = name + '_text_entries_delete'
            sql = conn.execute("SELECT sql FROM sqlite_master WHERE type='trigger' AND name=?", (trigger,)).fetchone()[0]
            head, body = sql.split('BEGIN', 1)
            guard = ('NOT EXISTS (SELECT 1 FROM text_bulk_delete_scopes '
                     'WHERE game_id=OLD.game_id AND target_lang=OLD.target_lang)')
            head += (' AND ' if ' WHEN ' in head else ' WHEN ') + guard + ' '
            conn.execute('DROP TRIGGER ' + trigger)
            conn.execute(head + 'BEGIN' + body)
        conn.execute("UPDATE render_pack_source SET revision='4' WHERE game_id='' AND target_lang=':schema'")
        return
    conn.execute("""CREATE TABLE IF NOT EXISTS text_list_revision (
        game_id TEXT NOT NULL, target_lang TEXT NOT NULL, revision INTEGER NOT NULL,
        PRIMARY KEY (game_id,target_lang))""")
    conn.execute("""CREATE INDEX IF NOT EXISTS text_manual_story ON text_entries
        (game_id,target_lang,json_extract(metadata,'$.story_scope[2]'),
         json_extract(metadata,'$.story_key'),row_version DESC)
        WHERE is_manual=1 AND json_extract(metadata,'$.story_key') IS NOT NULL""")

    def list_revision(row, where):
        return (f'INSERT INTO text_list_revision SELECT {row}.game_id,{row}.target_lang,1 WHERE {where} '
                'ON CONFLICT(game_id,target_lang) DO UPDATE SET revision=revision+1;')

    _triggers(conn, 'text_list_revision', 'text_entries',
              ('game_id', 'target_lang', 'id', 'source', 'translation', 'entry_type', 'speaker',
               'is_manual', 'character_id', 'metadata', 'updated_at', 'row_version'), list_revision)

    for table, columns in {
        'text_entries': TEXT_COLUMNS,
        'characters': CHARACTER_COLUMNS,
        'character_epochs': ('game_id', 'revision'),
        'character_variables': ('game_id', 'variable', 'profile_id'),
    }.items():
        language = '{row}.target_lang' if table == 'text_entries' else "':'"

        def render_revision(row, where):
            return (f'INSERT INTO render_pack_source SELECT {row}.game_id,{language.format(row=row)},'
                    f'lower(hex(randomblob(16))) WHERE {where} '
                    'ON CONFLICT(game_id,target_lang) DO UPDATE SET revision=excluded.revision;')

        _triggers(conn, 'render_pack_source', table, columns, render_revision,
                  eligible=render_candidate if table == 'text_entries' else None)

    conn.execute("""INSERT OR REPLACE INTO render_pack_source VALUES
        ('','',lower(hex(randomblob(16)))), ('',':schema','4')""")


def delete_texts(conn, game_id, *, delete_translations, delete_manual, measured=lambda _: nullcontext()):
    """Internal bulk delete; the caller owns BEGIN IMMEDIATE and the commit.

    The savepoint also prevents a caught helper failure from committing a guard.
    Ordinary SQL clients keep the equivalent row-trigger behavior.
    """
    if not (delete_translations or delete_manual):
        return 0
    suffix = '' if delete_translations and delete_manual else ' AND is_manual=?'
    params = (game_id,) if not suffix else (game_id, int(delete_manual))
    where = 'game_id=?' + suffix
    with measured('pre_count'):
        # Group on the covering scope index. A correlated EXISTS stops at
        # the first eligible row per language without another storage RPC.
        scopes = conn.execute(f'''
            SELECT target_lang, count(*), EXISTS (
                SELECT 1 FROM text_entries AS candidate
                WHERE candidate.game_id=entries.game_id
                  AND candidate.target_lang=entries.target_lang{suffix}
                  AND {render_candidate('candidate')}
            ) FROM text_entries AS entries WHERE {where} GROUP BY target_lang
        ''', (*params[1:], *params)).fetchall()
    count = sum(row[1] for row in scopes)
    if count < BULK_DELETE_MIN_ROWS:
        with measured('text_delete'):
            cursor = conn.execute('DELETE FROM text_entries WHERE ' + where, params)
            deleted = cursor.rowcount
            cursor.close()
        return deleted
    conn.execute('SAVEPOINT cleanup_bulk_delete').close()
    try:
        with measured('pre_count'):
            keys = [(game_id, row[0]) for row in scopes]
            conn.executemany('INSERT INTO text_bulk_delete_scopes VALUES (?,?)', keys).close()
        with measured('text_delete'):
            cursor = conn.execute('DELETE FROM text_entries WHERE ' + where, params)
            deleted = cursor.rowcount
            cursor.close()
        if deleted != count:
            raise RuntimeError('Bulk deletion changed its frozen scope')
        with measured('revisions'):
            conn.executemany('INSERT INTO text_list_revision VALUES (?,?,?) '
                'ON CONFLICT(game_id,target_lang) DO UPDATE SET revision=revision+excluded.revision',
                [(game_id, row[0], row[1]) for row in scopes]).close()
            conn.executemany('INSERT INTO render_pack_source VALUES (?,?,lower(hex(randomblob(16)))) '
                'ON CONFLICT(game_id,target_lang) DO UPDATE SET revision=excluded.revision',
                [(game_id, row[0]) for row in scopes if row[2]]).close()
            conn.executemany('DELETE FROM text_bulk_delete_scopes WHERE game_id=? AND target_lang=?',
                             keys).close()
        conn.execute('RELEASE cleanup_bulk_delete').close()
        return deleted
    except BaseException:
        conn.execute('ROLLBACK TO cleanup_bulk_delete').close()
        conn.execute('RELEASE cleanup_bulk_delete').close()
        raise


def scope_revision(conn, game_id, target_lang):
    rows = {(row[0], row[1]): row[2] for row in conn.execute(
        "SELECT game_id,target_lang,revision FROM render_pack_source "
        "WHERE (game_id='' AND target_lang='') OR (game_id=? AND target_lang IN (?,':'))",
        (game_id, target_lang)).fetchall()}
    anchor = rows.get(('', ''))
    if anchor:
        return [anchor, rows.get((game_id, target_lang), ''), rows.get((game_id, ':'), '')]
