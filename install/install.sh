#!/usr/bin/env bash
# ClientStudio installer: https://clientstudio.getstudioapps.com
#
#   curl -fsSL https://clientstudio.getstudioapps.com/install.sh | sudo bash
#
# Two ways to run it:
#   - on its own address (clients.yourbusiness.com), with its own Caddy; or
#   - beside the other Studio apps on one address (studio.yourbusiness.com/clients/), sharing
#     one Caddy in /opt/studio, so StudioHub can show it in a tab. Chosen with --shared, or
#     automatically when /opt/studio is already there.
#
# On a fresh Ubuntu or Debian server, this:
#   1. installs Docker (if it isn't there),
#   2. checks your domain points at this server,
#   3. sets up ClientStudio with Caddy, which gets and renews the HTTPS certificate,
#   4. adds a `clientstudio` command for updates, backups and logs, and a daily backup.
#
# Running it again is safe: it keeps your data and settings and updates the setup.
#
# Options (all optional; you're asked for anything missing):
#   --domain clients.example.com   the address ClientStudio will live at
#   --email you@example.com     for certificate expiry notices from Let's Encrypt
#   --dir /opt/clientstudio       where it's installed
#   --image IMAGE               the ClientStudio container image to run
#   --yes                       don't ask questions (needs --domain)
#   --skip-dns-check            don't check the domain points here
#   --dry-run                   write the files, but don't install or start anything
#   --shared                    live at <studio address>/clients/ beside the other Studio apps
#   --standalone                its own address and Caddy, even if /opt/studio is there
#   --studio-dir /opt/studio    where the shared Caddy lives

# Plain `sh` (dash on Ubuntu) can't run this script. Say so before it trips over Bash syntax.
if [ -z "${BASH_VERSION:-}" ]; then
  echo "ClientStudio's installer needs bash. Run it like this:" >&2
  echo "  curl -fsSL https://clientstudio.getstudioapps.com/install.sh | sudo bash" >&2
  exit 1
fi

set -Eeuo pipefail
# Never stop silently: say where it went wrong.
trap 'printf "\nError: the installer stopped unexpectedly (line %s). Please report this, with the output above.\n" "$LINENO" >&2' ERR

# The major version (`:1`), so a future 2.0 with breaking changes never arrives through
# `clientstudio update` by surprise.
DEFAULT_IMAGE="ghcr.io/gmelh/clientstudio:1"
DEFAULT_DIR="/opt/clientstudio"
APP_UID=10001  # the container's clientstudio user

# Everything runs from main(), at the very end, so a half-downloaded script does nothing.

bold=""; dim=""; red=""; green=""; reset=""
if [ -t 1 ]; then
  bold=$'\e[1m'; dim=$'\e[2m'; red=$'\e[31m'; green=$'\e[32m'; reset=$'\e[0m'
fi

say()  { printf '%s\n' "$*"; }
step() { printf '\n%s==> %s%s\n' "$bold" "$*" "$reset"; }
ok()   { printf '%s✓%s %s\n' "$green" "$reset" "$*"; }
warn() { printf '%s!%s %s\n' "$red" "$reset" "$*" >&2; }
die()  { printf '\n%sError:%s %s\n' "$red" "$reset" "$*" >&2; exit 1; }

# Questions read from the terminal, because stdin is this script when piped from curl.
has_tty() { [ -r /dev/tty ] && [ -w /dev/tty ] && { : < /dev/tty; } 2>/dev/null; }
ask() {
  local prompt=$1 default=${2:-} answer
  if [ -n "$default" ]; then prompt="$prompt [$default]"; fi
  printf '%s: ' "$prompt" > /dev/tty
  IFS= read -r answer < /dev/tty || answer=""
  printf '%s' "${answer:-$default}"
}

valid_domain() {
  [[ $1 =~ ^([a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}$ ]]
}

usage() { sed -n '2,24p' "$0" 2>/dev/null | sed 's/^# \{0,1\}//'; }

# ---------------------------------------------------------------------------

parse_args() {
  DOMAIN=""; ACME_EMAIL=""; DIR="$DEFAULT_DIR"; IMAGE=""; YES=0; DRY_RUN=0; SKIP_DNS=0
  SHARED=""; STUDIO_DIR=/opt/studio
  while [ $# -gt 0 ]; do
    case $1 in
      --domain) DOMAIN=${2:-}; shift 2 ;;
      --email) ACME_EMAIL=${2:-}; shift 2 ;;
      --dir) DIR=${2:-}; shift 2 ;;
      --image) IMAGE=${2:-}; shift 2 ;;
      --yes|-y) YES=1; shift ;;
      --skip-dns-check) SKIP_DNS=1; shift ;;
      --dry-run) DRY_RUN=1; shift ;;
      --shared) SHARED=1; shift ;;
      --standalone) SHARED=0; shift ;;
      --studio-dir) STUDIO_DIR=${2:-}; shift 2 ;;
      --help|-h) usage; exit 0 ;;
      *) die "Unknown option: $1 (try --help)" ;;
    esac
  done
  DOMAIN=$(printf '%s' "$DOMAIN" | tr '[:upper:]' '[:lower:]' | sed 's|^https\{0,1\}://||; s|/.*$||')
}

load_existing() {
  # Re-running: keep what was chosen last time unless told otherwise.
  if [ -f "$DIR/.env" ]; then
    local key value
    while IFS='=' read -r key value; do
      case $key in
        CLIENTSTUDIO_DOMAIN) [ -n "$DOMAIN" ] || DOMAIN=$value ;;
        ACME_EMAIL) [ -n "$ACME_EMAIL" ] || ACME_EMAIL=$value ;;
        CLIENTSTUDIO_IMAGE) [ -n "$IMAGE" ] || IMAGE=$value ;;
        CLIENTSTUDIO_BASE_PATH) if [ -z "$SHARED" ]; then if [ "$value" = "/clients/" ]; then SHARED=1; else SHARED=0; fi; fi ;;
      esac
    done < "$DIR/.env"
    EXISTING=1
  else
    EXISTING=0
  fi
  [ -n "$IMAGE" ] || IMAGE=$DEFAULT_IMAGE
  if [ -z "$SHARED" ]; then
    if [ -f "$STUDIO_DIR/Caddyfile" ]; then SHARED=1; else SHARED=0; fi
  fi
  if [ "$SHARED" -eq 1 ]; then
    BASE_PATH=/clients/
    if [ -z "$DOMAIN" ] && [ -f "$STUDIO_DIR/.env" ]; then DOMAIN=$(sed -n 's/^STUDIO_DOMAIN=//p' "$STUDIO_DIR/.env"); fi
    if [ -z "$ACME_EMAIL" ] && [ -f "$STUDIO_DIR/.env" ]; then ACME_EMAIL=$(sed -n 's/^ACME_EMAIL=//p' "$STUDIO_DIR/.env"); fi
  else
    BASE_PATH=/
  fi
}

check_system() {
  step "Checking this server"
  [ "$(uname -s)" = "Linux" ] || die "ClientStudio installs on Linux servers."
  if [ "$DRY_RUN" -eq 0 ] && [ "$(id -u)" -ne 0 ]; then
    die "Run it as root: curl -fsSL https://clientstudio.getstudioapps.com/install.sh | sudo bash"
  fi
  case $(uname -m) in
    x86_64|amd64|aarch64|arm64) ;;
    *) die "This processor ($(uname -m)) isn't supported. Use a 64-bit Intel/AMD or ARM server." ;;
  esac
  local memory_mb disk_mb
  memory_mb=$(awk '/MemTotal/ {print int($2/1024)}' /proc/meminfo 2>/dev/null || echo 0)
  if [ "$memory_mb" -gt 0 ] && [ "$memory_mb" -lt 900 ]; then
    warn "This server has ${memory_mb} MB of memory. 1 GB or more is recommended."
  fi
  local probe=$DIR  # the nearest folder that exists: on some servers even /opt doesn't yet
  while [ ! -d "$probe" ]; do probe=$(dirname "$probe"); done
  disk_mb=$(df -Pm "$probe" 2>/dev/null | awk 'NR==2 {print $4}' || true)
  if [ -n "$disk_mb" ] && [ "$disk_mb" -lt 2048 ]; then
    warn "Only ${disk_mb} MB of disk space is free. 2 GB or more is recommended."
  fi
  # shellcheck disable=SC1091
  ok "$(. /etc/os-release 2>/dev/null && printf '%s' "${PRETTY_NAME:-Linux}"), $(uname -m), ${memory_mb} MB memory"
}

# Catch servers that can't reach the internet, or have no public IPv4 address, before
# anything else: otherwise they fail later with confusing download or certificate errors.
check_internet() {
  local problem=""
  if command -v ip >/dev/null 2>&1 && ! ip -4 route show default 2>/dev/null | grep -q .; then
    problem="This server has no public IPv4 address (it has no IPv4 route to the internet).
ClientStudio needs one: your domain's A record points to it, and it's how the server downloads
Docker and ClientStudio. In your hosting provider's dashboard, make sure the server has a public
IPv4 address (some providers offer IPv6-only or private-network-only servers). Then restart the
server and run the installer again."
  elif command -v curl >/dev/null 2>&1 && ! curl -4 -fsS --max-time 15 -o /dev/null https://get.docker.com 2>/dev/null; then
    problem="This server can't reach the internet: https://get.docker.com didn't answer.
Check its network and firewall settings in your hosting provider's dashboard (outgoing
connections must be allowed), then run the installer again."
  fi
  [ -z "$problem" ] && return
  if [ "$DRY_RUN" -eq 1 ]; then warn "(dry run) $problem"; return; fi
  die "$problem"
}

choose_domain() {
  step "Your ClientStudio address"
  if [ -z "$DOMAIN" ]; then
    if [ "$YES" -eq 1 ] || ! has_tty; then die "Give the address with --domain, e.g. --domain clients.yourbusiness.com"; fi
    if [ "$SHARED" -eq 1 ]; then
      say "The Studio apps share one address, like ${bold}studio.yourbusiness.com${reset}; ClientStudio is at /clients/."
    else
      say "ClientStudio needs its own address, like ${bold}clients.yourbusiness.com${reset}."
    fi
    say "In your domain's DNS settings, add an ${bold}A record${reset} for it pointing to this server's IP address."
    while :; do
      DOMAIN=$(ask "Address" | tr '[:upper:]' '[:lower:]' | sed 's|^https\{0,1\}://||; s|/.*$||')
      valid_domain "$DOMAIN" && break
      warn "That doesn't look like a domain name. Try something like clients.yourbusiness.com"
    done
  fi
  valid_domain "$DOMAIN" || die "\"$DOMAIN\" isn't a valid domain name."
  if [ -z "$ACME_EMAIL" ] && [ "$YES" -eq 0 ] && has_tty; then
    ACME_EMAIL=$(ask "Your email, for certificate notices (optional)" "")
  fi
  ok "https://$DOMAIN${BASE_PATH}"
}

install_docker() {
  step "Docker"
  if command -v docker >/dev/null 2>&1 && docker compose version >/dev/null 2>&1; then
    local version
    version=$(docker version --format '{{.Server.Version}}' 2>/dev/null) || version=""
    if [ -z "$version" ] && [ "$DRY_RUN" -eq 0 ]; then
      systemctl start docker >/dev/null 2>&1 || true
      version=$(docker version --format '{{.Server.Version}}' 2>/dev/null) || version=""
      [ -n "$version" ] || die "Docker is installed but isn't running. Try: systemctl start docker"
    fi
    ok "Docker ${version:+$version }is ready"
    return
  fi
  if [ "$DRY_RUN" -eq 1 ]; then say "${dim}(dry run: would install Docker from get.docker.com)${reset}"; return; fi
  command -v curl >/dev/null 2>&1 || { apt-get update -qq && apt-get install -y -qq curl; }
  say "Installing Docker (a minute or two)..."
  curl -fsSL https://get.docker.com | sh >/tmp/clientstudio-docker-install.log 2>&1 \
    || die "Installing Docker failed. Details: /tmp/clientstudio-docker-install.log"
  systemctl enable --now docker >/dev/null 2>&1 || true
  docker compose version >/dev/null 2>&1 || die "Docker installed, but 'docker compose' isn't available."
  ok "Docker installed"
}

public_ip() {
  curl -4 -fsS --max-time 10 https://api.ipify.org 2>/dev/null \
    || curl -4 -fsS --max-time 10 https://ifconfig.me 2>/dev/null \
    || true
}

resolved_ips() {
  getent ahostsv4 "$DOMAIN" 2>/dev/null | awk '{print $1}' | sort -u
}

check_dns() {
  step "Checking $DOMAIN points to this server"
  if [ "$SKIP_DNS" -eq 1 ] || [ "$DRY_RUN" -eq 1 ]; then say "${dim}(skipped)${reset}"; return; fi
  local ip found
  ip=$(public_ip)
  [ -n "$ip" ] || { warn "Couldn't find this server's public IP address; skipping the check."; return; }
  while :; do
    found=$(resolved_ips | tr '\n' ' ')
    if printf ' %s ' "$found" | grep -q " $ip "; then ok "$DOMAIN → $ip"; return; fi
    warn "$DOMAIN points to: ${found:-nothing yet}. It needs to point to this server: $ip"
    say "Add (or fix) an A record for $DOMAIN with the value ${bold}$ip${reset} at your domain's DNS provider."
    say "Changes usually show up within a few minutes, sometimes longer."
    if [ "$YES" -eq 1 ] || ! has_tty; then die "The domain doesn't point here yet. Run the installer again once it does."; fi
    ask "Press Enter to check again (or Ctrl+C to stop)" "" >/dev/null
  done
}

check_ports() {
  [ "$DRY_RUN" -eq 1 ] && return
  command -v ss >/dev/null 2>&1 || return
  local busy
  busy=$(ss -ltnpH '( sport = :80 or sport = :443 )' 2>/dev/null | grep -v docker-proxy || true)
  if [ -n "$busy" ]; then
    warn "Something else is using port 80 or 443:"
    printf '%s\n' "$busy" >&2
    die "Stop that web server (for example: systemctl disable --now nginx apache2), then run the installer again."
  fi
}

open_firewall() {
  [ "$DRY_RUN" -eq 1 ] && return
  if command -v ufw >/dev/null 2>&1 && ufw status 2>/dev/null | grep -q "Status: active"; then
    ufw allow 80/tcp >/dev/null && ufw allow 443/tcp >/dev/null && ufw allow 443/udp >/dev/null
    ok "Opened ports 80 and 443 in the firewall"
  fi
}

# ---------------------------------------------------------------------------
# Files

write_env() {
  cat > "$DIR/.env" <<EOF
# ClientStudio settings, read by docker compose. Edit, then run: clientstudio restart
CLIENTSTUDIO_DOMAIN=$DOMAIN
ACME_EMAIL=$ACME_EMAIL
CLIENTSTUDIO_IMAGE=$IMAGE
CLIENTSTUDIO_BASE_PATH=$BASE_PATH
EOF
  chmod 600 "$DIR/.env"
}

write_compose() {
  cat > "$DIR/compose.yml" <<'EOF'
# Written by the ClientStudio installer; re-running it replaces this file.
# Your settings are in .env; your data is in ./data.
name: clientstudio

services:
  app:
    image: ${CLIENTSTUDIO_IMAGE}
    restart: unless-stopped
    environment:
      CLIENTSTUDIO_BASE_URL: https://${CLIENTSTUDIO_DOMAIN}
      CLIENTSTUDIO_BASE_PATH: ${CLIENTSTUDIO_BASE_PATH:-/}
      # Only Caddy can reach the app, so its forwarded client addresses are trusted.
      CLIENTSTUDIO_TRUSTED_PROXIES: "*"
    volumes:
      - ./data:/data
    logging:
      driver: local
      options:
        max-size: 10m

  caddy:
    image: caddy:2
    restart: unless-stopped
    depends_on:
      - app
    ports:
      - "80:80"
      - "443:443"
      - "443:443/udp"
    environment:
      CLIENTSTUDIO_DOMAIN: ${CLIENTSTUDIO_DOMAIN}
    volumes:
      - ./Caddyfile:/etc/caddy/Caddyfile:ro
      - caddy_data:/data
      - caddy_config:/config
    logging:
      driver: local
      options:
        max-size: 10m

volumes:
  caddy_data:
  caddy_config:
EOF
}

write_caddyfile() {
  {
    printf '# Written by the ClientStudio installer. Caddy gets and renews the HTTPS certificate.\n'
    if [ -n "$ACME_EMAIL" ]; then printf '{\n\temail %s\n}\n\n' "$ACME_EMAIL"; fi
    cat <<'EOF'
{$CLIENTSTUDIO_DOMAIN} {
	encode zstd gzip
	header Strict-Transport-Security "max-age=31536000"
	request_body {
		max_size 2GB
	}
	reverse_proxy app:8090
}
EOF
  } > "$DIR/Caddyfile"
}

# Beside the other Studio apps: one Caddy for the whole address, in $STUDIO_DIR. Each app
# drops a route file into $STUDIO_DIR/apps/ and joins the "studio" network. The first Studio
# app installed creates it; the others reuse it (and never rewrite another app's route).
write_shared_compose() {
  cat > "$DIR/compose.yml" <<'EOF'
# Written by the ClientStudio installer; re-running it replaces this file.
# Your settings are in .env; your data is in ./data. Caddy is shared: see /opt/studio.
name: clientstudio

services:
  app:
    image: ${CLIENTSTUDIO_IMAGE}
    restart: unless-stopped
    environment:
      CLIENTSTUDIO_BASE_URL: https://${CLIENTSTUDIO_DOMAIN}
      CLIENTSTUDIO_BASE_PATH: /clients/
      CLIENTSTUDIO_TRUSTED_PROXIES: "*"
    volumes:
      - ./data:/data
    networks:
      studio:
        aliases: [clientstudio]
    logging:
      driver: local
      options:
        max-size: 10m

networks:
  studio:
    external: true
EOF
}

write_studio() {
  mkdir -p "$STUDIO_DIR/apps"
  if [ ! -f "$STUDIO_DIR/Caddyfile" ]; then
    cat > "$STUDIO_DIR/.env" <<EOF
# The shared address of the Studio apps. Edit, then: cd $STUDIO_DIR && docker compose up -d
STUDIO_DOMAIN=$DOMAIN
ACME_EMAIL=$ACME_EMAIL
EOF
    chmod 600 "$STUDIO_DIR/.env"
    {
      printf '# The Studio apps share this address. Each app adds its route in apps/.\n'
      if [ -n "$ACME_EMAIL" ]; then printf '{\n\temail %s\n}\n\n' "$ACME_EMAIL"; fi
      cat <<'EOF'
{$STUDIO_DOMAIN} {
	encode zstd gzip
	header Strict-Transport-Security "max-age=31536000"
	import /etc/caddy/apps/*.caddy
	# The website (or StudioHub) answers everything else, once it's installed.
	handle {
		respond "Studio apps" 200
	}
}
EOF
    } > "$STUDIO_DIR/Caddyfile"
    cat > "$STUDIO_DIR/compose.yml" <<'EOF'
# The Caddy shared by the Studio apps (written by the first Studio app's installer).
name: studio

services:
  caddy:
    image: caddy:2
    restart: unless-stopped
    ports:
      - "80:80"
      - "443:443"
      - "443:443/udp"
    environment:
      STUDIO_DOMAIN: ${STUDIO_DOMAIN}
    volumes:
      - ./Caddyfile:/etc/caddy/Caddyfile:ro
      - ./apps:/etc/caddy/apps:ro
      - caddy_data:/data
      - caddy_config:/config
    networks: [studio]
    logging:
      driver: local
      options:
        max-size: 10m

networks:
  studio:
    name: studio

volumes:
  caddy_data:
  caddy_config:
EOF
    ok "Set up the shared Caddy in $STUDIO_DIR"
  fi
  cat > "$STUDIO_DIR/apps/clientstudio.caddy" <<'EOF'
# ClientStudio (written by its installer)
redir /clients /clients/
handle /clients/* {
	request_body {
		max_size 2GB
	}
	reverse_proxy clientstudio:8090
}
EOF
}

write_files() {
  step "Writing the setup to $DIR"
  mkdir -p "$DIR/data" "$DIR/backups"
  write_env
  if [ "$SHARED" -eq 1 ]; then
    write_shared_compose
    write_studio
    rm -f "$DIR/Caddyfile"
  else
    write_compose
    write_caddyfile
  fi
  if [ "$DRY_RUN" -eq 0 ]; then chown -R "$APP_UID:$APP_UID" "$DIR/data"; fi
  chmod 700 "$DIR/backups"
  ok "compose.yml, Caddyfile and .env"
}

install_command() {
  local bin=/usr/local/bin/clientstudio cron=/etc/cron.daily/clientstudio-backup
  if [ "$DRY_RUN" -eq 1 ]; then bin="$DIR/clientstudio"; cron="$DIR/clientstudio-backup.cron"; fi
  write_ctl > "$bin"
  chmod 755 "$bin"
  printf '#!/bin/sh\n# Daily ClientStudio backup, keeping two weeks.\n%s backup --keep 14 --quiet\n' "$bin" > "$cron"
  chmod 755 "$cron"
  ok "Added the 'clientstudio' command and a daily backup"
}

# The `clientstudio` command installed on the server.
write_ctl() {
  printf '#!/usr/bin/env bash\nCLIENTSTUDIO_DIR=%q\n' "$DIR"
  cat <<'EOF'
# Manage ClientStudio. Installed by the ClientStudio installer.
set -euo pipefail
cd "$CLIENTSTUDIO_DIR"
compose() { docker compose --project-directory "$CLIENTSTUDIO_DIR" "$@"; }
domain() { sed -n 's/^CLIENTSTUDIO_DOMAIN=//p' .env; }
base() { local b; b=$(sed -n 's/^CLIENTSTUDIO_BASE_PATH=//p' .env); printf '%s' "${b:-/}"; }

usage() {
  cat <<USAGE
Usage: clientstudio COMMAND

  status                     Is it running? Shows the address and version.
  logs [app|caddy]           Follow the logs (Ctrl+C to stop).
  update                     Get the latest version and restart. Your data is backed up first.
  backup [--keep N]          Back up everything (every account) to $CLIENTSTUDIO_DIR/backups.
                             (Owners can also download one account's backup in Settings.)
  restore FILE               Replace everything with a backup (asks first).
  restart | stop | start
  reset-password EMAIL       Set a new password for someone who's locked out.
  create-api-key NAME [ACCOUNT]  Create an API key (scopes: read write) for an account
                             (its id or name; needed when there's more than one).
  accounts                   List the accounts on this install.
  version
USAGE
}

backup() {
  local keep=0 quiet=0 stamp file
  while [ $# -gt 0 ]; do
    case $1 in --keep) keep=$2; shift 2 ;; --quiet) quiet=1; shift ;; *) shift ;; esac
  done
  stamp=$(date +%Y-%m-%d-%H%M%S)
  file="clientstudio-$stamp.tar.gz"
  # The app writes one archive of everything (logins and every account).
  compose exec -T app clientstudio backup "/data/backups/$file" >/dev/null
  mv "data/backups/$file" "backups/$file"
  chmod 600 "backups/$file"
  if [ "$keep" -gt 0 ]; then
    find backups -maxdepth 1 -name 'clientstudio-*.tar.gz' | sort -r | tail -n +"$((keep + 1))" | xargs -r rm -f
  fi
  [ "$quiet" -eq 1 ] || echo "Backed up to $CLIENTSTUDIO_DIR/backups/$file"
}

restore() {
  local file=${1:-} answer name
  [ -f "$file" ] || { echo "Usage: clientstudio restore backups/clientstudio-....tar.gz" >&2; exit 1; }
  printf 'This replaces ALL current ClientStudio data (every account) with %s. A backup of the current data is made first.\nType "restore" to continue: ' "$file"
  read -r answer
  [ "$answer" = "restore" ] || { echo "Cancelled."; exit 1; }
  backup
  name=$(basename "$file")
  cp "$file" "data/backups/restore-$name"
  chown 10001:10001 "data/backups/restore-$name"
  compose stop app
  compose run --rm --no-deps app clientstudio restore "/data/backups/restore-$name"
  rm -f "data/backups/restore-$name"
  chown -R 10001:10001 data
  compose start app
  echo "Restored. Open https://$(domain)$(base)"
}

case ${1:-help} in
  status)
    compose ps
    printf '\nAddress: https://%s%s\n' "$(domain)" "$(base)"
    curl -fsS --max-time 5 "https://$(domain)$(base)api/v1/health" && echo || echo "Not answering at https://$(domain)$(base) yet."
    ;;
  logs) shift; compose logs -f --tail 200 "$@" ;;
  update)
    backup
    compose pull --ignore-pull-failures  # an image built on this server has nothing to pull
    compose up -d --remove-orphans
    docker image prune -f >/dev/null
    echo "Updated. The database is migrated automatically on start."
    ;;
  backup) shift; backup "$@" ;;
  restore) shift; restore "$@" ;;
  restart) compose restart ;;
  stop) compose stop ;;
  start) compose up -d ;;
  reset-password) compose exec -T app clientstudio reset-password --email "${2:?Usage: clientstudio reset-password EMAIL}" ;;
  create-api-key)
    compose exec -T app clientstudio create-api-key --name "${2:?Usage: clientstudio create-api-key NAME [ACCOUNT]}" \
      --scopes "read write" ${3:+--account "$3"} ;;
  accounts) compose exec -T app clientstudio list-accounts ;;
  version) compose exec -T app python -c "import clientstudio; print(clientstudio.__version__)" ;;
  help|--help|-h) usage ;;
  *) usage; exit 1 ;;
esac
EOF
}

# ---------------------------------------------------------------------------

start() {
  step "Starting ClientStudio"
  if [ "$DRY_RUN" -eq 1 ]; then say "${dim}(dry run: would run docker compose pull and up)${reset}"; return; fi
  if [ "$SHARED" -eq 1 ]; then
    (cd "$STUDIO_DIR" && docker compose up -d --remove-orphans) \
      || die "Starting the shared Caddy failed. See: cd $STUDIO_DIR && docker compose logs"
  fi
  (cd "$DIR" && docker compose pull --quiet --ignore-pull-failures && docker compose up -d --remove-orphans) \
    || die "Starting failed. See: cd $DIR && docker compose logs"
  if [ "$SHARED" -eq 1 ]; then
    (cd "$STUDIO_DIR" && docker compose exec -T caddy caddy reload --config /etc/caddy/Caddyfile >/dev/null 2>&1) \
      || warn "Couldn't reload the shared Caddy; restart it with: cd $STUDIO_DIR && docker compose restart caddy"
  fi
  say "Waiting for the HTTPS certificate (usually under a minute)..."
  local i
  for i in $(seq 1 60); do
    if curl -fsS --max-time 5 "https://$DOMAIN${BASE_PATH}api/v1/health" >/dev/null 2>&1; then
      ok "Running at https://$DOMAIN${BASE_PATH}"
      return
    fi
    sleep 3
    [ $((i % 10)) -eq 0 ] && say "${dim}still waiting...${reset}"
  done
  warn "ClientStudio started, but https://$DOMAIN${BASE_PATH} isn't answering yet."
  say "Check the domain's A record, and that ports 80 and 443 are open in your provider's firewall."
  if [ "$SHARED" -eq 1 ]; then
    say "Then see what Caddy says: cd $STUDIO_DIR && docker compose logs caddy"
  else
    say "Then see what Caddy says: clientstudio logs caddy"
  fi
}

finish() {
  printf '\n%sClientStudio is installed.%s\n\n' "$bold" "$reset"
  DOMAIN="$DOMAIN${BASE_PATH%/}"
  if [ "$EXISTING" -eq 1 ]; then
    say "  Open ${bold}https://$DOMAIN${reset} and log in as usual."
  else
    say "  Open ${bold}https://$DOMAIN${reset} to create your account. Do it now:"
    say "  the first person to open it becomes the owner."
  fi
  say ""
  say "  Useful commands:  clientstudio status | logs | update | backup"
  say "  Your data:        $DIR/data   (backed up daily to $DIR/backups)"
  say ""
}

main() {
  parse_args "$@"
  load_existing
  printf '%sClientStudio installer%s\n' "$bold" "$reset"
  check_system
  check_internet
  choose_domain
  install_docker
  check_dns
  check_ports
  open_firewall
  write_files
  install_command
  start
  finish
}

main "$@"
