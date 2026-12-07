# Contact — repository and StudioHub module plan

Version 0.2 · 7 Dec 2026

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
| Version | `0.1.0`, the first release (decided 7 Dec; versions restart, ClientStudio was never released) |

ClientStudio was never released, so nothing needs the old image names. `ClientStudio`,
`clientstudio`, `CLIENTSTUDIO_*` and the `/clients/` path go on the retired list in studio-checks.
The ClientStudio git tags `v0.1.0`…`v1.0.0` are not pushed: they would clash with Contact's own.

## 2. Iterations

| | Work | Done when | Status |
|---|---|---|---|
| C0 | Repository: the ClientStudio history pushed from `ClientStudio-1.0.0.bundle`; CI; release from the browser (Actions → Release → Run workflow) | CI green on `main` | Done 7 Dec (PR #1) |
| C1 | Renames: `studioapps.contact`, `CONTACT_*`, `contact` command, `/clients/` → `/contact/`; MailStudio → Campaign, LedgerStudio → Ledger, FormStudio → Forms, BookingStudio → Timekeeper in the app, its API and its integrations; F5 on a Mac (`scripts/dev.mjs`), `.vscode` as Forms' | All existing tests pass; F5 opens the app | This PR |
| C2 | Behind StudioHub (`STUDIO_HUB=on`): the same contract as Forms' and Timekeeper's `hub.py`. Gateway headers believed only from `STUDIO_GATEWAY_IPS`; account folder `<data>/<account>/contact/` (database, backups); `/_studio/` calls (manifest, health, provision, people, sessions, sync, stats, moving logins over); logins, passwords and people become the hub's (no Log out, read-only Users); the hub's bar replaces `studio-bridge.js`; the worker (sequences, IMAP stop on reply, daily digest) runs each account in turn | Unit tests, plus `tests/live` behind a real StudioHub and Caddy, in CI | |
| C3 | Installer on studio-edge in `/opt/studioapps/contact` (pinned edge by SHA-256), replacing the old `--shared` `/opt/studio` setup and the `:1` image tag; `install/server-test.sh` | Dry run and shellcheck in CI | |
| C4 | Release `v0.1.0`, studio-checks entry, StudioHub catalog entry, website redirect | `check.py live` green; Contact offered in Account > Apps | |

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

## 4. Open questions

1. How Contact reaches Campaign behind the hub (section 3).

Decided 4 Dec: the name is **Contact**, singular, like Campaign, Ledger and Timekeeper.
