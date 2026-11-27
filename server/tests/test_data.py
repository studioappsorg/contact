from __future__ import annotations

import csv
import io
import json
import time
from collections.abc import Callable
from typing import Any

from fastapi.testclient import TestClient

Make = Callable[..., dict[str, Any]]


def upload(client: TestClient, auth: dict[str, str], text: str, name: str = "people.csv") -> dict[str, Any]:
    r = client.post("/api/v1/import", files={"file": (name, text.encode(), "text/csv")}, headers=auth)
    assert r.status_code == 201, r.text
    result: dict[str, Any] = r.json()
    return result


def test_import_guess_preview_and_run(client: TestClient, auth: dict[str, str], person: Make) -> None:
    client.post("/api/v1/fields", json={"label": "Birthday", "type": "date"}, headers=auth)
    existing = person("Jane Smith", email="jane@example.com")
    text = (
        "First Name,Surname,E-mail,Mobile,Company,Tags,Stage,Birthday,Opted in\n"
        "Jane,,jane@example.com,0400 000 001,Acme,vip,Client,1980-01-02,yes\n"
        "Bob,Jones,bob@example.com,,Acme,,Lead,,no\n"
        "Cara,Lee,not-an-email,,,,,,\n"
        ",,,,,,,,\n"
        'Dan,Ng,dan@example.com,,Widgets Co,"a, b",,,\n'
    )
    up = upload(client, auth, text)
    assert up["rows"] == 4
    assert up["mapping"] == {
        "First Name": "first_name",
        "Surname": "last_name",
        "E-mail": "email",
        "Mobile": "phone",
        "Company": "organisation",
        "Tags": "tags",
        "Stage": "stage",
        "Birthday": "field:birthday",
        "Opted in": "",
    }
    mapping = up["mapping"] | {"Opted in": "marketing_consent"}
    dry = client.post(f"/api/v1/import/{up['id']}/run", json={"mapping": mapping, "dry_run": True}, headers=auth).json()
    assert (dry["created"], dry["updated"], dry["dry_run"]) == (2, 1, True)
    assert dry["problems"] == [{"row": 4, "error": "'not-an-email' isn't an email address."}]
    assert len(client.get("/api/v1/people", headers=auth).json()["data"]) == 1  # nothing saved
    res = client.post(
        f"/api/v1/import/{up['id']}/run", json={"mapping": mapping, "tags": ["expo"]}, headers=auth
    ).json()
    assert (res["created"], res["updated"]) == (2, 1)
    assert client.post(f"/api/v1/import/{up['id']}/run", json={"mapping": mapping}, headers=auth).status_code == 409
    jane = client.get(f"/api/v1/people/{existing['id']}", headers=auth).json()
    assert jane["primary_phone"] == "0400 000 001" and jane["stage"]["name"] == "Client"
    assert jane["tags"] == ["expo", "vip"] and jane["fields"] == {"birthday": "1980-01-02"}
    assert jane["organisations"][0]["name"] == "Acme" and jane["consent"]["marketing_consent"] == "granted"
    orgs = {o["name"]: o for o in client.get("/api/v1/organisations", headers=auth).json()["data"]}
    assert orgs["Acme"]["people"] == 2 and "Widgets Co" in orgs  # one Acme, shared
    bob = client.get("/api/v1/people?q=bob", headers=auth).json()["data"][0]
    assert bob["stage"]["name"] == "Lead"
    bob_full = client.get(f"/api/v1/people/{bob['id']}/consent", headers=auth).json()
    assert (
        bob_full["marketing_consent"] == "withdrawn" and bob_full["history"][0]["source"] == "Imported from people.csv"
    )
    dan = client.get("/api/v1/people?q=dan", headers=auth).json()["data"][0]
    assert dan["tags"] == ["a", "b", "expo"]


def test_import_skip_duplicates_and_semicolons(client: TestClient, auth: dict[str, str], person: Make) -> None:
    person("Jane Smith", email="jane@example.com")
    up = upload(client, auth, "name;email\nJane Two;jane@example.com\nZed Zee;zed@example.com\n")
    assert up["mapping"] == {"name": "full_name", "email": "email"}
    res = client.post(
        f"/api/v1/import/{up['id']}/run", json={"mapping": up["mapping"], "on_duplicate": "skip"}, headers=auth
    ).json()
    assert (res["created"], res["skipped"]) == (1, 1)
    zed = client.get("/api/v1/people?q=zed", headers=auth).json()["data"][0]
    assert (zed["first_name"], zed["last_name"]) == ("Zed", "Zee")
    bad = upload(client, auth, "colour\nred\n")
    r = client.post(f"/api/v1/import/{bad['id']}/run", json={"mapping": {"colour": ""}}, headers=auth)
    assert r.status_code == 422


def test_import_5000_rows(client: TestClient, auth: dict[str, str]) -> None:
    rows = "\n".join(f"Person{i},Test,p{i}@example.com,04{i:08d}" for i in range(5000))
    up = upload(client, auth, "first,last,email,phone\n" + rows + "\n")
    started = time.monotonic()
    res = client.post(f"/api/v1/import/{up['id']}/run", json={"mapping": up["mapping"]}, headers=auth).json()
    took = time.monotonic() - started
    assert res["created"] == 5000 and not res["problems"]
    assert took < 60, took
    page = client.get("/api/v1/people?limit=3", headers=auth).json()
    assert page["next_cursor"]


def test_export(client: TestClient, auth: dict[str, str], person: Make) -> None:
    client.post("/api/v1/fields", json={"label": "Shoe size", "type": "number"}, headers=auth)
    person("Jane Smith", email="jane@example.com", tags=["vip"], fields={"shoe_size": 7})
    person("Bob Jones", email="bob@example.com")
    r = client.get("/api/v1/export/people.csv?tag=vip", headers=auth)
    assert r.headers["content-type"].startswith("text/csv")
    rows = list(csv.DictReader(io.StringIO(r.text.lstrip("﻿"))))
    assert len(rows) == 1 and rows[0]["email"] == "jane@example.com" and rows[0]["Shoe size"] == "7"
    assert rows[0]["tags"] == "vip"
    everyone = list(csv.DictReader(io.StringIO(client.get("/api/v1/export/people.csv", headers=auth).text.lstrip("﻿"))))
    assert len(everyone) == 2
    client.post("/api/v1/deals", json={"title": "Site", "value": 10}, headers=auth)
    deals = list(csv.DictReader(io.StringIO(client.get("/api/v1/export/deals.csv", headers=auth).text.lstrip("﻿"))))
    assert deals[0]["value"] == "10.00"


def test_duplicates_and_merge(client: TestClient, auth: dict[str, str], person: Make) -> None:
    a = person("Jane Smith", email="jane@example.com", tags=["vip"], job_title="CEO")
    b = person("Jane Smith", email="jsmith@work.example", phones=[{"phone": "0400 111 222"}], tags=["expo"])
    c = person("J Smith", emails=[{"email": "jane@example.com"}, {"email": "j@other.example"}])
    person("Someone Else", email="else@example.com")
    client.post("/api/v1/activities", json={"body": "Note on B", "person_id": b["id"]}, headers=auth)
    client.post("/api/v1/tasks", json={"title": "Call C", "person_id": c["id"]}, headers=auth)
    client.put(f"/api/v1/people/{c['id']}/consent", json={"do_not_email": True, "source": "Asked"}, headers=auth)
    groups = client.get("/api/v1/duplicates", headers=auth).json()["data"]
    reasons = sorted(g["reason"] for g in groups)
    assert reasons == ["Same email: jane@example.com", "Same name: jane smith"]
    merged = client.post(
        "/api/v1/people/merge", json={"keep_id": a["id"], "merge_ids": [b["id"], c["id"]]}, headers=auth
    ).json()
    assert sorted(e["email"] for e in merged["emails"]) == [
        "j@other.example",
        "jane@example.com",
        "jsmith@work.example",
    ]
    assert merged["primary_email"] == "jane@example.com" and merged["primary_phone"] == "0400 111 222"
    assert merged["tags"] == ["expo", "vip"] and merged["job_title"] == "CEO"
    assert merged["consent"]["do_not_email"] is True
    assert client.get(f"/api/v1/people/{b['id']}", headers=auth).status_code == 404
    timeline = client.get(f"/api/v1/people/{a['id']}/timeline", headers=auth).json()["data"]
    assert "Note on B" in [t["body"] for t in timeline] and timeline[0]["subject"].startswith("Merged with")
    assert [t["title"] for t in client.get(f"/api/v1/tasks?person_id={a['id']}", headers=auth).json()["data"]] == [
        "Call C"
    ]
    assert client.get("/api/v1/duplicates", headers=auth).json()["data"] == []


def test_search(client: TestClient, auth: dict[str, str], person: Make) -> None:
    p = person("Jane Smith", email="jane@example.com")
    client.post("/api/v1/organisations", json={"name": "Smithfield Bakery"}, headers=auth)
    client.post("/api/v1/deals", json={"title": "Smith website"}, headers=auth)
    client.post(
        "/api/v1/activities", json={"body": "Mr Smithers called about the invoice", "person_id": p["id"]}, headers=auth
    )
    r = client.get("/api/v1/search?q=smith", headers=auth).json()
    assert [x["name"] for x in r["people"]] == ["Jane Smith"]
    assert [x["name"] for x in r["organisations"]] == ["Smithfield Bakery"]
    assert [x["title"] for x in r["deals"]] == ["Smith website"]
    assert r["notes"][0]["person_name"] == "Jane Smith" and "Smithers" in r["notes"][0]["snippet"]


def test_rules_and_saved_filters(client: TestClient, auth: dict[str, str], person: Make) -> None:
    client.post("/api/v1/fields", json={"label": "Team size", "type": "number"}, headers=auth)
    old_lead = person(
        "Old Lead", stage_id="stg_lead", fields={"team_size": 50}, addresses=[{"city": "Perth", "region": "WA"}]
    )
    fresh = person("Fresh Lead", stage_id="stg_lead", fields={"team_size": 5})
    client.post("/api/v1/activities", json={"body": "hi", "person_id": fresh["id"]}, headers=auth)
    person("A Client", stage_id="stg_client", addresses=[{"city": "Sydney", "region": "NSW"}])

    def names(definition: dict[str, Any]) -> list[str]:
        r = client.get("/api/v1/people", params={"rules": json.dumps(definition)}, headers=auth)
        assert r.status_code == 200, r.text
        return [p["name"] for p in r.json()["data"]]

    stale = {
        "match": "all",
        "rules": [
            {"field": "stage", "op": "is", "value": "stg_lead"},
            {"field": "last_activity_at", "op": "older_than_days", "value": 14},
        ],
    }
    assert names(stale) == ["Old Lead"]
    assert names({"rules": [{"field": "region", "op": "is", "value": "wa"}]}) == ["Old Lead"]
    assert names({"rules": [{"field": "field:team_size", "op": "gt", "value": 10}]}) == ["Old Lead"]
    either = {
        "match": "any",
        "rules": [
            {"field": "city", "op": "contains", "value": "syd"},
            {"field": "field:team_size", "op": "lt", "value": 10},
        ],
    }
    assert names(either) == ["A Client", "Fresh Lead"]
    assert names({"rules": [{"field": "stage", "op": "not_is", "value": "stg_lead"}]}) == ["A Client"]
    bad = client.get(
        "/api/v1/people", params={"rules": json.dumps({"rules": [{"field": "nope", "op": "is"}]})}, headers=auth
    )
    assert bad.status_code == 422
    saved = client.post("/api/v1/filters", json={"name": "Leads gone quiet", "definition": stale}, headers=auth).json()
    assert client.get("/api/v1/filters", headers=auth).json()["data"][0]["name"] == "Leads gone quiet"
    assert client.delete(f"/api/v1/filters/{saved['id']}", headers=auth).status_code == 204
    _ = old_lead
