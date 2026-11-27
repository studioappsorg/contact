from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi.testclient import TestClient

Make = Callable[..., dict[str, Any]]


def org(client: TestClient, auth: dict[str, str], name: str = "Acme Pty Ltd", **extra: Any) -> dict[str, Any]:
    r = client.post("/api/v1/organisations", json={"name": name, **extra}, headers=auth)
    assert r.status_code == 201, r.text
    result: dict[str, Any] = r.json()
    return result


def test_organisations_and_people(client: TestClient, auth: dict[str, str], person: Make) -> None:
    acme = org(client, auth, website="acme.example", tags=["Supplier"])
    jane = person("Jane Smith", email="jane@example.com")
    r = client.post(
        f"/api/v1/organisations/{acme['id']}/people", json={"person_id": jane["id"], "role": "Director"}, headers=auth
    )
    assert r.json()["people"][0]["role"] == "Director"
    p = client.get(f"/api/v1/people/{jane['id']}", headers=auth).json()
    assert p["organisations"] == [{"id": acme["id"], "name": "Acme Pty Ltd", "role": "Director"}]
    listed = client.get("/api/v1/organisations", headers=auth).json()["data"]
    assert listed[0]["people"] == 1 and listed[0]["tags"] == ["supplier"]
    # Filter people by organisation
    bob = person("Bob Jones")
    names = [x["name"] for x in client.get(f"/api/v1/people?organisation={acme['id']}", headers=auth).json()["data"]]
    assert names == ["Jane Smith"] and bob["name"] not in names
    # Rename, then unlink, then delete (people stay)
    client.patch(f"/api/v1/organisations/{acme['id']}", json={"name": "Acme Group"}, headers=auth)
    assert client.get(f"/api/v1/people/{jane['id']}", headers=auth).json()["organisations"][0]["name"] == "Acme Group"
    client.delete(f"/api/v1/organisations/{acme['id']}/people/{jane['id']}", headers=auth)
    assert client.get(f"/api/v1/people/{jane['id']}", headers=auth).json()["organisations"] == []
    assert client.delete(f"/api/v1/organisations/{acme['id']}", headers=auth).status_code == 204
    assert client.get(f"/api/v1/people/{jane['id']}", headers=auth).status_code == 200
    hist = client.get(f"/api/v1/organisations/{acme['id']}/history", headers=auth)
    assert hist.status_code == 404  # deleted


def test_person_created_with_organisation_and_stage(client: TestClient, auth: dict[str, str]) -> None:
    acme = org(client, auth)
    r = client.post(
        "/api/v1/people",
        json={
            "first_name": "Ann",
            "stage_id": "stg_lead",
            "tags": ["VIP", " vip "],
            "organisations": [{"organisation_id": acme["id"], "role": "Buyer"}],
        },
        headers=auth,
    )
    assert r.status_code == 201, r.text
    p = r.json()
    assert p["stage"]["name"] == "Lead" and p["tags"] == ["vip"] and p["organisations"][0]["role"] == "Buyer"
    bad = client.post("/api/v1/people", json={"first_name": "X", "stage_id": "stg_nope"}, headers=auth)
    assert bad.status_code == 422


def test_stages(client: TestClient, auth: dict[str, str], person: Make) -> None:
    stages = client.get("/api/v1/stages", headers=auth).json()["data"]
    assert [s["name"] for s in stages] == ["Lead", "Prospect", "Client", "Past client"]
    jane = person("Jane Smith")
    r = client.patch(f"/api/v1/people/{jane['id']}", json={"stage_id": "stg_prospect"}, headers=auth)
    assert r.json()["stage"]["id"] == "stg_prospect"
    hist = client.get(f"/api/v1/people/{jane['id']}/history", headers=auth).json()["data"]
    assert hist[0]["changes"]["stage"][1]["name"] == "Prospect"
    made = client.post("/api/v1/stages", json={"name": "Partner"}, headers=auth).json()["data"]
    partner = next(s for s in made if s["name"] == "Partner")
    moved = client.patch(f"/api/v1/stages/{partner['id']}", json={"position": 0}, headers=auth).json()["data"]
    assert moved[0]["name"] == "Partner"
    assert next(s for s in moved if s["id"] == "stg_prospect")["people"] == 1
    after = client.delete("/api/v1/stages/stg_prospect?move_to=stg_client", headers=auth).json()["data"]
    assert "Prospect" not in [s["name"] for s in after]
    assert client.get(f"/api/v1/people/{jane['id']}", headers=auth).json()["stage"]["id"] == "stg_client"
    names = [p["name"] for p in client.get("/api/v1/people?stage=stg_client", headers=auth).json()["data"]]
    assert names == ["Jane Smith"]
    assert client.get("/api/v1/people?stage=none", headers=auth).json()["data"] == []
    # Clearing the stage
    r = client.patch(f"/api/v1/people/{jane['id']}", json={"stage_id": None}, headers=auth)
    assert r.json()["stage"] is None


def test_tags(client: TestClient, auth: dict[str, str], person: Make) -> None:
    a = person("Ann Lee", tags=["newsletter", "VIP"])
    person("Bob Lee", tags=["vip"])
    tags = {t["name"]: t for t in client.get("/api/v1/tags", headers=auth).json()["data"]}
    assert tags["vip"]["people"] == 2 and tags["newsletter"]["people"] == 1
    names = [p["name"] for p in client.get("/api/v1/people?tag=VIP", headers=auth).json()["data"]]
    assert names == ["Ann Lee", "Bob Lee"]
    # Renaming onto an existing tag merges them
    merged = client.patch(f"/api/v1/tags/{tags['newsletter']['id']}", json={"name": "vip"}, headers=auth).json()["data"]
    assert [t["name"] for t in merged] == ["vip"]
    assert client.get(f"/api/v1/people/{a['id']}", headers=auth).json()["tags"] == ["vip"]
    assert client.post("/api/v1/people", json={"first_name": "Z", "tags": ["!!"]}, headers=auth).status_code == 422


def test_custom_fields(client: TestClient, auth: dict[str, str], person: Make) -> None:
    def field(**body: Any) -> dict[str, Any]:
        r = client.post("/api/v1/fields", json=body, headers=auth)
        assert r.status_code == 201, r.text
        result: dict[str, Any] = r.json()
        return result

    birthday = field(label="Birthday", type="date")
    size = field(label="Team size", type="number")
    source = field(label="Heard about us", type="choice", options=["Google", "Friend"])
    vip = field(label="Newsletter?", type="yesno")
    assert (birthday["key"], size["key"], source["key"], vip["key"]) == (
        "birthday",
        "team_size",
        "heard_about_us",
        "newsletter",
    )
    assert client.post("/api/v1/fields", json={"label": "Pick", "type": "choice"}, headers=auth).status_code == 422
    p = person(
        "Ann Lee",
        fields={"birthday": "1980-02-29", "team_size": "1,200", "heard_about_us": "Friend", "newsletter": "yes"},
    )
    assert p["fields"] == {"birthday": "1980-02-29", "team_size": 1200, "heard_about_us": "Friend", "newsletter": True}
    for bad in ({"birthday": "29/02/1980"}, {"team_size": "lots"}, {"heard_about_us": "TV"}, {"nope": 1}):
        r = client.patch(f"/api/v1/people/{p['id']}", json={"fields": bad}, headers=auth)
        assert r.status_code == 422, bad
    r = client.patch(f"/api/v1/people/{p['id']}", json={"fields": {"team_size": None}}, headers=auth)
    assert "team_size" not in r.json()["fields"] and r.json()["fields"]["birthday"] == "1980-02-29"
    client.patch(f"/api/v1/fields/{birthday['id']}", json={"archived": True}, headers=auth)
    assert "birthday" not in client.get(f"/api/v1/people/{p['id']}", headers=auth).json()["fields"]
    assert len(client.get("/api/v1/fields?entity=person", headers=auth).json()["data"]) == 3
    o = org(client, auth)
    oid = field(entity="organisation", label="ABN", type="text")
    r = client.patch(f"/api/v1/organisations/{o['id']}", json={"fields": {oid["key"]: "12 345 678 901"}}, headers=auth)
    assert r.json()["fields"] == {"abn": "12 345 678 901"}


def test_consent(client: TestClient, auth: dict[str, str], person: Make) -> None:
    p = person("Ann Lee", consent={"marketing_consent": "granted", "source": "Ticked the box at the expo"})
    assert p["consent"]["marketing_consent"] == "granted" and p["consent"]["can_email"] is True
    person("Bob Lee")
    r = client.put(
        f"/api/v1/people/{p['id']}/consent", json={"do_not_email": True, "source": "Asked by phone"}, headers=auth
    )
    assert r.json()["can_email"] is False
    full = client.get(f"/api/v1/people/{p['id']}/consent", headers=auth).json()
    assert [(h["field"], h["value"], h["source"]) for h in full["history"]] == [
        ("do_not_email", "true", "Asked by phone"),
        ("marketing_consent", "granted", "Ticked the box at the expo"),
    ]
    names = lambda f: [x["name"] for x in client.get(f"/api/v1/people?consent={f}", headers=auth).json()["data"]]  # noqa: E731
    assert names("do_not_email") == ["Ann Lee"]
    assert names("can_email") == ["Bob Lee"]
    assert names("granted") == ["Ann Lee"]
    assert client.get("/api/v1/people?consent=bogus", headers=auth).status_code == 422
    # A source is required
    assert (
        client.put(f"/api/v1/people/{p['id']}/consent", json={"do_not_contact": True}, headers=auth).status_code == 422
    )
