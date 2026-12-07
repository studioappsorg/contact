"""The worker job that runs due sequence steps, every minute, in every account."""

from __future__ import annotations

from . import tenancy
from .config import Settings
from .db import connect
from .repositories import sequences
from .worker import JOBS, Job


def run(settings: Settings) -> None:
    main = connect(settings.database_path)
    try:
        for where in tenancy.active_places(main, settings):
            if not where.database_path.exists():
                continue
            conn = connect(where.database_path)
            try:
                sequences.run_due(conn, main)
            finally:
                conn.close()
    finally:
        main.close()


JOBS.append(Job("sequences", 60, run))
