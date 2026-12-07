"""Telling StudioHub what happened, for its activity feed and automations (contract 2 events,
StudioHub design §4.3).

Behind the hub only. `queue()` runs inside the transaction that makes the change, so an event is
saved with its change or not at all; a thread sends it a moment later
(`POST /_hub/api/apps/contact/events`), and keeps trying for a day if the hub can't be reached.
Each has its own id, so sending one twice is harmless.

Importing a file doesn't report each person added or changed: a thousand "new contact"
automations is never what anyone meant. Consent changes are always reported.
"""

from __future__ import annotations

import json
import logging
import sqlite3
import threading
import time
import urllib.error
import urllib.request
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from datetime import UTC, datetime, timedelta
from typing import Any

from . import tenancy
from .config import APP_FOLDER, Place, Settings
from .db import connect, now, transaction
from .ids import new_id

log = logging.getLogger("contact.hub")

KEEP = timedelta(days=1)
RETRY_AFTER = (5, 15, 60, 300, 900, 3600)  # seconds after each failed try; the last one repeats

PERSON_EXAMPLE: dict[str, Any] = {
    "email": "sam@example.com",
    "name": "Sam Lee",
    "phone": "+61 400 000 000",
    "company": "Lee Catering",
    "address": {"line1": "12 Hay St", "line2": "", "city": "Perth", "region": "WA", "postcode": "6000",
                "country": "AU"},
    "contact_id": "per_01JEXAMPLE0000000000000000",
}  # fmt: skip
_DEAL = {"id": "del_01JEXAMPLE0000000000000000", "title": "Kitchen refit", "value": 4200.0, "currency": "AUD"}

MANIFEST_EVENTS: list[dict[str, Any]] = [
    {
        "type": "contact.created",
        "summary": "{person.name} was added to Contact",
        "feed": True,
        "example": {"person": PERSON_EXAMPLE, "tags": ["website"]},
    },
    {
        "type": "contact.updated",
        "summary": "{person.name}'s details changed",
        "feed": False,
        "example": {"person": PERSON_EXAMPLE, "tags": ["website"], "changed": ["phones"]},
    },
    {
        "type": "contact.consent_changed",
        "summary": "{person.name}: {what}",
        "feed": True,
        "example": {
            "person": PERSON_EXAMPLE, "what": "no more email", "unsubscribed": True, "do_not_email": True,
            "do_not_contact": False, "marketing_consent": "withdrawn", "changed": ["do_not_email"],
            "source": "Asked by phone", "origin": "contact",
        },
    },
    {
        "type": "deal.won",
        "summary": "Won: {deal.title}",
        "feed": True,
        "example": {"person": PERSON_EXAMPLE, "deal": {**_DEAL, "status": "won", "lost_reason": ""}},
    },
    {
        "type": "deal.lost",
        "summary": "Lost: {deal.title}",
        "feed": True,
        "example": {"person": PERSON_EXAMPLE, "deal": {**_DEAL, "status": "lost", "lost_reason": "Price"}},
    },
    {
        "type": "task.completed",
        "summary": "Done: {task.title}",
        "feed": True,
        "example": {"person": PERSON_EXAMPLE, "task": {"id": "tsk_01JEXAMPLE0000000000000000", "title": "Ring Sam"}},
    },
    {
        "type": "sequence.enrolled",
        "summary": "{person.name} started the sequence {sequence.name}",
        "feed": True,
        "example": {"person": PERSON_EXAMPLE, "sequence": {"id": "seq_01JEXAMPLE0000000000000000",
                                                           "name": "New enquiry"}},
    },
]  # fmt: skip

NAMES = {"consent.changed": "contact.consent_changed"}
"""Contact's own names for events (its webhooks') that the hub knows by another."""
_TYPES = frozenset(e["type"] for e in MANIFEST_EVENTS)

enabled = False
"""Behind StudioHub: set when the app starts."""

RUN: ContextVar[str | None] = ContextVar("hub_run", default=None)
"""The automation run behind the current change, if any (hubactions.py)."""
AUTOMATION: ContextVar[str | None] = ContextVar("hub_automation", default=None)
"""Its automation's name."""
_IMPORTING: ContextVar[bool] = ContextVar("importing", default=False)


@contextmanager
def importing() -> Iterator[None]:
    """While a file is imported: people added or changed aren't reported one by one."""
    reset = _IMPORTING.set(True)
    try:
        yield
    finally:
        _IMPORTING.reset(reset)


# ---------------------------------------------------------------------------
# What's said


def person(conn: sqlite3.Connection, person_id: str) -> dict[str, Any] | None:
    """Someone in the shared Person shape (design §4.4). None if they've been deleted."""
    from .errors import ProblemError
    from .repositories import people

    try:
        p = people.view(conn, person_id)
    except ProblemError:
        return None
    address: dict[str, Any] = next(iter(p["addresses"]), {})
    return {
        "email": p["primary_email"],
        "name": p["name"],
        "phone": p["primary_phone"] or "",
        "company": next((o["name"] for o in p["organisations"]), ""),
        "address": {k: address.get(k) or "" for k in ("line1", "line2", "city", "region", "postcode", "country")},
        "contact_id": person_id,
    }


def _consent_words(data: dict[str, Any]) -> str:
    if data["do_not_contact"]:
        return "don't contact"
    if data["do_not_email"]:
        return "no more email"
    if data["marketing_consent"] == "withdrawn":
        return "no more marketing email"
    if data["marketing_consent"] == "granted":
        return "agreed to marketing email"
    return "can be emailed"


def _describe(kind: str, given: dict[str, Any]) -> tuple[str | None, dict[str, Any], str]:
    """(whose details to send, the event's own data, the record's place in the app)."""
    if kind in ("contact.created", "contact.updated"):
        data = {"tags": given.get("tags", []), **({"changed": given["changed"]} if "changed" in given else {})}
        return given["id"], data, f"/people/{given['id']}"
    if kind == "contact.consent_changed":
        kept = ("do_not_contact", "do_not_email", "marketing_consent", "changed", "source", "origin")
        data = {k: given[k] for k in kept}
        data["what"] = _consent_words(given)
        data["unsubscribed"] = bool(
            given["do_not_contact"] or given["do_not_email"] or given["marketing_consent"] == "withdrawn"
        )
        return given["person_id"], data, f"/people/{given['person_id']}"
    who = (given.get("person") or {}).get("id") or given.get("person_id")
    if kind.startswith("deal."):
        kept = ("id", "title", "value", "currency", "status", "lost_reason")
        return who, {"deal": {k: given[k] for k in kept}}, f"/deals/{given['id']}"
    if kind == "task.completed":
        deal = (given.get("deal") or {}).get("id")
        link = f"/people/{who}" if who else f"/deals/{deal}" if deal else "/today"
        return who, {"task": {"id": given["id"], "title": given["title"]}}, link
    return who, {"sequence": given["sequence"]}, f"/people/{who}"


# ---------------------------------------------------------------------------
# Saved with the change


_waiting: dict[str, float] = {}
"""Account databases with something to send, and until when to keep looking (the change may
not be saved yet when it's queued)."""
_waiting_lock = threading.Lock()


def queue(conn: sqlite3.Connection, event: str, given: dict[str, Any]) -> None:
    """Call inside the transaction that makes the change (events.emit does)."""
    kind = NAMES.get(event, event)
    if not enabled or kind not in _TYPES:
        return
    if _IMPORTING.get() and kind in ("contact.created", "contact.updated"):
        return
    person_id, data, link = _describe(kind, given)
    conn.execute(
        "INSERT INTO hub_events (id, type, occurred_at, person_id, data, link, caused_by, automation,"
        " next_attempt_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (new_id("event"), kind, now(), person_id, json.dumps(data, default=str), link, RUN.get(), AUTOMATION.get(),
         now()),
    )  # fmt: skip
    path = conn.execute("PRAGMA database_list").fetchone()["file"]
    with _waiting_lock:
        _waiting[path] = time.monotonic() + 5


# ---------------------------------------------------------------------------
# Sent a moment later


def _post(settings: Settings, body: dict[str, Any]) -> None:
    request = urllib.request.Request(
        f"{settings.hub_url}/_hub/api/apps/{APP_FOLDER}/events",
        data=json.dumps(body).encode(),
        method="POST",
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {settings.app_credential}"},
    )
    with urllib.request.urlopen(request, timeout=10) as response:  # the hub's internal address
        response.read()


send: Callable[[Settings, dict[str, Any]], None] = _post
"""Replaced in tests."""


def _body(settings: Settings, conn: sqlite3.Connection, row: sqlite3.Row, account: str) -> dict[str, Any]:
    data = json.loads(row["data"])
    data["person"] = person(conn, row["person_id"]) if row["person_id"] else None
    return {
        "id": row["id"],
        "type": row["type"],
        "account": account,
        "occurred_at": row["occurred_at"],
        "actor": {"type": "automation", "name": row["automation"] or ""} if row["caused_by"] else None,
        "data": data,
        "caused_by": row["caused_by"],
        "link": settings.prefix + row["link"] if row["link"] else None,
    }


def _refused(exc: Exception) -> bool:
    """The hub answered, and asking again won't change its mind."""
    return isinstance(exc, urllib.error.HTTPError) and exc.code in (400, 404, 413, 422)


def deliver(settings: Settings, where: Place, account: str) -> int:
    """Send one account's events, oldest first. Returns how many went."""
    conn = connect(where.database_path)
    sent = 0
    try:
        moment = datetime.now(UTC)
        stale = (moment - KEEP).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        for row in conn.execute(
            "SELECT * FROM hub_events WHERE next_attempt_at <= ? ORDER BY id LIMIT 500", (now(),)
        ).fetchall():
            try:
                send(settings, _body(settings, conn, row, account))
                sent += 1
            except Exception as exc:
                if not _refused(exc) and row["occurred_at"] > stale:
                    wait = RETRY_AFTER[min(row["attempts"], len(RETRY_AFTER) - 1)]
                    later = (moment + timedelta(seconds=wait)).isoformat(timespec="milliseconds")
                    with transaction(conn):
                        conn.execute(
                            "UPDATE hub_events SET attempts = attempts + 1, next_attempt_at = ? WHERE id = ?",
                            (later.replace("+00:00", "Z"), row["id"]),
                        )
                    break  # the hub's away: the rest would fail too, and they go in order
                log.warning("StudioHub didn't take %s for %s: %s", row["type"], account, exc)
            with transaction(conn):
                conn.execute("DELETE FROM hub_events WHERE id = ?", (row["id"],))
    finally:
        conn.close()
    return sent


def deliver_all(settings: Settings, only: set[str] | None = None) -> int:
    """Every account's (or only those whose database is named)."""
    if not (settings.hub_url and settings.app_credential):
        return 0
    main = connect(settings.database_path)
    try:
        places = [(p, tenancy.get(main, p.account_id)["hub_name"]) for p in tenancy.active_places(main, settings)]
    finally:
        main.close()
    sent = 0
    for where, account in places:
        path = where.database_path
        if path.exists() and (only is None or str(path.resolve()) in only):
            try:
                sent += deliver(settings, where, account)
            except Exception:
                log.exception("Couldn't send %s's events to StudioHub", account)
    return sent


def _take_waiting() -> set[str]:
    from pathlib import Path

    moment = time.monotonic()
    with _waiting_lock:
        found = {str(Path(p).resolve()) for p in _waiting}
        for path in [p for p, until in _waiting.items() if until < moment]:
            del _waiting[path]
    return found


def keep_sending(settings: Settings, stop: threading.Event, tick: float = 1.0, sweep: float = 60.0) -> None:
    """The sending thread: accounts with something new each second, all of them each minute."""
    last = -sweep
    while not stop.wait(tick):
        try:
            moment = time.monotonic()
            if moment - last >= sweep:
                last = moment
                deliver_all(settings)
            elif only := _take_waiting():
                deliver_all(settings, only)
        except Exception:
            log.exception("Couldn't send events to StudioHub")
