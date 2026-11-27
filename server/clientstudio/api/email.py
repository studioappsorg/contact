"""/api/v1: your email account, sending one-to-one email, and snippets."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Response

from .. import mailer
from ..db import transaction
from ..deps import Db, ReadKey, WriteKey
from ..errors import ProblemError, not_found
from ..repositories import email, people
from ..schemas import Long, Short, Strict

router = APIRouter(tags=["Email"])


def _person_only(who: Any) -> str:
    if who.kind != "user":
        raise ProblemError(422, "people-only", "Email is sent by people who log in", "Use a session, not an API key.")
    return str(who.id)


@router.get("/mail-account", summary="Your email settings (no passwords)")
def get_account(conn: Db, who: ReadKey) -> dict[str, Any]:
    return email.public_account(conn, _person_only(who))


@router.put("/mail-account", summary="Change your email settings")
def put_account(body: email.MailAccountIn, conn: Db, who: WriteKey) -> dict[str, Any]:
    user_id = _person_only(who)
    with transaction(conn):
        email.save_account(conn, user_id, body)
    return email.public_account(conn, user_id)


@router.post("/mail-account/test", summary="Send yourself a test email")
def test_account(conn: Db, who: WriteKey) -> dict[str, Any]:
    user_id = _person_only(who)
    config = email.config_for(conn, user_id)
    if config is None:
        return {"ok": False, "message": "Fill in your email settings first."}
    message = mailer.Message(
        to=config.from_email,
        subject="ClientStudio: your email works",
        text="This test came from ClientStudio. Emails to clients will come from this address.",
    )
    try:
        mailer.send(config, [mailer.build(message, config)])
    except mailer.SendError as exc:
        return {"ok": False, "message": str(exc)}
    return {"ok": True, "message": f"Sent to {config.from_email}."}


class PreviewIn(Strict):
    person_id: str | None = None
    subject: Short = ""
    body: Long = ""


@router.post("/emails/preview", summary="Fill in merge fields, to see what they'll get")
def preview(body: PreviewIn, conn: Db, who: ReadKey) -> dict[str, Any]:
    user_id = _person_only(who)
    config = email.config_for(conn, user_id)
    values = email.merge_values(
        conn, body.person_id, config.from_name if config else who.name, config.from_email if config else ""
    )
    return {
        "subject": email.render(body.subject, values),
        "body": email.render(body.body, values),
        "fields": sorted(values),
    }


@router.post("/emails/send", status_code=201, summary="Send an email to one person, from your address")
def send(body: email.SendIn, conn: Db, who: WriteKey) -> dict[str, Any]:
    user_id = _person_only(who)
    conn.execute("BEGIN IMMEDIATE")
    try:
        result = email.send(conn, who, user_id, body, sender_name=who.name)
    except ProblemError as exc:
        # Keep the record of a failed send; drop anything else.
        conn.execute("COMMIT" if exc.slug == "send-failed" else "ROLLBACK")
        raise
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")
    return result


@router.get("/emails/{email_id}", summary="One email")
def get_email(email_id: str, conn: Db, _: ReadKey) -> dict[str, Any]:
    return email.view(conn, email_id)


@router.get("/people/{person_id}/emails", summary="Emails to and from a person")
def person_emails(person_id: str, conn: Db, _: ReadKey) -> dict[str, Any]:
    people.exists(conn, person_id)
    return {"data": email.for_person(conn, person_id)}


@router.get("/snippets", summary="Snippets: reusable emails")
def list_snippets(conn: Db, who: ReadKey) -> dict[str, Any]:
    return {"data": email.snippets(conn, who.id)}


@router.post("/snippets", status_code=201, summary="Save a snippet")
def create_snippet(body: email.SnippetIn, conn: Db, who: WriteKey) -> dict[str, Any]:
    with transaction(conn):
        sid = email.save_snippet(conn, who.id, body)
    return next(s for s in email.snippets(conn, who.id) if s["id"] == sid)


@router.put("/snippets/{snippet_id}", summary="Change a snippet")
def update_snippet(snippet_id: str, body: email.SnippetIn, conn: Db, who: WriteKey) -> dict[str, Any]:
    with transaction(conn):
        email.save_snippet(conn, who.id, body, snippet_id)
    return next(s for s in email.snippets(conn, who.id) if s["id"] == snippet_id)


@router.delete("/snippets/{snippet_id}", status_code=204, summary="Delete a snippet")
def delete_snippet(snippet_id: str, conn: Db, _: WriteKey) -> Response:
    with transaction(conn):
        if not conn.execute("DELETE FROM snippets WHERE id = ?", (snippet_id,)).rowcount:
            raise not_found("Snippet", snippet_id)
    return Response(status_code=204)
