"""/api/v1/organisations: businesses and groups, and the people in them."""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Query, Request, Response

from .. import audit
from ..db import transaction
from ..deps import Db, IdempotencyKey, ReadKey, WriteKey, fingerprint, run_write
from ..paging import Paging
from ..repositories import organisations as orgs

router = APIRouter(prefix="/organisations", tags=["Organisations"])


@router.get("", summary="List organisations")
def list_organisations(
    request: Request,
    conn: Db,
    _: ReadKey,
    page: Paging,
    q: Annotated[str, Query(max_length=200)] = "",
    owner: str | None = None,
    order: Literal["name", "recent"] = "name",
) -> dict[str, Any]:
    filters = {k: v for k, v in request.query_params.items() if k in orgs.FILTERS}
    return orgs.list_organisations(conn, page, q=q, owner=owner, order=order, filters=filters)


@router.post("", status_code=201, summary="Add an organisation")
def create_organisation(
    body: orgs.OrganisationCreate, request: Request, conn: Db, who: WriteKey, idem: IdempotencyKey = None
) -> Response:
    def action() -> tuple[int, Any]:
        return 201, orgs.view(conn, orgs.create(conn, who, body))

    return run_write(conn, who, idem, fingerprint(request, body), action)


@router.get("/{org_id}", summary="An organisation, with its people")
def get_organisation(org_id: str, conn: Db, _: ReadKey) -> dict[str, Any]:
    return orgs.view(conn, org_id)


@router.patch("/{org_id}", summary="Change an organisation")
def update_organisation(org_id: str, body: orgs.OrganisationUpdate, conn: Db, who: WriteKey) -> dict[str, Any]:
    with transaction(conn):
        orgs.update(conn, who, org_id, body)
    return orgs.view(conn, org_id)


@router.delete("/{org_id}", status_code=204, summary="Delete an organisation (its people stay)")
def delete_organisation(org_id: str, conn: Db, who: WriteKey) -> Response:
    with transaction(conn):
        orgs.delete(conn, who, org_id)
    return Response(status_code=204)


@router.post("/{org_id}/people", summary="Add a person to the organisation (or change their role)")
def add_member(org_id: str, body: orgs.MemberIn, conn: Db, who: WriteKey) -> dict[str, Any]:
    with transaction(conn):
        orgs.link(conn, who, org_id, body.person_id, body.role)
    return orgs.view(conn, org_id)


@router.delete("/{org_id}/people/{person_id}", summary="Take a person out of the organisation")
def remove_member(org_id: str, person_id: str, conn: Db, who: WriteKey) -> dict[str, Any]:
    with transaction(conn):
        orgs.unlink(conn, who, org_id, person_id)
    return orgs.view(conn, org_id)


@router.get("/{org_id}/history", summary="Every change to an organisation")
def organisation_history(org_id: str, conn: Db, _: ReadKey) -> dict[str, Any]:
    orgs.exists(conn, org_id)
    return {"data": audit.history(conn, "organisation", org_id)}
