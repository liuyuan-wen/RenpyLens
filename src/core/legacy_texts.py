"""Import v1.x's source-keyed translations into the workbench's archive."""


def import_legacy_texts(connection):
    columns = {row[1] for row in connection.execute("PRAGMA table_info(cache)")}
    if not {'game_id', 'source', 'translation'} <= columns:
        return
    connection.execute("CREATE TABLE IF NOT EXISTS text_migrations (name TEXT PRIMARY KEY)")
    started = connection.execute("INSERT OR IGNORE INTO text_migrations VALUES ('v1-archive')")
    if not started.rowcount:
        return

    def legacy(column, default):
        return f"coalesce({column}, {default})" if column in columns else default

    manual = legacy('is_manual', '0')
    entry_type = legacy('entry_type', "'dialogue'")
    speaker = legacy('speaker', "''")
    character = legacy('character_id', "''")
    timestamps = ', '.join(legacy(column, '0') for column in
                           ('created_at', 'updated_at', 'last_seen_at', 'seen_count'))
    # An empty target language is reserved for historical entries. v1.x has no
    # per-entry language or occurrence identity, so neither is inferred here.
    connection.execute(f"""
        INSERT INTO text_entries
            (game_id, id, target_lang, source, translation, entry_type, speaker,
             character_id, is_manual, created_at, updated_at, last_seen_at, seen_count)
        SELECT coalesce(nullif(game_id, ''), 'v1:unassigned'), 'v1:' || rowid, '',
               source, coalesce(translation, ''), {entry_type}, {speaker},
               {character}, {manual}, {timestamps}
        FROM cache WHERE coalesce(translation, '') <> '' OR {manual} <> 0
    """)
