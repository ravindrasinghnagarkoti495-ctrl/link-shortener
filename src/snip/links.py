"""Creating, looking up and deleting short links, plus click stats.

Everything that touches the database lives here so the HTTP layer stays thin.
"""

import hashlib
import re
import secrets
import string
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Optional
from urllib.parse import urlsplit

from .db import Duplicate

ALPHABET = string.ascii_letters + string.digits
CODE_LENGTH = 7  # 62^7 ≈ 3.5 trillion codes
ALIAS_RE = re.compile(r"^[A-Za-z0-9_-]{3,32}$")
RESERVED = {"api", "static", "healthz", "docs", "redoc", "openapi.json", "favicon.ico", "robots.txt"}
MAX_URL_LENGTH = 2048


class LinkError(Exception):
    """Something about the request is wrong. ``status`` is the HTTP code to answer with."""

    def __init__(self, message: str, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


@dataclass
class Link:
    code: str
    url: str
    created_at: datetime
    expires_at: Optional[datetime]

    def is_expired(self, now: datetime) -> bool:
        return self.expires_at is not None and now >= self.expires_at


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _iso(dt: datetime) -> str:
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def _parse(value: Optional[str]) -> Optional[datetime]:
    return datetime.fromisoformat(value) if value else None


def _hash_token(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


def validate_url(url: str, own_host: Optional[str] = None) -> str:
    url = url.strip()
    if len(url) > MAX_URL_LENGTH:
        raise LinkError(f"URL is longer than {MAX_URL_LENGTH} characters")
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or not parts.netloc:
        raise LinkError("Only http:// and https:// links can be shortened")
    if own_host and parts.hostname and parts.hostname.lower() == own_host.lower():
        # a short link pointing at another short link can end up in a redirect loop
        raise LinkError("That's already a short link")
    return url


def validate_alias(alias: str) -> str:
    if not ALIAS_RE.match(alias):
        raise LinkError("Custom names can use 3–32 letters, numbers, - and _")
    if alias.lower() in RESERVED:
        raise LinkError(f'"{alias}" is reserved, try another name', status=409)
    return alias


class LinkStore:
    """All link and click queries. ``db`` is a ``SqliteDB`` or ``D1DB`` (see db.py)."""

    def __init__(self, db) -> None:
        self.db = db

    @staticmethod
    def _row_to_link(row: Dict) -> Link:
        return Link(
            code=row["code"],
            url=row["url"],
            created_at=_parse(row["created_at"]),
            expires_at=_parse(row["expires_at"]),
        )

    async def create(
        self,
        url: str,
        alias: Optional[str] = None,
        expires_in_days: Optional[int] = None,
        now: Optional[datetime] = None,
    ):
        """Returns (link, manage_token). The token is shown once and only its hash is stored."""
        now = (now or utcnow()).replace(microsecond=0)
        expires_at = now + timedelta(days=expires_in_days) if expires_in_days else None
        token = secrets.token_urlsafe(24)

        # random codes can collide (very rarely), so retry a few times
        attempts = 1 if alias else 5
        for _ in range(attempts):
            code = alias or "".join(secrets.choice(ALPHABET) for _ in range(CODE_LENGTH))
            try:
                await self.db.run(
                    "INSERT INTO links (code, url, created_at, expires_at, token_hash) VALUES (?, ?, ?, ?, ?)",
                    code,
                    url,
                    _iso(now),
                    _iso(expires_at) if expires_at else None,
                    _hash_token(token),
                )
                return Link(code, url, now, expires_at), token
            except Duplicate:
                if alias:
                    raise LinkError(f'"{alias}" is already taken, try another name', status=409) from None
        raise LinkError("Couldn't generate a free code, please try again", status=503)

    async def get(self, code: str) -> Optional[Link]:
        row = await self.db.one("SELECT * FROM links WHERE code = ?", code)
        return self._row_to_link(row) if row else None

    async def record_click(self, code: str, referrer: Optional[str], now: Optional[datetime] = None) -> None:
        host = urlsplit(referrer).hostname if referrer else None
        await self.db.run(
            "INSERT INTO clicks (code, clicked_at, referrer) VALUES (?, ?, ?)",
            code,
            _iso(now or utcnow()),
            host,
        )

    async def delete(self, code: str, token: str) -> None:
        row = await self.db.one("SELECT token_hash FROM links WHERE code = ?", code)
        if row is None:
            raise LinkError("Link not found", status=404)
        if not secrets.compare_digest(row["token_hash"], _hash_token(token)):
            raise LinkError("That token can't delete this link", status=403)
        await self.db.run("DELETE FROM clicks WHERE code = ?", code)
        await self.db.run("DELETE FROM links WHERE code = ?", code)

    async def stats(self, code: str, days: int = 7, now: Optional[datetime] = None) -> Dict:
        now = now or utcnow()
        start = (now - timedelta(days=days - 1)).date()
        totals = await self.db.one("SELECT COUNT(*) AS total, MAX(clicked_at) AS last FROM clicks WHERE code = ?", code)
        per_day_rows = await self.db.all(
            "SELECT substr(clicked_at, 1, 10) AS day, COUNT(*) AS n FROM clicks "
            "WHERE code = ? AND clicked_at >= ? GROUP BY day",
            code,
            start.isoformat(),
        )
        referrers = await self.db.all(
            "SELECT COALESCE(referrer, 'direct') AS source, COUNT(*) AS n FROM clicks "
            "WHERE code = ? GROUP BY source ORDER BY n DESC LIMIT 5",
            code,
        )

        per_day = {r["day"]: r["n"] for r in per_day_rows}
        daily: List[Dict] = []
        for i in range(days):
            day = (start + timedelta(days=i)).isoformat()
            daily.append({"date": day, "clicks": per_day.get(day, 0)})
        return {
            "clicks": totals["total"] if totals else 0,
            "last_clicked_at": totals["last"] if totals else None,
            "daily": daily,
            "top_referrers": [{"source": r["source"], "clicks": r["n"]} for r in referrers],
        }
