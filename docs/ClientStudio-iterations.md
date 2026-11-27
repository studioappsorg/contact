# ClientStudio — Iteration Plan 0.1–1.0

Studio Apps · Gavin Melhuish · 27 Nov 2026
Companion to `ClientStudio-design.md`.

---

## Ground rules (every iteration)

- **Stack:** the MailStudio stack. API-first backend, Preact frontend, SQLite at `/data/<account>/clientstudio/`.
- **Run:** one press of play in VS Code's Run and Debug. The server starts, serves the app and the browser connects, with no second terminal.
- **Path:** the app runs under `/clients/` (base URL setting) and also standalone.
- **UI:** MailStudio principles. Logo top left, one horizontal top toolbar reaching every section, everything visible, linen/navy light and dark themes.
- **Hub:** from 0.1, embedded mode works through `studio-bridge.js` (StudioHub tabs design §4.3 checklist).
- **API:** every screen uses only the public `/api/v1/` API. Anything the UI can do, the API can do.
- **Audit:** every write records who, what and when (from 0.3 it's visible on the timeline).
- **Tests:** API tests for each endpoint added. Each iteration ends with a tagged release on its version branch (e.g. `0.3.0-Dev` → main → `v0.3.0`) and a GHCR image.

---

## 0.1 — Foundation and people

**Goal:** the app installs, signs in and stores people.

**Data**
- `people`: id, first/last name, display name, job title, timezone, notes, owner_user_id, source, created/updated
- `person_emails`, `person_phones` (several each, one marked primary, with a label)
- `addresses` (linked to a person)
- `settings` (key/value)
- `schema_version` (migrations)

**API**
- `GET/POST /people`, `GET/PATCH/DELETE /people/{id}`
- Email/phone/address sub-resources
- `GET /me`, `GET /health`

**UI**
- People list (name, primary email, phone, owner, updated), sorted and paged
- Person page: header card, details panel, notes
- Create/edit person
- Settings: account name, timezone, theme

**Platform**
- StudioHub sign-in with Owner/User roles, plus a local login for standalone use
- Embedded-mode chrome hiding, title/route reporting through the bridge
- `frame-ancestors 'self'` headers
- Dockerfile, GHCR build on tag, VS Code launch config

**Done when:** you can sign in through StudioHub, open ClientStudio in a hub tab and standalone, and add, edit and delete people.

---

## 0.2 — Organisations, stages, tags, custom fields, consent flags

**Goal:** the full contact model.

**Data**
- `organisations` (name, website, notes, address)
- `person_organisations` (many-to-many, with a role/title)
- `lifecycle_stages` (editable, ordered; seeded Lead → Prospect → Client → Past client)
- `tags`, `person_tags`, `organisation_tags`
- `custom_fields` (entity, label, type: text/number/date/choice/yes-no, options, order); `custom_values`
- On people: `do_not_contact`, `do_not_email`, `marketing_consent` (status, source, timestamp)

**API**
- Organisations CRUD, linking and unlinking people
- Stage, tag and custom field admin (Owner only)
- Consent update endpoint, which writes a consent history row

**UI**
- Organisations list and page (with its people)
- Stage badge and picker; tag chips with autocomplete
- Custom fields shown in the details panel
- Settings → Stages / Tags / Custom fields
- Consent and do-not-contact toggles with their history

**Done when:** a person can belong to organisations, carry a stage, tags and custom fields, and has consent flags with recorded history.

---

## 0.3 — Activity timeline and audit trail

**Goal:** everything that happens with a contact is in one place.

**Data**
- `activities`: id, type (note/call/meeting/email/system/external), subject, body, occurred_at, duration, person_id, organisation_id, deal_id (nullable, for later), user_id, source_app, source_url, payload JSON
- `audit_log`: entity, entity_id, action, field changes JSON, user_id, at

**API**
- `GET /people/{id}/timeline`, `GET /organisations/{id}/timeline` (merged, filterable by type)
- `POST/PATCH/DELETE /activities`

**UI**
- Timeline on person and organisation pages, newest first, with filter chips
- Quick-log bar: Note · Call · Meeting, with date/time defaulting to now
- System events (stage changed, tag added, consent changed) as compact lines
- Audit history drawer for each record

**Done when:** notes, calls and meetings can be logged, and every change appears on the timeline and in the audit history.

---

## 0.4 — Tasks and Today

**Goal:** nothing slips through.

**Data**
- `tasks`: title, notes, due_at, all_day, assignee_user_id, person_id, organisation_id, deal_id, status (open/done), completed_at, priority

**API**
- Tasks CRUD; `GET /tasks?view=today|overdue|upcoming|mine`

**UI**
- **Today** screen (also the app's home): Overdue / Today / Upcoming, with tick to complete
- "Follow up in…" buttons on every contact: tomorrow, 3 days, 1 week, custom
- Tasks panel on person and organisation pages; completed tasks go onto the timeline
- Hub badge showing the count of overdue plus due-today tasks
- Daily digest email (opt-in per user), sent through the owner's SMTP settings (basic SMTP settings added here)

**Done when:** a follow-up can be set in two taps, Today shows it on the day, and the hub tab badge counts it.

---

## 0.5 — Deals and pipeline

**Goal:** track what you're trying to win.

**Data**
- `pipeline_stages` (editable, ordered, with fixed Won/Lost)
- `deals`: title, person_id, organisation_id, value, currency, expected_close, stage_id, owner_user_id, status (open/won/lost), lost_reason, won_at/lost_at
- `lost_reasons` (editable list)

**API**
- Deals CRUD; `POST /deals/{id}/move` (stage change, logged); won/lost endpoints

**UI**
- Kanban board (drag between stages; column totals) and a list view
- Deal page with its own timeline and tasks
- Deals panel on person and organisation pages
- Won/Lost dialog with a reason
- Settings → Pipeline stages, Lost reasons

**Done when:** deals move through the pipeline, totals are correct, and won/lost is recorded with a reason on the timeline.

---

## 0.6 — Import, export, duplicates, search, saved filters

**Goal:** get data in and find it again.

**API**
- `POST /import` (CSV upload, mapping, dry run, then commit; runs as a job with progress)
- `GET /export?entity=` (CSV)
- `GET /duplicates`; `POST /people/merge`
- `GET /search?q=`
- `saved_filters` CRUD

**UI**
- Import wizard: upload → map columns (including custom fields and tags) → preview with duplicate warnings → import → summary
- Export from any list (current filter applied)
- Duplicates screen with side-by-side merge, choosing which value wins for each field
- Global search box in the toolbar (people, organisations, deals, notes)
- Filter builder on lists (field / operator / value, AND/OR); save, name and share filters

**Done when:** a 5,000-row CSV imports cleanly with duplicates caught, and a saved filter like "Leads with no activity in 14 days" works.

---

## 0.7 — One-to-one email

**Goal:** email a client from their page, logged automatically.

**Data**
- `mail_accounts` (per user: SMTP or provider, from name/address, signature)
- `email_messages` (direction, from/to/cc, subject, body html/text, message_id, thread_id, status, person_id, deal_id)
- `snippets` (name, subject, body, merge fields)

**API**
- Mail account settings and connection test
- `POST /emails/send`; snippets CRUD; merge-field preview

**UI**
- Compose from a person or deal page: plain personal style, snippet picker, merge fields, signature
- Sent email on the timeline, opening the full message
- Settings → My mail account (SMTP, Postmark, Mailgun, SMTP2GO, AuthSMTP)
- Sending is blocked when do-not-contact or do-not-email is set, with a clear message

**Done when:** an email sent from a contact's page arrives from the user's own address and appears on the timeline.

---

## 0.8 — Personal sequences and mailbox sync

**Goal:** scheduled per-client follow-ups that stop when the client replies.

**Data**
- `sequences` (name, status, owner)
- `sequence_steps` (order, type: personal email / task / add to series / wait for series, delay days, basis, send time, skip weekends, send mode — default *Review first*)
- `enrolments` (person, sequence, started_at, status, stop_reason)
- `enrolment_steps` (scheduled_at, status, draft subject/body, sent_message_id)
- Per mail account: IMAP settings, last sync UID

**Engine**
- A scheduler inside the server process (no separate worker), running every minute
- Due *Review first* steps → drafts in the Due today queue
- Due *Auto-send* steps → sent within business hours in the contact's timezone
- Task steps → create a task
- **IMAP sync** every few minutes: incoming mail matched to contacts by address and thread headers, logged on the timeline
- **Stop rules:** reply received, deal won/lost, do-not-contact set, bounce, manual stop

**UI**
- Sequence builder: vertical day timeline of steps
- Enrol from a person page or in bulk from a saved filter
- **Due today** queue (on the Today screen): open draft → edit → send, or skip
- Per-contact view of upcoming steps, with edit and reschedule
- Sequence report: active, completed, stopped (by reason), reply rate
- Received emails on the timeline

*The "add to series" and "wait for series" step types are defined here but only enabled in 0.9.*

**Done when:** a contact is enrolled, a Review-first draft appears on its day, an Auto-send step goes out on time, and a reply from the client stops the sequence within a few minutes.

---

## 0.9 — Integration with the Studio apps

**Goal:** ClientStudio becomes the contacts hub for all the apps.

**Prerequisite check:** if MailStudio Series isn't built yet, schedule Series S1–S5 before this iteration.

**ClientStudio API**
- `POST /events` (inbound from other apps; match by email/phone, or create)
- `GET /contacts/lookup?email=&phone=`
- Webhook subscriptions and delivery with retries; events: contact.created/updated/merged, consent.changed, suppression.changed, deal.won/lost
- StudioHub-issued service tokens for app-to-app calls
- CORS allowlist for public endpoints (business website on the root domain)

**Per app**
- **MailStudio:** event-based sync of consent and suppression with "no" winning, plus send-time checks on MailStudio's side and a nightly reconcile; saved filter or tag ↔ list links; campaign and series events on the timeline; *Add to series* / *Wait for series* steps switched on
- **FormStudio:** a submission creates/updates a contact, logs an activity, and can enrol in a sequence
- **BookingStudio:** a booking logs a meeting, can start or stop a sequence; "Send booking link" from a contact
- **LedgerStudio:** quotes, invoices and payments on the timeline; deal won → create customer plus a draft quote or task; invoice paid can mark a deal won
- **StudioHub tabs:** `app:open` links across apps (contact → invoice, contact → series)

**UI**
- Settings → Integrations: shows each detected Studio app with on/off, last event and errors
- "Open in…" links on timeline items from other apps

**Done when:** a FormStudio signup creates a contact, starts the taster series in MailStudio and a personal sequence afterwards; an unsubscribe in MailStudio shows up as do-not-email in ClientStudio within seconds; and a LedgerStudio payment appears on the timeline.

---

## 1.0 — Polish and release

**Goal:** ready for real small businesses.

- Performance pass: indexes and list paging at 50k contacts
- Phone layout (Today, person page, quick-log, Due today queue)
- Accessibility pass: keyboard navigation and contrast in both themes
- Empty states and first-run guide (add first contact, import CSV, set mail account)
- In-app help and docs
- Installer at `clientstudio.getstudioapps.com`; StudioHub listing; shared Caddy route `/clients/`
- Backup/restore of the data folder from Settings
- Security review: auth on every endpoint, webhook signing, token rotation
- Upgrade test from every 0.x release

**Done when:** a fresh VPS install through StudioHub, an import, a week of real use, and an upgrade from 0.9 all pass without manual fixes.

---

## Dependencies on other apps

| ClientStudio version | Needs |
|---|---|
| 0.1 | StudioHub sign-in; `studio-bridge.js` (StudioHub tabs T2) |
| 0.9 | MailStudio Series S1–S5 and sync endpoints; FormStudio, BookingStudio and LedgerStudio event and create endpoints |
| 1.0 | Shared Caddy edge with path routing (StudioHub tabs T1) |
