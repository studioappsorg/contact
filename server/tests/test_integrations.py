from __future__ import annotations

import hashlib
import hmac
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient

from studioapps.contact import events, integrations
from studioapps.contact.config import Settings
from studioapps.contact.db import connect

from .conftest import default_account, login

Make = Any


def event(client: TestClient, auth: dict[str, str], **body: Any) -> dict[str, Any]:
    r = client.post("/api/v1/events", json=body, headers=auth)
    assert r.status_code == 200, r.text
    result: dict[str, Any] = r.json()
    return result


def test_form_submission_creates_and_dedupes(client: TestClient, auth: dict[str, str]) -> None:
    body = {
        "source_app": "forms",
        "type": "form.submitted",
        "id": "sub_1",
        "title": "Quote request",
        "contact": {"email": "Jane@Example.com", "name": "Jane Smith", "organisation": "Acme", "phone": "0400 1"},
        "body": "Please quote for 20 chairs.",
        "url": "/forms/quote/submissions/1",
        "consent": {"marketing_consent": "granted", "source": "Ticked the box on the quote form"},
    }
    first = event(client, auth, **body)
    assert first["status"] == "ok"
    again = event(client, auth, **body)
    assert again == {"status": "duplicate", "person_id": first["person_id"]}
    p = client.get(f"/api/v1/people/{first['person_id']}", headers=auth).json()
    assert (p["name"], p["source"], p["organisations"][0]["name"]) == ("Jane Smith", "form", "Acme")
    assert p["consent"]["marketing_consent"] == "granted"
    item = client.get(f"/api/v1/people/{p['id']}/timeline?types=external", headers=auth).json()["data"][0]
    assert item["subject"] == "Filled in a form: Quote request" and item["source_app"] == "forms"
    assert item["source_url"] == "/forms/quote/submissions/1" and item["user_name"] == "Forms"
    # A later event from someone known fills blanks but doesn't duplicate them
    event(
        client,
        auth,
        source_app="timekeeper",
        type="booking.created",
        id="bk_1",
        title="Consultation 2pm",
        contact={"email": "jane@example.com", "job_title": "Buyer"},
    )
    p = client.get(f"/api/v1/people/{p['id']}", headers=auth).json()
    assert p["job_title"] == "Buyer"
    assert len(client.get("/api/v1/people", headers=auth).json()["data"]) == 1
    meeting = client.get(f"/api/v1/people/{p['id']}/timeline?types=meeting", headers=auth).json()["data"]
    assert meeting[0]["subject"] == "Booked an appointment: Consultation 2pm"


def test_mail_events_restrict(client: TestClient, auth: dict[str, str], person: Make) -> None:
    p = person("Jane Smith", email="jane@example.com", consent={"marketing_consent": "granted", "source": "Expo"})
    event(
        client,
        auth,
        source_app="mail",
        type="mail.unsubscribed",
        id="u1",
        title="November news",
        contact={"email": "jane@example.com"},
        create_contact=False,
    )
    c = client.get(f"/api/v1/people/{p['id']}/consent", headers=auth).json()
    assert c["do_not_email"] is True and c["marketing_consent"] == "withdrawn"
    assert c["history"][0]["origin"] == "campaign" and "unsubscribed" in c["history"][0]["source"].lower()
    ignored = event(
        client,
        auth,
        source_app="mail",
        type="mail.opened",
        id="o1",
        contact={"email": "nobody@example.com"},
        create_contact=False,
    )
    assert ignored["status"] == "ignored"
    sup = client.get("/api/v1/suppressions", headers=auth).json()["data"]
    assert sup[0]["emails"] == ["jane@example.com"] and sup[0]["do_not_email"] is True


def test_invoice_paid_wins_deal(client: TestClient, auth: dict[str, str], person: Make) -> None:
    p = person("Jane Smith", email="jane@example.com")
    deal = client.post(
        "/api/v1/deals", json={"title": "Chairs", "person_id": p["id"], "value": 4000}, headers=auth
    ).json()
    event(
        client,
        auth,
        source_app="ledger",
        type="ledger.invoice_paid",
        id="inv_9",
        title="INV-0009 $4,000",
        contact={"email": "jane@example.com"},
        deal_id=deal["id"],
        url="/invoices/9",
    )
    assert client.get(f"/api/v1/deals/{deal['id']}", headers=auth).json()["status"] == "won"


def test_rules_tag_stage_and_sequence(client: TestClient, fake_smtp: Any) -> None:
    csrf = {"X-CSRF-Token": login(client)}
    client.put(
        "/api/v1/mail-account",
        json={"host": "smtp.example.com", "username": "me", "password": "secret", "from_email": "gavin@acme.example"},
        headers=csrf,
    )
    seq = client.post("/api/v1/sequences", json={"name": "Quote follow-up"}, headers=csrf).json()
    client.post(
        f"/api/v1/sequences/{seq['id']}/steps",
        json={"type": "task", "task_title": "Call {{first_name}}", "skip_weekends": False},  # not held to Monday
        headers=csrf,
    )
    r = client.post(
        "/api/v1/integration-rules",
        json={
            "source_app": "forms",
            "event_type": "form.submitted",
            "match": "quote",
            "stage_id": "stg_lead",
            "tags": ["quote"],
            "sequence_id": seq["id"],
        },
        headers=csrf,
    )
    assert r.status_code == 201, r.text
    result = client.post(
        "/api/v1/events",
        json={
            "source_app": "forms",
            "type": "form.submitted",
            "id": "s1",
            "title": "Quote request",
            "contact": {"email": "a@example.com", "first_name": "Ann"},
        },
        headers=csrf,
    ).json()
    assert result["sequences_started"] == [seq["id"]]
    p = client.get(f"/api/v1/people/{result['person_id']}").json()
    assert p["stage"]["name"] == "Lead" and p["tags"] == ["quote"]
    assert [t["title"] for t in client.get("/api/v1/tasks").json()["data"]] == ["Call Ann"]
    other = client.post(
        "/api/v1/events",
        json={
            "source_app": "forms",
            "type": "form.submitted",
            "id": "s2",
            "title": "Newsletter signup",
            "contact": {"email": "b@example.com"},
        },
        headers=csrf,
    ).json()
    assert other["sequences_started"] == []


def test_lookup_and_upsert(client: TestClient, auth: dict[str, str]) -> None:
    assert client.get("/api/v1/contacts/lookup?email=x@example.com", headers=auth).status_code == 404
    made = client.post(
        "/api/v1/contacts/upsert",
        json={"contact": {"email": "x@example.com", "name": "Xi Lu"}, "source": "booking", "tags": ["client"]},
        headers=auth,
    ).json()
    found = client.get("/api/v1/contacts/lookup?email=X@example.com", headers=auth).json()
    assert found["id"] == made["id"] and found["tags"] == ["client"] and found["source"] == "booking"


# ---------------------------------------------------------------------------
# Webhooks


def test_webhooks_signed_and_retried(client: TestClient, settings: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    csrf = {"X-CSRF-Token": login(client)}
    received: list[httpx.Request] = []
    fail = {"on": True}

    def handler(request: httpx.Request) -> httpx.Response:
        received.append(request)
        return httpx.Response(500 if fail["on"] else 200)

    monkeypatch.setattr(events, "transport", httpx.MockTransport(handler))
    hook = client.post(
        "/api/v1/webhooks",
        json={"url": "https://hooks.example.com/cs", "events": ["contact.created", "deal.won"]},
        headers=csrf,
    ).json()
    assert hook["secret"].startswith("whsec_")
    assert (
        client.post("/api/v1/webhooks", json={"url": "https://x.example", "events": ["nope"]}, headers=csrf).status_code
        == 422
    )
    client.post("/api/v1/people", json={"first_name": "Jane"}, headers=csrf)
    client.post("/api/v1/organisations", json={"name": "Not sent"}, headers=csrf)
    events.run(settings)
    assert len(received) == 1
    delivery = client.get(f"/api/v1/webhooks/{hook['id']}/deliveries").json()["data"][0]
    assert delivery["status"] == "pending" and delivery["attempts"] == 1 and delivery["last_error"] == "HTTP 500"
    # Make it due again, and let it succeed
    conn = connect(default_account(settings).database_path)
    conn.execute("UPDATE webhook_deliveries SET next_attempt_at = '2000-01-01'")
    conn.commit()
    conn.close()
    fail["on"] = False
    events.run(settings)
    request = received[-1]
    body = request.content
    t, v1 = (part.split("=", 1)[1] for part in request.headers["x-studio-signature"].split(","))
    expected = hmac.new(hook["secret"].encode(), f"{t}.".encode() + body, hashlib.sha256).hexdigest()
    assert v1 == expected and request.headers["x-studio-event"] == "contact.created"
    assert json.loads(body)["data"]["name"] == "Jane"
    assert client.get(f"/api/v1/webhooks/{hook['id']}/deliveries").json()["data"][0]["status"] == "sent"
    ping = client.post(f"/api/v1/webhooks/{hook['id']}/test", headers=csrf).json()
    assert ping["ok"] is True


# ---------------------------------------------------------------------------
# Campaign, for real (its app runs in-process)


class Bridge(httpx.BaseTransport):
    """Hands requests to an app's TestClient (so Contact talks to a real Campaign in-process)."""

    def __init__(self, app_client: TestClient) -> None:
        self.app_client = app_client

    def handle_request(self, request: httpx.Request) -> httpx.Response:
        url = request.url.raw_path.decode()
        r = self.app_client.request(request.method, url, headers=dict(request.headers), content=request.read())
        return httpx.Response(r.status_code, headers=r.headers, content=r.content)


@pytest.fixture
def campaign(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Iterator[tuple[TestClient, dict[str, str], str]]:
    campaign_app = pytest.importorskip("studioapps.campaign.app")
    from studioapps.campaign import tenancy as ms_tenancy
    from studioapps.campaign.auth import create_key, parse_scopes
    from studioapps.campaign.config import Settings as MsSettings
    from studioapps.campaign.db import connect as ms_connect
    from studioapps.campaign.db import transaction as ms_transaction

    ms_settings = MsSettings(data_dir=tmp_path / "campaign")
    with TestClient(campaign_app.create_app(ms_settings)) as ms:
        main = ms_connect(ms_settings.database_path)
        account_id = ms_tenancy.create(ms_settings, main, "Acme mail", None)
        with ms_transaction(main):
            key = create_key(main, account_id, "Contact", parse_scopes("read write"))
        main.close()
        headers = {"Authorization": f"Bearer {key.token}"}
        monkeypatch.setattr(integrations, "transport", Bridge(ms))
        yield ms, headers, key.token


def test_campaign_sync(client: TestClient, campaign: Any) -> None:
    ms, ms_auth, token = campaign
    csrf = {"X-CSRF-Token": login(client)}
    news = ms.post("/api/v1/lists", json={"name": "Newsletter"}, headers=ms_auth).json()
    r = client.put("/api/v1/integrations/mail", json={"base_url": "http://testserver", "api_key": token}, headers=csrf)
    assert r.json()["key_set"] is True
    test = client.post("/api/v1/integrations/mail/test", headers=csrf).json()
    assert test["ok"] is True and test["lists"] == [{"id": news["id"], "name": "Newsletter"}]

    def make(first: str, **extra: Any) -> str:
        body = {"first_name": first, "emails": [{"email": f"{first.lower()}@example.com"}], **extra}
        pid: str = client.post("/api/v1/people", json=body, headers=csrf).json()["id"]
        return pid

    granted = {"marketing_consent": "granted", "source": "Signed up at the counter"}
    ann = make("Ann", tags=["news"], consent=granted)
    bob = make("Bob", tags=["news"])  # no marketing consent: not added
    cara = make("Cara", tags=["news"], consent=granted)
    dan = make("Dan")
    client.post(
        "/api/v1/list-links",
        json={"mail_list_id": news["id"], "mail_list_name": "Newsletter", "tag": "news"},
        headers=csrf,
    )
    # Dan asks not to be emailed here → suppressed in Campaign
    client.put(f"/api/v1/people/{dan}/consent", json={"do_not_email": True, "source": "Phoned"}, headers=csrf)
    result = client.post("/api/v1/integrations/mail/sync", headers=csrf).json()
    assert result["pushed"] == 1 and next(iter(result["lists"].values())) == [2, 0]
    assert ms.get("/api/v1/suppressions/dan@example.com", headers=ms_auth).status_code == 200
    members = ms.get(f"/api/v1/lists/{news['id']}/members", headers=ms_auth).json()["data"]
    assert sorted(m["email"] for m in members) == ["ann@example.com", "cara@example.com"]

    # Ann loses the tag → unsubscribed there. Cara unsubscribes in Campaign → do-not-email here.
    client.patch(f"/api/v1/people/{ann}", json={"tags": []}, headers=csrf)
    cara_ms = next(m for m in members if m["email"] == "cara@example.com")
    ms.post(f"/api/v1/lists/{news['id']}/members/{cara_ms['id']}/unsubscribe", headers=ms_auth)
    # Bob bounces in Campaign (a suppression made there)
    ms.post("/api/v1/suppressions", json={"email": "bob@example.com", "detail": "Mailbox full"}, headers=ms_auth)
    result = client.post("/api/v1/integrations/mail/sync", headers=csrf).json()
    assert result["pulled"] == 2
    statuses = {
        m["email"]: m["status"]
        for m in ms.get(f"/api/v1/lists/{news['id']}/members?status=unsubscribed", headers=ms_auth).json()["data"]
    }
    assert statuses == {"ann@example.com": "unsubscribed", "cara@example.com": "unsubscribed"}
    cara_consent = client.get(f"/api/v1/people/{cara}/consent").json()
    assert cara_consent["do_not_email"] is True and cara_consent["marketing_consent"] == "withdrawn"
    assert cara_consent["history"][0]["origin"] == "campaign"
    assert client.get(f"/api/v1/people/{bob}/consent").json()["do_not_email"] is True
    # Nothing new: a sync changes nothing ("no" already recorded)
    again = client.post("/api/v1/integrations/mail/sync", headers=csrf).json()
    assert again["pulled"] == 0
    # Cara is now do-not-email, so she's taken off the list too (already unsubscribed: fine)
    assert client.get("/api/v1/list-links").json()["data"][0]["members"] == 0
    # Ann's unsubscribe was Contact's doing, not hers: she's still fine to email here
    assert client.get(f"/api/v1/people/{ann}/consent").json()["do_not_email"] is False
    # ...and when she's tagged again she goes back on the list
    client.patch(f"/api/v1/people/{ann}", json={"tags": ["news"]}, headers=csrf)
    client.post("/api/v1/integrations/mail/sync", headers=csrf)
    subscribed = ms.get(f"/api/v1/lists/{news['id']}/members?status=subscribed", headers=ms_auth).json()["data"]
    assert [m["email"] for m in subscribed] == ["ann@example.com"]
    _ = bob


def test_series_step_without_campaign_series(client: TestClient, campaign: Any, fake_smtp: Any) -> None:
    _, _, token = campaign
    csrf = {"X-CSRF-Token": login(client)}
    client.put("/api/v1/integrations/mail", json={"base_url": "http://testserver", "api_key": token}, headers=csrf)
    seq = client.post("/api/v1/sequences", json={"name": "Taster"}, headers=csrf).json()
    client.post(
        f"/api/v1/sequences/{seq['id']}/steps", json={"type": "series_add", "series_id": "ser_taster"}, headers=csrf
    )
    p = client.post(
        "/api/v1/people", json={"first_name": "Ann", "emails": [{"email": "ann@example.com"}]}, headers=csrf
    ).json()
    client.post("/api/v1/enrolments", json={"sequence_id": seq["id"], "person_ids": [p["id"]]}, headers=csrf)
    client.post("/api/v1/integrations/mail/sync", headers=csrf)
    step = client.get(f"/api/v1/enrolments?person_id={p['id']}").json()["data"][0]["steps"][0]
    assert step["status"] == "waiting" and "Series" in step["error"]


# ---------------------------------------------------------------------------
# The website's enquiry form


def test_website_enquiry(client: TestClient, settings: Settings) -> None:
    csrf = {"X-CSRF-Token": login(client)}
    site = client.put(
        "/api/v1/settings/website",
        json={
            "allowed_origins": ["https://mydomain.com/"],
            "enquiry_tags": ["website"],
            "enquiry_stage_id": "stg_lead",
        },
        headers=csrf,
    ).json()
    assert site["allowed_origins"] == ["https://mydomain.com"]
    assert (
        client.put("/api/v1/settings/website", json={"allowed_origins": ["mydomain.com"]}, headers=csrf).status_code
        == 422
    )
    path = site["enquiry_url"].replace("http://localhost:8080", "")
    body = {
        "name": "Jane Smith",
        "email": "jane@example.com",
        "message": "Do you deliver to Fremantle?",
        "marketing_consent": True,
    }
    pre = client.options(path, headers={"Origin": "https://mydomain.com", "Access-Control-Request-Method": "POST"})
    assert pre.status_code == 204 and pre.headers["access-control-allow-origin"] == "https://mydomain.com"
    assert client.post(path, json=body, headers={"Origin": "https://evil.example"}).status_code == 403
    ok = client.post(path, json=body, headers={"Origin": "https://mydomain.com"})
    assert ok.status_code == 200 and ok.headers["access-control-allow-origin"] == "https://mydomain.com"
    trap = client.post(
        path,
        json=body | {"email": "bot@example.com", "website": "http://spam"},
        headers={"Origin": "https://mydomain.com"},
    )
    assert trap.status_code == 200
    people_list = client.get("/api/v1/people").json()["data"]
    assert [p["name"] for p in people_list] == ["Jane Smith"]
    jane = client.get(f"/api/v1/people/{people_list[0]['id']}").json()
    assert (
        jane["tags"] == ["website"]
        and jane["stage"]["name"] == "Lead"
        and jane["consent"]["marketing_consent"] == "granted"
    )
    note = client.get(f"/api/v1/people/{jane['id']}/timeline?types=external").json()["data"][0]
    assert note["body"] == "Do you deliver to Fremantle?" and note["user_name"] == "Website"


def test_webhooks_stay_off_private_networks(client: TestClient, settings: Settings) -> None:
    csrf = {"X-CSRF-Token": login(client)}
    for url in (
        "http://127.0.0.1:8080/x",
        "http://localhost/x",
        "http://169.254.169.254/latest",
        "http://[::1]/x",
        "http://10.0.0.5/x",
        "http://printer.local/x",
    ):
        r = client.post("/api/v1/webhooks", json={"url": url}, headers=csrf)
        assert r.status_code == 422 and r.json()["type"].endswith("private-address"), url
    hook = client.post("/api/v1/webhooks", json={"url": "https://hooks.example/cs"}, headers=csrf).json()
    old = hook["secret"]
    new = client.post(f"/api/v1/webhooks/{hook['id']}/rotate-secret", headers=csrf).json()["secret"]
    assert new.startswith("whsec_") and new != old


def test_api_key_rotation(client: TestClient) -> None:
    csrf = {"X-CSRF-Token": login(client)}
    key = client.post("/api/v1/api-keys", json={"name": "Website", "scopes": ["read"]}, headers=csrf).json()
    assert client.get("/api/v1/people", headers={"Authorization": f"Bearer {key['token']}"}).status_code == 200
    new = client.post(f"/api/v1/api-keys/{key['id']}/rotate", headers=csrf).json()
    assert new["name"] == "Website" and new["scopes"] == ["read"]
    assert client.get("/api/v1/people", headers={"Authorization": f"Bearer {key['token']}"}).status_code == 401
    assert client.get("/api/v1/people", headers={"Authorization": f"Bearer {new['token']}"}).status_code == 200
