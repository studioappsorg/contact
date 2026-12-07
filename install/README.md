# Installing ClientStudio

On a fresh Ubuntu or Debian server (1 GB of memory is plenty):

```sh
curl -fsSL https://clientstudio.getstudioapps.com/install.sh | sudo bash
```

It installs Docker if needed, starts ClientStudio behind [Caddy](https://caddyserver.com)
(which gets and renews the HTTPS certificate), and tells you where to create your account.
Open the address straight away: the first person to open it becomes the owner.

## Two ways to run it

**On its own address**, such as `clients.yourbusiness.com`. In your domain's DNS settings
add an **A record** for it with the server's IP address, then run the installer.

**Beside the other Studio apps**, at `studio.yourbusiness.com/clients/`. All the Studio apps
on one server share one address and one Caddy, in `/opt/studio`, which is what lets
StudioHub show them in tabs. Run the installer with `--shared`. If `/opt/studio` is already
there (another Studio app made it), the installer uses it without being asked.

```
/opt/studio/
  .env          the shared address (STUDIO_DOMAIN)
  compose.yml   Caddy, on the "studio" Docker network
  Caddyfile     the address; it imports each app's route from apps/
  apps/         one route per app: clientstudio.caddy sends /clients/* to ClientStudio
```

The first Studio app installed writes `/opt/studio`; the others only add their own file in
`apps/`, join the `studio` network and reload Caddy. Your website (or StudioHub) answers
everything else on the address once it's installed.

## Day to day

| Command | What it does |
| --- | --- |
| `clientstudio status` | Is it running? |
| `clientstudio update` | Back up, get the latest 1.x version, restart. The databases are migrated automatically. |
| `clientstudio backup` | Back up everything (logins and every account) to `/opt/clientstudio/backups` (also runs daily; two weeks are kept) |
| `clientstudio restore FILE` | Put an install backup back (asks first, and backs up the current data before replacing it) |
| `clientstudio logs [app]` | Follow the logs |
| `clientstudio reset-password EMAIL` | For someone who's locked out |
| `clientstudio create-api-key NAME [ACCOUNT]` | A key for the API, e.g. for LedgerStudio or your website |
| `clientstudio accounts` | The accounts on this install |

Owners can also download a backup of their own account, and restore one, in
**Settings → Backups**.

Copy `/opt/clientstudio/backups` off the server now and then (or turn on your hosting
provider's snapshots): a backup on the same server doesn't help if the server is lost.

## What's where

```
/opt/clientstudio/
  .env          your address, base path and the image version (edit, then `clientstudio restart`)
  compose.yml   ClientStudio (and Caddy, when it's on its own address); rewritten by the installer
  Caddyfile     HTTPS settings, when it's on its own address
  data/         logins (clientstudio.db) and each account's data (accounts/)
  backups/      daily backups
```

## Options

```sh
curl -fsSL https://clientstudio.getstudioapps.com/install.sh | sudo bash -s -- --domain clients.example.com --email you@example.com --yes
```

`--domain`, `--email` (for certificate notices), `--dir`, `--image`, `--yes` (no questions),
`--shared` or `--standalone`, `--studio-dir`, `--skip-dns-check`, `--dry-run` (write the
files only). Running the installer again keeps your data and settings.

## For maintainers

### Releasing

1. Set the version in `server/pyproject.toml`, `server/clientstudio/__init__.py` and
   `web/package.json`, add it to `CHANGELOG.md`, and merge to `main`.
2. In GitHub: **Actions → Release → Run workflow**, on `main`, with the version (e.g. `0.2.0`).
   The release creates the tag `v0.2.0` on that commit. Pushing a `v0.2.0` tag yourself starts
   the same workflow.

The workflow first checks the version matches the code and isn't released yet.
The release workflow runs the checks, builds the image for amd64 and arm64 and pushes it to
`ghcr.io/<owner>/clientstudio` (tags `1.0.0`, `1.0`, `latest` and, from 1.0, `1`). The
installer runs `:1`, so a future 2.0 never arrives through `clientstudio update` by surprise.
If the repository's owner isn't `gmelh`, change `DEFAULT_IMAGE` in `install.sh` to match.
The first time, make the package public: GitHub → Packages → clientstudio → Package settings.

### clientstudio.getstudioapps.com

Serve `install/install.sh` at `/install.sh` as plain text (upload it again for each
release, or redirect to the newest GitHub release's copy). Check after uploading:

```sh
curl -fsSL https://clientstudio.getstudioapps.com/install.sh | grep -c $'\r'   # must print 0
curl -fsSL https://clientstudio.getstudioapps.com/install.sh | bash -s -- --dry-run --dir /tmp/cs-test --domain clients.example.com
```

Whoever controls that address controls what runs as root on every new install, so keep the
hosting account locked down.
