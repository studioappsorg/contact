"""The Demo module's sample business (demo.py): Swan River Yoga, loaded and reset.

`tests/demo/contact-demo.json` is Demo's document for Contact, made with
`studio-demo build --app contact --now 2026-12-12T07:30:00Z` (studioappsorg/demo). Make it again
when the format or the sample business changes."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path
from typing import Any

from fastapi.testclient import TestClient

from studioapps.contact.config import Settings
from studioapps.contact.db import connect

from .hubkit import API, main_db, person, provision, signed
from .hubkit import _fresh as _fresh
from .hubkit import app as app
from .hubkit import behind as behind

DOC: dict[str, Any] = json.loads((Path(__file__).parent / "demo" / "contact-demo.json").read_text())
PEOPLE = {"priya": "usr_priya", "jordan": "usr_jordan"}


def body(**changes: Any) -> dict[str, Any]:
    return {**DOC, "business": {"name": "Swan River Yoga", "currency": "AUD"}, "people": PEOPLE, "refs": {},
            "replace": False, **changes}  # fmt: skip


def account_db(settings: Settings) -> sqlite3.Connection:
    return connect(settings.data_dir / "acme" / "contact" / "contact.db")


def count(conn: sqlite3.Connection, sql: str, *args: Any) -> int:
    return int(conn.execute(sql, args).fetchone()[0])


def test_manifest_says_it_loads_format_1(app: TestClient) -> None:
    assert app.get("/_studio/manifest").json()["demo"] == {"format": 1}


def test_loads_the_sample_business(app: TestClient, behind: Settings) -> None:
    provision(app)
    assert app.get("/_studio/accounts/acme/demo", headers=signed()).json() == {"empty": True, "format": 1}
    r = app.post("/_studio/accounts/acme/demo/load", json=body(), headers=signed())
    assert r.status_code == 200, r.text
    result = r.json()
    records = DOC["records"]
    assert result["counts"]["people"] == len(records["people"])
    assert result["counts"]["activities"] == len(records["activities"])
    assert result["warnings"] == []
    assert result["ids"]["sarah"].startswith("per_")
    assert app.get("/_studio/accounts/acme/demo", headers=signed()).json()["empty"] is False

    conn = account_db(behind)
    try:
        sarah = conn.execute("SELECT * FROM people WHERE id = ?", (result["ids"]["sarah"],)).fetchone()
        assert (sarah["first_name"], sarah["stage_id"], sarah["marketing_consent"]) == (
            "Sarah",
            "stg_client",
            "granted",
        )
        assert sarah["last_activity_at"] is not None
        tags = {
            r[0]
            for r in conn.execute(
                "SELECT t.name FROM entity_tags e JOIN tags t ON t.id = e.tag_id WHERE e.entity_id = ?", (sarah["id"],)
            )
        }
        assert {"member", "intro"} <= tags
        assert count(conn, "SELECT COUNT(*) FROM activities WHERE person_id = ? AND source_app = 'bookings'",
                     sarah["id"]) >= 10  # fmt: skip
        assert count(conn, "SELECT COUNT(*) FROM deals WHERE status = 'won' AND title = 'Workplace yoga, 8 weeks'") == 1
        # Grace's last "We miss you" email waits for review; nothing was sent or told about.
        due = conn.execute(
            "SELECT s.status, s.draft_subject FROM enrolment_steps s JOIN enrolments e ON e.id = s.enrolment_id"
            " WHERE e.person_id = ? ORDER BY s.position DESC LIMIT 1",
            (result["ids"]["grace"],),
        ).fetchone()
        assert (due["status"], due["draft_subject"]) == ("due", "A class on us")
        assert count(conn, "SELECT COUNT(*) FROM hub_events") == 0
        assert count(conn, "SELECT COUNT(*) FROM email_messages") == 0
    finally:
        conn.close()

    # The studio manager is a user here already, and owns what's hers.
    main = main_db(behind)
    try:
        priya = main.execute("SELECT id FROM users WHERE hub_user_id = 'usr_priya'").fetchone()
    finally:
        main.close()
    assert priya is not None
    conn = account_db(behind)
    try:
        assert (
            count(conn, "SELECT COUNT(*) FROM tasks WHERE assignee_user_id = ? AND status = 'open'", priya["id"]) >= 3
        )
    finally:
        conn.close()

    # And it shows in the app like anything else.
    found = app.get(f"{API}/people", params={"q": "whitfield"}, headers=person()).json()["data"]
    assert [p["first_name"] for p in found] == ["Sarah"]


def test_only_into_an_empty_account_unless_replacing(app: TestClient, behind: Settings) -> None:
    provision(app)
    assert app.post("/_studio/accounts/acme/demo/load", json=body(), headers=signed()).status_code == 200
    again = app.post("/_studio/accounts/acme/demo/load", json=body(), headers=signed())
    assert again.status_code == 409
    reset = app.post("/_studio/accounts/acme/demo/load", json=body(replace=True), headers=signed())
    assert reset.status_code == 200, reset.text
    conn = account_db(behind)
    try:
        assert count(conn, "SELECT COUNT(*) FROM people") == len(DOC["records"]["people"])  # replaced, not doubled
        assert count(conn, "SELECT COUNT(*) FROM tags") == count(conn, "SELECT COUNT(DISTINCT name) FROM tags")
        assert count(conn, "SELECT COUNT(*) FROM lifecycle_stages") == 4  # the account's own setup stays
    finally:
        conn.close()


def test_a_real_account_is_refused(app: TestClient) -> None:
    provision(app)
    app.post(f"{API}/people", json={"first_name": "Real", "emails": [{"email": "real@example.com"}]},
             headers=person()).raise_for_status()  # fmt: skip
    assert app.get("/_studio/accounts/acme/demo", headers=signed()).json()["empty"] is False
    assert app.post("/_studio/accounts/acme/demo/load", json=body(), headers=signed()).status_code == 409


def test_needs_the_hubs_signature_and_a_known_format(app: TestClient) -> None:
    provision(app)
    assert app.post("/_studio/accounts/acme/demo/load", json=body()).status_code == 401
    wrong = app.post("/_studio/accounts/acme/demo/load", json=body(format=2), headers=signed())
    assert wrong.status_code == 422
