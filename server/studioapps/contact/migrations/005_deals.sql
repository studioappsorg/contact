-- 0.5: deals and the pipeline.

CREATE TABLE pipeline_stages (
    id          TEXT PRIMARY KEY,
    name        TEXT NOT NULL,
    position    INTEGER NOT NULL,
    probability INTEGER NOT NULL DEFAULT 0 CHECK (probability BETWEEN 0 AND 100),
    kind        TEXT NOT NULL DEFAULT 'open' CHECK (kind IN ('open', 'won', 'lost'))
);
INSERT INTO pipeline_stages (id, name, position, probability, kind) VALUES
    ('pst_qualified', 'Qualified', 0, 20, 'open'),
    ('pst_proposal', 'Proposal sent', 1, 50, 'open'),
    ('pst_negotiation', 'Negotiation', 2, 75, 'open'),
    ('pst_won', 'Won', 90, 100, 'won'),
    ('pst_lost', 'Lost', 91, 0, 'lost');

CREATE TABLE lost_reasons (
    id       TEXT PRIMARY KEY,
    name     TEXT NOT NULL UNIQUE,
    position INTEGER NOT NULL DEFAULT 0
);
INSERT INTO lost_reasons (id, name, position) VALUES
    ('lrs_price', 'Price', 0),
    ('lrs_timing', 'Timing', 1),
    ('lrs_competitor', 'Went with someone else', 2),
    ('lrs_silent', 'Stopped replying', 3),
    ('lrs_fit', 'Not a good fit', 4);

CREATE TABLE deals (
    id              TEXT PRIMARY KEY,
    title           TEXT NOT NULL,
    person_id       TEXT REFERENCES people (id) ON DELETE SET NULL,
    organisation_id TEXT REFERENCES organisations (id) ON DELETE SET NULL,
    value_cents     INTEGER NOT NULL DEFAULT 0,
    currency        TEXT NOT NULL,
    expected_close  TEXT,          -- YYYY-MM-DD
    stage_id        TEXT NOT NULL REFERENCES pipeline_stages (id),
    position        REAL NOT NULL DEFAULT 0,  -- order within its stage on the board
    owner_user_id   TEXT,
    status          TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'won', 'lost')),
    lost_reason     TEXT NOT NULL DEFAULT '',
    notes           TEXT NOT NULL DEFAULT '',
    closed_at       TEXT,
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL,
    deleted_at      TEXT
);
CREATE INDEX deals_by_stage ON deals (stage_id, position) WHERE deleted_at IS NULL;
CREATE INDEX deals_by_person ON deals (person_id) WHERE deleted_at IS NULL;
CREATE INDEX deals_by_org ON deals (organisation_id) WHERE deleted_at IS NULL;
CREATE INDEX deals_by_status ON deals (status, closed_at) WHERE deleted_at IS NULL;
