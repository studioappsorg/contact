"""/api/v1/getting-started: the first-run checklist on Today."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter

from .. import mailer
from ..deps import Db, ReadKey
from .integrations import website_settings

router = APIRouter(tags=["System"])


@router.get("/getting-started", summary="What's set up so far (for the checklist on Today)")
def getting_started(conn: Db, who: ReadKey) -> dict[str, Any]:
    def any_row(sql: str, *params: Any) -> bool:
        return conn.execute(sql, params).fetchone() is not None

    own_mail = who.kind == "user" and any_row(
        "SELECT 1 FROM mail_accounts WHERE user_id = ? AND (host != '' OR use_shared = 1)", who.id
    )
    steps = [
        ("people", any_row("SELECT 1 FROM people WHERE deleted_at IS NULL LIMIT 1")),
        ("email", own_mail or mailer.smtp_settings(conn).configured),
        ("sequence", any_row("SELECT 1 FROM sequences LIMIT 1")),
        ("mailstudio", any_row("SELECT 1 FROM app_connections WHERE app = 'mail' AND api_key != ''")),
        ("website", bool(website_settings(conn).allowed_origins)),
    ]
    return {"steps": [{"key": k, "done": bool(done)} for k, done in steps]}
