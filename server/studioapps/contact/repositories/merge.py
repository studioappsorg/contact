"""Finding and merging duplicate people."""

from __future__ import annotations

import sqlite3
from typing import Any

from pydantic import Field

from .. import audit, events
from ..auth import Principal
from ..db import now
from ..errors import ProblemError
from ..schemas import Strict, phone_digits
from . import activities, people


class MergeIn(Strict):
    keep_id: str
    merge_ids: list[str] = Field(min_length=1, max_length=10)
    choose: dict[str, str] = Field(default_factory=dict)
    """Which person each single value comes from, e.g. {"job_title": "per_…"}. Default: the one kept,
    or the first that has a value."""


SINGLE = ("first_name", "last_name", "display_name", "job_title", "timezone", "owner_user_id", "stage_id")


def duplicates(conn: sqlite3.Connection, limit: int = 100) -> list[dict[str, Any]]:
    """Groups of people who share an email address, a phone number, or exactly the same name."""
    groups: list[tuple[str, list[str]]] = []
    seen: set[frozenset[str]] = set()
    queries = (
        (
            "Same email",
            "SELECT e.email AS k, group_concat(DISTINCT e.person_id) AS ids FROM person_emails e"
            " JOIN people p ON p.id = e.person_id WHERE p.deleted_at IS NULL GROUP BY e.email"
            " HAVING COUNT(DISTINCT e.person_id) > 1",
        ),
        (
            "Same phone",
            "SELECT h.digits AS k, group_concat(DISTINCT h.person_id) AS ids FROM person_phones h"
            " JOIN people p ON p.id = h.person_id WHERE p.deleted_at IS NULL AND length(h.digits) >= 6"
            " GROUP BY h.digits HAVING COUNT(DISTINCT h.person_id) > 1",
        ),
        (
            "Same name",
            "SELECT sort_name AS k, group_concat(id) AS ids FROM people WHERE deleted_at IS NULL"
            " AND sort_name != '' AND (first_name != '' OR last_name != '' OR display_name != '')"
            " GROUP BY sort_name HAVING COUNT(*) > 1",
        ),
    )
    for reason, sql in queries:
        for row in conn.execute(sql):
            ids = sorted(row["ids"].split(","))
            key = frozenset(ids)
            if key in seen:
                continue
            seen.add(key)
            groups.append((f"{reason}: {row['k']}", ids))
            if len(groups) >= limit:
                break
    return [{"reason": reason, "people": [people.view(conn, i) for i in ids]} for reason, ids in groups]


def merge(conn: sqlite3.Connection, who: Principal | None, body: MergeIn) -> None:
    ids = [body.keep_id, *[i for i in body.merge_ids if i != body.keep_id]]
    if len(ids) < 2:
        raise ProblemError(422, "nothing-to-merge", "Choose at least two people", None)
    views = {i: people.view(conn, i) for i in ids}
    keep = views[body.keep_id]
    others = [views[i] for i in ids[1:]]

    # Single values: as chosen, else the kept person's, else the first other that has one.
    patch: dict[str, Any] = {}
    for key in SINGLE:
        source = body.choose.get(key)
        if source:
            if source not in views:
                raise ProblemError(422, "bad-choice", "Choose from the people being merged", key)
            value = (
                views[source]["stage"]["id"] if key == "stage_id" and views[source]["stage"] else views[source].get(key)
            )
        else:
            value = keep["stage"]["id"] if key == "stage_id" and keep["stage"] else keep.get(key)
            if not value:
                for o in others:
                    candidate = o["stage"]["id"] if key == "stage_id" and o["stage"] else o.get(key)
                    if candidate:
                        value = candidate
                        break
        patch[key] = value or (None if key in ("owner_user_id", "stage_id") else "")
    notes = [v["notes"] for v in [keep, *others] if v["notes"].strip()]
    patch["notes"] = "\n\n".join(dict.fromkeys(notes))
    emails: dict[str, dict[str, Any]] = {}
    phones: dict[str, dict[str, Any]] = {}
    addresses: list[dict[str, Any]] = []
    for v in [keep, *others]:
        for e in v["emails"]:
            emails.setdefault(e["email"], {"email": e["email"], "label": e["label"], "is_primary": False})
        for p in v["phones"]:
            phones.setdefault(phone_digits(p["phone"]), {"phone": p["phone"], "label": p["label"], "is_primary": False})
        for a in v["addresses"]:
            if a not in addresses:
                addresses.append(a)
    patch["emails"] = list(emails.values())[:20]
    patch["phones"] = list(phones.values())[:20]
    patch["addresses"] = addresses[:10]
    patch["tags"] = sorted({t for v in [keep, *others] for t in v["tags"]})
    fields: dict[str, Any] = {}
    for v in [*reversed(others), keep]:
        fields.update({k: val for k, val in v["fields"].items() if val not in (None, "")})
    patch["fields"] = fields
    links: dict[str, str] = {}
    for v in [*reversed(others), keep]:
        for o in v["organisations"]:
            links[o["id"]] = o["role"] or links.get(o["id"], "")
    patch["organisations"] = [{"organisation_id": k, "role": r} for k, r in links.items()]

    moved = ", ".join(o["name"] for o in others)
    merged_ids = [o["id"] for o in others]
    marks = ",".join("?" * len(merged_ids))
    # Free the merged people's emails and phones first, so the kept person can take them.
    conn.execute(f"DELETE FROM person_emails WHERE person_id IN ({marks})", merged_ids)
    conn.execute(f"DELETE FROM person_phones WHERE person_id IN ({marks})", merged_ids)
    people.update(conn, who, body.keep_id, people.PersonUpdate.model_validate(patch))

    for table, column in (("activities", "person_id"), ("tasks", "person_id"), ("deals", "person_id")):
        conn.execute(f"UPDATE {table} SET {column} = ? WHERE {column} IN ({marks})", [body.keep_id, *merged_ids])
    conn.execute(f"UPDATE consent_history SET person_id = ? WHERE person_id IN ({marks})", [body.keep_id, *merged_ids])
    # Consent: the most careful answer wins.
    rows = conn.execute(
        "SELECT do_not_contact, do_not_email, marketing_consent, last_activity_at FROM people"
        f" WHERE id IN ({marks}, ?)",
        [*merged_ids, body.keep_id],
    ).fetchall()
    dnc = max(r["do_not_contact"] for r in rows)
    dne = max(r["do_not_email"] for r in rows)
    marketing = (
        "withdrawn"
        if any(r["marketing_consent"] == "withdrawn" for r in rows)
        else ("granted" if any(r["marketing_consent"] == "granted" for r in rows) else "unknown")
    )
    last = max((r["last_activity_at"] for r in rows if r["last_activity_at"]), default=None)
    conn.execute(
        "UPDATE people SET do_not_contact = ?, do_not_email = ?, marketing_consent = ?, last_activity_at = ?"
        " WHERE id = ?",
        (dnc, dne, marketing, last, body.keep_id),
    )
    moment = now()
    for o in others:
        conn.execute("UPDATE people SET deleted_at = ?, updated_at = ? WHERE id = ?", (moment, moment, o["id"]))
        conn.execute("DELETE FROM person_organisations WHERE person_id = ?", (o["id"],))
        conn.execute("DELETE FROM entity_tags WHERE entity = 'person' AND entity_id = ?", (o["id"],))
        audit.record(conn, who, "person", o["id"], "merged", {"into": [None, body.keep_id]})
    audit.record(conn, who, "person", body.keep_id, "merged", {"from": [None, merged_ids]})
    activities.system(conn, who, f"Merged with {moved}", person_id=body.keep_id, payload={"merged": merged_ids})
    events.emit(conn, "contact.merged", {"id": body.keep_id, "merged": merged_ids})
