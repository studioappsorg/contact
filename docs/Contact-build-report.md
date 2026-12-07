# Contact 0.1 → 1.0: build report

Built in order from `Contact-iterations.md`. Each iteration was tested before the next
one started, then committed and tagged (`v0.1.0` … `v1.0.0`).

## What was tested

| Check | Result at 1.0 |
| --- | --- |
| Server tests (pytest) | 86 pass |
| Lint and format (ruff), types (mypy strict, tsc) | Clean |
| Browser tests (Playwright, Chrome), one per iteration | 10 of 10 pass, run again at 1.0 |
| 0.9 browser test against a real Campaign | Pass: connect, link a tag to a list, sync, unsubscribe there → do-not-email here |
| Accessibility (axe: WCAG 2 A/AA and best practice) | 0 issues on 13 screens, light and dark, desktop and phone |
| Upgrade from every 0.x release | Pass for 0.1 to 0.9: data made by each old version opens, migrates and works |
| Speed with 20,000 people | Every list, board and search answers in under 25 ms; CSV export of all 20,000 takes 4 s |
| Installer | `bash -n`, shellcheck, dry runs in both modes, both Caddyfiles validated by Caddy, and the shared `/contact/` route tested live through Caddy |

## Decisions made while building

- **The shared address.** Studio apps on one server share `/opt/studio`: one Caddy, a
  `studio` Docker network, and one route file per app in `/opt/studio/apps/`. The first app
  installed creates it. Campaign, Ledger and the others need the same `--shared`
  option in their installers to join it.
- **Dark theme blue.** White text on the family's dark-theme blue (`#3b7dd8`) fails WCAG
  contrast. Contact uses `#2f6cc4` for buttons in the dark theme, and since 0.3.0 `#3573cc`
  for hover (`#3b7dd8` failed there too). The other apps have the same problem and could take the same fix.
- **Webhooks can't call private addresses** (localhost, 10.x, 192.168.x and so on), so an
  account owner can't use "Test" to probe the server's own network. The Campaign
  connection is exempt, because on a shared server it usually is localhost.
  `CONTACT_ALLOW_PRIVATE_WEBHOOKS=1` turns the check off for testing.
- **Account restores** copy the backup into the live database with SQLite's online backup
  API. Files are not swapped under open connections. What was there is saved first.
- **The installer image** is `ghcr.io/studioappsorg/contact:latest` until 1.0 (since C3; the
  ClientStudio installer asked for a `:1` tag under the old owner).

## Not tested here

- **The installer has not been run on a real server.** This environment has no Docker
  daemon. Do a first install on a test VPS before publishing
  `contact.getstudioapps.com/install.sh`.
- **Email has not been tested against real providers.** SMTP was tested against a local
  mail sink, and IMAP against a fake mailbox.

## Waiting on other apps

| What | Until then |
| --- | --- |
| StudioHub sign-in | Behind StudioHub (`STUDIO_HUB=on`) the hub signs people in; on its own Contact uses its own login. See `Contact-StudioHub-Plan.md` (C2–C8). |
| Campaign Series (S1–S5 in `Campaign-Series-design.md`) | Sequence steps that hand over to a Series wait, saying "This Campaign doesn't have Series yet." Series needs scheduling. |
| Campaign pushing events | Contact pulls unsubscribes, bounces and complaints every 5 minutes, and pushes its own every minute. |
| Ledger, Forms, Timekeeper | Their side is to send `POST /api/v1/events` (with an API key) and to listen to webhooks. Contact's side is done and tested. |

## Since 1.0

ClientStudio 1.0 became Contact 0.1.0 on 7 Dec 2026, and versions restarted.

| Release | What changed |
| --- | --- |
| 0.1.0 | Renamed throughout |
| 0.2.0 | Runs behind StudioHub; the shared Caddy installer, which CI now runs for real |
| 0.3.0 | Business settings from StudioHub, needs attention and search, events, actions for automations |

At 0.3.0: 172 server tests and 10 tests behind a real StudioHub pass. axe finds no WCAG A or AA
issues on 13 screens, in light and dark, with a main button hovered.

## Files outside the repository used for testing

The browser tests, the accessibility run, the upgrade test and the benchmark lived in the
build environment (`e2e/`, `upgrade/`, `bench/`), not in the repository. They can be added
under `tests-e2e/` if you'd like them kept.
