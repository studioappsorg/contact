"""CSV exports of people, organisations and deals: everything, or the current filter."""

from __future__ import annotations

import csv
import io
import sqlite3
from collections.abc import Iterator
from typing import Any

from ..paging import Page
from . import deals, model, people
from . import organisations as orgs


def _csv(header: list[str], rows: Iterator[list[Any]]) -> Iterator[str]:
    buffer = io.StringIO()
    writer = csv.writer(buffer)
    buffer.write("﻿")  # so Excel reads UTF-8
    writer.writerow(header)
    yield buffer.getvalue()
    for row in rows:
        buffer.seek(0)
        buffer.truncate()
        writer.writerow(["" if v is None else v for v in row])
        yield buffer.getvalue()


def _pages(fetch: Any) -> Iterator[dict[str, Any]]:
    page = Page(cursor=None, limit=500)
    while True:
        result = fetch(page)
        yield from result["data"]
        if not result["next_cursor"]:
            break
        page = Page(cursor=result["next_cursor"], limit=500)


def people_csv(conn: sqlite3.Connection, owner_names: dict[str, str], **query: Any) -> Iterator[str]:
    custom = model.fields(conn, "person")
    header = [
        "id",
        "first_name",
        "last_name",
        "display_name",
        "job_title",
        "email",
        "other_emails",
        "phone",
        "other_phones",
        "organisation",
        "organisation_role",
        "stage",
        "tags",
        "street",
        "line2",
        "city",
        "region",
        "postcode",
        "country",
        "owner",
        "do_not_contact",
        "do_not_email",
        "marketing_consent",
        "last_contact",
        "source",
        "created_at",
        *[f["label"] for f in custom],
    ]

    def rows() -> Iterator[list[Any]]:
        for item in _pages(lambda page: people.list_people(conn, page, **query)):
            p = people.view(conn, item["id"])
            a = p["addresses"][0] if p["addresses"] else {}
            o = p["organisations"][0] if p["organisations"] else {}
            yield [
                p["id"],
                p["first_name"],
                p["last_name"],
                p["display_name"],
                p["job_title"],
                p["primary_email"],
                "; ".join(e["email"] for e in p["emails"][1:]),
                p["primary_phone"],
                "; ".join(x["phone"] for x in p["phones"][1:]),
                o.get("name"),
                o.get("role"),
                (p["stage"] or {}).get("name"),
                ", ".join(p["tags"]),
                a.get("line1"),
                a.get("line2"),
                a.get("city"),
                a.get("region"),
                a.get("postcode"),
                a.get("country"),
                owner_names.get(p["owner_user_id"] or "", ""),
                "yes" if p["consent"]["do_not_contact"] else "",
                "yes" if p["consent"]["do_not_email"] else "",
                p["consent"]["marketing_consent"],
                p["last_activity_at"],
                p["source"],
                p["created_at"],
                *[p["fields"].get(f["key"]) for f in custom],
            ]

    return _csv(header, rows())


def organisations_csv(conn: sqlite3.Connection, owner_names: dict[str, str], **query: Any) -> Iterator[str]:
    custom = model.fields(conn, "organisation")
    header = [
        "id",
        "name",
        "website",
        "phone",
        "email",
        "people",
        "tags",
        "street",
        "city",
        "region",
        "postcode",
        "country",
        "owner",
        "created_at",
        *[f["label"] for f in custom],
    ]

    def rows() -> Iterator[list[Any]]:
        for item in _pages(lambda page: orgs.list_organisations(conn, page, **query)):
            o = orgs.view(conn, item["id"])
            a = o["addresses"][0] if o["addresses"] else {}
            yield [
                o["id"],
                o["name"],
                o["website"],
                o["phone"],
                o["email"],
                len(o["people"]),
                ", ".join(o["tags"]),
                a.get("line1"),
                a.get("city"),
                a.get("region"),
                a.get("postcode"),
                a.get("country"),
                owner_names.get(o["owner_user_id"] or "", ""),
                o["created_at"],
                *[o["fields"].get(f["key"]) for f in custom],
            ]

    return _csv(header, rows())


def deals_csv(conn: sqlite3.Connection, owner_names: dict[str, str], **query: Any) -> Iterator[str]:
    header = [
        "id",
        "title",
        "value",
        "currency",
        "stage",
        "status",
        "lost_reason",
        "person",
        "organisation",
        "expected_close",
        "closed_at",
        "owner",
        "created_at",
    ]

    def rows() -> Iterator[list[Any]]:
        for d in _pages(lambda page: deals.list_deals(conn, page, **query)):
            yield [
                d["id"],
                d["title"],
                f"{d['value']:.2f}",
                d["currency"],
                (d["stage"] or {}).get("name"),
                d["status"],
                d["lost_reason"],
                (d["person"] or {}).get("name"),
                (d["organisation"] or {}).get("name"),
                d["expected_close"],
                d["closed_at"],
                owner_names.get(d["owner_user_id"] or "", ""),
                d["created_at"],
            ]

    return _csv(header, rows())
