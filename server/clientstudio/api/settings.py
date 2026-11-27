"""/api/v1/settings: the open account's settings (owners change them)."""

from __future__ import annotations

import json
import sqlite3
from typing import Annotated, Any, Literal
from zoneinfo import available_timezones

from fastapi import APIRouter, Request
from pydantic import Field, field_validator

from .. import mailer
from ..db import now, transaction
from ..deps import Db, OwnerKey, OwnerReadKey, ReadKey
from ..schemas import Strict

router = APIRouter(prefix="/settings", tags=["Settings"])


class General(Strict):
    timezone: Annotated[str, Field(max_length=60)] = "Australia/Perth"
    currency: Annotated[str, Field(min_length=3, max_length=3)] = "AUD"
    week_starts: Annotated[int, Field(ge=0, le=6)] = 1
    """0 Sunday … 6 Saturday."""

    @field_validator("timezone")
    @classmethod
    def _tz(cls, value: str) -> str:
        if value not in available_timezones():
            raise ValueError(f"Unknown time zone {value!r}")
        return value

    @field_validator("currency")
    @classmethod
    def _currency(cls, value: str) -> str:
        return value.upper()


def get_group(conn: sqlite3.Connection, key: str, model: type[Any]) -> Any:
    row = conn.execute("SELECT value FROM settings WHERE key = ?", (key,)).fetchone()
    data = json.loads(row["value"]) if row else {}
    try:
        return model(**data)
    except ValueError:
        return model()


def put_group(conn: sqlite3.Connection, key: str, value: Strict) -> None:
    conn.execute(
        "INSERT INTO settings (key, value, updated_at) VALUES (?, ?, ?)"
        " ON CONFLICT (key) DO UPDATE SET value = excluded.value, updated_at = excluded.updated_at",
        (key, value.model_dump_json(), now()),
    )


def general(conn: sqlite3.Connection) -> General:
    result: General = get_group(conn, "general", General)
    return result


@router.get("", summary="The account's settings")
def read_settings(conn: Db, _: ReadKey) -> dict[str, Any]:
    return {"general": general(conn).model_dump()}


@router.put("/general", summary="Change the general settings")
def put_general(body: General, conn: Db, _: OwnerKey) -> dict[str, Any]:
    with transaction(conn):
        put_group(conn, "general", body)
    return body.model_dump()


@router.get("/timezones", summary="Time zone names")
def timezones(_: ReadKey) -> dict[str, Any]:
    return {"data": sorted(z for z in available_timezones() if "/" in z and not z.startswith("Etc/"))}


# ---------------------------------------------------------------------------
# Email sending (SMTP)


class SmtpIn(Strict):
    host: Annotated[str, Field(max_length=200)] = ""
    port: Annotated[int, Field(ge=1, le=65535)] = 587
    username: Annotated[str, Field(max_length=200)] = ""
    password: Annotated[str, Field(max_length=500)] | None = None
    """Leave out to keep the current password."""
    security: Literal["starttls", "tls", "none"] = "starttls"
    from_name: Annotated[str, Field(max_length=200)] = ""
    from_email: Annotated[str, Field(max_length=200)] = ""


class TestSend(Strict):
    to: Annotated[str, Field(min_length=3, max_length=200)]


@router.get("/smtp", summary="Email sending settings (no password)")
def read_smtp(conn: Db, _: OwnerReadKey) -> dict[str, Any]:
    return mailer.smtp_settings(conn).public()


@router.put("/smtp", summary="Change email sending settings")
def put_smtp(body: SmtpIn, conn: Db, _: OwnerKey) -> dict[str, Any]:
    current = mailer.smtp_settings(conn)
    data = body.model_dump()
    if body.password is None:
        data["password"] = current.password
    updated = mailer.Smtp(**data)
    with transaction(conn):
        put_group(conn, "smtp", updated)
    return updated.public()


@router.post("/smtp/test", summary="Send a test email")
def test_smtp(body: TestSend, request: Request, conn: Db, _: OwnerKey) -> dict[str, Any]:
    config = mailer.smtp_settings(conn)
    message = mailer.Message(
        to=body.to,
        subject="ClientStudio test email",
        text="This is a test from ClientStudio. Your email settings work.",
    )
    try:
        mailer.send(config, [mailer.build(message, config)])
    except mailer.SendError as exc:
        return {"ok": False, "message": str(exc)}
    return {"ok": True, "message": f"Sent to {body.to}."}
