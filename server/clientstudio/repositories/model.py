"""The contact model around people and organisations: lifecycle stages, tags, custom fields
and consent."""

from __future__ import annotations

import json
import re
import sqlite3
from datetime import date
from typing import Annotated, Any, Literal

from pydantic import Field

from .. import audit
from ..auth import Principal
from ..db import now
from ..errors import ProblemError, not_found
from ..ids import new_id
from ..schemas import Short, Strict, normalise_tag

Entity = Literal["person", "organisation"]

# ---------------------------------------------------------------------------
# Lifecycle stages


class StageIn(Strict):
    name: Annotated[str, Field(min_length=1, max_length=60)]
    colour: Annotated[str, Field(max_length=20)] = ""


class StageUpdate(Strict):
    name: Annotated[str, Field(min_length=1, max_length=60)] | None = None
    colour: Annotated[str, Field(max_length=20)] | None = None
    position: int | None = None


def stages(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT s.*, (SELECT COUNT(*) FROM people p WHERE p.stage_id = s.id AND p.deleted_at IS NULL) AS people"
        " FROM lifecycle_stages s ORDER BY position, name"
    ).fetchall()
    return [dict(r) for r in rows]


def stage(conn: sqlite3.Connection, stage_id: str) -> dict[str, Any]:
    row = conn.execute("SELECT id, name, colour FROM lifecycle_stages WHERE id = ?", (stage_id,)).fetchone()
    if row is None:
        raise ProblemError(422, "unknown-stage", "Unknown lifecycle stage", f"No stage with id {stage_id}.")
    return dict(row)


def create_stage(conn: sqlite3.Connection, body: StageIn) -> str:
    stage_id = new_id("stage")
    position = conn.execute("SELECT COALESCE(MAX(position), -1) + 1 FROM lifecycle_stages").fetchone()[0]
    conn.execute(
        "INSERT INTO lifecycle_stages (id, name, position, colour) VALUES (?, ?, ?, ?)",
        (stage_id, body.name, position, body.colour),
    )
    return stage_id


def update_stage(conn: sqlite3.Connection, stage_id: str, body: StageUpdate) -> None:
    stage(conn, stage_id)
    if body.name is not None:
        conn.execute("UPDATE lifecycle_stages SET name = ? WHERE id = ?", (body.name, stage_id))
    if body.colour is not None:
        conn.execute("UPDATE lifecycle_stages SET colour = ? WHERE id = ?", (body.colour, stage_id))
    if body.position is not None:
        order = [r["id"] for r in conn.execute("SELECT id FROM lifecycle_stages ORDER BY position, name")]
        order.remove(stage_id)
        order.insert(max(0, min(body.position, len(order))), stage_id)
        for i, sid in enumerate(order):
            conn.execute("UPDATE lifecycle_stages SET position = ? WHERE id = ?", (i, sid))


def delete_stage(conn: sqlite3.Connection, stage_id: str, move_to: str | None) -> None:
    stage(conn, stage_id)
    if move_to:
        if move_to == stage_id:
            raise ProblemError(422, "same-stage", "Choose a different stage to move people to", None)
        stage(conn, move_to)
    conn.execute("UPDATE people SET stage_id = ? WHERE stage_id = ?", (move_to, stage_id))
    conn.execute("DELETE FROM lifecycle_stages WHERE id = ?", (stage_id,))


# ---------------------------------------------------------------------------
# Tags


def tag_names(conn: sqlite3.Connection, entity: str, entity_id: str) -> list[str]:
    return [
        r["name"]
        for r in conn.execute(
            "SELECT t.name FROM entity_tags e JOIN tags t ON t.id = e.tag_id"
            " WHERE e.entity = ? AND e.entity_id = ? ORDER BY t.name",
            (entity, entity_id),
        )
    ]


def tag_id(conn: sqlite3.Connection, name: str, create: bool = True) -> str | None:
    clean = normalise_tag(name)
    row = conn.execute("SELECT id FROM tags WHERE name = ?", (clean,)).fetchone()
    if row:
        return str(row["id"])
    if not create:
        return None
    new = new_id("tag")
    conn.execute("INSERT INTO tags (id, name) VALUES (?, ?)", (new, clean))
    return new


def set_tags(conn: sqlite3.Connection, entity: str, entity_id: str, names: list[str]) -> None:
    try:
        clean = sorted({normalise_tag(n) for n in names if n.strip()})
    except ValueError as exc:
        raise ProblemError(422, "bad-tag", "Invalid tag", str(exc)) from None
    if len(clean) > 50:
        raise ProblemError(422, "too-many-tags", "At most 50 tags", None)
    conn.execute("DELETE FROM entity_tags WHERE entity = ? AND entity_id = ?", (entity, entity_id))
    for name in clean:
        conn.execute(
            "INSERT INTO entity_tags (entity, entity_id, tag_id) VALUES (?, ?, ?)",
            (entity, entity_id, tag_id(conn, name)),
        )


def add_tags(conn: sqlite3.Connection, entity: str, entity_id: str, names: list[str]) -> None:
    set_tags(conn, entity, entity_id, [*tag_names(conn, entity, entity_id), *names])


def all_tags(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT t.id, t.name,"
        " (SELECT COUNT(*) FROM entity_tags e JOIN people p ON p.id = e.entity_id"
        "   WHERE e.tag_id = t.id AND e.entity = 'person' AND p.deleted_at IS NULL) AS people,"
        " (SELECT COUNT(*) FROM entity_tags e JOIN organisations o ON o.id = e.entity_id"
        "   WHERE e.tag_id = t.id AND e.entity = 'organisation' AND o.deleted_at IS NULL) AS organisations"
        " FROM tags t ORDER BY t.name"
    ).fetchall()
    return [dict(r) for r in rows]


def rename_tag(conn: sqlite3.Connection, tid: str, name: str) -> None:
    if conn.execute("SELECT 1 FROM tags WHERE id = ?", (tid,)).fetchone() is None:
        raise not_found("Tag", tid)
    try:
        clean = normalise_tag(name)
    except ValueError as exc:
        raise ProblemError(422, "bad-tag", "Invalid tag", str(exc)) from None
    other = conn.execute("SELECT id FROM tags WHERE name = ? AND id != ?", (clean, tid)).fetchone()
    if other:  # renaming onto an existing tag merges them
        conn.execute(
            "INSERT OR IGNORE INTO entity_tags (entity, entity_id, tag_id)"
            " SELECT entity, entity_id, ? FROM entity_tags WHERE tag_id = ?",
            (other["id"], tid),
        )
        conn.execute("DELETE FROM tags WHERE id = ?", (tid,))
    else:
        conn.execute("UPDATE tags SET name = ? WHERE id = ?", (clean, tid))


def delete_tag(conn: sqlite3.Connection, tid: str) -> None:
    if not conn.execute("DELETE FROM tags WHERE id = ?", (tid,)).rowcount:
        raise not_found("Tag", tid)


# ---------------------------------------------------------------------------
# Custom fields

FieldType = Literal["text", "number", "date", "choice", "yesno"]
_KEY = re.compile(r"[^a-z0-9]+")


class FieldIn(Strict):
    entity: Entity = "person"
    label: Annotated[str, Field(min_length=1, max_length=60)]
    type: FieldType = "text"
    options: list[Annotated[str, Field(min_length=1, max_length=100)]] = Field(default_factory=list, max_length=100)


class FieldUpdate(Strict):
    label: Annotated[str, Field(min_length=1, max_length=60)] | None = None
    options: list[Annotated[str, Field(min_length=1, max_length=100)]] | None = Field(default=None, max_length=100)
    position: int | None = None
    archived: bool | None = None


def _field_row(r: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": r["id"],
        "entity": r["entity"],
        "key": r["key"],
        "label": r["label"],
        "type": r["type"],
        "options": json.loads(r["options"]),
        "position": r["position"],
        "archived": r["archived_at"] is not None,
    }


def fields(conn: sqlite3.Connection, entity: str | None = None, archived: bool = False) -> list[dict[str, Any]]:
    sql = "SELECT * FROM custom_fields WHERE 1 = 1"
    params: list[Any] = []
    if entity:
        sql += " AND entity = ?"
        params.append(entity)
    if not archived:
        sql += " AND archived_at IS NULL"
    return [_field_row(r) for r in conn.execute(sql + " ORDER BY entity, position, label", params)]


def _field(conn: sqlite3.Connection, field_id: str) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM custom_fields WHERE id = ?", (field_id,)).fetchone()
    if row is None:
        raise not_found("Field", field_id)
    return _field_row(row)


def create_field(conn: sqlite3.Connection, body: FieldIn) -> str:
    if body.type == "choice" and not body.options:
        raise ProblemError(422, "options-required", "A choice field needs options", None)
    base = _KEY.sub("_", body.label.lower()).strip("_")[:40] or "field"
    key, n = base, 2
    while conn.execute("SELECT 1 FROM custom_fields WHERE entity = ? AND key = ?", (body.entity, key)).fetchone():
        key, n = f"{base}_{n}", n + 1
    fid = new_id("field")
    position = conn.execute(
        "SELECT COALESCE(MAX(position), -1) + 1 FROM custom_fields WHERE entity = ?", (body.entity,)
    ).fetchone()[0]
    conn.execute(
        "INSERT INTO custom_fields (id, entity, key, label, type, options, position) VALUES (?, ?, ?, ?, ?, ?, ?)",
        (fid, body.entity, key, body.label, body.type, json.dumps(body.options), position),
    )
    return fid


def update_field(conn: sqlite3.Connection, field_id: str, body: FieldUpdate) -> dict[str, Any]:
    current = _field(conn, field_id)
    if body.label is not None:
        conn.execute("UPDATE custom_fields SET label = ? WHERE id = ?", (body.label, field_id))
    if body.options is not None:
        conn.execute("UPDATE custom_fields SET options = ? WHERE id = ?", (json.dumps(body.options), field_id))
    if body.archived is not None:
        conn.execute(
            "UPDATE custom_fields SET archived_at = ? WHERE id = ?", (now() if body.archived else None, field_id)
        )
    if body.position is not None:
        order = [
            r["id"]
            for r in conn.execute(
                "SELECT id FROM custom_fields WHERE entity = ? ORDER BY position, label", (current["entity"],)
            )
        ]
        order.remove(field_id)
        order.insert(max(0, min(body.position, len(order))), field_id)
        for i, fid in enumerate(order):
            conn.execute("UPDATE custom_fields SET position = ? WHERE id = ?", (i, fid))
    return _field(conn, field_id)


def delete_field(conn: sqlite3.Connection, field_id: str) -> None:
    _field(conn, field_id)
    conn.execute("DELETE FROM custom_fields WHERE id = ?", (field_id,))


def _coerce(field: dict[str, Any], value: Any) -> Any:
    """A value checked against its field's type; None clears it."""
    if value is None or value == "":
        return None
    label = field["label"]
    kind = field["type"]
    if kind == "text":
        text = str(value).strip()
        if len(text) > 1000:
            raise ValueError(f"{label} is longer than 1000 characters")
        return text or None
    if kind == "number":
        if isinstance(value, bool):
            raise ValueError(f"{label} must be a number")
        try:
            number = float(str(value).replace(",", ""))
        except ValueError:
            raise ValueError(f"{label} must be a number") from None
        return int(number) if number.is_integer() else number
    if kind == "date":
        try:
            return date.fromisoformat(str(value)[:10]).isoformat()
        except ValueError:
            raise ValueError(f"{label} must be a date (YYYY-MM-DD)") from None
    if kind == "choice":
        text = str(value)
        if text not in field["options"]:
            raise ValueError(f"{label} must be one of: {', '.join(field['options'])}")
        return text
    if kind == "yesno":
        if isinstance(value, bool):
            return value
        text = str(value).strip().lower()
        if text in ("yes", "y", "true", "1"):
            return True
        if text in ("no", "n", "false", "0"):
            return False
        raise ValueError(f"{label} must be yes or no")
    return value


def field_values(conn: sqlite3.Connection, entity: str, entity_id: str) -> dict[str, Any]:
    rows = conn.execute(
        "SELECT f.key, v.value FROM custom_values v JOIN custom_fields f ON f.id = v.field_id"
        " WHERE v.entity = ? AND v.entity_id = ? AND f.archived_at IS NULL",
        (entity, entity_id),
    ).fetchall()
    return {r["key"]: json.loads(r["value"]) for r in rows}


def set_field_values(conn: sqlite3.Connection, entity: str, entity_id: str, values: dict[str, Any]) -> None:
    """Only the keys given change; None clears one."""
    known = {f["key"]: f for f in fields(conn, entity)}
    for key, raw in values.items():
        field = known.get(key)
        if field is None:
            raise ProblemError(422, "unknown-field", "Unknown field", f"There's no {entity} field called {key!r}.")
        try:
            value = _coerce(field, raw)
        except ValueError as exc:
            raise ProblemError(422, "bad-field-value", "Invalid field value", str(exc)) from None
        if value is None:
            conn.execute(
                "DELETE FROM custom_values WHERE entity = ? AND entity_id = ? AND field_id = ?",
                (entity, entity_id, field["id"]),
            )
        else:
            conn.execute(
                "INSERT INTO custom_values (entity, entity_id, field_id, value) VALUES (?, ?, ?, ?)"
                " ON CONFLICT (entity, entity_id, field_id) DO UPDATE SET value = excluded.value",
                (entity, entity_id, field["id"], json.dumps(value)),
            )


# ---------------------------------------------------------------------------
# Consent

ConsentField = Literal["do_not_contact", "do_not_email", "marketing_consent"]


class ConsentIn(Strict):
    do_not_contact: bool | None = None
    do_not_email: bool | None = None
    marketing_consent: Literal["unknown", "granted", "withdrawn"] | None = None
    source: Annotated[str, Field(min_length=1, max_length=300)]
    """How you know: "Phoned and asked not to be called", "Ticked the box on the website"."""


def consent_of(conn: sqlite3.Connection, person_id: str) -> dict[str, Any]:
    row = conn.execute(
        "SELECT do_not_contact, do_not_email, marketing_consent, consent_updated_at FROM people WHERE id = ?",
        (person_id,),
    ).fetchone()
    return {
        "do_not_contact": bool(row["do_not_contact"]),
        "do_not_email": bool(row["do_not_email"]),
        "marketing_consent": row["marketing_consent"],
        "updated_at": row["consent_updated_at"],
        "can_email": not (row["do_not_contact"] or row["do_not_email"]),
    }


def set_consent(
    conn: sqlite3.Connection,
    who: Principal | None,
    person_id: str,
    body: ConsentIn,
    origin: str = "clientstudio",
    user_name: str | None = None,
) -> bool:
    """Record what changed (with its source); returns whether anything did."""
    before = consent_of(conn, person_id)
    moment = now()
    changed: dict[str, list[Any]] = {}
    name = user_name if user_name is not None else (audit.actor_name(who) if who else "ClientStudio")
    for key in ("do_not_contact", "do_not_email", "marketing_consent"):
        value = getattr(body, key)
        if value is None or before[key] == value:
            continue
        stored = int(value) if isinstance(value, bool) else value
        conn.execute(f"UPDATE people SET {key} = ?, consent_updated_at = ? WHERE id = ?", (stored, moment, person_id))
        conn.execute(
            "INSERT INTO consent_history (id, person_id, field, value, source, origin, user_name, at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
            (new_id("consent"), person_id, key, str(value).lower(), body.source, origin, name, moment),
        )
        changed[key] = [before[key], value]
    if changed:
        audit.record(conn, who, "person", person_id, "consent", changed | {"source": [None, body.source]})
        from . import activities

        words = {"do_not_contact": "Do not contact", "do_not_email": "Do not email", "marketing_consent": "Marketing"}
        summary = ", ".join(
            f"{words[k]} {'on' if v[1] is True else 'off' if v[1] is False else v[1]}" for k, v in changed.items()
        )
        activities.add(
            conn,
            who,
            "system",
            subject=f"Contact permissions: {summary}",
            body=body.source,
            person_id=person_id,
            source_app=origin,
            user_name=name,
        )
        from .. import events

        events.emit(
            conn,
            "consent.changed",
            {
                "person_id": person_id,
                **consent_of(conn, person_id),
                "changed": sorted(changed),
                "source": body.source,
                "origin": origin,
            },
        )
        if body.do_not_contact or body.do_not_email or body.marketing_consent == "withdrawn":
            emails = [
                r["email"] for r in conn.execute("SELECT email FROM person_emails WHERE person_id = ?", (person_id,))
            ]
            events.emit(
                conn, "suppression.changed", {"person_id": person_id, "emails": emails, **consent_of(conn, person_id)}
            )
        if body.do_not_contact or body.do_not_email:
            from .sequences import stop_for_person

            stop_for_person(conn, person_id, "do_not_contact")
    return bool(changed)


def consent_history(conn: sqlite3.Connection, person_id: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT field, value, source, origin, user_name, at FROM consent_history WHERE person_id = ?"
        " ORDER BY at DESC, id DESC",
        (person_id,),
    ).fetchall()
    return [dict(r) for r in rows]


# Used by the person form: a quick label for an organisation link.
class OrgLink(Strict):
    organisation_id: str
    role: Short = ""
