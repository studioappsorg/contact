"""The Demo module's sample business (StudioHub README "Demo accounts"; the format is
studioappsorg/demo docs/formats/contact.md, format 1).

StudioHub calls `GET /_studio/accounts/{a}/demo` (is the account empty?) and
`POST /_studio/accounts/{a}/demo/load`. Loading writes straight to the account's database in one
transaction, with the dates it's given, and sends nothing: no emails, webhooks or hub events,
because what it loads is the past. With `replace` (the nightly reset) the account's own records go
first; Contact's settings, stages and logins stay.
"""

from __future__ import annotations

import json
import sqlite3
from collections.abc import Iterable
from typing import Any

from .db import now
from .ids import new_id
from .schemas import phone_digits

FORMAT = 1

DATA_TABLES = (
    # Children before parents. Settings, stages, lost reasons and custom fields are the account's own setup.
    "enrolment_steps", "enrolments", "sequence_steps", "sequences", "email_messages", "tasks", "activities",
    "deals", "consent_history", "custom_values", "entity_tags", "tags", "person_organisations", "addresses",
    "person_phones", "person_emails", "people", "organisations", "audit_log", "list_link_members",
    "inbound_events", "hub_events", "hub_actions",
)  # fmt: skip

STAGES = {"lead": "stg_lead", "prospect": "stg_prospect", "client": "stg_client", "past": "stg_past"}
PIPELINE = {
    "qualified": "pst_qualified", "proposal": "pst_proposal", "negotiation": "pst_negotiation",
    "won": "pst_won", "lost": "pst_lost",
}  # fmt: skip


class DemoError(ValueError):
    """The document can't be loaded; the message says why."""


def is_empty(conn: sqlite3.Connection) -> bool:
    for table in ("people", "organisations", "deals", "activities", "tasks", "sequences"):
        if conn.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone():
            return False
    return True


def _ms(moment: str | None) -> str | None:
    """The format's `…:00Z` as Contact stores moments (milliseconds)."""
    if not moment:
        return None
    return moment[:-1] + ".000Z" if moment.endswith("Z") and "." not in moment else moment


def _existing(conn: sqlite3.Connection) -> set[str]:
    return {r[0] for r in conn.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}


def clear(conn: sqlite3.Connection) -> None:
    """Empty the account's records, for a reset. Call inside a transaction."""
    have = _existing(conn)
    for table in DATA_TABLES:
        if table in have:
            conn.execute(f"DELETE FROM {table}")


def load(conn: sqlite3.Connection, doc: dict[str, Any], users: dict[str, str]) -> dict[str, Any]:
    """Load the document. `users` maps staff keys to Contact's own user IDs. Call inside a
    transaction. Returns {ids, counts, warnings}."""
    if doc.get("format") != FORMAT:
        raise DemoError(f"Contact loads format {FORMAT}, not {doc.get('format')}")
    records: dict[str, list[dict[str, Any]]] = doc.get("records") or {}
    currency = str((doc.get("business") or {}).get("currency") or "AUD")
    stamp = now()
    ids: dict[str, str] = {}
    warnings: list[str] = []
    counts: dict[str, int] = {}

    def ref(key: str | None, kind: str) -> str | None:
        if not key:
            return None
        found = ids.get(key)
        if found is None:
            warnings.append(f"No {kind} {key!r}")
        return found

    def user(key: str | None) -> str | None:
        return users.get(key) if key else None

    tag_ids: dict[str, str] = {}

    def tag(entity: str, entity_id: str, names: Iterable[str]) -> None:
        for name in names:
            if name not in tag_ids:
                tag_ids[name] = new_id("tag")
                conn.execute("INSERT INTO tags (id, name) VALUES (?, ?)", (tag_ids[name], name))
            conn.execute(
                "INSERT OR IGNORE INTO entity_tags (entity, entity_id, tag_id) VALUES (?, ?, ?)",
                (entity, entity_id, tag_ids[name]),
            )

    for o in records.get("organisations", []):
        org_id = new_id("organisation")
        created = _ms(o["created_at"]) or stamp
        conn.execute(
            "INSERT INTO organisations (id, name, website, phone, email, notes, source, sort_name, created_at,"
            " updated_at) VALUES (?, ?, ?, ?, ?, ?, 'demo', ?, ?, ?)",
            (org_id, o["name"], o.get("website", ""), o.get("phone", ""), o.get("email", ""), o.get("notes", ""),
             o["name"].casefold(), created, created),
        )  # fmt: skip
        tag("organisation", org_id, o.get("tags", []))
        ids[o["key"]] = org_id
    counts["organisations"] = len(records.get("organisations", []))

    for p in records.get("people", []):
        person_id = new_id("person")
        created = _ms(p["created_at"]) or stamp
        first, last = p.get("first_name", ""), p.get("last_name", "")
        display = f"{first} {last}".strip() or p.get("email", "")
        marketing = p.get("marketing", "unknown")
        conn.execute(
            "INSERT INTO people (id, first_name, last_name, job_title, notes, owner_user_id, source, sort_name,"
            " created_at, updated_at, stage_id, do_not_email, marketing_consent, consent_updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (person_id, first, last, p.get("job_title", ""), p.get("notes", ""), user(p.get("owner")),
             p.get("source") or "demo", display.casefold(), created, created, STAGES.get(p.get("stage") or ""),
             int(bool(p.get("do_not_email"))), marketing, created if marketing != "unknown" else None),
        )  # fmt: skip
        if p.get("email"):
            conn.execute(
                "INSERT INTO person_emails (id, person_id, email, label, is_primary, position)"
                " VALUES (?, ?, ?, 'personal', 1, 0)",
                (new_id("email"), person_id, p["email"].strip().lower()),
            )
        if p.get("phone"):
            conn.execute(
                "INSERT INTO person_phones (id, person_id, phone, digits, label, is_primary, position)"
                " VALUES (?, ?, ?, ?, 'mobile', 1, 0)",
                (new_id("phone"), person_id, p["phone"], phone_digits(p["phone"])),
            )
        if p.get("organisation"):
            member_of = ref(p["organisation"], "organisation")
            if member_of:
                conn.execute(
                    "INSERT INTO person_organisations (person_id, organisation_id, role, created_at)"
                    " VALUES (?, ?, ?, ?)",
                    (person_id, member_of, p.get("role", ""), created),
                )
        if marketing != "unknown" or p.get("do_not_email"):
            field, value = ("do_not_email", "1") if p.get("do_not_email") else ("marketing_consent", marketing)
            conn.execute(
                "INSERT INTO consent_history (id, person_id, field, value, source, origin, at)"
                " VALUES (?, ?, ?, ?, ?, ?, ?)",
                (new_id("consent"), person_id, field, value,
                 "Unsubscribed in Campaign" if p.get("do_not_email") else "Signed up on the website",
                 "mail" if p.get("do_not_email") else "contact", created),
            )  # fmt: skip
        tag("person", person_id, p.get("tags", []))
        ids[p["key"]] = person_id
    counts["people"] = len(records.get("people", []))

    for d in records.get("deals", []):
        deal_id = new_id("deal")
        stage = d.get("stage", "qualified")
        status = stage if stage in ("won", "lost") else "open"
        created = _ms(d["created_at"]) or stamp
        conn.execute(
            "INSERT INTO deals (id, title, person_id, organisation_id, value_cents, currency, expected_close,"
            " stage_id, position, owner_user_id, status, lost_reason, notes, closed_at, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (deal_id, d["title"], ref(d.get("person"), "person"), ref(d.get("organisation"), "organisation"),
             round(float(d.get("value") or 0) * 100), currency, d.get("expected_close"), PIPELINE[stage],
             float(len(ids)), user(d.get("owner")), status, d.get("lost_reason", ""), d.get("notes", ""),
             _ms(d.get("closed_at")), created, _ms(d.get("closed_at")) or created),
        )  # fmt: skip
        ids[d["key"]] = deal_id
    counts["deals"] = len(records.get("deals", []))

    last_seen: dict[str, str] = {}
    for a in records.get("activities", []):
        when = _ms(a["occurred_at"]) or stamp
        about = ref(a.get("person"), "person")
        kind = a.get("type", "note")
        payload = {"demo": True, **({"app": a["app"]} if a.get("app") else {})}
        conn.execute(
            "INSERT INTO activities (id, type, subject, body, occurred_at, direction, person_id, organisation_id,"
            " deal_id, user_id, user_name, source_app, payload, created_at, updated_at)"
            " VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            (new_id("activity"), kind, a.get("subject", ""), a.get("body", ""), when, a.get("direction"), about,
             ref(a.get("organisation"), "organisation"), ref(a.get("deal"), "deal"), user(a.get("by_key")),
             a.get("by", ""), a.get("app") or "contact", json.dumps(payload), when, when),
        )  # fmt: skip
        if about and kind != "system" and when > last_seen.get(about, ""):
            last_seen[about] = when
    conn.executemany("UPDATE people SET last_activity_at = ? WHERE id = ?", [(v, k) for k, v in last_seen.items()])
    counts["activities"] = len(records.get("activities", []))

    for t in records.get("tasks", []):
        done = _ms(t.get("completed_at"))
        due_date, due_time = t.get("due_date"), t.get("due_time")
        due_at = f"{due_date}T{due_time or '23:59'}:00.000Z" if due_date else None
        task_id = new_id("task")
        assignee = user(t.get("assignee"))
        conn.execute(
            "INSERT INTO tasks (id, title, notes, due_date, due_time, due_at, priority, status, assignee_user_id,"
            " person_id, organisation_id, deal_id, source, created_by, completed_at, completed_by, created_at,"
            " updated_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 'demo', ?, ?, ?, ?, ?)",
            (task_id, t["title"], t.get("notes", ""), due_date, due_time, due_at, t.get("priority", "normal"),
             "done" if done else "open", assignee, ref(t.get("person"), "person"),
             ref(t.get("organisation"), "organisation"), ref(t.get("deal"), "deal"), assignee, done,
             assignee if done else None, _ms(t["created_at"]) or stamp, done or _ms(t["created_at"]) or stamp),
        )  # fmt: skip
        ids[t["key"]] = task_id
    counts["tasks"] = len(records.get("tasks", []))

    enrolled = 0
    for s in records.get("sequences", []):
        seq_id = new_id("sequence")
        created = _ms(s["created_at"]) or stamp
        conn.execute(
            "INSERT INTO sequences (id, name, description, status, owner_user_id, created_at, updated_at)"
            " VALUES (?, ?, ?, 'active', ?, ?, ?)",
            (seq_id, s["name"], s.get("description", ""), user(s.get("owner")), created, created),
        )
        step_ids = []
        for n, step in enumerate(s.get("steps", [])):
            step_id = new_id("step")
            conn.execute(
                "INSERT INTO sequence_steps (id, sequence_id, position, type, delay_days, send_mode, subject, body,"
                " task_title) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (step_id, seq_id, n, step["type"], int(step.get("delay_days", 0)), step.get("send_mode", "review"),
                 step.get("subject", ""), step.get("body", ""), step.get("task_title", "")),
            )  # fmt: skip
            step_ids.append(step_id)
        for e in s.get("enrolments", []):
            enrolled_person = ref(e.get("person"), "person")
            sender = user(e.get("sender"))
            if enrolled_person is None or sender is None:
                warnings.append(f"Skipped enrolment {e['key']}: no person or sender")
                continue
            enrolment_id = new_id("enrolment")
            conn.execute(
                "INSERT INTO enrolments (id, sequence_id, person_id, sender_user_id, status, stop_reason, started_at,"
                " finished_at, created_by) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (enrolment_id, seq_id, enrolled_person, sender, e.get("status", "active"), e.get("stop_reason", ""),
                 _ms(e["started_at"]) or stamp, _ms(e.get("finished_at")), sender),
            )  # fmt: skip
            for n, step in enumerate(e.get("steps", [])):
                if n >= len(step_ids):
                    break
                conn.execute(
                    "INSERT INTO enrolment_steps (id, enrolment_id, step_id, position, scheduled_at, status,"
                    " draft_subject, draft_body, completed_at) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                    (new_id("step"), enrolment_id, step_ids[n], n, _ms(step["scheduled_at"]) or stamp,
                     step.get("status", "scheduled"), step.get("draft_subject", ""), step.get("draft_body", ""),
                     _ms(step.get("completed_at"))),
                )  # fmt: skip
            ids[e["key"]] = enrolment_id
            enrolled += 1
        ids[s["key"]] = seq_id
    counts["sequences"] = len(records.get("sequences", []))
    counts["enrolments"] = enrolled
    return {"ids": ids, "counts": counts, "warnings": warnings[:50]}
