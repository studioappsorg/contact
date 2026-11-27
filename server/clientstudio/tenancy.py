"""Accounts: the businesses using an install.

An account is one business's CRM: its own people, organisations, deals and settings, kept in
a folder of its own, data/accounts/<account id>/, so it can be backed up, moved or deleted as
a whole. People log in to the install and belong to accounts with a role:

    owner   runs the account: Settings, mail accounts, integrations, and its people;
    user    looks after contacts, deals and tasks.

The install's administrator (the first login) can see every account.
(Called tenancy because `accounts.py` is logins and sessions, as in MailStudio.)
"""

from __future__ import annotations

import logging
import shutil
import sqlite3
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from .config import Place, Settings, valid_account_id
from .db import connect, migrate_account, now, transaction
from .errors import ProblemError, not_found
from .ids import new_id

log = logging.getLogger("clientstudio")

ROLES = ("owner", "user")


def place(settings: Settings, account_id: str) -> Place:
    return settings.place(account_id)


def _has_table(conn: sqlite3.Connection, name: str) -> bool:
    row = conn.execute("SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)).fetchone()
    return row is not None


def places(settings: Settings) -> list[Place]:
    """Every account on the install, active or not."""
    if not settings.database_path.exists():
        return []
    conn = connect(settings.database_path)
    try:
        if not _has_table(conn, "accounts"):
            return []
        ids = [row["id"] for row in conn.execute("SELECT id FROM accounts ORDER BY created_at, id")]
    finally:
        conn.close()
    return [place(settings, account_id) for account_id in ids]


def active_places(main: sqlite3.Connection, settings: Settings) -> list[Place]:
    ids = [r["id"] for r in main.execute("SELECT id FROM accounts WHERE status = 'active' ORDER BY id")]
    return [place(settings, account_id) for account_id in ids]


def get(main: sqlite3.Connection, account_id: str) -> sqlite3.Row:
    row: sqlite3.Row | None = main.execute("SELECT * FROM accounts WHERE id = ?", (account_id,)).fetchone()
    if row is None:
        raise not_found("Account", account_id)
    return row


def role_of(main: sqlite3.Connection, user_id: str, account_id: str) -> str | None:
    row = main.execute(
        "SELECT role FROM account_members WHERE user_id = ? AND account_id = ?", (user_id, account_id)
    ).fetchone()
    return row["role"] if row else None


def for_user(main: sqlite3.Connection, user_id: str) -> list[dict[str, Any]]:
    """The accounts someone can open, by name."""
    rows = main.execute(
        "SELECT a.id, a.name, a.status, m.role FROM accounts a"
        " JOIN account_members m ON m.account_id = a.id WHERE m.user_id = ?",
        (user_id,),
    ).fetchall()
    found = [
        {"id": r["id"], "name": r["name"] or "Untitled account", "status": r["status"], "role": r["role"]} for r in rows
    ]
    return sorted(found, key=lambda a: a["name"].lower())


def create(settings: Settings, main: sqlite3.Connection, name: str, owner_id: str | None) -> str:
    """A new, empty account, owned by `owner_id`. Its database is ready to use."""
    account_id = new_id("account")
    with transaction(main):
        main.execute(
            "INSERT INTO accounts (id, name, created_at, created_by) VALUES (?, ?, ?, ?)",
            (account_id, name.strip(), now(), owner_id),
        )
        if owner_id:
            add_member(main, account_id, owner_id, "owner")
    where = settings.place(account_id)
    try:
        migrate_account(settings, where.database_path, account_id)
    except Exception:
        with transaction(main):
            main.execute("DELETE FROM accounts WHERE id = ?", (account_id,))
        shutil.rmtree(where.folder, ignore_errors=True)
        raise
    log.info("Created account %s (%s)", account_id, name)
    return account_id


def add_member(main: sqlite3.Connection, account_id: str, user_id: str, role: str) -> None:
    """Call inside a transaction. Changes the role if they're already a member."""
    if role not in ROLES:
        raise ValueError(f"Unknown role {role!r}")
    main.execute(
        "INSERT INTO account_members (account_id, user_id, role, created_at) VALUES (?, ?, ?, ?)"
        " ON CONFLICT (account_id, user_id) DO UPDATE SET role = excluded.role",
        (account_id, user_id, role, now()),
    )


def owner_count(main: sqlite3.Connection, account_id: str) -> int:
    count: int = main.execute(
        "SELECT COUNT(*) FROM account_members WHERE account_id = ? AND role = 'owner'", (account_id,)
    ).fetchone()[0]
    return count


def members(main: sqlite3.Connection, account_id: str) -> list[dict[str, Any]]:
    rows = main.execute(
        "SELECT u.id, u.email, u.name, u.created_at, u.last_login_at, m.role FROM account_members m"
        " JOIN users u ON u.id = m.user_id WHERE m.account_id = ? ORDER BY m.created_at, u.email",
        (account_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def size_of(where: Place) -> int:
    if not where.folder.is_dir():
        return 0
    return sum(f.stat().st_size for f in where.folder.rglob("*") if f.is_file())


def summary(settings: Settings, main: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
    """For the administrator's list."""
    where = place(settings, row["id"])
    owners = [
        r["email"]
        for r in main.execute(
            "SELECT u.email FROM account_members m JOIN users u ON u.id = m.user_id"
            " WHERE m.account_id = ? AND m.role = 'owner' ORDER BY u.email",
            (row["id"],),
        )
    ]
    people_logins: int = main.execute(
        "SELECT COUNT(*) FROM account_members WHERE account_id = ?", (row["id"],)
    ).fetchone()[0]
    contacts = 0
    if where.database_path.exists():
        conn = connect(where.database_path)
        try:
            contacts = conn.execute("SELECT COUNT(*) FROM people WHERE deleted_at IS NULL").fetchone()[0]
        finally:
            conn.close()
    return {
        "id": row["id"],
        "name": row["name"] or "Untitled account",
        "status": row["status"],
        "created_at": row["created_at"],
        "owners": owners,
        "logins": people_logins,
        "contacts": contacts,
        "bytes": size_of(where),
    }


def delete(settings: Settings, main: sqlite3.Connection, account_id: str) -> Path | None:
    """Remove an account and all its data. A final backup goes to the backups folder first."""
    get(main, account_id)
    where = place(settings, account_id)
    final: Path | None = None
    if where.folder.is_dir():
        settings.backup_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(UTC).strftime("%Y%m%dT%H%M%SZ")
        base = settings.backup_dir / f"deleted-account-{account_id}-{stamp}"
        if where.database_path.exists():
            conn = connect(where.database_path)
            try:
                conn.execute("PRAGMA wal_checkpoint(TRUNCATE)")
            finally:
                conn.close()
        final = Path(shutil.make_archive(str(base), "gztar", root_dir=where.folder))
    with transaction(main):
        main.execute("UPDATE users SET last_account_id = NULL WHERE last_account_id = ?", (account_id,))
        main.execute("DELETE FROM accounts WHERE id = ?", (account_id,))
    shutil.rmtree(where.folder, ignore_errors=True)
    log.info("Deleted account %s (final backup %s)", account_id, final)
    return final


def check_open(main: sqlite3.Connection, account_id: str) -> None:
    row = get(main, account_id)
    if row["status"] != "active":
        raise ProblemError(
            403, "account-suspended", "This account is suspended", "Ask the person who runs this install."
        )


def account_id_from(value: str) -> str:
    """An account id from a URL, or a 404."""
    try:
        return valid_account_id(value)
    except ValueError:
        raise not_found("Account", value) from None
