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

On its own address, or beside the other Studio apps at `/contact/`. See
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

## Design

See `docs/`: the CRM design, the iteration plan, and the StudioHub tabs and Campaign Series
designs it works with.

## Licence

MIT © Gavin Melhuish
