"""/api/v1/stages, /tags and /fields: how contacts are grouped and described."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Query, Response
from pydantic import Field

from ..db import transaction
from ..deps import Db, OwnerKey, ReadKey, WriteKey
from ..repositories import model
from ..schemas import Strict

router = APIRouter(tags=["Stages, tags and fields"])


@router.get("/stages", summary="Lifecycle stages, in order, with how many people are in each")
def list_stages(conn: Db, _: ReadKey) -> dict[str, Any]:
    return {"data": model.stages(conn)}


@router.post("/stages", status_code=201, summary="Add a stage (owners)")
def create_stage(body: model.StageIn, conn: Db, _: OwnerKey) -> dict[str, Any]:
    with transaction(conn):
        model.create_stage(conn, body)
    return {"data": model.stages(conn)}


@router.patch("/stages/{stage_id}", summary="Rename, recolour or move a stage (owners)")
def update_stage(stage_id: str, body: model.StageUpdate, conn: Db, _: OwnerKey) -> dict[str, Any]:
    with transaction(conn):
        model.update_stage(conn, stage_id, body)
    return {"data": model.stages(conn)}


@router.delete("/stages/{stage_id}", summary="Remove a stage, moving its people (owners)")
def delete_stage(
    stage_id: str,
    conn: Db,
    _: OwnerKey,
    move_to: Annotated[str | None, Query(description="Stage to move its people to; none leaves them without")] = None,
) -> dict[str, Any]:
    with transaction(conn):
        model.delete_stage(conn, stage_id, move_to)
    return {"data": model.stages(conn)}


class TagRename(Strict):
    name: Annotated[str, Field(min_length=1, max_length=50)]


@router.get("/tags", summary="Every tag, with how often it's used")
def list_tags(conn: Db, _: ReadKey) -> dict[str, Any]:
    return {"data": model.all_tags(conn)}


@router.patch("/tags/{tag_id}", summary="Rename a tag (onto an existing one merges them)")
def rename_tag(tag_id: str, body: TagRename, conn: Db, _: WriteKey) -> dict[str, Any]:
    with transaction(conn):
        model.rename_tag(conn, tag_id, body.name)
    return {"data": model.all_tags(conn)}


@router.delete("/tags/{tag_id}", status_code=204, summary="Delete a tag everywhere")
def delete_tag(tag_id: str, conn: Db, _: WriteKey) -> Response:
    with transaction(conn):
        model.delete_tag(conn, tag_id)
    return Response(status_code=204)


@router.get("/fields", summary="Custom fields")
def list_fields(conn: Db, _: ReadKey, entity: str | None = None, archived: bool = False) -> dict[str, Any]:
    return {"data": model.fields(conn, entity, archived)}


@router.post("/fields", status_code=201, summary="Add a custom field (owners)")
def create_field(body: model.FieldIn, conn: Db, _: OwnerKey) -> dict[str, Any]:
    with transaction(conn):
        field_id = model.create_field(conn, body)
    return next(f for f in model.fields(conn, body.entity) if f["id"] == field_id)


@router.patch("/fields/{field_id}", summary="Change, move or archive a custom field (owners)")
def update_field(field_id: str, body: model.FieldUpdate, conn: Db, _: OwnerKey) -> dict[str, Any]:
    with transaction(conn):
        return model.update_field(conn, field_id, body)


@router.delete("/fields/{field_id}", status_code=204, summary="Delete a custom field and its values (owners)")
def delete_field(field_id: str, conn: Db, _: OwnerKey) -> Response:
    with transaction(conn):
        model.delete_field(conn, field_id)
    return Response(status_code=204)
