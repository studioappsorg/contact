"""Personal sequences: scheduled one-to-one follow-ups, different for every client.

A sequence is a list of steps (email, task; Campaign series steps from 0.9), each a number
of days after the one before (or after enrolment), at a time of day. Enrolling a person plans
their steps. When a step falls due, an email step either becomes a draft in the Due today
queue ("review first", the default) or is sent as it is ("auto-send", within business hours);
a task step makes a task. A reply, a closed deal, do-not-contact or a bounce stops it.
"""

from __future__ import annotations

import sqlite3
from datetime import UTC, date, datetime, time, timedelta
from typing import Annotated, Any, Literal
from zoneinfo import ZoneInfo

from pydantic import Field, field_validator

from .. import audit, clock, events
from ..auth import Principal
from ..db import now, transaction
from ..errors import ProblemError, not_found
from ..ids import new_id
from ..schemas import Long, Short, Strict
from . import activities, email, people, tasks

StepType = Literal["email", "task", "series_add", "series_wait"]


class SequenceIn(Strict):
    name: Annotated[str, Field(min_length=1, max_length=100)]
    description: Annotated[str, Field(max_length=1000)] = ""
    stop_on_reply: bool = True
    stop_on_deal_closed: bool = True
    hours_start: Annotated[int, Field(ge=0, le=23)] = 8
    hours_end: Annotated[int, Field(ge=1, le=24)] = 18
    status: Literal["active", "paused", "archived"] = "active"


def _time(value: str) -> str:
    parts = value.split(":")
    if (
        len(parts) != 2
        or not all(p.isdigit() for p in parts)
        or not (0 <= int(parts[0]) < 24 and 0 <= int(parts[1]) < 60)
    ):
        raise ValueError("Use a time like 09:00")
    return f"{int(parts[0]):02d}:{int(parts[1]):02d}"


class StepIn(Strict):
    type: StepType = "email"
    delay_days: Annotated[int, Field(ge=0, le=365)] = 0
    delay_basis: Literal["previous", "enrolment"] = "previous"
    send_time: str = "09:00"
    skip_weekends: bool = True
    send_mode: Literal["review", "auto"] = "review"
    """Review first (default): a draft waits in Due today. Auto-send: sent as written."""
    subject: Short = ""
    body: Long = ""
    task_title: Short = ""
    series_id: Annotated[str, Field(max_length=100)] = ""

    @field_validator("send_time")
    @classmethod
    def _send_time(cls, value: str) -> str:
        return _time(value)


class EnrolIn(Strict):
    sequence_id: str
    person_ids: list[str] = Field(min_length=1, max_length=5000)
    deal_id: str | None = None
    sender_user_id: str | None = None
    """Whose mailbox the emails come from. Defaults to you."""


class DraftIn(Strict):
    subject: Short | None = None
    body: Long | None = None
    scheduled_at: datetime | None = None


class SendDraftIn(Strict):
    subject: Short = Field(min_length=1)
    body: Long = Field(min_length=1)


# ---------------------------------------------------------------------------
# Sequences and steps


def _seq(conn: sqlite3.Connection, sequence_id: str) -> sqlite3.Row:
    row: sqlite3.Row | None = conn.execute("SELECT * FROM sequences WHERE id = ?", (sequence_id,)).fetchone()
    if row is None:
        raise not_found("Sequence", sequence_id)
    return row


def steps(conn: sqlite3.Connection, sequence_id: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM sequence_steps WHERE sequence_id = ? AND deleted_at IS NULL ORDER BY position", (sequence_id,)
    ).fetchall()
    return [
        {
            "id": r["id"],
            "position": r["position"],
            "type": r["type"],
            "delay_days": r["delay_days"],
            "delay_basis": r["delay_basis"],
            "send_time": r["send_time"],
            "skip_weekends": bool(r["skip_weekends"]),
            "send_mode": r["send_mode"],
            "subject": r["subject"],
            "body": r["body"],
            "task_title": r["task_title"],
            "series_id": r["series_id"],
        }
        for r in rows
    ]


def stats(conn: sqlite3.Connection, sequence_id: str) -> dict[str, Any]:
    counts = {
        r["status"]: r["n"]
        for r in conn.execute(
            "SELECT status, COUNT(*) AS n FROM enrolments WHERE sequence_id = ? GROUP BY status", (sequence_id,)
        )
    }
    reasons = {
        r["stop_reason"]: r["n"]
        for r in conn.execute(
            "SELECT stop_reason, COUNT(*) AS n FROM enrolments WHERE sequence_id = ? AND status = 'stopped'"
            " GROUP BY stop_reason",
            (sequence_id,),
        )
    }
    total = sum(counts.values())
    replied = reasons.get("reply", 0)
    return {
        "enrolled": total,
        "active": counts.get("active", 0) + counts.get("paused", 0),
        "completed": counts.get("completed", 0),
        "stopped": counts.get("stopped", 0),
        "stopped_by": reasons,
        "reply_rate": round(replied / total, 3) if total else 0.0,
    }


def view(conn: sqlite3.Connection, sequence_id: str) -> dict[str, Any]:
    r = _seq(conn, sequence_id)
    return {
        "id": r["id"],
        "name": r["name"],
        "description": r["description"],
        "status": r["status"],
        "owner_user_id": r["owner_user_id"],
        "stop_on_reply": bool(r["stop_on_reply"]),
        "stop_on_deal_closed": bool(r["stop_on_deal_closed"]),
        "hours_start": r["hours_start"],
        "hours_end": r["hours_end"],
        "steps": steps(conn, sequence_id),
        "stats": stats(conn, sequence_id),
        "created_at": r["created_at"],
        "updated_at": r["updated_at"],
    }


def list_sequences(conn: sqlite3.Connection, include_archived: bool = False) -> list[dict[str, Any]]:
    where = "" if include_archived else "WHERE status != 'archived'"
    return [view(conn, r["id"]) for r in conn.execute(f"SELECT id FROM sequences {where} ORDER BY name")]


def create_sequence(conn: sqlite3.Connection, who: Principal | None, body: SequenceIn) -> str:
    sid = new_id("sequence")
    moment = now()
    conn.execute(
        "INSERT INTO sequences (id, name, description, status, owner_user_id, stop_on_reply, stop_on_deal_closed,"
        " hours_start, hours_end, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            sid,
            body.name,
            body.description,
            body.status,
            who.id if who else None,
            int(body.stop_on_reply),
            int(body.stop_on_deal_closed),
            body.hours_start,
            body.hours_end,
            moment,
            moment,
        ),
    )
    audit.record(conn, who, "sequence", sid, "created", {"name": [None, body.name]})
    return sid


def update_sequence(conn: sqlite3.Connection, who: Principal | None, sequence_id: str, body: SequenceIn) -> None:
    _seq(conn, sequence_id)
    if body.hours_end <= body.hours_start:
        raise ProblemError(422, "bad-hours", "Business hours must end after they start", None)
    conn.execute(
        "UPDATE sequences SET name = ?, description = ?, status = ?, stop_on_reply = ?, stop_on_deal_closed = ?,"
        " hours_start = ?, hours_end = ?, updated_at = ? WHERE id = ?",
        (
            body.name,
            body.description,
            body.status,
            int(body.stop_on_reply),
            int(body.stop_on_deal_closed),
            body.hours_start,
            body.hours_end,
            now(),
            sequence_id,
        ),
    )
    audit.record(conn, who, "sequence", sequence_id, "updated")


def _check_step(body: StepIn) -> None:
    if body.type == "email" and not (body.subject.strip() and body.body.strip()):
        raise ProblemError(422, "email-needs-text", "An email step needs a subject and a message", None)
    if body.type == "task" and not body.task_title.strip():
        raise ProblemError(422, "task-needs-title", "A task step needs a title", None)
    if body.type in ("series_add", "series_wait") and not body.series_id:
        raise ProblemError(422, "series-needed", "Choose a Campaign series", None)


def add_step(conn: sqlite3.Connection, sequence_id: str, body: StepIn, position: int | None = None) -> str:
    _seq(conn, sequence_id)
    _check_step(body)
    existing = [s["id"] for s in steps(conn, sequence_id)]
    step_id = new_id("step")
    conn.execute(
        "INSERT INTO sequence_steps (id, sequence_id, position, type, delay_days, delay_basis, send_time,"
        " skip_weekends, send_mode, subject, body, task_title, series_id)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            step_id,
            sequence_id,
            len(existing),
            body.type,
            body.delay_days,
            body.delay_basis,
            body.send_time,
            int(body.skip_weekends),
            body.send_mode,
            body.subject,
            body.body,
            body.task_title,
            body.series_id,
        ),
    )
    if position is not None and position < len(existing):
        move_step(conn, sequence_id, step_id, position)
    return step_id


def update_step(conn: sqlite3.Connection, sequence_id: str, step_id: str, body: StepIn) -> None:
    _check_step(body)
    done = conn.execute(
        "UPDATE sequence_steps SET type = ?, delay_days = ?, delay_basis = ?, send_time = ?, skip_weekends = ?,"
        " send_mode = ?, subject = ?, body = ?, task_title = ?, series_id = ?"
        " WHERE id = ? AND sequence_id = ? AND deleted_at IS NULL",
        (
            body.type,
            body.delay_days,
            body.delay_basis,
            body.send_time,
            int(body.skip_weekends),
            body.send_mode,
            body.subject,
            body.body,
            body.task_title,
            body.series_id,
            step_id,
            sequence_id,
        ),
    ).rowcount
    if not done:
        raise not_found("Step", step_id)


def move_step(conn: sqlite3.Connection, sequence_id: str, step_id: str, position: int) -> None:
    order = [s["id"] for s in steps(conn, sequence_id)]
    if step_id not in order:
        raise not_found("Step", step_id)
    order.remove(step_id)
    order.insert(max(0, min(position, len(order))), step_id)
    for i, sid in enumerate(order):
        conn.execute("UPDATE sequence_steps SET position = ? WHERE id = ?", (i, sid))


def delete_step(conn: sqlite3.Connection, sequence_id: str, step_id: str) -> None:
    done = conn.execute(
        "UPDATE sequence_steps SET deleted_at = ? WHERE id = ? AND sequence_id = ? AND deleted_at IS NULL",
        (now(), step_id, sequence_id),
    ).rowcount
    if not done:
        raise not_found("Step", step_id)
    conn.execute(
        "UPDATE enrolment_steps SET status = 'cancelled'"
        " WHERE step_id = ? AND status IN ('scheduled', 'due', 'waiting')",
        (step_id,),
    )
    for i, s in enumerate(steps(conn, sequence_id)):
        conn.execute("UPDATE sequence_steps SET position = ? WHERE id = ?", (i, s["id"]))


# ---------------------------------------------------------------------------
# Planning


def person_zone(conn: sqlite3.Connection, person_id: str) -> ZoneInfo:
    row = conn.execute("SELECT timezone FROM people WHERE id = ?", (person_id,)).fetchone()
    if row and row["timezone"]:
        try:
            return ZoneInfo(row["timezone"])
        except (KeyError, ValueError):
            pass
    return clock.zone(conn)


def _at(day: date, hhmm: str, zone: ZoneInfo, skip_weekends: bool) -> datetime:
    while skip_weekends and day.weekday() >= 5:
        day += timedelta(days=1)
    hour, minute = (int(x) for x in hhmm.split(":"))
    return datetime.combine(day, time(hour, minute), tzinfo=zone)


def plan(step_list: list[dict[str, Any]], start: datetime, zone: ZoneInfo) -> list[datetime]:
    """When each step falls due, for an enrolment starting at `start`."""
    planned: list[datetime] = []
    previous = start
    for step in step_list:
        base = start if step["delay_basis"] == "enrolment" or not planned else previous
        if step["delay_days"] == 0:
            moment = base
            if step["skip_weekends"] and moment.astimezone(zone).weekday() >= 5:
                moment = _at(moment.astimezone(zone).date(), step["send_time"], zone, True)
        else:
            moment = _at(
                base.astimezone(zone).date() + timedelta(days=step["delay_days"]),
                step["send_time"],
                zone,
                step["skip_weekends"],
            )
        planned.append(moment)
        previous = moment
    return planned


def _iso(moment: datetime) -> str:
    return clock.to_utc_iso(moment)


def _has_email_steps(step_list: list[dict[str, Any]]) -> bool:
    return any(s["type"] == "email" for s in step_list)


def enrol(conn: sqlite3.Connection, who: Principal | None, body: EnrolIn) -> dict[str, Any]:
    seq = _seq(conn, body.sequence_id)
    if seq["status"] != "active":
        raise ProblemError(409, "sequence-not-active", "This sequence is paused or archived", None)
    step_list = steps(conn, body.sequence_id)
    if not step_list:
        raise ProblemError(422, "no-steps", "Add a step to the sequence first", None)
    sender = body.sender_user_id or (who.id if who and who.kind == "user" else None)
    if not sender:
        raise ProblemError(422, "sender-needed", "Say whose email the sequence sends from", "Send sender_user_id.")
    if _has_email_steps(step_list) and email.config_for(conn, sender) is None:
        raise ProblemError(
            409, "no-mail-account", "Set up email first", "The sender needs email set up (under Your email)."
        )
    result: dict[str, Any] = {"enrolled": [], "skipped": []}
    for person_id in dict.fromkeys(body.person_ids):
        try:
            view_ = people.view(conn, person_id)
        except ProblemError:
            result["skipped"].append({"person_id": person_id, "reason": "not found"})
            continue
        consent = view_["consent"]
        if consent["do_not_contact"] or (
            _has_email_steps(step_list) and (consent["do_not_email"] or not view_["primary_email"])
        ):
            reason = "do not contact" if consent["do_not_contact"] else "can't be emailed"
            result["skipped"].append({"person_id": person_id, "name": view_["name"], "reason": reason})
            continue
        if conn.execute(
            "SELECT 1 FROM enrolments WHERE sequence_id = ? AND person_id = ? AND status IN ('active', 'paused')",
            (body.sequence_id, person_id),
        ).fetchone():
            result["skipped"].append({"person_id": person_id, "name": view_["name"], "reason": "already in it"})
            continue
        enrolment_id = new_id("enrolment")
        start = clock.utcnow()
        conn.execute(
            "INSERT INTO enrolments (id, sequence_id, person_id, deal_id, sender_user_id, started_at, created_by)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (enrolment_id, body.sequence_id, person_id, body.deal_id, sender, _iso(start), who.id if who else None),
        )
        for step, moment in zip(step_list, plan(step_list, start, person_zone(conn, person_id)), strict=True):
            conn.execute(
                "INSERT INTO enrolment_steps (id, enrolment_id, step_id, position, scheduled_at)"
                " VALUES (?, ?, ?, ?, ?)",
                (new_id("step"), enrolment_id, step["id"], step["position"], _iso(moment)),
            )
        activities.system(
            conn,
            who,
            f"Added to sequence “{seq['name']}”",
            person_id=person_id,
            deal_id=body.deal_id,
            payload={"enrolment_id": enrolment_id},
        )
        result["enrolled"].append({"person_id": person_id, "enrolment_id": enrolment_id})
        events.emit(
            conn,
            "sequence.enrolled",
            {"person_id": person_id, "enrolment_id": enrolment_id, "sequence": {"id": seq["id"], "name": seq["name"]}},
        )
    return result


# ---------------------------------------------------------------------------
# Enrolments


def _enrolment(conn: sqlite3.Connection, enrolment_id: str) -> sqlite3.Row:
    row: sqlite3.Row | None = conn.execute("SELECT * FROM enrolments WHERE id = ?", (enrolment_id,)).fetchone()
    if row is None:
        raise not_found("Enrolment", enrolment_id)
    return row


def enrolment_view(conn: sqlite3.Connection, enrolment_id: str) -> dict[str, Any]:
    e = _enrolment(conn, enrolment_id)
    seq = _seq(conn, e["sequence_id"])
    rows = conn.execute(
        "SELECT es.*, s.type, s.subject, s.body, s.task_title, s.send_mode, s.delay_days FROM enrolment_steps es"
        " JOIN sequence_steps s ON s.id = es.step_id WHERE es.enrolment_id = ? ORDER BY es.position, es.scheduled_at",
        (enrolment_id,),
    ).fetchall()
    person = people.summary(conn, e["person_id"])
    return {
        "id": e["id"],
        "sequence": {"id": seq["id"], "name": seq["name"]},
        "person": {"id": person["id"], "name": person["name"], "email": person["primary_email"]},
        "deal_id": e["deal_id"],
        "sender_user_id": e["sender_user_id"],
        "status": e["status"],
        "stop_reason": e["stop_reason"],
        "started_at": e["started_at"],
        "finished_at": e["finished_at"],
        "steps": [
            {
                "id": r["id"],
                "position": r["position"],
                "type": r["type"],
                "send_mode": r["send_mode"],
                "scheduled_at": r["scheduled_at"],
                "status": r["status"],
                "subject": r["draft_subject"] or r["subject"],
                "body": r["draft_body"] or r["body"],
                "task_title": r["task_title"],
                "edited": bool(r["edited"]),
                "email_id": r["email_id"],
                "task_id": r["task_id"],
                "error": r["error"],
                "completed_at": r["completed_at"],
            }
            for r in rows
        ],
    }


def enrolments(
    conn: sqlite3.Connection,
    *,
    person_id: str | None = None,
    sequence_id: str | None = None,
    status: str | None = None,
    limit: int = 200,
) -> list[dict[str, Any]]:
    where, params = "1 = 1", []
    if person_id:
        where += " AND person_id = ?"
        params.append(person_id)
    if sequence_id:
        where += " AND sequence_id = ?"
        params.append(sequence_id)
    if status:
        where += " AND status = ?"
        params.append(status)
    rows = conn.execute(
        f"SELECT id FROM enrolments WHERE {where}"
        " ORDER BY status IN ('active', 'paused') DESC, started_at DESC LIMIT ?",
        (*params, limit),
    ).fetchall()
    return [enrolment_view(conn, r["id"]) for r in rows]


def _finish_if_done(conn: sqlite3.Connection, enrolment_id: str) -> None:
    left = conn.execute(
        "SELECT 1 FROM enrolment_steps WHERE enrolment_id = ? AND status IN ('scheduled', 'due', 'waiting')",
        (enrolment_id,),
    ).fetchone()
    if left is None:
        e = _enrolment(conn, enrolment_id)
        if e["status"] == "active":
            conn.execute(
                "UPDATE enrolments SET status = 'completed', finished_at = ? WHERE id = ?", (now(), enrolment_id)
            )
            seq = _seq(conn, e["sequence_id"])
            activities.system(
                conn, None, f"Finished sequence “{seq['name']}”", person_id=e["person_id"], deal_id=e["deal_id"]
            )


REASONS = {
    "reply": "they replied",
    "deal_closed": "the deal closed",
    "do_not_contact": "they asked not to be contacted",
    "bounce": "the email bounced",
    "manual": "stopped by hand",
    "send_failed": "an email couldn't be sent",
}


def stop(conn: sqlite3.Connection, who: Principal | None, enrolment_id: str, reason: str = "manual") -> None:
    e = _enrolment(conn, enrolment_id)
    if e["status"] not in ("active", "paused"):
        return
    conn.execute(
        "UPDATE enrolments SET status = 'stopped', stop_reason = ?, finished_at = ? WHERE id = ?",
        (reason, now(), enrolment_id),
    )
    conn.execute(
        "UPDATE enrolment_steps SET status = 'cancelled'"
        " WHERE enrolment_id = ? AND status IN ('scheduled', 'due', 'waiting')",
        (enrolment_id,),
    )
    seq = _seq(conn, e["sequence_id"])
    events.emit(
        conn,
        "sequence.stopped",
        {
            "person_id": e["person_id"],
            "enrolment_id": enrolment_id,
            "sequence": {"id": seq["id"], "name": seq["name"]},
            "reason": reason,
        },
    )
    activities.system(
        conn,
        who,
        f"Sequence “{seq['name']}” stopped: {REASONS.get(reason, reason)}",
        person_id=e["person_id"],
        deal_id=e["deal_id"],
        payload={"enrolment_id": enrolment_id},
    )


def pause(conn: sqlite3.Connection, enrolment_id: str, paused: bool) -> None:
    e = _enrolment(conn, enrolment_id)
    if e["status"] not in ("active", "paused"):
        raise ProblemError(409, "finished", "This enrolment has finished", None)
    conn.execute("UPDATE enrolments SET status = ? WHERE id = ?", ("paused" if paused else "active", enrolment_id))


def stop_for_person(conn: sqlite3.Connection, person_id: str, reason: str) -> int:
    """Stop a person's sequences, as the stop rule for `reason` allows. Returns how many."""
    rule = {"reply": "s.stop_on_reply = 1", "deal_closed": "s.stop_on_deal_closed = 1"}.get(reason, "1 = 1")
    rows = conn.execute(
        f"SELECT e.id FROM enrolments e JOIN sequences s ON s.id = e.sequence_id"
        f" WHERE e.person_id = ? AND e.status IN ('active', 'paused') AND {rule}",
        (person_id,),
    ).fetchall()
    for r in rows:
        stop(conn, None, r["id"], reason)
    return len(rows)


def stop_for_deal(conn: sqlite3.Connection, deal_id: str, person_id: str | None) -> int:
    rows = conn.execute(
        "SELECT e.id FROM enrolments e JOIN sequences s ON s.id = e.sequence_id"
        " WHERE e.status IN ('active', 'paused') AND s.stop_on_deal_closed = 1 AND (e.deal_id = ? OR"
        " (e.deal_id IS NULL AND e.person_id = ?))",
        (deal_id, person_id),
    ).fetchall()
    for r in rows:
        stop(conn, None, r["id"], "deal_closed")
    return len(rows)


# ---------------------------------------------------------------------------
# Running due steps (the worker, every minute)


def _sender(main: sqlite3.Connection | None, user_id: str) -> Principal:
    name = "Contact"
    if main is not None:
        row = main.execute("SELECT name, email FROM users WHERE id = ?", (user_id,)).fetchone()
        if row:
            name = row["name"] or row["email"]
    return Principal(user_id, name, frozenset({"read", "write", "send"}), "user")


def _render_draft(conn: sqlite3.Connection, step_row: sqlite3.Row, enrolment: sqlite3.Row) -> tuple[str, str]:
    config = email.config_for(conn, enrolment["sender_user_id"])
    values = email.merge_values(
        conn, enrolment["person_id"], config.from_name if config else "", config.from_email if config else ""
    )
    return email.render(step_row["subject"], values), email.render(step_row["body"], values)


def _in_hours(moment: datetime, zone: ZoneInfo, start: int, end: int, skip_weekends: bool) -> datetime | None:
    """None if `moment` is within business hours; otherwise the next moment that is."""
    local = moment.astimezone(zone)
    ok_day = not (skip_weekends and local.weekday() >= 5)
    if ok_day and start <= local.hour < end:
        return None
    day = local.date() if local.hour < start and ok_day else local.date() + timedelta(days=1)
    return _at(day, f"{start:02d}:00", zone, skip_weekends)


def run_due(
    conn: sqlite3.Connection, main: sqlite3.Connection | None = None, moment: datetime | None = None
) -> dict[str, int]:
    """Process every step that has fallen due. Each step commits on its own."""
    _give_up(conn)
    moment = moment or clock.utcnow()
    done = {"drafts": 0, "sent": 0, "tasks": 0, "failed": 0, "waiting": 0}
    rows = conn.execute(
        "SELECT es.*, s.type, s.subject, s.body, s.task_title, s.send_mode, s.skip_weekends, s.series_id"
        " FROM enrolment_steps es JOIN sequence_steps s ON s.id = es.step_id"
        " JOIN enrolments e ON e.id = es.enrolment_id JOIN sequences q ON q.id = e.sequence_id"
        " WHERE es.status = 'scheduled' AND es.scheduled_at <= ? AND e.status = 'active' AND q.status = 'active'"
        " ORDER BY es.scheduled_at LIMIT 500",
        (_iso(moment),),
    ).fetchall()
    for row in rows:
        with transaction(conn):
            current = conn.execute(
                "SELECT status, sending_since FROM enrolment_steps WHERE id = ?", (row["id"],)
            ).fetchone()
            if current["status"] != "scheduled" or current["sending_since"]:
                continue
            enrolment = _enrolment(conn, row["enrolment_id"])
            seq = _seq(conn, enrolment["sequence_id"])
            if enrolment["status"] != "active" or seq["status"] != "active":
                continue  # since the list was read, and emails before this one can take a while
            # Only the earliest open step of an enrolment runs; later ones wait their turn.
            earlier = conn.execute(
                "SELECT 1 FROM enrolment_steps WHERE enrolment_id = ? AND position < ?"
                " AND status IN ('scheduled', 'due', 'waiting')",
                (row["enrolment_id"], row["position"]),
            ).fetchone()
            if earlier:
                continue
            sender = _sender(main, enrolment["sender_user_id"])
            outgoing: tuple[str, str] | None = None
            if row["type"] == "task":
                task_id = tasks.create(
                    conn,
                    sender,
                    tasks.TaskIn(
                        title=email.render(
                            row["task_title"], email.merge_values(conn, enrolment["person_id"], sender.name, "")
                        ),
                        due_date=clock.today(conn).isoformat(),
                        person_id=enrolment["person_id"],
                        deal_id=enrolment["deal_id"],
                        assignee_user_id=enrolment["sender_user_id"],
                    ),
                    source="sequence",
                )
                conn.execute(
                    "UPDATE enrolment_steps SET status = 'done', task_id = ?, completed_at = ? WHERE id = ?",
                    (task_id, now(), row["id"]),
                )
                done["tasks"] += 1
            elif row["type"] in ("series_add", "series_wait"):
                conn.execute("UPDATE enrolment_steps SET status = 'waiting' WHERE id = ?", (row["id"],))
                done["waiting"] += 1
                _series_step(conn, row, enrolment)
                continue
            elif row["send_mode"] == "review":
                subject, body = (
                    (row["draft_subject"], row["draft_body"]) if row["edited"] else _render_draft(conn, row, enrolment)
                )
                conn.execute(
                    "UPDATE enrolment_steps SET status = 'due', draft_subject = ?, draft_body = ? WHERE id = ?",
                    (subject, body, row["id"]),
                )
                done["drafts"] += 1
                continue
            else:
                later = _in_hours(
                    moment,
                    person_zone(conn, enrolment["person_id"]),
                    seq["hours_start"],
                    seq["hours_end"],
                    bool(row["skip_weekends"]),
                )
                if later is not None:
                    conn.execute("UPDATE enrolment_steps SET scheduled_at = ? WHERE id = ?", (_iso(later), row["id"]))
                    continue
                subject, body = (
                    (row["draft_subject"], row["draft_body"]) if row["edited"] else (row["subject"], row["body"])
                )
                _claim(conn, row["id"])
                outgoing = (subject, body)
            if outgoing is None:
                _finish_if_done(conn, row["enrolment_id"])
        if outgoing is not None:
            try:
                _send_step(conn, sender, enrolment, row["id"], *outgoing)
                done["sent"] += 1
            except ProblemError:
                done["failed"] += 1
    return done


GIVE_UP = timedelta(minutes=10)
UNSURE = "Contact stopped while sending this, so it may or may not have gone. Check before sending it again."


def _claim(conn: sqlite3.Connection, step_id: str) -> None:
    """Before sending a step's email, so nothing else sends it too. Call inside a transaction."""
    conn.execute("UPDATE enrolment_steps SET sending_since = ? WHERE id = ?", (now(), step_id))


def _step_failed(conn: sqlite3.Connection, enrolment_id: str, step_id: str, error: str) -> None:
    """Call inside a transaction."""
    conn.execute(
        "UPDATE enrolment_steps SET status = 'failed', error = ?, sending_since = NULL WHERE id = ?", (error, step_id)
    )
    conn.execute(
        "UPDATE enrolments SET status = 'paused', stop_reason = 'send_failed' WHERE id = ? AND status = 'active'",
        (enrolment_id,),
    )


def _give_up(conn: sqlite3.Connection) -> None:
    """Steps that were being sent when Contact stopped: never sent again unless someone says so."""
    cutoff = _iso(datetime.now(UTC) - GIVE_UP)
    stuck = "SELECT id, enrolment_id FROM enrolment_steps WHERE sending_since < ?"
    if conn.execute(stuck, (cutoff,)).fetchone() is None:
        return
    with transaction(conn):
        for row in conn.execute(stuck, (cutoff,)).fetchall():
            _step_failed(conn, row["enrolment_id"], row["id"], UNSURE)


def _send_step(
    conn: sqlite3.Connection,
    sender: Principal,
    enrolment: sqlite3.Row,
    step_id: str,
    subject: str,
    body: str,
) -> dict[str, Any]:
    """Send a claimed step's email; on failure, record it and stop or pause the enrolment.
    The mail server is spoken to outside any transaction (see email.deliver)."""
    try:
        out = email.prepare(
            conn,
            sender,
            enrolment["sender_user_id"],
            email.SendIn(
                person_id=enrolment["person_id"],
                subject=subject,
                body=body,
                deal_id=enrolment["deal_id"],
            ),
            sender_name=sender.name,
            enrolment_step_id=step_id,
        )
    except ProblemError as exc:
        with transaction(conn):
            _step_failed(conn, enrolment["id"], step_id, exc.detail or exc.title)
            if exc.slug in ("do-not-contact", "do-not-email"):
                stop(conn, None, enrolment["id"], "do_not_contact")
        raise
    error = email.deliver(conn, out)
    with transaction(conn):
        msg_id = email.record(conn, out, error)
        if error:
            _step_failed(conn, enrolment["id"], step_id, error)
        else:
            conn.execute(
                "UPDATE enrolment_steps SET status = 'sent', email_id = ?, draft_subject = ?, draft_body = ?,"
                " error = '', sending_since = NULL, completed_at = ? WHERE id = ?",
                (msg_id, subject, body, now(), step_id),
            )
            _finish_if_done(conn, enrolment["id"])
    if error:
        raise email.send_failed(msg_id, error)
    return email.view(conn, msg_id)


def _series_step(conn: sqlite3.Connection, row: sqlite3.Row, enrolment: sqlite3.Row) -> None:
    """Campaign series steps (0.9) hand over to the integration module when it's there."""
    try:
        from ..integrations import series_step
    except ImportError:
        return
    series_step(conn, row, enrolment)


# ---------------------------------------------------------------------------
# The Due today queue


def queue(conn: sqlite3.Connection, user_id: str | None = None) -> list[dict[str, Any]]:
    where = "es.status IN ('due', 'failed') AND e.status IN ('active', 'paused')"
    params: list[Any] = []
    if user_id:
        where += " AND e.sender_user_id = ?"
        params.append(user_id)
    rows = conn.execute(
        "SELECT es.id, es.enrolment_id, es.position, es.scheduled_at, es.status, es.draft_subject, es.draft_body,"
        " es.error, e.person_id, e.deal_id, e.sender_user_id, q.id AS sequence_id, q.name AS sequence_name,"
        " (SELECT COUNT(*) FROM sequence_steps x WHERE x.sequence_id = q.id AND x.deleted_at IS NULL) AS steps"
        f" FROM enrolment_steps es JOIN enrolments e ON e.id = es.enrolment_id JOIN sequences q ON q.id = e.sequence_id"
        f" WHERE {where} ORDER BY es.scheduled_at",
        params,
    ).fetchall()
    result = []
    for r in rows:
        person = people.summary(conn, r["person_id"])
        result.append(
            {
                "id": r["id"],
                "enrolment_id": r["enrolment_id"],
                "status": r["status"],
                "error": r["error"],
                "scheduled_at": r["scheduled_at"],
                "subject": r["draft_subject"],
                "body": r["draft_body"],
                "step_number": r["position"] + 1,
                "steps": r["steps"],
                "sequence": {"id": r["sequence_id"], "name": r["sequence_name"]},
                "person": {
                    "id": person["id"],
                    "name": person["name"],
                    "email": person["primary_email"],
                    "organisation": (person["organisation"] or {}).get("name"),
                },
                "deal_id": r["deal_id"],
                "sender_user_id": r["sender_user_id"],
            }
        )
    return result


def _queue_row(conn: sqlite3.Connection, step_id: str) -> tuple[sqlite3.Row, sqlite3.Row]:
    row = conn.execute("SELECT * FROM enrolment_steps WHERE id = ?", (step_id,)).fetchone()
    if row is None:
        raise not_found("Step", step_id)
    return row, _enrolment(conn, row["enrolment_id"])


def send_draft(conn: sqlite3.Connection, who: Principal, step_id: str, body: SendDraftIn) -> dict[str, Any]:
    with transaction(conn):
        row, enrolment = _queue_row(conn, step_id)
        _not_sending(row)
        if row["status"] not in ("due", "failed"):
            raise ProblemError(409, "not-due", "This step isn't waiting to be sent", None)
        if enrolment["status"] == "paused" and enrolment["stop_reason"] == "send_failed":
            conn.execute("UPDATE enrolments SET status = 'active', stop_reason = '' WHERE id = ?", (enrolment["id"],))
            enrolment = _enrolment(conn, enrolment["id"])
        _claim(conn, step_id)
    sender = (
        who
        if who.kind == "user" and who.id == enrolment["sender_user_id"]
        else _sender(None, enrolment["sender_user_id"])
    )
    sent = _send_step(conn, sender, enrolment, step_id, body.subject, body.body)
    with transaction(conn):
        _reschedule_after(conn, enrolment, row["position"])
    return sent


def _not_sending(row: sqlite3.Row) -> None:
    if row["sending_since"]:
        raise ProblemError(409, "being-sent", "This email is being sent now", None)


def _reschedule_after(conn: sqlite3.Connection, enrolment: sqlite3.Row, position: int) -> None:
    """A review step sent late: later steps counted from it move on by the same delay."""
    later = conn.execute(
        "SELECT es.id, s.delay_days, s.delay_basis, s.send_time, s.skip_weekends, es.position FROM enrolment_steps es"
        " JOIN sequence_steps s ON s.id = es.step_id WHERE es.enrolment_id = ? AND es.position > ?"
        " AND es.status = 'scheduled' ORDER BY es.position",
        (enrolment["id"], position),
    ).fetchall()
    zone = person_zone(conn, enrolment["person_id"])
    previous = clock.utcnow()
    for r in later:
        if r["delay_basis"] == "enrolment":
            break
        if r["delay_days"] == 0:
            moment = previous
        else:
            moment = _at(
                previous.astimezone(zone).date() + timedelta(days=r["delay_days"]),
                r["send_time"],
                zone,
                bool(r["skip_weekends"]),
            )
        current = conn.execute("SELECT scheduled_at FROM enrolment_steps WHERE id = ?", (r["id"],)).fetchone()
        if _iso(moment) > current["scheduled_at"]:
            conn.execute("UPDATE enrolment_steps SET scheduled_at = ? WHERE id = ?", (_iso(moment), r["id"]))
        previous = moment


def skip(conn: sqlite3.Connection, step_id: str) -> None:
    row, enrolment = _queue_row(conn, step_id)
    _not_sending(row)
    if row["status"] not in ("due", "failed", "scheduled", "waiting"):
        raise ProblemError(409, "not-open", "This step has already happened", None)
    conn.execute("UPDATE enrolment_steps SET status = 'skipped', completed_at = ? WHERE id = ?", (now(), step_id))
    if enrolment["status"] == "paused" and enrolment["stop_reason"] == "send_failed":
        conn.execute("UPDATE enrolments SET status = 'active', stop_reason = '' WHERE id = ?", (enrolment["id"],))
    _finish_if_done(conn, enrolment["id"])


def edit_step(conn: sqlite3.Connection, step_id: str, body: DraftIn) -> None:
    row, _ = _queue_row(conn, step_id)
    if row["status"] not in ("scheduled", "due", "failed"):
        raise ProblemError(409, "not-open", "This step has already happened", None)
    template = conn.execute("SELECT subject, body FROM sequence_steps WHERE id = ?", (row["step_id"],)).fetchone()
    if body.subject is not None or body.body is not None:
        conn.execute(
            "UPDATE enrolment_steps SET draft_subject = ?, draft_body = ?, edited = 1 WHERE id = ?",
            (
                body.subject if body.subject is not None else (row["draft_subject"] or template["subject"]),
                body.body if body.body is not None else (row["draft_body"] or template["body"]),
                step_id,
            ),
        )
    if body.scheduled_at is not None and row["status"] == "scheduled":
        moment = body.scheduled_at if body.scheduled_at.tzinfo else body.scheduled_at.replace(tzinfo=UTC)
        conn.execute("UPDATE enrolment_steps SET scheduled_at = ? WHERE id = ?", (_iso(moment), step_id))


def due_count(conn: sqlite3.Connection, user_id: str | None) -> int:
    return len(queue(conn, user_id))
