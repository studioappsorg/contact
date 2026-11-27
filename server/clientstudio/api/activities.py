"""/api/v1/activities and the timelines: notes, calls, meetings and everything else that's happened."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Query, Response

from ..db import transaction
from ..deps import Db, ReadKey, WriteKey
from ..paging import Paging
from ..repositories import activities, people
from ..repositories import organisations as orgs

router = APIRouter(tags=["Timeline"])
Types = Annotated[str, Query(description="Comma-separated types, e.g. note,call")]


def _types(value: str) -> list[str] | None:
    found = [t.strip() for t in value.split(",") if t.strip()]
    return found or None


@router.post("/activities", status_code=201, summary="Log a note, call or meeting")
def create_activity(body: activities.ActivityIn, conn: Db, who: WriteKey) -> dict[str, Any]:
    with transaction(conn):
        activity_id = activities.create(conn, who, body)
    return activities.view(conn, activity_id)


@router.get("/activities/{activity_id}", summary="One timeline entry")
def get_activity(activity_id: str, conn: Db, _: ReadKey) -> dict[str, Any]:
    return activities.view(conn, activity_id)


@router.patch("/activities/{activity_id}", summary="Change a note, call or meeting")
def update_activity(activity_id: str, body: activities.ActivityUpdate, conn: Db, who: WriteKey) -> dict[str, Any]:
    with transaction(conn):
        activities.update(conn, who, activity_id, body)
    return activities.view(conn, activity_id)


@router.delete("/activities/{activity_id}", status_code=204, summary="Delete a note, call or meeting")
def delete_activity(activity_id: str, conn: Db, who: WriteKey) -> Response:
    with transaction(conn):
        activities.delete(conn, who, activity_id)
    return Response(status_code=204)


@router.get("/people/{person_id}/timeline", summary="A person's timeline, newest first")
def person_timeline(person_id: str, conn: Db, _: ReadKey, page: Paging, types: Types = "") -> dict[str, Any]:
    people.exists(conn, person_id)
    return activities.timeline(conn, page, person_id=person_id, types=_types(types))


@router.get("/organisations/{org_id}/timeline", summary="An organisation's timeline, with its people's")
def organisation_timeline(org_id: str, conn: Db, _: ReadKey, page: Paging, types: Types = "") -> dict[str, Any]:
    orgs.exists(conn, org_id)
    return activities.timeline(conn, page, organisation_id=org_id, types=_types(types))
