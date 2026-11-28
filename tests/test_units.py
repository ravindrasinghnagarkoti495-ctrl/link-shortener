import sqlite3

import pytest

from app.db import connect
from app.links import LinkError, LinkStore, validate_alias, validate_url
from app.ratelimit import RateLimiter


def test_codes_are_unique_and_url_safe():
    store = LinkStore(connect(":memory:"))
    codes = {store.create("https://example.com")[0].code for _ in range(500)}
    assert len(codes) == 500
    assert all(c.isalnum() and len(c) == 7 for c in codes)


def test_retries_when_a_random_code_collides(monkeypatch):
    store = LinkStore(connect(":memory:"))
    store.create("https://example.com", alias="AAAAAAA")
    picks = iter("AAAAAAA" + "BBBBBBB")
    monkeypatch.setattr("app.links.secrets.choice", lambda _alphabet: next(picks))

    link, _ = store.create("https://example.com/2")
    assert link.code == "BBBBBBB"


def test_only_a_hash_of_the_token_is_stored():
    conn = connect(":memory:")
    store = LinkStore(conn)
    link, token = store.create("https://example.com")
    stored = conn.execute("SELECT token_hash FROM links WHERE code = ?", (link.code,)).fetchone()[0]
    assert token not in stored
    assert len(stored) == 64


def test_deleting_a_link_deletes_its_clicks():
    conn = connect(":memory:")
    store = LinkStore(conn)
    link, token = store.create("https://example.com")
    store.record_click(link.code, None)
    store.delete(link.code, token)
    assert conn.execute("SELECT COUNT(*) FROM clicks").fetchone()[0] == 0


def test_url_validation():
    assert validate_url("  https://example.com/x  ") == "https://example.com/x"
    with pytest.raises(LinkError):
        validate_url("https://" + "a" * 3000 + ".com")
    with pytest.raises(LinkError):
        validate_url("https://short.ly/abc", own_host="short.ly")


def test_alias_validation():
    assert validate_alias("Ravi_CV-2026") == "Ravi_CV-2026"
    with pytest.raises(LinkError):
        validate_alias("../etc")


def test_rate_limiter_refills_over_time():
    now = [0.0]
    limiter = RateLimiter(per_minute=2, clock=lambda: now[0])
    assert limiter.allow("ip") and limiter.allow("ip")
    assert not limiter.allow("ip")
    assert limiter.allow("other-ip")  # limits are per key
    now[0] += 30  # half a minute = one token back
    assert limiter.allow("ip")
    assert not limiter.allow("ip")


def test_schema_has_foreign_keys_on():
    conn = connect(":memory:")
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO clicks (code, clicked_at) VALUES ('missing', 'now')")
