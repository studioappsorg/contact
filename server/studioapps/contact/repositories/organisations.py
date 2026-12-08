"""Organisations: the businesses and groups people belong to."""

from __future__ import annotations

import sqlite3
from typing import Any, Literal

from pydantic import Field

from .. import audit
from ..auth import Principal
from ..db import now
from ..errors import ProblemError, not_found
from ..ids import new_id
from ..paging import Page, after_clause
from ..schemas import Long, Short, Strict, normalise_email
from . import model
from .people import AddressIn, addresses_of, display_of, write_addresses


class OrganisationCreate(Strict):
    name: Short = Field(min_length=1)
    website: Short = ""
    phone: Short = ""
    email: Short = ""
    notes: Long = ""
    owner_user_id: str | None = None
    source: Literal["manual", "import", "form", "booking", "api", "email", "ledger", "mail"] = "manual"
    addresses: list[AddressIn] = Field(default_factory=list, max_length=10)
    tags: list[str] = Field(default_factory=list, max_length=50)
    fields: dict[str, Any] = Field(default_factory=dict)


class OrganisationUpdate(Strict):
    name: Short | None = Field(default=None, min_length=1)
    website: Short | None = None
    phone: Short | None = None
    email: Short | None = None
    notes: Long | None = None
    owner_user_id: str | None = None
    addresses: list[AddressIn] | None = Field(default=None, max_length=10)
    tags: list[str] | None = Field(default=None, max_length=50)
    fields: dict[str, Any] | None = None


class MemberIn(Strict):
    person_id: str
    role: Short = ""


SCALARS = ("name", "website", "phone", "email", "notes", "owner_user_id")


def _row(conn: sqlite3.Connection, org_id: str) -> sqlite3.Row:
    row: sqlite3.Row | None = conn.execute(
        "SELECT * FROM organisations WHERE id = ? AND deleted_at IS NULL", (org_id,)
    ).fetchone()
    if row is None:
        raise not_found("Organisation", org_id)
    return row


def exists(conn: sqlite3.Connection, org_id: str) -> None:
    _row(conn, org_id)


def members(conn: sqlite3.Connection, org_id: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT p.id, p.first_name, p.last_name, p.display_name, p.job_title, po.role,"
        " (SELECT email FROM person_emails e WHERE e.person_id = p.id ORDER BY position LIMIT 1) AS email,"
        " (SELECT phone FROM person_phones h WHERE h.person_id = p.id ORDER BY position LIMIT 1) AS phone"
        " FROM person_organisations po JOIN people p ON p.id = po.person_id"
        " WHERE po.organisation_id = ? AND p.deleted_at IS NULL ORDER BY p.sort_name",
        (org_id,),
    ).fetchall()
    return [
        {
            "id": r["id"],
            "name": display_of(r["first_name"], r["last_name"], r["display_name"], r["email"]),
            "job_title": r["job_title"],
            "role": r["role"],
            "primary_email": r["email"],
            "primary_phone": r["phone"],
        }
        for r in rows
    ]


EXTENSIONS: list[Any] = []


def view(conn: sqlite3.Connection, org_id: str) -> dict[str, Any]:
    row = _row(conn, org_id)
    result: dict[str, Any] = {
        "id": row["id"],
        **{k: row[k] for k in SCALARS},
        "source": row["source"],
        "addresses": addresses_of(conn, "organisation", org_id),
        "tags": model.tag_names(conn, "organisation", org_id),
        "fields": model.field_values(conn, "organisation", org_id),
        "people": members(conn, org_id),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }
    for extend in EXTENSIONS:
        extend(conn, org_id, result)
    return result


def summary(conn: sqlite3.Connection, org_id: str) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM organisations WHERE id = ?", (org_id,)).fetchone()
    people_count = conn.execute(
        "SELECT COUNT(*) FROM person_organisations po JOIN people p ON p.id = po.person_id"
        " WHERE po.organisation_id = ? AND p.deleted_at IS NULL",
        (org_id,),
    ).fetchone()[0]
    return {
        "id": row["id"],
        "name": row["name"],
        "website": row["website"],
        "phone": row["phone"],
        "email": row["email"],
        "owner_user_id": row["owner_user_id"],
        "people": people_count,
        "tags": model.tag_names(conn, "organisation", org_id),
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def create(conn: sqlite3.Connection, who: Principal | None, body: OrganisationCreate) -> str:
    org_id = new_id("organisation")
    moment = now()
    conn.execute(
        "INSERT INTO organisations (id, name, website, phone, email, notes, owner_user_id, source, sort_name,"
        " created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            org_id,
            body.name,
            body.website,
            body.phone,
            normalise_email(body.email) if body.email else "",
            body.notes,
            body.owner_user_id,
            body.source,
            body.name.casefold(),
            moment,
            moment,
        ),
    )
    write_addresses(conn, "organisation", org_id, body.addresses)
    model.set_tags(conn, "organisation", org_id, body.tags)
    model.set_field_values(conn, "organisation", org_id, body.fields)
    audit.record(conn, who, "organisation", org_id, "created", {"name": [None, body.name]})
    from . import activities

    activities.system(conn, who, f"Added to Contact ({body.source})", organisation_id=org_id)
    return org_id


def update(conn: sqlite3.Connection, who: Principal | None, org_id: str, body: OrganisationUpdate) -> None:
    before = view(conn, org_id)
    sent = body.model_dump(exclude_unset=True)
    scalars = {k: v if k == "owner_user_id" else (v or "") for k, v in sent.items() if k in SCALARS}
    if "name" in scalars and not scalars["name"]:
        raise ProblemError(422, "name-required", "An organisation needs a name", None)
    if scalars.get("email"):
        scalars["email"] = normalise_email(scalars["email"])
    if scalars:
        sets = ", ".join(f"{k} = ?" for k in scalars)
        conn.execute(f"UPDATE organisations SET {sets} WHERE id = ?", (*scalars.values(), org_id))
    if "name" in scalars:
        conn.execute("UPDATE organisations SET sort_name = ? WHERE id = ?", (scalars["name"].casefold(), org_id))
    if body.addresses is not None:
        write_addresses(conn, "organisation", org_id, body.addresses)
    if body.tags is not None:
        model.set_tags(conn, "organisation", org_id, body.tags)
    if body.fields is not None:
        model.set_field_values(conn, "organisation", org_id, body.fields)
    after = view(conn, org_id)
    keys = [k for k in sent if k in after]
    changes = audit.diff({k: before[k] for k in keys}, {k: after[k] for k in keys})
    if changes:
        conn.execute("UPDATE organisations SET updated_at = ? WHERE id = ?", (now(), org_id))
        audit.record(conn, who, "organisation", org_id, "updated", changes)


def delete(conn: sqlite3.Connection, who: Principal | None, org_id: str) -> None:
    name = _row(conn, org_id)["name"]
    conn.execute("UPDATE organisations SET deleted_at = ?, updated_at = ? WHERE id = ?", (now(), now(), org_id))
    conn.execute("DELETE FROM person_organisations WHERE organisation_id = ?", (org_id,))
    audit.record(conn, who, "organisation", org_id, "deleted", {"name": [name, None]})


def link(conn: sqlite3.Connection, who: Principal | None, org_id: str, person_id: str, role: str) -> None:
    _row(conn, org_id)
    from .people import exists as person_exists

    person_exists(conn, person_id)
    conn.execute(
        "INSERT INTO person_organisations (person_id, organisation_id, role, created_at) VALUES (?, ?, ?, ?)"
        " ON CONFLICT (person_id, organisation_id) DO UPDATE SET role = excluded.role",
        (person_id, org_id, role, now()),
    )
    audit.record(conn, who, "organisation", org_id, "linked", {"person": [None, person_id], "role": [None, role]})
    from . import activities

    name = _row(conn, org_id)["name"]
    activities.system(
        conn, who, f"Joined {name}" + (f" as {role}" if role else ""), person_id=person_id, organisation_id=org_id
    )


def unlink(conn: sqlite3.Connection, who: Principal | None, org_id: str, person_id: str) -> None:
    done = conn.execute(
        "DELETE FROM person_organisations WHERE organisation_id = ? AND person_id = ?", (org_id, person_id)
    ).rowcount
    if not done:
        raise not_found("Link", f"{org_id}/{person_id}")
    audit.record(conn, who, "organisation", org_id, "unlinked", {"person": [person_id, None]})


def of_person(conn: sqlite3.Connection, person_id: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT o.id, o.name, po.role FROM person_organisations po JOIN organisations o ON o.id = po.organisation_id"
        " WHERE po.person_id = ? AND o.deleted_at IS NULL ORDER BY po.created_at",
        (person_id,),
    ).fetchall()
    return [dict(r) for r in rows]


def set_person_organisations(conn: sqlite3.Connection, person_id: str, links: list[model.OrgLink]) -> None:
    for item in links:
        _row(conn, item.organisation_id)
    conn.execute("DELETE FROM person_organisations WHERE person_id = ?", (person_id,))
    for item in links:
        conn.execute(
            "INSERT OR REPLACE INTO person_organisations (person_id, organisation_id, role, created_at)"
            " VALUES (?, ?, ?, ?)",
            (person_id, item.organisation_id, item.role, now()),
        )


def find_by_name(conn: sqlite3.Connection, name: str) -> str | None:
    row = conn.execute(
        "SELECT id FROM organisations WHERE sort_name = ? AND deleted_at IS NULL ORDER BY created_at LIMIT 1",
        (name.strip().casefold(),),
    ).fetchone()
    return row["id"] if row else None


FILTERS: dict[str, Any] = {}


def list_organisations(
    conn: sqlite3.Connection,
    page: Page,
    *,
    q: str = "",
    owner: str | None = None,
    order: str = "name",
    filters: dict[str, str] | None = None,
) -> dict[str, Any]:
    where = "o.deleted_at IS NULL"
    params: list[Any] = []
    if q.strip():
        term = f"%{q.strip().casefold()}%"
        where += " AND (o.sort_name LIKE ? OR lower(o.website) LIKE ? OR lower(o.email) LIKE ?)"
        params += [term, term, term]
    if owner == "none":
        where += " AND o.owner_user_id IS NULL"
    elif owner:
        where += " AND o.owner_user_id = ?"
        params.append(owner)
    for name, value in (filters or {}).items():
        if name in FILTERS and value:
            sql, extra = FILTERS[name](value)
            where += f" AND {sql}"
            params += extra
    if order == "recent":
        columns, key, descending = ["o.updated_at", "o.id"], ["updated_at", "id"], True
    else:
        columns, key, descending = ["o.sort_name", "o.id"], ["sort_name", "id"], False
    clause, extra = after_clause(columns, page.after, descending)
    direction = "DESC" if descending else "ASC"
    rows = conn.execute(
        f"SELECT o.id, o.sort_name, o.updated_at FROM organisations o WHERE {where}{clause}"
        f" ORDER BY {', '.join(f'{c} {direction}' for c in columns)} LIMIT ? OFFSET ?",
        (*params, *extra, *page.window),
    ).fetchall()
    items = [summary(conn, r["id"]) | {"sort_name": r["sort_name"]} for r in rows]
    result = page.result(items, key)
    for item in result["data"]:
        item.pop("sort_name", None)
    return result | page.total(conn, f"organisations o WHERE {where}", params)


FILTERS["tag"] = lambda value: (
    "EXISTS (SELECT 1 FROM entity_tags e JOIN tags t ON t.id = e.tag_id"
    " WHERE e.entity = 'organisation' AND e.entity_id = o.id AND t.name = ?)",
    [value.strip().lower()],
)
