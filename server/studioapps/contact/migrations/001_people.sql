-- 0.1: people, with their email addresses, phone numbers and addresses.

CREATE TABLE settings (
    key        TEXT PRIMARY KEY,
    value      TEXT NOT NULL,          -- JSON
    updated_at TEXT NOT NULL
);

CREATE TABLE idempotency_keys (
    api_key_id  TEXT NOT NULL,
    key         TEXT NOT NULL,
    fingerprint TEXT NOT NULL,
    status_code INTEGER NOT NULL,
    body        TEXT NOT NULL,
    created_at  TEXT NOT NULL,
    PRIMARY KEY (api_key_id, key)
);

CREATE TABLE people (
    id            TEXT PRIMARY KEY,
    first_name    TEXT NOT NULL DEFAULT '',
    last_name     TEXT NOT NULL DEFAULT '',
    display_name  TEXT NOT NULL DEFAULT '',   -- what to call them; built from the names when blank
    job_title     TEXT NOT NULL DEFAULT '',
    timezone      TEXT NOT NULL DEFAULT '',   -- IANA name; blank means the account's
    notes         TEXT NOT NULL DEFAULT '',
    owner_user_id TEXT,                       -- the login responsible (main database)
    source        TEXT NOT NULL DEFAULT 'manual',
    sort_name     TEXT NOT NULL DEFAULT '',   -- lower-case, for ordering and search
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL,
    deleted_at    TEXT
);
CREATE INDEX people_by_sort ON people (sort_name, id) WHERE deleted_at IS NULL;
CREATE INDEX people_by_owner ON people (owner_user_id) WHERE deleted_at IS NULL;

CREATE TABLE person_emails (
    id         TEXT PRIMARY KEY,
    person_id  TEXT NOT NULL REFERENCES people (id) ON DELETE CASCADE,
    email      TEXT NOT NULL,              -- lower case
    label      TEXT NOT NULL DEFAULT 'work',
    is_primary INTEGER NOT NULL DEFAULT 0,
    position   INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX person_emails_by_person ON person_emails (person_id);
CREATE INDEX person_emails_by_email ON person_emails (email);

CREATE TABLE person_phones (
    id         TEXT PRIMARY KEY,
    person_id  TEXT NOT NULL REFERENCES people (id) ON DELETE CASCADE,
    phone      TEXT NOT NULL,              -- as entered
    digits     TEXT NOT NULL,              -- digits only, for matching
    label      TEXT NOT NULL DEFAULT 'mobile',
    is_primary INTEGER NOT NULL DEFAULT 0,
    position   INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX person_phones_by_person ON person_phones (person_id);
CREATE INDEX person_phones_by_digits ON person_phones (digits);

CREATE TABLE addresses (
    id          TEXT PRIMARY KEY,
    owner_type  TEXT NOT NULL CHECK (owner_type IN ('person', 'organisation')),
    owner_id    TEXT NOT NULL,
    label       TEXT NOT NULL DEFAULT 'work',
    line1       TEXT NOT NULL DEFAULT '',
    line2       TEXT NOT NULL DEFAULT '',
    city        TEXT NOT NULL DEFAULT '',
    region      TEXT NOT NULL DEFAULT '',
    postcode    TEXT NOT NULL DEFAULT '',
    country     TEXT NOT NULL DEFAULT '',
    position    INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX addresses_by_owner ON addresses (owner_type, owner_id);

-- Every change, for the audit trail (shown on each record from 0.3).
CREATE TABLE audit_log (
    id          TEXT PRIMARY KEY,
    entity      TEXT NOT NULL,
    entity_id   TEXT NOT NULL,
    action      TEXT NOT NULL,              -- created, updated, deleted, merged, ...
    changes     TEXT NOT NULL DEFAULT '{}', -- JSON: field -> [before, after]
    user_id     TEXT,
    user_name   TEXT NOT NULL DEFAULT '',
    at          TEXT NOT NULL
);
CREATE INDEX audit_by_entity ON audit_log (entity, entity_id, at);
