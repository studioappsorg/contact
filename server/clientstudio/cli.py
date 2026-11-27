"""Command line: `clientstudio serve | migrate | create-api-key | list-accounts`."""

from __future__ import annotations

import argparse
import os
import sys

from .auth import SCOPES, create_key, parse_scopes
from .config import Settings
from .db import connect, migrate, transaction


def _serve(args: argparse.Namespace) -> int:
    import uvicorn

    trusted = os.environ.get("CLIENTSTUDIO_TRUSTED_PROXIES", "127.0.0.1")
    uvicorn.run(
        "clientstudio.app:create_app",
        factory=True,
        host=args.host,
        port=args.port,
        proxy_headers=True,
        forwarded_allow_ips=trusted,
    )
    return 0


def _migrate(_: argparse.Namespace) -> int:
    applied = migrate(Settings.from_env())
    print("Applied: " + ", ".join(applied) if applied else "Databases are up to date.")
    return 0


def _list_accounts(_: argparse.Namespace) -> int:
    from . import tenancy

    settings = Settings.from_env()
    migrate(settings)
    conn = connect(settings.database_path)
    try:
        rows = conn.execute("SELECT * FROM accounts ORDER BY created_at").fetchall()
        for r in rows:
            info = tenancy.summary(settings, conn, r)
            print(f"{r['id']}  {info['name']}  ({r['status']}; {info['contacts']} people)")
    finally:
        conn.close()
    if not rows:
        print("No accounts yet: set the install up in the web app.")
    return 0


def _create_key(args: argparse.Namespace) -> int:
    try:
        scopes = parse_scopes(args.scopes)
    except ValueError as exc:
        print(exc, file=sys.stderr)
        return 2
    settings = Settings.from_env()
    migrate(settings)
    conn = connect(settings.database_path)
    try:
        rows = conn.execute("SELECT id, name FROM accounts ORDER BY created_at").fetchall()
        wanted = [r for r in rows if not args.account or args.account in (r["id"], r["name"])]
        if len(wanted) != 1:
            print("Say which account with --account (id or name). Accounts:", file=sys.stderr)
            for r in rows:
                print(f"  {r['id']}  {r['name']}", file=sys.stderr)
            return 2
        with transaction(conn):
            key = create_key(conn, wanted[0]["id"], args.name, scopes)
    finally:
        conn.close()
    print(key.token)
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="clientstudio", description="ClientStudio: a simple CRM.")
    sub = parser.add_subparsers(dest="command", required=True)
    serve = sub.add_parser("serve", help="Run the web app, API and worker")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8090)
    serve.set_defaults(func=_serve)
    sub.add_parser("migrate", help="Bring the databases up to date").set_defaults(func=_migrate)
    sub.add_parser("list-accounts", help="List the accounts on this install").set_defaults(func=_list_accounts)
    key = sub.add_parser("create-api-key", help="Make an API key and print it")
    key.add_argument("--name", required=True)
    key.add_argument("--account", default="")
    key.add_argument("--scopes", default="read write", help=f"Any of: {' '.join(SCOPES)}")
    key.set_defaults(func=_create_key)
    args = parser.parse_args(argv)
    result: int = args.func(args)
    return result


if __name__ == "__main__":
    raise SystemExit(main())
