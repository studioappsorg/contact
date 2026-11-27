"""The daily digest: each morning, an email listing your overdue tasks and today's.

A worker job checks every few minutes; each opted-in login gets one per local day, at or
after their chosen hour, if they have anything due."""

from __future__ import annotations

import html
import logging
import sqlite3
from typing import Any

from . import clock, mailer, tenancy
from .config import Settings
from .db import connect, transaction
from .repositories import tasks
from .worker import JOBS, Job

log = logging.getLogger("clientstudio.digest")


def build(
    name: str, account: str, overdue: list[dict[str, Any]], today: list[dict[str, Any]], url: str
) -> tuple[str, str, str]:
    def lines(items: list[dict[str, Any]]) -> list[str]:
        out = []
        for t in items:
            who = (t.get("person") or t.get("organisation") or {}).get("name") or ""
            when = t["due_time"] or ""
            out.append(" · ".join(x for x in (t["title"], who, when) if x))
        return out

    subject = f"Today in {account}: {len(overdue)} overdue, {len(today)} due"
    parts = [f"Good morning {name},", ""]
    if overdue:
        parts += ["Overdue:", *[f"  - {x}" for x in lines(overdue)], ""]
    if today:
        parts += ["Due today:", *[f"  - {x}" for x in lines(today)], ""]
    parts += [f"Open ClientStudio: {url}today"]
    text = "\n".join(parts)

    def section(title: str, items: list[dict[str, Any]]) -> str:
        if not items:
            return ""
        rows = "".join(f"<li>{html.escape(x)}</li>" for x in lines(items))
        heading = f"<h3 style='margin:18px 0 6px;font-size:15px'>{title}</h3>"
        return f"{heading}<ul style='margin:0;padding-left:18px'>{rows}</ul>"

    body = (
        f"<div style='font:15px/1.5 system-ui,sans-serif;color:#2f2a22'><p>Good morning {html.escape(name)},</p>"
        f"{section('Overdue', overdue)}{section('Due today', today)}"
        f"<p style='margin-top:20px'><a href='{html.escape(url)}today'>Open ClientStudio</a></p></div>"
    )
    return subject, text, body


def run_account(settings: Settings, main: sqlite3.Connection, account_id: str, account_name: str) -> int:
    where = tenancy.place(settings, account_id)
    if not where.database_path.exists():
        return 0
    conn = connect(where.database_path)
    sent = 0
    try:
        wanted = conn.execute("SELECT * FROM digests WHERE enabled = 1").fetchall()
        if not wanted:
            return 0
        config = mailer.smtp_settings(conn)
        if not config.configured:
            return 0
        local = clock.local_now(conn)
        today = local.date().isoformat()
        for row in wanted:
            if row["last_sent"] == today or local.hour < row["hour"]:
                continue
            user = main.execute(
                "SELECT u.email, u.name FROM users u JOIN account_members m ON m.user_id = u.id"
                " WHERE u.id = ? AND m.account_id = ?",
                (row["user_id"], account_id),
            ).fetchone()
            if user is None:
                continue
            overdue = tasks.list_tasks(conn, view="overdue", assignee=row["user_id"])
            due = tasks.list_tasks(conn, view="today", assignee=row["user_id"])
            if overdue or due:
                subject, text, body = build(user["name"] or user["email"], account_name, overdue, due, settings.app_url)
                message = mailer.Message(to=user["email"], subject=subject, text=text, html=body)
                try:
                    mailer.send(config, [mailer.build(message, config)])
                    sent += 1
                except mailer.SendError as exc:
                    log.warning("Digest for %s in %s not sent: %s", row["user_id"], account_id, exc)
                    continue
            with transaction(conn):
                conn.execute("UPDATE digests SET last_sent = ? WHERE user_id = ?", (today, row["user_id"]))
    finally:
        conn.close()
    return sent


def run(settings: Settings) -> None:
    main = connect(settings.database_path)
    try:
        for row in main.execute("SELECT id, name FROM accounts WHERE status = 'active'").fetchall():
            run_account(settings, main, row["id"], row["name"])
    finally:
        main.close()


JOBS.append(Job("digest", 300, run))
