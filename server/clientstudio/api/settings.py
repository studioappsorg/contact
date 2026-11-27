"""/api/v1/settings: the open account's settings (owners change them)."""

from __future__ import annotations

import json
import sqlite3
from typing import Annotated, Any
from zoneinfo import available_timezones

from fastapi import APIRouter
from pydantic import Field, field_validator

from ..db import now, transaction
from ..deps import Db, OwnerKey, ReadKey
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
