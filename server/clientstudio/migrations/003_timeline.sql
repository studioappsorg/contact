-- 0.3: the activity timeline. Notes, calls and meetings logged by people; emails; events from
-- other Studio apps; and system events (stage changed, consent changed, ...).

CREATE TABLE activities (
    id               TEXT PRIMARY KEY,
    type             TEXT NOT NULL CHECK (type IN ('note', 'call', 'meeting', 'email', 'task', 'system', 'external')),
    subject          TEXT NOT NULL DEFAULT '',
    body             TEXT NOT NULL DEFAULT '',
    occurred_at      TEXT NOT NULL,
    duration_minutes INTEGER,
    direction        TEXT CHECK (direction IN ('in', 'out')),
    person_id        TEXT REFERENCES people (id) ON DELETE CASCADE,
    organisation_id  TEXT REFERENCES organisations (id) ON DELETE CASCADE,
    deal_id          TEXT,
    user_id          TEXT,
    user_name        TEXT NOT NULL DEFAULT '',
    source_app       TEXT NOT NULL DEFAULT 'clientstudio',
    source_url       TEXT NOT NULL DEFAULT '',
    payload          TEXT NOT NULL DEFAULT '{}',
    created_at       TEXT NOT NULL,
    updated_at       TEXT NOT NULL,
    deleted_at       TEXT
);
CREATE INDEX activities_by_person ON activities (person_id, occurred_at, id) WHERE deleted_at IS NULL;
CREATE INDEX activities_by_org ON activities (organisation_id, occurred_at, id) WHERE deleted_at IS NULL;
CREATE INDEX activities_by_deal ON activities (deal_id, occurred_at, id) WHERE deleted_at IS NULL;

-- When something last happened with them (notes, calls, meetings, emails; not system events).
ALTER TABLE people ADD COLUMN last_activity_at TEXT;
ALTER TABLE organisations ADD COLUMN last_activity_at TEXT;
CREATE INDEX people_by_last_activity ON people (last_activity_at) WHERE deleted_at IS NULL;
