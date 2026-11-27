"""Importing this registers every background job with the worker."""

from __future__ import annotations

from . import digest, events, imapsync, integrations, sequencer
from .worker import JOBS

__all__ = ["JOBS", "digest", "events", "imapsync", "integrations", "sequencer"]
