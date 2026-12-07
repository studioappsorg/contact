-- C7: events waiting to be told to StudioHub, saved with the change they're about.

CREATE TABLE hub_events (
    id              TEXT PRIMARY KEY,   -- the event's own id: the hub keeps each one once
    type            TEXT NOT NULL,
    occurred_at     TEXT NOT NULL,
    person_id       TEXT,               -- whose details go with it, as they are when it's sent
    data            TEXT NOT NULL,      -- JSON
    link            TEXT NOT NULL DEFAULT '',
    caused_by       TEXT,               -- the automation run that led to it, if one did
    automation      TEXT,               -- and that automation's name
    attempts        INTEGER NOT NULL DEFAULT 0,
    next_attempt_at TEXT NOT NULL
);
