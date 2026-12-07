"""Contact's events, as StudioHub gets them: saved with the change, sent once it's saved, and
tried again when the hub's away."""

from __future__ import annotations

import io
import urllib.error
from email.message import Message
from typing import Any

import pytest
from fastapi.testclient import TestClient

from studioapps.contact import hubevents, tenancy
from studioapps.contact.config import Settings
from studioapps.contact.db import connect, transaction

from .hubkit import API, IDS, person, provision
from .hubkit import _fresh as _fresh
from .hubkit import app as app
from .hubkit import behind as behind


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    got: list[dict[str, Any]] = []
    monkeypatch.setattr(hubevents, "send", lambda settings, body: got.append(body))
    return got


def post(app: TestClient, path: str, body: dict[str, Any] | None = None, method: str = "POST") -> Any:
    reply = app.request(method, f"{API}{path}", json=body, headers=person())
    assert reply.status_code < 300, reply.text
    return reply.json() if reply.content else None


def jane(app: TestClient) -> Any:
    return post(app, "/people", {"first_name": "Jane", "last_name": "Smith",
                                 "emails": [{"email": "jane@example.com"}], "phones": [{"phone": "0400 000 000"}],
                                 "addresses": [{"line1": "1 Hay St", "city": "Perth", "country": "AU"}]})  # fmt: skip


def waiting(settings: Settings) -> int:
    conn = connect(tenancy.place(settings, IDS["acme"]).database_path)
    try:
        return int(conn.execute("SELECT COUNT(*) FROM hub_events").fetchone()[0])
    finally:
        conn.close()


def test_someone_new(app: TestClient, behind: Settings, sent: list[dict[str, Any]]) -> None:
    provision(app)
    made = jane(app)
    assert hubevents.deliver_all(behind) == 1
    [event] = sent
    assert event["id"].startswith("evt_") and event["type"] == "contact.created" and event["account"] == "acme"
    assert event["link"] == f"/contact/people/{made['id']}"
    assert event["caused_by"] is None and event["actor"] is None
    assert event["data"]["person"] == {
        "email": "jane@example.com", "name": "Jane Smith", "phone": "0400 000 000", "company": "",
        "address": {"line1": "1 Hay St", "line2": "", "city": "Perth", "region": "", "postcode": "", "country": "AU"},
        "contact_id": made["id"],
    }  # fmt: skip
    assert hubevents.deliver_all(behind) == 0 and waiting(behind) == 0  # once


def test_consent(app: TestClient, behind: Settings, sent: list[dict[str, Any]]) -> None:
    provision(app)
    made = jane(app)
    post(app, f"/people/{made['id']}/consent", {"marketing_consent": "granted", "source": "Asked"}, "PUT")
    post(app, f"/people/{made['id']}/consent", {"do_not_email": True, "source": "Rang up"}, "PUT")
    hubevents.deliver_all(behind)
    first, second = [e["data"] for e in sent if e["type"] == "contact.consent_changed"]
    assert first["unsubscribed"] is False and first["what"] == "agreed to marketing email"
    assert second["unsubscribed"] is True and second["what"] == "no more email"
    assert second["person"]["email"] == "jane@example.com" and second["source"] == "Rang up"


def test_deals_and_tasks(app: TestClient, behind: Settings, sent: list[dict[str, Any]]) -> None:
    provision(app)
    made = jane(app)
    deal = post(app, "/deals", {"title": "Refit", "person_id": made["id"], "notes": "x" * 4000})
    post(app, f"/deals/{deal['id']}/won")
    task = post(app, "/tasks", {"title": "Ring"})
    post(app, f"/tasks/{task['id']}/complete")
    hubevents.deliver_all(behind)
    found = {e["type"]: e for e in sent}
    assert set(found) == {"contact.created", "deal.won", "task.completed"}  # not deal.created
    assert found["deal.won"]["data"]["deal"]["title"] == "Refit" and "notes" not in found["deal.won"]["data"]["deal"]
    assert found["deal.won"]["data"]["person"]["contact_id"] == made["id"]
    assert found["task.completed"]["data"]["person"] is None and found["task.completed"]["link"] == "/contact/today"


def test_a_change_that_isnt_saved_isnt_reported(app: TestClient, behind: Settings, sent: list[Any]) -> None:
    provision(app)
    conn = connect(tenancy.place(behind, IDS["acme"]).database_path)
    with pytest.raises(RuntimeError), transaction(conn):
        hubevents.queue(conn, "contact.created", {"id": "per_1"})
        raise RuntimeError
    conn.close()
    assert waiting(behind) == 0


def test_importing_doesnt_report_everyone(app: TestClient, behind: Settings, sent: list[dict[str, Any]]) -> None:
    provision(app)
    csv = "Email,No\na@example.com,yes\nb@example.com,\n"
    up = app.post(f"{API}/import", files={"file": ("people.csv", io.BytesIO(csv.encode()))}, headers=person())
    assert up.status_code < 300, up.text
    mapping = {"Email": "email", "No": "do_not_contact"}
    post(app, f"/import/{up.json()['id']}/run", {"mapping": mapping})
    hubevents.deliver_all(behind)
    assert [(e["type"], e["data"]["person"]["email"]) for e in sent] == [("contact.consent_changed", "a@example.com")]


def test_tried_again_in_order_when_the_hubs_away(
    app: TestClient, behind: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    provision(app)
    made = jane(app)
    post(app, f"/people/{made['id']}", {"job_title": "Chef"}, "PATCH")
    tries: list[str] = []

    def away(settings: Settings, body: dict[str, Any]) -> None:
        tries.append(body["type"])
        raise OSError("no hub")

    monkeypatch.setattr(hubevents, "send", away)
    assert hubevents.deliver_all(behind) == 0
    assert tries == ["contact.created"] and waiting(behind) == 2
    conn = connect(tenancy.place(behind, IDS["acme"]).database_path)
    with transaction(conn):
        conn.execute("UPDATE hub_events SET next_attempt_at = '2020-01-01T00:00:00.000Z'")
    conn.close()
    got: list[str] = []
    monkeypatch.setattr(hubevents, "send", lambda settings, body: got.append(body["type"]))
    assert hubevents.deliver_all(behind) == 2
    assert got == ["contact.created", "contact.updated"]


def test_one_the_hub_refuses_is_let_go(app: TestClient, behind: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    provision(app)
    jane(app)

    def refuse(settings: Settings, body: dict[str, Any]) -> None:
        raise urllib.error.HTTPError("http://hub", 422, "no", Message(), None)

    monkeypatch.setattr(hubevents, "send", refuse)
    hubevents.deliver_all(behind)
    assert waiting(behind) == 0


def test_the_sending_thread_looks_where_something_changed(app: TestClient, behind: Settings, sent: list[Any]) -> None:
    provision(app)
    provision(app, "zenith")
    jane(app)
    only = hubevents._take_waiting()
    assert len(only) == 1
    assert hubevents.deliver_all(behind, only) == 1


def test_on_its_own_nothing_is_kept_for_a_hub(client: TestClient, settings: Settings, person: Any) -> None:
    person("Jane Smith", email="jane@example.com")
    conn = connect(tenancy.places(settings)[0].database_path)
    assert conn.execute("SELECT COUNT(*) FROM hub_events").fetchone()[0] == 0
    conn.close()


def test_every_event_declared_has_a_matching_example() -> None:
    for declared in hubevents.MANIFEST_EVENTS:
        assert set(declared["example"]["person"]) == set(hubevents.PERSON_EXAMPLE)
