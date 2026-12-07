"""/api/v1/tasks: things to do, the Today view, and the daily digest."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Query, Response
from pydantic import Field

from ..db import transaction
from ..deps import Db, ReadKey, WriteKey
from ..errors import ProblemError
from ..repositories import tasks
from ..schemas import Strict

router = APIRouter(tags=["Tasks"])


def _assignee(value: str | None, who: Any) -> str | None:
    if value == "me":
        if who.kind != "user":
            raise ProblemError(422, "no-me", "An API key isn't a person", "Use a user id instead of `me`.")
        return str(who.id)
    if value in (None, "", "all"):
        return None
    return value


@router.get("/tasks", summary="Tasks: today, overdue, upcoming, undated, open, done or all")
def list_tasks(
    conn: Db,
    who: ReadKey,
    view: tasks.View = "open",
    assignee: Annotated[str | None, Query(description="`me`, a user id, `none`, or `all`")] = "all",
    person_id: str | None = None,
    organisation_id: str | None = None,
    deal_id: str | None = None,
    limit: Annotated[int, Query(ge=1, le=1000)] = 200,
) -> dict[str, Any]:
    return {
        "data": tasks.list_tasks(
            conn,
            view=view,
            assignee=_assignee(assignee, who),
            person_id=person_id,
            organisation_id=organisation_id,
            deal_id=deal_id,
            limit=limit,
        )
    }


@router.get("/tasks/summary", summary="How many tasks are overdue and due today (for badges)")
def summary(conn: Db, who: ReadKey, assignee: str | None = "me") -> dict[str, Any]:
    if who.kind != "user" and assignee == "me":
        assignee = "all"
    from ..repositories.sequences import due_count

    user = _assignee(assignee, who)
    return tasks.counts(conn, user) | {"drafts": due_count(conn, user if user != "none" else None)}


@router.post("/tasks", status_code=201, summary="Add a task")
def create_task(body: tasks.TaskIn, conn: Db, who: WriteKey) -> dict[str, Any]:
    with transaction(conn):
        task_id = tasks.create(conn, who, body)
    return tasks.view(conn, task_id)


class FollowUpIn(Strict):
    days: Annotated[int, Field(ge=0, le=3650)]
    person_id: str | None = None
    organisation_id: str | None = None
    deal_id: str | None = None
    title: Annotated[str, Field(max_length=200)] = ""


@router.post("/tasks/follow-up", status_code=201, summary="Follow up in n days (a quick task)")
def follow_up(body: FollowUpIn, conn: Db, who: WriteKey) -> dict[str, Any]:
    with transaction(conn):
        title = body.title
        if not title:
            name = ""
            if body.person_id:
                from ..repositories.people import view as person_view

                name = person_view(conn, body.person_id)["name"]
            elif body.organisation_id:
                from ..repositories.organisations import view as org_view

                name = org_view(conn, body.organisation_id)["name"]
            title = f"Follow up with {name}" if name else "Follow up"
        task_id = tasks.create(
            conn,
            who,
            tasks.TaskIn(
                title=title,
                due_date=tasks.follow_up_date(conn, body.days),
                person_id=body.person_id,
                organisation_id=body.organisation_id,
                deal_id=body.deal_id,
            ),
        )
    return tasks.view(conn, task_id)


@router.get("/tasks/{task_id}", summary="A task")
def get_task(task_id: str, conn: Db, _: ReadKey) -> dict[str, Any]:
    return tasks.view(conn, task_id)


@router.patch("/tasks/{task_id}", summary="Change a task")
def update_task(task_id: str, body: tasks.TaskUpdate, conn: Db, who: WriteKey) -> dict[str, Any]:
    with transaction(conn):
        tasks.update(conn, who, task_id, body)
    return tasks.view(conn, task_id)


@router.post("/tasks/{task_id}/complete", summary="Tick a task off")
def complete(task_id: str, conn: Db, who: WriteKey) -> dict[str, Any]:
    with transaction(conn):
        tasks.complete(conn, who, task_id, True)
    return tasks.view(conn, task_id)


@router.post("/tasks/{task_id}/reopen", summary="Untick a task")
def reopen(task_id: str, conn: Db, who: WriteKey) -> dict[str, Any]:
    with transaction(conn):
        tasks.complete(conn, who, task_id, False)
    return tasks.view(conn, task_id)


@router.delete("/tasks/{task_id}", status_code=204, summary="Delete a task")
def delete_task(task_id: str, conn: Db, who: WriteKey) -> Response:
    with transaction(conn):
        tasks.delete(conn, who, task_id)
    return Response(status_code=204)


class DigestIn(Strict):
    enabled: bool
    hour: Annotated[int, Field(ge=0, le=23)] = 7


@router.get("/digest", summary="Your daily digest setting")
def get_digest(conn: Db, who: ReadKey) -> dict[str, Any]:
    row = conn.execute("SELECT enabled, hour FROM digests WHERE user_id = ?", (who.id,)).fetchone()
    return {"enabled": bool(row["enabled"]) if row else False, "hour": row["hour"] if row else 7}


@router.put("/digest", summary="Turn your daily digest on or off")
def put_digest(body: DigestIn, conn: Db, who: WriteKey) -> dict[str, Any]:
    if who.kind != "user":
        raise ProblemError(422, "people-only", "Digests are for people who log in", None)
    with transaction(conn):
        conn.execute(
            "INSERT INTO digests (user_id, enabled, hour) VALUES (?, ?, ?)"
            " ON CONFLICT (user_id) DO UPDATE SET enabled = excluded.enabled, hour = excluded.hour",
            (who.id, int(body.enabled), body.hour),
        )
    return {"enabled": body.enabled, "hour": body.hour}
