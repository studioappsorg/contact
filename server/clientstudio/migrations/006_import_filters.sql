-- 0.6: imports and saved filters.

CREATE TABLE imports (
    id          TEXT PRIMARY KEY,
    filename    TEXT NOT NULL,
    content     TEXT NOT NULL,          -- the CSV, kept until the import runs (cleared afterwards)
    rows        INTEGER NOT NULL,
    status      TEXT NOT NULL DEFAULT 'uploaded' CHECK (status IN ('uploaded', 'done')),
    result      TEXT NOT NULL DEFAULT '{}',
    created_by  TEXT,
    created_at  TEXT NOT NULL,
    finished_at TEXT
);

CREATE TABLE saved_filters (
    id            TEXT PRIMARY KEY,
    name          TEXT NOT NULL,
    entity        TEXT NOT NULL DEFAULT 'person',
    definition    TEXT NOT NULL,        -- JSON: {match, rules, q, order}
    shared        INTEGER NOT NULL DEFAULT 1,
    owner_user_id TEXT,
    position      INTEGER NOT NULL DEFAULT 0,
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL
);
