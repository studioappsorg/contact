# ClientStudio

A simple, self-hosted CRM for small businesses: the people and organisations you deal with,
everything that's happened with them, and what you need to do next. Everything you need and
nothing you don't. Part of [Studio Apps](https://getstudioapps.com).

- **Stack:** Python (FastAPI) + SQLite on the server, Preact in the browser — the same as MailStudio.
- **Runs** on its own host, or under `/clients/` beside StudioHub, where it opens in a hub tab.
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
- **Studio apps**: MailStudio lists and suppressions kept in step, an events API for
  LedgerStudio, FormStudio and BookingStudio, signed webhooks, and your website's enquiry form.
- **Backups** of an account from Settings; of the whole install from the command line.

## Install

On an Ubuntu or Debian server:

```sh
curl -fsSL https://clientstudio.getstudioapps.com/install.sh | sudo bash
```

On its own address, or beside the other Studio apps at `/clients/`. See
[install/README.md](install/README.md).

## Develop

Open the folder in VS Code, run the task **setup: everything (run once)**, then press **F5**
(Run and Debug → *ClientStudio*). The web app builds and watches, the server starts with its
worker, and your browser opens at http://localhost:8090.

The second launch configuration runs the app under `/clients/`, as it runs beside StudioHub.

Before pushing, run the task **check: everything (as on GitHub)**.

## Configuration

| Variable | Default | |
|---|---|---|
| `CLIENTSTUDIO_DATA_DIR` | `./data` | Databases and backups |
| `CLIENTSTUDIO_BASE_URL` | `http://localhost:8090` | Public scheme and host |
| `CLIENTSTUDIO_BASE_PATH` | `/` | `/clients/` beside StudioHub |
| `CLIENTSTUDIO_WORKER` | `1` | Run the background worker in the server |
| `CLIENTSTUDIO_FRAME_ANCESTORS` | `'self'` | Who may show the app in a frame |
| `CLIENTSTUDIO_TRUSTED_PROXIES` | `127.0.0.1` | Proxies whose forwarded client addresses are trusted |
| `CLIENTSTUDIO_ALLOW_PRIVATE_WEBHOOKS` | `0` | `1` lets webhooks call private addresses (for testing on your own machine) |

## Design

See `docs/`: the CRM design, the iteration plan, and the StudioHub tabs and MailStudio Series
designs it works with.

## Licence

MIT © Gavin Melhuish
