from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi.testclient import TestClient

from .conftest import login

Make = Callable[..., dict[str, Any]]

ACCOUNT = {
    "host": "smtp.example.com",
    "username": "me",
    "password": "secret",
    "from_name": "Gavin",
    "from_email": "gavin@acme.example",
    "signature": "Gavin\nAcme",
}


def setup(client: TestClient) -> dict[str, str]:
    csrf = {"X-CSRF-Token": login(client)}
    r = client.put("/api/v1/mail-account", json=ACCOUNT, headers=csrf)
    assert r.status_code == 200 and r.json()["configured"] and r.json()["password_set"], r.text
    return csrf


def make_person(client: TestClient, csrf: dict[str, str], **extra: Any) -> dict[str, Any]:
    body = {"first_name": "Jane", "last_name": "Smith", "emails": [{"email": "jane@example.com"}], **extra}
    result: dict[str, Any] = client.post("/api/v1/people", json=body, headers=csrf).json()
    return result


def test_account_settings(client: TestClient, fake_smtp: Any) -> None:
    csrf = {"X-CSRF-Token": login(client)}
    empty = client.get("/api/v1/mail-account").json()
    assert empty["configured"] is False and "gmail" in empty["presets"]
    assert client.put("/api/v1/mail-account", json=ACCOUNT, headers=csrf).json()["configured"]
    saved = client.get("/api/v1/mail-account").json()
    assert "password" not in saved and saved["from_email"] == "gavin@acme.example"
    client.put("/api/v1/mail-account", json=ACCOUNT | {"password": None, "signature": "G"}, headers=csrf)
    assert client.post("/api/v1/mail-account/test", headers=csrf).json()["ok"] is True  # password kept
    assert fake_smtp.sent[0]["To"] == "gavin@acme.example"


def test_shared_sending(client: TestClient, fake_smtp: Any) -> None:
    csrf = {"X-CSRF-Token": login(client)}
    client.put(
        "/api/v1/settings/smtp",
        json={"host": "smtp.shared.example", "username": "u", "password": "secret", "from_email": "hello@acme.example"},
        headers=csrf,
    )
    r = client.put(
        "/api/v1/mail-account",
        json={"use_shared": True, "from_email": "gavin@acme.example", "from_name": "Gavin"},
        headers=csrf,
    )
    assert r.json()["configured"] is True
    p = make_person(client, csrf)
    client.post("/api/v1/emails/send", json={"person_id": p["id"], "subject": "Hi", "body": "Hello"}, headers=csrf)
    assert fake_smtp.sent[0]["From"] == "Gavin <gavin@acme.example>"


def test_send_with_merge_fields(client: TestClient, fake_smtp: Any) -> None:
    csrf = setup(client)
    org = client.post("/api/v1/organisations", json={"name": "Widgets"}, headers=csrf).json()
    p = make_person(client, csrf, organisations=[{"organisation_id": org["id"]}])
    pre = client.post(
        "/api/v1/emails/preview",
        json={"person_id": p["id"], "subject": "For {{organisation}}", "body": "Hi {{first_name}}, from {{my_name}}"},
        headers=csrf,
    ).json()
    assert pre["subject"] == "For Widgets" and pre["body"] == "Hi Jane, from Gavin"
    r = client.post(
        "/api/v1/emails/send",
        json={
            "person_id": p["id"],
            "subject": "Quote for {{organisation}}",
            "body": "Hi {{first_name}},\n\nHere it is: https://acme.example/q",
        },
        headers=csrf,
    )
    assert r.status_code == 201, r.text
    sent = fake_smtp.sent[0]
    assert sent["To"] == "jane@example.com" and sent["Subject"] == "Quote for Widgets"
    text = sent.get_body(("plain",)).get_content()
    assert text.startswith("Hi Jane,") and text.rstrip().endswith("Gavin\nAcme")
    assert '<a href="https://acme.example/q">' in sent.get_body(("html",)).get_content()
    timeline = client.get(f"/api/v1/people/{p['id']}/timeline?types=email").json()["data"]
    assert timeline[0]["subject"] == "Quote for Widgets" and timeline[0]["direction"] == "out"
    emails = client.get(f"/api/v1/people/{p['id']}/emails").json()["data"]
    assert emails[0]["status"] == "sent" and emails[0]["message_id"] == sent["Message-ID"]
    assert client.get(f"/api/v1/people/{p['id']}").json()["last_activity_at"]
    # A reply keeps the thread
    reply = client.post(
        "/api/v1/emails/send",
        json={
            "person_id": p["id"],
            "subject": "Re: Quote",
            "body": "PS",
            "in_reply_to": sent["Message-ID"],
            "add_signature": False,
        },
        headers=csrf,
    ).json()
    assert reply["thread_id"] == sent["Message-ID"] and fake_smtp.sent[1]["In-Reply-To"] == sent["Message-ID"]


def test_blocked_by_consent(client: TestClient, fake_smtp: Any) -> None:
    csrf = setup(client)
    p = make_person(client, csrf)
    client.put(f"/api/v1/people/{p['id']}/consent", json={"do_not_email": True, "source": "Asked"}, headers=csrf)
    r = client.post("/api/v1/emails/send", json={"person_id": p["id"], "subject": "Hi", "body": "x"}, headers=csrf)
    assert r.status_code == 409 and r.json()["type"].endswith("do-not-email")
    assert fake_smtp.sent == []


def test_needs_account_and_address(client: TestClient, fake_smtp: Any) -> None:
    csrf = {"X-CSRF-Token": login(client)}
    p = make_person(client, csrf)
    r = client.post("/api/v1/emails/send", json={"person_id": p["id"], "subject": "Hi", "body": "x"}, headers=csrf)
    assert r.status_code == 409 and r.json()["type"].endswith("no-mail-account")
    client.put("/api/v1/mail-account", json=ACCOUNT, headers=csrf)
    nobody = client.post("/api/v1/people", json={"first_name": "No email"}, headers=csrf).json()
    r = client.post("/api/v1/emails/send", json={"person_id": nobody["id"], "subject": "Hi", "body": "x"}, headers=csrf)
    assert r.status_code == 422


def test_failed_send_is_recorded(client: TestClient, fake_smtp: Any) -> None:
    csrf = setup(client)
    client.put("/api/v1/mail-account", json=ACCOUNT | {"password": "wrong"}, headers=csrf)
    p = make_person(client, csrf)
    r = client.post("/api/v1/emails/send", json={"person_id": p["id"], "subject": "Hi", "body": "x"}, headers=csrf)
    assert r.status_code == 502
    emails = client.get(f"/api/v1/people/{p['id']}/emails").json()["data"]
    assert emails[0]["status"] == "failed" and "server said" in emails[0]["error"]
    assert client.get(f"/api/v1/people/{p['id']}/timeline?types=email").json()["data"] == []


def test_snippets(client: TestClient) -> None:
    csrf = {"X-CSRF-Token": login(client)}
    s = client.post(
        "/api/v1/snippets",
        json={"name": "Thanks", "subject": "Thanks {{first_name}}", "body": "Great to meet you."},
        headers=csrf,
    ).json()
    assert client.get("/api/v1/snippets").json()["data"][0]["name"] == "Thanks"
    client.put(f"/api/v1/snippets/{s['id']}", json={"name": "Thank you", "body": "x"}, headers=csrf)
    assert client.get("/api/v1/snippets").json()["data"][0]["name"] == "Thank you"
    assert client.delete(f"/api/v1/snippets/{s['id']}", headers=csrf).status_code == 204


def test_api_keys_cant_send(client: TestClient, auth: dict[str, str], person: Make) -> None:
    p = person()
    r = client.post("/api/v1/emails/send", json={"person_id": p["id"], "subject": "Hi", "body": "x"}, headers=auth)
    assert r.status_code == 422
