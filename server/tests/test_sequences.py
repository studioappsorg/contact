from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

from studioapps.contact import clock, imapsync
from studioapps.contact.auth import Principal
from studioapps.contact.config import Settings
from studioapps.contact.db import connect, transaction
from studioapps.contact.errors import ProblemError
from studioapps.contact.repositories import sequences

from .conftest import login

PERTH = ZoneInfo("Australia/Perth")
ACCOUNT = {
    "host": "smtp.example.com",
    "username": "me",
    "password": "secret",
    "from_name": "Gavin",
    "from_email": "gavin@acme.example",
}


def account_conn(settings: Settings) -> Any:
    from studioapps.contact import tenancy

    return connect(tenancy.places(settings)[0].database_path)


def setup(client: TestClient) -> dict[str, str]:
    csrf = {"X-CSRF-Token": login(client)}
    client.put("/api/v1/mail-account", json=ACCOUNT, headers=csrf)
    return csrf


def make_sequence(
    client: TestClient, csrf: dict[str, str], steps: list[dict[str, Any]], **extra: Any
) -> dict[str, Any]:
    seq = client.post("/api/v1/sequences", json={"name": "New client follow-up", **extra}, headers=csrf).json()
    for step in steps:
        r = client.post(f"/api/v1/sequences/{seq['id']}/steps", json=step, headers=csrf)
        assert r.status_code == 201, r.text
    result: dict[str, Any] = client.get(f"/api/v1/sequences/{seq['id']}").json()
    return result


def person(client: TestClient, csrf: dict[str, str], name: str = "Jane", email: str = "jane@example.com") -> str:
    r = client.post("/api/v1/people", json={"first_name": name, "emails": [{"email": email}]}, headers=csrf)
    pid: str = r.json()["id"]
    return pid


# skip_weekends off: otherwise on a weekend the first email waits for Monday and the tests fail.
THANKS = {
    "type": "email",
    "delay_days": 0,
    "subject": "Thanks {{first_name}}",
    "body": "Great to meet you.",
    "skip_weekends": False,
}
CHECKIN = {
    "type": "email",
    "delay_days": 3,
    "subject": "Checking in",
    "body": "Any questions, {{first_name}}?",
    "skip_weekends": False,
}


def run(settings: Settings, moment: datetime) -> dict[str, int]:
    conn = account_conn(settings)
    try:
        return sequences.run_due(conn, None, moment)
    finally:
        conn.close()


def test_plan_skips_weekends() -> None:
    steps = [
        {"delay_days": 0, "delay_basis": "previous", "send_time": "09:00", "skip_weekends": True},
        {"delay_days": 3, "delay_basis": "previous", "send_time": "09:00", "skip_weekends": True},
        {"delay_days": 1, "delay_basis": "previous", "send_time": "14:30", "skip_weekends": False},
        {"delay_days": 10, "delay_basis": "enrolment", "send_time": "08:00", "skip_weekends": True},
    ]
    start = datetime(2026, 11, 26, 10, 0, tzinfo=PERTH)  # a Thursday
    planned = [m.astimezone(PERTH) for m in sequences.plan(steps, start, PERTH)]
    assert planned[0] == start
    assert planned[1] == datetime(2026, 11, 30, 9, 0, tzinfo=PERTH)  # Sunday → Monday
    assert planned[2] == datetime(2026, 12, 1, 14, 30, tzinfo=PERTH)
    assert planned[3] == datetime(2026, 12, 7, 8, 0, tzinfo=PERTH)  # Saturday the 6th → Monday


def test_review_queue_then_send(client: TestClient, settings: Settings, fake_smtp: Any) -> None:
    csrf = setup(client)
    seq = make_sequence(client, csrf, [THANKS, CHECKIN])
    assert [s["send_mode"] for s in seq["steps"]] == ["review", "review"]  # review first by default
    jane = person(client, csrf)
    r = client.post("/api/v1/enrolments", json={"sequence_id": seq["id"], "person_ids": [jane]}, headers=csrf).json()
    assert len(r["enrolled"]) == 1
    queue = client.get("/api/v1/sequences/queue").json()["data"]
    assert len(queue) == 1 and queue[0]["subject"] == "Thanks Jane" and queue[0]["step_number"] == 1
    assert client.get("/api/v1/tasks/summary").json()["drafts"] == 1
    sent = client.post(
        f"/api/v1/enrolment-steps/{queue[0]['id']}/send",
        json={"subject": "Thanks Jane!", "body": "Lovely to meet you."},
        headers=csrf,
    )
    assert sent.status_code == 200, sent.text
    assert fake_smtp.sent[0]["Subject"] == "Thanks Jane!"
    assert client.get("/api/v1/sequences/queue").json()["data"] == []
    # Three days later the check-in becomes a draft
    assert run(settings, datetime.now(UTC) + timedelta(days=2))["drafts"] == 0
    assert run(settings, datetime.now(UTC) + timedelta(days=6))["drafts"] == 1
    queue = client.get("/api/v1/sequences/queue").json()["data"]
    assert queue[0]["body"] == "Any questions, Jane?"
    client.post(f"/api/v1/enrolment-steps/{queue[0]['id']}/skip", headers=csrf)
    enrolment = client.get(f"/api/v1/enrolments?person_id={jane}").json()["data"][0]
    assert enrolment["status"] == "completed" and [s["status"] for s in enrolment["steps"]] == ["sent", "skipped"]
    timeline = [a["subject"] for a in client.get(f"/api/v1/people/{jane}/timeline").json()["data"]]
    assert timeline[0] == "Finished sequence “New client follow-up”" and "Thanks Jane!" in timeline


def test_auto_send_respects_business_hours(client: TestClient, settings: Settings, fake_smtp: Any) -> None:
    csrf = setup(client)
    seq = make_sequence(client, csrf, [THANKS | {"send_mode": "auto"}])
    jane = person(client, csrf)
    client.post("/api/v1/enrolments", json={"sequence_id": seq["id"], "person_ids": [jane]}, headers=csrf)
    # The enrol call already ran due steps at the real time; whether it sent depends on the hour now.
    conn = account_conn(settings)
    status = conn.execute("SELECT status, scheduled_at FROM enrolment_steps").fetchone()
    conn.close()
    night = datetime(2030, 1, 7, 23, 0, tzinfo=PERTH)  # a Monday, 11pm
    if status["status"] == "scheduled":
        run(settings, night)
        conn = account_conn(settings)
        moved = conn.execute("SELECT scheduled_at FROM enrolment_steps").fetchone()["scheduled_at"]
        conn.close()
        assert moved == "2030-01-08T00:00:00.000Z"  # 8am Perth next day
        assert run(settings, datetime(2030, 1, 8, 9, 0, tzinfo=PERTH))["sent"] == 1
    assert fake_smtp.sent[-1]["Subject"] == "Thanks Jane"


def test_task_steps_and_report(client: TestClient, settings: Settings, fake_smtp: Any) -> None:
    csrf = setup(client)
    seq = make_sequence(client, csrf, [{"type": "task", "task_title": "Call {{first_name}}", "skip_weekends": False}])
    a, b = person(client, csrf, "Ann", "ann@example.com"), person(client, csrf, "Bob", "bob@example.com")
    r = client.post("/api/v1/enrolments", json={"sequence_id": seq["id"], "person_ids": [a, b, a]}, headers=csrf).json()
    assert len(r["enrolled"]) == 2
    titles = sorted(t["title"] for t in client.get("/api/v1/tasks").json()["data"])
    assert titles == ["Call Ann", "Call Bob"]
    again = client.post("/api/v1/enrolments", json={"sequence_id": seq["id"], "person_ids": [a]}, headers=csrf).json()
    assert len(again["enrolled"]) == 1  # finished, so they can go through it again
    stats = client.get(f"/api/v1/sequences/{seq['id']}").json()["stats"]
    assert (stats["enrolled"], stats["completed"]) == (3, 3)


def test_stop_rules(client: TestClient, settings: Settings, fake_smtp: Any) -> None:
    csrf = setup(client)
    seq = make_sequence(client, csrf, [CHECKIN, CHECKIN | {"subject": "Last try"}])
    jane = person(client, csrf)
    bob = person(client, csrf, "Bob", "bob@example.com")
    cara = person(client, csrf, "Cara", "cara@example.com")
    deal = client.post("/api/v1/deals", json={"title": "Site", "person_id": bob}, headers=csrf).json()
    client.post("/api/v1/enrolments", json={"sequence_id": seq["id"], "person_ids": [jane, cara]}, headers=csrf)
    client.post(
        "/api/v1/enrolments", json={"sequence_id": seq["id"], "person_ids": [bob], "deal_id": deal["id"]}, headers=csrf
    )
    # Jane replies (arrives by IMAP)
    reply = (
        b"From: Jane <jane@example.com>\r\nTo: gavin@acme.example\r\nSubject: Re: hello\r\n"
        b"Message-ID: <r1@example.com>\r\nDate: Fri, 27 Nov 2026 10:00:00 +0800\r\n\r\nYes please!\r\n\r\n"
        b"On Thu, Gavin wrote:\r\n> hello\r\n"
    )
    conn = account_conn(settings)
    with transaction(conn):
        outcome = imapsync.handle(conn, "usr_x", reply)
    with transaction(conn):
        assert imapsync.handle(conn, "usr_x", reply) == "seen"
    conn.close()
    assert outcome == "reply from jane@example.com (1 stopped)"
    timeline = client.get(f"/api/v1/people/{jane}/timeline?types=email").json()["data"]
    assert timeline[0]["direction"] == "in" and timeline[0]["body"] == "Yes please!"
    # Bob's deal is won
    client.post(f"/api/v1/deals/{deal['id']}/won", headers=csrf)
    # Cara asks not to be emailed
    client.put(f"/api/v1/people/{cara}/consent", json={"do_not_email": True, "source": "Asked"}, headers=csrf)
    reasons = {e["person"]["name"]: e["stop_reason"] for e in client.get("/api/v1/enrolments").json()["data"]}
    assert reasons == {"Jane": "reply", "Bob": "deal_closed", "Cara": "do_not_contact"}
    assert client.get(f"/api/v1/sequences/{seq['id']}").json()["stats"]["reply_rate"] == round(1 / 3, 3)


def test_bounce_stops(client: TestClient, settings: Settings, fake_smtp: Any) -> None:
    csrf = setup(client)
    seq = make_sequence(client, csrf, [CHECKIN])
    jane = person(client, csrf)
    client.post("/api/v1/enrolments", json={"sequence_id": seq["id"], "person_ids": [jane]}, headers=csrf)
    bounce = (
        b"From: Mail Delivery System <MAILER-DAEMON@mx.example>\r\nTo: gavin@acme.example\r\n"
        b"Subject: Undelivered Mail\r\nMessage-ID: <b1@mx.example>\r\nContent-Type: multipart/report; "
        b'report-type=delivery-status; boundary="XX"\r\n\r\n--XX\r\nContent-Type: text/plain\r\n\r\n'
        b"Couldn't deliver.\r\n--XX\r\nContent-Type: message/delivery-status\r\n\r\n"
        b"Reporting-MTA: dns; mx.example\r\n\r\nFinal-Recipient: rfc822; jane@example.com\r\nAction: failed\r\n"
        b"Status: 5.1.1\r\n--XX--\r\n"
    )
    conn = account_conn(settings)
    with transaction(conn):
        assert imapsync.handle(conn, "usr_x", bounce) == "bounce (1 stopped)"
    conn.close()
    assert client.get("/api/v1/enrolments").json()["data"][0]["stop_reason"] == "bounce"


def test_enrol_checks(client: TestClient, settings: Settings) -> None:
    csrf = {"X-CSRF-Token": login(client)}
    seq = make_sequence(client, csrf, [THANKS])
    jane = person(client, csrf)
    r = client.post("/api/v1/enrolments", json={"sequence_id": seq["id"], "person_ids": [jane]}, headers=csrf)
    assert r.status_code == 409 and r.json()["type"].endswith("no-mail-account")
    client.put("/api/v1/mail-account", json=ACCOUNT, headers=csrf)
    noemail = client.post("/api/v1/people", json={"first_name": "No email"}, headers=csrf).json()["id"]
    r = client.post(
        "/api/v1/enrolments", json={"sequence_id": seq["id"], "person_ids": [noemail, jane]}, headers=csrf
    ).json()
    assert len(r["enrolled"]) == 1 and r["skipped"][0]["reason"] == "can't be emailed"
    bad = client.post(f"/api/v1/sequences/{seq['id']}/steps", json={"type": "email", "subject": ""}, headers=csrf)
    assert bad.status_code == 422


def test_edit_upcoming_and_delete_step(client: TestClient, settings: Settings, fake_smtp: Any) -> None:
    csrf = setup(client)
    seq = make_sequence(client, csrf, [CHECKIN, CHECKIN | {"subject": "Second"}])
    jane = person(client, csrf)
    client.post("/api/v1/enrolments", json={"sequence_id": seq["id"], "person_ids": [jane]}, headers=csrf)
    enrolment = client.get(f"/api/v1/enrolments?person_id={jane}").json()["data"][0]
    first = enrolment["steps"][0]
    client.patch(f"/api/v1/enrolment-steps/{first['id']}", json={"body": "Just for Jane"}, headers=csrf)
    run(settings, datetime.now(UTC) + timedelta(days=6))
    queue = client.get("/api/v1/sequences/queue").json()["data"]
    assert queue[0]["body"] == "Just for Jane" and queue[0]["subject"] == "Checking in"
    client.delete(f"/api/v1/sequences/{seq['id']}/steps/{seq['steps'][1]['id']}", headers=csrf)
    client.post(
        f"/api/v1/enrolment-steps/{queue[0]['id']}/send", json={"subject": "Checking in", "body": "x"}, headers=csrf
    )
    enrolment = client.get(f"/api/v1/enrolments/{enrolment['id']}").json()
    assert [s["status"] for s in enrolment["steps"]] == ["sent", "cancelled"] and enrolment["status"] == "completed"


def test_paused_sequence_holds(client: TestClient, settings: Settings, fake_smtp: Any) -> None:
    csrf = setup(client)
    seq = make_sequence(client, csrf, [CHECKIN])
    jane = person(client, csrf)
    client.post("/api/v1/enrolments", json={"sequence_id": seq["id"], "person_ids": [jane]}, headers=csrf)
    client.put(f"/api/v1/sequences/{seq['id']}", json={"name": seq["name"], "status": "paused"}, headers=csrf)
    assert run(settings, datetime.now(UTC) + timedelta(days=6))["drafts"] == 0
    client.put(f"/api/v1/sequences/{seq['id']}", json={"name": seq["name"], "status": "active"}, headers=csrf)
    assert run(settings, datetime.now(UTC) + timedelta(days=6))["drafts"] == 1


class FakeIMAP:
    """Just enough of imaplib.IMAP4_SSL for sync_mailbox."""

    messages: dict[int, bytes] = {}  # noqa: RUF012

    def __init__(self, host: str, port: int, timeout: int = 0) -> None:
        self.selected = ""

    def login(self, user: str, password: str) -> None:
        if password != "secret":
            import imaplib

            raise imaplib.IMAP4.error("bad login")

    def select(self, folder: str, readonly: bool = False) -> tuple[str, list[bytes]]:
        assert readonly
        return "OK", [str(len(self.messages)).encode()]

    def response(self, name: str) -> tuple[str, list[bytes]]:
        return name, [b"42"]

    def uid(self, command: str, *args: str) -> tuple[str, list[Any]]:
        if command == "SEARCH":
            criteria = args[0]
            if criteria.startswith("UID"):
                low = int(criteria.split()[1].split(":")[0])
                found = [u for u in self.messages if u >= low]
            else:
                found = list(self.messages)
            return "OK", [" ".join(str(u) for u in sorted(found)).encode()]
        uid = int(args[0])
        return "OK", [(b"1 (BODY[] {n})", self.messages[uid]), b")"]

    def logout(self) -> None:
        return None


def test_imap_sync(client: TestClient, settings: Settings, fake_smtp: Any) -> None:
    from unittest import mock

    csrf = setup(client)
    client.put(
        "/api/v1/mail-account",
        json=ACCOUNT | {"imap_host": "imap.example.com", "imap_username": "me", "imap_password": "secret"},
        headers=csrf,
    )
    jane = person(client, csrf)
    FakeIMAP.messages = {
        5: b"From: jane@example.com\r\nSubject: Hello\r\nMessage-ID: <m5@x>\r\n\r\nHi there\r\n",
        6: b"From: stranger@example.com\r\nSubject: Spam\r\nMessage-ID: <m6@x>\r\n\r\nBuy now\r\n",
    }
    with mock.patch("imaplib.IMAP4_SSL", FakeIMAP):
        imapsync.run(settings)
        FakeIMAP.messages[7] = b"From: Jane <JANE@example.com>\r\nSubject: Again\r\nMessage-ID: <m7@x>\r\n\r\nMore\r\n"
        imapsync.run(settings)
    emails = client.get(f"/api/v1/people/{jane}/emails").json()["data"]
    assert [e["subject"] for e in emails if e["direction"] == "in"] == ["Again", "Hello"]
    account = client.get("/api/v1/mail-account").json()
    assert account["imap_last_uid"] == 7 and account["imap_error"] == "" and account["reads_replies"]
    client.put(
        "/api/v1/mail-account",
        json=ACCOUNT | {"imap_host": "imap.example.com", "imap_username": "me", "imap_password": "wrong"},
        headers=csrf,
    )
    with mock.patch("imaplib.IMAP4_SSL", FakeIMAP):
        imapsync.run(settings)
    assert "bad login" in client.get("/api/v1/mail-account").json()["imap_error"]


class Watching:
    """While an email is with the mail server: can others still save, and can it be sent twice?"""

    def __init__(self, settings: Settings, fake_smtp: Any, monkeypatch: pytest.MonkeyPatch) -> None:
        self.saved = 0
        self.problems: list[str] = []
        self.step = ""

        def send_message(_: Any, message: Any) -> None:
            conn = account_conn(settings)
            try:
                conn.execute("PRAGMA busy_timeout = 100")
                with transaction(conn):  # someone else saving: fails if sending holds the write lock
                    conn.execute("UPDATE people SET notes = notes || 'x'")
                self.saved += 1
                if self.step:
                    who = Principal("usr_x", "X", frozenset(), "user")
                    draft = sequences.SendDraftIn(subject="Again", body="Again")
                    for again in (
                        lambda: sequences.send_draft(conn, who, self.step, draft),
                        lambda: sequences.skip(conn, self.step),
                    ):
                        with pytest.raises(ProblemError) as refused:
                            again()
                        self.problems.append(refused.value.slug)
                assert sequences.run_due(conn, None)["sent"] == 0
            finally:
                conn.close()
            fake_smtp.sent.append(message)

        monkeypatch.setattr(fake_smtp, "send_message", send_message)


def test_a_slow_mail_server_holds_nothing_up(
    client: TestClient, settings: Settings, fake_smtp: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    csrf = setup(client)
    jane = person(client, csrf)
    watch = Watching(settings, fake_smtp, monkeypatch)
    # One email
    r = client.post("/api/v1/emails/send", json={"person_id": jane, "subject": "Hi", "body": "x"}, headers=csrf)
    assert r.status_code == 201 and watch.saved == 1
    # A draft from a sequence, which can't be sent again (or skipped) meanwhile
    seq = make_sequence(client, csrf, [THANKS])
    client.post("/api/v1/enrolments", json={"sequence_id": seq["id"], "person_ids": [jane]}, headers=csrf)
    watch.step = client.get("/api/v1/sequences/queue").json()["data"][0]["id"]
    r = client.post(
        f"/api/v1/enrolment-steps/{watch.step}/send", json={"subject": "Thanks", "body": "You"}, headers=csrf
    )
    assert r.status_code == 200, r.text
    assert watch.saved == 2 and watch.problems == ["being-sent", "being-sent"]
    watch.step = ""
    # An automatic one
    auto = make_sequence(
        client, csrf, [THANKS | {"send_mode": "auto", "skip_weekends": False}], hours_start=0, hours_end=24
    )
    client.post("/api/v1/enrolments", json={"sequence_id": auto["id"], "person_ids": [jane]}, headers=csrf)
    assert watch.saved == 3 and len(fake_smtp.sent) == 3
    assert {e["status"] for e in client.get(f"/api/v1/enrolments?person_id={jane}").json()["data"]} == {"completed"}


def test_stopped_while_sending_isnt_sent_twice(client: TestClient, settings: Settings, fake_smtp: Any) -> None:
    """Contact was stopped part-way: nobody knows whether it went, so a person decides."""
    csrf = setup(client)
    seq = make_sequence(
        client,
        csrf,
        [THANKS | {"send_mode": "auto", "delay_days": 1, "skip_weekends": False}],
        hours_start=0,
        hours_end=24,
    )
    jane = person(client, csrf)
    client.post("/api/v1/enrolments", json={"sequence_id": seq["id"], "person_ids": [jane]}, headers=csrf)
    conn = account_conn(settings)
    later = datetime.now(UTC) + timedelta(days=3)

    def began(ago: timedelta) -> None:
        with transaction(conn):
            conn.execute("UPDATE enrolment_steps SET sending_since = ?", (clock.to_utc_iso(datetime.now(UTC) - ago),))

    began(timedelta(minutes=1))  # it may be on its way now
    assert run(settings, later) == {"drafts": 0, "sent": 0, "tasks": 0, "failed": 0, "waiting": 0}
    assert client.get("/api/v1/sequences/queue").json()["data"] == []
    began(timedelta(minutes=11))
    assert run(settings, later)["sent"] == 0 and fake_smtp.sent == []
    stuck = client.get("/api/v1/sequences/queue").json()["data"]
    assert len(stuck) == 1 and stuck[0]["status"] == "failed" and "may or may not" in stuck[0]["error"]
    sent = client.post(
        f"/api/v1/enrolment-steps/{stuck[0]['id']}/send", json={"subject": "Thanks", "body": "You"}, headers=csrf
    )
    assert sent.status_code == 200 and len(fake_smtp.sent) == 1
    row = conn.execute("SELECT status, sending_since, error FROM enrolment_steps").fetchone()
    conn.close()
    assert tuple(row) == ("sent", None, "")
