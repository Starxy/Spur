-- A chat is the researcher's persistent view. One chat can span multiple
-- isolated native sessions, but a session is never shared between chats.
CREATE TABLE IF NOT EXISTS members (
    id TEXT PRIMARY KEY,
    revision INTEGER NOT NULL,
    name TEXT NOT NULL,
    name_key TEXT NOT NULL UNIQUE,
    role TEXT NOT NULL,
    instructions TEXT NOT NULL,
    runtime TEXT NOT NULL CHECK (runtime IN ('codex','agy')),
    model TEXT NOT NULL,
    terminal TEXT NOT NULL CHECK (terminal IN ('off','read','write')),
    color TEXT NOT NULL,
    disabled INTEGER NOT NULL CHECK (disabled IN (0,1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
) STRICT;

CREATE TABLE IF NOT EXISTS materials (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    size INTEGER NOT NULL,
    data BLOB NOT NULL,
    extracted TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (name, sha256)
) STRICT;

CREATE TABLE IF NOT EXISTS chats (
    id TEXT PRIMARY KEY,
    member_id TEXT NOT NULL REFERENCES members,
    title TEXT NOT NULL DEFAULT '',
    revision INTEGER NOT NULL DEFAULT 1,
    session_id TEXT NOT NULL REFERENCES sessions DEFERRABLE INITIALLY DEFERRED,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
) STRICT;

CREATE TABLE IF NOT EXISTS sessions (
    id TEXT PRIMARY KEY,
    chat_id TEXT NOT NULL REFERENCES chats,
    member_json TEXT NOT NULL,
    reason TEXT NOT NULL,
    native_id TEXT UNIQUE,
    identity TEXT,
    actual_model TEXT,
    created_at TEXT NOT NULL
) STRICT;
CREATE INDEX IF NOT EXISTS chat_sessions ON sessions (chat_id);

CREATE TABLE IF NOT EXISTS grants (
    chat_id TEXT NOT NULL REFERENCES chats,
    material_id TEXT NOT NULL REFERENCES materials,
    PRIMARY KEY (chat_id, material_id)
) STRICT;

CREATE TABLE IF NOT EXISTS access_log (
    id INTEGER PRIMARY KEY,
    chat_id TEXT NOT NULL REFERENCES chats,
    revision INTEGER NOT NULL,
    session_id TEXT NOT NULL REFERENCES sessions,
    materials_json TEXT NOT NULL,
    reason TEXT NOT NULL,
    created_at TEXT NOT NULL,
    UNIQUE (chat_id, revision)
) STRICT;

CREATE TABLE IF NOT EXISTS turns (
    seq INTEGER PRIMARY KEY,
    id TEXT NOT NULL UNIQUE,
    chat_id TEXT NOT NULL REFERENCES chats,
    session_id TEXT NOT NULL REFERENCES sessions,
    revision INTEGER NOT NULL,
    body TEXT NOT NULL,
    quote_id TEXT REFERENCES turns (id),
    status TEXT NOT NULL CHECK (status IN (
        'queued','preparing','sending','running','stopping','done',
        'cancelled','blocked','failed','unknown','closed'
    )),
    native_turn TEXT,
    sent_at TEXT,
    ticket_hash TEXT UNIQUE,
    expires INTEGER,
    answer TEXT NOT NULL DEFAULT '',
    error TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    FOREIGN KEY (chat_id, revision) REFERENCES access_log (chat_id, revision)
) STRICT;
CREATE INDEX IF NOT EXISTS queue ON turns (status, seq);
CREATE INDEX IF NOT EXISTS history ON turns (chat_id, seq);

CREATE TABLE IF NOT EXISTS events (
    id INTEGER PRIMARY KEY,
    turn_id TEXT NOT NULL REFERENCES turns (id),
    kind TEXT NOT NULL,
    title TEXT NOT NULL,
    detail TEXT NOT NULL,
    material_id TEXT REFERENCES materials,
    created_at TEXT NOT NULL
) STRICT;
CREATE INDEX IF NOT EXISTS turn_events ON events (turn_id, id);

CREATE TABLE IF NOT EXISTS artifacts (
    id TEXT PRIMARY KEY,
    turn_id TEXT NOT NULL REFERENCES turns (id),
    name TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    size INTEGER NOT NULL,
    data BLOB NOT NULL,
    UNIQUE (turn_id, name)
) STRICT;

PRAGMA user_version = 1;
