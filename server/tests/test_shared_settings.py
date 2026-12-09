"""The business settings shared with StudioHub (shared.py): what the hub sends is used and
read-only behind it; on its own install everything is Contact's, with the last values."""

from __future__ import annotations

import dataclasses
from typing import Any

import pytest
from fastapi.testclient import TestClient

from studioapps import mail
from studioapps.contact import digest, hub, hubmail, tenancy
from studioapps.contact.app import create_app
from studioapps.contact.auth import create_key, parse_scopes
from studioapps.contact.config import Settings
from studioapps.contact.db import connect, now, transaction

from .conftest import login
from .hubkit import API, IDS, person, provision, signed
from .hubkit import _fresh as _fresh
from .hubkit import app as app
from .hubkit import behind as behind

PROFILE = {"business_name": "Acme Bakery Pty Ltd", "trading_name": "Acme Bakery"}
REGIONAL = {"time_zone": "Pacific/Auckland", "currency": "NZD", "week_starts": "sunday", "date_format": "dmy"}
OURS = {"timezone": "Pacific/Auckland", "currency": "NZD", "week_starts": 0, "date_format": "dmy"}


def send(app: TestClient, version: int = 3, through: bool = True, **sections: Any) -> Any:
    body = {"version": version, "settings": sections, "mail_through_hub": through, "change_url": "/business"}
    return app.put("/_studio/accounts/acme/settings", json=body, headers=signed())


def account_db(settings: Settings) -> Any:
    return connect(tenancy.place(settings, IDS["acme"]).database_path)


def test_the_hubs_calls_must_be_signed(app: TestClient) -> None:
    provision(app)
    assert app.get("/_studio/accounts/acme/settings").status_code == 401
    assert app.put("/_studio/accounts/acme/settings", json={"version": 1}).status_code == 401
    assert app.get("/_studio/accounts/zenith/settings", headers=signed()).status_code == 404


def test_the_hubs_settings_are_used_and_read_only(app: TestClient) -> None:
    provision(app)
    sent = send(app, profile=PROFILE, regional=REGIONAL, roles={"names": {"contact": {"member": "Staff"}}}, tax={})
    assert sent.status_code == 200, sent.text
    assert sorted(sent.json()["changed"]) == ["profile", "regional", "roles"]

    me = app.get(f"{API}/auth/status", headers=person()).json()["user"]
    assert me["account"]["name"] == "Acme Bakery"  # no longer its username
    found = app.get(f"{API}/settings", headers=person()).json()
    assert found["general"] == OURS
    assert found["role_names"] == {"owner": "Owner", "user": "Staff"}
    assert set(found["locked"]) == {"account_name", "role_names", *OURS}

    for path, method, body in (
        ("/accounts/current", "PATCH", {"name": "Mine"}),
        ("/settings/general", "PUT", {**OURS, "currency": "USD"}),
        ("/settings/roles", "PUT", {"user": "Crew"}),
    ):
        refused = app.request(method, f"{API}{path}", json=body, headers=person())
        assert refused.status_code == 409, path
        assert refused.json()["type"].endswith("/managed-by-studiohub")
    assert app.put(f"{API}/settings/general", json=OURS, headers=person()).status_code == 200  # nothing changed


def test_a_field_the_hub_leaves_blank_stays_contacts_own(app: TestClient) -> None:
    provision(app)
    send(app, regional={"time_zone": "Australia/Sydney"})
    assert set(app.get(f"{API}/settings", headers=person()).json()["locked"]) == {"timezone", "role_names"}
    body = {**OURS, "timezone": "Australia/Sydney"}
    assert app.put(f"{API}/settings/general", json=body, headers=person()).status_code == 200
    assert app.patch(f"{API}/accounts/current", json={"name": "Mine"}, headers=person()).status_code == 200


def test_invalid_settings_change_nothing(app: TestClient) -> None:
    provision(app)
    assert send(app, profile=PROFILE, regional={"time_zone": "Mars/Olympus"}).status_code == 422
    assert app.get(f"{API}/settings", headers=person()).json()["general"]["timezone"] == "Australia/Perth"
    assert app.get(f"{API}/auth/status", headers=person()).json()["user"]["account"]["name"] == "acme"


def test_one_accounts_settings_stay_its_own(app: TestClient) -> None:
    provision(app)
    provision(app, "zenith")
    send(app, profile=PROFILE, regional=REGIONAL)
    theirs = person("zenith", user="usr_zed", email="zed@example.com")
    assert app.get(f"{API}/settings", headers=theirs).json()["general"]["currency"] == "AUD"
    assert app.get(f"{API}/auth/status", headers=theirs).json()["user"]["account"]["name"] == "zenith"


def test_contacts_own_values_are_offered_once(app: TestClient) -> None:
    provision(app)

    def offered() -> Any:
        return app.get("/_studio/accounts/acme/settings", headers=signed()).json()

    assert offered() == {"settings": {}, "version": None}  # nothing of its own yet
    app.patch(f"{API}/accounts/current", json={"name": "Acme Ltd"}, headers=person())
    app.put(f"{API}/settings/general", json=OURS, headers=person())
    assert offered()["settings"] == {"profile": {"business_name": "Acme Ltd"}, "regional": REGIONAL}
    send(app, version=7, profile=PROFILE, regional=REGIONAL)
    assert offered() == {"settings": {}, "version": 7}  # what came from the hub isn't offered back


def test_settings_are_pulled_with_the_version_last_seen(
    app: TestClient, behind: Settings, monkeypatch: pytest.MonkeyPatch
) -> None:
    provision(app)
    asked: list[str] = []

    def fake(url: str, credential: str = "") -> dict[str, Any]:
        asked.append(url.removeprefix("http://hub:8090/_hub/api/apps/contact/accounts/"))
        if "version=" in url:
            return {"version": 4, "changed": False}
        return {"version": 4, "changed": True, "settings": {"profile": PROFILE}, "mail_through_hub": True}

    monkeypatch.setattr(hub, "_get_json", fake)
    assert hub.pull_settings(behind) == 1
    assert hub.pull_settings(behind) == 0
    assert asked == ["acme/settings", "acme/settings?version=4"]

    def down(url: str, credential: str = "") -> dict[str, Any]:
        raise OSError("no hub")

    monkeypatch.setattr(hub, "_get_json", down)
    assert hub.pull_settings(behind) == 0  # carries on


def _digest_due(app: TestClient, settings: Settings) -> None:
    me = app.get(f"{API}/auth/status", headers=person()).json()["user"]["user"]["id"]
    task = {"title": "Ring Jane", "due_date": "2020-01-01", "assignee_user_id": me}
    assert app.post(f"{API}/tasks", json=task, headers=person()).status_code == 201
    conn = account_db(settings)
    with transaction(conn):
        conn.execute("INSERT INTO digests (user_id, enabled, hour) VALUES (?, 1, 0)", (me,))
    conn.close()


def test_the_digest_goes_through_the_hub(
    app: TestClient, behind: Settings, monkeypatch: pytest.MonkeyPatch, fake_smtp: Any
) -> None:
    """The hub never gives Contact the sending password, so it does the sending."""
    provision(app)
    sending = {"method": "smtp", "from_email": "hello@acme.example", "smtp": {"host": "smtp.acme.example"}}
    send(app, profile=PROFILE, sending=sending)
    view = app.get(f"{API}/settings/smtp", headers=person()).json()["hub"]
    assert view["through_hub"] and view["from_email"] == "hello@acme.example"
    _digest_due(app, behind)
    sent: list[tuple[str, mail.Message]] = []

    class Hub:
        def __init__(self, account: str) -> None:
            self.account = account

        def send(self, message: mail.Message) -> None:
            if not sent:
                sent.append((self.account, message))
                raise mail.MailError("busy")
            sent.append((self.account, message))

    monkeypatch.setattr(digest, "hub_sender", lambda settings, account: Hub(account))
    digest.run(behind)  # the hub was busy: tried again next time
    digest.run(behind)
    digest.run(behind)  # once a day
    assert [(a, m.to) for a, m in sent] == [("acme", "ada@example.com")] * 2
    assert "Today in Acme Bakery" in sent[1][1].subject
    assert fake_smtp.sent == []


def test_the_owner_can_have_contact_send_its_own(app: TestClient, behind: Settings, fake_smtp: Any) -> None:
    provision(app)
    send(app, through=False)
    smtp = {"host": "smtp.x", "username": "u", "password": "secret", "from_email": "crm@acme.example"}
    assert app.put(f"{API}/settings/smtp", json=smtp, headers=person()).status_code == 200
    _digest_due(app, behind)
    digest.run(behind)
    assert [m["To"] for m in fake_smtp.sent] == ["ada@example.com"]


def test_on_its_own_everything_is_editable(client: TestClient) -> None:
    csrf = {"X-CSRF-Token": login(client)}
    assert client.get("/api/v1/settings").json()["locked"] == {}
    assert client.put("/api/v1/settings/general", json=OURS, headers=csrf).json() == OURS
    assert client.put("/api/v1/settings/roles", json={"user": "Staff"}, headers=csrf).status_code == 200
    assert client.get("/api/v1/settings").json()["role_names"] == {"owner": "Owner", "user": "Staff"}
    assert client.put("/api/v1/settings/roles", json={"user": "owner"}, headers=csrf).status_code == 422
    client.put("/api/v1/settings/roles", json={"user": ""}, headers=csrf)
    assert client.get("/api/v1/settings").json()["role_names"]["user"] == "User"
    assert client.patch("/api/v1/accounts/current", json={"name": "New"}, headers=csrf).json()["name"] == "New"
    assert client.get("/api/v1/settings/smtp").json()["hub"]["through_hub"] is False


def test_taken_out_of_the_hub_the_last_values_are_editable(app: TestClient, behind: Settings) -> None:
    """The account's database opened by an install without STUDIO_HUB: the hub's mark is ignored."""
    provision(app)
    send(app, profile=PROFILE, regional=REGIONAL)
    alone = dataclasses.replace(
        behind, hub=False, data_dir=behind.data_dir.parent / "alone", base_path="/", base_url="http://localhost"
    )
    with TestClient(create_app(alone)) as client:
        main = connect(alone.database_path)
        where = alone.place(IDS["acme"])
        source, target = account_db(behind), None
        where.folder.mkdir(parents=True)
        target = connect(where.database_path)
        source.backup(target)
        source.close()
        target.close()
        with transaction(main):
            main.execute("INSERT INTO accounts (id, name, created_at) VALUES (?, 'Acme', ?)", (IDS["acme"], now()))
            key = create_key(main, IDS["acme"], "k", parse_scopes("read write"))
        main.close()
        headers = {"Authorization": f"Bearer {key.token}"}
        found = client.get("/api/v1/settings", headers=headers).json()
        assert found["general"] == OURS and found["locked"] == {}
        body = {**OURS, "currency": "AUD"}
        assert client.put("/api/v1/settings/general", json=body, headers=headers).json()["currency"] == "AUD"


def test_emails_to_clients_go_through_the_hub(app: TestClient, monkeypatch: pytest.MonkeyPatch, fake_smtp: Any) -> None:
    """Nothing to set up: they're from the business, and replies come to whoever sent it."""
    provision(app)
    sent: list[tuple[str, mail.Message]] = []
    down = False

    class Hub:
        def __init__(self, account: str) -> None:
            self.account = account

        def send(self, message: mail.Message) -> None:
            if down:
                raise mail.MailError("Couldn't reach StudioHub")
            sent.append((self.account, message))

    monkeypatch.setattr(hubmail, "hub_sender", lambda settings, account: Hub(account))
    account = app.get(f"{API}/mail-account", headers=person()).json()
    assert account["configured"] and account["through_hub"] and account["from_email"] == "ada@example.com"
    steps = {s["key"]: s["done"] for s in app.get(f"{API}/getting-started", headers=person()).json()["steps"]}
    assert steps["email"]

    jane = {"first_name": "Jane", "emails": [{"email": "jane@example.com"}]}
    jane_id = app.post(f"{API}/people", json=jane, headers=person()).json()["id"]
    email = {"person_id": jane_id, "subject": "Hello {{first_name}}", "body": "From {{my_email}}",
             "cc": ["sam@example.com"]}  # fmt: skip
    done = app.post(f"{API}/emails/send", json=email, headers=person())
    assert done.status_code == 201, done.text
    assert [(a, m.to) for a, m in sent] == [("acme", "jane@example.com"), ("acme", "sam@example.com")]
    message = sent[0][1]
    assert message.subject == "Hello Jane" and message.text.strip() == "From ada@example.com" and message.html
    assert message.reply_to == "ada@example.com" and message.from_email == ""  # the hub fills that in

    down = True
    failed = app.post(f"{API}/emails/send", json=email, headers=person())
    assert failed.status_code == 502 and "StudioHub" in failed.json()["detail"]

    own = {"host": "smtp.x", "username": "ada", "password": "secret", "from_email": "ada@own.example"}
    assert app.put(f"{API}/mail-account", json=own, headers=person()).json()["through_hub"] is False
    assert app.post(f"{API}/emails/send", json=email, headers=person()).status_code == 201
    assert len(fake_smtp.sent) == 1 and len(sent) == 2


def test_without_the_hubs_email_people_set_up_their_own(app: TestClient) -> None:
    provision(app)
    send(app, through=False)
    assert app.get(f"{API}/mail-account", headers=person()).json()["configured"] is False
