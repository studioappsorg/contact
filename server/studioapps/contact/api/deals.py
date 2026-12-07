"""/api/v1/deals and /pipeline: deals, the board, and the pipeline's stages."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query, Response
from pydantic import Field

from .. import audit
from ..db import transaction
from ..deps import Db, OwnerKey, ReadKey, WriteKey
from ..paging import Paging
from ..repositories import activities, deals
from ..schemas import Strict

router = APIRouter(tags=["Deals"])


@router.get("/pipeline", summary="The pipeline's stages, with open deal counts and totals")
def pipeline(conn: Db, _: ReadKey) -> dict[str, Any]:
    return {"data": deals.stages(conn), "lost_reasons": deals.lost_reasons(conn)}


@router.post("/pipeline/stages", status_code=201, summary="Add a stage (owners)")
def add_stage(body: deals.StageIn, conn: Db, _: OwnerKey) -> dict[str, Any]:
    with transaction(conn):
        deals.create_stage(conn, body)
    return pipeline(conn, _)


@router.patch("/pipeline/stages/{stage_id}", summary="Rename, re-weight or move a stage (owners)")
def change_stage(stage_id: str, body: deals.StageUpdate, conn: Db, _: OwnerKey) -> dict[str, Any]:
    with transaction(conn):
        deals.update_stage(conn, stage_id, body)
    return pipeline(conn, _)


@router.delete("/pipeline/stages/{stage_id}", summary="Remove a stage, moving its deals (owners)")
def remove_stage(stage_id: str, conn: Db, _: OwnerKey, move_to: str | None = None) -> dict[str, Any]:
    with transaction(conn):
        deals.delete_stage(conn, stage_id, move_to)
    return pipeline(conn, _)


class ReasonIn(Strict):
    name: Annotated[str, Field(min_length=1, max_length=100)]


@router.post("/pipeline/lost-reasons", status_code=201, summary="Add a lost reason (owners)")
def add_reason(body: ReasonIn, conn: Db, _: OwnerKey) -> dict[str, Any]:
    with transaction(conn):
        deals.add_lost_reason(conn, body.name)
    return pipeline(conn, _)


@router.delete("/pipeline/lost-reasons/{reason_id}", summary="Remove a lost reason (owners)")
def remove_reason(reason_id: str, conn: Db, _: OwnerKey) -> dict[str, Any]:
    with transaction(conn):
        deals.delete_lost_reason(conn, reason_id)
    return pipeline(conn, _)


@router.get("/deals/board", summary="The board: every stage with its deals")
def board(
    conn: Db,
    who: ReadKey,
    owner: Annotated[str | None, Query(description="`me` or a user id")] = None,
    closed_days: Annotated[int, Query(ge=0, le=3650)] = 30,
) -> dict[str, Any]:
    if owner == "me":
        owner = who.id
    return {"data": deals.board(conn, owner, closed_days)}


@router.get("/deals", summary="List deals")
def list_deals(
    conn: Db,
    who: ReadKey,
    page: Paging,
    status: Literal["open", "won", "lost", "all"] = "open",
    q: Annotated[str, Query(max_length=200)] = "",
    owner: str | None = None,
    stage_id: str | None = None,
    person_id: str | None = None,
    organisation_id: str | None = None,
) -> dict[str, Any]:
    if owner == "me":
        owner = who.id
    return deals.list_deals(
        conn,
        page,
        status=status,
        q=q,
        owner=owner,
        stage_id=stage_id,
        person_id=person_id,
        organisation_id=organisation_id,
    )


@router.post("/deals", status_code=201, summary="Start a deal")
def create_deal(body: deals.DealIn, conn: Db, who: WriteKey) -> dict[str, Any]:
    with transaction(conn):
        deal_id = deals.create(conn, who, body)
    return deals.view(conn, deal_id)


@router.get("/deals/{deal_id}", summary="A deal")
def get_deal(deal_id: str, conn: Db, _: ReadKey) -> dict[str, Any]:
    return deals.view(conn, deal_id)


@router.patch("/deals/{deal_id}", summary="Change a deal")
def update_deal(deal_id: str, body: deals.DealUpdate, conn: Db, who: WriteKey) -> dict[str, Any]:
    with transaction(conn):
        deals.update(conn, who, deal_id, body)
    return deals.view(conn, deal_id)


@router.post("/deals/{deal_id}/move", summary="Move a deal to a stage (and place on the board)")
def move_deal(deal_id: str, body: deals.MoveIn, conn: Db, who: WriteKey) -> dict[str, Any]:
    with transaction(conn):
        deals.move(conn, who, deal_id, body)
    return deals.view(conn, deal_id)


@router.post("/deals/{deal_id}/won", summary="Mark a deal won")
def won(deal_id: str, conn: Db, who: WriteKey) -> dict[str, Any]:
    with transaction(conn):
        deals.won(conn, who, deal_id)
    return deals.view(conn, deal_id)


@router.post("/deals/{deal_id}/lost", summary="Mark a deal lost, with a reason")
def lost(deal_id: str, body: deals.LostIn, conn: Db, who: WriteKey) -> dict[str, Any]:
    with transaction(conn):
        deals.lost(conn, who, deal_id, body.reason)
    return deals.view(conn, deal_id)


@router.post("/deals/{deal_id}/reopen", summary="Reopen a won or lost deal")
def reopen(deal_id: str, conn: Db, who: WriteKey) -> dict[str, Any]:
    with transaction(conn):
        deals.reopen(conn, who, deal_id)
    return deals.view(conn, deal_id)


@router.delete("/deals/{deal_id}", status_code=204, summary="Delete a deal")
def delete_deal(deal_id: str, conn: Db, who: WriteKey) -> Response:
    with transaction(conn):
        deals.delete(conn, who, deal_id)
    return Response(status_code=204)


@router.get("/deals/{deal_id}/timeline", summary="A deal's timeline")
def deal_timeline(deal_id: str, conn: Db, _: ReadKey, page: Paging, types: str = "") -> dict[str, Any]:
    deals.exists(conn, deal_id)
    return activities.timeline(conn, page, deal_id=deal_id, types=[t for t in types.split(",") if t] or None)


@router.get("/deals/{deal_id}/history", summary="Every change to a deal")
def deal_history(deal_id: str, conn: Db, _: ReadKey) -> dict[str, Any]:
    deals.exists(conn, deal_id)
    return {"data": audit.history(conn, "deal", deal_id)}


@router.get("/people/{person_id}/deals", summary="A person's deals")
def person_deals(person_id: str, conn: Db, _: ReadKey) -> dict[str, Any]:
    from ..repositories.people import exists

    exists(conn, person_id)
    return {"data": deals.for_contact(conn, person_id=person_id)}


@router.get("/organisations/{org_id}/deals", summary="An organisation's deals, with its people's")
def organisation_deals(org_id: str, conn: Db, _: ReadKey) -> dict[str, Any]:
    from ..repositories.organisations import exists

    exists(conn, org_id)
    return {"data": deals.for_contact(conn, org_id=org_id)}
