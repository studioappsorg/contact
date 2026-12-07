"""/api/v1/sequences: personal follow-up sequences, enrolments and the Due today queue."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Query, Response
from pydantic import Field

from ..db import transaction
from ..deps import Db, ReadKey, WriteKey
from ..errors import ProblemError
from ..repositories import sequences
from ..schemas import Strict

router = APIRouter(tags=["Sequences"])


@router.get("/sequences", summary="Sequences, with their steps and results")
def list_sequences(conn: Db, _: ReadKey, archived: bool = False) -> dict[str, Any]:
    return {"data": sequences.list_sequences(conn, archived)}


@router.post("/sequences", status_code=201, summary="Make a sequence")
def create_sequence(body: sequences.SequenceIn, conn: Db, who: WriteKey) -> dict[str, Any]:
    with transaction(conn):
        sid = sequences.create_sequence(conn, who, body)
    return sequences.view(conn, sid)


@router.get("/sequences/queue", summary="Due today: drafts waiting for you to check and send")
def due_queue(conn: Db, who: ReadKey, mine: bool = True) -> dict[str, Any]:
    return {"data": sequences.queue(conn, who.id if mine and who.kind == "user" else None)}


@router.get("/sequences/{sequence_id}", summary="A sequence")
def get_sequence(sequence_id: str, conn: Db, _: ReadKey) -> dict[str, Any]:
    return sequences.view(conn, sequence_id)


@router.put("/sequences/{sequence_id}", summary="Change a sequence's name, rules or status")
def update_sequence(sequence_id: str, body: sequences.SequenceIn, conn: Db, who: WriteKey) -> dict[str, Any]:
    with transaction(conn):
        sequences.update_sequence(conn, who, sequence_id, body)
    return sequences.view(conn, sequence_id)


class StepAdd(sequences.StepIn):
    position: int | None = None


@router.post("/sequences/{sequence_id}/steps", status_code=201, summary="Add a step")
def add_step(sequence_id: str, body: StepAdd, conn: Db, _: WriteKey) -> dict[str, Any]:
    with transaction(conn):
        sequences.add_step(conn, sequence_id, sequences.StepIn(**body.model_dump(exclude={"position"})), body.position)
    return sequences.view(conn, sequence_id)


@router.put("/sequences/{sequence_id}/steps/{step_id}", summary="Change a step (people already in it get the change)")
def update_step(sequence_id: str, step_id: str, body: sequences.StepIn, conn: Db, _: WriteKey) -> dict[str, Any]:
    with transaction(conn):
        sequences.update_step(conn, sequence_id, step_id, body)
    return sequences.view(conn, sequence_id)


class MoveIn(Strict):
    position: Annotated[int, Field(ge=0)]


@router.post("/sequences/{sequence_id}/steps/{step_id}/move", summary="Move a step")
def move_step(sequence_id: str, step_id: str, body: MoveIn, conn: Db, _: WriteKey) -> dict[str, Any]:
    with transaction(conn):
        sequences.move_step(conn, sequence_id, step_id, body.position)
    return sequences.view(conn, sequence_id)


@router.delete("/sequences/{sequence_id}/steps/{step_id}", summary="Remove a step (cancels it for people in it)")
def delete_step(sequence_id: str, step_id: str, conn: Db, _: WriteKey) -> dict[str, Any]:
    with transaction(conn):
        sequences.delete_step(conn, sequence_id, step_id)
    return sequences.view(conn, sequence_id)


@router.post("/enrolments", status_code=201, summary="Put people into a sequence")
def enrol(body: sequences.EnrolIn, conn: Db, who: WriteKey) -> dict[str, Any]:
    with transaction(conn):
        result = sequences.enrol(conn, who, body)
    sequences.run_due(conn)  # a first step with no delay happens straight away
    return result


@router.get("/enrolments", summary="Who's in which sequence")
def list_enrolments(
    conn: Db,
    _: ReadKey,
    person_id: str | None = None,
    sequence_id: str | None = None,
    status: str | None = None,
    limit: Annotated[int, Query(ge=1, le=1000)] = 200,
) -> dict[str, Any]:
    return {
        "data": sequences.enrolments(conn, person_id=person_id, sequence_id=sequence_id, status=status, limit=limit)
    }


@router.get("/enrolments/{enrolment_id}", summary="One person's progress through a sequence")
def get_enrolment(enrolment_id: str, conn: Db, _: ReadKey) -> dict[str, Any]:
    return sequences.enrolment_view(conn, enrolment_id)


@router.post("/enrolments/{enrolment_id}/stop", summary="Take someone out of a sequence")
def stop(enrolment_id: str, conn: Db, who: WriteKey) -> dict[str, Any]:
    with transaction(conn):
        sequences.stop(conn, who, enrolment_id, "manual")
    return sequences.enrolment_view(conn, enrolment_id)


@router.post("/enrolments/{enrolment_id}/pause", summary="Pause someone's sequence")
def pause(enrolment_id: str, conn: Db, _: WriteKey) -> dict[str, Any]:
    with transaction(conn):
        sequences.pause(conn, enrolment_id, True)
    return sequences.enrolment_view(conn, enrolment_id)


@router.post("/enrolments/{enrolment_id}/resume", summary="Carry on with someone's sequence")
def resume(enrolment_id: str, conn: Db, _: WriteKey) -> dict[str, Any]:
    with transaction(conn):
        sequences.pause(conn, enrolment_id, False)
    return sequences.enrolment_view(conn, enrolment_id)


@router.patch("/enrolment-steps/{step_id}", summary="Edit an upcoming email, or move when it happens")
def edit_step(step_id: str, body: sequences.DraftIn, conn: Db, _: WriteKey) -> Response:
    with transaction(conn):
        sequences.edit_step(conn, step_id, body)
    return Response(status_code=204)


@router.post("/enrolment-steps/{step_id}/send", summary="Send a draft from the Due today queue")
def send_draft(step_id: str, body: sequences.SendDraftIn, conn: Db, who: WriteKey) -> dict[str, Any]:
    if who.kind != "user":
        raise ProblemError(422, "people-only", "Drafts are sent by people who log in", None)
    conn.execute("BEGIN IMMEDIATE")
    try:
        result = sequences.send_draft(conn, who, step_id, body)
    except ProblemError:
        conn.execute("COMMIT")  # keep the record of what happened (failed, stopped)
        raise
    except BaseException:
        conn.execute("ROLLBACK")
        raise
    conn.execute("COMMIT")
    return result


@router.post("/enrolment-steps/{step_id}/skip", status_code=204, summary="Skip a step")
def skip(step_id: str, conn: Db, _: WriteKey) -> Response:
    with transaction(conn):
        sequences.skip(conn, step_id)
    return Response(status_code=204)
