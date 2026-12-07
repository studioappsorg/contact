"""Filter rules for the people list: "Leads with no activity in 14 days", "Clients in WA".

A definition is {"match": "all" | "any", "rules": [{"field", "op", "value"}]}. Each rule
becomes a SQL condition on the people table (alias p); custom fields use "field:<key>".
"""

from __future__ import annotations

import json
import sqlite3
from datetime import UTC, datetime, timedelta
from typing import Annotated, Any, Literal

from pydantic import Field

from ..errors import ProblemError
from ..schemas import Strict, phone_digits


class Rule(Strict):
    field: Annotated[str, Field(min_length=1, max_length=80)]
    op: Annotated[str, Field(min_length=1, max_length=30)]
    value: Any = None


class Definition(Strict):
    match: Literal["all", "any"] = "all"
    rules: list[Rule] = Field(default_factory=list, max_length=30)


def _days_ago(value: Any) -> str:
    try:
        days = int(value)
    except (TypeError, ValueError):
        raise ProblemError(422, "bad-rule", "Give a number of days", None) from None
    return (datetime.now(UTC) - timedelta(days=days)).isoformat(timespec="milliseconds").replace("+00:00", "Z")


def _text(column: str, op: str, value: Any) -> tuple[str, list[Any]]:
    text = str(value or "").strip().lower()
    if op == "contains":
        return f"lower({column}) LIKE ?", [f"%{text}%"]
    if op == "is":
        return f"lower({column}) = ?", [text]
    if op == "empty":
        return f"COALESCE({column}, '') = ''", []
    if op == "not_empty":
        return f"COALESCE({column}, '') != ''", []
    raise ProblemError(422, "bad-rule", "Unknown condition", f"{op!r} doesn't apply to text.")


def _date_column(column: str, op: str, value: Any) -> tuple[str, list[Any]]:
    if op == "within_days":
        return f"{column} >= ?", [_days_ago(value)]
    if op == "older_than_days":  # includes never
        return f"({column} IS NULL OR {column} < ?)", [_days_ago(value)]
    if op == "never":
        return f"{column} IS NULL", []
    if op == "before":
        return f"{column} < ?", [str(value)]
    if op == "after":
        return f"{column} >= ?", [str(value)]
    raise ProblemError(422, "bad-rule", "Unknown condition", f"{op!r} doesn't apply to dates.")


def _custom(conn: sqlite3.Connection, key: str, op: str, value: Any) -> tuple[str, list[Any]]:
    row = conn.execute(
        "SELECT id, type FROM custom_fields WHERE entity = 'person' AND key = ? AND archived_at IS NULL", (key,)
    ).fetchone()
    if row is None:
        raise ProblemError(422, "bad-rule", "Unknown field", f"There's no person field called {key!r}.")
    sub = "(SELECT value FROM custom_values v WHERE v.entity = 'person' AND v.entity_id = p.id AND v.field_id = ?)"
    params: list[Any] = [row["id"]]
    if op == "empty":
        return f"{sub} IS NULL", params
    if op == "not_empty":
        return f"{sub} IS NOT NULL", params
    kind = row["type"]
    if kind in ("number",):
        number = float(value)
        ops = {"gt": ">", "lt": "<", "is": "="}
        if op not in ops:
            raise ProblemError(422, "bad-rule", "Unknown condition", f"{op!r} doesn't apply to numbers.")
        return f"CAST({sub} AS REAL) {ops[op]} ?", [*params, number]
    if kind == "yesno":
        return f"{sub} = ?", [*params, json.dumps(bool(value) if not isinstance(value, str) else value == "yes")]
    if kind == "date":
        ops = {"before": "<", "after": ">=", "is": "="}
        if op not in ops:
            raise ProblemError(422, "bad-rule", "Unknown condition", f"{op!r} doesn't apply to dates.")
        return f"json_extract({sub}, '$') {ops[op]} ?", [*params, str(value)]
    text = str(value or "").lower()
    if op == "contains":
        return f"lower(json_extract({sub}, '$')) LIKE ?", [*params, f"%{text}%"]
    if op == "is":
        return f"lower(json_extract({sub}, '$')) = ?", [*params, text]
    raise ProblemError(422, "bad-rule", "Unknown condition", f"{op!r} doesn't apply to text.")


def condition(conn: sqlite3.Connection, rule: Rule) -> tuple[str, list[Any]]:
    from .people import FILTERS

    f, op, value = rule.field, rule.op, rule.value
    negate = op.startswith("not_") and f in ("stage", "tag", "organisation", "owner")
    base_op = op[4:] if negate else op
    sql: str
    params: list[Any]
    if f in ("stage", "tag", "organisation", "consent") and base_op == "is":
        sql, params = FILTERS[f](str(value or ""))
    elif f == "owner" and base_op == "is":
        sql, params = (
            ("p.owner_user_id IS NULL", []) if value in (None, "", "none") else ("p.owner_user_id = ?", [value])
        )
    elif f in ("first_name", "last_name", "job_title", "source", "timezone"):
        sql, params = _text(f"p.{f}", op, value)
    elif f == "name":
        sql, params = _text("p.sort_name", op, value)
    elif f == "email":
        if op in ("empty", "not_empty"):
            exists = "EXISTS (SELECT 1 FROM person_emails e WHERE e.person_id = p.id)"
            sql, params = (f"NOT {exists}" if op == "empty" else exists), []
        else:
            sql, params = (
                "EXISTS (SELECT 1 FROM person_emails e WHERE e.person_id = p.id AND e.email LIKE ?)",
                [f"%{str(value or '').strip().lower()}%"],
            )
    elif f == "phone":
        if op in ("empty", "not_empty"):
            exists = "EXISTS (SELECT 1 FROM person_phones h WHERE h.person_id = p.id)"
            sql, params = (f"NOT {exists}" if op == "empty" else exists), []
        else:
            sql, params = (
                "EXISTS (SELECT 1 FROM person_phones h WHERE h.person_id = p.id AND h.digits LIKE ?)",
                [f"%{phone_digits(str(value or '')).lstrip('0')}%"],
            )
    elif f in ("city", "region", "postcode", "country"):
        inner, params = _text(f"a.{f}", "contains" if op == "contains" else "is", value)
        sql = f"EXISTS (SELECT 1 FROM addresses a WHERE a.owner_type = 'person' AND a.owner_id = p.id AND {inner})"
    elif f in ("created_at", "updated_at", "last_activity_at"):
        sql, params = _date_column(f"p.{f}", op, value)
    elif f == "open_deals":
        exists = (
            "EXISTS (SELECT 1 FROM deals d WHERE d.person_id = p.id AND d.status = 'open' AND d.deleted_at IS NULL)"
        )
        sql, params = (exists if value in (True, "yes", 1, "1") else f"NOT {exists}"), []
    elif f == "open_tasks":
        exists = (
            "EXISTS (SELECT 1 FROM tasks t WHERE t.person_id = p.id AND t.status = 'open' AND t.deleted_at IS NULL)"
        )
        sql, params = (exists if value in (True, "yes", 1, "1") else f"NOT {exists}"), []
    elif f.startswith("field:"):
        sql, params = _custom(conn, f[6:], op, value)
    else:
        raise ProblemError(422, "bad-rule", "Unknown filter field", f"Can't filter on {f!r}.")
    return (f"NOT ({sql})", params) if negate else (sql, params)


def where(conn: sqlite3.Connection, definition: Definition) -> tuple[str, list[Any]]:
    if not definition.rules:
        return "", []
    parts: list[str] = []
    params: list[Any] = []
    for rule in definition.rules:
        sql, extra = condition(conn, rule)
        parts.append(f"({sql})")
        params += extra
    joiner = " AND " if definition.match == "all" else " OR "
    return f"({joiner.join(parts)})", params


def parse(raw: str | None) -> Definition | None:
    if not raw:
        return None
    try:
        return Definition.model_validate_json(raw)
    except ValueError as exc:
        raise ProblemError(422, "bad-rules", "The filter isn't valid", str(exc)[:300]) from None
