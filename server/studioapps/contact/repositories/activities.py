"""The activity timeline: everything that's happened with a person, organisation or deal."""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from pydantic import AwareDatetime, Field

from .. import audit
from ..auth import Principal
from ..db import now
from ..errors import ProblemError, not_found
from ..ids import new_id
from ..paging import Page, after_clause
from ..schemas import Long, Short, Strict

Kind = Literal["note", "call", "meeting", "email", "task", "system", "external"]
MANUAL = ("note", "call", "meeting")
COUNTS_AS_CONTACT = ("note", "call", "meeting", "email", "external")


class ActivityIn(Strict):
    type: Literal["note", "call", "meeting"] = "note"
    subject: Short = ""
    body: Long = ""
    occurred_at: AwareDatetime | None = None
    """Defaults to now."""
    duration_minutes: Annotated[int, Field(ge=0, le=24 * 60)] | None = None
    direction: Literal["in", "out"] | None = None
    person_id: str | None = None
    organisation_id: str | None = None
    deal_id: str | None = None


class ActivityUpdate(Strict):
    subject: Short | None = None
    body: Long | None = None
    occurred_at: AwareDatetime | None = None
    duration_minutes: Annotated[int, Field(ge=0, le=24 * 60)] | None = None
    direction: Literal["in", "out"] | None = None


def iso(moment: datetime | None) -> str:
    """A moment as stored: UTC, ISO-8601 with milliseconds and a Z."""
    if moment is None:
        return now()
    return moment.astimezone(UTC).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _check_links(conn: sqlite3.Connection, person_id: str | None, org_id: str | None, deal_id: str | None) -> None:
    if not (person_id or org_id or deal_id):
        raise ProblemError(422, "no-link", "Say who this is about", "Give a person_id, organisation_id or deal_id.")
    if person_id:
        from .people import exists

        exists(conn, person_id)
    if org_id:
        from .organisations import exists as org_exists

        org_exists(conn, org_id)
    if deal_id:
        row = conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'deals'").fetchone()
        if row and not conn.execute("SELECT 1 FROM deals WHERE id = ? AND deleted_at IS NULL", (deal_id,)).fetchone():
            raise not_found("Deal", deal_id)


def _touch_contact(conn: sqlite3.Connection, person_id: str | None, org_id: str | None, at: str) -> None:
    if person_id:
        conn.execute(
            "UPDATE people SET last_activity_at = ?"
            " WHERE id = ? AND (last_activity_at IS NULL OR last_activity_at < ?)",
            (at, person_id, at),
        )
    if org_id:
        conn.execute(
            "UPDATE organisations SET last_activity_at = ?"
            " WHERE id = ? AND (last_activity_at IS NULL OR last_activity_at < ?)",
            (at, org_id, at),
        )


def add(
    conn: sqlite3.Connection,
    who: Principal | None,
    kind: str,
    *,
    subject: str = "",
    body: str = "",
    occurred_at: str | None = None,
    duration_minutes: int | None = None,
    direction: str | None = None,
    person_id: str | None = None,
    organisation_id: str | None = None,
    deal_id: str | None = None,
    source_app: str = "contact",
    source_url: str = "",
    payload: dict[str, Any] | None = None,
    user_name: str | None = None,
) -> str:
    """Add to the timeline. Call inside a transaction."""
    activity_id = new_id("activity")
    moment = now()
    at = occurred_at or moment
    conn.execute(
        "INSERT INTO activities (id, type, subject, body, occurred_at, duration_minutes, direction, person_id,"
        " organisation_id, deal_id, user_id, user_name, source_app, source_url, payload, created_at, updated_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            activity_id,
            kind,
            subject,
            body,
            at,
            duration_minutes,
            direction,
            person_id,
            organisation_id,
            deal_id,
            who.id if who and who.kind == "user" else None,
            user_name if user_name is not None else (audit.actor_name(who) if who else "Contact"),
            source_app,
            source_url,
            json.dumps(payload or {}),
            moment,
            moment,
        ),
    )
    if kind in COUNTS_AS_CONTACT:
        _touch_contact(conn, person_id, organisation_id, at)
    return activity_id


def system(
    conn: sqlite3.Connection,
    who: Principal | None,
    subject: str,
    *,
    person_id: str | None = None,
    organisation_id: str | None = None,
    deal_id: str | None = None,
    payload: dict[str, Any] | None = None,
) -> str:
    return add(
        conn,
        who,
        "system",
        subject=subject,
        person_id=person_id,
        organisation_id=organisation_id,
        deal_id=deal_id,
        payload=payload,
    )


def create(conn: sqlite3.Connection, who: Principal | None, body: ActivityIn) -> str:
    _check_links(conn, body.person_id, body.organisation_id, body.deal_id)
    if not (body.subject.strip() or body.body.strip()):
        raise ProblemError(422, "empty", "Write something", "Give a subject or some text.")
    org_id = body.organisation_id
    activity_id = add(
        conn,
        who,
        body.type,
        subject=body.subject,
        body=body.body,
        occurred_at=iso(body.occurred_at) if body.occurred_at else None,
        duration_minutes=body.duration_minutes,
        direction=body.direction,
        person_id=body.person_id,
        organisation_id=org_id,
        deal_id=body.deal_id,
    )
    audit.record(conn, who, "activity", activity_id, "created", {"type": [None, body.type]})
    return activity_id


def _row(conn: sqlite3.Connection, activity_id: str) -> sqlite3.Row:
    row: sqlite3.Row | None = conn.execute(
        "SELECT * FROM activities WHERE id = ? AND deleted_at IS NULL", (activity_id,)
    ).fetchone()
    if row is None:
        raise not_found("Activity", activity_id)
    return row


def _names(conn: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
    person = org = deal = None
    if row["person_id"]:
        from .people import display_of

        p = conn.execute(
            "SELECT p.first_name, p.last_name, p.display_name,"
            " (SELECT email FROM person_emails e WHERE e.person_id = p.id ORDER BY position LIMIT 1) AS email"
            " FROM people p WHERE p.id = ?",
            (row["person_id"],),
        ).fetchone()
        if p:
            person = {
                "id": row["person_id"],
                "name": display_of(p["first_name"], p["last_name"], p["display_name"], p["email"]),
            }
    if row["organisation_id"]:
        o = conn.execute("SELECT name FROM organisations WHERE id = ?", (row["organisation_id"],)).fetchone()
        if o:
            org = {"id": row["organisation_id"], "name": o["name"]}
    if (
        "deal_id" in row.keys()  # noqa: SIM118 (sqlite3.Row: `in` checks values)
        and row["deal_id"]
        and conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'deals'").fetchone()
    ):
        d = conn.execute("SELECT title FROM deals WHERE id = ?", (row["deal_id"],)).fetchone()
        if d:
            deal = {"id": row["deal_id"], "title": d["title"]}
    return {"person": person, "organisation": org, "deal": deal}


def view_row(conn: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "type": row["type"],
        "subject": row["subject"],
        "body": row["body"],
        "occurred_at": row["occurred_at"],
        "duration_minutes": row["duration_minutes"],
        "direction": row["direction"],
        **_names(conn, row),
        "user_id": row["user_id"],
        "user_name": row["user_name"],
        "source_app": row["source_app"],
        "source_url": row["source_url"],
        "payload": json.loads(row["payload"]),
        "editable": row["type"] in MANUAL,
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def view(conn: sqlite3.Connection, activity_id: str) -> dict[str, Any]:
    return view_row(conn, _row(conn, activity_id))


def update(conn: sqlite3.Connection, who: Principal | None, activity_id: str, body: ActivityUpdate) -> None:
    row = _row(conn, activity_id)
    if row["type"] not in MANUAL:
        raise ProblemError(409, "not-editable", "This entry can't be changed", "Only notes, calls and meetings can.")
    sent = body.model_dump(exclude_unset=True)
    if "occurred_at" in sent:
        sent["occurred_at"] = iso(body.occurred_at) if body.occurred_at else row["occurred_at"]
    for key in ("subject", "body"):
        if key in sent and sent[key] is None:
            sent[key] = ""
    if not sent:
        return
    before = dict(row)
    sets = ", ".join(f"{k} = ?" for k in sent)
    conn.execute(f"UPDATE activities SET {sets}, updated_at = ? WHERE id = ?", (*sent.values(), now(), activity_id))
    audit.record(conn, who, "activity", activity_id, "updated", audit.diff({k: before[k] for k in sent}, sent))


def delete(conn: sqlite3.Connection, who: Principal | None, activity_id: str) -> None:
    row = _row(conn, activity_id)
    if row["type"] not in MANUAL:
        raise ProblemError(409, "not-editable", "This entry can't be deleted", "Only notes, calls and meetings can.")
    conn.execute("UPDATE activities SET deleted_at = ? WHERE id = ?", (now(), activity_id))
    audit.record(conn, who, "activity", activity_id, "deleted", {"type": [row["type"], None]})


def timeline(
    conn: sqlite3.Connection,
    page: Page,
    *,
    person_id: str | None = None,
    organisation_id: str | None = None,
    deal_id: str | None = None,
    types: list[str] | None = None,
) -> dict[str, Any]:
    """Newest first. An organisation's timeline includes its people's."""
    if person_id:
        where, params = "a.person_id = ?", [person_id]
    elif organisation_id:
        where = (
            "(a.organisation_id = ? OR a.person_id IN"
            " (SELECT person_id FROM person_organisations WHERE organisation_id = ?))"
        )
        params = [organisation_id, organisation_id]
    elif deal_id:
        where, params = "a.deal_id = ?", [deal_id]
    else:
        where, params = "1 = 1", []
    where += " AND a.deleted_at IS NULL"
    if types:
        where += f" AND a.type IN ({', '.join('?' * len(types))})"
        params += types
    clause, extra = after_clause(["a.occurred_at", "a.id"], page.after, descending=True)
    rows = conn.execute(
        f"SELECT a.* FROM activities a WHERE {where}{clause} ORDER BY a.occurred_at DESC, a.id DESC LIMIT ? OFFSET ?",
        (*params, *extra, *page.window),
    ).fetchall()
    result = page.result([view_row(conn, r) for r in rows], ["occurred_at", "id"])
    return result | page.total(conn, f"activities a WHERE {where}", params)
