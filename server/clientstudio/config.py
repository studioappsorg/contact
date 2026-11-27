"""Runtime configuration.

Every setting has a working default so `docker run` needs no environment variables.
Override with CLIENTSTUDIO_* variables where needed.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

_REPO_WEB = Path(__file__).resolve().parents[2] / "web" / "dist"


@dataclass(frozen=True, slots=True)
class Place:
    """Where one account's data lives: data/accounts/<account id>/, holding its database,
    so it can be backed up, moved or deleted as a whole."""

    account_id: str
    folder: Path
    public_base: str

    @property
    def database_path(self) -> Path:
        return self.folder / "clientstudio.db"


def valid_account_id(value: str) -> str:
    if not (value.startswith("acc_") and value[4:].isalnum() and len(value) <= 40):
        raise ValueError(f"Not an account id: {value!r}")
    return value


def normalise_base_path(value: str) -> str:
    """ "" or "/" → "/"; "clients" or "/clients/" → "/clients/"."""
    parts = [p for p in value.strip().split("/") if p]
    return "/" + "".join(f"{p}/" for p in parts)


@dataclass(frozen=True, slots=True)
class Settings:
    data_dir: Path
    """Holds the databases and backups. Mounted as a volume in Docker."""

    base_url: str = "http://localhost:8090"
    """Public address of the server (scheme and host), e.g. https://studio.mydomain.com."""

    base_path: str = "/"
    """Where the app lives on that host: "/" standalone, "/clients/" beside StudioHub."""

    web_dir: Path = field(default=_REPO_WEB)
    """The built web app (`web/dist`); the Docker image copies it to /app/web."""

    run_worker: bool = False
    """Run the background worker (digests, sequences, mailbox sync) inside the web process."""

    frame_ancestors: str = "'self'"
    """Who may show the app in a frame: StudioHub on the same host."""

    @property
    def prefix(self) -> str:
        """The path prefix for routes: "" or "/clients"."""
        return self.base_path.rstrip("/")

    @property
    def app_url(self) -> str:
        """The app's own public address, ending in /."""
        return self.base_url.rstrip("/") + self.base_path

    @property
    def secure_cookies(self) -> bool:
        return self.base_url.startswith("https://")

    @property
    def database_path(self) -> Path:
        """The main database: logins, sessions, accounts and their people, API keys."""
        return self.data_dir / "clientstudio.db"

    @property
    def accounts_dir(self) -> Path:
        return self.data_dir / "accounts"

    @property
    def backup_dir(self) -> Path:
        return self.data_dir / "backups"

    def place(self, account_id: str) -> Place:
        return Place(
            account_id=account_id,
            folder=self.accounts_dir / valid_account_id(account_id),
            public_base=f"{self.app_url}a/{account_id}",
        )

    @classmethod
    def from_env(cls) -> Settings:
        return cls(
            data_dir=Path(os.environ.get("CLIENTSTUDIO_DATA_DIR", "./data")).resolve(),
            base_url=os.environ.get("CLIENTSTUDIO_BASE_URL", "http://localhost:8090").rstrip("/"),
            base_path=normalise_base_path(os.environ.get("CLIENTSTUDIO_BASE_PATH", "/")),
            web_dir=Path(os.environ.get("CLIENTSTUDIO_WEB_DIR", str(_REPO_WEB))).resolve(),
            run_worker=os.environ.get("CLIENTSTUDIO_WORKER", "1") == "1",
            frame_ancestors=os.environ.get("CLIENTSTUDIO_FRAME_ANCESTORS", "'self'").strip() or "'self'",
        )
