"""Events from the other Studio apps: a form filled in, a booking made, an invoice paid, an
email campaign opened. Each finds (or creates) the person, goes on their timeline, and may
change consent, close a deal, or start a sequence (integration rules)."""

from __future__ import annotations

import json
import sqlite3
from typing import Annotated, Any, Literal

from pydantic import EmailStr, Field

from ..auth import Principal
from ..db import now
from ..errors import ProblemError
from ..ids import new_id
from ..schemas import Long, Short, Strict
from . import activities, deals, model, people
from . import organisations as orgs

App = Literal["mail", "ledger", "forms", "booking", "website", "other"]
SOURCE_FOR_APP = {"mail": "mail", "ledger": "ledger", "forms": "form", "booking": "booking", "website": "form"}


class ContactIn(Strict):
    email: EmailStr | None = None
    phone: Short = ""
    first_name: Short = ""
    last_name: Short = ""
    name: Short = ""
    organisation: Short = ""
    job_title: Short = ""


class ConsentChange(Strict):
    marketing_consent: Literal["granted", "withdrawn"] | None = None
    do_not_email: bool | None = None
    source: Annotated[str, Field(min_length=1, max_length=300)]


class EventIn(Strict):
    source_app: App
    type: Annotated[str, Field(min_length=3, max_length=60, pattern=r"^[a-z_]+\.[a-z_]+$")]
    """e.g. form.submitted, booking.created, booking.cancelled, mail.unsubscribed, mail.bounced,
    mail.complained, mail.opened, mail.clicked, series.enrolled, series.completed, series.stopped,
    ledger.quote_created, ledger.invoice_created, ledger.invoice_paid."""
    id: Annotated[str, Field(min_length=1, max_length=200)]
    """The event's id in the app that sent it: the same id twice is only handled once."""
    contact: ContactIn
    create_contact: bool = True
    title: Short = ""
    body: Long = ""
    url: Annotated[str, Field(max_length=500)] = ""
    """Where it lives in the source app (a path in that app, e.g. /invoices/42)."""
    occurred_at: str | None = None
    consent: ConsentChange | None = None
    deal_id: str | None = None
    data: dict[str, Any] = Field(default_factory=dict)


def find_or_create(
    conn: sqlite3.Connection, who: Principal | None, c: ContactIn, create: bool, source: str
) -> str | None:
    person_id = None
    if c.email:
        person_id = people.find_by_email(conn, str(c.email))
    if person_id is None and c.phone:
        person_id = people.find_by_phone(conn, c.phone)
    if person_id is not None:
        current = people.view(conn, person_id)
        patch: dict[str, Any] = {}
        first, last = c.first_name, c.last_name
        if c.name and not (first or last):
            first, _, last = c.name.partition(" ")
        if first and not current["first_name"]:
            patch["first_name"] = first
        if last and not current["last_name"]:
            patch["last_name"] = last.strip()
        if c.job_title and not current["job_title"]:
            patch["job_title"] = c.job_title
        if c.phone and not current["phones"]:
            patch["phones"] = [{"phone": c.phone}]
        if patch:
            people.update(conn, who, person_id, people.PersonUpdate.model_validate(patch))
        _link_org(conn, who, person_id, c.organisation)
        return person_id
    if not create or not (c.email or c.phone or c.name or c.first_name or c.last_name):
        return None
    first, last = c.first_name, c.last_name
    if c.name and not (first or last):
        first, _, last = c.name.partition(" ")
    person_id = people.create(
        conn,
        who,
        people.PersonCreate.model_validate(
            {
                "first_name": first,
                "last_name": last.strip(),
                "job_title": c.job_title,
                "emails": [{"email": str(c.email)}] if c.email else [],
                "phones": [{"phone": c.phone}] if c.phone else [],
                "source": source,
            }
        ),
    )
    _link_org(conn, who, person_id, c.organisation)
    return person_id


def _link_org(conn: sqlite3.Connection, who: Principal | None, person_id: str, name: str) -> None:
    if not name.strip():
        return
    org_id = orgs.find_by_name(conn, name) or orgs.create(
        conn, who, orgs.OrganisationCreate(name=name.strip(), source="api")
    )
    if not conn.execute(
        "SELECT 1 FROM person_organisations WHERE person_id = ? AND organisation_id = ?", (person_id, org_id)
    ).fetchone():
        orgs.link(conn, who, org_id, person_id, "")


TITLES = {
    "form.submitted": "Filled in a form",
    "booking.created": "Booked an appointment",
    "booking.cancelled": "Cancelled an appointment",
    "booking.rescheduled": "Moved an appointment",
    "mail.unsubscribed": "Unsubscribed from email",
    "mail.bounced": "Email bounced",
    "mail.complained": "Marked an email as spam",
    "mail.opened": "Opened an email",
    "mail.clicked": "Clicked a link in an email",
    "mail.campaign_sent": "Sent an email campaign",
    "series.enrolled": "Started an email series",
    "series.completed": "Finished an email series",
    "series.stopped": "Left an email series",
    "ledger.quote_created": "Quote",
    "ledger.quote_accepted": "Quote accepted",
    "ledger.invoice_created": "Invoice",
    "ledger.invoice_paid": "Invoice paid",
    "ledger.payment": "Payment",
}


def handle(conn: sqlite3.Connection, who: Principal | None, event: EventIn) -> dict[str, Any]:
    seen = conn.execute(
        "SELECT person_id FROM inbound_events WHERE source_app = ? AND external_id = ?", (event.source_app, event.id)
    ).fetchone()
    if seen:
        return {"status": "duplicate", "person_id": seen["person_id"]}
    source = SOURCE_FOR_APP.get(event.source_app, "api")
    person_id = find_or_create(conn, who, event.contact, event.create_contact, source)
    conn.execute(
        "INSERT INTO inbound_events (id, source_app, external_id, type, person_id, received_at)"
        " VALUES (?, ?, ?, ?, ?, ?)",
        (new_id("event"), event.source_app, event.id, event.type, person_id, now()),
    )
    if person_id is None:
        return {"status": "ignored", "person_id": None}
    deal_id = event.deal_id
    if deal_id:
        deals.exists(conn, deal_id)
    label = TITLES.get(event.type, event.type.replace(".", " ").replace("_", " ").capitalize())
    subject = f"{label}: {event.title}" if event.title else label
    kind = "meeting" if event.type == "booking.created" else "external"
    activities.add(
        conn,
        who,
        kind,
        subject=subject,
        body=event.body,
        occurred_at=event.occurred_at or None,
        person_id=person_id,
        deal_id=deal_id,
        source_app=event.source_app,
        source_url=event.url,
        payload={"event": event.type, "id": event.id, **event.data},
        user_name=_app_name(event.source_app),
    )
    # Consent: explicit, or implied by the event. "No" wins: these only ever restrict, except an
    # explicit agreement (e.g. a ticked box on a form).
    change = event.consent
    if change is None and event.type in ("mail.unsubscribed", "mail.bounced", "mail.complained"):
        change = ConsentChange(
            do_not_email=True,
            marketing_consent="withdrawn" if event.type != "mail.bounced" else None,
            source=f"MailStudio: {TITLES[event.type].lower()}" + (f" ({event.title})" if event.title else ""),
        )
    if change is not None:
        model.set_consent(
            conn,
            who,
            person_id,
            model.ConsentIn(
                marketing_consent=change.marketing_consent,
                do_not_email=change.do_not_email,
                source=change.source,
            ),
            origin="mailstudio" if event.source_app == "mail" else event.source_app,
            user_name=_app_name(event.source_app),
        )
    if event.type == "ledger.invoice_paid" and deal_id:
        deal = deals.view(conn, deal_id)
        if deal["status"] == "open":
            deals.won(conn, who, deal_id)
    if event.type == "series.completed":
        _series_finished(conn, person_id, str(event.data.get("series_id", "")))
    started = _apply_rules(conn, who, event, person_id)
    return {"status": "ok", "person_id": person_id, "sequences_started": started}


def _app_name(app: str) -> str:
    return {
        "mail": "MailStudio",
        "ledger": "LedgerStudio",
        "forms": "FormStudio",
        "booking": "BookingStudio",
        "website": "Website",
    }.get(app, app)


def _series_finished(conn: sqlite3.Connection, person_id: str, series_id: str) -> None:
    from .sequences import _finish_if_done

    rows = conn.execute(
        "SELECT es.id, es.enrolment_id FROM enrolment_steps es JOIN sequence_steps s ON s.id = es.step_id"
        " JOIN enrolments e ON e.id = es.enrolment_id WHERE es.status = 'waiting' AND s.type = 'series_wait'"
        " AND e.person_id = ? AND (s.series_id = ? OR ? = '')",
        (person_id, series_id, series_id),
    ).fetchall()
    for r in rows:
        conn.execute("UPDATE enrolment_steps SET status = 'done', completed_at = ? WHERE id = ?", (now(), r["id"]))
        # Later steps counted from this one start now.
        conn.execute(
            "UPDATE enrolment_steps SET scheduled_at = ? WHERE enrolment_id = ? AND status = 'scheduled'"
            " AND scheduled_at < ?",
            (now(), r["enrolment_id"], now()),
        )
        _finish_if_done(conn, r["enrolment_id"])


# ---------------------------------------------------------------------------
# Integration rules


class RuleIn(Strict):
    source_app: App
    event_type: Annotated[str, Field(min_length=3, max_length=60)]
    match: Annotated[str, Field(max_length=200)] = ""
    stage_id: str | None = None
    tags: list[str] = Field(default_factory=list, max_length=20)
    sequence_id: str | None = None


def rules(conn: sqlite3.Connection) -> list[dict[str, Any]]:
    return [
        dict(r) | {"tags": json.loads(r["tags"])}
        for r in conn.execute("SELECT * FROM integration_rules ORDER BY created_at")
    ]


def save_rule(conn: sqlite3.Connection, body: RuleIn) -> str:
    if body.stage_id:
        model.stage(conn, body.stage_id)
    if body.sequence_id and not conn.execute("SELECT 1 FROM sequences WHERE id = ?", (body.sequence_id,)).fetchone():
        raise ProblemError(422, "unknown-sequence", "Unknown sequence", None)
    rid = new_id("event")
    conn.execute(
        "INSERT INTO integration_rules (id, source_app, event_type, match, stage_id, tags, sequence_id, created_at)"
        " VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
        (
            rid,
            body.source_app,
            body.event_type,
            body.match,
            body.stage_id,
            json.dumps(body.tags),
            body.sequence_id,
            now(),
        ),
    )
    return rid


def _apply_rules(conn: sqlite3.Connection, who: Principal | None, event: EventIn, person_id: str) -> list[str]:
    started: list[str] = []
    for r in conn.execute(
        "SELECT * FROM integration_rules WHERE source_app = ? AND event_type = ?", (event.source_app, event.type)
    ).fetchall():
        if r["match"] and r["match"].lower() not in (event.title + " " + json.dumps(event.data)).lower():
            continue
        patch: dict[str, Any] = {}
        current = people.view(conn, person_id)
        if r["stage_id"] and not current["stage"]:
            patch["stage_id"] = r["stage_id"]
        tags = json.loads(r["tags"])
        if tags:
            patch["tags"] = [*current["tags"], *tags]
        if patch:
            people.update(conn, who, person_id, people.PersonUpdate.model_validate(patch))
        if r["sequence_id"]:
            from .sequences import EnrolIn, enrol

            seq = conn.execute("SELECT owner_user_id FROM sequences WHERE id = ?", (r["sequence_id"],)).fetchone()
            sender = seq["owner_user_id"] if seq else None
            try:
                result = enrol(
                    conn, who, EnrolIn(sequence_id=r["sequence_id"], person_ids=[person_id], sender_user_id=sender)
                )
                if result["enrolled"]:
                    started.append(r["sequence_id"])
            except ProblemError:
                pass
    return started
