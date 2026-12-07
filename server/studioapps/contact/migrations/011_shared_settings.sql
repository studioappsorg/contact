-- C5: the business settings shared with StudioHub (studioapps.settings' tables).

CREATE TABLE IF NOT EXISTS shared_settings (
    section    TEXT PRIMARY KEY,
    value      TEXT NOT NULL,             -- the section as JSON
    source     TEXT NOT NULL DEFAULT 'app' CHECK (source IN ('app', 'hub')),
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS shared_settings_state (
    key   TEXT PRIMARY KEY,               -- hub_version: the last version the hub sent
    value TEXT NOT NULL
);
