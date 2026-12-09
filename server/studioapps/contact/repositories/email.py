"""One-to-one email: sending from your own address, logging it on the timeline, merge fields
and snippets. Sequences (0.8) send through here too."""

from __future__ import annotations

import html
import json
import re
import sqlite3
from dataclasses import dataclass
from email.message import EmailMessage
from email.utils import make_msgid
from typing import Annotated, Any, Literal

from pydantic import EmailStr, Field

from .. import audit, hubmail, mailer
from ..auth import Principal
from ..db import now, transaction
from ..errors import ProblemError, not_found
from ..ids import new_id
from ..schemas import Long, Short, Strict, normalise_email
from . import activities, model, people

PRESETS: dict[str, dict[str, Any]] = {
    "gmail": {"host": "smtp.gmail.com", "port": 587, "security": "starttls", "imap_host": "imap.gmail.com"},
    "outlook": {
        "host": "smtp.office365.com",
        "port": 587,
        "security": "starttls",
        "imap_host": "outlook.office365.com",
    },
    "postmark": {"host": "smtp.postmarkapp.com", "port": 587, "security": "starttls"},
    "mailgun": {"host": "smtp.mailgun.org", "port": 587, "security": "starttls"},
    "smtp2go": {"host": "mail.smtp2go.com", "port": 2525, "security": "starttls"},
    "authsmtp": {"host": "mail.authsmtp.com", "port": 2525, "security": "starttls"},
}


class MailAccountIn(Strict):
    use_shared: bool = False
    """Send through the account's email settings (Settings → Email sending), from your own address."""
    host: Annotated[str, Field(max_length=200)] = ""
    port: Annotated[int, Field(ge=1, le=65535)] = 587
    username: Annotated[str, Field(max_length=200)] = ""
    password: Annotated[str, Field(max_length=500)] | None = None
    """Leave out to keep the saved one."""
    security: Literal["starttls", "tls", "none"] = "starttls"
    from_name: Annotated[str, Field(max_length=200)] = ""
    from_email: Annotated[str, Field(max_length=200)] = ""
    signature: Long = ""
    bcc_self: bool = False
    imap_host: Annotated[str, Field(max_length=200)] = ""
    imap_port: Annotated[int, Field(ge=1, le=65535)] = 993
    imap_username: Annotated[str, Field(max_length=200)] = ""
    imap_password: Annotated[str, Field(max_length=500)] | None = None
    imap_folder: Annotated[str, Field(max_length=200)] = "INBOX"


SECRET = ("password", "imap_password")


def _account_row(conn: sqlite3.Connection, user_id: str) -> sqlite3.Row | None:
    row: sqlite3.Row | None = conn.execute("SELECT * FROM mail_accounts WHERE user_id = ?", (user_id,)).fetchone()
    return row


def public_account(conn: sqlite3.Connection, user_id: str) -> dict[str, Any]:
    row = _account_row(conn, user_id)
    config = config_for(conn, user_id)
    through_hub = isinstance(config, hubmail.HubMail)
    if row is None:
        return {
            "configured": config is not None,
            "through_hub": through_hub,
            "from_name": config.from_name if config else "",
            "from_email": config.from_email if config else "",
            "use_shared": False,
            "port": 587,
            "security": "starttls",
            "imap_port": 993,
            "imap_folder": "INBOX",
            "password_set": False,
            "imap_password_set": False,
            "presets": PRESETS,
        }
    data = {k: row[k] for k in row.keys() if k not in (*SECRET, "id", "user_id")}  # noqa: SIM118
    data["use_shared"] = bool(row["use_shared"])
    data["bcc_self"] = bool(row["bcc_self"])
    data["password_set"] = bool(row["password"])
    data["imap_password_set"] = bool(row["imap_password"])
    data["configured"] = config is not None
    data["through_hub"] = through_hub
    data["reads_replies"] = bool(row["imap_host"] and row["imap_username"] and row["imap_password"])
    data["presets"] = PRESETS
    return data


def save_account(conn: sqlite3.Connection, user_id: str, body: MailAccountIn) -> None:
    current = _account_row(conn, user_id)
    data = body.model_dump()
    for key in SECRET:
        if data[key] is None:
            data[key] = current[key] if current else ""
    data["use_shared"] = int(data["use_shared"])
    data["bcc_self"] = int(data["bcc_self"])
    moment = now()
    if current is None:
        columns = ["id", "user_id", *data, "created_at", "updated_at"]
        conn.execute(
            f"INSERT INTO mail_accounts ({', '.join(columns)}) VALUES ({', '.join('?' * len(columns))})",
            (new_id("mail_account"), user_id, *data.values(), moment, moment),
        )
    else:
        if current["imap_host"] != data["imap_host"] or current["imap_username"] != data["imap_username"]:
            conn.execute(
                "UPDATE mail_accounts SET imap_last_uid = 0, imap_uidvalidity = 0 WHERE user_id = ?", (user_id,)
            )
        sets = ", ".join(f"{k} = ?" for k in data)
        conn.execute(
            f"UPDATE mail_accounts SET {sets}, updated_at = ? WHERE user_id = ?", (*data.values(), moment, user_id)
        )


def config_for(conn: sqlite3.Connection, user_id: str) -> mailer.Smtp | None:
    """How this login sends: their own mail server, or behind StudioHub through it. None when
    they can't send yet."""
    row = _account_row(conn, user_id)
    own = _own_config(conn, row) if row else None
    return own or hubmail.config_for(conn, user_id, *((row["from_name"], row["from_email"]) if row else ()))


def _own_config(conn: sqlite3.Connection, row: sqlite3.Row) -> mailer.Smtp | None:
    if not row["from_email"]:
        return None
    if row["use_shared"]:
        shared = mailer.smtp_settings(conn)
        if not shared.host:
            return None
        return shared.model_copy(
            update={"from_name": row["from_name"] or shared.from_name, "from_email": row["from_email"]}
        )
    if not row["host"]:
        return None
    return mailer.Smtp(
        host=row["host"],
        port=row["port"],
        username=row["username"],
        password=row["password"],
        security=row["security"],
        from_name=row["from_name"],
        from_email=row["from_email"],
    )


# ---------------------------------------------------------------------------
# Merge fields

_FIELD = re.compile(r"\{\{\s*([a-z_][a-z0-9_.]*)\s*\}\}")


def merge_values(
    conn: sqlite3.Connection, person_id: str | None, sender_name: str, sender_email: str
) -> dict[str, str]:
    values = {
        "my_name": sender_name,
        "my_email": sender_email,
        "first_name": "",
        "last_name": "",
        "name": "",
        "organisation": "",
        "job_title": "",
        "email": "",
    }
    if person_id:
        p = people.view(conn, person_id)
        values.update(
            first_name=p["first_name"] or p["display_name"] or p["name"].split(" ")[0],
            last_name=p["last_name"],
            name=p["name"],
            organisation=p["organisations"][0]["name"] if p["organisations"] else "",
            job_title=p["job_title"],
            email=p["primary_email"] or "",
        )
        for key, value in p["fields"].items():
            values[f"field.{key}"] = "" if value is None else str(value)
    return values


def render(text: str, values: dict[str, str]) -> str:
    return _FIELD.sub(lambda m: values.get(m.group(1), ""), text)


def text_to_html(text: str) -> str:
    escaped = html.escape(text)
    linked = re.sub(r"(https?://[^\s<]+)", r'<a href="\1">\1</a>', escaped)
    paragraphs = "".join(f"<p style='margin:0 0 1em'>{p.replace(chr(10), '<br>')}</p>" for p in linked.split("\n\n"))
    return f"<div style='font:15px/1.5 -apple-system,Segoe UI,Arial,sans-serif;color:#222'>{paragraphs}</div>"


# ---------------------------------------------------------------------------
# Sending


class SendIn(Strict):
    person_id: str
    to: EmailStr | None = None
    """Defaults to their primary email."""
    cc: list[EmailStr] = Field(default_factory=list, max_length=10)
    subject: Short = Field(min_length=1)
    body: Long = Field(min_length=1)
    deal_id: str | None = None
    in_reply_to: Annotated[str, Field(max_length=300)] = ""
    """The Message-ID being replied to, to keep the thread together."""
    add_signature: bool = True


class EmailBlocked(ProblemError):
    pass


def check_allowed(conn: sqlite3.Connection, person_id: str) -> None:
    consent = model.consent_of(conn, person_id)
    if consent["do_not_contact"]:
        raise EmailBlocked(409, "do-not-contact", "This person asked not to be contacted", "Check their permissions.")
    if consent["do_not_email"]:
        raise EmailBlocked(409, "do-not-email", "This person asked not to be emailed", "Check their permissions.")


@dataclass(frozen=True, slots=True)
class Outgoing:
    """An email ready to go."""

    who: Principal | None
    user_id: str
    body: SendIn
    config: mailer.Smtp
    message: EmailMessage
    to: str
    subject: str
    text: str
    message_id: str
    thread_id: str
    enrolment_step_id: str | None


def prepare(
    conn: sqlite3.Connection,
    who: Principal | None,
    user_id: str,
    body: SendIn,
    *,
    sender_name: str = "",
    enrolment_step_id: str | None = None,
) -> Outgoing:
    """Everything the email needs. Raises ProblemError when it can't be sent."""
    p = people.view(conn, body.person_id)
    check_allowed(conn, body.person_id)
    config = config_for(conn, user_id)
    if config is None:
        raise ProblemError(409, "no-mail-account", "Set up your email first", "Look under Your email.")
    to = normalise_email(str(body.to)) if body.to else p["primary_email"]
    if not to:
        raise ProblemError(422, "no-address", "This person has no email address", None)
    row = _account_row(conn, user_id)
    signature = row["signature"] if row and body.add_signature else ""
    values = merge_values(conn, body.person_id, config.from_name or sender_name, config.from_email)
    subject = render(body.subject, values)
    text = render(body.body, values) + (f"\n\n{signature}" if signature.strip() else "")
    thread_id = ""
    if body.in_reply_to:
        parent = conn.execute(
            "SELECT thread_id, message_id FROM email_messages WHERE message_id = ? LIMIT 1", (body.in_reply_to,)
        ).fetchone()
        thread_id = (parent["thread_id"] or parent["message_id"]) if parent else body.in_reply_to
    message_id = make_msgid(domain=config.from_email.rpartition("@")[2] or None)
    message = mailer.Message(
        to=to,
        from_name=config.from_name or sender_name,
        subject=subject,
        text=text,
        html=text_to_html(text),
        cc=tuple(str(c) for c in body.cc),
        in_reply_to=body.in_reply_to,
        message_id=message_id,
    )
    email = mailer.build(message, config)
    if row and row["bcc_self"]:
        email["Bcc"] = config.from_email
    return Outgoing(
        who, user_id, body, config, email, to, subject, text, message_id, thread_id, enrolment_step_id
    )  # fmt: skip


def deliver(conn: sqlite3.Connection, out: Outgoing) -> str:
    """Hand it to the mail server. Returns what went wrong, or "".

    Never inside a transaction: a mail server can take many seconds to answer, and nobody else
    in the account could save anything until it did."""
    if conn.in_transaction:
        raise RuntimeError("An email can't be sent inside a transaction")
    try:
        mailer.send(out.config, [out.message])
    except mailer.SendError as exc:
        return str(exc) or "The mail server didn't accept it."
    return ""


def record(conn: sqlite3.Connection, out: Outgoing, error: str) -> str:
    """Keep a record of it, sent or not. Call inside a transaction. Returns its id."""
    status = "failed" if error else "sent"
    moment = now()
    msg_id = new_id("message")
    activity_id = None
    if status == "sent":
        activity_id = activities.add(
            conn,
            out.who,
            "email",
            subject=out.subject,
            body=out.text,
            direction="out",
            person_id=out.body.person_id,
            deal_id=out.body.deal_id,
            payload={
                "message_id": out.message_id,
                "to": out.to,
                "email_id": msg_id,
                **({"sequence_step": out.enrolment_step_id} if out.enrolment_step_id else {}),
            },
        )
    conn.execute(
        "INSERT INTO email_messages (id, direction, user_id, person_id, deal_id, from_address, to_addresses,"
        " cc_addresses, subject, body_text, message_id, in_reply_to, thread_id, status, error, activity_id,"
        " enrolment_step_id, at, created_at) VALUES (?, 'out', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            msg_id,
            out.user_id,
            out.body.person_id,
            out.body.deal_id,
            out.config.from_email,
            json.dumps([out.to]),
            json.dumps([str(c) for c in out.body.cc]),
            out.subject,
            out.text,
            out.message_id,
            out.body.in_reply_to,
            out.thread_id or out.message_id,
            status,
            error,
            activity_id,
            out.enrolment_step_id,
            moment,
            moment,
        ),
    )
    audit.record(conn, out.who, "email", msg_id, status, {"to": [None, out.to]})
    return msg_id


def send_failed(msg_id: str, error: str) -> ProblemError:
    return ProblemError(502, "send-failed", "The email wasn't sent", error, email_id=msg_id)


def send(
    conn: sqlite3.Connection, who: Principal | None, user_id: str, body: SendIn, *, sender_name: str = ""
) -> dict[str, Any]:
    """Send one email to one person and log it. Raises ProblemError when it can't be sent;
    a failure from the mail server is logged (status failed) and raised."""
    out = prepare(conn, who, user_id, body, sender_name=sender_name)
    error = deliver(conn, out)
    with transaction(conn):
        msg_id = record(conn, out, error)
    if error:
        raise send_failed(msg_id, error)
    return view(conn, msg_id)


def view(conn: sqlite3.Connection, msg_id: str) -> dict[str, Any]:
    r = conn.execute("SELECT * FROM email_messages WHERE id = ?", (msg_id,)).fetchone()
    if r is None:
        raise not_found("Email", msg_id)
    return {
        "id": r["id"],
        "direction": r["direction"],
        "user_id": r["user_id"],
        "person_id": r["person_id"],
        "deal_id": r["deal_id"],
        "from": r["from_address"],
        "to": json.loads(r["to_addresses"]),
        "cc": json.loads(r["cc_addresses"]),
        "subject": r["subject"],
        "body": r["body_text"],
        "message_id": r["message_id"],
        "in_reply_to": r["in_reply_to"],
        "thread_id": r["thread_id"],
        "status": r["status"],
        "error": r["error"],
        "at": r["at"],
    }


def for_person(conn: sqlite3.Connection, person_id: str, limit: int = 100) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT id FROM email_messages WHERE person_id = ? ORDER BY at DESC LIMIT ?", (person_id, limit)
    ).fetchall()
    return [view(conn, r["id"]) for r in rows]


# ---------------------------------------------------------------------------
# Snippets


class SnippetIn(Strict):
    name: Annotated[str, Field(min_length=1, max_length=100)]
    subject: Short = ""
    body: Long = Field(min_length=1)
    shared: bool = True


def snippets(conn: sqlite3.Connection, user_id: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM snippets WHERE shared = 1 OR owner_user_id = ? ORDER BY name", (user_id,)
    ).fetchall()
    return [
        {
            "id": r["id"],
            "name": r["name"],
            "subject": r["subject"],
            "body": r["body"],
            "shared": bool(r["shared"]),
            "owner_user_id": r["owner_user_id"],
        }
        for r in rows
    ]


def save_snippet(conn: sqlite3.Connection, user_id: str, body: SnippetIn, snippet_id: str | None = None) -> str:
    moment = now()
    if snippet_id:
        done = conn.execute(
            "UPDATE snippets SET name = ?, subject = ?, body = ?, shared = ?, updated_at = ? WHERE id = ?",
            (body.name, body.subject, body.body, int(body.shared), moment, snippet_id),
        ).rowcount
        if not done:
            raise not_found("Snippet", snippet_id)
        return snippet_id
    sid = new_id("snippet")
    conn.execute(
        "INSERT INTO snippets (id, name, subject, body, shared, owner_user_id, created_at, updated_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (sid, body.name, body.subject, body.body, int(body.shared), user_id, moment, moment),
    )
    return sid
