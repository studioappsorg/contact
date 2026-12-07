-- 0.4: tasks and follow-ups.

CREATE TABLE tasks (
    id               TEXT PRIMARY KEY,
    title            TEXT NOT NULL,
    notes            TEXT NOT NULL DEFAULT '',
    due_date         TEXT,             -- local date in the account's time zone, YYYY-MM-DD
    due_time         TEXT,             -- local time HH:MM, or NULL for "any time that day"
    due_at           TEXT,             -- the same moment in UTC (end of day when there's no time), for ordering
    priority         TEXT NOT NULL DEFAULT 'normal' CHECK (priority IN ('low', 'normal', 'high')),
    status           TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'done')),
    assignee_user_id TEXT,
    person_id        TEXT REFERENCES people (id) ON DELETE CASCADE,
    organisation_id  TEXT REFERENCES organisations (id) ON DELETE CASCADE,
    deal_id          TEXT,
    source           TEXT NOT NULL DEFAULT 'manual',
    created_by       TEXT,
    completed_at     TEXT,
    completed_by     TEXT,
    created_at       TEXT NOT NULL,
    updated_at       TEXT NOT NULL,
    deleted_at       TEXT
);
CREATE INDEX tasks_open_by_due ON tasks (status, due_at) WHERE deleted_at IS NULL;
CREATE INDEX tasks_by_assignee ON tasks (assignee_user_id, status, due_at) WHERE deleted_at IS NULL;
CREATE INDEX tasks_by_person ON tasks (person_id) WHERE deleted_at IS NULL;
CREATE INDEX tasks_by_org ON tasks (organisation_id) WHERE deleted_at IS NULL;
CREATE INDEX tasks_by_deal ON tasks (deal_id) WHERE deleted_at IS NULL;

-- Daily digests: who wants one, and when it was last sent.
CREATE TABLE digests (
    user_id    TEXT PRIMARY KEY,
    enabled    INTEGER NOT NULL DEFAULT 0,
    hour       INTEGER NOT NULL DEFAULT 7,   -- local hour to send at
    last_sent  TEXT                           -- local date last sent
);
