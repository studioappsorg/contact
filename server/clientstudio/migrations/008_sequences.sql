-- 0.8: personal sequences (scheduled one-to-one follow-ups) and reading replies.

CREATE TABLE sequences (
    id                  TEXT PRIMARY KEY,
    name                TEXT NOT NULL,
    description         TEXT NOT NULL DEFAULT '',
    status              TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'paused', 'archived')),
    owner_user_id       TEXT,
    stop_on_reply       INTEGER NOT NULL DEFAULT 1,
    stop_on_deal_closed INTEGER NOT NULL DEFAULT 1,
    hours_start         INTEGER NOT NULL DEFAULT 8,   -- auto-sends only go out between these local hours
    hours_end           INTEGER NOT NULL DEFAULT 18,
    created_at          TEXT NOT NULL,
    updated_at          TEXT NOT NULL
);

CREATE TABLE sequence_steps (
    id            TEXT PRIMARY KEY,
    sequence_id   TEXT NOT NULL REFERENCES sequences (id) ON DELETE CASCADE,
    position      INTEGER NOT NULL,
    type          TEXT NOT NULL CHECK (type IN ('email', 'task', 'series_add', 'series_wait')),
    delay_days    INTEGER NOT NULL DEFAULT 0,
    delay_basis   TEXT NOT NULL DEFAULT 'previous' CHECK (delay_basis IN ('previous', 'enrolment')),
    send_time     TEXT NOT NULL DEFAULT '09:00',
    skip_weekends INTEGER NOT NULL DEFAULT 1,
    send_mode     TEXT NOT NULL DEFAULT 'review' CHECK (send_mode IN ('review', 'auto')),
    subject       TEXT NOT NULL DEFAULT '',
    body          TEXT NOT NULL DEFAULT '',
    task_title    TEXT NOT NULL DEFAULT '',
    series_id     TEXT NOT NULL DEFAULT '',
    deleted_at    TEXT
);
CREATE INDEX sequence_steps_by_sequence ON sequence_steps (sequence_id, position);

CREATE TABLE enrolments (
    id             TEXT PRIMARY KEY,
    sequence_id    TEXT NOT NULL REFERENCES sequences (id) ON DELETE CASCADE,
    person_id      TEXT NOT NULL REFERENCES people (id) ON DELETE CASCADE,
    deal_id        TEXT,
    sender_user_id TEXT NOT NULL,          -- whose mailbox the emails come from
    status         TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'paused', 'completed', 'stopped')),
    stop_reason    TEXT NOT NULL DEFAULT '',
    started_at     TEXT NOT NULL,
    finished_at    TEXT,
    created_by     TEXT
);
CREATE INDEX enrolments_by_person ON enrolments (person_id, status);
CREATE INDEX enrolments_by_sequence ON enrolments (sequence_id, status);

CREATE TABLE enrolment_steps (
    id            TEXT PRIMARY KEY,
    enrolment_id  TEXT NOT NULL REFERENCES enrolments (id) ON DELETE CASCADE,
    step_id       TEXT NOT NULL REFERENCES sequence_steps (id),
    position      INTEGER NOT NULL,
    scheduled_at  TEXT NOT NULL,
    status        TEXT NOT NULL DEFAULT 'scheduled'
                  CHECK (status IN ('scheduled', 'due', 'sent', 'done', 'skipped', 'failed', 'cancelled', 'waiting')),
    draft_subject TEXT NOT NULL DEFAULT '',
    draft_body    TEXT NOT NULL DEFAULT '',
    edited        INTEGER NOT NULL DEFAULT 0,
    email_id      TEXT,
    task_id       TEXT,
    error         TEXT NOT NULL DEFAULT '',
    completed_at  TEXT
);
CREATE INDEX enrolment_steps_due ON enrolment_steps (status, scheduled_at);
CREATE INDEX enrolment_steps_by_enrolment ON enrolment_steps (enrolment_id, position);
