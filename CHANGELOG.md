# Changelog

## 0.6.0

- **Fits the screen it's on**, as AstrologyStudio does: Contact scales itself to the window, a
  little smaller on a small laptop (down to 80%) and larger on a big screen (up to 140%), so a
  screen shows in full with nothing cut off and no empty space around it. It follows the window as
  you resize it. Phones keep their own size, and printing is always at 100%.
- **Text size**, in StudioHub's Appearance: Fit to screen (the standard), or a set 90%, 100%, 115%
  or 130%, for that device. Contact follows it.
- Uses @studioapps/ui 0.7.0.

## 0.5.0

- **The Demo module's sample business** (StudioHub 0.10.0 and the Demo module): Contact loads
  Swan River Yoga's people, workplaces, timeline, deals, tasks and follow-up sequences when
  StudioHub asks (`GET` and `POST /_studio/accounts/{account}/demo[/load]`, format 1 from
  studioappsorg/demo `docs/formats/contact.md`). Only into an empty account, or in place of the
  sample data on a reset. Nothing is emailed or reported while loading. The manifest says
  `"demo": {"format": 1}`.
- Tests: the sequence tests no longer fail on weekends (their steps don't wait for Monday).

## 0.4.6

- **More answers**, at the bottom of How to on every screen, opens Help.
- **First steps**, straight after setting up and again from Help: your first person, your email (unless StudioHub sends it), and a follow-up sequence, each done on the page.

## 0.4.5

- **Lists in popups fill the popup** instead of showing three rows, and nothing in a popup scrolls:
  more rows are on the next page. (studioapps-common 0.4.1)

## 0.4.4

- **Records open in a popup over their list**, so closing one leaves you where you were. Their
  addresses still work.

## 0.4.3

- **Behind StudioHub, nobody has to set up email.** Emails to clients go through StudioHub, from the
  business's address with your name on it, and replies come to you. Anyone with a mail server of
  their own in Contact keeps using it.

## 0.4.2

- Nothing to see: the database, error and StudioHub code every Studio app had a copy of now comes
  from studioapps-common 0.4.0.

## 0.4.1

- **Fixed:** while Contact waited for a slow mail server, nobody else in the account could save
  anything. Emails are now sent without holding up saving (migration 014).
- If Contact is stopped part-way through a sequence's email, it isn't sent again by itself: it
  waits in Emails to check, saying that it may or may not have gone.

## 0.4.0

An app, not a web site: on a computer the window doesn't scroll.

- **Side panels on every screen:** what to do next and what's coming up on the left, How to on the
  right. Help moves there from the menu, and the getting-started list to the left.
- **Tabs.** Settings is Business, Email, Stages and fields, Studio apps, Website, Webhooks and keys,
  and Backups. A person, an organisation, a deal and a sequence have tabs too, and so do Today,
  People, Deals and your email. Old addresses still work.
- **Boxes** for adding and changing people, organisations, deals, sequences and their steps, tasks,
  notes and calls, emails, filters, rules, webhooks, keys and users. Longer ones go a step at a
  time, and ask before losing what you typed.
- **Our own "Are you sure?" boxes** in place of the browser's. Merging duplicates, suspending an
  account and stopping someone's sequence now ask too.
- **Pages** in place of "Show more". `GET /people`, `/organisations`, `/deals` and the timelines
  take an `offset`, and then give a `total`. Without it they answer as before.
- **The deals board fits the window**; a long column scrolls by itself. Importing goes a step at a time.
- **Behind StudioHub,** Users leaves the menu, and email set-up leaves Settings, unless clients'
  email already goes through a mail server set up there.
- Uses the shared kit, `@studioapps/ui` 0.3.0.
- **Fixed:** a deal's value couldn't have cents. Searching from the top of the People screen did nothing.

## 0.3.0

- CI checks every address against studio-checks, as the other apps do.
- **Shared business settings** (C5). Behind StudioHub, the business name, time zone, currency,
  date format, first day of the week and role names come from the hub's Business screens, and
  show read-only in Contact with "Change in StudioHub". A field the hub leaves blank stays
  Contact's own. The account now shows the business's name, not its username. Daily digests are
  sent by the hub. On its own install nothing is locked, and Contact gains the date format and
  role name settings.
- **Needs attention and search everywhere** (C6). StudioHub's left panel shows your overdue
  tasks, today's, and sequence emails waiting for you to check; owners also see steps waiting
  for Campaign and a Campaign connection that isn't working. The hub's Ctrl+K finds people,
  organisations and deals.
- **Events to StudioHub** (C7): people added or changed, consent changes
  (`contact.consent_changed`), deals won or lost, tasks done and sequences started show in the
  hub's activity feed and can start automations. Each is saved with its change and sent within a
  second or two, or for up to a day if the hub's away. Importing a file doesn't report each person.
- **Actions for StudioHub's automations** (C8): `contact.upsert`, `contact.find`, `note.add`,
  `tag.add` and `contact.suppress`. Each happens once per automation step, however often the
  hub retries, and the timeline says "by automation: …". Upserting fills in what's blank and
  never overwrites; suppressing only ever restricts.
- Webhooks' bodies gain `type` and `occurred_at`, StudioHub's names for `event` and
  `created_at`, which stay. Their event names haven't changed.
- Fixed: in the dark theme, a main button's text was too faint against it while hovered.
- Fixed: behind StudioHub nobody could reach their mail account, digest or snippets, because
  the whole "Your login" screen was hidden. They're now under **Your email**.

## 0.2.0

- **Behind StudioHub** (`STUDIO_HUB=on`, C2): the hub signs people in and names the account on
  every request, and Contact believes its `X-Studio-*` headers only from the gateway
  (`STUDIO_GATEWAY_IPS`). Each hub account is an account here with the hub's id, its data in
  the hub's account folder, `<data>/<account>/contact/`; logins, sessions and API keys are in
  `<data>/_apps/contact/`. People arrive with the hub's role (Owner, or Member, a user here);
  there's no login, Log out, password or account switching, and Users is read-only. The hub's
  calls at `/_studio/` (manifest, health, provision, people, sessions, sync, Home figures,
  moving logins over) are checked against its signing keys. The website enquiry form and API
  keys still work with nobody signed in, each only in its own account. The worker goes through
  every account in turn, and stops for one the hub switches Contact off for.
- The StudioHub bar (`/_hub/bar.js`) replaces the tab bridge (`studio-bridge`), which is gone.
- The same email can belong to people in two hub accounts (main database migration 002).
  The install's own logins are still one per email.
- Fixed: the app bar still said ClientStudio.
- **New installer** (C3), like the other Studio apps': Contact runs behind the server's shared
  Caddy (studio-edge, pinned by its SHA-256) in `/opt/studioapps/contact`, so other Studio apps
  can share the server. It replaces ClientStudio's installer, with its own Caddy, the
  `--shared` `/opt/studio` setup and the `:1` image tag (which a 0.x release doesn't have):
  it runs `ghcr.io/studioappsorg/contact:latest`. The `contact` command on the server backs up
  and restores every account, lists them and makes API keys. `install/server-test.sh` runs
  the real installer in CI.

## 0.1.0

- First release as **Contact** (formerly ClientStudio). Versions restart at 0.1.0: the
  ClientStudio 0.1–1.0 builds below were never released, and their entries are kept as
  history.
- Releases start from the browser: Actions → Release → Run workflow, on `main`, with the
  version. The release creates its own tag.
- Renamed throughout: the `studioapps.contact` package (`studioapps-contact`), the `contact`
  command, `CONTACT_*` settings, `contact.db`, and `/contact/` beside StudioHub. The other
  apps go by their new names: Campaign, Ledger, Forms and Timekeeper (app key `timekeeper`,
  formerly `booking`). Consent changes from Campaign are recorded as `campaign`.
- The app listens on port 8080 in its container, like the other Studio apps.
- F5 in VS Code works on a fresh copy, on a Mac or Windows: it sets up `.venv` and the web
  app's packages when needed, runs the server on port 8130 and rebuilds the web app as you
  save.

## ClientStudio history (never released)

### ClientStudio 1.0.0

- One-line installer (`install/install.sh`): on its own address with its own Caddy, or
  beside the other Studio apps at `studio.<domain>/clients/`, sharing one Caddy in
  `/opt/studio`. A `clientstudio` command on the server for status, updates, backups,
  restores, logs, password resets and API keys, and a daily backup kept for two weeks.
- Backups: owners download a backup of their account, or restore one, in Settings →
  Backups (what's there is saved on the server first; older backups are brought up to
  date). `clientstudio backup` and `restore` cover the whole install.
- Getting started on Today: a checklist (people, email, a sequence, MailStudio, your
  website) that ticks itself off, and can be hidden.
- Help: how everything works, in short, with the keyboard shortcuts.
- Phones: the sections are one row that scrolls sideways; tighter spacing; lists and
  rows wrap instead of overflowing.
- Accessibility: every screen passes axe (WCAG 2 A and AA) in light and dark, desktop and
  phone. Muted text and the dark theme's buttons are a little darker to meet contrast.
- Settings has a row of section links. Empty lists say what goes there and how to start.
- Security: a strict Content Security Policy for the app page; webhooks can't call
  localhost or private networks; API keys can be replaced and webhook secrets renewed in
  place; `clientstudio reset-password` for someone who's locked out.
- Faster People lists sorted by newest or recently changed (new indexes), measured with
  20,000 people: every list and board answers in under 25 ms.
- Upgrading from every 0.x release is tested.

### ClientStudio 0.9.0

- MailStudio connection (Settings → Studio apps): do-not-email and withdrawn marketing here
  suppress people there; unsubscribes, bounces and spam reports there become do-not-email
  here. "No" always wins. Checked every minute, with Sync now.
- Linked lists: everyone with a tag, or in a saved filter, who agreed to marketing is kept on
  a MailStudio list. People ClientStudio took off a list aren't marked as unsubscribed.
- Events API (`/api/v1/events`) for LedgerStudio, FormStudio, BookingStudio and MailStudio:
  each event finds or adds the person and lands on their timeline with an "Open in…" link.
- Contacts lookup and upsert, and a suppressions feed, for the other apps.
- Rules for what happens when something arrives: set a stage, add tags, start a sequence.
- Webhooks: signed (HMAC-SHA256), retried for a day, with a test button and delivery counts.
- Your website: an enquiry endpoint for listed sites only (CORS, honeypot, rate limit), with
  tags and a stage for new enquiries, and a ready-made form to paste in.
- Sequence steps that use a MailStudio Series wait until MailStudio has Series.

### ClientStudio 0.8.0

- Personal sequences: steps (email or task) a number of days after the step before or after
  they start, at a time of day in the person's time zone, weekdays only if you like.
- Email steps are "Review first" by default: on the day, a draft (merge fields filled in)
  waits in Today → "Emails to check and send" to be made right for the person, then sent
  from your address, or skipped. "Auto-send" steps go as written, within the sequence's
  business hours. A review step sent late moves the later steps on.
- Add people from their page or everyone in the current People list; edit an upcoming email
  just for them, pause, carry on or stop; their page shows where they're up to.
- Stops: when they reply (read from your mailbox over IMAP), when their deal is won or lost,
  when they ask not to be contacted or emailed, when an email bounces, or by hand.
- Replies from people in ClientStudio show on their timeline (quoted text trimmed); the
  mailbox is only read, never changed.
- Sequence page: settings, step builder, results (in it now, finished, replied, stopped).
- The StudioHub badge includes drafts waiting to be sent.
- Fixed a style clash that left a shadow under person pickers.

### ClientStudio 0.7.0

- One-to-one email from a person's page, from your own address: through your own mail
  server or provider (Gmail, Microsoft 365, Postmark, Mailgun, SMTP2GO, AuthSMTP presets)
  or the business's sending settings; signature; optional Bcc to yourself.
- Merge fields ({{first_name}}, {{organisation}}, {{my_name}}, custom fields…), snippets
  (shared reusable emails), link an email to a deal, reply in the same thread.
- Sent emails go on the timeline (and count as contact); failed sends are kept with the
  mail server's reason. Do-not-contact and do-not-email block sending.

### ClientStudio 0.6.0

- Import people from CSV: columns matched automatically (editable), organisations found or
  created, stage, tags, address, consent and custom fields; "check first" dry run; existing
  people matched by email or phone and filled in, skipped or added again. 5,000 rows in about
  a second; the whole file goes in or none of it.
- Export people (the current filter), organisations and deals as CSV, with custom fields.
- Duplicates: people sharing an email, phone or name, side by side; merge keeps every email,
  phone, address, tag, field, organisation, note, task and deal, and the most careful consent.
- Global search in the app bar (press /): people, organisations, deals, notes and calls.
- Filter builder (all/any of: stage, tag, owner, permission, last contact, added, open deals
  or tasks, name, job title, email, phone, address, custom fields) and shared saved filters,
  e.g. "Leads with no contact in 14 days". Sort by longest since contact.

### ClientStudio 0.5.0

- Deals: title, value and currency, person and/or organisation, expected close, owner, notes.
- Pipeline with editable open stages (each with a likelihood) and fixed Won and Lost;
  removing a stage moves its deals; editable list of reasons deals are lost.
- Board: drag deals between stages and up and down; column counts and totals; won and lost
  in the last 30 days. List view with open/won/lost/all and search; mine or everyone's.
- Deal page: stage steps, Won, Lost (with a reason), Reopen; tasks and timeline for the deal;
  changes logged on the deal, its person and organisation.
- Deals panels on person and organisation pages.

### ClientStudio 0.4.0

- Tasks: title, notes, due date and optional time (in the account's time zone), priority,
  assignee, linked to a person, organisation or deal; tick off, reopen, reschedule, delete.
- Today screen (the new home): Overdue, Today, Coming up, No date; mine or everyone's;
  recently done. Ticking a task off logs it on the linked record's timeline.
- "Follow up in…" buttons (tomorrow, 3 days, a week, other) and a tasks panel on every
  person and organisation page (an organisation's includes its people's).
- StudioHub tab badge: your overdue + due-today count, kept up to date.
- Email sending settings (any SMTP service), with a test send.
- Daily digest email per user (opt-in, chosen hour), only on days with something due.

### ClientStudio 0.3.0

- Activity timeline on people and organisations (an organisation's includes its people's):
  notes, calls (direction, minutes) and meetings, logged from a quick-log bar, back-datable,
  editable; filter chips by type; newest first with paging.
- System entries for changes that matter: added, stage changed, owner changed, joined an
  organisation, contact permissions changed.
- "Last contact" kept per person and organisation (for follow-up filters in 0.6).
- The person's notes become "Background"; day-to-day notes go on the timeline.
- Change history (audit trail) on every record, from 0.1, now covering activities too.

### ClientStudio 0.2.0

- Organisations: details, address, tags, custom fields, owner; people linked with a role.
- Lifecycle stages (Lead → Prospect → Client → Past client), editable, coloured and ordered;
  removing one moves its people to another.
- Tags on people and organisations; rename (onto another merges), delete, counts.
- Custom fields for people and organisations: text, number, date, choice, yes/no; archive.
- Consent: do not contact, do not email, marketing consent — each change kept with its source.
- People list filters: stage, tag, organisation, consent; person page stage switcher.

### ClientStudio 0.1.0

- Project on the MailStudio stack: FastAPI + SQLite, Preact web app, Docker image, CI.
- First-run setup, login, accounts (one database each), users with Owner/User roles, API keys.
- People: names, several emails/phones/addresses with a primary, owner, time zone, notes;
  search by name, email, phone or job title; keyset paging; soft delete; change history.
- Runs standalone or under a base path (`/clients/`) beside StudioHub.
- StudioHub tabs: embedded mode (hub chrome hidden), studio-bridge messages (title, route,
  dirty, badge, open, keys), theme from the hub, `frame-ancestors 'self'`.
