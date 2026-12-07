# Contact — repository and StudioHub module plan

Version 0.5 · 7 Dec 2026

ClientStudio 0.1–1.0 was built on 27 Nov 2026 (FastAPI, SQLite, Preact). That was before the
December renames, the shared Caddy (studio-edge), the `studioapps.*` namespace package, GHCR under
`studioappsorg` and studio-checks. This plan brings it into line with Forms, Timekeeper, Ledger and
Campaign, so StudioHub can list, install and run it. It changes how the app is named, packaged and
signed in to. It doesn't change what the app does.

## 1. Names

| | Value |
|---|---|
| Product name | **Contact** (formerly ClientStudio) |
| Repository | `studioappsorg/contact` |
| Image | `ghcr.io/studioappsorg/contact` |
| Hub slug and path | `contact` → `studio.<domain>/contact`, hosted `<account>.getstudioapps.com/contact` |
| Install address | `https://getstudioapps.com/contact` |
| Python package | `studioapps.contact` (distribution `studioapps-contact`) |
| Command | `contact` |
| Settings | `CONTACT_*` |
| Database | `contact.db` |
| Container port | 8080, as for the other apps |
| Dev port (F5) | 8130 (Forms 8110, Timekeeper 8120) |
| Version | `0.1.0`, the first release (decided 7 Dec; versions restart, ClientStudio was never released). 0.1.0 was released on 7 Dec, so the first release StudioHub offers (C4) is 0.2.0 |

ClientStudio was never released, so nothing needs the old image names. `ClientStudio`,
`clientstudio`, `CLIENTSTUDIO_*` and the `/clients/` path go on the retired list in studio-checks.
The ClientStudio git tags `v0.1.0`…`v1.0.0` are not pushed: they would clash with Contact's own.

## 2. Iterations

| | Work | Done when | Status |
|---|---|---|---|
| C0 | Repository: the ClientStudio history pushed from `ClientStudio-1.0.0.bundle`; CI; release from the browser (Actions → Release → Run workflow) | CI green on `main` | Done 7 Dec (PR #1) |
| C1 | Renames: `studioapps.contact`, `CONTACT_*`, `contact` command, `/clients/` → `/contact/`; MailStudio → Campaign, LedgerStudio → Ledger, FormStudio → Forms, BookingStudio → Timekeeper in the app, its API and its integrations; F5 on a Mac (`scripts/dev.mjs`), `.vscode` as Forms' | All existing tests pass; F5 opens the app | Done 7 Dec (PR #2); released as 0.1.0 |
| C2 | Behind StudioHub (`STUDIO_HUB=on`): the same contract as Forms' and Timekeeper's `hub.py`. Gateway headers believed only from `STUDIO_GATEWAY_IPS`; account folder `<data>/<account>/contact/` (database, backups); `/_studio/` calls (manifest, health, provision, people, sessions, sync, stats, moving logins over); logins, passwords and people become the hub's (no Log out, read-only Users); the hub's bar replaces `studio-bridge.js`; the worker (sequences, IMAP stop on reply, daily digest) runs each account in turn | Unit tests, plus `tests/live` behind a real StudioHub and Caddy, in CI | Done 7 Dec (PR #3) |
| C3 | Installer on studio-edge in `/opt/studioapps/contact` (pinned edge by SHA-256), replacing the old `--shared` `/opt/studio` setup and the `:1` image tag; `install/server-test.sh` | Dry run and shellcheck in CI | Done 7 Dec (PR #4); `install/server-test.sh` also runs in CI |
| C4 | Release `v0.2.0`, studio-checks entry, StudioHub catalog entry, website redirect | `check.py live` green; Contact offered in Account > Apps | Done 7 Dec: 0.2.0 released; studio_hub #38, studio-checks #7 and #8, contact #6; redirect live |
| C5–C10 | What's left: settings, attention and search, events, actions, tidy-ups, release 0.3.0 | Section 6 | |

## 3. Specific to Contact

- **Public paths.** Unlike Forms, Contact has few customer-facing pages. Candidates: the unsubscribe
  and preference page linked from sequence emails, and `POST /api/v1/events` for the other apps (API
  key). Everything else is a team page, framed by the hub only (`SAMEORIGIN`).
- **Contact owns people for all Studio apps.** Forms, Timekeeper and Ledger send events to
  `/contact/api/v1/events` and listen to its webhooks. Those changes live in their repositories and
  aren't part of C0–C4.
- **App keys.** Contact uses the hub's slugs for the other apps: `mail` (Campaign), `ledger`,
  `forms`, `timekeeper`. Timekeeper's was `booking` before C1; a person's *source* stays `booking`.
- **Calls to Campaign.** Forms refuses the Studio network for outgoing calls. Contact has to reach
  Campaign for the unsubscribe sync and for enrolling people in a Series, so it needs an allowed
  route to other apps on the same hub, either through the hub (its automations, F6) or through a
  named exception.
- **Roles.** Contact's own roles, mapped the same way as Forms' (`owner`, `member`), unless Contact
  needs more.
- **Still waiting on others.** Campaign Series doesn't exist yet, so sequence steps that hand over to
  a Series keep waiting with an error message, as in ClientStudio 1.0.

## 4. How C2 was done

- **Two databases, as before.** Contact keeps a main database (logins, sessions, accounts, API
  keys) and one per account. Behind the hub the main one is in the app's own folder,
  `<data>/_apps/contact/contact.db` (the hub gives each app one; Campaign keeps its people
  there too), and each account's is in the hub account's folder,
  `<data>/<username>/contact/contact.db`, with its backups beside it. The folder comes from the
  username the hub named, stored with the account (`accounts.hub_name`), never from a request.
- **Accounts.** A hub account is an account here with the hub's id (`acc_…`, the same form as
  Contact's own). One the hub deletes and makes again under the same username is a new account.
  Deprovisioning suspends it, so its sequences, digests and syncing stop; provisioning again
  resumes it.
- **People.** A hub person is a login with the hub's id (`users.hub_user_id`) and no password.
  The same email can be a person in two hub accounts, so migration 002 rebuilds `users` with
  emails unique only among the install's own logins. Someone the hub takes Contact from is
  switched off (`users.active = 0`), so their records still show their name. Roles: the hub's
  Owner is `owner` here, its Member is `user`.
- **Sessions.** One per person per account, made by the server from the gateway's headers and
  never sent to the browser, with the hub's security token as its own, so the rest of the app
  works unchanged.
- **Hub-only.** Setup, login, logout, passwords, your name, Users changes, and making, opening,
  suspending or listing accounts answer 409 `managed-by-studiohub`. The web app hides them.
- **Public paths.** `/a/` (the enquiry form, which checks the address's account is the
  gateway's) and `/api/v1/` with an API key, which only works in its own account.
- **Home.** Figures: People, New people this week, Open deals, Tasks due or overdue. Search,
  needs-attention and automation actions (the hub's F7 recipes) are for later.

## 5. Open questions

1. ~~How Contact reaches Campaign behind the hub~~ Answered in C2: as on its own, through
   Campaign's public address with a Campaign API key. The gateway lets API-key calls to
   `/mail/api/v1/` through (Campaign's `api_paths`), so no exception to the Studio network is
   needed. The hub's automations (F6) may take over the Series hand-over later.

Decided 4 Dec: the name is **Contact**, singular, like Campaign, Ledger and Timekeeper.

## 6. What's left: C5–C10

C0–C4 put Contact behind StudioHub at **contract 2 with figures only**. The other apps have
since gained more of contract 2 (StudioHub-Functional-Design.md §4–§7, in `studio_hub/docs`),
and the hub's last iteration, F10, depends on Contact. C5–C10 close that gap, then release
0.3.0. Each one is a pull request into `main` with CI green, and works **behind the hub and on
its own** (STUDIO_HUB unset), as every Studio app must.

| | Work | Done when | Status |
|---|---|---|---|
| C5 | Shared business settings (hub F2) | The hub's Business settings reach Contact and show read-only in it; on its own, Contact's own settings work as before | Built 7 Dec |
| C6 | Needs attention and search everywhere (hub F4, F5) | The hub's left panel and Ctrl+K show Contact's items, filtered by role | Built 7 Dec |
| C7 | Events to the hub (hub F4, F6) | Contact's changes show in the hub's activity feed and can trigger automations | Built 7 Dec |
| C8 | Actions for automations (hub F6, F7, F10) | The hub's automations can upsert, find, note, tag and suppress people in Contact, once per idempotency key | Built 7 Dec |
| C9 | Tidy-ups | See C9 below | Built 7 Dec |
| C10 | Release `v0.3.0` and the catalog | 0.3.0 offered in StudioHub; studio-checks' daily run green | |

### Before starting

- **Repositories for the session:** `studioappsorg/contact` (push), and to read from:
  `studio_hub` (the contract, `docs/StudioHub-Functional-Design.md` §4–§7, and the catalog),
  `campaign` (the reference app: `hub.py`, `hubevents.py`, `actions.py`, `home.py`),
  `timekeeper` (`hub.py`, `hubactions.py`, `automation.py`, `home.py`, `search.py`) and
  `studioapps-common` (the `studioapps.settings` library, tag v0.2.1). C10 needs push to
  `studio_hub` for the catalog.
- **Run the hub locally for `tests/live`** as CI does (`.github/workflows/ci.yml`, job
  `studiohub`). If `pip install -e studio_hub/server` can't download studioapps-common's
  archive, clone `studioapps-common` at its tag, `pip install ./python`, then install the hub
  with `--no-deps` plus its listed dependencies.
- **Versions:** the work stays unreleased until C10. The changelog collects it under
  "Unreleased". Gavin merges each pull request and runs the release himself from Actions.
- **Keep the existing patterns:** Contact's `hub.py` (C2) is the place for `/_studio/` routes
  and the manifest; behaviour belongs in the modules the app's own screens and API already use,
  so the hub calls and the standalone app do the same thing (design §4.2).

### C5: Shared business settings (hub F2)

Campaign is the reference: `hub.py` (`uses_settings`, `GET` and `PUT
/_studio/accounts/{a}/settings`) and its settings store, using `studioapps.settings` from
studioapps-common (pin the same tag as Campaign, v0.2.1).

- Manifest: `"uses_settings": ["profile", "regional", "sending", "roles"]`.
- `GET /_studio/accounts/{a}/settings`: Contact's current values for those sections, so the hub
  can offer them when an account joins (design §5.4).
- `PUT /_studio/accounts/{a}/settings`: store what the hub sends, marked "from StudioHub",
  with its version. Pull on start-up and hourly as well, like the user sync (design §5.2).
- What each section does in Contact:
  - **profile:** the business name becomes the account's name, which fixes the account
    showing its username ("acme-clinic"; the hub doesn't send a name when it provisions).
  - **regional:** time zone (used for task due dates and digests, `clock.py`), date format
    and first day of the week.
  - **sending:** the account's sending setup for Contact's own system email (the daily digest).
    Personal sequence emails still go from each person's own mail account.
  - **roles:** the account's names for Owner and Member, shown in Users and the app bar.
- Screens: fields from the hub are read-only with a "Change in StudioHub" link; fields the hub
  doesn't cover stay editable. With STUDIO_HUB unset, the mark is ignored and everything is
  editable again with the last values.
- Tests: unit tests for both calls and the read-only marking; `tests/live` checks that a
  business name set in the hub's Business settings appears in Contact.

### C6: Needs attention and search everywhere (hub F4, F5)

Timekeeper is the reference: `home.py` and `search.py`, and the `attention` and `search` routes
in its `hub.py`. The hub's signed token carries the person (`user`) and their role in Contact;
**Contact filters by role**, so nobody sees in the hub what they couldn't open in Contact.

- Manifest: `"attention": true`, `"search": true`.
- `GET /_studio/accounts/{a}/attention?user=` returns `{"items": [{key, text, count, link, level}]}`:
  - your overdue tasks, and those due today;
  - sequence emails waiting for you to review ("Review first" steps, decided 27 Nov);
  - for owners: sequence steps stuck waiting (e.g. a Campaign Series hand-over that can't run
    yet), and the Campaign connection failing.
- `GET /_studio/accounts/{a}/search?q=&user=&limit=` returns `{"results": [{title, subtitle, link,
  kind}]}`: people, organisations and deals, using the same search as Contact's own search box
  (`GET /api/v1/search`). Members see what Contact shows members; owners see everything.
- Links are under `/contact/…`, like the Home figures' links.
- Tests: unit tests for both, including the role filter; `tests/live` checks that the hub's
  search finds a person made in Contact.

### C7: Events to the hub (hub F4, F6)

Campaign's `hubevents.py` is the reference: events go to `POST
/_hub/api/apps/contact/events` from a background thread after the change is saved, with
Contact's own event id so a repeat is harmless, in the contract 2 body (design §4.3: `id`,
`type`, `account`, `occurred_at`, `actor`, `data`, `caused_by`).

- Manifest `events`, each with a `summary` for the activity feed and an `example`:
  - `contact.created`, `contact.updated`;
  - `contact.consent_changed`: the hub's **Unsubscribe everywhere** recipe triggers on it.
    Contact's own webhooks call this `consent.changed`; keep that name for webhooks and add
    the hub's name (decide whether to rename the webhook event too; nothing outside uses it yet);
  - `deal.won`, `deal.lost`, `task.completed`, `sequence.enrolled` for the feed.
- People in event data use the shared Person shape (design §4.4), with `contact_id`.
- `caused_by` is set when the change came from an automation step (C8), so the hub's loop
  guard works.
- Webhooks keep working on their own install. Design §6.8 asks for the same contract 2 body for
  webhooks; changing their body is a breaking change for anyone using them today, so do it only
  with a note in the changelog (or send both shapes for a release).
- Tests: unit tests with the sender replaced (as Campaign's tests do); `tests/live` checks that
  a person made in Contact appears in the hub's activity.

### C8: Actions for automations (hub F6, F7, F10)

Timekeeper's `automation.py` (declared actions and their JSON Schemas) and `hubactions.py`
(running an action once per `Idempotency-Key`, recording the result) are the reference, with the
`do_action` route in its `hub.py`. The actions are the same operations Contact's API already
offers to API keys (`/contacts/upsert`, `/contacts/lookup`, `/events`, tags, activities).

| Action | Input | Returns |
|---|---|---|
| `contact.upsert` | a Person (design §4.4), optional `tags`, `source` (`{app, id, name}`), `consent` | `contact_id`, `created`, `url` |
| `contact.find` | `email` or `contact_id` | the Person, or `found: false` |
| `note.add` | `contact_id` or `email`, `text`, optional `source` | `activity_id` |
| `tag.add` | `contact_id` or `email`, `tags` | `contact_id`, `tags` |
| `contact.suppress` | `contact_id` or `email`, `reason` | `contact_id` (sets do-not-email) |

- **`contact_id` is Contact's person id** (`per_…`). The hub design's example showed `con_…`,
  from before Contact's ids were known; it's corrected in C9.
- Changes are made "by automation: <name>" (design §6.3), not by a person: the timeline and
  history say so.
- A repeated `Idempotency-Key` returns the first result and changes nothing.
- Events an action causes carry `caused_by` (C7).
- **For F10's "Bring in existing contacts"** the hub calls `contact.upsert` once per person from
  every app. Make sure it is quick enough for a few thousand calls, and matches by email
  without making duplicates (Contact's duplicate rules already apply).
- Tests: unit tests for each action, idempotency and validation; `tests/live` runs a hub
  automation (an event from a test app → `contact.upsert` → `note.add`) and checks the result
  in Contact, once only when the event is sent twice.

### C9: Tidy-ups

- The dark theme's blue fails contrast (noted in the hub design §3.6); fix it in Contact's
  styles.
- The usability pass with the shared UI kit (`@studioapps/ui`, design §3.8). StudioHub is the
  only user so far; adopt it only if the other apps have by then, otherwise leave it out.
- `docs/`: the hub design names `contact_id` as `con_…` (C8); the plan and the README reflect
  C5–C8; `docs/Contact-build-report.md` notes what changed since 1.0.
- Anything found while doing C5–C8.

### C10: Release 0.3.0 and the catalog

- Set the version to 0.3.0 (`server/pyproject.toml`, `server/studioapps/contact/__init__.py`,
  `web/package.json` and its lock), and move "Unreleased" in the changelog under 0.3.0. **The
  release workflow refuses to run until the code says the version it's asked for.**
- Gavin merges it and runs Actions → Release → Run workflow with `0.3.0`.
- Take the pushed image's digest from the release run's log (the `Digest` group of the image
  job, the manifest list), and open a pull request in `studio_hub` updating Contact's catalog
  entry (`catalog/catalog.json`: `version` and `image`).
- After the merge, studio-checks' **Addresses** workflow (Actions → Run workflow) should be
  green.

### What was decided while building

- **C5:** the hub gives its sending password only to Campaign, so Contact hands its digests to the
  hub to send. A field the hub leaves blank stays editable in Contact.
- **C6:** members see every record in Contact, so the hub's search finds the same for members as
  for owners. Only needs attention differs by role.
- **C7:** events are saved in the account's database with their change, then sent, rather than
  sent from memory as Campaign's are, so a restart doesn't lose one. Importing a file doesn't
  report each person. Webhooks keep `consent.changed`; only the hub's name is
  `contact.consent_changed`. The Unsubscribe everywhere recipe should check
  `event.unsubscribed`, because the event also fires when someone agrees to email.
- **C8:** matching by phone doesn't join two people whose emails differ. Suppressing someone
  Contact doesn't know succeeds with `found: false`.
- **C9:** the shared UI kit is left out: no other app uses it yet.

### Outside this repository (hub F7 and F10, for the hub's own sessions)

These need Contact's C7 and C8, but are built in the other repositories:

- **StudioHub F7:** the recipes gain their Contact steps when Contact is installed (New booking,
  Form answer to contact, Website sale, Unsubscribe everywhere).
- **StudioHub F10:** "Bring in existing contacts" (calls each app's `people.list` and Contact's
  `contact.upsert`), the shared Person shape throughout.
- **Campaign, Ledger, Forms, Timekeeper, Pages:** a `people.list` action, and keeping
  `contact_id` on their customers once known (still matching by email without Contact).
- **Campaign Series** (docs/Campaign-Series-design.md): until it exists, Contact's "Add to
  Campaign series" sequence steps keep waiting with an error message.
