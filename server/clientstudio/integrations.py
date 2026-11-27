"""Working with the other Studio apps.

MailStudio (through its API, with an API key it gave you):
  - do-not-email, do-not-contact and withdrawn marketing consent here become suppressions there;
  - its suppressions (bounces, complaints, manual) and list unsubscribes become do-not-email here
    ("no" wins: syncing only ever adds a restriction, never lifts one);
  - tags or saved filters linked to its lists keep those lists' members in step (people who agreed
    to marketing only);
  - "Add to MailStudio series" sequence steps enrol people in a series (MailStudio Series).
The mailsync job does all of it every minute. Other apps send events to POST /api/v1/events and
hear about changes through webhooks (events.py).
"""

from __future__ import annotations

import json
import logging
import sqlite3
from datetime import UTC, datetime
from typing import Any

import httpx

from . import tenancy
from .config import Settings
from .db import connect, now, transaction
from .repositories import model, people
from .worker import JOBS, Job

log = logging.getLogger("clientstudio.integrations")
TIMEOUT = 15.0

# Tests replace this to talk to MailStudio in-process.
transport: httpx.BaseTransport | None = None


class AppError(Exception):
    pass


def series_step(conn: sqlite3.Connection, step: sqlite3.Row, enrolment: sqlite3.Row) -> None:
    """Series steps wait here; the mailsync job (outside the transaction) does the talking."""
    return None


def connection(conn: sqlite3.Connection, app: str) -> sqlite3.Row | None:
    row: sqlite3.Row | None = conn.execute(
        "SELECT * FROM app_connections WHERE app = ? AND enabled = 1 AND api_key != ''", (app,)
    ).fetchone()
    return row


class MailStudio:
    """A small client for MailStudio's API."""

    def __init__(self, base_url: str, api_key: str, client: httpx.Client) -> None:
        self.base = base_url.rstrip("/") + "/api/v1"
        self.headers = {"Authorization": f"Bearer {api_key}", "Accept": "application/json"}
        self.client = client

    def _call(self, method: str, path: str, **kwargs: Any) -> httpx.Response:
        try:
            response = self.client.request(method, self.base + path, headers=self.headers, **kwargs)
        except httpx.HTTPError as exc:
            raise AppError(f"Couldn't reach MailStudio: {exc}") from exc
        if response.status_code == 401:
            raise AppError("MailStudio didn't accept the API key.")
        return response

    def _pages(self, path: str, params: dict[str, Any] | None = None) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        cursor = None
        while True:
            query = dict(params or {}, limit=200)
            if cursor:
                query["cursor"] = cursor
            response = self._call("GET", path, params=query)
            if response.status_code != 200:
                raise AppError(f"MailStudio said {response.status_code} for {path}")
            data = response.json()
            items += data["data"]
            cursor = data.get("next_cursor")
            if not cursor:
                return items

    def check(self) -> dict[str, Any]:
        response = self._call("GET", "/me")
        if response.status_code != 200:
            raise AppError(f"MailStudio said {response.status_code}")
        result: dict[str, Any] = response.json()
        return result

    def lists(self) -> list[dict[str, Any]]:
        return self._pages("/lists")

    def suppressions(self) -> list[dict[str, Any]]:
        return self._pages("/suppressions")

    def suppress(self, email: str, detail: str) -> None:
        response = self._call("POST", "/suppressions", json={"email": email, "detail": detail[:500]})
        if response.status_code not in (200, 201):
            raise AppError(f"MailStudio said {response.status_code} suppressing {email}")

    def unsubscribed(self, list_id: str) -> list[dict[str, Any]]:
        return self._pages(f"/lists/{list_id}/members", {"status": "unsubscribed"})

    def contact_id(self, email: str, first_name: str, last_name: str) -> str:
        response = self._call("GET", "/contacts", params={"email": email, "limit": 1})
        found = response.json().get("data", []) if response.status_code == 200 else []
        if found:
            return str(found[0]["id"])
        response = self._call(
            "POST", "/contacts", json={"email": email, "first_name": first_name[:200], "last_name": last_name[:200]}
        )
        if response.status_code not in (200, 201):
            raise AppError(f"MailStudio said {response.status_code} adding {email}")
        return str(response.json()["id"])

    def subscribe(self, list_id: str, contact_ids: list[str], source: str, resubscribe: bool = False) -> dict[str, Any]:
        response = self._call(
            "POST",
            f"/lists/{list_id}/members",
            json={"contact_ids": contact_ids, "consent": {"source": source[:200]}, "resubscribe": resubscribe},
        )
        if response.status_code != 200:
            raise AppError(f"MailStudio said {response.status_code} subscribing to {list_id}")
        result: dict[str, Any] = response.json()
        return result

    def unsubscribe(self, list_id: str, contact_id: str) -> None:
        response = self._call("POST", f"/lists/{list_id}/members/{contact_id}/unsubscribe")
        if response.status_code not in (204, 404):
            raise AppError(f"MailStudio said {response.status_code} unsubscribing {contact_id}")

    def enrol_series(self, series_id: str, email: str, first_name: str, last_name: str, source: str) -> str:
        """MailStudio Series (see MailStudio-Series-design.md §8)."""
        response = self._call(
            "POST",
            f"/series/{series_id}/enrolments",
            json={
                "email": email,
                "first_name": first_name,
                "last_name": last_name,
                "consent": {"source": source[:200]},
            },
        )
        if response.status_code == 405 or (response.status_code == 404 and "series" not in response.text.lower()):
            raise AppError("This MailStudio doesn't have Series yet.")
        if response.status_code == 404:
            raise AppError(f"MailStudio has no series {series_id}.")
        if response.status_code not in (200, 201):
            raise AppError(f"MailStudio said {response.status_code} enrolling {email}")
        return str(response.json().get("id", ""))


# ---------------------------------------------------------------------------
# The sync, step by step


def _cursor(conn: sqlite3.Connection, key: str) -> str:
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    return str(json.loads(row["value"])) if row else ""


def _set_cursor(conn: sqlite3.Connection, key: str, value: str) -> None:
    conn.execute(
        "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?)"
        " ON CONFLICT (key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
        (key, json.dumps(value), now()),
    )


def push_suppressions(conn: sqlite3.Connection, mail: MailStudio) -> int:
    """Consent changes made here (not ones that came from MailStudio) → MailStudio suppressions."""
    since = _cursor(conn, "mail_push_cursor")
    rows = conn.execute(
        "SELECT h.person_id, h.field, h.value, h.source, h.at FROM consent_history h"
        " WHERE h.at > ? AND h.origin != 'mailstudio' ORDER BY h.at LIMIT 500",
        (since,),
    ).fetchall()
    pushed = 0
    for r in rows:
        restricting = (r["field"] in ("do_not_contact", "do_not_email") and r["value"] == "true") or (
            r["field"] == "marketing_consent" and r["value"] == "withdrawn"
        )
        if restricting:
            emails = [
                e["email"]
                for e in conn.execute("SELECT email FROM person_emails WHERE person_id = ?", (r["person_id"],))
            ]
            for address in emails:
                mail.suppress(address, f"From ClientStudio: {r['source']}")
                pushed += 1
        with transaction(conn):
            _set_cursor(conn, "mail_push_cursor", r["at"])
    return pushed


def _restrict(conn: sqlite3.Connection, email: str, source: str, withdraw_marketing: bool = True) -> bool:
    person_id = people.find_by_email(conn, email)
    if person_id is None:
        return False
    current = model.consent_of(conn, person_id)
    if current["do_not_email"] and (not withdraw_marketing or current["marketing_consent"] == "withdrawn"):
        return False
    body = model.ConsentIn(
        do_not_email=True, source=source, marketing_consent="withdrawn" if withdraw_marketing else None
    )
    with transaction(conn):
        return model.set_consent(conn, None, person_id, body, origin="mailstudio", user_name="MailStudio")


def pull_suppressions(conn: sqlite3.Connection, mail: MailStudio) -> int:
    """MailStudio's suppressions, and unsubscribes from linked lists → do-not-email here."""
    changed = 0
    for s in mail.suppressions():
        reason = {"bounce": "bounced", "complaint": "marked it as spam", "manual": "suppressed by hand"}.get(
            s.get("reason", ""), "suppressed"
        )
        if _restrict(conn, s["email"], f"MailStudio: {reason}"):
            changed += 1
    for link in conn.execute("SELECT * FROM list_links").fetchall():
        ours = {
            r["email"] for r in conn.execute("SELECT email FROM list_link_removals WHERE link_id = ?", (link["id"],))
        }
        for member in mail.unsubscribed(link["mail_list_id"]):
            if member["email"] in ours:
                continue
            if _restrict(conn, member["email"], f"Unsubscribed from “{link['mail_list_name']}” in MailStudio"):
                changed += 1
    return changed


def desired_members(conn: sqlite3.Connection, link: sqlite3.Row) -> dict[str, tuple[str, str, str]]:
    """person_id → (email, first name, last name) for everyone who should be on the list."""
    from .paging import Page
    from .repositories import rules

    filters: dict[str, str] = {"consent": "can_email"}
    definition = None
    if link["tag"]:
        filters["tag"] = link["tag"]
    elif link["filter_id"]:
        row = conn.execute("SELECT definition FROM saved_filters WHERE id = ?", (link["filter_id"],)).fetchone()
        if row is None:
            return {}
        definition = rules.Definition.model_validate(json.loads(row["definition"]).get("definition", {}))
    found: dict[str, tuple[str, str, str]] = {}
    page = Page(cursor=None, limit=500)
    while True:
        result = people.list_people(conn, page, filters=filters, rules=definition)
        for p in result["data"]:
            consent = model.consent_of(conn, p["id"])
            if p["primary_email"] and consent["marketing_consent"] == "granted":
                found[p["id"]] = (p["primary_email"], p["first_name"], p["last_name"])
        if not result["next_cursor"]:
            return found
        page = Page(cursor=result["next_cursor"], limit=500)


def sync_list(conn: sqlite3.Connection, mail: MailStudio, link: sqlite3.Row) -> tuple[int, int]:
    want = desired_members(conn, link)
    have = {r["person_id"]: r for r in conn.execute("SELECT * FROM list_link_members WHERE link_id = ?", (link["id"],))}
    added = removed = 0
    new = [pid for pid in want if pid not in have]
    if new:
        ids = {pid: mail.contact_id(*want[pid]) for pid in new}
        ours = {
            r["email"] for r in conn.execute("SELECT email FROM list_link_removals WHERE link_id = ?", (link["id"],))
        }
        source = "Agreed to marketing (recorded in ClientStudio)"
        # Someone ClientStudio took off before (they left the tag) can be put back: that "no" was ours.
        back = [cid for pid, cid in ids.items() if want[pid][0] in ours]
        fresh = [cid for pid, cid in ids.items() if want[pid][0] not in ours]
        if fresh:
            mail.subscribe(link["mail_list_id"], fresh, source)
        if back:
            mail.subscribe(link["mail_list_id"], back, source, resubscribe=True)
        with transaction(conn):
            for pid, cid in ids.items():
                conn.execute(
                    "INSERT OR REPLACE INTO list_link_members (link_id, person_id, email, mail_contact_id)"
                    " VALUES (?, ?, ?, ?)",
                    (link["id"], pid, want[pid][0], cid),
                )
                conn.execute(
                    "DELETE FROM list_link_removals WHERE link_id = ? AND email = ?", (link["id"], want[pid][0])
                )
        added = len(ids)
    for pid, row in have.items():
        if pid not in want:
            mail.unsubscribe(link["mail_list_id"], row["mail_contact_id"])
            with transaction(conn):
                conn.execute("DELETE FROM list_link_members WHERE link_id = ? AND person_id = ?", (link["id"], pid))
                conn.execute(
                    "INSERT OR REPLACE INTO list_link_removals (link_id, email, at) VALUES (?, ?, ?)",
                    (link["id"], row["email"], now()),
                )
            removed += 1
    with transaction(conn):
        conn.execute("UPDATE list_links SET last_synced_at = ?, last_error = '' WHERE id = ?", (now(), link["id"]))
    return added, removed


def series_steps(conn: sqlite3.Connection, mail: MailStudio) -> int:
    rows = conn.execute(
        "SELECT es.id, es.enrolment_id, s.type, s.series_id, e.person_id FROM enrolment_steps es"
        " JOIN sequence_steps s ON s.id = es.step_id JOIN enrolments e ON e.id = es.enrolment_id"
        " WHERE es.status = 'waiting' AND s.type = 'series_add' AND e.status = 'active'"
    ).fetchall()
    done = 0
    for r in rows:
        p = people.view(conn, r["person_id"])
        try:
            if not p["primary_email"]:
                raise AppError("They have no email address.")
            mail.enrol_series(
                r["series_id"], p["primary_email"], p["first_name"], p["last_name"], "Added by a ClientStudio sequence"
            )
        except AppError as exc:
            with transaction(conn):
                conn.execute("UPDATE enrolment_steps SET error = ? WHERE id = ?", (str(exc), r["id"]))
            continue
        with transaction(conn):
            conn.execute(
                "UPDATE enrolment_steps SET status = 'done', error = '', completed_at = ? WHERE id = ?",
                (now(), r["id"]),
            )
            from .repositories.sequences import _finish_if_done

            _finish_if_done(conn, r["enrolment_id"])
        done += 1
    return done


def sync_mailstudio(conn: sqlite3.Connection, client: httpx.Client, full: bool = True) -> dict[str, Any]:
    row = connection(conn, "mail")
    if row is None:
        return {}
    mail = MailStudio(row["base_url"], row["api_key"], client)
    result: dict[str, Any] = {}
    try:
        result["pushed"] = push_suppressions(conn, mail)
        if full:
            result["pulled"] = pull_suppressions(conn, mail)
        result["lists"] = {}
        for link in conn.execute("SELECT * FROM list_links").fetchall():
            try:
                result["lists"][link["id"]] = sync_list(conn, mail, link)
            except AppError as exc:
                with transaction(conn):
                    conn.execute("UPDATE list_links SET last_error = ? WHERE id = ?", (str(exc), link["id"]))
        result["series"] = series_steps(conn, mail)
        error = ""
    except AppError as exc:
        error = str(exc)
        result["error"] = error
    with transaction(conn):
        conn.execute("UPDATE app_connections SET last_sync_at = ?, last_error = ? WHERE app = 'mail'", (now(), error))
    return result


_last_full: dict[str, datetime] = {}


def run(settings: Settings) -> None:
    main = connect(settings.database_path)
    try:
        places = tenancy.active_places(main, settings)
    finally:
        main.close()
    with httpx.Client(timeout=TIMEOUT, transport=transport) as client:
        for where in places:
            if not where.database_path.exists():
                continue
            conn = connect(where.database_path)
            try:
                if conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'app_connections'").fetchone() is None:
                    continue
                moment = datetime.now(UTC)
                last = _last_full.get(where.account_id)
                full = last is None or (moment - last).total_seconds() >= 300  # pull every 5 minutes
                if full:
                    _last_full[where.account_id] = moment
                sync_mailstudio(conn, client, full)
            except Exception:
                log.exception("MailStudio sync failed for %s", where.account_id)
            finally:
                conn.close()


JOBS.append(Job("mailsync", 60, run))
