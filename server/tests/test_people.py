from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi.testclient import TestClient

Make = Callable[..., dict[str, Any]]


def test_create_and_read(client: TestClient, auth: dict[str, str]) -> None:
    body = {
        "first_name": "Jane",
        "last_name": "Smith",
        "job_title": "Director",
        "emails": [
            {"email": "Jane@Example.com"},
            {"email": "jane.home@example.com", "label": "home", "is_primary": True},
        ],
        "phones": [{"phone": "+61 400 123 456"}],
        "addresses": [{"line1": "1 Hay St", "city": "Perth", "region": "WA", "postcode": "6000", "country": "AU"}],
    }
    r = client.post("/api/v1/people", json=body, headers=auth)
    assert r.status_code == 201, r.text
    p = r.json()
    assert p["name"] == "Jane Smith"
    assert p["primary_email"] == "jane.home@example.com"  # the one marked primary goes first
    assert [e["email"] for e in p["emails"]] == ["jane.home@example.com", "jane@example.com"]
    assert p["primary_phone"] == "+61 400 123 456"
    assert p["addresses"][0]["city"] == "Perth"
    assert client.get(f"/api/v1/people/{p['id']}", headers=auth).json() == p


def test_needs_a_name_or_email(client: TestClient, auth: dict[str, str]) -> None:
    assert client.post("/api/v1/people", json={}, headers=auth).status_code == 422
    r = client.post("/api/v1/people", json={"emails": [{"email": "a@example.com"}]}, headers=auth)
    assert r.status_code == 201 and r.json()["name"] == "a@example.com"


def test_duplicate_email_in_one_person(client: TestClient, auth: dict[str, str]) -> None:
    r = client.post(
        "/api/v1/people",
        json={"first_name": "A", "emails": [{"email": "a@x.com"}, {"email": "A@x.com"}]},
        headers=auth,
    )
    assert r.status_code == 422


def test_update_and_history(client: TestClient, auth: dict[str, str], person: Make) -> None:
    p = person("Jane Smith", email="jane@example.com")
    r = client.patch(
        f"/api/v1/people/{p['id']}",
        json={"job_title": "CEO", "phones": [{"phone": "0400 000 000"}]},
        headers=auth,
    )
    assert r.status_code == 200
    assert r.json()["job_title"] == "CEO" and r.json()["emails"] == p["emails"]
    history = client.get(f"/api/v1/people/{p['id']}/history", headers=auth).json()["data"]
    assert [h["action"] for h in history] == ["updated", "created"]
    assert history[0]["changes"]["job_title"] == ["", "CEO"]
    assert history[0]["user_name"] == "API key “test”"
    # Clearing every name and email is refused.
    bad = client.patch(
        f"/api/v1/people/{p['id']}", json={"first_name": "", "last_name": "", "emails": []}, headers=auth
    )
    assert bad.status_code == 422


def test_delete(client: TestClient, auth: dict[str, str], person: Make) -> None:
    p = person()
    assert client.delete(f"/api/v1/people/{p['id']}", headers=auth).status_code == 204
    assert client.get(f"/api/v1/people/{p['id']}", headers=auth).status_code == 404
    assert client.get("/api/v1/people", headers=auth).json()["data"] == []


def test_list_search_and_paging(client: TestClient, auth: dict[str, str], person: Make) -> None:
    for name in ["Zoe Adams", "amy Brown", "Bob Carter", "Cara Davis", "Dan Evans"]:
        person(name, email=f"{name.split()[0].lower()}@example.com")
    person("Phone Person", phones=[{"phone": "+61 8 9123 4567"}])
    names = [p["name"] for p in client.get("/api/v1/people?limit=50", headers=auth).json()["data"]]
    assert names == ["amy Brown", "Bob Carter", "Cara Davis", "Dan Evans", "Phone Person", "Zoe Adams"]
    seen: list[str] = []
    cursor = None
    while True:
        url = "/api/v1/people?limit=2" + (f"&cursor={cursor}" if cursor else "")
        page = client.get(url, headers=auth).json()
        seen += [p["name"] for p in page["data"]]
        cursor = page["next_cursor"]
        if not cursor:
            break
    assert seen == names
    assert [p["name"] for p in client.get("/api/v1/people?q=carter", headers=auth).json()["data"]] == ["Bob Carter"]
    assert [p["name"] for p in client.get("/api/v1/people?q=dan@", headers=auth).json()["data"]] == ["Dan Evans"]
    assert [p["name"] for p in client.get("/api/v1/people?q=9123 4567", headers=auth).json()["data"]] == [
        "Phone Person"
    ]
    recent = client.get("/api/v1/people?order=recent&limit=1", headers=auth).json()["data"]
    assert recent[0]["name"] == "Phone Person"


def test_idempotent_create(client: TestClient, auth: dict[str, str]) -> None:
    headers = auth | {"Idempotency-Key": "abc"}
    a = client.post("/api/v1/people", json={"first_name": "Once"}, headers=headers)
    b = client.post("/api/v1/people", json={"first_name": "Once"}, headers=headers)
    assert a.json()["id"] == b.json()["id"] and b.headers.get("idempotent-replayed") == "true"
    assert len(client.get("/api/v1/people", headers=auth).json()["data"]) == 1


def test_needs_auth(client: TestClient) -> None:
    assert client.get("/api/v1/people").status_code == 401
