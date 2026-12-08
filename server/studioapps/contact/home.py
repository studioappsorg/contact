"""What needs someone's attention, for StudioHub's left panel (contract 2, design §7.3).

Everyone gets their own: overdue tasks, today's, and sequence emails waiting for them to check,
the same lists as Today. Owners also get what only they can put right: sequence steps that
can't hand over to Campaign, and a Campaign connection that isn't working.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from . import integrations
from .repositories import sequences, tasks


def attention(conn: sqlite3.Connection, user_id: str | None, owner: bool, prefix: str) -> list[dict[str, Any]]:
    """`user_id` is their login here, or None for someone who hasn't opened Contact yet."""
    items: list[dict[str, Any]] = []

    def add(key: str, count: int, one: str, many: str, link: str, level: str = "normal") -> None:
        if count:
            text = one if count == 1 else many.format(count)
            items.append({"key": key, "text": text, "count": count, "link": prefix + link, "level": level})

    if user_id:
        mine = tasks.counts(conn, user_id)
        add("tasks-overdue", mine["overdue"], "1 overdue task", "{} overdue tasks", "/today", "urgent")
        add("tasks-today", mine["today"], "1 task due today", "{} tasks due today", "/today")
        waiting = sequences.due_count(conn, user_id)
        add(
            "emails-to-check",
            waiting,
            "1 email waiting for you to check",
            "{} emails waiting for you to check",
            "/today",
        )
    if owner:
        add("campaign-series", _stuck_steps(conn), "1 sequence step is waiting for Campaign",
            "{} sequence steps are waiting for Campaign", "/sequences")  # fmt: skip
        failing = conn.execute(
            "SELECT COUNT(*) FROM app_connections WHERE app = 'mail' AND enabled = 1 AND last_error != ''"
        ).fetchone()[0]
        add("campaign-connection", failing, "Contact can't connect to Campaign", "", "/settings/apps", "urgent")
    return items


def _stuck_steps(conn: sqlite3.Connection) -> int:
    """Steps handing over to a Campaign series that couldn't: it answered with an error, or it
    isn't connected at all."""
    stuck = "" if integrations.connection(conn, "mail") is None else " AND es.error != ''"
    row = conn.execute(
        "SELECT COUNT(*) FROM enrolment_steps es JOIN sequence_steps s ON s.id = es.step_id"
        " JOIN enrolments e ON e.id = es.enrolment_id"
        f" WHERE es.status = 'waiting' AND s.type = 'series_add' AND e.status = 'active'{stuck}"
    ).fetchone()
    return int(row[0])
