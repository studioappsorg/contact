# ClientStudio

A simple, self-hosted CRM for small businesses: the people and organisations you deal with,
everything that's happened with them, and what you need to do next. Everything you need and
nothing you don't. Part of [Studio Apps](https://getstudioapps.com).

- **Stack:** Python (FastAPI) + SQLite on the server, Preact in the browser — the same as MailStudio.
- **Runs** on its own host, or under `/clients/` beside StudioHub, where it opens in a hub tab.
- **API first:** everything the web app does goes through the documented API at `/api/docs`.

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

## Design

See `docs/`: the CRM design, the iteration plan, and the StudioHub tabs and MailStudio Series
designs it works with.

## Licence

MIT © Gavin Melhuish
