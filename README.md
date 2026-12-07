# Contact

A simple, self-hosted CRM for small businesses: the people and organisations you deal with,
everything that's happened with them, and what you need to do next. Everything you need and
nothing you don't. Part of [Studio Apps](https://getstudioapps.com).

- **Stack:** Python (FastAPI) + SQLite on the server, Preact in the browser — the same as Campaign.
- **Runs** on its own host, or under `/contact/` beside StudioHub, where it opens in a hub tab.
- **API first:** everything the web app does goes through the documented API at `/api/docs`.

## What it does

- **People and organisations** with stages, tags, custom fields, owners and a full timeline
  (notes, calls, meetings, emails, and events from the other Studio apps). Import, export,
  saved filters, duplicate finding and merging.
- **Contact permissions** for all the Studio apps: do-not-contact, do-not-email and marketing
  consent with its history. "No" always wins.
- **Tasks and Today**: follow-ups, a daily digest by email.
- **Deals** on a pipeline board, won and lost with reasons.
- **Email** from your own address (SMTP), replies read from your mailbox (IMAP).
- **Sequences**: personal follow-ups on a schedule from first contact, each email checked
  by you before it goes ("Review first"), stopped by a reply.
- **Studio apps**: Campaign lists and suppressions kept in step, an events API for
  Ledger, Forms and Timekeeper, signed webhooks, and your website's enquiry form.
- **Backups** of an account from Settings; of the whole install from the command line.

## Install

On an Ubuntu or Debian server:

```sh
curl -fsSL https://getstudioapps.com/contact | sudo bash
```

It runs on its own address behind the server's shared Caddy, which other Studio apps can share.
With the other apps behind one sign-in, add it from StudioHub instead. See
[install/README.md](install/README.md).

## Develop

Open the folder in VS Code and press **F5** (Run and Debug → *Contact*). The first time, it
makes the Python environment in `.venv` and installs the web app's packages (a minute or two);
after that it starts in seconds. The server builds the web app and rebuilds it as you save,
and your browser opens at http://localhost:8130 when it's ready. Stopping the debug session
stops the server.

You need Python 3.12 or newer and Node 22 or newer. On a Mac, `brew install python@3.13 node`.

*Server (Python breakpoints)* stops in Python breakpoints; use it once the first F5 has made
`.venv`.

Before pushing, run the task **check: everything (as on GitHub)**.

## Configuration

| Variable | Default | |
|---|---|---|
| `CONTACT_DATA_DIR` | `./data` | Databases and backups |
| `CONTACT_BASE_URL` | `http://localhost:8080` | Public scheme and host |
| `CONTACT_BASE_PATH` | `/` | `/contact/` beside StudioHub |
| `CONTACT_WORKER` | `1` | Run the background worker in the server |
| `CONTACT_FRAME_ANCESTORS` | `'self'` | Who may show the app in a frame |
| `CONTACT_TRUSTED_PROXIES` | `127.0.0.1` | Proxies whose forwarded client addresses are trusted |
| `CONTACT_ALLOW_PRIVATE_WEBHOOKS` | `0` | `1` lets webhooks call private addresses (for testing on your own machine) |

### Behind StudioHub

StudioHub runs Contact with these set, and Contact then shows no login screen of its own:
the hub signs people in, adds and removes them, and gives them their role (Owner or Member).

| Variable | |
|---|---|
| `STUDIO_HUB` | `on` |
| `STUDIO_BASE_PATH` | `/contact` (used instead of `CONTACT_BASE_PATH`) |
| `STUDIO_GATEWAY_IPS` | The shared Caddy's addresses: the only ones whose `X-Studio-*` headers count |
| `STUDIO_HUB_URL` | The hub's internal address, for its signing keys and its list of people |
| `STUDIO_APP_CREDENTIAL` | Contact's credential for the hub's API |

Contact also uses the hub's Business settings (name, time zone, date format, role names), sends
its daily digests through it, shows its tasks and emails to check in the hub's left panel, and
answers the hub's search. It reports what happens for the hub's activity feed, and automations
can add, find, note, tag and suppress people in it.

`CONTACT_DATA_DIR` is then the hub's data folder. Each hub account's data is in its own folder,
`<data>/<account>/contact/` (its database and backups); logins, sessions and API keys are in
`<data>/_apps/contact/`. On a hosted hub `CONTACT_BASE_URL` holds `{account}`, e.g.
`https://{account}.getstudioapps.com`. Without `STUDIO_HUB` Contact runs on its own as before.

## Design

See `docs/`: the CRM design, the iteration plan, the StudioHub plan (C0–C10) and the Campaign
Series design it works with.

## Licence

MIT © Gavin Melhuish
