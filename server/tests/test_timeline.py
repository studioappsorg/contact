from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi.testclient import TestClient

Make = Callable[..., dict[str, Any]]


def timeline(client: TestClient, auth: dict[str, str], path: str) -> list[dict[str, Any]]:
    data: list[dict[str, Any]] = client.get(path, headers=auth).json()["data"]
    return data


def test_log_and_read(client: TestClient, auth: dict[str, str], person: Make) -> None:
    p = person("Jane Smith")
    r = client.post(
        "/api/v1/activities",
        json={
            "type": "call",
            "subject": "Intro call",
            "body": "Keen on a quote",
            "duration_minutes": 15,
            "direction": "out",
            "person_id": p["id"],
        },
        headers=auth,
    )
    assert r.status_code == 201, r.text
    call = r.json()
    assert call["person"] == {"id": p["id"], "name": "Jane Smith"} and call["editable"] is True
    client.post(
        "/api/v1/activities",
        json={
            "type": "note",
            "body": "Prefers email",
            "person_id": p["id"],
            "occurred_at": "2020-01-01T09:00:00+08:00",
        },
        headers=auth,
    )
    items = timeline(client, auth, f"/api/v1/people/{p['id']}/timeline")
    assert [i["type"] for i in items] == ["call", "system", "note"]  # newest first; the note is back-dated
    assert items[2]["occurred_at"] == "2020-01-01T01:00:00.000Z"
    only = timeline(client, auth, f"/api/v1/people/{p['id']}/timeline?types=note,call")
    assert [i["type"] for i in only] == ["call", "note"]
    summary = client.get("/api/v1/people", headers=auth).json()["data"][0]
    assert summary["id"] == p["id"]


def test_edit_and_delete(client: TestClient, auth: dict[str, str], person: Make) -> None:
    p = person()
    note = client.post("/api/v1/activities", json={"body": "First", "person_id": p["id"]}, headers=auth).json()
    r = client.patch(f"/api/v1/activities/{note['id']}", json={"body": "Changed"}, headers=auth)
    assert r.json()["body"] == "Changed"
    system = timeline(client, auth, f"/api/v1/people/{p['id']}/timeline?types=system")[0]
    assert client.patch(f"/api/v1/activities/{system['id']}", json={"body": "x"}, headers=auth).status_code == 409
    assert client.delete(f"/api/v1/activities/{system['id']}", headers=auth).status_code == 409
    assert client.delete(f"/api/v1/activities/{note['id']}", headers=auth).status_code == 204
    assert client.get(f"/api/v1/activities/{note['id']}", headers=auth).status_code == 404


def test_validation(client: TestClient, auth: dict[str, str], person: Make) -> None:
    p = person()
    assert client.post("/api/v1/activities", json={"body": "Floating"}, headers=auth).status_code == 422
    assert client.post("/api/v1/activities", json={"person_id": p["id"]}, headers=auth).status_code == 422
    r = client.post("/api/v1/activities", json={"body": "x", "person_id": "per_nope"}, headers=auth)
    assert r.status_code == 404
    r = client.post("/api/v1/activities", json={"type": "system", "body": "x", "person_id": p["id"]}, headers=auth)
    assert r.status_code == 422


def test_system_events(client: TestClient, auth: dict[str, str], person: Make) -> None:
    p = person()
    client.patch(f"/api/v1/people/{p['id']}", json={"stage_id": "stg_client"}, headers=auth)
    client.put(f"/api/v1/people/{p['id']}/consent", json={"do_not_email": True, "source": "Asked"}, headers=auth)
    subjects = [i["subject"] for i in timeline(client, auth, f"/api/v1/people/{p['id']}/timeline")]
    assert subjects == [
        "Contact permissions: Do not email on",
        "Stage changed to Client",
        "Added to ClientStudio (manual)",
    ]


def test_organisation_timeline_includes_its_people(client: TestClient, auth: dict[str, str], person: Make) -> None:
    org = client.post("/api/v1/organisations", json={"name": "Acme"}, headers=auth).json()
    p = person("Jane Smith")
    client.post(f"/api/v1/organisations/{org['id']}/people", json={"person_id": p["id"], "role": "CEO"}, headers=auth)
    client.post(
        "/api/v1/activities",
        json={"type": "meeting", "subject": "Site visit", "organisation_id": org["id"]},
        headers=auth,
    )
    client.post("/api/v1/activities", json={"type": "call", "subject": "Chat", "person_id": p["id"]}, headers=auth)
    items = timeline(client, auth, f"/api/v1/organisations/{org['id']}/timeline?types=call,meeting")
    assert [(i["type"], (i["person"] or {}).get("name")) for i in items] == [("call", "Jane Smith"), ("meeting", None)]
    joined = timeline(client, auth, f"/api/v1/people/{p['id']}/timeline?types=system")
    assert joined[0]["subject"] == "Joined Acme as CEO"


def test_timeline_paging(client: TestClient, auth: dict[str, str], person: Make) -> None:
    p = person()
    for i in range(7):
        client.post("/api/v1/activities", json={"body": f"n{i}", "person_id": p["id"]}, headers=auth)
    seen: list[str] = []
    cursor = None
    while True:
        url = f"/api/v1/people/{p['id']}/timeline?types=note&limit=3" + (f"&cursor={cursor}" if cursor else "")
        page = client.get(url, headers=auth).json()
        seen += [x["body"] for x in page["data"]]
        cursor = page["next_cursor"]
        if not cursor:
            break
    assert seen == [f"n{i}" for i in reversed(range(7))]
