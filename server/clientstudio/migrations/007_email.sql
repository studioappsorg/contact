-- 0.7: one-to-one email from your own address.

CREATE TABLE mail_accounts (
    id          TEXT PRIMARY KEY,
    user_id     TEXT NOT NULL UNIQUE,     -- one per login, in this account
    use_shared  INTEGER NOT NULL DEFAULT 0,  -- send through the account's email settings
    host        TEXT NOT NULL DEFAULT '',
    port        INTEGER NOT NULL DEFAULT 587,
    username    TEXT NOT NULL DEFAULT '',
    password    TEXT NOT NULL DEFAULT '',
    security    TEXT NOT NULL DEFAULT 'starttls',
    from_name   TEXT NOT NULL DEFAULT '',
    from_email  TEXT NOT NULL DEFAULT '',
    signature   TEXT NOT NULL DEFAULT '',
    bcc_self    INTEGER NOT NULL DEFAULT 0,
    -- Reading replies (0.8)
    imap_host     TEXT NOT NULL DEFAULT '',
    imap_port     INTEGER NOT NULL DEFAULT 993,
    imap_username TEXT NOT NULL DEFAULT '',
    imap_password TEXT NOT NULL DEFAULT '',
    imap_folder   TEXT NOT NULL DEFAULT 'INBOX',
    imap_last_uid INTEGER NOT NULL DEFAULT 0,
    imap_uidvalidity INTEGER NOT NULL DEFAULT 0,
    imap_checked_at TEXT,
    imap_error    TEXT NOT NULL DEFAULT '',
    created_at  TEXT NOT NULL,
    updated_at  TEXT NOT NULL
);

CREATE TABLE email_messages (
    id           TEXT PRIMARY KEY,
    direction    TEXT NOT NULL CHECK (direction IN ('out', 'in')),
    user_id      TEXT,
    person_id    TEXT REFERENCES people (id) ON DELETE SET NULL,
    deal_id      TEXT,
    from_address TEXT NOT NULL,
    to_addresses TEXT NOT NULL,          -- JSON list
    cc_addresses TEXT NOT NULL DEFAULT '[]',
    subject      TEXT NOT NULL DEFAULT '',
    body_text    TEXT NOT NULL DEFAULT '',
    message_id   TEXT NOT NULL DEFAULT '',
    in_reply_to  TEXT NOT NULL DEFAULT '',
    thread_id    TEXT NOT NULL DEFAULT '',  -- the first message's Message-ID
    status       TEXT NOT NULL CHECK (status IN ('sent', 'failed', 'received')),
    error        TEXT NOT NULL DEFAULT '',
    activity_id  TEXT,
    enrolment_step_id TEXT,                -- sent by a sequence (0.8)
    at           TEXT NOT NULL,
    created_at   TEXT NOT NULL
);
CREATE INDEX email_messages_by_person ON email_messages (person_id, at);
CREATE INDEX email_messages_by_message_id ON email_messages (message_id);
CREATE INDEX email_messages_by_thread ON email_messages (thread_id);

CREATE TABLE snippets (
    id            TEXT PRIMARY KEY,
    name          TEXT NOT NULL,
    subject       TEXT NOT NULL DEFAULT '',
    body          TEXT NOT NULL,
    shared        INTEGER NOT NULL DEFAULT 1,
    owner_user_id TEXT,
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL
);
