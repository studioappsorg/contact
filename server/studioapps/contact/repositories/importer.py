"""Importing people from a CSV file: upload, map columns, preview, import.

Each row becomes a person (or updates one: matched by email, then phone). Columns can also
fill an organisation (found by name or created), stage, tags, address, consent and custom
fields. One transaction for the whole file: it all goes in, or none of it.
"""

from __future__ import annotations

import csv
import io
import json
import re
import sqlite3
from typing import Annotated, Any, Literal

from pydantic import Field

from .. import audit
from ..auth import Principal
from ..db import now
from ..errors import ProblemError, not_found
from ..ids import new_id
from ..schemas import Strict, normalise_email, phone_digits
from . import model, people
from . import organisations as orgs

MAX_BYTES = 10 * 1024 * 1024
MAX_ROWS = 50_000
_EMAIL = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")

TARGETS: dict[str, str] = {
    "first_name": "First name",
    "last_name": "Last name",
    "full_name": "Full name (split into first and last)",
    "display_name": "Call them",
    "email": "Email",
    "email2": "Second email",
    "phone": "Phone",
    "phone2": "Second phone",
    "job_title": "Job title",
    "organisation": "Organisation",
    "organisation_role": "Role at organisation",
    "stage": "Lifecycle stage",
    "tags": "Tags (comma separated)",
    "notes": "Background notes",
    "line1": "Street",
    "line2": "Address line 2",
    "city": "Suburb / city",
    "region": "State / region",
    "postcode": "Postcode",
    "country": "Country",
    "marketing_consent": "Agreed to marketing (yes/no)",
    "do_not_contact": "Do not contact (yes/no)",
}

GUESSES: dict[str, tuple[str, ...]] = {
    "first_name": ("first name", "firstname", "first", "given name", "forename"),
    "last_name": ("last name", "lastname", "surname", "family name", "last"),
    "full_name": ("name", "full name", "contact name", "contact"),
    "email": ("email", "e mail", "email address", "e mail address", "mail"),
    "email2": ("email 2", "other email", "secondary email", "home email"),
    "phone": ("phone", "mobile", "phone number", "mobile phone", "telephone", "tel", "cell"),
    "phone2": ("phone 2", "other phone", "work phone", "home phone"),
    "job_title": ("job title", "title", "position", "role"),
    "organisation": ("company", "organisation", "organization", "business", "company name", "account"),
    "stage": ("stage", "lifecycle stage", "status"),
    "tags": ("tags", "tag", "labels", "groups"),
    "notes": ("notes", "note", "comments", "description"),
    "line1": ("street", "address", "address 1", "address line 1", "street address"),
    "line2": ("address 2", "address line 2"),
    "city": ("city", "suburb", "town"),
    "region": ("state", "region", "province", "county"),
    "postcode": ("postcode", "post code", "zip", "zip code", "postal code"),
    "country": ("country",),
}


class RunIn(Strict):
    mapping: dict[str, str] = Field(default_factory=dict)
    """CSV column → target (one of the targets, `field:<key>`, or empty to skip)."""
    on_duplicate: Literal["update", "skip", "create"] = "update"
    """When a row matches someone by email or phone: fill in their details, leave them, or add anyway."""
    tags: list[str] = Field(default_factory=list, max_length=20)
    """Tags added to everyone imported."""
    stage_id: str | None = None
    dry_run: bool = False
    """Check every row without saving anything."""
    consent_source: Annotated[str, Field(max_length=300)] = ""
    """Recorded with any consent columns. Default: "Imported from <file>"."""


def _read(content: str) -> tuple[list[str], list[list[str]]]:
    sample = content[:4096]
    try:
        dialect: Any = csv.Sniffer().sniff(sample, delimiters=",;\t")
    except csv.Error:
        dialect = csv.excel
    reader = csv.reader(io.StringIO(content), dialect)
    rows = [r for r in reader if any(cell.strip() for cell in r)]
    if not rows:
        raise ProblemError(422, "empty-file", "The file is empty", None)
    headers = [h.strip().lstrip("﻿") for h in rows[0]]
    return headers, rows[1:]


def decode(data: bytes) -> str:
    if len(data) > MAX_BYTES:
        raise ProblemError(413, "too-big", "The file is too big", "Import at most 10 MB at a time.")
    for encoding in ("utf-8-sig", "cp1252", "latin-1"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    raise ProblemError(422, "unreadable", "Can't read this file", "Save it as CSV (UTF-8).")


def guess(conn: sqlite3.Connection, header: str) -> str:
    h = re.sub(r"[_\-.]+", " ", header.strip().lower())
    for target, names in GUESSES.items():
        if h in names:
            return target
    for f in model.fields(conn, "person"):
        if h in (f["key"].replace("_", " "), f["label"].lower()):
            return f"field:{f['key']}"
    return ""


def upload(conn: sqlite3.Connection, who: Principal | None, filename: str, content: str) -> dict[str, Any]:
    headers, rows = _read(content)
    if len(rows) > MAX_ROWS:
        raise ProblemError(413, "too-many-rows", "Too many rows", f"Import at most {MAX_ROWS:,} rows at a time.")
    import_id = new_id("import")
    conn.execute(
        "INSERT INTO imports (id, filename, content, rows, created_by, created_at) VALUES (?, ?, ?, ?, ?, ?)",
        (import_id, filename, content, len(rows), who.id if who else None, now()),
    )
    return {
        "id": import_id,
        "filename": filename,
        "rows": len(rows),
        "headers": headers,
        "sample": rows[:5],
        "mapping": {h: guess(conn, h) for h in headers},
        "targets": TARGETS | {f"field:{f['key']}": f["label"] for f in model.fields(conn, "person")},
    }


def _yes(value: str) -> bool | None:
    v = value.strip().lower()
    if v in ("yes", "y", "true", "1", "x", "opted in", "subscribed"):
        return True
    if v in ("no", "n", "false", "0", "opted out", "unsubscribed"):
        return False
    return None


def _stage_by_name(conn: sqlite3.Connection) -> dict[str, str]:
    return {s["name"].lower(): s["id"] for s in model.stages(conn)}


def run(conn: sqlite3.Connection, who: Principal | None, import_id: str, body: RunIn) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM imports WHERE id = ?", (import_id,)).fetchone()
    if row is None:
        raise not_found("Import", import_id)
    if row["status"] == "done":
        raise ProblemError(409, "already-imported", "This file has already been imported", None)
    headers, rows = _read(row["content"])
    targets = {h: body.mapping.get(h, "") for h in headers}
    used = [t for t in targets.values() if t]
    known = set(TARGETS) | {f"field:{f['key']}" for f in model.fields(conn, "person")}
    unknown = [t for t in used if t not in known]
    if unknown:
        raise ProblemError(422, "bad-mapping", "Unknown column targets", ", ".join(unknown))
    if not ({"email", "phone", "first_name", "last_name", "full_name"} & set(used)):
        raise ProblemError(422, "no-identity", "Map a name, email or phone column", None)
    if body.stage_id:
        model.stage(conn, body.stage_id)
    stages = _stage_by_name(conn)
    source = body.consent_source or f"Imported from {row['filename']}"
    result: dict[str, Any] = {"rows": len(rows), "created": 0, "updated": 0, "skipped": 0, "problems": []}
    org_cache: dict[str, str] = {}

    for number, cells in enumerate(rows, start=2):
        values: dict[str, str] = {}
        fields: dict[str, str] = {}
        for i, header in enumerate(headers):
            target = targets[header]
            cell = cells[i].strip() if i < len(cells) else ""
            if not target or not cell:
                continue
            if target.startswith("field:"):
                fields[target[6:]] = cell
            else:
                values[target] = cell
        try:
            outcome = _row(conn, who, values, fields, body, stages, org_cache, source)
        except ProblemError as exc:
            result["problems"].append({"row": number, "error": exc.detail or exc.title})
            continue
        result[outcome] += 1

    if not body.dry_run:
        conn.execute(
            "UPDATE imports SET status = 'done', content = '', result = ?, finished_at = ? WHERE id = ?",
            (json.dumps(result), now(), import_id),
        )
        audit.record(conn, who, "import", import_id, "imported", {"created": [0, result["created"]]})
    result["problems"] = result["problems"][:200]
    return result


def _row(
    conn: sqlite3.Connection,
    who: Principal | None,
    values: dict[str, str],
    fields: dict[str, str],
    body: RunIn,
    stages: dict[str, str],
    org_cache: dict[str, str],
    source: str,
) -> str:
    if "full_name" in values and not (values.get("first_name") or values.get("last_name")):
        first, _, last = values["full_name"].partition(" ")
        values["first_name"], values["last_name"] = first, last.strip()
    emails = [normalise_email(values[k]) for k in ("email", "email2") if values.get(k)]
    for e in emails:
        if not _EMAIL.match(e):
            raise ProblemError(422, "bad-email", "Bad email", f"{e!r} isn't an email address.")
    emails = list(dict.fromkeys(emails))
    phones = list(dict.fromkeys(values[k] for k in ("phone", "phone2") if values.get(k)))
    named = values.get("first_name") or values.get("last_name") or values.get("display_name")
    if not (named or emails or phones):
        raise ProblemError(422, "empty-row", "No name, email or phone", "Nothing to import on this row.")
    existing = None
    for e in emails:
        existing = existing or people.find_by_email(conn, e)
    for ph in phones:
        existing = existing or people.find_by_phone(conn, ph)
    if existing and body.on_duplicate == "skip":
        return "skipped"
    stage_id = body.stage_id
    if values.get("stage"):
        stage_id = stages.get(values["stage"].lower(), stage_id)
    tags = [*body.tags, *(t for t in (values.get("tags") or "").split(",") if t.strip())]
    org_links: list[model.OrgLink] = []
    if values.get("organisation"):
        name = values["organisation"]
        key = name.casefold()
        if key not in org_cache:
            org_cache[key] = orgs.find_by_name(conn, name) or orgs.create(
                conn, who, orgs.OrganisationCreate(name=name, source="import")
            )
        org_links.append(model.OrgLink(organisation_id=org_cache[key], role=values.get("organisation_role", "")))
    address = {k: values[k] for k in ("line1", "line2", "city", "region", "postcode", "country") if values.get(k)}
    if existing and body.on_duplicate == "update":
        current = people.view(conn, existing)
        patch: dict[str, Any] = {}
        for key in ("first_name", "last_name", "display_name", "job_title"):
            if values.get(key) and not current[key]:
                patch[key] = values[key]
        if values.get("notes"):
            patch["notes"] = (current["notes"] + "\n\n" if current["notes"] else "") + values["notes"]
        have_emails = {e["email"] for e in current["emails"]}
        new_emails = [e for e in emails if e not in have_emails]
        if new_emails:
            patch["emails"] = [*current["emails"], *({"email": e} for e in new_emails)]
        have_digits = {phone_digits(p["phone"]) for p in current["phones"]}
        new_phones = [p for p in phones if phone_digits(p) not in have_digits]
        if new_phones:
            patch["phones"] = [*current["phones"], *({"phone": p} for p in new_phones)]
        if address and not current["addresses"]:
            patch["addresses"] = [address]
        if tags:
            patch["tags"] = [*current["tags"], *tags]
        if stage_id and not current["stage"]:
            patch["stage_id"] = stage_id
        known = {o["id"] for o in current["organisations"]}
        extra = [link for link in org_links if link.organisation_id not in known]
        if extra:
            patch["organisations"] = [
                *({"organisation_id": o["id"], "role": o["role"]} for o in current["organisations"]),
                *(link.model_dump() for link in extra),
            ]
        if fields:
            patch["fields"] = {k: v for k, v in fields.items() if current["fields"].get(k) in (None, "")}
        if patch:
            people.update(conn, who, existing, people.PersonUpdate.model_validate(patch))
        _consent(conn, who, existing, values, source)
        return "updated"
    created = people.create(
        conn,
        who,
        people.PersonCreate.model_validate(
            {
                "first_name": values.get("first_name", ""),
                "last_name": values.get("last_name", ""),
                "display_name": values.get("display_name", ""),
                "job_title": values.get("job_title", ""),
                "notes": values.get("notes", ""),
                "emails": [{"email": e} for e in emails],
                "phones": [{"phone": p} for p in phones],
                "addresses": [address] if address else [],
                "stage_id": stage_id,
                "tags": tags,
                "fields": fields,
                "organisations": [link.model_dump() for link in org_links],
                "owner_user_id": who.id if who and who.kind == "user" else None,
                "source": "import",
            }
        ),
    )
    _consent(conn, who, created, values, source)
    return "created"


def _consent(
    conn: sqlite3.Connection, who: Principal | None, person_id: str, values: dict[str, str], source: str
) -> None:
    change: dict[str, Any] = {}
    marketing = _yes(values.get("marketing_consent", ""))
    if marketing is not None:
        change["marketing_consent"] = "granted" if marketing else "withdrawn"
    dnc = _yes(values.get("do_not_contact", ""))
    if dnc:
        change["do_not_contact"] = True
    if change:
        model.set_consent(conn, who, person_id, model.ConsentIn(source=source, **change))
