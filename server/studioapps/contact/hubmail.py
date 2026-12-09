"""Emails to clients, sent by StudioHub.

Behind StudioHub email is set up there, once for every app, so nobody has to set it up again here.
Someone who hasn't put in a mail server of their own sends through the hub: from the business's
address, with their name on it, and replies come to them. A mail server of their own is still
used when they have one.
"""

from __future__ import annotations

import logging
import sqlite3
from email.message import EmailMessage
from pathlib import Path

from studioapps import mail

from . import mailer, shared
from .config import APP_FOLDER, Settings
from .db import connect

log = logging.getLogger("contact.hubmail")

SETTINGS: Settings | None = None
"""This install's settings when it's behind StudioHub (app.create_app sets it)."""


class HubMail(mailer.Smtp):
    """How someone sends through the hub. `from_email` is their own address, where replies go."""

    account: str

    @property
    def configured(self) -> bool:
        return True


def hub_sender(settings: Settings, account: str) -> mail.Sender:
    return mail.HubSender(settings.hub_url, APP_FOLDER, account, settings.app_credential)


def config_for(conn: sqlite3.Connection, user_id: str, from_name: str = "", from_email: str = "") -> HubMail | None:
    """None when the hub doesn't send this account's email."""
    if SETTINGS is None or not shared.mail_through_hub(SETTINGS, conn):
        return None
    main = connect(SETTINGS.database_path)
    try:
        user = main.execute("SELECT name, email FROM users WHERE id = ?", (user_id,)).fetchone()
    finally:
        main.close()
    if user is None:
        return None
    # The account's folder is named after it: <data>/<account>/contact/contact.db
    path = next(row["file"] for row in conn.execute("PRAGMA database_list") if row["name"] == "main")
    return HubMail(
        account=Path(path).parent.parent.name,
        from_name=from_name or user["name"],
        from_email=from_email or user["email"],
    )


def send(config: HubMail, emails: list[EmailMessage]) -> None:
    if SETTINGS is None:
        raise mailer.SendError("Contact isn't behind StudioHub any more.")
    sender = hub_sender(SETTINGS, config.account)
    for email in emails:
        text, html = email.get_body(("plain",)), email.get_body(("html",))
        # The hub takes one person at a time, so anyone copied in gets one of their own.
        copies = [a.addr_spec for name in ("Cc", "Bcc") if email[name] for a in email[name].addresses]
        for number, to in enumerate([str(email["To"]), *copies]):
            message = mail.Message(
                to=to,
                subject=str(email["Subject"]),
                text=text.get_content() if text else "",
                html=html.get_content() if html else None,
                from_name=config.from_name,
                reply_to=config.from_email,
                headers={name: str(email[name]) for name in ("In-Reply-To", "References") if email[name]},
            )
            try:
                sender.send(message)
            except mail.MailError as exc:
                if number:  # it has gone to the person it's for: not a reason to send it again
                    log.warning("A copy of an email wasn't sent: %s", exc)
                    continue
                raise mailer.SendError(f"StudioHub couldn't send it: {exc}") from exc
