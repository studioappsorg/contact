# ClientStudio — CRM Design (draft)

Part of Studio Apps · Gavin Melhuish · Draft 27 Nov 2026

---

## 1. Purpose

ClientStudio is a simple, self-hosted CRM for micro businesses, sole operators and small teams. It tracks the people and organisations you deal with, everything that has happened with them, and what you need to do next. It does everything you need and nothing you don't.

Like the other Studio apps, it uses the MailStudio stack: an API-first backend, a Preact frontend, SQLite in `/data/<account>/clientstudio/`, StudioHub sign-in with Owner/User roles, the shared Caddy edge, one-press Run and Debug in VS Code, and the linen/navy light and dark themes.

---

## 2. Scheduled email: two kinds, split across two apps (decided 27 Nov 2026)

There are two kinds of scheduled email per contact, and they live in different apps:

| | **Drip series** → MailStudio "Series" | **Personal sequences** → CRM |
|---|---|---|
| Example | A week of free material, one email a day, as a taster of offers | Thank-you, check-in after 3 days, offer after 10 days |
| Content | Same for everyone (plus merge fields) | Template is a starting point, edited per client |
| Sent as | The business | You, personally, from your own address |
| Look | Designed MailStudio template | Plain, personal-looking email |
| Stops when | Series ends or the person unsubscribes | Client replies, books, buys, or you stop it |
| Compliance | Marketing email (Spam Act: consent, sender ID, unsubscribe) | One-to-one business correspondence |
| Built on | MailStudio templates, lists, consent, unsubscribe, providers, tracking | CRM one-to-one email (0.7) |

The two kinds connect:
- A CRM sequence step can **add the contact to a MailStudio series**.
- Series progress shows on the contact's CRM timeline, e.g. "Taster series: day 4 of 7, opened 3".
- MailStudio sends series events back to the CRM, so a personal step can wait for the series to finish.

**Example flow:** a FormStudio signup creates a CRM contact. The CRM enrols them in the 7-day taster series in MailStudio. On day 8 a personal "How did you find it?" draft lands in your Due today queue. A follow-up call task is set for day 12.

The MailStudio side is specified in `MailStudio-Series-design.md`.

### How personal sequences work

- **A sequence** is an ordered set of steps, each with a delay counted from enrolment (or from the previous step).
- **Step types:**
  - *Personal email* (template with merge fields, edited per client)
  - *Task* (e.g. "call them")
  - *Add to MailStudio series* (when MailStudio is installed)
  - *Wait until series finished* (when MailStudio is installed)
- **Enrolling** a contact starts their own clock. Enrolment can be manual, or triggered by a FormStudio submission, BookingStudio booking or new contact.
- **Per-client personalisation.** Each step has a send mode:
  - *Review first* (default). On the due date a draft lands in a **Due today** queue. You edit it for that client and send it.
  - *Auto-send.* Sends unchanged at the scheduled time, within business hours in the contact's timezone.
- You can edit a contact's upcoming emails at any time before they are due.
- **Stop rules:** reply received, meeting booked, deal won/lost, manual stop, bounce.
- **Sending** goes through the account's own mailbox via SMTP, or one of the providers MailStudio already supports, so the email comes from the actual person.
- **Reply detection** needs read access to the mailbox (IMAP). This is the hardest part and the main reason the feature comes later.

---

## 3. Core CRM (1.0 scope)

### 3.1 Contacts and organisations
- **People:** name, emails (several), phones, address, timezone, job title, notes, owner (the user responsible), source (form, booking, import, manual).
- **Organisations:** name, website, address, notes. A person can belong to one or more organisations.
- **Lifecycle stage:** Lead → Prospect → Client → Past client (the list can be edited).
- **Tags** and **custom fields** (text, number, date, choice, yes/no), set per account.
- **Duplicate detection** on email and phone, with merging.
- **Import/export** as CSV, with column mapping on import.

### 3.2 Activity timeline
Each contact and organisation has one chronological timeline that shows:
- Notes, calls and meetings logged by hand
- Emails sent from ClientStudio (and received ones, once mailbox sync exists)
- Events from other Studio apps: form submissions, bookings, quotes, invoices, payments, campaign opens and clicks
- System events: stage changes, deal changes, enrolments

Activities link back to the record in the source app.

### 3.3 Tasks and follow-ups
- Tasks with a due date/time, assignee and linked contact/deal
- A **Today** view: overdue, due today, upcoming
- Quick "follow up in…" buttons on any contact (tomorrow, 3 days, 1 week, custom)
- Daily digest email (optional)

### 3.4 Deals (pipeline)
- A deal has a title, contact/organisation, value, currency, expected close date, stage and owner
- One pipeline in 1.0 with editable stages; Won and Lost (with a reason) are fixed
- Kanban board plus a list view
- *Open question:* keep deals in 1.0, or ship 1.0 as contacts + timeline + tasks only?

### 3.5 Email (one-to-one)
- Compose and send a single email from a contact's page through the account's SMTP or provider
- Reusable snippets/templates with merge fields
- Sent emails are logged on the timeline
- This is the groundwork that sequences are built on

### 3.6 Search, views and lists
- Global search across contacts, organisations, deals and notes
- Saved filters ("Leads with no activity in 14 days", "Clients in WA")
- Sort and choose columns in list views

### 3.7 Users and access
- StudioHub sign-in; Owner and User roles, as in MailStudio and LedgerStudio
- Each record has an owner; "My contacts" / "All contacts" views
- Every change is recorded (who, what, when) in an audit trail

---

## 4. Integration with the other Studio apps

### 4.1 Shared contacts — the key decision

FormStudio's plan left the "shared contacts layer across apps" until later. **The proposal is that ClientStudio becomes that layer.**

- When ClientStudio is installed, it is the source of truth for people and organisations.
- Other apps still work on their own without it. When it is present, they look up and create contacts through its API and send it events.
- StudioHub tells each app whether ClientStudio is available for the account.

### 4.1a Consent and suppression (decided 27 Nov 2026)
ClientStudio also owns **consent, unsubscribes and do-not-send flags**. MailStudio keeps a local copy and stays in step with ClientStudio by events, not by rebuilding lists periodically:

- **"No" wins.** An email is blocked if *either* app says no: an unsubscribe in either app, a do-not-send flag, or a hard bounce or spam complaint.
- **Unsubscribe in a MailStudio email:** MailStudio records it locally straight away, so it's honoured even if ClientStudio is down, then sends it to ClientStudio.
- **Do-not-send set in ClientStudio:** ClientStudio pushes it to MailStudio by webhook within seconds.
- **Send-time check:** MailStudio checks its local suppression copy immediately before each send, for campaigns and series alike.
- **Nightly reconcile:** a full comparison runs as a safety net, fixes any drift, and logs what it fixed. It is not the main sync.
- **Lists from the CRM:** a ClientStudio saved filter or tag can be linked to a MailStudio list. Membership changes sync by event as contacts change, again not by periodic rebuild. Contacts are only added to marketing lists with recorded consent.
- **Standalone MailStudio** (no ClientStudio installed) keeps owning its own subscribers and suppression, as it does today.

A periodic rebuild was rejected because it leaves a gap between an unsubscribe and the next rebuild, and a campaign sent in that gap would reach someone who has opted out. The Spam Act gives up to 5 business days to process an unsubscribe, but sending anything after one is still a trust problem.

### 4.2 Per-app integration

| App | Into ClientStudio | Out of ClientStudio |
|---|---|---|
| **FormStudio** | Submission creates/updates a contact, logs an activity, can enrol them in a sequence | — |
| **BookingStudio** | Booking creates/updates a contact, logs a meeting, can stop or start a sequence | "Send booking link" from a contact |
| **LedgerStudio** | Quotes, invoices and payments appear on the timeline; invoice paid can mark a deal Won | Deal Won → create the customer and a draft quote or task in LedgerStudio |
| **MailStudio** | Campaign and series sends, opens, clicks and unsubscribes appear on the timeline; series step/finished events | Add a contact or saved filter to a list (only with recorded consent); enrol a contact in a series |
| **StudioHub** | Sign-in, users, roles, app switcher | — |
| **DashboardStudio** (future) | — | Pipeline value, new leads and task stats |

### 4.3 Mechanism
- **Inbound:** `POST /api/v1/events` with source app, event type, contact identity (email/phone) and a payload with a link back. ClientStudio matches the contact or creates one.
- **Lookup:** `GET /api/v1/contacts?email=…` so other apps can show "This person in ClientStudio".
- **Outbound:** webhooks for contact.created, deal.won, etc., so other apps react without polling.
- App-to-app trust comes from StudioHub-issued service tokens per account.

---

## 5. Out of scope for 1.0
- Multiple pipelines
- Two-way calendar sync (BookingStudio covers booking)
- Full mailbox sync and reply detection (comes with sequences)
- Lead scoring, AI summaries, phone dialler, SMS
- Marketing automation (that stays in MailStudio)

---

## 6. Iteration plan

| Version | Contents |
|---|---|
| 0.1 | Project skeleton on the MailStudio stack, StudioHub auth, people CRUD, SQLite schema |
| 0.2 | Organisations, lifecycle stages, tags, custom fields |
| 0.3 | Activity timeline: notes, calls, meetings; audit trail |
| 0.4 | Tasks and Today view, follow-up buttons, daily digest |
| 0.5 | Deals and pipeline (kanban + list) |
| 0.6 | CSV import/export, dedupe and merge, saved filters, global search |
| 0.7 | One-to-one email: SMTP/provider settings, compose, snippets, timeline logging |
| 0.8 | **Personal sequences:** builder, enrolment, Due today review queue, auto-send, stop rules, task steps; **IMAP mailbox sync with stop on reply**, received email on the timeline |
| 0.9 | Integration API (events, lookup, webhooks); FormStudio, BookingStudio, LedgerStudio and MailStudio hooks; sequence triggers from other apps; "Add to MailStudio series" and "Wait until series finished" steps |
| 1.0 | Polish, docs, installer at clientstudio.getstudioapps.com, StudioHub listing |

---

## 7. Open questions
None at present.

## 8. Decisions
- **27 Nov 2026:** new personal sequence steps default to *Review first*; each step can be switched to *Auto-send*.
- **27 Nov 2026:** name is **ClientStudio**.
- **27 Nov 2026:** ClientStudio owns contacts for all Studio apps (§4.1), plus consent, unsubscribes and do-not-send flags, synced to MailStudio by events with "no" winning (§4.1a).
- **27 Nov 2026:** deals are in 1.0.
- **27 Nov 2026:** stop on reply ships with personal sequences, so IMAP sync moves into 0.8.
- **27 Nov 2026:** MailStudio Series has no set release. When CRM work reaches the series steps (0.9), the CRM checks whether Series exists. If it doesn't, the Series S1–S5 work is added to the schedule ahead of those steps.
- **27 Nov 2026:** scheduled email is split. Drip series (same content, from the business) go in MailStudio as "Series". Personal follow-up sequences go in the CRM, which can enrol contacts in a MailStudio series (§2).
