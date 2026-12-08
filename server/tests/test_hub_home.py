"""StudioHub's left panel and search everywhere: each person's own, owners' extras, and only
from the account asked about."""

from __future__ import annotations

from typing import Any

import pytest
from fastapi.testclient import TestClient

from studioapps.contact import tenancy
from studioapps.contact.config import Settings
from studioapps.contact.db import connect, now, transaction

from .hubkit import API, IDS, main_db, person, provision, signed
from .hubkit import _fresh as _fresh
from .hubkit import app as app
from .hubkit import behind as behind

BEN = {"user": "usr_ben", "role": "member", "email": "ben@example.com"}


def attention(app: TestClient, user: str = "usr_ada", role: str = "owner", account: str = "acme") -> dict[str, Any]:
    reply = app.get(f"/_studio/accounts/{account}/attention?user={user}", headers=signed(user=user, role=role))
    assert reply.status_code == 200, reply.text
    return {i["key"]: i for i in reply.json()["items"]}


def search(app: TestClient, q: str, account: str = "acme", limit: int = 8, **claims: str) -> list[dict[str, Any]]:
    claims = claims or {"user": "usr_ada", "role": "owner"}
    reply = app.get(
        f"/_studio/accounts/{account}/search",
        params={"q": q, "user": claims["user"], "limit": limit},
        headers=signed(**claims),
    )
    assert reply.status_code == 200, reply.text
    found: list[dict[str, Any]] = reply.json()["results"]
    return found


def post(app: TestClient, path: str, body: dict[str, Any], **who: str) -> dict[str, Any]:
    made = app.post(f"{API}{path}", json=body, headers=person(**who))
    assert made.status_code in (200, 201), made.text
    result: dict[str, Any] = made.json()
    return result


def test_nothing_to_do(app: TestClient) -> None:
    provision(app)
    assert attention(app) == {}


def test_tasks_are_each_persons_own(app: TestClient) -> None:
    provision(app)
    post(app, "/tasks", {"title": "Late", "due_date": "2020-01-01"})
    post(app, "/tasks", {"title": "Later", "due_date": "2020-01-02"})
    post(app, "/tasks", {"title": "Ben's", "due_date": "2020-01-02"}, **BEN)
    post(app, "/tasks", {"title": "Someday", "due_date": "2999-01-01"})
    found = attention(app)
    assert found == {
        "tasks-overdue": {"key": "tasks-overdue", "text": "2 overdue tasks", "count": 2, "link": "/contact/today",
                          "level": "urgent"}
    }  # fmt: skip
    assert attention(app, "usr_ben", "member")["tasks-overdue"]["text"] == "1 overdue task"


def test_emails_to_check_are_the_senders(app: TestClient, behind: Settings) -> None:
    provision(app)
    me = app.get(f"{API}/auth/status", headers=person()).json()["user"]["user"]["id"]
    _enrol(app, behind, me, "email", "due")
    assert attention(app)["emails-to-check"]["count"] == 1
    app.get(f"{API}/auth/status", headers=person(**BEN))
    assert attention(app, "usr_ben", "member") == {}


def _enrol(app: TestClient, settings: Settings, sender: str, kind: str, status: str, error: str = "") -> None:
    who = post(app, "/people", {"first_name": "Jane", "emails": [{"email": "jane@example.com"}]})
    conn = connect(tenancy.place(settings, IDS["acme"]).database_path)
    with transaction(conn):
        conn.execute("INSERT INTO sequences (id, name, created_at, updated_at) VALUES ('seq_1', 'S', ?, ?)",
                     (now(), now()))  # fmt: skip
        conn.execute("INSERT INTO sequence_steps (id, sequence_id, position, type) VALUES ('sst_1', 'seq_1', 0, ?)",
                     (kind,))  # fmt: skip
        conn.execute("INSERT INTO enrolments (id, sequence_id, person_id, sender_user_id, started_at)"
                     " VALUES ('enr_1', 'seq_1', ?, ?, ?)", (who["id"], sender, now()))  # fmt: skip
        conn.execute("INSERT INTO enrolment_steps (id, enrolment_id, step_id, position, scheduled_at, status, error)"
                     " VALUES ('est_1', 'enr_1', 'sst_1', 0, ?, ?, ?)", (now(), status, error))  # fmt: skip
    conn.close()


@pytest.mark.parametrize(("connected", "error", "shown"), [(False, "", True), (True, "", False), (True, "No", True)])
def test_owners_hear_about_stuck_steps(
    app: TestClient, behind: Settings, connected: bool, error: str, shown: bool
) -> None:
    provision(app)
    if connected:
        body = {"base_url": "https://acme.example/mail", "api_key": "k"}
        assert app.put(f"{API}/integrations/mail", json=body, headers=person()).status_code == 200
    _enrol(app, behind, "usr_x", "series_add", "waiting", error)
    assert ("campaign-series" in attention(app)) is shown
    assert attention(app, "usr_ben", "member") == {}


def test_owners_hear_when_campaign_cant_be_reached(app: TestClient, behind: Settings) -> None:
    provision(app)
    app.put(f"{API}/integrations/mail", json={"base_url": "https://a.example", "api_key": "k"}, headers=person())
    conn = connect(tenancy.place(behind, IDS["acme"]).database_path)
    with transaction(conn):
        conn.execute("UPDATE app_connections SET last_error = 'Campaign didn''t accept the API key.'")
    conn.close()
    found = attention(app)["campaign-connection"]
    assert found["link"] == "/contact/settings/apps" and found["level"] == "urgent"
    assert attention(app, "usr_ben", "member") == {}


def test_search_finds_people_organisations_and_deals(app: TestClient) -> None:
    provision(app)
    for n in range(10):
        post(app, "/people", {"first_name": f"Jane{n}", "last_name": "Baker"})
    org = post(app, "/organisations", {"name": "Baker and Sons"})
    deal = post(app, "/deals", {"title": "Baker refit"})
    found = search(app, "baker")
    assert len(found) == 8 and [r["type"] for r in found[-2:]] == ["organisation", "deal"]
    assert [r["link"] for r in found[-2:]] == [f"/contact/organisations/{org['id']}", f"/contact/deals/{deal['id']}"]
    assert found[0]["title"].startswith("Jane") and found[0]["link"].startswith("/contact/people/per_")
    assert len(search(app, "baker", limit=3)) == 3
    assert search(app, "  ") == [] and search(app, "nobody") == []
    # A member sees all the account's records in Contact, so finds the same.
    assert search(app, "baker", user="usr_ben", role="member") == found


def test_search_stays_in_the_account(app: TestClient) -> None:
    provision(app)
    provision(app, "zenith")
    post(app, "/people", {"first_name": "Jane"})
    assert search(app, "jane", account="zenith") == []


def test_someone_switched_off_finds_nothing(app: TestClient, behind: Settings) -> None:
    provision(app)
    post(app, "/people", {"first_name": "Jane"}, **BEN)
    post(app, "/tasks", {"title": "Late", "due_date": "2020-01-01"}, **BEN)
    assert search(app, "jane", user="usr_ben", role="member")
    main = main_db(behind)
    with transaction(main):
        main.execute("UPDATE users SET active = 0 WHERE hub_user_id = 'usr_ben'")
    main.close()
    assert search(app, "jane", user="usr_ben", role="member") == []
    assert attention(app, "usr_ben", "member") == {}


@pytest.mark.parametrize("what", ["attention", "search"])
def test_the_token_must_name_the_person(app: TestClient, what: str) -> None:
    provision(app)
    path = f"/_studio/accounts/acme/{what}?user=usr_ada&q=x"
    assert app.get(path).status_code == 401
    assert app.get(path, headers=signed()).status_code == 400
    assert app.get(path, headers=signed(user="usr_ben", role="owner")).status_code == 400
