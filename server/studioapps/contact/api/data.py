"""/api/v1: importing, exporting, duplicates, search and saved filters."""

from __future__ import annotations

import json
from typing import Annotated, Any, Literal

from fastapi import APIRouter, File, Query, Request, Response, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import Field

from .. import tenancy
from ..db import now, transaction
from ..deps import Db, MainDb, ReadKey, WriteKey
from ..errors import ProblemError, not_found
from ..ids import new_id
from ..repositories import exporter, importer, merge, people, rules
from ..repositories.people import display_of
from ..schemas import Strict

router = APIRouter(tags=["Import, export and search"])


# ---------------------------------------------------------------------------
# Import


@router.post("/import", status_code=201, summary="Upload a CSV of people (step 1: see its columns)")
async def upload(conn: Db, who: WriteKey, file: Annotated[UploadFile, File()]) -> dict[str, Any]:
    content = importer.decode(await file.read())
    with transaction(conn):
        return importer.upload(conn, who, file.filename or "import.csv", content)


@router.post("/import/{import_id}/run", summary="Import it (step 2), or check it first with dry_run")
def run_import(import_id: str, body: importer.RunIn, conn: Db, who: WriteKey) -> dict[str, Any]:
    conn.execute("BEGIN IMMEDIATE")
    try:
        result = importer.run(conn, who, import_id, body)
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("ROLLBACK" if body.dry_run else "COMMIT")
    return result | {"dry_run": body.dry_run}


# ---------------------------------------------------------------------------
# Export


def _owner_names(main: Any, who: Any) -> dict[str, str]:
    return {m["id"]: m["name"] or m["email"] for m in tenancy.members(main, who.account_id)}


def _download(stream: Any, name: str) -> StreamingResponse:
    return StreamingResponse(
        stream,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{name}-{now()[:10]}.csv"'},
    )


@router.get("/export/people.csv", summary="People as CSV (takes the same filters as the list)")
def export_people(
    request: Request,
    conn: Db,
    main: MainDb,
    who: ReadKey,
    q: str = "",
    owner: str | None = None,
    order: str = "name",
    rules_json: Annotated[str | None, Query(alias="rules")] = None,
) -> StreamingResponse:
    filters = {k: v for k, v in request.query_params.items() if k in people.FILTERS}
    stream = exporter.people_csv(
        conn, _owner_names(main, who), q=q, owner=owner, order=order, filters=filters, rules=rules.parse(rules_json)
    )
    return _download(stream, "people")


@router.get("/export/organisations.csv", summary="Organisations as CSV")
def export_organisations(conn: Db, main: MainDb, who: ReadKey, q: str = "") -> StreamingResponse:
    return _download(exporter.organisations_csv(conn, _owner_names(main, who), q=q), "organisations")


@router.get("/export/deals.csv", summary="Deals as CSV")
def export_deals(
    conn: Db, main: MainDb, who: ReadKey, status: Literal["open", "won", "lost", "all"] = "all"
) -> StreamingResponse:
    return _download(exporter.deals_csv(conn, _owner_names(main, who), status=status), "deals")


# ---------------------------------------------------------------------------
# Duplicates


@router.get("/duplicates", summary="People who look like the same person")
def find_duplicates(conn: Db, _: ReadKey) -> dict[str, Any]:
    return {"data": merge.duplicates(conn)}


@router.post("/people/merge", summary="Merge people into one")
def merge_people(body: merge.MergeIn, conn: Db, who: WriteKey) -> dict[str, Any]:
    with transaction(conn):
        merge.merge(conn, who, body)
    return people.view(conn, body.keep_id)


# ---------------------------------------------------------------------------
# Search


@router.get("/search", summary="Search people, organisations, deals and notes at once")
def search(conn: Db, _: ReadKey, q: Annotated[str, Query(min_length=1, max_length=200)]) -> dict[str, Any]:
    term = f"%{q.strip().casefold()}%"
    from ..paging import Page

    found_people = people.list_people(conn, Page(cursor=None, limit=6), q=q)["data"]
    found_orgs = [
        {"id": r["id"], "name": r["name"], "website": r["website"]}
        for r in conn.execute(
            "SELECT id, name, website FROM organisations WHERE deleted_at IS NULL AND (sort_name LIKE ?"
            " OR lower(website) LIKE ? OR lower(email) LIKE ?) ORDER BY sort_name LIMIT 6",
            (term, term, term),
        )
    ]
    found_deals = [
        {"id": r["id"], "title": r["title"], "status": r["status"]}
        for r in conn.execute(
            "SELECT id, title, status FROM deals WHERE deleted_at IS NULL AND lower(title) LIKE ?"
            " ORDER BY status = 'open' DESC, created_at DESC LIMIT 6",
            (term,),
        )
    ]
    notes = []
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
        notes.append(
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
    return {"people": found_people, "organisations": found_orgs, "deals": found_deals, "notes": notes}


# ---------------------------------------------------------------------------
# Saved filters


class FilterIn(Strict):
    name: Annotated[str, Field(min_length=1, max_length=100)]
    definition: rules.Definition
    q: Annotated[str, Field(max_length=200)] = ""
    order: Annotated[str, Field(max_length=20)] = "name"
    shared: bool = True


def _filter_row(r: Any) -> dict[str, Any]:
    data = json.loads(r["definition"])
    return {
        "id": r["id"],
        "name": r["name"],
        "definition": data.get("definition", {}),
        "q": data.get("q", ""),
        "order": data.get("order", "name"),
        "shared": bool(r["shared"]),
        "owner_user_id": r["owner_user_id"],
    }


@router.get("/filters", summary="Saved filters (yours and shared ones)")
def list_filters(conn: Db, who: ReadKey) -> dict[str, Any]:
    rows = conn.execute(
        "SELECT * FROM saved_filters WHERE shared = 1 OR owner_user_id = ? ORDER BY position, name", (who.id,)
    ).fetchall()
    return {"data": [_filter_row(r) for r in rows]}


@router.post("/filters", status_code=201, summary="Save a filter")
def save_filter(body: FilterIn, conn: Db, who: WriteKey) -> dict[str, Any]:
    rules.where(conn, body.definition)  # check it works before saving
    fid = new_id("filter")
    moment = now()
    payload = json.dumps({"definition": body.definition.model_dump(), "q": body.q, "order": body.order})
    with transaction(conn):
        conn.execute(
            "INSERT INTO saved_filters (id, name, definition, shared, owner_user_id, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?)",
            (fid, body.name, payload, int(body.shared), who.id, moment, moment),
        )
    return _filter_row(conn.execute("SELECT * FROM saved_filters WHERE id = ?", (fid,)).fetchone())


@router.put("/filters/{filter_id}", summary="Change a saved filter")
def update_filter(filter_id: str, body: FilterIn, conn: Db, who: WriteKey) -> dict[str, Any]:
    rules.where(conn, body.definition)
    payload = json.dumps({"definition": body.definition.model_dump(), "q": body.q, "order": body.order})
    with transaction(conn):
        done = conn.execute(
            "UPDATE saved_filters SET name = ?, definition = ?, shared = ?, updated_at = ? WHERE id = ?",
            (body.name, payload, int(body.shared), now(), filter_id),
        ).rowcount
    if not done:
        raise not_found("Filter", filter_id)
    return _filter_row(conn.execute("SELECT * FROM saved_filters WHERE id = ?", (filter_id,)).fetchone())


@router.delete("/filters/{filter_id}", status_code=204, summary="Delete a saved filter")
def delete_filter(filter_id: str, conn: Db, who: WriteKey) -> Response:
    row = conn.execute("SELECT owner_user_id FROM saved_filters WHERE id = ?", (filter_id,)).fetchone()
    if row is None:
        raise not_found("Filter", filter_id)
    if row["owner_user_id"] != who.id and not who.is_owner:
        raise ProblemError(403, "not-yours", "Only its maker or an owner can delete this filter", None)
    with transaction(conn):
        conn.execute("DELETE FROM saved_filters WHERE id = ?", (filter_id,))
    return Response(status_code=204)
