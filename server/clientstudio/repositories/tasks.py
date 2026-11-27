"""Tasks and follow-ups: things to do, by when, about whom."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from typing import Annotated, Any, Literal

from pydantic import Field, field_validator

from .. import audit, clock, events
from ..auth import Principal
from ..db import now
from ..errors import ProblemError, not_found
from ..ids import new_id
from ..schemas import Long, Short, Strict
from . import activities

View = Literal["today", "overdue", "upcoming", "undated", "open", "done", "all"]


def _check_date(value: str | None) -> str | None:
    if value in (None, ""):
        return None
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        raise ValueError("Use a date like 2026-12-01") from None


def _check_time(value: str | None) -> str | None:
    if value in (None, ""):
        return None
    parts = value.split(":")
    if len(parts) < 2 or not all(p.isdigit() for p in parts[:2]):
        raise ValueError("Use a time like 14:30")
    hour, minute = int(parts[0]), int(parts[1])
    if not (0 <= hour < 24 and 0 <= minute < 60):
        raise ValueError("Use a time like 14:30")
    return f"{hour:02d}:{minute:02d}"


class TaskIn(Strict):
    title: Short = Field(min_length=1)
    notes: Long = ""
    due_date: str | None = None
    due_time: str | None = None
    priority: Literal["low", "normal", "high"] = "normal"
    assignee_user_id: str | None = None
    """Defaults to whoever makes the task."""
    person_id: str | None = None
    organisation_id: str | None = None
    deal_id: str | None = None

    @field_validator("due_date")
    @classmethod
    def _date(cls, value: str | None) -> str | None:
        return _check_date(value)

    @field_validator("due_time")
    @classmethod
    def _time(cls, value: str | None) -> str | None:
        return _check_time(value)


class TaskUpdate(Strict):
    title: Annotated[str, Field(min_length=1, max_length=200)] | None = None
    notes: Long | None = None
    due_date: str | None = None
    due_time: str | None = None
    priority: Literal["low", "normal", "high"] | None = None
    assignee_user_id: str | None = None
    person_id: str | None = None
    organisation_id: str | None = None
    deal_id: str | None = None

    @field_validator("due_date")
    @classmethod
    def _date(cls, value: str | None) -> str | None:
        return _check_date(value)

    @field_validator("due_time")
    @classmethod
    def _time(cls, value: str | None) -> str | None:
        return _check_time(value)


def _check_links(conn: sqlite3.Connection, person_id: str | None, org_id: str | None, deal_id: str | None) -> None:
    if person_id:
        from .people import exists

        exists(conn, person_id)
    if org_id:
        from .organisations import exists as org_exists

        org_exists(conn, org_id)
    has_deals = conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'deals'").fetchone()
    if (
        deal_id
        and has_deals
        and not conn.execute("SELECT 1 FROM deals WHERE id = ? AND deleted_at IS NULL", (deal_id,)).fetchone()
    ):
        raise not_found("Deal", deal_id)


def _row(conn: sqlite3.Connection, task_id: str) -> sqlite3.Row:
    row: sqlite3.Row | None = conn.execute(
        "SELECT * FROM tasks WHERE id = ? AND deleted_at IS NULL", (task_id,)
    ).fetchone()
    if row is None:
        raise not_found("Task", task_id)
    return row


def _state(row: sqlite3.Row, today: str, now_iso: str) -> str:
    if row["status"] == "done":
        return "done"
    if not row["due_date"]:
        return "undated"
    if row["due_date"] < today or (row["due_time"] and row["due_at"] < now_iso):
        return "overdue"
    return "today" if row["due_date"] == today else "upcoming"


def view_row(
    conn: sqlite3.Connection, row: sqlite3.Row, today: str | None = None, now_iso: str | None = None
) -> dict[str, Any]:
    today = today or clock.today(conn).isoformat()
    now_iso = now_iso or now()
    names = activities._names(conn, row)
    return {
        "id": row["id"],
        "title": row["title"],
        "notes": row["notes"],
        "due_date": row["due_date"],
        "due_time": row["due_time"],
        "due_at": row["due_at"],
        "priority": row["priority"],
        "status": row["status"],
        "state": _state(row, today, now_iso),
        "assignee_user_id": row["assignee_user_id"],
        **names,
        "source": row["source"],
        "completed_at": row["completed_at"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def view(conn: sqlite3.Connection, task_id: str) -> dict[str, Any]:
    return view_row(conn, _row(conn, task_id))


def create(conn: sqlite3.Connection, who: Principal | None, body: TaskIn, source: str = "manual") -> str:
    _check_links(conn, body.person_id, body.organisation_id, body.deal_id)
    if body.due_time and not body.due_date:
        raise ProblemError(422, "time-without-date", "Give a date as well as a time", None)
    task_id = new_id("task")
    moment = now()
    assignee = body.assignee_user_id or (who.id if who and who.kind == "user" else None)
    conn.execute(
        "INSERT INTO tasks (id, title, notes, due_date, due_time, due_at, priority, assignee_user_id, person_id,"
        " organisation_id, deal_id, source, created_by, created_at, updated_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            task_id,
            body.title,
            body.notes,
            body.due_date,
            body.due_time,
            clock.due_at(conn, body.due_date, body.due_time),
            body.priority,
            assignee,
            body.person_id,
            body.organisation_id,
            body.deal_id,
            source,
            who.id if who else None,
            moment,
            moment,
        ),
    )
    audit.record(conn, who, "task", task_id, "created", {"title": [None, body.title]})
    return task_id


def update(conn: sqlite3.Connection, who: Principal | None, task_id: str, body: TaskUpdate) -> None:
    row = _row(conn, task_id)
    sent = body.model_dump(exclude_unset=True)
    if "title" in sent and not sent["title"]:
        raise ProblemError(422, "title-required", "A task needs a title", None)
    _check_links(conn, sent.get("person_id"), sent.get("organisation_id"), sent.get("deal_id"))
    if "notes" in sent and sent["notes"] is None:
        sent["notes"] = ""
    if "priority" in sent and sent["priority"] is None:
        del sent["priority"]
    due_date = sent.get("due_date", row["due_date"])
    due_time = sent.get("due_time", row["due_time"])
    if "due_date" in sent and not due_date:
        due_time = None
        sent["due_time"] = None
    if due_time and not due_date:
        raise ProblemError(422, "time-without-date", "Give a date as well as a time", None)
    if not sent:
        return
    if "due_date" in sent or "due_time" in sent:
        sent["due_at"] = clock.due_at(conn, due_date, due_time)
    before = dict(row)
    sets = ", ".join(f"{k} = ?" for k in sent)
    conn.execute(f"UPDATE tasks SET {sets}, updated_at = ? WHERE id = ?", (*sent.values(), now(), task_id))
    changes = audit.diff({k: before.get(k) for k in sent}, sent)
    if changes:
        audit.record(conn, who, "task", task_id, "updated", changes)


def complete(conn: sqlite3.Connection, who: Principal | None, task_id: str, done: bool = True) -> None:
    row = _row(conn, task_id)
    if (row["status"] == "done") == done:
        return
    moment = now()
    conn.execute(
        "UPDATE tasks SET status = ?, completed_at = ?, completed_by = ?, updated_at = ? WHERE id = ?",
        ("done" if done else "open", moment if done else None, who.id if who and done else None, moment, task_id),
    )
    audit.record(conn, who, "task", task_id, "completed" if done else "reopened")
    if done:
        events.emit(conn, "task.completed", view(conn, task_id))
    if done and (row["person_id"] or row["organisation_id"] or row["deal_id"]):
        activities.add(
            conn,
            who,
            "task",
            subject=f"Done: {row['title']}",
            body=row["notes"],
            person_id=row["person_id"],
            organisation_id=row["organisation_id"],
            deal_id=row["deal_id"],
            payload={"task_id": task_id},
        )


def delete(conn: sqlite3.Connection, who: Principal | None, task_id: str) -> None:
    row = _row(conn, task_id)
    conn.execute("UPDATE tasks SET deleted_at = ? WHERE id = ?", (now(), task_id))
    audit.record(conn, who, "task", task_id, "deleted", {"title": [row["title"], None]})


def list_tasks(
    conn: sqlite3.Connection,
    *,
    view: View = "open",
    assignee: str | None = None,
    person_id: str | None = None,
    organisation_id: str | None = None,
    deal_id: str | None = None,
    limit: int = 200,
) -> list[dict[str, Any]]:
    today = clock.today(conn).isoformat()
    now_iso = now()
    where = "deleted_at IS NULL"
    params: list[Any] = []
    if assignee == "none":
        where += " AND assignee_user_id IS NULL"
    elif assignee:
        where += " AND assignee_user_id = ?"
        params.append(assignee)
    for column, value in (("person_id", person_id), ("organisation_id", organisation_id), ("deal_id", deal_id)):
        if value:
            where += f" AND {column} = ?"
            params.append(value)
    if organisation_id:  # an organisation's tasks include its people's
        where = where.replace(
            " AND organisation_id = ?",
            " AND (organisation_id = ? OR person_id IN (SELECT person_id FROM person_organisations"
            " WHERE organisation_id = ?))",
        )
        params.insert(params.index(organisation_id) + 1, organisation_id)
    order = (
        "CASE WHEN due_at IS NULL THEN 1 ELSE 0 END, due_at,"
        " CASE priority WHEN 'high' THEN 0 WHEN 'normal' THEN 1 ELSE 2 END, created_at"
    )
    if view == "done":
        where += " AND status = 'done'"
        order = "completed_at DESC"
    elif view == "overdue":
        where += " AND status = 'open' AND (due_date < ? OR (due_time IS NOT NULL AND due_at < ?))"
        params += [today, now_iso]
    elif view == "today":
        where += " AND status = 'open' AND due_date = ? AND NOT (due_time IS NOT NULL AND due_at < ?)"
        params += [today, now_iso]
    elif view == "upcoming":
        where += " AND status = 'open' AND due_date > ?"
        params.append(today)
    elif view == "undated":
        where += " AND status = 'open' AND due_date IS NULL"
    elif view == "open":
        where += " AND status = 'open'"
    rows = conn.execute(f"SELECT * FROM tasks WHERE {where} ORDER BY {order} LIMIT ?", (*params, limit)).fetchall()
    return [view_row(conn, r, today, now_iso) for r in rows]


def counts(conn: sqlite3.Connection, assignee: str | None) -> dict[str, int]:
    return {
        "overdue": len(list_tasks(conn, view="overdue", assignee=assignee, limit=1000)),
        "today": len(list_tasks(conn, view="today", assignee=assignee, limit=1000)),
    }


def follow_up_date(conn: sqlite3.Connection, days: int) -> str:
    return (clock.today(conn) + timedelta(days=days)).isoformat()
