-- 0.2: organisations, lifecycle stages, tags, custom fields and consent.

CREATE TABLE organisations (
    id            TEXT PRIMARY KEY,
    name          TEXT NOT NULL,
    website       TEXT NOT NULL DEFAULT '',
    phone         TEXT NOT NULL DEFAULT '',
    email         TEXT NOT NULL DEFAULT '',
    notes         TEXT NOT NULL DEFAULT '',
    owner_user_id TEXT,
    source        TEXT NOT NULL DEFAULT 'manual',
    sort_name     TEXT NOT NULL DEFAULT '',
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL,
    deleted_at    TEXT
);
CREATE INDEX organisations_by_sort ON organisations (sort_name, id) WHERE deleted_at IS NULL;

-- A person can belong to several organisations, with a role at each.
CREATE TABLE person_organisations (
    person_id       TEXT NOT NULL REFERENCES people (id) ON DELETE CASCADE,
    organisation_id TEXT NOT NULL REFERENCES organisations (id) ON DELETE CASCADE,
    role            TEXT NOT NULL DEFAULT '',
    created_at      TEXT NOT NULL,
    PRIMARY KEY (person_id, organisation_id)
);
CREATE INDEX person_organisations_by_org ON person_organisations (organisation_id);

CREATE TABLE lifecycle_stages (
    id       TEXT PRIMARY KEY,
    name     TEXT NOT NULL,
    position INTEGER NOT NULL,
    colour   TEXT NOT NULL DEFAULT ''
);
INSERT INTO lifecycle_stages (id, name, position, colour) VALUES
    ('stg_lead', 'Lead', 0, 'blue'),
    ('stg_prospect', 'Prospect', 1, 'amber'),
    ('stg_client', 'Client', 2, 'green'),
    ('stg_past', 'Past client', 3, 'grey');

ALTER TABLE people ADD COLUMN stage_id TEXT REFERENCES lifecycle_stages (id) ON DELETE SET NULL;
CREATE INDEX people_by_stage ON people (stage_id) WHERE deleted_at IS NULL;

CREATE TABLE tags (
    id   TEXT PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
);
CREATE TABLE entity_tags (
    entity    TEXT NOT NULL CHECK (entity IN ('person', 'organisation')),
    entity_id TEXT NOT NULL,
    tag_id    TEXT NOT NULL REFERENCES tags (id) ON DELETE CASCADE,
    PRIMARY KEY (entity, entity_id, tag_id)
);
CREATE INDEX entity_tags_by_tag ON entity_tags (tag_id, entity);

CREATE TABLE custom_fields (
    id          TEXT PRIMARY KEY,
    entity      TEXT NOT NULL CHECK (entity IN ('person', 'organisation')),
    key         TEXT NOT NULL,
    label       TEXT NOT NULL,
    type        TEXT NOT NULL CHECK (type IN ('text', 'number', 'date', 'choice', 'yesno')),
    options     TEXT NOT NULL DEFAULT '[]',   -- JSON list, for choice
    position    INTEGER NOT NULL DEFAULT 0,
    archived_at TEXT,
    UNIQUE (entity, key)
);
CREATE TABLE custom_values (
    entity    TEXT NOT NULL,
    entity_id TEXT NOT NULL,
    field_id  TEXT NOT NULL REFERENCES custom_fields (id) ON DELETE CASCADE,
    value     TEXT NOT NULL,                  -- JSON
    PRIMARY KEY (entity, entity_id, field_id)
);
CREATE INDEX custom_values_by_field ON custom_values (field_id, value);

-- Consent: may we contact them at all, by email, and for marketing? Every change is kept.
ALTER TABLE people ADD COLUMN do_not_contact INTEGER NOT NULL DEFAULT 0;
ALTER TABLE people ADD COLUMN do_not_email INTEGER NOT NULL DEFAULT 0;
ALTER TABLE people ADD COLUMN marketing_consent TEXT NOT NULL DEFAULT 'unknown'
    CHECK (marketing_consent IN ('unknown', 'granted', 'withdrawn'));
ALTER TABLE people ADD COLUMN consent_updated_at TEXT;

CREATE TABLE consent_history (
    id        TEXT PRIMARY KEY,
    person_id TEXT NOT NULL REFERENCES people (id) ON DELETE CASCADE,
    field     TEXT NOT NULL,      -- do_not_contact, do_not_email, marketing_consent
    value     TEXT NOT NULL,
    source    TEXT NOT NULL,      -- how we know: "Phoned and asked", "Unsubscribed in MailStudio", ...
    origin    TEXT NOT NULL DEFAULT 'clientstudio',  -- which app recorded it
    user_name TEXT NOT NULL DEFAULT '',
    at        TEXT NOT NULL
);
CREATE INDEX consent_history_by_person ON consent_history (person_id, at);
