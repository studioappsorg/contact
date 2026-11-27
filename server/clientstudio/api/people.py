"""/api/v1/people: the people you deal with."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query, Request, Response

from .. import audit
from ..db import transaction
from ..deps import Db, IdempotencyKey, ReadKey, WriteKey, fingerprint, run_write
from ..paging import Paging
from ..repositories import model, people, rules

router = APIRouter(prefix="/people", tags=["People"])


@router.get("", summary="List people")
def list_people(
    request: Request,
    conn: Db,
    _: ReadKey,
    page: Paging,
    q: Annotated[str, Query(max_length=200, description="Name, email, phone or job title")] = "",
    owner: Annotated[str | None, Query(description="A user id, or `none`")] = None,
    order: Literal["name", "recent", "created", "last_activity"] = "name",
    rules_json: Annotated[str | None, Query(alias="rules", description="A filter definition (JSON)")] = None,
) -> dict[str, Any]:
    filters = {k: v for k, v in request.query_params.items() if k in people.FILTERS}
    return people.list_people(conn, page, q=q, owner=owner, order=order, filters=filters, rules=rules.parse(rules_json))


@router.post("", status_code=201, summary="Add a person")
def create_person(
    body: people.PersonCreate, request: Request, conn: Db, who: WriteKey, idem: IdempotencyKey = None
) -> Response:
    def action() -> tuple[int, Any]:
        person_id = people.create(conn, who, body)
        return 201, people.view(conn, person_id)

    return run_write(conn, who, idem, fingerprint(request, body), action)


@router.get("/{person_id}", summary="A person")
def get_person(person_id: str, conn: Db, _: ReadKey) -> dict[str, Any]:
    return people.view(conn, person_id)


@router.patch("/{person_id}", summary="Change a person")
def update_person(
    person_id: str,
    body: people.PersonUpdate,
    request: Request,
    conn: Db,
    who: WriteKey,
    idem: IdempotencyKey = None,
) -> Response:
    def action() -> tuple[int, Any]:
        people.update(conn, who, person_id, body)
        return 200, people.view(conn, person_id)

    return run_write(conn, who, idem, fingerprint(request, body), action)


@router.delete("/{person_id}", status_code=204, summary="Delete a person")
def delete_person(person_id: str, conn: Db, who: WriteKey) -> Response:
    def action() -> tuple[int, Any]:
        people.delete(conn, who, person_id)
        return 204, None

    run_write(conn, who, None, "", action)
    return Response(status_code=204)


@router.get("/{person_id}/history", summary="Every change to a person")
def person_history(person_id: str, conn: Db, _: ReadKey) -> dict[str, Any]:
    people.exists(conn, person_id)
    return {"data": audit.history(conn, "person", person_id)}


@router.put("/{person_id}/consent", summary="Record a change to consent or do-not-contact")
def put_consent(person_id: str, body: model.ConsentIn, conn: Db, who: WriteKey) -> dict[str, Any]:
    """Each change is kept with its source, for the record."""
    with transaction(conn):
        people.exists(conn, person_id)
        model.set_consent(conn, who, person_id, body)
    return model.consent_of(conn, person_id)


@router.get("/{person_id}/consent", summary="Consent now, and every change to it")
def get_consent(person_id: str, conn: Db, _: ReadKey) -> dict[str, Any]:
    people.exists(conn, person_id)
    return model.consent_of(conn, person_id) | {"history": model.consent_history(conn, person_id)}
