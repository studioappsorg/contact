"""StudioHub's automations asking Contact to do things: each once, by the automation's name."""

from __future__ import annotations

import time
from typing import Any

import pytest
from fastapi.testclient import TestClient

from studioapps.contact import hubevents
from studioapps.contact.automation import ACTIONS, MANIFEST_ACTIONS
from studioapps.contact.config import Settings

from .hubkit import API, person, provision, signed
from .hubkit import _fresh as _fresh
from .hubkit import app as app
from .hubkit import behind as behind

SAM = {
    "email": "Sam@Example.com", "name": "Sam Lee", "phone": "+61 400 000 000", "company": "Lee Catering",
    "address": {"line1": "12 Hay St", "city": "Perth", "country": "AU"},
}  # fmt: skip
_keys = iter(range(100_000))


def act(
    app: TestClient, action: str, body: dict[str, Any], key: str = "", status: int = 200, account: str = "acme"
) -> Any:
    headers = {
        **signed(run="run_1", automation="Website sale"),
        "Idempotency-Key": key or f"run_1:{next(_keys)}",
    }
    reply = app.post(f"/_studio/accounts/{account}/actions/{action}", json=body, headers=headers)
    assert reply.status_code == status, reply.text
    return reply.json()


def get(app: TestClient, path: str) -> Any:
    reply = app.get(f"{API}{path}", headers=person())
    assert reply.status_code == 200, reply.text
    return reply.json()


@pytest.fixture(autouse=True)
def _provisioned(app: TestClient) -> None:
    provision(app)


def test_upsert_adds_someone(app: TestClient) -> None:
    made = act(app, "contact.upsert", {**SAM, "tags": ["Customer"], "source": {"app": "timekeeper", "id": "bkg_1",
                                                                            "name": "Massage"},
                                       "consent": {"marketing_consent": "granted"}})  # fmt: skip
    assert made["created"] is True and made["contact_id"].startswith("per_")
    assert made["url"] == f"https://acme.getstudioapps.test/contact/people/{made['contact_id']}"
    p = get(app, f"/people/{made['contact_id']}")
    assert (p["name"], p["primary_email"], p["tags"], p["source"]) == (
        "Sam Lee", "sam@example.com", ["customer"], "booking")  # fmt: skip
    assert p["organisations"][0]["name"] == "Lee Catering" and p["addresses"][0]["line1"] == "12 Hay St"
    assert p["consent"]["marketing_consent"] == "granted"
    timeline = get(app, f"/people/{made['contact_id']}/timeline")["data"]
    assert {a["user_name"] for a in timeline} == {"by automation: Website sale"}
    assert "Came from Timekeeper: Massage" in [a["subject"] for a in timeline]


def test_upsert_fills_in_blanks_and_never_overwrites(app: TestClient) -> None:
    first = act(app, "contact.upsert", {"email": "sam@example.com", "name": "Samuel"})
    again = act(app, "contact.upsert", {**SAM, "tags": ["vip"]})
    assert again == {**first, "created": False}
    p = get(app, f"/people/{first['contact_id']}")
    assert p["first_name"] == "Samuel" and p["primary_phone"] == SAM["phone"] and p["tags"] == ["vip"]
    act(app, "contact.upsert", {"email": "sam@example.com", "phone": "0411 111 111", "tags": ["new"]})
    p = get(app, f"/people/{first['contact_id']}")
    assert p["primary_phone"] == SAM["phone"] and p["tags"] == ["new", "vip"]
    assert len(get(app, "/people")["data"]) == 1


def test_upsert_matches_by_phone_unless_the_emails_differ(app: TestClient) -> None:
    a = act(app, "contact.upsert", {"phone": "0400 000 000", "name": "Sam"})
    b = act(app, "contact.upsert", {"phone": "0400000000", "email": "sam@example.com"})
    assert b["contact_id"] == a["contact_id"]
    assert get(app, f"/people/{a['contact_id']}")["primary_email"] == "sam@example.com"
    partner = act(app, "contact.upsert", {"phone": "0400 000 000", "email": "pat@example.com"})
    assert partner["created"] is True


def test_upsert_by_id_follows_a_merge(app: TestClient) -> None:
    a = act(app, "contact.upsert", {"email": "a@example.com"})["contact_id"]
    b = act(app, "contact.upsert", {"email": "b@example.com"})["contact_id"]
    merged = app.post(f"{API}/people/merge", json={"keep_id": a, "merge_ids": [b]}, headers=person())
    assert merged.status_code == 200, merged.text
    assert act(app, "contact.upsert", {"contact_id": b})["contact_id"] == a
    assert act(app, "contact.find", {"contact_id": b})["contact_id"] == a


def test_blanks_from_empty_placeholders_are_left_out(app: TestClient) -> None:
    made = act(app, "contact.upsert", {**SAM, "phone": None, "company": "", "contact_id": "", "address": None})
    assert get(app, f"/people/{made['contact_id']}")["phones"] == []
    act(app, "contact.upsert", {"email": "", "name": None}, status=422)


def test_find(app: TestClient) -> None:
    made = act(app, "contact.upsert", SAM)
    found = act(app, "contact.find", {"email": "SAM@example.com"})
    assert found["found"] and found["contact_id"] == made["contact_id"] and found["company"] == "Lee Catering"
    assert found["can_email"] is True
    assert act(app, "contact.find", {"email": "no@example.com"}) == {"found": False}
    act(app, "contact.find", {}, status=422)


def test_notes_and_tags(app: TestClient) -> None:
    made = act(app, "contact.upsert", SAM)["contact_id"]
    source = {"app": "timekeeper", "name": "Massage"}
    note = act(app, "note.add", {"contact_id": made, "text": "Booked a massage", "source": source})
    shown = next(a for a in get(app, f"/people/{made}/timeline")["data"] if a["id"] == note["activity_id"])
    assert shown["type"] == "note" and shown["body"] == "Booked a massage"
    assert shown["user_name"] == "by automation: Website sale"
    assert act(app, "tag.add", {"email": "sam@example.com", "tags": ["VIP", "b"]})["tags"] == ["b", "vip"]
    assert act(app, "tag.add", {"contact_id": made, "tags": ["vip"]})["tags"] == ["b", "vip"]
    act(app, "note.add", {"email": "no@example.com", "text": "x"}, status=422)
    act(app, "tag.add", {"contact_id": made, "tags": ["???"]}, status=422)
    act(app, "tag.add", {"contact_id": made, "tags": []}, status=422)


def test_suppress_only_ever_restricts(app: TestClient) -> None:
    made = act(app, "contact.upsert", SAM)["contact_id"]
    assert act(app, "contact.suppress", {"email": "sam@example.com", "reason": "Asked"})["contact_id"] == made
    assert get(app, f"/people/{made}")["consent"]["do_not_email"] is True
    act(app, "contact.upsert", {**SAM, "consent": {"do_not_email": False}})
    assert get(app, f"/people/{made}")["consent"]["do_not_email"] is True
    assert act(app, "contact.suppress", {"email": "no@example.com"}) == {"contact_id": None, "found": False}


def test_a_repeat_changes_nothing(app: TestClient) -> None:
    made = act(app, "contact.upsert", SAM)["contact_id"]
    note = {"contact_id": made, "text": "Once"}
    first = act(app, "note.add", note, key="run_9:1")
    assert act(app, "note.add", note, key="run_9:1") == first
    assert [a["body"] for a in get(app, f"/people/{made}/timeline")["data"]].count("Once") == 1
    act(app, "note.add", {**note, "text": "Other"}, key="run_9:1", status=422)
    # One that failed isn't kept: it works once what was wrong is put right.
    late = {"email": "late@example.com", "text": "Hi"}
    act(app, "note.add", late, key="run_9:2", status=422)
    act(app, "contact.upsert", {"email": "late@example.com"})
    act(app, "note.add", late, key="run_9:2")


def test_events_say_which_run_caused_them(app: TestClient, behind: Settings, monkeypatch: pytest.MonkeyPatch) -> None:
    sent: list[dict[str, Any]] = []
    monkeypatch.setattr(hubevents, "send", lambda settings, body: sent.append(body))
    act(app, "contact.upsert", SAM)
    hubevents.deliver_all(behind)
    assert {e["caused_by"] for e in sent} == {"run_1"}
    assert sent[0]["type"] == "contact.created" and sent[0]["actor"] == {"type": "automation", "name": "Website sale"}
    assert sent[0]["data"]["person"]["company"] == "Lee Catering"  # as they are once it's all done
    app.post(f"{API}/people", json={"first_name": "Jo"}, headers=person())
    hubevents.deliver_all(behind)
    assert sent[-1]["caused_by"] is None


def test_refused(app: TestClient) -> None:
    act(app, "contact.explode", {}, status=404)
    act(app, "contact.upsert", {"email": "not an email"}, status=422)
    act(app, "contact.upsert", {**SAM, "surprise": 1}, status=422)
    path = "/_studio/accounts/acme/actions/contact.upsert"
    assert app.post(path, json=SAM).status_code == 401
    assert app.post(path, json=SAM, headers=signed(run="r")).status_code == 422  # no Idempotency-Key
    act(app, "contact.upsert", SAM, status=404, account="zenith")
    app.post("/_studio/accounts/acme/deprovision", headers=signed())
    act(app, "contact.upsert", SAM, status=403)


def test_each_account_is_its_own(app: TestClient) -> None:
    provision(app, "zenith")
    made = act(app, "contact.upsert", SAM)
    assert act(app, "contact.find", {"contact_id": made["contact_id"]}, account="zenith") == {"found": False}


def test_quick_enough_for_bringing_everyone_in(app: TestClient) -> None:
    """F10 calls contact.upsert once per person from every app: a few thousand calls."""
    started = time.monotonic()
    for n in range(300):
        act(app, "contact.upsert", {**SAM, "email": f"p{n}@example.com", "phone": f"0400 000 {n:03d}"})
    assert time.monotonic() - started < 60


def test_the_manifest_declares_what_there_is() -> None:
    assert [a["id"] for a in MANIFEST_ACTIONS] == list(ACTIONS)
    for declared in MANIFEST_ACTIONS:
        assert set(declared["input"]["properties"]) == set(ACTIONS[declared["id"]][0].model_fields)
