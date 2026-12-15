"""Additive library schema; translation identities remain unchanged."""

TABLES = {
    'library_works', 'library_versions', 'play_sessions', 'play_days',
    'reading_state', 'reading_blocks', 'reading_seen', 'reading_catalog_size',
}


def ready(conn):
    tables = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    indexes = {row[0] for row in conn.execute("SELECT name FROM sqlite_master WHERE type='index'")}
    return TABLES <= tables and {'library_versions_work', 'play_sessions_game', 'reading_blocks_identity', 'game_media_url', 'game_media_thumbnail_url', 'text_entries_scope_page'} <= indexes


def migrate(conn):
    statements = (
        "CREATE INDEX IF NOT EXISTS game_media_url ON game_media(json_extract(data,'$.url'))",
        "CREATE INDEX IF NOT EXISTS game_media_thumbnail_url ON game_media(json_extract(data,'$.thumbnail_url'))",
        "CREATE INDEX IF NOT EXISTS text_entries_scope_page ON text_entries(game_id,target_lang,last_seen_at DESC,source)",
        "CREATE INDEX IF NOT EXISTS text_entries_scope_type ON text_entries(game_id,target_lang,entry_type)",
        "CREATE TABLE IF NOT EXISTS text_writer_commit (writer_id TEXT PRIMARY KEY, sequence INTEGER NOT NULL)",
        "CREATE TABLE IF NOT EXISTS library_works (work_id TEXT PRIMARY KEY, title TEXT NOT NULL, "
        "favorite INTEGER NOT NULL DEFAULT 0, notes TEXT NOT NULL DEFAULT '', default_game_id TEXT NOT NULL DEFAULT '', "
        "cover_game_id TEXT NOT NULL DEFAULT '', cover_candidate_id TEXT NOT NULL DEFAULT '')",
        "CREATE TABLE IF NOT EXISTS library_versions (game_id TEXT PRIMARY KEY, work_id TEXT NOT NULL, "
        "label TEXT NOT NULL DEFAULT '', removed INTEGER NOT NULL DEFAULT 0, auto_link INTEGER NOT NULL DEFAULT 1, "
        "snapshot TEXT NOT NULL)",
        "CREATE INDEX IF NOT EXISTS library_versions_work ON library_versions(work_id)",
        "CREATE TABLE IF NOT EXISTS play_sessions (id TEXT PRIMARY KEY, game_id TEXT NOT NULL, "
        "started_at REAL NOT NULL, last_at REAL NOT NULL, seconds REAL NOT NULL DEFAULT 0, "
        "ended INTEGER NOT NULL DEFAULT 0, version TEXT NOT NULL DEFAULT '')",
        "CREATE INDEX IF NOT EXISTS play_sessions_game ON play_sessions(game_id,started_at)",
        "CREATE TABLE IF NOT EXISTS play_days (session_id TEXT NOT NULL, day TEXT NOT NULL, seconds REAL NOT NULL, "
        "PRIMARY KEY(session_id,day))",
        "CREATE TABLE IF NOT EXISTS reading_state (game_id TEXT PRIMARY KEY, revision TEXT NOT NULL, "
        "status TEXT NOT NULL, updated_at REAL NOT NULL)",
        "CREATE TABLE IF NOT EXISTS reading_catalog_size (game_id TEXT PRIMARY KEY, revision TEXT NOT NULL, "
        "total INTEGER NOT NULL)",
        "CREATE TABLE IF NOT EXISTS reading_blocks (game_id TEXT NOT NULL, revision TEXT NOT NULL, "
        "block_id TEXT NOT NULL, speaker TEXT NOT NULL, signature TEXT NOT NULL, "
        "PRIMARY KEY(game_id,revision,block_id))",
        "CREATE TABLE IF NOT EXISTS reading_seen (game_id TEXT NOT NULL, revision TEXT NOT NULL, "
        "block_id TEXT NOT NULL, origin TEXT NOT NULL, PRIMARY KEY(game_id,revision,block_id,origin))",
        "CREATE INDEX IF NOT EXISTS reading_blocks_identity ON reading_blocks(game_id,block_id,signature)",
    )
    for sql in statements:
        conn.execute(sql)
