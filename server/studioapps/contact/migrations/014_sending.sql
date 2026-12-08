-- 0.4.1: emails are sent outside the write lock, so a slow mail server doesn't hold up saving.
-- A step is claimed first, so it's never sent twice. Empty except while it's being sent.
ALTER TABLE enrolment_steps ADD COLUMN sending_since TEXT;
