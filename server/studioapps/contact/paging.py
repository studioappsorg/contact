"""Keyset pagination: a cursor is the last row's sort values, base64-encoded JSON.
Stable while rows are added, and fast at any depth.

Numbered pages, for screens: with `offset`, skip that many instead, and say how many there are
altogether (`total`). Without it, nothing is counted."""

from __future__ import annotations

import base64
import binascii
import json
import sqlite3
from typing import Annotated, Any

from fastapi import Depends, Query

from .errors import ProblemError


def encode(values: list[Any]) -> str:
    return base64.urlsafe_b64encode(json.dumps(values).encode()).decode().rstrip("=")


def decode(cursor: str) -> list[Any]:
    try:
        raw = base64.urlsafe_b64decode(cursor + "=" * (-len(cursor) % 4))
        values = json.loads(raw)
    except (binascii.Error, UnicodeDecodeError, ValueError):
        raise ProblemError(400, "bad-cursor", "Invalid cursor", "Use the `next_cursor` value as given.") from None
    if not isinstance(values, list):
        raise ProblemError(400, "bad-cursor", "Invalid cursor", "Use the `next_cursor` value as given.")
    return values


class Page:
    def __init__(
        self,
        cursor: Annotated[str | None, Query(description="`next_cursor` from the previous page")] = None,
        limit: Annotated[int, Query(ge=1, le=500)] = 50,
        offset: Annotated[
            int | None, Query(ge=0, le=10_000_000, description="Instead of `cursor`: skip this many, and get `total`")
        ] = None,
    ) -> None:
        self.after = decode(cursor) if cursor and offset is None else None
        self.limit = limit
        self.offset = offset

    @property
    def window(self) -> tuple[int, int]:
        """For `LIMIT ? OFFSET ?`: one more than asked for, to see whether there are more."""
        return self.limit + 1, self.offset or 0

    def total(self, conn: sqlite3.Connection, source: str, params: list[Any]) -> dict[str, int]:
        """How many rows `source` (the SQL after FROM) has, when numbered pages were asked for."""
        if self.offset is None:
            return {}
        return {"total": conn.execute(f"SELECT COUNT(*) FROM {source}", params).fetchone()[0]}

    def result(self, rows: list[dict[str, Any]], key: list[str]) -> dict[str, Any]:
        """From up to limit + 1 rows, ordered by `key` (ending in a unique column)."""
        has_more = len(rows) > self.limit
        data = rows[: self.limit]
        next_cursor = encode([data[-1][k] for k in key]) if has_more and data else None
        return {"data": data, "next_cursor": next_cursor}


Paging = Annotated[Page, Depends()]


def after_clause(columns: list[str], values: list[Any] | None, descending: bool = False) -> tuple[str, list[Any]]:
    """SQL for "after this cursor" on a multi-column order: (a, b) > (?, ?)."""
    if not values:
        return "", []
    if len(values) != len(columns):
        raise ProblemError(400, "bad-cursor", "Invalid cursor", "Use the `next_cursor` value as given.")
    op = "<" if descending else ">"
    return f" AND ({', '.join(columns)}) {op} ({', '.join('?' * len(columns))})", list(values)
