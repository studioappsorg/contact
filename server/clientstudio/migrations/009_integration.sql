-- 0.9: working with the other Studio apps and your website.

-- How to reach another Studio app (its address and an API key it gave us).
CREATE TABLE app_connections (
    app          TEXT PRIMARY KEY CHECK (app IN ('mail', 'ledger', 'forms', 'booking')),
    base_url     TEXT NOT NULL,
    api_key      TEXT NOT NULL DEFAULT '',
    enabled      INTEGER NOT NULL DEFAULT 1,
    last_sync_at TEXT,
    last_error   TEXT NOT NULL DEFAULT '',
    created_at   TEXT NOT NULL,
    updated_at   TEXT NOT NULL
);

-- Webhooks: other apps hear about changes here as they happen.
CREATE TABLE webhooks (
    id         TEXT PRIMARY KEY,
    url        TEXT NOT NULL,
    events     TEXT NOT NULL,          -- JSON list; ["*"] for everything
    secret     TEXT NOT NULL,
    active     INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);
CREATE TABLE webhook_deliveries (
    id              TEXT PRIMARY KEY,
    webhook_id      TEXT NOT NULL REFERENCES webhooks (id) ON DELETE CASCADE,
    event           TEXT NOT NULL,
    payload         TEXT NOT NULL,
    status          TEXT NOT NULL DEFAULT 'pending' CHECK (status IN ('pending', 'sent', 'failed')),
    attempts        INTEGER NOT NULL DEFAULT 0,
    next_attempt_at TEXT NOT NULL,
    last_error      TEXT NOT NULL DEFAULT '',
    created_at      TEXT NOT NULL,
    delivered_at    TEXT
);
CREATE INDEX webhook_deliveries_due ON webhook_deliveries (status, next_attempt_at);

-- Events received from other apps (each once).
CREATE TABLE inbound_events (
    id          TEXT PRIMARY KEY,
    source_app  TEXT NOT NULL,
    external_id TEXT NOT NULL,
    type        TEXT NOT NULL,
    person_id   TEXT,
    received_at TEXT NOT NULL,
    UNIQUE (source_app, external_id)
);

-- A tag or saved filter linked to a MailStudio list: people in it (who agreed to marketing) are
-- subscribed there, and taken off when they leave it.
CREATE TABLE list_links (
    id             TEXT PRIMARY KEY,
    mail_list_id   TEXT NOT NULL,
    mail_list_name TEXT NOT NULL DEFAULT '',
    tag            TEXT NOT NULL DEFAULT '',
    filter_id      TEXT NOT NULL DEFAULT '',
    last_synced_at TEXT,
    last_error     TEXT NOT NULL DEFAULT '',
    created_at     TEXT NOT NULL
);
-- People ClientStudio took off a list itself (they left the tag or filter): their unsubscribe
-- there isn't their own "no", so it isn't copied back.
CREATE TABLE list_link_removals (
    link_id TEXT NOT NULL REFERENCES list_links (id) ON DELETE CASCADE,
    email   TEXT NOT NULL,
    at      TEXT NOT NULL,
    PRIMARY KEY (link_id, email)
);

CREATE TABLE list_link_members (
    link_id         TEXT NOT NULL REFERENCES list_links (id) ON DELETE CASCADE,
    person_id       TEXT NOT NULL,
    email           TEXT NOT NULL,
    mail_contact_id TEXT NOT NULL,
    PRIMARY KEY (link_id, person_id)
);

-- What to do when something arrives from another app: a stage, tags, a sequence.
CREATE TABLE integration_rules (
    id          TEXT PRIMARY KEY,
    source_app  TEXT NOT NULL,
    event_type  TEXT NOT NULL,             -- e.g. form.submitted, booking.created
    match       TEXT NOT NULL DEFAULT '',  -- optional: only when the event's name/title contains this
    stage_id    TEXT,
    tags        TEXT NOT NULL DEFAULT '[]',
    sequence_id TEXT,
    created_at  TEXT NOT NULL
);
