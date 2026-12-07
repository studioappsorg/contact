"""What StudioHub's automations can ask Contact to do (contract 2, design §6, §12.1).

They go through the same code as Contact's screens and its API for scripts, so the usual rules
hold. Each runs inside one transaction, once per Idempotency-Key (hubactions.py).

- `contact.upsert`: find or add someone, filling in what's blank and never overwriting. People
  are matched by Contact's id, then email, then phone (but not someone with a different email:
  two people can share a phone).
- `contact.find`: look someone up.
- `note.add`: a note on their timeline.
- `tag.add`: tag them.
- `contact.suppress`: do not email. Only ever restricts; nothing here lifts a "no".
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Callable
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator, model_validator

from . import hubevents
from .auth import Principal
from .config import Place
from .errors import ProblemError
from .repositories import activities, inbound, model, people

# ---------------------------------------------------------------------------
# What they're given. A placeholder with nothing behind it can arrive as null or "".


class _Given(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    @model_validator(mode="before")
    @classmethod
    def _leave_out_blanks(cls, value: Any) -> Any:
        return {k: v for k, v in value.items() if v is not None and v != ""} if isinstance(value, dict) else value


class Source(_Given):
    """Where it came from in another app: the booking, order or form answer."""

    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)
    app: Annotated[str, Field(max_length=40)] = ""
    id: Annotated[str, Field(max_length=100)] = ""
    name: Annotated[str, Field(max_length=200)] = ""


class Address(_Given):
    model_config = ConfigDict(extra="ignore", str_strip_whitespace=True)
    line1: Annotated[str, Field(max_length=200)] = ""
    line2: Annotated[str, Field(max_length=200)] = ""
    city: Annotated[str, Field(max_length=200)] = ""
    region: Annotated[str, Field(max_length=200)] = ""
    postcode: Annotated[str, Field(max_length=50)] = ""
    country: Annotated[str, Field(max_length=200)] = ""


class Consent(_Given):
    marketing_consent: Literal["granted", "withdrawn"] | None = None
    do_not_email: bool = False
    source: Annotated[str, Field(max_length=300)] = ""


Tags = Annotated[list[Annotated[str, Field(max_length=50)]], Field(max_length=20)]


class Upsert(_Given):
    contact_id: Annotated[str, Field(max_length=40)] = ""
    email: EmailStr | None = None
    name: Annotated[str, Field(max_length=200)] = ""
    phone: Annotated[str, Field(max_length=50)] = ""
    company: Annotated[str, Field(max_length=200)] = ""
    address: Address | None = None
    tags: Tags = Field(default_factory=list)
    source: Source = Field(default_factory=Source)
    consent: Consent | None = None


class Who(_Given):
    contact_id: Annotated[str, Field(max_length=40)] = ""
    email: EmailStr | None = None

    @model_validator(mode="after")
    def _someone(self) -> Who:
        if not (self.contact_id or self.email):
            raise ValueError("give a contact_id or an email")
        return self


class NoteAdd(Who):
    text: Annotated[str, Field(min_length=1, max_length=20_000)]
    source: Source = Field(default_factory=Source)


class TagAdd(Who):
    tags: Tags

    @field_validator("tags")
    @classmethod
    def _some(cls, value: list[str]) -> list[str]:
        if not any(t.strip() for t in value):
            raise ValueError("give at least one tag")
        return value


class Suppress(Who):
    reason: Annotated[str, Field(max_length=200)] = ""


# ---------------------------------------------------------------------------
# Finding people


def _by_id(conn: sqlite3.Connection, contact_id: str) -> str | None:
    """The person with this id, or whoever they've since been merged into."""
    for _ in range(5):
        row = conn.execute("SELECT deleted_at FROM people WHERE id = ?", (contact_id,)).fetchone()
        if row is None:
            return None
        if row["deleted_at"] is None:
            return contact_id
        merged = conn.execute(
            "SELECT changes FROM audit_log WHERE entity = 'person' AND entity_id = ? AND action = 'merged'"
            " ORDER BY at DESC, id DESC LIMIT 1",
            (contact_id,),
        ).fetchone()
        into = (json.loads(merged["changes"]).get("into") or [None, None])[1] if merged else None
        if not into:
            return None
        contact_id = into
    return None


def _find(conn: sqlite3.Connection, contact_id: str, email: str | None) -> str | None:
    found = _by_id(conn, contact_id) if contact_id else None
    return found or (people.find_by_email(conn, email) if email else None)


def _must_find(conn: sqlite3.Connection, given: Who) -> str:
    found = _find(conn, given.contact_id, given.email)
    if found is None:
        raise ProblemError(
            422, "not-found", "Nobody like that in Contact", f"There's no one with {given.email or given.contact_id}."
        )
    return found


def _url(where: Place, person_id: str) -> str:
    return f"{where.app_url}people/{person_id}"


# ---------------------------------------------------------------------------
# The actions


def upsert(conn: sqlite3.Connection, where: Place, who: Principal, given: Upsert) -> dict[str, Any]:
    email = str(given.email) if given.email else None
    person_id = _find(conn, given.contact_id, email)
    if person_id is None and given.phone:
        same_phone = people.find_by_phone(conn, given.phone)
        if same_phone and not (email and people.view(conn, same_phone)["emails"]):
            person_id = same_phone
    if person_id is None and not (email or given.phone or given.name):
        raise ProblemError(422, "no-contact", "Give an email, phone or name", None)
    created = person_id is None
    first, _, last = given.name.partition(" ")
    if person_id is None:
        person_id = people.create(
            conn,
            who,
            people.PersonCreate.model_validate(
                {
                    "first_name": first,
                    "last_name": last.strip(),
                    "emails": [{"email": email}] if email else [],
                    "phones": [{"phone": given.phone}] if given.phone else [],
                    "addresses": [given.address.model_dump()] if given.address and _has_address(given) else [],
                    "source": inbound.SOURCE_FOR_APP.get(given.source.app, "api"),
                    "tags": given.tags,
                }
            ),
        )
        if given.source.name:
            app = inbound._app_name(given.source.app)
            activities.system(conn, who, f"Came from {app}: {given.source.name}", person_id=person_id)
    else:
        _fill_in(conn, who, person_id, given, first, last.strip(), email)
    if given.company:
        inbound._link_org(conn, who, person_id, given.company)
    if given.consent:
        change = model.ConsentIn(
            marketing_consent=given.consent.marketing_consent,
            do_not_email=True if given.consent.do_not_email else None,
            source=given.consent.source or given.source.name or f"Automation: {who.name}",
        )
        model.set_consent(conn, who, person_id, change, origin="automation")
    return {"contact_id": person_id, "created": created, "url": _url(where, person_id)}


def _has_address(given: Upsert) -> bool:
    return given.address is not None and any(given.address.model_dump().values())


def _fill_in(
    conn: sqlite3.Connection, who: Principal, person_id: str, given: Upsert, first: str, last: str, email: str | None
) -> None:
    current = people.view(conn, person_id)
    patch: dict[str, Any] = {}
    if first and not (current["first_name"] or current["last_name"] or current["display_name"]):
        patch |= {"first_name": first, "last_name": last}
    if email and not current["emails"]:
        patch["emails"] = [{"email": email}]
    if given.phone and not current["phones"]:
        patch["phones"] = [{"phone": given.phone}]
    if given.address and _has_address(given) and not current["addresses"]:
        patch["addresses"] = [given.address.model_dump()]
    if given.tags:
        patch["tags"] = [*current["tags"], *given.tags]
    if patch:
        people.update(conn, who, person_id, people.PersonUpdate.model_validate(patch))


def find(conn: sqlite3.Connection, where: Place, who: Principal, given: Who) -> dict[str, Any]:
    person_id = _find(conn, given.contact_id, given.email)
    person = hubevents.person(conn, person_id) if person_id else None
    if person_id is None or person is None:
        return {"found": False}
    return {
        "found": True,
        **person,
        "tags": model.tag_names(conn, "person", person_id),
        "can_email": model.consent_of(conn, person_id)["can_email"],
        "url": _url(where, person_id),
    }


def add_note(conn: sqlite3.Connection, where: Place, who: Principal, given: NoteAdd) -> dict[str, Any]:
    person_id = _must_find(conn, given)
    activity_id = activities.add(
        conn,
        who,
        "note",
        subject=given.source.name,
        body=given.text,
        person_id=person_id,
        payload={"source": given.source.model_dump()} if given.source.app else None,
    )
    return {"activity_id": activity_id, "contact_id": person_id}


def add_tags(conn: sqlite3.Connection, where: Place, who: Principal, given: TagAdd) -> dict[str, Any]:
    person_id = _must_find(conn, given)
    tags = [*model.tag_names(conn, "person", person_id), *given.tags]
    people.update(conn, who, person_id, people.PersonUpdate(tags=tags[:70]))
    return {"contact_id": person_id, "tags": model.tag_names(conn, "person", person_id)}


def suppress(conn: sqlite3.Connection, where: Place, who: Principal, given: Suppress) -> dict[str, Any]:
    """Someone Contact doesn't know has nothing here to stop, so that isn't a failure."""
    person_id = _find(conn, given.contact_id, given.email)
    if person_id is None:
        return {"contact_id": None, "found": False}
    change = model.ConsentIn(do_not_email=True, source=given.reason or f"Automation: {who.name}")
    model.set_consent(conn, who, person_id, change, origin="automation")
    return {"contact_id": person_id, "found": True}


ACTIONS: dict[str, tuple[type[_Given], Callable[[sqlite3.Connection, Place, Principal, Any], dict[str, Any]]]] = {
    "contact.upsert": (Upsert, upsert),
    "contact.find": (Who, find),
    "note.add": (NoteAdd, add_note),
    "tag.add": (TagAdd, add_tags),
    "contact.suppress": (Suppress, suppress),
}

# ---------------------------------------------------------------------------
# What the hub is told about them (its automation editor draws a form from each `input`)


def _text(most: int) -> dict[str, Any]:
    return {"type": ["string", "null"], "maxLength": most}


_ID_OR_EMAIL = {"contact_id": _text(40), "email": _text(320)}
_TAGS = {"type": "array", "maxItems": 20, "items": {"type": "string", "maxLength": 50}}
_SOURCE = {"type": ["object", "null"], "properties": {"app": _text(40), "id": _text(100), "name": _text(200)}}
_ADDRESS = {
    "type": ["object", "null"],
    "properties": {k: _text(200) for k in ("line1", "line2", "city", "region", "postcode", "country")},
}
_CONSENT = {
    "type": ["object", "null"],
    "properties": {
        "marketing_consent": {"type": ["string", "null"]},
        "do_not_email": {"type": ["boolean", "null"]},
        "source": _text(300),
    },
}


def _declare(action: str, name: str, properties: dict[str, Any], required: list[str], returns: list[str]) -> Any:
    schema = {"type": "object", "required": required, "additionalProperties": False, "properties": properties}
    return {"id": action, "name": name, "input": schema, "returns": returns}


MANIFEST_ACTIONS: list[dict[str, Any]] = [
    _declare(
        "contact.upsert", "Add or update a contact",
        {**_ID_OR_EMAIL, "name": _text(200), "phone": _text(50), "company": _text(200), "address": _ADDRESS,
         "tags": _TAGS, "source": _SOURCE, "consent": _CONSENT},
        [], ["contact_id", "created", "url"],
    ),
    _declare(
        "contact.find", "Find a contact", _ID_OR_EMAIL, [],
        ["found", "contact_id", "email", "name", "phone", "company", "address", "tags", "can_email", "url"],
    ),
    _declare(
        "note.add", "Add a note to a contact",
        {**_ID_OR_EMAIL, "text": {"type": "string", "minLength": 1, "maxLength": 20_000}, "source": _SOURCE},
        ["text"], ["activity_id", "contact_id"],
    ),
    _declare("tag.add", "Tag a contact", {**_ID_OR_EMAIL, "tags": _TAGS}, ["tags"], ["contact_id", "tags"]),
    _declare(
        "contact.suppress", "Stop emailing a contact", {**_ID_OR_EMAIL, "reason": _text(200)}, [],
        ["contact_id", "found"],
    ),
]  # fmt: skip
