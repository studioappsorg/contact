from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from studioapps.contact.app import create_app
from studioapps.contact.config import Settings, normalise_base_path


def test_normalise() -> None:
    assert normalise_base_path("") == "/"
    assert normalise_base_path("/") == "/"
    assert normalise_base_path("contact") == "/contact/"
    assert normalise_base_path("/contact/") == "/contact/"


def test_runs_under_a_path(tmp_path: Path) -> None:
    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text('<base href="%BASE%"><script>window.CS_BASE="%BASE%"</script>')
    (web / "app.js").write_text("console.log(1)")
    settings = Settings(data_dir=tmp_path / "data", base_path="/contact/", web_dir=web)
    with TestClient(create_app(settings)) as client:
        assert client.get("/contact/api/v1/health").json()["status"] == "ok"
        assert client.get("/api/v1/health").status_code != 200
        page = client.get("/contact/people/per_x").text
        assert 'href="/contact/"' in page and 'CS_BASE="/contact/"' in page
        assert client.get("/contact/app.js").text == "console.log(1)"
        assert client.get("/contact", follow_redirects=False).headers["location"] == "/contact/"
        r = client.post(
            "/contact/api/v1/auth/setup",
            json={"name": "O", "email": "o@example.com", "password": "a long password", "account": "A"},
        )
        assert "Path=/contact/" in r.headers["set-cookie"]
        assert client.get("/contact/api/v1/auth/me").status_code == 200


def test_page_content_security_policy(tmp_path: Path) -> None:
    import base64
    import hashlib

    from studioapps.contact.app import create_app

    web = tmp_path / "web"
    web.mkdir()
    (web / "index.html").write_text('<html><script>window.CS_BASE = "%BASE%";</script></html>')
    settings = Settings(data_dir=tmp_path / "d", web_dir=web)
    with TestClient(create_app(settings)) as c:
        r = c.get("/people")
    want = base64.b64encode(hashlib.sha256(b'window.CS_BASE = "/";').digest()).decode()
    policy = r.headers["content-security-policy"]
    assert f"'sha256-{want}'" in policy and "object-src 'none'" in policy and "frame-ancestors 'self'" in policy
