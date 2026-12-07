"""/api/v1: events from other apps, contact lookups, webhooks, app connections, list links,
integration rules, and your website's enquiry form."""

from __future__ import annotations

import json
import secrets
from typing import Annotated, Any, Literal

import httpx
from fastapi import APIRouter, Request, Response
from fastapi.responses import JSONResponse
from pydantic import EmailStr, Field, HttpUrl

from .. import events, integrations, netguard
from ..db import connect, now, transaction
from ..deps import Db, MainDb, OwnerKey, OwnerReadKey, ReadKey, WriteKey, place_of
from ..errors import ProblemError, not_found
from ..ids import new_id
from ..repositories import inbound, model, people, sequences
from ..schemas import Long, Short, Strict
from . import settings as settings_api

router = APIRouter(tags=["Studio apps and webhooks"])


# ---------------------------------------------------------------------------
# Events in, and contacts for other apps


@router.post("/events", summary="Tell Contact something happened in another app")
def receive_event(body: inbound.EventIn, conn: Db, who: WriteKey) -> dict[str, Any]:
    """Finds or creates the person, puts the event on their timeline, applies consent changes
    and integration rules. The same `id` from the same app is only handled once."""
    with transaction(conn):
        result = inbound.handle(conn, who, body)
    if result.get("sequences_started"):
        sequences.run_due(conn)
    return result


@router.get("/contacts/lookup", summary="Find a person by email or phone")
def lookup(conn: Db, _: ReadKey, email: str | None = None, phone: str | None = None) -> dict[str, Any]:
    person_id = (people.find_by_email(conn, email) if email else None) or (
        people.find_by_phone(conn, phone) if phone else None
    )
    if person_id is None:
        raise not_found("Person", email or phone or "")
    return people.view(conn, person_id)


class UpsertIn(Strict):
    contact: inbound.ContactIn
    source: Literal["form", "booking", "api", "ledger", "mail"] = "api"
    tags: list[str] = Field(default_factory=list, max_length=20)
    consent: inbound.ConsentChange | None = None


@router.post("/contacts/upsert", summary="Find or create a person (filling in blanks)")
def upsert(body: UpsertIn, conn: Db, who: WriteKey) -> dict[str, Any]:
    with transaction(conn):
        person_id = inbound.find_or_create(conn, who, body.contact, True, body.source)
        if person_id is None:
            raise ProblemError(422, "no-contact", "Give an email, phone or name", None)
        if body.tags:
            model.add_tags(conn, "person", person_id, body.tags)
        if body.consent:
            model.set_consent(conn, who, person_id, model.ConsentIn(**body.consent.model_dump()))
    return people.view(conn, person_id)


@router.get("/suppressions", summary="Everyone who mustn't be emailed (for Campaign's reconcile)")
def suppressions(conn: Db, _: ReadKey, since: str = "") -> dict[str, Any]:
    rows = conn.execute(
        "SELECT p.id, p.do_not_contact, p.do_not_email, p.marketing_consent, p.consent_updated_at FROM people p"
        " WHERE p.deleted_at IS NULL"
        " AND (p.do_not_contact = 1 OR p.do_not_email = 1 OR p.marketing_consent = 'withdrawn')"
        " AND COALESCE(p.consent_updated_at, '') >= ? ORDER BY p.consent_updated_at",
        (since,),
    ).fetchall()
    data = []
    for r in rows:
        emails = [e["email"] for e in conn.execute("SELECT email FROM person_emails WHERE person_id = ?", (r["id"],))]
        data.append(
            {
                "person_id": r["id"],
                "emails": emails,
                "do_not_contact": bool(r["do_not_contact"]),
                "do_not_email": bool(r["do_not_email"]),
                "marketing_consent": r["marketing_consent"],
                "updated_at": r["consent_updated_at"],
            }
        )
    return {"data": data}


# ---------------------------------------------------------------------------
# Webhooks


class WebhookIn(Strict):
    url: HttpUrl
    events: list[str] = Field(default_factory=lambda: ["*"], min_length=1)


def _hook(r: Any) -> dict[str, Any]:
    stats = {"pending": 0, "sent": 0, "failed": 0}
    return {
        "id": r["id"],
        "url": r["url"],
        "events": json.loads(r["events"]),
        "active": bool(r["active"]),
        "created_at": r["created_at"],
        "deliveries": stats,
    }


@router.get("/webhooks", summary="Webhooks (owners)")
def list_webhooks(conn: Db, _: OwnerReadKey) -> dict[str, Any]:
    data = []
    for r in conn.execute("SELECT * FROM webhooks ORDER BY created_at").fetchall():
        item = _hook(r)
        for s in conn.execute(
            "SELECT status, COUNT(*) AS n FROM webhook_deliveries WHERE webhook_id = ? GROUP BY status", (r["id"],)
        ):
            item["deliveries"][s["status"]] = s["n"]
        data.append(item)
    return {"data": data, "events": list(events.EVENTS)}


def _public_only(url: str) -> None:
    try:
        netguard.check_literal(url)
    except netguard.BlockedAddress as exc:
        raise ProblemError(
            422, "private-address", "Webhooks must go to a public address", f"{exc} is on a private network."
        ) from exc


@router.post("/webhooks", status_code=201, summary="Add a webhook; its signing secret is shown once")
def add_webhook(body: WebhookIn, conn: Db, _: OwnerKey) -> dict[str, Any]:
    unknown = [e for e in body.events if e != "*" and e not in events.EVENTS]
    if unknown:
        raise ProblemError(422, "unknown-events", "Unknown events", ", ".join(unknown))
    _public_only(str(body.url))
    hook_id = new_id("webhook")
    secret = "whsec_" + secrets.token_urlsafe(24)
    with transaction(conn):
        conn.execute(
            "INSERT INTO webhooks (id, url, events, secret, created_at) VALUES (?, ?, ?, ?, ?)",
            (hook_id, str(body.url), json.dumps(body.events), secret, now()),
        )
    return _hook(conn.execute("SELECT * FROM webhooks WHERE id = ?", (hook_id,)).fetchone()) | {"secret": secret}


@router.delete("/webhooks/{hook_id}", status_code=204, summary="Remove a webhook")
def delete_webhook(hook_id: str, conn: Db, _: OwnerKey) -> Response:
    with transaction(conn):
        if not conn.execute("DELETE FROM webhooks WHERE id = ?", (hook_id,)).rowcount:
            raise not_found("Webhook", hook_id)
    return Response(status_code=204)


@router.post("/webhooks/{hook_id}/rotate-secret", summary="Give a webhook a new signing secret (shown once)")
def rotate_secret(hook_id: str, conn: Db, _: OwnerKey) -> dict[str, Any]:
    secret = "whsec_" + secrets.token_urlsafe(24)
    with transaction(conn):
        if not conn.execute("UPDATE webhooks SET secret = ? WHERE id = ?", (secret, hook_id)).rowcount:
            raise not_found("Webhook", hook_id)
    return {"secret": secret}


@router.get("/webhooks/{hook_id}/deliveries", summary="Recent deliveries")
def deliveries(hook_id: str, conn: Db, _: OwnerReadKey) -> dict[str, Any]:
    rows = conn.execute(
        "SELECT id, event, status, attempts, last_error, created_at, delivered_at FROM webhook_deliveries"
        " WHERE webhook_id = ? ORDER BY created_at DESC LIMIT 50",
        (hook_id,),
    ).fetchall()
    return {"data": [dict(r) for r in rows]}


@router.post("/webhooks/{hook_id}/test", summary="Send a test event now")
def test_webhook(hook_id: str, conn: Db, _: OwnerKey) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM webhooks WHERE id = ?", (hook_id,)).fetchone()
    if row is None:
        raise not_found("Webhook", hook_id)
    body = json.dumps({"id": new_id("event"), "event": "ping", "created_at": now(), "data": {}}).encode()
    try:
        netguard.check_resolved(row["url"])
    except netguard.BlockedAddress:
        return {"ok": False, "message": "It points at a private address, which webhooks can't use."}
    try:
        with httpx.Client(timeout=events.TIMEOUT, transport=events.transport) as client:
            r = client.post(
                row["url"],
                content=body,
                headers={
                    "Content-Type": "application/json",
                    "X-Studio-Event": "ping",
                    "X-Studio-Signature": events.sign(row["secret"], body),
                },
            )
    except httpx.HTTPError as exc:
        return {"ok": False, "message": f"Couldn't reach it: {exc}"}
    return {"ok": r.status_code < 300, "message": f"It answered {r.status_code}."}


# ---------------------------------------------------------------------------
# App connections


APPS = ("mail", "ledger", "forms", "timekeeper")


class ConnectionIn(Strict):
    base_url: HttpUrl
    api_key: Annotated[str, Field(max_length=500)] | None = None
    enabled: bool = True


def _connection(r: Any) -> dict[str, Any]:
    return {
        "app": r["app"],
        "base_url": r["base_url"],
        "enabled": bool(r["enabled"]),
        "key_set": bool(r["api_key"]),
        "last_sync_at": r["last_sync_at"],
        "last_error": r["last_error"],
    }


@router.get("/integrations", summary="Connections to the other Studio apps (owners)")
def list_connections(conn: Db, _: OwnerReadKey) -> dict[str, Any]:
    found = {r["app"]: _connection(r) for r in conn.execute("SELECT * FROM app_connections")}
    return {
        "data": [
            found.get(
                app,
                {
                    "app": app,
                    "base_url": "",
                    "enabled": False,
                    "key_set": False,
                    "last_sync_at": None,
                    "last_error": "",
                },
            )
            for app in APPS
        ]
    }


@router.put("/integrations/{app}", summary="Connect another Studio app")
def put_connection(
    app: Literal["mail", "ledger", "forms", "timekeeper"], body: ConnectionIn, conn: Db, _: OwnerKey
) -> dict[str, Any]:
    current = conn.execute("SELECT * FROM app_connections WHERE app = ?", (app,)).fetchone()
    key = body.api_key if body.api_key is not None else (current["api_key"] if current else "")
    with transaction(conn):
        conn.execute(
            "INSERT INTO app_connections (app, base_url, api_key, enabled, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?)"
            " ON CONFLICT (app) DO UPDATE SET base_url = excluded.base_url, api_key = excluded.api_key,"
            " enabled = excluded.enabled, updated_at = excluded.updated_at",
            (app, str(body.base_url).rstrip("/"), key, int(body.enabled), now(), now()),
        )
    return _connection(conn.execute("SELECT * FROM app_connections WHERE app = ?", (app,)).fetchone())


def _mail(conn: Any, client: httpx.Client) -> integrations.Campaign:
    row = integrations.connection(conn, "mail")
    if row is None:
        raise ProblemError(409, "not-connected", "Connect Campaign first", None)
    return integrations.Campaign(row["base_url"], row["api_key"], client)


@router.post("/integrations/mail/test", summary="Check the Campaign connection and list its lists")
def test_mail(conn: Db, _: OwnerKey) -> dict[str, Any]:
    with httpx.Client(timeout=integrations.TIMEOUT, transport=integrations.transport) as client:
        try:
            mail = _mail(conn, client)
            mail.check()
            lists = [{"id": x["id"], "name": x["name"]} for x in mail.lists()]
        except integrations.AppError as exc:
            return {"ok": False, "message": str(exc), "lists": []}
    return {"ok": True, "message": f"Connected. {len(lists)} lists.", "lists": lists}


@router.post("/integrations/mail/sync", summary="Sync with Campaign now")
def sync_mail(conn: Db, _: OwnerKey) -> dict[str, Any]:
    with httpx.Client(timeout=integrations.TIMEOUT, transport=integrations.transport) as client:
        return integrations.sync_campaign(conn, client, full=True)


class LinkIn(Strict):
    mail_list_id: Annotated[str, Field(min_length=1, max_length=100)]
    mail_list_name: Short = ""
    tag: Short = ""
    filter_id: Short = ""


@router.get("/list-links", summary="Tags and saved filters linked to Campaign lists")
def list_links(conn: Db, _: ReadKey) -> dict[str, Any]:
    rows = conn.execute(
        "SELECT l.*, (SELECT COUNT(*) FROM list_link_members m WHERE m.link_id = l.id) AS members"
        " FROM list_links l ORDER BY created_at"
    ).fetchall()
    return {"data": [dict(r) for r in rows]}


@router.post("/list-links", status_code=201, summary="Link a tag or saved filter to a Campaign list")
def add_link(body: LinkIn, conn: Db, _: OwnerKey) -> dict[str, Any]:
    if bool(body.tag) == bool(body.filter_id):
        raise ProblemError(422, "tag-or-filter", "Choose a tag or a saved filter", None)
    link_id = new_id("filter")
    with transaction(conn):
        conn.execute(
            "INSERT INTO list_links (id, mail_list_id, mail_list_name, tag, filter_id, created_at)"
            " VALUES (?, ?, ?, ?, ?, ?)",
            (link_id, body.mail_list_id, body.mail_list_name, body.tag.strip().lower(), body.filter_id, now()),
        )
    return dict(conn.execute("SELECT *, 0 AS members FROM list_links WHERE id = ?", (link_id,)).fetchone())


@router.delete("/list-links/{link_id}", status_code=204, summary="Unlink (people stay on the Campaign list)")
def delete_link(link_id: str, conn: Db, _: OwnerKey) -> Response:
    with transaction(conn):
        if not conn.execute("DELETE FROM list_links WHERE id = ?", (link_id,)).rowcount:
            raise not_found("Link", link_id)
    return Response(status_code=204)


@router.get("/integration-rules", summary="What happens when something arrives from another app")
def list_rules(conn: Db, _: ReadKey) -> dict[str, Any]:
    return {"data": inbound.rules(conn)}


@router.post("/integration-rules", status_code=201, summary="Add a rule (owners)")
def add_rule(body: inbound.RuleIn, conn: Db, _: OwnerKey) -> dict[str, Any]:
    with transaction(conn):
        inbound.save_rule(conn, body)
    return {"data": inbound.rules(conn)}


@router.delete("/integration-rules/{rule_id}", status_code=204, summary="Remove a rule")
def delete_rule(rule_id: str, conn: Db, _: OwnerKey) -> Response:
    with transaction(conn):
        if not conn.execute("DELETE FROM integration_rules WHERE id = ?", (rule_id,)).rowcount:
            raise not_found("Rule", rule_id)
    return Response(status_code=204)


# ---------------------------------------------------------------------------
# Your website: allowed addresses, and an enquiry form endpoint


class WebsiteSettings(Strict):
    allowed_origins: list[Annotated[str, Field(max_length=200)]] = Field(default_factory=list, max_length=20)
    """Websites allowed to call Contact's public endpoints, e.g. https://mydomain.com."""
    enquiry_tags: list[str] = Field(default_factory=list, max_length=10)
    enquiry_stage_id: str | None = None


def website_settings(conn: Any) -> WebsiteSettings:
    result: WebsiteSettings = settings_api.get_group(conn, "website", WebsiteSettings)
    return result


@router.get("/settings/website", summary="Your website's access")
def get_website(request: Request, conn: Db, who: OwnerReadKey) -> dict[str, Any]:
    return website_settings(conn).model_dump() | {
        "enquiry_url": f"{place_of(request).public_base}/public/enquiry",
    }


@router.put("/settings/website", summary="Change your website's access")
def put_website(body: WebsiteSettings, request: Request, conn: Db, who: OwnerKey) -> dict[str, Any]:
    clean = [o.strip().rstrip("/") for o in body.allowed_origins if o.strip()]
    for origin in clean:
        if not (origin.startswith("https://") or origin.startswith("http://localhost")) or origin.count("/") != 2:
            raise ProblemError(422, "bad-origin", "Use a site address like https://mydomain.com", origin)
    if body.enquiry_stage_id:
        model.stage(conn, body.enquiry_stage_id)
    with transaction(conn):
        settings_api.put_group(conn, "website", body.model_copy(update={"allowed_origins": clean}))
    return get_website(request, conn, who)


# The public endpoint (no login) lives outside /api/v1: /a/<account id>/public/enquiry
public = APIRouter(include_in_schema=True, tags=["Public"])


class EnquiryIn(Strict):
    name: Short = ""
    email: EmailStr
    phone: Short = ""
    company: Short = ""
    message: Long = ""
    marketing_consent: bool = False
    website: Short = ""
    """Leave empty: a trap for spam bots (hide this field on your form)."""


def _cors(request: Request, origins: list[str]) -> dict[str, str]:
    origin = request.headers.get("origin", "")
    if origin and origin.rstrip("/") in origins:
        return {
            "Access-Control-Allow-Origin": origin,
            "Vary": "Origin",
            "Access-Control-Allow-Methods": "POST, OPTIONS",
            "Access-Control-Allow-Headers": "Content-Type",
            "Access-Control-Max-Age": "600",
        }
    return {}


def _account_conn(request: Request, main: Any, account_id: str) -> Any:
    from .. import hub, tenancy

    hub.check_account(request.app.state.settings, account_id)
    tenancy.check_open(main, tenancy.account_id_from(account_id))
    return connect(tenancy.place(request.app.state.settings, account_id).database_path)


@public.options("/a/{account_id}/public/enquiry", include_in_schema=False)
def enquiry_preflight(account_id: str, request: Request, main: MainDb) -> Response:
    conn = _account_conn(request, main, account_id)
    try:
        headers = _cors(request, website_settings(conn).allowed_origins)
    finally:
        conn.close()
    return Response(status_code=204 if headers else 403, headers=headers)


@public.post("/a/{account_id}/public/enquiry", summary="Your website's contact form posts here")
def enquiry(account_id: str, body: EnquiryIn, request: Request, main: MainDb) -> JSONResponse:
    throttle = request.app.state.login_throttle
    key = f"enquiry:{request.client.host if request.client else '-'}"
    if throttle.blocked(key):
        raise ProblemError(429, "too-many", "Too many messages", "Try again later.")
    throttle.failed(key)
    conn = _account_conn(request, main, account_id)
    try:
        site = website_settings(conn)
        headers = _cors(request, site.allowed_origins)
        if request.headers.get("origin") and not headers:
            raise ProblemError(
                403,
                "origin-not-allowed",
                "This website isn't allowed to send here",
                "Add it in Contact: Settings → Website.",
            )
        if body.website:  # the trap was filled in: pretend all is well
            return JSONResponse({"ok": True}, headers=headers)
        event = inbound.EventIn(
            source_app="website",
            type="form.submitted",
            id=new_id("event"),
            title="Website enquiry",
            contact=inbound.ContactIn(email=body.email, phone=body.phone, name=body.name, organisation=body.company),
            body=body.message,
            consent=inbound.ConsentChange(
                marketing_consent="granted", source="Ticked the box on the website enquiry form"
            )
            if body.marketing_consent
            else None,
        )
        with transaction(conn):
            result = inbound.handle(conn, None, event)
            person_id = result.get("person_id")
            if person_id:
                patch: dict[str, Any] = {}
                current = people.view(conn, person_id)
                if site.enquiry_tags:
                    patch["tags"] = [*current["tags"], *site.enquiry_tags]
                if site.enquiry_stage_id and not current["stage"]:
                    patch["stage_id"] = site.enquiry_stage_id
                if patch:
                    people.update(conn, None, person_id, people.PersonUpdate.model_validate(patch))
        if result.get("sequences_started"):
            sequences.run_due(conn)
    finally:
        conn.close()
    return JSONResponse({"ok": True}, headers=headers)
