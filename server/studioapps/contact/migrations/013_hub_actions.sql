-- C8: what StudioHub's automations have asked for, so a repeated call isn't done twice.

CREATE TABLE hub_actions (
    key         TEXT PRIMARY KEY,   -- the hub's Idempotency-Key: <run>:<step>
    action      TEXT NOT NULL,
    fingerprint TEXT NOT NULL,      -- of the action and its input
    reply       TEXT NOT NULL,      -- JSON
    created_at  TEXT NOT NULL
);
CREATE INDEX hub_actions_by_age ON hub_actions (created_at);
