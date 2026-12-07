from __future__ import annotations

import smtplib
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any, ClassVar
from unittest import mock

import pytest
from fastapi.testclient import TestClient

from studioapps.contact import tenancy
from studioapps.contact.app import create_app
from studioapps.contact.auth import create_key, parse_scopes
from studioapps.contact.config import Place, Settings
from studioapps.contact.db import connect, transaction


@pytest.fixture
def settings(tmp_path: Path) -> Settings:
    return Settings(data_dir=tmp_path / "data")


@pytest.fixture
def client(settings: Settings) -> Iterator[TestClient]:
    with TestClient(create_app(settings)) as test_client:  # runs startup (migrations)
        yield test_client


def default_account(settings: Settings) -> Place:
    existing = tenancy.places(settings)
    if existing:
        return existing[0]
    main = connect(settings.database_path)
    try:
        account_id = tenancy.create(settings, main, "Test account", None)
    finally:
        main.close()
    return tenancy.place(settings, account_id)


@pytest.fixture
def make_key(settings: Settings, client: TestClient) -> Callable[[str], dict[str, str]]:
    def make(scopes: str = "read write") -> dict[str, str]:
        where = default_account(settings)
        conn = connect(settings.database_path)
        with transaction(conn):
            key = create_key(conn, where.account_id, "test", parse_scopes(scopes))
        conn.close()
        return {"Authorization": f"Bearer {key.token}"}

    return make


@pytest.fixture
def auth(make_key: Callable[[str], dict[str, str]]) -> dict[str, str]:
    return make_key("read write send")


@pytest.fixture
def person(client: TestClient, auth: dict[str, str]) -> Callable[..., dict[str, Any]]:
    """Make a person quickly: person("Jane Smith", email="jane@example.com")."""

    def make(name: str = "Jane Smith", **extra: Any) -> dict[str, Any]:
        first, _, last = name.partition(" ")
        body: dict[str, Any] = {"first_name": first, "last_name": last}
        if "email" in extra:
            body["emails"] = [{"email": extra.pop("email")}]
        body.update(extra)
        response = client.post("/api/v1/people", json=body, headers=auth)
        assert response.status_code == 201, response.text
        result: dict[str, Any] = response.json()
        return result

    return make


def login(client: TestClient, email: str = "owner@example.com", password: str = "correct horse battery") -> str:
    """Set up the install through the API and return the CSRF token (cookie kept by client)."""
    response = client.post(
        "/api/v1/auth/setup",
        json={"name": "Owner", "email": email, "password": password, "account": "Acme"},
    )
    assert response.status_code == 200, response.text
    token: str = response.json()["csrf_token"]
    return token


class FakeSMTP:
    sent: ClassVar[list[Any]] = []

    def __init__(self, host: str, port: int, timeout: int = 0) -> None:
        self.host = host

    def __enter__(self) -> FakeSMTP:
        return self

    def __exit__(self, *exc: object) -> None:
        return None

    def starttls(self, **_: Any) -> None:
        return None

    def login(self, user: str, password: str) -> None:
        if password != "secret":
            raise smtplib.SMTPAuthenticationError(535, b"bad")

    def send_message(self, message: Any) -> None:
        FakeSMTP.sent.append(message)


@pytest.fixture
def fake_smtp() -> Any:
    FakeSMTP.sent = []
    with mock.patch("smtplib.SMTP", FakeSMTP):
        yield FakeSMTP
