"""Working with the other Studio apps (filled in 0.9)."""

from __future__ import annotations

import sqlite3


def series_step(conn: sqlite3.Connection, step: sqlite3.Row, enrolment: sqlite3.Row) -> None:
    """A MailStudio series step: until MailStudio is connected, the step waits."""
    return None
