from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from clientstudio.app import create_app
from clientstudio.config import Settings, normalise_base_path


def test_normalise() -> None:
    assert normalise_base_path("") == "/"
    assert normalise_base_path("/") == "/"
    assert normalise_base_path("clients") == "/clients/"
    assert normalise_base_path("/clients/") == "/clients/"


def test_runs_under_a_path(tmp_path: Path) -> None:
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text('<base href="%BASE%"><script>window.CS_BASE="%BASE%"</script>')
    (web / "app.js").write_text("console.log(1)")
    settings = Settings(data_dir=tmp_path / "data", base_path="/clients/", web_dir=web)
    with TestClient(create_app(settings)) as client:
        assert client.get("/clients/api/v1/health").json()["status"] == "ok"
        assert client.get("/api/v1/health").status_code != 200
        page = client.get("/clients/people/per_x").text
        assert 'href="/clients/"' in page and 'CS_BASE="/clients/"' in page
        assert client.get("/clients/app.js").text == "console.log(1)"
        assert client.get("/clients", follow_redirects=False).headers["location"] == "/clients/"
        r = client.post(
            "/clients/api/v1/auth/setup",
            json={"name": "O", "email": "o@example.com", "password": "a long password", "account": "A"},
        )
        assert "Path=/clients/" in r.headers["set-cookie"]
        assert client.get("/clients/api/v1/auth/me").status_code == 200
