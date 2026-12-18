"""People: the contacts at the heart of the CRM.

Each person has any number of email addresses, phone numbers and addresses, one of each
marked primary. Deleting a person is a soft delete (deleted_at), so merges and the audit
trail can still refer to them; deleted people are left out everywhere else.
"""

from __future__ import annotations

import sqlite3
from typing import Any, Literal

from pydantic import EmailStr, Field

from .. import audit, events
from ..auth import Principal
from ..db import now
from ..errors import ProblemError, not_found
from ..ids import new_id
from ..paging import Page, after_clause
from ..schemas import Label, Long, Short, Strict, normalise_email, phone_digits
from . import activities, model
from .model import ConsentIn, OrgLink

SOURCES = ("manual", "import", "form", "booking", "api", "email", "ledger", "mail")


class EmailIn(Strict):
    email: EmailStr
    label: Label = "work"
    is_primary: bool = False


class PhoneIn(Strict):
    phone: Short = Field(min_length=1)
    label: Label = "mobile"
    is_primary: bool = False


class AddressIn(Strict):
    label: Label = "work"
    line1: Short = ""
    line2: Short = ""
    city: Short = ""
    region: Short = ""
    postcode: Label = ""
    country: Short = ""


class PersonFields(Strict):
    first_name: Short = ""
    stage_id: str | None = None
    tags: list[str] = Field(default_factory=list, max_length=50)
    fields: dict[str, Any] = Field(default_factory=dict)
    organisations: list[OrgLink] = Field(default_factory=list, max_length=20)
    last_name: Short = ""
    display_name: Short = ""
    job_title: Short = ""
    timezone: Label = ""
    notes: Long = ""
    owner_user_id: str | None = None
    emails: list[EmailIn] = Field(default_factory=list, max_length=20)
    phones: list[PhoneIn] = Field(default_factory=list, max_length=20)
    addresses: list[AddressIn] = Field(default_factory=list, max_length=10)


class PersonCreate(PersonFields):
    source: Literal["manual", "import", "form", "booking", "api", "email", "ledger", "mail"] = "manual"
    consent: ConsentIn | None = None


class PersonUpdate(Strict):
    """Only the fields sent are changed. A list sent replaces the whole list."""

    first_name: Short | None = None
    stage_id: str | None = None
    tags: list[str] | None = Field(default=None, max_length=50)
    fields: dict[str, Any] | None = None
    organisations: list[OrgLink] | None = Field(default=None, max_length=20)
    last_name: Short | None = None
    display_name: Short | None = None
    job_title: Short | None = None
    timezone: Label | None = None
    notes: Long | None = None
    owner_user_id: str | None = None
    emails: list[EmailIn] | None = Field(default=None, max_length=20)
    phones: list[PhoneIn] | None = Field(default=None, max_length=20)
    addresses: list[AddressIn] | None = Field(default=None, max_length=10)


SCALARS = ("first_name", "last_name", "display_name", "job_title", "timezone", "notes", "owner_user_id", "stage_id")
NULLABLE = ("owner_user_id", "stage_id")


def display_of(first: str, last: str, display: str, email: str | None = None) -> str:
    return display.strip() or " ".join(p for p in (first.strip(), last.strip()) if p) or (email or "")


def _sort_name(first: str, last: str, display: str, email: str | None) -> str:
    return display_of(first, last, display, email).casefold()


def _primary_first(items: list[Any]) -> list[Any]:
    """Exactly one primary (the first marked, else the first), and it goes first."""
    if not items:
        return items
    index = next((i for i, item in enumerate(items) if item.is_primary), 0)
    return [items[index], *items[:index], *items[index + 1 :]]


def _check_unique_emails(emails: list[EmailIn]) -> None:
    seen = [normalise_email(e.email) for e in emails]
    if len(set(seen)) != len(seen):
        raise ProblemError(422, "duplicate-email", "The same email address is listed twice", None)


def _write_emails(conn: sqlite3.Connection, person_id: str, emails: list[EmailIn]) -> None:
    _check_unique_emails(emails)
    conn.execute("DELETE FROM person_emails WHERE person_id = ?", (person_id,))
    for i, e in enumerate(_primary_first(emails)):
        conn.execute(
            "INSERT INTO person_emails (id, person_id, email, label, is_primary, position) VALUES (?, ?, ?, ?, ?, ?)",
            (new_id("email"), person_id, normalise_email(e.email), e.label or "work", int(i == 0), i),
        )


def _write_phones(conn: sqlite3.Connection, person_id: str, phones: list[PhoneIn]) -> None:
    conn.execute("DELETE FROM person_phones WHERE person_id = ?", (person_id,))
    for i, p in enumerate(_primary_first(phones)):
        conn.execute(
            "INSERT INTO person_phones (id, person_id, phone, digits, label, is_primary, position)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (new_id("phone"), person_id, p.phone, phone_digits(p.phone), p.label or "mobile", int(i == 0), i),
        )


def write_addresses(conn: sqlite3.Connection, owner_type: str, owner_id: str, addresses: list[AddressIn]) -> None:
    conn.execute("DELETE FROM addresses WHERE owner_type = ? AND owner_id = ?", (owner_type, owner_id))
    for i, a in enumerate(addresses):
        conn.execute(
            "INSERT INTO addresses (id, owner_type, owner_id, label, line1, line2, city, region, postcode,"
            " country, position) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (
                new_id("address"),
                owner_type,
                owner_id,
                a.label,
                a.line1,
                a.line2,
                a.city,
                a.region,
                a.postcode,
                a.country,
                i,
            ),
        )


def addresses_of(conn: sqlite3.Connection, owner_type: str, owner_id: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT label, line1, line2, city, region, postcode, country FROM addresses"
        " WHERE owner_type = ? AND owner_id = ? ORDER BY position",
        (owner_type, owner_id),
    ).fetchall()
    return [dict(r) for r in rows]


def _row(conn: sqlite3.Connection, person_id: str) -> sqlite3.Row:
    row: sqlite3.Row | None = conn.execute(
        "SELECT * FROM people WHERE id = ? AND deleted_at IS NULL", (person_id,)
    ).fetchone()
    if row is None:
        raise not_found("Person", person_id)
    return row


def exists(conn: sqlite3.Connection, person_id: str) -> None:
    _row(conn, person_id)


def _primary_email(conn: sqlite3.Connection, person_id: str) -> str | None:
    row = conn.execute(
        "SELECT email FROM person_emails WHERE person_id = ? ORDER BY position LIMIT 1", (person_id,)
    ).fetchone()
    return row["email"] if row else None


def _resort(conn: sqlite3.Connection, person_id: str) -> None:
    row = _row(conn, person_id)
    conn.execute(
        "UPDATE people SET sort_name = ? WHERE id = ?",
        (
            _sort_name(row["first_name"], row["last_name"], row["display_name"], _primary_email(conn, person_id)),
            person_id,
        ),
    )


# Extra parts of the person view, added by later features (tags, organisations, ...).
# Each takes (conn, person_id, view) and adds to view.
EXTENSIONS: list[Any] = []


def _organisations(conn: sqlite3.Connection, person_id: str) -> list[dict[str, Any]]:
    from .organisations import of_person

    return of_person(conn, person_id)


def view(conn: sqlite3.Connection, person_id: str) -> dict[str, Any]:
    row = _row(conn, person_id)
    emails = [
        dict(r) | {"is_primary": bool(r["is_primary"])}
        for r in conn.execute(
            "SELECT email, label, is_primary FROM person_emails WHERE person_id = ? ORDER BY position",
            (person_id,),
        )
    ]
    phones = [
        dict(r) | {"is_primary": bool(r["is_primary"])}
        for r in conn.execute(
            "SELECT phone, label, is_primary FROM person_phones WHERE person_id = ? ORDER BY position",
            (person_id,),
        )
    ]
    result: dict[str, Any] = {
        "id": row["id"],
        "name": display_of(
            row["first_name"], row["last_name"], row["display_name"], str(emails[0]["email"]) if emails else None
        ),
        **{k: row[k] for k in SCALARS},
        "source": row["source"],
        "emails": emails,
        "phones": phones,
        "addresses": addresses_of(conn, "person", person_id),
        "primary_email": emails[0]["email"] if emails else None,
        "primary_phone": phones[0]["phone"] if phones else None,
        "stage": model.stage(conn, row["stage_id"]) if row["stage_id"] else None,
        "tags": model.tag_names(conn, "person", person_id),
        "fields": model.field_values(conn, "person", person_id),
        "organisations": _organisations(conn, person_id),
        "consent": model.consent_of(conn, person_id),
        "last_activity_at": row["last_activity_at"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }
    for extend in EXTENSIONS:
        extend(conn, person_id, result)
    return result


def _require_name(first: str, last: str, display: str, emails: list[EmailIn]) -> None:
    if not (first.strip() or last.strip() or display.strip() or emails):
        raise ProblemError(422, "name-required", "Give the person a name or an email address", None)


def create(conn: sqlite3.Connection, who: Principal | None, body: PersonCreate) -> str:
    _require_name(body.first_name, body.last_name, body.display_name, body.emails)
    person_id = new_id("person")
    moment = now()
    if body.stage_id:
        model.stage(conn, body.stage_id)
    conn.execute(
        "INSERT INTO people (id, first_name, last_name, display_name, job_title, timezone, notes,"
        " owner_user_id, source, stage_id, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            person_id,
            body.first_name,
            body.last_name,
            body.display_name,
            body.job_title,
            body.timezone,
            body.notes,
            body.owner_user_id,
            body.source,
            body.stage_id,
            moment,
            moment,
        ),
    )
    model.set_tags(conn, "person", person_id, body.tags)
    model.set_field_values(conn, "person", person_id, body.fields)
    if body.organisations:
        from .organisations import set_person_organisations

        set_person_organisations(conn, person_id, body.organisations)
    _write_emails(conn, person_id, body.emails)
    _write_phones(conn, person_id, body.phones)
    write_addresses(conn, "person", person_id, body.addresses)
    _resort(conn, person_id)
    audit.record(conn, who, "person", person_id, "created", {"name": [None, view(conn, person_id)["name"]]})
    activities.system(conn, who, f"Added to Contact ({body.source})", person_id=person_id)
    events.emit(conn, "contact.created", summary(conn, person_id))
    if body.consent:
        model.set_consent(conn, who, person_id, body.consent)
    return person_id


def update(conn: sqlite3.Connection, who: Principal | None, person_id: str, body: PersonUpdate) -> None:
    before = view(conn, person_id)
    sent = body.model_dump(exclude_unset=True)
    scalars = {k: v if k in NULLABLE else (v or "") for k, v in sent.items() if k in SCALARS}
    if scalars.get("stage_id"):
        model.stage(conn, scalars["stage_id"])
    if scalars:
        sets = ", ".join(f"{k} = ?" for k in scalars)
        conn.execute(f"UPDATE people SET {sets} WHERE id = ?", (*scalars.values(), person_id))
    if body.emails is not None:
        _write_emails(conn, person_id, body.emails)
    if body.phones is not None:
        _write_phones(conn, person_id, body.phones)
    if body.addresses is not None:
        write_addresses(conn, "person", person_id, body.addresses)
    if body.tags is not None:
        model.set_tags(conn, "person", person_id, body.tags)
    if body.fields is not None:
        model.set_field_values(conn, "person", person_id, body.fields)
    if body.organisations is not None:
        from .organisations import set_person_organisations

        set_person_organisations(conn, person_id, body.organisations)
    after = view(conn, person_id)
    if not (after["name"] or after["emails"]):
        raise ProblemError(422, "name-required", "Give the person a name or an email address", None)
    _resort(conn, person_id)
    keys = [*scalars, *(k for k in ("emails", "phones", "addresses", "tags", "fields", "organisations") if k in sent)]
    if "stage_id" in keys:
        keys[keys.index("stage_id")] = "stage"
    changes = audit.diff({k: before[k] for k in keys}, {k: after[k] for k in keys})
    if changes:
        conn.execute("UPDATE people SET updated_at = ? WHERE id = ?", (now(), person_id))
        audit.record(conn, who, "person", person_id, "updated", changes)
        events.emit(conn, "contact.updated", summary(conn, person_id) | {"changed": sorted(changes)})
        if "stage" in changes:
            new_stage = after["stage"]["name"] if after["stage"] else "none"
            activities.system(
                conn,
                who,
                f"Stage changed to {new_stage}",
                person_id=person_id,
                payload={"from": (before["stage"] or {}).get("name"), "to": new_stage},
            )
        if "owner_user_id" in changes:
            activities.system(
                conn,
                who,
                "Owner changed",
                person_id=person_id,
                payload={"from": before["owner_user_id"], "to": after["owner_user_id"]},
            )


def delete(conn: sqlite3.Connection, who: Principal | None, person_id: str) -> None:
    name = view(conn, person_id)["name"]
    conn.execute("UPDATE people SET deleted_at = ?, updated_at = ? WHERE id = ?", (now(), now(), person_id))
    audit.record(conn, who, "person", person_id, "deleted", {"name": [name, None]})
    events.emit(conn, "contact.deleted", {"id": person_id, "name": name})


def touch(conn: sqlite3.Connection, person_id: str) -> None:
    conn.execute("UPDATE people SET updated_at = ? WHERE id = ?", (now(), person_id))


# Filters added by later features: name -> function(value) -> (sql, params).
FILTERS: dict[str, Any] = {}


def list_people(
    conn: sqlite3.Connection,
    page: Page,
    *,
    q: str = "",
    owner: str | None = None,
    order: str = "name",
    filters: dict[str, str] | None = None,
    rules: Any = None,
) -> dict[str, Any]:
    where = "p.deleted_at IS NULL"
    params: list[Any] = []
    if q.strip():
        term = f"%{q.strip().casefold()}%"
        digits = phone_digits(q)
        where += (
            " AND (p.sort_name LIKE ? OR lower(p.first_name || ' ' || p.last_name) LIKE ?"
            " OR lower(p.job_title) LIKE ?"
            " OR EXISTS (SELECT 1 FROM person_emails e WHERE e.person_id = p.id AND e.email LIKE ?)"
        )
        params += [term, term, term, term]
        if len(digits) >= 3:
            where += " OR EXISTS (SELECT 1 FROM person_phones h WHERE h.person_id = p.id AND h.digits LIKE ?)"
            params.append(f"%{digits.lstrip('0')}%")
        where += ")"
    if owner == "none":
        where += " AND p.owner_user_id IS NULL"
    elif owner:
        where += " AND p.owner_user_id = ?"
        params.append(owner)
    for name, value in (filters or {}).items():
        if name in FILTERS and value:
            sql, extra = FILTERS[name](value)
            where += f" AND {sql}"
            params += extra
    if rules is not None:
        from .rules import where as rules_where

        sql, extra = rules_where(conn, rules)
        if sql:
            where += f" AND {sql}"
            params += extra

    if order == "recent":
        columns, key, descending = ["p.updated_at", "p.id"], ["updated_at", "id"], True
    elif order == "last_activity":
        columns, key, descending = ["COALESCE(p.last_activity_at, '')", "p.id"], ["la", "id"], False
    elif order == "created":
        columns, key, descending = ["p.created_at", "p.id"], ["created_at", "id"], True
    else:
        columns, key, descending = ["p.sort_name", "p.id"], ["sort_name", "id"], False
    clause, extra = after_clause(columns, page.after, descending)
    direction = "DESC" if descending else "ASC"
    rows = conn.execute(
        f"SELECT p.id, p.sort_name, p.updated_at, p.created_at, COALESCE(p.last_activity_at, '') AS la"
        f" FROM people p WHERE {where}{clause}"
        f" ORDER BY {', '.join(f'{c} {direction}' for c in columns)} LIMIT ? OFFSET ?",
        (*params, *extra, *page.window),
    ).fetchall()
    items = []
    for r in rows:
        item = summary(conn, r["id"])
        item.update({"sort_name": r["sort_name"], "la": r["la"]})
        items.append(item)
    result = page.result(items, key)
    for item in result["data"]:
        item.pop("sort_name", None)
        item.pop("la", None)
    return result | page.total(conn, f"people p WHERE {where}", params)


SUMMARY_EXTENSIONS: list[Any] = []


def summary(conn: sqlite3.Connection, person_id: str) -> dict[str, Any]:
    """The short form used in lists."""
    row = conn.execute("SELECT * FROM people WHERE id = ?", (person_id,)).fetchone()
    email = _primary_email(conn, person_id)
    phone = conn.execute(
        "SELECT phone FROM person_phones WHERE person_id = ? ORDER BY position LIMIT 1", (person_id,)
    ).fetchone()
    result: dict[str, Any] = {
        "id": row["id"],
        "name": display_of(row["first_name"], row["last_name"], row["display_name"], email),
        "first_name": row["first_name"],
        "last_name": row["last_name"],
        "job_title": row["job_title"],
        "primary_email": email,
        "primary_phone": phone["phone"] if phone else None,
        "owner_user_id": row["owner_user_id"],
        "stage": model.stage(conn, row["stage_id"]) if row["stage_id"] else None,
        "tags": model.tag_names(conn, "person", person_id),
        "organisation": next(iter(_organisations(conn, person_id)), None),
        "do_not_contact": bool(row["do_not_contact"]),
        "last_activity_at": row["last_activity_at"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }
    for extend in SUMMARY_EXTENSIONS:
        extend(conn, person_id, result)
    return result


def find_by_email(conn: sqlite3.Connection, email: str) -> str | None:
    row = conn.execute(
        "SELECT p.id FROM person_emails e JOIN people p ON p.id = e.person_id"
        " WHERE e.email = ? AND p.deleted_at IS NULL ORDER BY p.created_at LIMIT 1",
        (normalise_email(email),),
    ).fetchone()
    return row["id"] if row else None


def find_by_phone(conn: sqlite3.Connection, phone: str) -> str | None:
    digits = phone_digits(phone)
    if len(digits) < 6:
        return None
    row = conn.execute(
        "SELECT p.id FROM person_phones h JOIN people p ON p.id = h.person_id"
        " WHERE h.digits = ? AND p.deleted_at IS NULL ORDER BY p.created_at LIMIT 1",
        (digits,),
    ).fetchone()
    return row["id"] if row else None


# ---------------------------------------------------------------------------
# List filters


def _stage_filter(value: str) -> tuple[str, list[Any]]:
    return ("p.stage_id IS NULL", []) if value == "none" else ("p.stage_id = ?", [value])


def _tag_filter(value: str) -> tuple[str, list[Any]]:
    return (
        "EXISTS (SELECT 1 FROM entity_tags e JOIN tags t ON t.id = e.tag_id"
        " WHERE e.entity = 'person' AND e.entity_id = p.id AND t.name = ?)",
        [value.strip().lower()],
    )


def _organisation_filter(value: str) -> tuple[str, list[Any]]:
    return (
        "EXISTS (SELECT 1 FROM person_organisations po WHERE po.person_id = p.id AND po.organisation_id = ?)",
        [value],
    )


_CONSENT = {
    "can_email": "p.do_not_contact = 0 AND p.do_not_email = 0",
    "do_not_contact": "p.do_not_contact = 1",
    "do_not_email": "p.do_not_email = 1",
    "granted": "p.marketing_consent = 'granted'",
    "withdrawn": "p.marketing_consent = 'withdrawn'",
    "unknown": "p.marketing_consent = 'unknown'",
}


def _consent_filter(value: str) -> tuple[str, list[Any]]:
    if value not in _CONSENT:
        raise ProblemError(422, "bad-filter", "Unknown consent filter", f"Use one of: {', '.join(_CONSENT)}.")
    return _CONSENT[value], []


FILTERS.update(stage=_stage_filter, tag=_tag_filter, organisation=_organisation_filter, consent=_consent_filter)
