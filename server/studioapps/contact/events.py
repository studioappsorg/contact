"""Outgoing webhooks: other apps hear about changes as they happen. Behind StudioHub, the hub
hears about them too (hubevents.py).

`emit()` is called inside the transaction that makes the change, and only queues a delivery;
a worker job sends them (every 15 seconds), retrying with growing gaps for a day. Each request
is signed: X-Studio-Signature: t=<unix time>,v1=<HMAC-SHA256 of "<t>.<body>" with the secret>.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import logging
import sqlite3
import time
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx

from . import hubevents, netguard, tenancy
from .config import Settings
from .db import connect, now, transaction
from .ids import new_id
from .worker import JOBS, Job

log = logging.getLogger("contact.webhooks")

EVENTS = (
    "contact.created",
    "contact.updated",
    "contact.deleted",
    "contact.merged",
    "consent.changed",
    "suppression.changed",
    "deal.created",
    "deal.won",
    "deal.lost",
    "deal.reopened",
    "task.completed",
    "sequence.enrolled",
    "sequence.stopped",
)
BACKOFF = [60, 300, 900, 3600, 6 * 3600, 12 * 3600]  # seconds after each failed attempt
TIMEOUT = 10.0

# Tests replace this to talk to apps in-process.
transport: httpx.BaseTransport | None = None


def emit(conn: sqlite3.Connection, event: str, data: dict[str, Any]) -> None:
    hubevents.queue(conn, event, data)
    has_table = conn.execute("SELECT 1 FROM sqlite_master WHERE name = 'webhooks'").fetchone()
    if not has_table:
        return
    for hook in conn.execute("SELECT id, events FROM webhooks WHERE active = 1").fetchall():
        wanted = json.loads(hook["events"])
        if "*" not in wanted and event not in wanted:
            continue
        moment = now()
        # `type` and `occurred_at` are StudioHub's names for the same things (contract 2).
        payload = json.dumps(
            {"id": new_id("event"), "event": event, "type": event, "created_at": moment, "occurred_at": moment,
             "data": data},
            default=str,
        )  # fmt: skip
        conn.execute(
            "INSERT INTO webhook_deliveries (id, webhook_id, event, payload, next_attempt_at, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (new_id("delivery"), hook["id"], event, payload, now(), now()),
        )


def sign(secret: str, body: bytes, timestamp: int | None = None) -> str:
    t = timestamp or int(time.time())
    digest = hmac.new(secret.encode(), f"{t}.".encode() + body, hashlib.sha256).hexdigest()
    return f"t={t},v1={digest}"


def deliver_due(conn: sqlite3.Connection, client: httpx.Client) -> int:
    rows = conn.execute(
        "SELECT d.*, w.url, w.secret FROM webhook_deliveries d JOIN webhooks w ON w.id = d.webhook_id"
        " WHERE d.status = 'pending' AND d.next_attempt_at <= ? AND w.active = 1 ORDER BY d.created_at LIMIT 100",
        (now(),),
    ).fetchall()
    sent = 0
    for row in rows:
        body = row["payload"].encode()
        error = ""
        try:
            netguard.check_resolved(row["url"])
            response = client.post(
                row["url"],
                content=body,
                headers={
                    "Content-Type": "application/json",
                    "User-Agent": "Contact-Webhooks/1",
                    "X-Studio-Event": row["event"],
                    "X-Studio-Signature": sign(row["secret"], body),
                },
            )
            if response.status_code >= 300:
                error = f"HTTP {response.status_code}"
        except httpx.HTTPError as exc:
            error = str(exc) or exc.__class__.__name__
        except netguard.BlockedAddress:
            error = "It points at a private address, which webhooks can't use."
        attempts = row["attempts"] + 1
        with transaction(conn):
            if not error:
                conn.execute(
                    "UPDATE webhook_deliveries SET status = 'sent', attempts = ?, delivered_at = ?,"
                    " last_error = '' WHERE id = ?",
                    (attempts, now(), row["id"]),
                )
                sent += 1
            elif attempts > len(BACKOFF):
                conn.execute(
                    "UPDATE webhook_deliveries SET status = 'failed', attempts = ?, last_error = ? WHERE id = ?",
                    (attempts, error[:300], row["id"]),
                )
            else:
                later = datetime.now(UTC) + timedelta(seconds=BACKOFF[attempts - 1])
                conn.execute(
                    "UPDATE webhook_deliveries SET attempts = ?, last_error = ?, next_attempt_at = ? WHERE id = ?",
                    (attempts, error[:300], later.isoformat(timespec="milliseconds").replace("+00:00", "Z"), row["id"]),
                )
    return sent


def run(settings: Settings) -> None:
    main = connect(settings.database_path)
    try:
        places = tenancy.active_places(main, settings)
    finally:
        main.close()
    with httpx.Client(timeout=TIMEOUT, transport=transport, follow_redirects=False) as client:
        for where in places:
            if not where.database_path.exists():
                continue
            conn = connect(where.database_path)
            try:
                deliver_due(conn, client)
            finally:
                conn.close()


JOBS.append(Job("webhooks", 15, run))
