from __future__ import annotations

from collections.abc import Callable
from typing import Any

from fastapi.testclient import TestClient

Make = Callable[..., dict[str, Any]]


def deal(client: TestClient, auth: dict[str, str], **body: Any) -> dict[str, Any]:
    r = client.post("/api/v1/deals", json={"title": "Website", **body}, headers=auth)
    assert r.status_code == 201, r.text
    result: dict[str, Any] = r.json()
    return result


def test_create_defaults(client: TestClient, auth: dict[str, str], person: Make) -> None:
    p = person("Jane Smith")
    d = deal(client, auth, value="12500.5", person_id=p["id"], expected_close="2027-01-31")
    assert d["value"] == 12500.5 and d["currency"] == "AUD" and d["stage"]["name"] == "Qualified"
    assert d["status"] == "open" and d["person"]["name"] == "Jane Smith"
    assert (
        client.post("/api/v1/deals", json={"title": "x", "expected_close": "31/1/2027"}, headers=auth).status_code
        == 422
    )
    assert client.post("/api/v1/deals", json={"title": "x", "value": -1}, headers=auth).status_code == 422
    assert client.post("/api/v1/deals", json={"title": "x", "stage_id": "pst_won"}, headers=auth).status_code == 422
    timeline = client.get(f"/api/v1/people/{p['id']}/timeline?types=system", headers=auth).json()["data"]
    assert timeline[0]["subject"] == "Deal started: Website" and timeline[0]["deal"]["title"] == "Website"


def test_board_and_moves(client: TestClient, auth: dict[str, str]) -> None:
    a = deal(client, auth, title="A", value=100)
    b = deal(client, auth, title="B", value=200)
    c = deal(client, auth, title="C", value=50, stage_id="pst_proposal")
    board = client.get("/api/v1/deals/board", headers=auth).json()["data"]
    cols = {s["name"]: s for s in board}
    assert [d["title"] for d in cols["Qualified"]["deals"]] == ["A", "B"] and cols["Qualified"]["total"] == 300
    # Move B above A
    client.post(f"/api/v1/deals/{b['id']}/move", json={"stage_id": "pst_qualified", "before_id": a["id"]}, headers=auth)
    cols = {s["name"]: s for s in client.get("/api/v1/deals/board", headers=auth).json()["data"]}
    assert [d["title"] for d in cols["Qualified"]["deals"]] == ["B", "A"]
    # Move A to Proposal, to the bottom
    client.post(f"/api/v1/deals/{a['id']}/move", json={"stage_id": "pst_proposal"}, headers=auth)
    cols = {s["name"]: s for s in client.get("/api/v1/deals/board", headers=auth).json()["data"]}
    assert [d["title"] for d in cols["Proposal sent"]["deals"]] == ["C", "A"]
    # Lost needs a reason
    r = client.post(f"/api/v1/deals/{c['id']}/move", json={"stage_id": "pst_lost"}, headers=auth)
    assert r.status_code == 422
    r = client.post(
        f"/api/v1/deals/{c['id']}/move", json={"stage_id": "pst_lost", "lost_reason": "Price"}, headers=auth
    )
    assert r.json()["status"] == "lost" and r.json()["lost_reason"] == "Price" and r.json()["closed_at"]
    won = client.post(f"/api/v1/deals/{a['id']}/won", headers=auth).json()
    assert won["status"] == "won" and won["stage"]["kind"] == "won"
    cols = {s["name"]: s for s in client.get("/api/v1/deals/board", headers=auth).json()["data"]}
    assert cols["Won"]["count"] == 1 and cols["Lost"]["count"] == 1
    reopened = client.post(f"/api/v1/deals/{a['id']}/reopen", headers=auth).json()
    assert reopened["status"] == "open" and reopened["closed_at"] is None and reopened["stage"]["name"] == "Negotiation"
    subjects = [e["subject"] for e in client.get(f"/api/v1/deals/{a['id']}/timeline", headers=auth).json()["data"]]
    assert subjects[:3] == ["Deal reopened: A", "Deal won: A", "Deal moved to Proposal sent: A"]


def test_lists_and_contacts(client: TestClient, auth: dict[str, str], person: Make) -> None:
    org = client.post("/api/v1/organisations", json={"name": "Acme"}, headers=auth).json()
    p = person("Jane Smith")
    client.post(f"/api/v1/organisations/{org['id']}/people", json={"person_id": p["id"]}, headers=auth)
    deal(client, auth, title="Hers", person_id=p["id"])
    deal(client, auth, title="Org's", organisation_id=org["id"])
    lost = deal(client, auth, title="Gone")
    client.post(f"/api/v1/deals/{lost['id']}/lost", json={"reason": "Timing"}, headers=auth)
    open_titles = [d["title"] for d in client.get("/api/v1/deals", headers=auth).json()["data"]]
    assert open_titles == ["Org's", "Hers"]
    assert [d["title"] for d in client.get("/api/v1/deals?status=lost", headers=auth).json()["data"]] == ["Gone"]
    assert [d["title"] for d in client.get(f"/api/v1/people/{p['id']}/deals", headers=auth).json()["data"]] == ["Hers"]
    org_deals = [
        d["title"] for d in client.get(f"/api/v1/organisations/{org['id']}/deals", headers=auth).json()["data"]
    ]
    assert sorted(org_deals) == ["Hers", "Org's"]
    assert [d["title"] for d in client.get("/api/v1/deals?q=her", headers=auth).json()["data"]] == ["Hers"]


def test_update_and_delete(client: TestClient, auth: dict[str, str]) -> None:
    d = deal(client, auth)
    r = client.patch(
        f"/api/v1/deals/{d['id']}", json={"value": 999.99, "currency": "nzd", "title": "Site"}, headers=auth
    )
    assert r.json()["value"] == 999.99 and r.json()["currency"] == "NZD" and r.json()["title"] == "Site"
    hist = client.get(f"/api/v1/deals/{d['id']}/history", headers=auth).json()["data"]
    assert hist[0]["changes"]["value_cents"] == [0, 99999]
    assert client.delete(f"/api/v1/deals/{d['id']}", headers=auth).status_code == 204
    assert client.get(f"/api/v1/deals/{d['id']}", headers=auth).status_code == 404


def test_pipeline_stages(client: TestClient, auth: dict[str, str]) -> None:
    stages = client.get("/api/v1/pipeline", headers=auth).json()
    assert [s["name"] for s in stages["data"]] == ["Qualified", "Proposal sent", "Negotiation", "Won", "Lost"]
    assert len(stages["lost_reasons"]) == 5
    made = client.post("/api/v1/pipeline/stages", json={"name": "Demo", "probability": 30}, headers=auth).json()["data"]
    demo = next(s for s in made if s["name"] == "Demo")
    assert [s["name"] for s in made][-3:] == ["Demo", "Won", "Lost"]
    moved = client.patch(f"/api/v1/pipeline/stages/{demo['id']}", json={"position": 1}, headers=auth).json()["data"]
    assert [s["name"] for s in moved][:2] == ["Qualified", "Demo"]
    assert client.patch("/api/v1/pipeline/stages/pst_won", json={"position": 0}, headers=auth).status_code == 422
    assert client.delete("/api/v1/pipeline/stages/pst_lost", headers=auth).status_code == 422
    d = deal(client, auth, stage_id=demo["id"])
    assert client.delete(f"/api/v1/pipeline/stages/{demo['id']}", headers=auth).status_code == 422
    after = client.delete(f"/api/v1/pipeline/stages/{demo['id']}?move_to=pst_qualified", headers=auth).json()["data"]
    assert "Demo" not in [s["name"] for s in after]
    assert client.get(f"/api/v1/deals/{d['id']}", headers=auth).json()["stage"]["id"] == "pst_qualified"


def test_deal_tasks_and_activities(client: TestClient, auth: dict[str, str]) -> None:
    d = deal(client, auth)
    t = client.post("/api/v1/tasks", json={"title": "Send proposal", "deal_id": d["id"]}, headers=auth).json()
    assert t["deal"]["title"] == "Website"
    client.post("/api/v1/activities", json={"type": "note", "body": "Budget is firm", "deal_id": d["id"]}, headers=auth)
    notes = client.get(f"/api/v1/deals/{d['id']}/timeline?types=note", headers=auth).json()["data"]
    assert notes[0]["body"] == "Budget is firm"
    assert client.post("/api/v1/tasks", json={"title": "x", "deal_id": "del_nope"}, headers=auth).status_code == 404
