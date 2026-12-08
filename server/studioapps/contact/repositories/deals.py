"""Deals: what you're trying to win, moving through the pipeline."""

from __future__ import annotations

import sqlite3
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from typing import Annotated, Any, Literal

from pydantic import Field, field_validator

from .. import audit, events
from ..auth import Principal
from ..db import now
from ..errors import ProblemError, not_found
from ..ids import new_id
from ..paging import Page, after_clause
from ..schemas import Long, Short, Strict
from . import activities

Money = Annotated[Decimal, Field(ge=0, le=Decimal("999999999999"), max_digits=15, decimal_places=2)]


def _date(value: str | None) -> str | None:
    if value in (None, ""):
        return None
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError:
        raise ValueError("Use a date like 2026-12-01") from None


class DealIn(Strict):
    title: Short = Field(min_length=1)
    person_id: str | None = None
    organisation_id: str | None = None
    value: Money = Decimal(0)
    currency: Annotated[str, Field(min_length=3, max_length=3)] | None = None
    """Defaults to the account's currency."""
    expected_close: str | None = None
    stage_id: str | None = None
    """Defaults to the first open stage."""
    owner_user_id: str | None = None
    notes: Long = ""

    @field_validator("expected_close")
    @classmethod
    def _close(cls, value: str | None) -> str | None:
        return _date(value)


class DealUpdate(Strict):
    title: Annotated[str, Field(min_length=1, max_length=200)] | None = None
    person_id: str | None = None
    organisation_id: str | None = None
    value: Money | None = None
    currency: Annotated[str, Field(min_length=3, max_length=3)] | None = None
    expected_close: str | None = None
    owner_user_id: str | None = None
    notes: Long | None = None

    @field_validator("expected_close")
    @classmethod
    def _close(cls, value: str | None) -> str | None:
        return _date(value)


class MoveIn(Strict):
    stage_id: str
    before_id: str | None = None
    """Place it above this deal on the board; at the bottom when left out."""
    lost_reason: Annotated[str, Field(max_length=200)] = ""


class LostIn(Strict):
    reason: Annotated[str, Field(min_length=1, max_length=200)]


class StageIn(Strict):
    name: Annotated[str, Field(min_length=1, max_length=60)]
    probability: Annotated[int, Field(ge=0, le=100)] = 0


class StageUpdate(Strict):
    name: Annotated[str, Field(min_length=1, max_length=60)] | None = None
    probability: Annotated[int, Field(ge=0, le=100)] | None = None
    position: int | None = None


def cents(value: Decimal) -> int:
    return int((value * 100).quantize(Decimal(1), rounding=ROUND_HALF_UP))


def money(value_cents: int) -> float:
    return value_cents / 100


# ---------------------------------------------------------------------------
# Pipeline stages


def stages(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT s.*, COUNT(d.id) AS deals, COALESCE(SUM(d.value_cents), 0) AS total_cents"
        " FROM pipeline_stages s LEFT JOIN deals d ON d.stage_id = s.id AND d.deleted_at IS NULL"
        "  AND (s.kind = 'open' OR d.closed_at >= ?)"
        " GROUP BY s.id ORDER BY s.position, s.name",
        ((date.today() - timedelta(days=30)).isoformat(),),
    ).fetchall()
    return [
        {
            "id": r["id"],
            "name": r["name"],
            "position": r["position"],
            "probability": r["probability"],
            "kind": r["kind"],
            "deals": r["deals"],
            "total": money(r["total_cents"]),
        }
        for r in rows
    ]


def _stage(conn: sqlite3.Connection, stage_id: str) -> sqlite3.Row:
    row: sqlite3.Row | None = conn.execute("SELECT * FROM pipeline_stages WHERE id = ?", (stage_id,)).fetchone()
    if row is None:
        raise ProblemError(422, "unknown-stage", "Unknown pipeline stage", f"No stage with id {stage_id}.")
    return row


def _renumber_open(conn: sqlite3.Connection, order: list[str]) -> None:
    for i, sid in enumerate(order):
        conn.execute("UPDATE pipeline_stages SET position = ? WHERE id = ?", (i, sid))


def _open_order(conn: sqlite3.Connection) -> list[str]:
    return [r["id"] for r in conn.execute("SELECT id FROM pipeline_stages WHERE kind = 'open' ORDER BY position")]


def create_stage(conn: sqlite3.Connection, body: StageIn) -> str:
    sid = new_id("pipeline_stage")
    order = _open_order(conn)
    conn.execute(
        "INSERT INTO pipeline_stages (id, name, position, probability, kind) VALUES (?, ?, ?, ?, 'open')",
        (sid, body.name, len(order), body.probability),
    )
    return sid


def update_stage(conn: sqlite3.Connection, stage_id: str, body: StageUpdate) -> None:
    row = _stage(conn, stage_id)
    if body.name is not None:
        conn.execute("UPDATE pipeline_stages SET name = ? WHERE id = ?", (body.name, stage_id))
    if body.probability is not None and row["kind"] == "open":
        conn.execute("UPDATE pipeline_stages SET probability = ? WHERE id = ?", (body.probability, stage_id))
    if body.position is not None:
        if row["kind"] != "open":
            raise ProblemError(422, "fixed-stage", "Won and Lost always come last", None)
        order = _open_order(conn)
        order.remove(stage_id)
        order.insert(max(0, min(body.position, len(order))), stage_id)
        _renumber_open(conn, order)


def delete_stage(conn: sqlite3.Connection, stage_id: str, move_to: str | None) -> None:
    row = _stage(conn, stage_id)
    if row["kind"] != "open":
        raise ProblemError(422, "fixed-stage", "Won and Lost can't be removed", None)
    count = conn.execute(
        "SELECT COUNT(*) FROM deals WHERE stage_id = ? AND deleted_at IS NULL", (stage_id,)
    ).fetchone()[0]
    if count:
        if not move_to or move_to == stage_id or _stage(conn, move_to)["kind"] != "open":
            raise ProblemError(
                422, "move-deals", "Choose another open stage for its deals", f"{count} deals are in it."
            )
        conn.execute("UPDATE deals SET stage_id = ? WHERE stage_id = ?", (move_to, stage_id))
    conn.execute("DELETE FROM pipeline_stages WHERE id = ?", (stage_id,))
    if len(_open_order(conn)) == 0:
        raise ProblemError(422, "last-stage", "Keep at least one open stage", None)
    _renumber_open(conn, _open_order(conn))


def lost_reasons(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    return [dict(r) for r in conn.execute("SELECT id, name FROM lost_reasons ORDER BY position, name")]


def add_lost_reason(conn: sqlite3.Connection, name: str) -> None:
    position = conn.execute("SELECT COALESCE(MAX(position), -1) + 1 FROM lost_reasons").fetchone()[0]
    conn.execute(
        "INSERT OR IGNORE INTO lost_reasons (id, name, position) VALUES (?, ?, ?)",
        (new_id("lost_reason"), name.strip(), position),
    )


def delete_lost_reason(conn: sqlite3.Connection, reason_id: str) -> None:
    if not conn.execute("DELETE FROM lost_reasons WHERE id = ?", (reason_id,)).rowcount:
        raise not_found("Lost reason", reason_id)


# ---------------------------------------------------------------------------
# Deals


def _row(conn: sqlite3.Connection, deal_id: str) -> sqlite3.Row:
    row: sqlite3.Row | None = conn.execute(
        "SELECT * FROM deals WHERE id = ? AND deleted_at IS NULL", (deal_id,)
    ).fetchone()
    if row is None:
        raise not_found("Deal", deal_id)
    return row


def exists(conn: sqlite3.Connection, deal_id: str) -> None:
    _row(conn, deal_id)


def view_row(conn: sqlite3.Connection, row: sqlite3.Row) -> dict[str, Any]:
    stage = conn.execute(
        "SELECT id, name, kind, probability FROM pipeline_stages WHERE id = ?", (row["stage_id"],)
    ).fetchone()
    names = activities._names(conn, row)
    return {
        "id": row["id"],
        "title": row["title"],
        "person": names["person"],
        "organisation": names["organisation"],
        "value": money(row["value_cents"]),
        "currency": row["currency"],
        "expected_close": row["expected_close"],
        "stage": dict(stage) if stage else None,
        "position": row["position"],
        "owner_user_id": row["owner_user_id"],
        "status": row["status"],
        "lost_reason": row["lost_reason"],
        "notes": row["notes"],
        "closed_at": row["closed_at"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def view(conn: sqlite3.Connection, deal_id: str) -> dict[str, Any]:
    return view_row(conn, _row(conn, deal_id))


def _check_links(conn: sqlite3.Connection, person_id: str | None, org_id: str | None) -> None:
    if person_id:
        from .people import exists as person_exists

        person_exists(conn, person_id)
    if org_id:
        from .organisations import exists as org_exists

        org_exists(conn, org_id)


def _bottom(conn: sqlite3.Connection, stage_id: str) -> float:
    top = conn.execute(
        "SELECT MAX(position) FROM deals WHERE stage_id = ? AND deleted_at IS NULL", (stage_id,)
    ).fetchone()[0]
    return float(top or 0) + 1


def create(conn: sqlite3.Connection, who: Principal | None, body: DealIn) -> str:
    from ..api.settings import general

    _check_links(conn, body.person_id, body.organisation_id)
    stage_id = body.stage_id or _open_order(conn)[0]
    stage = _stage(conn, stage_id)
    if stage["kind"] != "open":
        raise ProblemError(422, "open-stage", "Start a deal in an open stage", None)
    deal_id = new_id("deal")
    moment = now()
    owner = body.owner_user_id or (who.id if who and who.kind == "user" else None)
    conn.execute(
        "INSERT INTO deals (id, title, person_id, organisation_id, value_cents, currency, expected_close, stage_id,"
        " position, owner_user_id, notes, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            deal_id,
            body.title,
            body.person_id,
            body.organisation_id,
            cents(body.value),
            (body.currency or general(conn).currency).upper(),
            body.expected_close,
            stage_id,
            _bottom(conn, stage_id),
            owner,
            body.notes,
            moment,
            moment,
        ),
    )
    audit.record(conn, who, "deal", deal_id, "created", {"title": [None, body.title]})
    activities.system(
        conn,
        who,
        f"Deal started: {body.title}",
        person_id=body.person_id,
        organisation_id=body.organisation_id,
        deal_id=deal_id,
    )
    events.emit(conn, "deal.created", view(conn, deal_id))
    return deal_id


def update(conn: sqlite3.Connection, who: Principal | None, deal_id: str, body: DealUpdate) -> None:
    row = _row(conn, deal_id)
    sent = body.model_dump(exclude_unset=True)
    _check_links(conn, sent.get("person_id"), sent.get("organisation_id"))
    if "title" in sent and not sent["title"]:
        raise ProblemError(422, "title-required", "A deal needs a title", None)
    if "value" in sent:
        sent["value_cents"] = cents(sent.pop("value") or Decimal(0))
    if sent.get("currency"):
        sent["currency"] = sent["currency"].upper()
    elif "currency" in sent:
        del sent["currency"]
    if "notes" in sent and sent["notes"] is None:
        sent["notes"] = ""
    if not sent:
        return
    before = dict(row)
    sets = ", ".join(f"{k} = ?" for k in sent)
    conn.execute(f"UPDATE deals SET {sets}, updated_at = ? WHERE id = ?", (*sent.values(), now(), deal_id))
    changes = audit.diff({k: before.get(k) for k in sent}, sent)
    if changes:
        audit.record(conn, who, "deal", deal_id, "updated", changes)


def move(conn: sqlite3.Connection, who: Principal | None, deal_id: str, body: MoveIn) -> None:
    row = _row(conn, deal_id)
    target = _stage(conn, body.stage_id)
    if body.before_id:
        before = conn.execute(
            "SELECT position FROM deals WHERE id = ? AND stage_id = ? AND deleted_at IS NULL",
            (body.before_id, body.stage_id),
        ).fetchone()
        if before is None:
            raise not_found("Deal", body.before_id)
        above = conn.execute(
            "SELECT MAX(position) FROM deals WHERE stage_id = ? AND position < ? AND deleted_at IS NULL AND id != ?",
            (body.stage_id, before["position"], deal_id),
        ).fetchone()[0]
        position = (float(above) + before["position"]) / 2 if above is not None else before["position"] - 1
    else:
        position = _bottom(conn, body.stage_id) if row["stage_id"] != body.stage_id else row["position"]
    if target["kind"] == "lost" and row["status"] != "lost" and not body.lost_reason.strip():
        raise ProblemError(422, "reason-required", "Say why it was lost", "Send lost_reason.")
    _set_stage(conn, who, row, target, position, body.lost_reason)


def _set_stage(
    conn: sqlite3.Connection,
    who: Principal | None,
    row: sqlite3.Row,
    target: sqlite3.Row,
    position: float,
    lost_reason: str = "",
) -> None:
    deal_id = row["id"]
    status = target["kind"]
    moment = now()
    closed_at = row["closed_at"] if status == row["status"] else (moment if status != "open" else None)
    conn.execute(
        "UPDATE deals SET stage_id = ?, position = ?, status = ?, closed_at = ?, lost_reason = ?, updated_at = ?"
        " WHERE id = ?",
        (target["id"], position, status, closed_at, lost_reason.strip() if status == "lost" else "", moment, deal_id),
    )
    if target["id"] == row["stage_id"]:
        return
    old = _stage(conn, row["stage_id"])["name"]
    audit.record(conn, who, "deal", deal_id, "moved", {"stage": [old, target["name"]]})
    if status in ("won", "lost"):
        from .sequences import stop_for_deal

        stop_for_deal(conn, deal_id, row["person_id"])
    if status == "won":
        subject = f"Deal won: {row['title']}"
    elif status == "lost":
        subject = f"Deal lost: {row['title']}" + (f" ({lost_reason.strip()})" if lost_reason.strip() else "")
    elif row["status"] != "open":
        subject = f"Deal reopened: {row['title']}"
    else:
        subject = f"Deal moved to {target['name']}: {row['title']}"
    activities.system(
        conn,
        who,
        subject,
        person_id=row["person_id"],
        organisation_id=row["organisation_id"],
        deal_id=deal_id,
        payload={"from": old, "to": target["name"]},
    )
    if status in ("won", "lost"):
        events.emit(conn, f"deal.{status}", view(conn, deal_id))
    elif row["status"] != "open":
        events.emit(conn, "deal.reopened", view(conn, deal_id))


def won(conn: sqlite3.Connection, who: Principal | None, deal_id: str) -> None:
    row = _row(conn, deal_id)
    target = conn.execute("SELECT * FROM pipeline_stages WHERE kind = 'won' LIMIT 1").fetchone()
    _set_stage(conn, who, row, target, _bottom(conn, target["id"]))


def lost(conn: sqlite3.Connection, who: Principal | None, deal_id: str, reason: str) -> None:
    row = _row(conn, deal_id)
    target = conn.execute("SELECT * FROM pipeline_stages WHERE kind = 'lost' LIMIT 1").fetchone()
    _set_stage(conn, who, row, target, _bottom(conn, target["id"]), reason)


def reopen(conn: sqlite3.Connection, who: Principal | None, deal_id: str) -> None:
    row = _row(conn, deal_id)
    if row["status"] == "open":
        return
    target = _stage(conn, _open_order(conn)[-1])
    _set_stage(conn, who, row, target, _bottom(conn, target["id"]))


def delete(conn: sqlite3.Connection, who: Principal | None, deal_id: str) -> None:
    row = _row(conn, deal_id)
    conn.execute("UPDATE deals SET deleted_at = ? WHERE id = ?", (now(), deal_id))
    audit.record(conn, who, "deal", deal_id, "deleted", {"title": [row["title"], None]})


def board(conn: sqlite3.Connection, owner: str | None = None, closed_days: int = 30) -> list[dict[str, Any]]:
    """Every stage with its deals: all open deals, and deals won or lost in the last `closed_days` days."""
    since = (date.today() - timedelta(days=closed_days)).isoformat()
    result = []
    for stage in stages(conn):
        where = "stage_id = ? AND deleted_at IS NULL"
        params: list[Any] = [stage["id"]]
        if stage["kind"] != "open":
            where += " AND closed_at >= ?"
            params.append(since)
        if owner:
            where += " AND owner_user_id = ?"
            params.append(owner)
        rows = conn.execute(f"SELECT * FROM deals WHERE {where} ORDER BY position, created_at", params).fetchall()
        deals = [view_row(conn, r) for r in rows]
        result.append(stage | {"deals": deals, "total": sum(d["value"] for d in deals), "count": len(deals)})
    return result


def list_deals(
    conn: sqlite3.Connection,
    page: Page,
    *,
    status: Literal["open", "won", "lost", "all"] = "open",
    q: str = "",
    owner: str | None = None,
    stage_id: str | None = None,
    person_id: str | None = None,
    organisation_id: str | None = None,
) -> dict[str, Any]:
    where = "d.deleted_at IS NULL"
    params: list[Any] = []
    if status != "all":
        where += " AND d.status = ?"
        params.append(status)
    if q.strip():
        where += " AND lower(d.title) LIKE ?"
        params.append(f"%{q.strip().casefold()}%")
    for column, value in (("owner_user_id", owner), ("stage_id", stage_id), ("person_id", person_id)):
        if value:
            where += f" AND d.{column} = ?"
            params.append(value)
    if organisation_id:
        where += (
            " AND (d.organisation_id = ? OR d.person_id IN"
            " (SELECT person_id FROM person_organisations WHERE organisation_id = ?))"
        )
        params += [organisation_id, organisation_id]
    clause, extra = after_clause(["d.created_at", "d.id"], page.after, descending=True)
    rows = conn.execute(
        f"SELECT d.* FROM deals d WHERE {where}{clause} ORDER BY d.created_at DESC, d.id DESC LIMIT ? OFFSET ?",
        (*params, *extra, *page.window),
    ).fetchall()
    result = page.result([view_row(conn, r) for r in rows], ["created_at", "id"])
    return result | page.total(conn, f"deals d WHERE {where}", params)


def for_contact(
    conn: sqlite3.Connection, person_id: str | None = None, org_id: str | None = None
) -> list[dict[str, Any]]:
    if person_id:
        rows = conn.execute(
            "SELECT * FROM deals WHERE person_id = ? AND deleted_at IS NULL"
            " ORDER BY status = 'open' DESC, created_at DESC",
            (person_id,),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM deals WHERE deleted_at IS NULL AND (organisation_id = ? OR person_id IN"
            " (SELECT person_id FROM person_organisations WHERE organisation_id = ?))"
            " ORDER BY status = 'open' DESC, created_at DESC",
            (org_id, org_id),
        ).fetchall()
    return [view_row(conn, r) for r in rows]
