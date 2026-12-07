"""Finding things in Contact: people, organisations, deals and notes.

The search box (`GET /api/v1/search`) and StudioHub's search everywhere (`/_studio/.../search`,
contract 2, design §7.4) both look here. Everyone in an account sees all its records in Contact,
so owners and members find the same things.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from .paging import Page
from .repositories import people
from .repositories.people import display_of


def records(conn: sqlite3.Connection, q: str, limit: int = 6) -> dict[str, list[dict[str, Any]]]:
    term = f"%{q.strip().casefold()}%"
    found_people = people.list_people(conn, Page(cursor=None, limit=limit), q=q)["data"]
    found_orgs = [
        {"id": r["id"], "name": r["name"], "website": r["website"]}
        for r in conn.execute(
            "SELECT id, name, website FROM organisations WHERE deleted_at IS NULL AND (sort_name LIKE ?"
            " OR lower(website) LIKE ? OR lower(email) LIKE ?) ORDER BY sort_name LIMIT ?",
            (term, term, term, limit),
        )
    ]
    found_deals = [
        {"id": r["id"], "title": r["title"], "status": r["status"]}
        for r in conn.execute(
            "SELECT id, title, status FROM deals WHERE deleted_at IS NULL AND lower(title) LIKE ?"
            " ORDER BY status = 'open' DESC, created_at DESC LIMIT ?",
            (term, limit),
        )
    ]
    return {"people": found_people, "organisations": found_orgs, "deals": found_deals}


def notes(conn: sqlite3.Connection, q: str) -> list[dict[str, Any]]:
    term = f"%{q.strip().casefold()}%"
    found = []
    for r in conn.execute(
        "SELECT a.id, a.type, a.subject, a.body, a.occurred_at, a.person_id, a.organisation_id, a.deal_id,"
        " p.first_name, p.last_name, p.display_name FROM activities a LEFT JOIN people p ON p.id = a.person_id"
        " WHERE a.deleted_at IS NULL AND a.type IN ('note', 'call', 'meeting', 'email')"
        " AND (lower(a.subject) LIKE ? OR lower(a.body) LIKE ?) ORDER BY a.occurred_at DESC LIMIT 6",
        (term, term),
    ):
        body = r["body"]
        at = body.casefold().find(q.strip().casefold())
        snippet = body[max(0, at - 40) : at + 80] if at >= 0 else body[:120]
        found.append(
            {
                "id": r["id"],
                "type": r["type"],
                "subject": r["subject"],
                "snippet": snippet.strip(),
                "occurred_at": r["occurred_at"],
                "person_id": r["person_id"],
                "organisation_id": r["organisation_id"],
                "deal_id": r["deal_id"],
                "person_name": display_of(r["first_name"] or "", r["last_name"] or "", r["display_name"] or "")
                if r["person_id"]
                else None,
            }
        )
    return found


def everything(conn: sqlite3.Connection, q: str) -> dict[str, list[dict[str, Any]]]:
    """For the search box in the app bar."""
    return {**records(conn, q), "notes": notes(conn, q)}


def for_hub(conn: sqlite3.Connection, q: str, prefix: str, limit: int = 8) -> list[dict[str, Any]]:
    """The same people, organisations and deals as StudioHub's results. Each kind gets a fair
    share of the list: many matching people don't push out the one matching deal."""
    if not q.strip():
        return []
    found = records(conn, q, limit)
    kinds = [
        [_result("person", p["name"], (p["organisation"] or {}).get("name") or p["primary_email"],
                 f"{prefix}/people/{p['id']}") for p in found["people"]],
        [_result("organisation", o["name"], o["website"], f"{prefix}/organisations/{o['id']}")
         for o in found["organisations"]],
        [_result("deal", d["title"], f"Deal · {d['status']}", f"{prefix}/deals/{d['id']}") for d in found["deals"]],
    ]  # fmt: skip
    chosen = [0, 0, 0]
    while sum(chosen) < limit and any(chosen[i] < len(kinds[i]) for i in range(3)):
        for i in range(3):
            if sum(chosen) < limit and chosen[i] < len(kinds[i]):
                chosen[i] += 1
    return [item for i, kind in enumerate(kinds) for item in kind[: chosen[i]]]


def _result(kind: str, title: str, subtitle: str | None, link: str) -> dict[str, Any]:
    # The design calls it `kind`; the hub reads `type`.
    return {"type": kind, "kind": kind, "title": title, "subtitle": subtitle or "", "link": link}
