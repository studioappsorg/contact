"""Reading replies: each login's mailbox is checked every few minutes over IMAP.

Only messages from people already in ClientStudio are kept: they go on the person's timeline
as received email and, when the sequence's rule says so, stop their sequences. Bounces
(delivery failure reports) stop sequences too. The mailbox itself is never changed: nothing
is moved, deleted or marked read.
"""

from __future__ import annotations

import contextlib
import email as email_lib
import imaplib
import json
import logging
import re
import sqlite3
from datetime import UTC, datetime, timedelta
from email.message import Message
from email.policy import default as default_policy
from email.utils import getaddresses, parsedate_to_datetime

from . import tenancy
from .config import Settings
from .db import connect, now, transaction
from .ids import new_id
from .repositories import activities, people, sequences
from .worker import JOBS, Job

log = logging.getLogger("clientstudio.imap")
TIMEOUT = 30
BATCH = 200
_BOUNCE_FROM = re.compile(r"^(mailer-daemon|postmaster|mail-daemon)@", re.I)


def _connect(row: sqlite3.Row) -> imaplib.IMAP4:
    if row["imap_port"] == 143:
        client: imaplib.IMAP4 = imaplib.IMAP4(row["imap_host"], row["imap_port"], timeout=TIMEOUT)
        client.starttls()
    else:
        client = imaplib.IMAP4_SSL(row["imap_host"], row["imap_port"], timeout=TIMEOUT)
    client.login(row["imap_username"], row["imap_password"])
    return client


def _text(message: Message) -> str:
    try:
        part = message.get_body(preferencelist=("plain", "html"))  # type: ignore[attr-defined]
    except (AttributeError, KeyError):
        part = None
    if part is None:
        return ""
    content = part.get_content()
    if part.get_content_type() == "text/html":
        content = re.sub(r"<[^>]+>", " ", content)
        content = re.sub(r"[ \t]+", " ", content)
    return str(content).strip()[:20000]


def _quoted_cut(text: str) -> str:
    """The new part of a reply, without the quoted message below it."""
    lines = text.splitlines()
    for i, line in enumerate(lines):
        stripped = line.strip()
        if (
            re.match(r"^On .+wrote:$", stripped)
            or stripped.startswith("-----Original Message")
            or (
                stripped.startswith(">")
                and i > 0
                and all(x.strip().startswith(">") or not x.strip() for x in lines[i:])
            )
        ):
            return "\n".join(lines[:i]).strip()
    return text.strip()


def _bounced_addresses(message: Message) -> list[str]:
    found: list[str] = []
    for part in message.walk():
        if part.get_content_type() == "message/delivery-status":
            payload = part.get_payload()
            blocks = payload if isinstance(payload, list) else [payload]
            for block in blocks:
                text = block.as_string() if isinstance(block, Message) else str(block)
                found += re.findall(r"(?im)^final-recipient:\s*rfc822;\s*(\S+@\S+)", text)
    if not found:
        body = _text(message)
        found = re.findall(r"<?([\w.+-]+@[\w-]+\.[\w.-]+)>?", body)[:3]
    return [a.strip("<>").lower() for a in found]


def handle(conn: sqlite3.Connection, user_id: str, raw: bytes) -> str:
    """Store one message if it's from someone we know. Returns what happened, for the log."""
    message = email_lib.message_from_bytes(raw, policy=default_policy)
    sender = (getaddresses([str(message.get("From", ""))]) or [("", "")])[0][1].lower()
    message_id = str(message.get("Message-ID", "")).strip()
    if message_id and conn.execute("SELECT 1 FROM email_messages WHERE message_id = ?", (message_id,)).fetchone():
        return "seen"
    is_bounce = bool(_BOUNCE_FROM.match(sender)) or message.get_content_type() == "multipart/report"
    if is_bounce:
        stopped = 0
        for address in _bounced_addresses(message):
            person_id = people.find_by_email(conn, address)
            if person_id:
                stopped += sequences.stop_for_person(conn, person_id, "bounce")
                activities.system(conn, None, f"Email to {address} bounced", person_id=person_id)
        return f"bounce ({stopped} stopped)"
    person_id = people.find_by_email(conn, sender) if sender else None
    if person_id is None:
        return "unknown sender"
    try:
        sent_at = parsedate_to_datetime(str(message.get("Date"))).astimezone(UTC)
    except (TypeError, ValueError):
        sent_at = datetime.now(UTC)
    at = sent_at.isoformat(timespec="milliseconds").replace("+00:00", "Z")
    in_reply_to = str(message.get("In-Reply-To", "")).strip()
    references = str(message.get("References", "")).split()
    thread = ""
    for ref in [in_reply_to, *references]:
        row = conn.execute("SELECT thread_id FROM email_messages WHERE message_id = ? LIMIT 1", (ref,)).fetchone()
        if row:
            thread = row["thread_id"]
            break
    subject = str(message.get("Subject", ""))
    body = _quoted_cut(_text(message))
    activity_id = activities.add(
        conn,
        None,
        "email",
        subject=subject,
        body=body,
        direction="in",
        person_id=person_id,
        occurred_at=at,
        payload={"message_id": message_id, "from": sender},
        user_name=sender,
    )
    to = [a for _, a in getaddresses([str(message.get("To", ""))])]
    conn.execute(
        "INSERT INTO email_messages (id, direction, user_id, person_id, from_address, to_addresses, subject,"
        " body_text, message_id, in_reply_to, thread_id, status, activity_id, at, created_at)"
        " VALUES (?, 'in', ?, ?, ?, ?, ?, ?, ?, ?, ?, 'received', ?, ?, ?)",
        (
            new_id("message"),
            user_id,
            person_id,
            sender,
            json.dumps(to),
            subject,
            body,
            message_id,
            in_reply_to,
            thread or message_id,
            activity_id,
            at,
            now(),
        ),
    )
    stopped = sequences.stop_for_person(conn, person_id, "reply")
    return f"reply from {sender}" + (f" ({stopped} stopped)" if stopped else "")


def sync_mailbox(conn: sqlite3.Connection, row: sqlite3.Row) -> int:
    """New messages since the last check. Returns how many were looked at."""
    client = _connect(row)
    seen = 0
    try:
        status, _ = client.select(row["imap_folder"] or "INBOX", readonly=True)
        if status != "OK":
            raise imaplib.IMAP4.error(f"Can't open folder {row['imap_folder']!r}")
        _, validity_data = client.response("UIDVALIDITY")
        validity = int(validity_data[0]) if validity_data and validity_data[0] else 0
        last_uid = row["imap_last_uid"] if validity == row["imap_uidvalidity"] else 0
        if last_uid:
            _, found = client.uid("SEARCH", f"UID {last_uid + 1}:*")
        else:  # first look: the last week only
            since = (datetime.now(UTC) - timedelta(days=7)).strftime("%d-%b-%Y")
            _, found = client.uid("SEARCH", f"SINCE {since}")
        uids = [int(u) for u in (found[0] or b"").split() if int(u) > last_uid][:BATCH]
        newest = last_uid
        for uid in uids:
            _, parts = client.uid("fetch", str(uid), "(BODY.PEEK[])")
            raw = next((p[1] for p in parts if isinstance(p, tuple)), None)
            if raw:
                with transaction(conn):
                    outcome = handle(conn, row["user_id"], raw)
                log.debug("Message %s: %s", uid, outcome)
            newest = max(newest, uid)
            seen += 1
        with transaction(conn):
            conn.execute(
                "UPDATE mail_accounts SET imap_last_uid = ?, imap_uidvalidity = ?, imap_checked_at = ?, imap_error = ''"
                " WHERE id = ?",
                (newest, validity, now(), row["id"]),
            )
    finally:
        with contextlib.suppress(imaplib.IMAP4.error, OSError):
            client.logout()
    return seen


def run_account(settings: Settings, account_id: str) -> None:
    where = tenancy.place(settings, account_id)
    if not where.database_path.exists():
        return
    conn = connect(where.database_path)
    try:
        rows = conn.execute(
            "SELECT * FROM mail_accounts WHERE imap_host != '' AND imap_username != '' AND imap_password != ''"
        ).fetchall()
        for row in rows:
            try:
                sync_mailbox(conn, row)
            except (imaplib.IMAP4.error, OSError, ValueError) as exc:
                with transaction(conn):
                    conn.execute(
                        "UPDATE mail_accounts SET imap_error = ?, imap_checked_at = ? WHERE id = ?",
                        (str(exc)[:300] or exc.__class__.__name__, now(), row["id"]),
                    )
    finally:
        conn.close()


def run(settings: Settings) -> None:
    main = connect(settings.database_path)
    try:
        ids = [r["id"] for r in main.execute("SELECT id FROM accounts WHERE status = 'active'")]
    finally:
        main.close()
    for account_id in ids:
        run_account(settings, account_id)


JOBS.append(Job("imap", 180, run))
