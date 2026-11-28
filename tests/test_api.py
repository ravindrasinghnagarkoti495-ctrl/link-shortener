import asyncio
from datetime import timedelta

import pytest
from fastapi.testclient import TestClient

from snip.config import Settings
from snip.links import utcnow
from snip.main import create_app


@pytest.fixture
def client():
    return TestClient(create_app(Settings(database_path=":memory:", create_limit_per_minute=1000)))


def shorten(client, **body):
    body.setdefault("url", "https://example.com/some/long/path?x=1")
    return client.post("/api/links", json=body)


def test_create_and_follow(client):
    res = shorten(client)
    assert res.status_code == 201
    data = res.json()
    assert len(data["code"]) == 7
    assert data["short_url"] == f"http://testserver/{data['code']}"
    assert data["manage_token"]

    follow = client.get(f"/{data['code']}", follow_redirects=False)
    assert follow.status_code == 302
    assert follow.headers["location"] == "https://example.com/some/long/path?x=1"
    assert follow.headers["cache-control"] == "no-store"


def test_clicks_and_referrers_are_counted(client):
    code = shorten(client).json()["code"]
    client.get(f"/{code}", follow_redirects=False, headers={"Referer": "https://www.linkedin.com/feed/"})
    client.get(f"/{code}", follow_redirects=False, headers={"Referer": "https://www.linkedin.com/in/x"})
    client.get(f"/{code}", follow_redirects=False)

    stats = client.get(f"/api/links/{code}").json()
    assert stats["clicks"] == 3
    assert stats["last_clicked_at"] is not None
    assert stats["top_referrers"] == [
        {"source": "www.linkedin.com", "clicks": 2},
        {"source": "direct", "clicks": 1},
    ]
    assert len(stats["daily"]) == 7
    assert stats["daily"][-1]["clicks"] == 3
    # the token is only ever returned once, when the link is created
    assert "manage_token" not in stats


def test_custom_alias(client):
    res = shorten(client, alias="my-cv")
    assert res.json()["code"] == "my-cv"
    assert client.get("/my-cv", follow_redirects=False).status_code == 302

    taken = shorten(client, alias="my-cv")
    assert taken.status_code == 409
    assert "taken" in taken.json()["detail"]


@pytest.mark.parametrize("alias", ["ab", "has space", "x" * 33, "emoji🙂"])
def test_bad_alias(client, alias):
    assert shorten(client, alias=alias).status_code == 400


@pytest.mark.parametrize("alias", ["api", "static", "healthz", "API"])
def test_reserved_alias(client, alias):
    assert shorten(client, alias=alias).status_code == 409


@pytest.mark.parametrize(
    "url",
    ["javascript:alert(1)", "ftp://example.com/file", "example.com", "https://", "data:text/html,hi"],
)
def test_only_http_links(client, url):
    res = shorten(client, url=url)
    assert res.status_code == 400
    assert "http" in res.json()["detail"]


def test_refuses_to_shorten_its_own_links(client):
    code = shorten(client).json()["code"]
    res = shorten(client, url=f"http://testserver/{code}")
    assert res.status_code == 400


def test_expired_links_stop_working(client):
    store = client.app.state.store
    link, _ = asyncio.run(store.create("https://example.com", expires_in_days=1, now=utcnow() - timedelta(days=2)))

    res = client.get(f"/{link.code}", follow_redirects=False)
    assert res.status_code == 410
    assert "expired" in res.text
    assert client.get(f"/api/links/{link.code}").json()["expired"] is True


def test_expiry_is_validated(client):
    assert shorten(client, expires_in_days=0).status_code == 422
    assert shorten(client, expires_in_days=400).status_code == 422
    assert shorten(client, expires_in_days=30).json()["expires_at"] is not None


def test_unknown_code_shows_404_page(client):
    res = client.get("/nope123")
    assert res.status_code == 404
    assert "This link doesn" in res.text


def test_delete_needs_the_right_token(client):
    data = shorten(client).json()
    code = data["code"]

    assert client.delete(f"/api/links/{code}", headers={"X-Manage-Token": "wrong"}).status_code == 403
    assert client.delete(f"/api/links/{code}").status_code == 422  # header missing
    assert client.delete(f"/api/links/{code}", headers={"X-Manage-Token": data["manage_token"]}).status_code == 204
    assert client.get(f"/{code}").status_code == 404


def test_link_qr_png_and_svg(client):
    code = shorten(client).json()["code"]

    png = client.get(f"/api/links/{code}/qr")
    assert png.status_code == 200
    assert png.headers["content-type"] == "image/png"
    assert png.content.startswith(b"\x89PNG")

    svg = client.get(f"/api/links/{code}/qr", params={"format": "svg", "fg": "000000", "bg": "ffffff"})
    assert svg.headers["content-type"] == "image/svg+xml"
    assert b"<svg" in svg.content
    assert b"#000" in svg.content.lower() or b"#000000" in svg.content.lower()


def test_qr_for_any_text(client):
    res = client.get("/api/qr", params={"data": "hello world", "size": 4})
    assert res.status_code == 200
    assert res.content.startswith(b"\x89PNG")


@pytest.mark.parametrize("params", [{"fg": "zzzzzz"}, {"bg": "#12"}, {"format": "gif"}, {"size": 100}])
def test_qr_rejects_bad_options(client, params):
    res = client.get("/api/qr", params={"data": "x", **params})
    assert res.status_code in (400, 422)


def test_qr_for_unknown_link(client):
    assert client.get("/api/links/missing/qr").status_code == 404


def test_rate_limit():
    client = TestClient(create_app(Settings(database_path=":memory:", create_limit_per_minute=3)))
    codes = [shorten(client).status_code for _ in range(4)]
    assert codes == [201, 201, 201, 429]


def test_public_base_url_is_used_for_short_links():
    client = TestClient(create_app(Settings(database_path=":memory:", public_base_url="https://sn.ip")))
    data = shorten(client).json()
    assert data["short_url"].startswith("https://sn.ip/")


def test_home_page_and_health(client):
    assert "Snip" in client.get("/").text
    assert client.get("/healthz").json() == {"ok": True}
