"""Durable revisions for the inputs of a compiled render pack."""


def initialize(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS render_pack_source (
        game_id TEXT NOT NULL, target_lang TEXT NOT NULL, revision TEXT NOT NULL,
        PRIMARY KEY (game_id,target_lang))""")
    conn.execute("""INSERT OR IGNORE INTO render_pack_source
        VALUES ('','',lower(hex(randomblob(16))))""")
    version = conn.execute("SELECT revision FROM render_pack_source WHERE game_id='' AND target_lang=':schema'").fetchone()
    if version and version[0]=='2':
        return
    inputs = {
        'text_entries': ('game_id,target_lang,source,translation,entry_type,speaker,'
                         'is_manual,character_id,id,fingerprint,context,metadata,row_version'),
        'characters': None,
        'character_epochs': None,
    }
    for table, columns in inputs.items():
        def update(row, where='1'):
            language = f'{row}.target_lang' if table == 'text_entries' else "':'"
            return (f'INSERT INTO render_pack_source SELECT {row}.game_id,{language},lower(hex(randomblob(16))) '
                    f'WHERE {where} '
                    'ON CONFLICT(game_id,target_lang) DO UPDATE SET revision=excluded.revision;')
        for event in ('INSERT','UPDATE','DELETE'):
            action = event + (' OF '+columns if event == 'UPDATE' and columns else '')
            condition = ''
            if table == 'text_entries':
                def eligible(row):
                    return (f"({row}.translation<>'' OR ({row}.entry_type='interface' "
                            f"AND json_extract({row}.metadata,'$.purpose') IS NOT NULL))")
                condition = {
                    'INSERT':f"WHEN {eligible('NEW')} ",
                    'DELETE':f"WHEN {eligible('OLD')} ",
                    'UPDATE':f"WHEN {eligible('OLD')} OR {eligible('NEW')} ",
                }[event]
            body = update('OLD' if event == 'DELETE' else 'NEW')
            if event == 'UPDATE':
                owner_changed = 'OLD.game_id IS NOT NEW.game_id'
                if table == 'text_entries':
                    owner_changed += ' OR OLD.target_lang IS NOT NEW.target_lang'
                body += update('OLD',owner_changed)
            trigger=f'render_pack_source_{table}_{event.lower()}'
            conn.execute(f'DROP TRIGGER IF EXISTS {trigger}')
            conn.execute(f'CREATE TRIGGER {trigger} AFTER {action} ON {table} {condition}BEGIN {body} END')
    conn.execute("UPDATE render_pack_source SET revision=lower(hex(randomblob(16))) WHERE game_id='' AND target_lang=''")
    conn.execute("INSERT OR REPLACE INTO render_pack_source VALUES ('',':schema','2')")
