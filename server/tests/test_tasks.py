from __future__ import annotations

import smtplib
from collections.abc import Callable
from datetime import date, timedelta
from typing import Any, ClassVar
from unittest import mock

import pytest
from fastapi.testclient import TestClient

from clientstudio import digest
from clientstudio.config import Settings
from clientstudio.db import connect

from .conftest import login

Make = Callable[..., dict[str, Any]]


def today_iso(client: TestClient, auth: dict[str, str]) -> date:
    from datetime import datetime
    from zoneinfo import ZoneInfo

    tz = client.get("/api/v1/settings", headers=auth).json()["general"]["timezone"]
    return datetime.now(ZoneInfo(tz)).date()


def task(client: TestClient, auth: dict[str, str], **body: Any) -> dict[str, Any]:
    r = client.post("/api/v1/tasks", json={"title": "Do it", **body}, headers=auth)
    assert r.status_code == 201, r.text
    result: dict[str, Any] = r.json()
    return result


def titles(client: TestClient, auth: dict[str, str], query: str) -> list[str]:
    return [t["title"] for t in client.get(f"/api/v1/tasks?{query}", headers=auth).json()["data"]]


def test_views(client: TestClient, auth: dict[str, str]) -> None:
    today = today_iso(client, auth)
    task(client, auth, title="Late", due_date=(today - timedelta(days=2)).isoformat())
    task(client, auth, title="Now", due_date=today.isoformat())
    task(client, auth, title="Earlier today", due_date=today.isoformat(), due_time="00:00")
    task(client, auth, title="Soon", due_date=(today + timedelta(days=3)).isoformat(), priority="high")
    task(client, auth, title="Someday")
    assert titles(client, auth, "view=overdue") == ["Late", "Earlier today"]
    assert titles(client, auth, "view=today") == ["Now"]
    assert titles(client, auth, "view=upcoming") == ["Soon"]
    assert titles(client, auth, "view=undated") == ["Someday"]
    assert len(titles(client, auth, "view=open")) == 5
    states = {t["title"]: t["state"] for t in client.get("/api/v1/tasks", headers=auth).json()["data"]}
    assert states == {
        "Late": "overdue",
        "Earlier today": "overdue",
        "Now": "today",
        "Soon": "upcoming",
        "Someday": "undated",
    }
    assert client.get("/api/v1/tasks/summary", headers=auth).json() == {"overdue": 2, "today": 1}


def test_validation(client: TestClient, auth: dict[str, str]) -> None:
    for bad in (
        {"due_date": "01/02/2026"},
        {"due_date": "2026-01-01", "due_time": "25:00"},
        {"due_time": "09:00"},
        {"title": ""},
        {"person_id": "per_nope"},
    ):
        r = client.post("/api/v1/tasks", json={"title": "x", **bad}, headers=auth)
        assert r.status_code in (404, 422), bad


def test_complete_logs_on_timeline(client: TestClient, auth: dict[str, str], person: Make) -> None:
    p = person("Jane Smith")
    t = task(client, auth, title="Send the quote", person_id=p["id"])
    assert t["person"]["name"] == "Jane Smith"
    done = client.post(f"/api/v1/tasks/{t['id']}/complete", headers=auth).json()
    assert done["status"] == "done" and done["state"] == "done"
    entries = client.get(f"/api/v1/people/{p['id']}/timeline?types=task", headers=auth).json()["data"]
    assert entries[0]["subject"] == "Done: Send the quote"
    assert titles(client, auth, "view=done") == ["Send the quote"]
    assert client.post(f"/api/v1/tasks/{t['id']}/reopen", headers=auth).json()["status"] == "open"
    assert titles(client, auth, f"person_id={p['id']}") == ["Send the quote"]
    assert client.delete(f"/api/v1/tasks/{t['id']}", headers=auth).status_code == 204
    assert titles(client, auth, "view=all") == []


def test_follow_up(client: TestClient, auth: dict[str, str], person: Make) -> None:
    p = person("Jane Smith")
    r = client.post("/api/v1/tasks/follow-up", json={"days": 3, "person_id": p["id"]}, headers=auth)
    t = r.json()
    assert t["title"] == "Follow up with Jane Smith"
    assert t["due_date"] == (today_iso(client, auth) + timedelta(days=3)).isoformat()


def test_update_due(client: TestClient, auth: dict[str, str]) -> None:
    t = task(client, auth, due_date="2030-01-01", due_time="09:30")
    assert t["due_at"].startswith("2030-01-01T01:30")  # Perth is UTC+8
    r = client.patch(f"/api/v1/tasks/{t['id']}", json={"due_date": None}, headers=auth).json()
    assert r["due_date"] is None and r["due_time"] is None and r["state"] == "undated"


def test_organisation_tasks_include_its_people(client: TestClient, auth: dict[str, str], person: Make) -> None:
    org = client.post("/api/v1/organisations", json={"name": "Acme"}, headers=auth).json()
    p = person("Jane Smith")
    client.post(f"/api/v1/organisations/{org['id']}/people", json={"person_id": p["id"]}, headers=auth)
    task(client, auth, title="Org task", organisation_id=org["id"])
    task(client, auth, title="Jane task", person_id=p["id"])
    task(client, auth, title="Other")
    assert sorted(titles(client, auth, f"organisation_id={org['id']}")) == ["Jane task", "Org task"]


def test_mine(client: TestClient) -> None:
    csrf = {"X-CSRF-Token": login(client)}
    client.post("/api/v1/tasks", json={"title": "Mine"}, headers=csrf)
    sam = client.post(
        "/api/v1/users", json={"name": "Sam", "email": "sam@example.com", "password": "a long password"}, headers=csrf
    ).json()
    client.post("/api/v1/tasks", json={"title": "Sam's", "assignee_user_id": sam["id"]}, headers=csrf)
    assert [t["title"] for t in client.get("/api/v1/tasks?assignee=me").json()["data"]] == ["Mine"]
    assert len(client.get("/api/v1/tasks?assignee=all").json()["data"]) == 2


class FakeSMTP:
    sent: ClassVar[list[Any]] = []

    def __init__(self, host: str, port: int, timeout: int = 0) -> None:
        self.host = host

    def __enter__(self) -> FakeSMTP:
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def starttls(self, **_: Any) -> None:
        return None

    def login(self, user: str, password: str) -> None:
        if password != "secret":
            raise smtplib.SMTPAuthenticationError(535, b"bad")

    def send_message(self, message: Any) -> None:
        FakeSMTP.sent.append(message)


@pytest.fixture
def fake_smtp() -> Any:
    FakeSMTP.sent = []
    with mock.patch("smtplib.SMTP", FakeSMTP):
        yield FakeSMTP


def test_smtp_settings_and_test_send(client: TestClient, fake_smtp: Any) -> None:
    csrf = {"X-CSRF-Token": login(client)}
    r = client.put(
        "/api/v1/settings/smtp",
        json={
            "host": "smtp.example.com",
            "username": "me",
            "password": "secret",
            "from_email": "hello@acme.example",
            "from_name": "Acme",
        },
        headers=csrf,
    )
    assert r.json()["password_set"] is True and "password" not in r.json()
    # Saving again without a password keeps it
    client.put(
        "/api/v1/settings/smtp",
        json={"host": "smtp.example.com", "username": "me", "from_email": "hello@acme.example"},
        headers=csrf,
    )
    ok = client.post("/api/v1/settings/smtp/test", json={"to": "me@example.com"}, headers=csrf).json()
    assert ok["ok"] is True and fake_smtp.sent[0]["To"] == "me@example.com"


def test_digest(client: TestClient, settings: Settings, fake_smtp: Any) -> None:
    csrf = {"X-CSRF-Token": login(client)}
    client.put(
        "/api/v1/settings/smtp",
        json={"host": "smtp.example.com", "username": "me", "password": "secret", "from_email": "hello@acme.example"},
        headers=csrf,
    )
    assert client.put("/api/v1/digest", json={"enabled": True, "hour": 0}, headers=csrf).json()["enabled"] is True
    today = today_iso(client, csrf)
    client.post("/api/v1/tasks", json={"title": "Call Jane", "due_date": today.isoformat()}, headers=csrf)
    client.post("/api/v1/tasks", json={"title": "Old thing", "due_date": "2020-01-01"}, headers=csrf)
    digest.run(settings)
    assert len(fake_smtp.sent) == 1
    msg = fake_smtp.sent[0]
    assert msg["To"] == "owner@example.com" and "1 overdue, 1 due" in msg["Subject"]
    body = msg.get_body(("plain",)).get_content()
    assert "Call Jane" in body and "Old thing" in body
    digest.run(settings)  # once a day
    assert len(fake_smtp.sent) == 1
    main = connect(settings.database_path)
    assert main.execute("SELECT COUNT(*) FROM accounts").fetchone()[0] == 1
    main.close()
