# ClientStudio 0.1 → 1.0: build report

Built in order from `ClientStudio-iterations.md`. Each iteration was tested before the next
one started, then committed and tagged (`v0.1.0` … `v1.0.0`).

## What was tested

| Check | Result at 1.0 |
| --- | --- |
| Server tests (pytest) | 86 pass |
| Lint and format (ruff), types (mypy strict, tsc) | Clean |
| Browser tests (Playwright, Chrome), one per iteration | 10 of 10 pass, run again at 1.0 |
| 0.9 browser test against a real MailStudio | Pass: connect, link a tag to a list, sync, unsubscribe there → do-not-email here |
| Accessibility (axe: WCAG 2 A/AA and best practice) | 0 issues on 13 screens, light and dark, desktop and phone |
| Upgrade from every 0.x release | Pass for 0.1 to 0.9: data made by each old version opens, migrates and works |
| Speed with 20,000 people | Every list, board and search answers in under 25 ms; CSV export of all 20,000 takes 4 s |
| Installer | `bash -n`, shellcheck, dry runs in both modes, both Caddyfiles validated by Caddy, and the shared `/clients/` route tested live through Caddy |

## Decisions made while building

- **The shared address.** Studio apps on one server share `/opt/studio`: one Caddy, a
  `studio` Docker network, and one route file per app in `/opt/studio/apps/`. The first app
  installed creates it. MailStudio, LedgerStudio and the others need the same `--shared`
  option in their installers to join it.
- **Dark theme blue.** White text on the family's dark-theme blue (`#3b7dd8`) fails WCAG
  contrast. ClientStudio uses `#2f6cc4` for buttons in the dark theme, and keeps
  `#3b7dd8` for hover. The other apps have the same problem and could take the same fix.
- **Webhooks can't call private addresses** (localhost, 10.x, 192.168.x and so on), so an
  account owner can't use "Test" to probe the server's own network. The MailStudio
  connection is exempt, because on a shared server it usually is localhost.
  `CLIENTSTUDIO_ALLOW_PRIVATE_WEBHOOKS=1` turns the check off for testing.
- **Account restores** copy the backup into the live database with SQLite's online backup
  API. Files are not swapped under open connections. What was there is saved first.
- **The installer image** is `ghcr.io/gmelh/clientstudio:1`, matching MailStudio. If the
  repository lives under a different owner, change `DEFAULT_IMAGE` in `install/install.sh`.

## Not tested here

- **The installer has not been run on a real server.** This environment has no Docker
  daemon. Do a first install on a test VPS before publishing
  `clientstudio.getstudioapps.com/install.sh`.
- **Email has not been tested against real providers.** SMTP was tested against a local
  mail sink, and IMAP against a fake mailbox.

## Waiting on other apps

| What | Until then |
| --- | --- |
| StudioHub sign-in | ClientStudio uses its own login. The hub tab bridge (title, badge, theme, navigate) is in place. |
| MailStudio Series (S1–S5 in `MailStudio-Series-design.md`) | Sequence steps that hand over to a Series wait, saying "This MailStudio doesn't have Series yet." Series needs scheduling. |
| MailStudio pushing events | ClientStudio pulls unsubscribes, bounces and complaints every 5 minutes, and pushes its own every minute. |
| LedgerStudio, FormStudio, BookingStudio | Their side is to send `POST /api/v1/events` (with an API key) and to listen to webhooks. ClientStudio's side is done and tested. |

## Files outside the repository used for testing

The browser tests, the accessibility run, the upgrade test and the benchmark lived in the
build environment (`e2e/`, `upgrade/`, `bench/`), not in the repository. They can be added
under `tests-e2e/` if you'd like them kept.
