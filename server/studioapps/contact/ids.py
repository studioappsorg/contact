"""Prefixed, time-sortable identifiers such as `per_01JD0Q5V8Z3K2M4N6P7R8S9T0V` (studioapps.common.ids)."""

from __future__ import annotations

from typing import Final

from studioapps.common import ids

PREFIXES: Final = {
    "account": "acc",
    "user": "usr",
    "api_key": "key",
    "person": "per",
    "email": "pem",
    "phone": "pph",
    "address": "adr",
    "organisation": "org",
    "stage": "stg",
    "tag": "tag",
    "field": "fld",
    "consent": "cns",
    "activity": "act",
    "audit": "aud",
    "task": "tsk",
    "pipeline_stage": "pst",
    "deal": "del",
    "lost_reason": "lrs",
    "filter": "flt",
    "import": "imp",
    "mail_account": "mac",
    "message": "msg",
    "snippet": "snp",
    "sequence": "seq",
    "step": "sst",
    "enrolment": "enr",
    "webhook": "whk",
    "delivery": "dlv",
    "event": "evt",
    "service_token": "svc",
}


def new_id(kind: str) -> str:
    return ids.new_id(PREFIXES[kind])


def has_prefix(value: str, kind: str) -> bool:
    return ids.has_prefix(value, PREFIXES[kind])
