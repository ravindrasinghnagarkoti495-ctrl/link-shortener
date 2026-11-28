import asyncio
import sqlite3

import pytest

from snip.db import SqliteDB
from snip.links import LinkError, LinkStore, validate_alias, validate_url
from snip.ratelimit import RateLimiter


def new_store():
    return LinkStore(SqliteDB(":memory:"))


def test_codes_are_unique_and_url_safe():
    store = new_store()
    codes = {asyncio.run(store.create("https://example.com"))[0].code for _ in range(500)}
    assert len(codes) == 500
    assert all(c.isalnum() and len(c) == 7 for c in codes)


def test_retries_when_a_random_code_collides(monkeypatch):
    store = new_store()
    asyncio.run(store.create("https://example.com", alias="AAAAAAA"))
    picks = iter("AAAAAAA" + "BBBBBBB")
    monkeypatch.setattr("snip.links.secrets.choice", lambda _alphabet: next(picks))

    link, _ = asyncio.run(store.create("https://example.com/2"))
    assert link.code == "BBBBBBB"


def test_only_a_hash_of_the_token_is_stored():
    store = new_store()
    link, token = asyncio.run(store.create("https://example.com"))
    stored = store.db.conn.execute("SELECT token_hash FROM links WHERE code = ?", (link.code,)).fetchone()[0]
    assert token not in stored
    assert len(stored) == 64


def test_deleting_a_link_deletes_its_clicks():
    store = new_store()
    link, token = asyncio.run(store.create("https://example.com"))
    asyncio.run(store.record_click(link.code, None))
    asyncio.run(store.delete(link.code, token))
    assert store.db.conn.execute("SELECT COUNT(*) FROM clicks").fetchone()[0] == 0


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
    conn = SqliteDB(":memory:").conn
    with pytest.raises(sqlite3.IntegrityError):
        conn.execute("INSERT INTO clicks (code, clicked_at) VALUES ('missing', 'now')")


class FakeD1Statement:
    """Just enough of the D1 API to check the adapter's plumbing."""

    def __init__(self, db, sql):
        self.db, self.sql, self.params = db, sql, ()

    def bind(self, *params):
        self.params = params
        return self

    async def run(self):
        self.db.calls.append((self.sql, self.params))
        if self.db.fail_with:
            raise Exception(self.db.fail_with)

    async def first(self):
        return self.db.rows[0] if self.db.rows else None

    async def all(self):
        return type("Result", (), {"results": self.db.rows})()


class FakeD1:
    def __init__(self, rows=None, fail_with=None):
        self.rows, self.fail_with, self.calls = rows or [], fail_with, []

    def prepare(self, sql):
        return FakeD1Statement(self, sql)


def test_d1_adapter_maps_rows_and_unique_errors():
    from snip.db import D1DB, Duplicate

    db = D1DB(FakeD1(rows=[{"code": "abc", "n": 2}]))
    assert asyncio.run(db.one("SELECT 1")) == {"code": "abc", "n": 2}
    assert asyncio.run(db.all("SELECT 1")) == [{"code": "abc", "n": 2}]

    failing = D1DB(FakeD1(fail_with="D1_ERROR: UNIQUE constraint failed: links.code"))
    with pytest.raises(Duplicate):
        asyncio.run(failing.run("INSERT ...", "abc"))


def test_link_store_works_on_d1_adapter():
    from snip.db import D1DB

    fake = FakeD1()
    store = LinkStore(D1DB(fake))
    link, _ = asyncio.run(store.create("https://example.com", alias="my-cv"))
    assert link.code == "my-cv"
    sql, params = fake.calls[0]
    assert sql.startswith("INSERT INTO links")
    assert params[0] == "my-cv"
