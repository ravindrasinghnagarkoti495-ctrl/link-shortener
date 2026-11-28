"""HTTP routes. The same app runs two ways:

- with uvicorn / Docker: links live in a local SQLite file and FastAPI serves the front end
- as a Cloudflare Python Worker: links live in D1, and Cloudflare serves the front end from
  ``public/`` before the request ever reaches Python (see worker.py and wrangler.jsonc)
"""

from html import escape
from pathlib import Path
from typing import Optional
from urllib.parse import urlsplit

from fastapi import FastAPI, Header, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from pydantic import BaseModel, Field

from .config import Settings
from .db import D1DB, SqliteDB
from .links import LinkError, LinkStore, utcnow, validate_alias, validate_url
from .qr import make_qr, parse_color
from .ratelimit import RateLimiter

PUBLIC = Path(__file__).resolve().parents[2] / "public"


class CreateLink(BaseModel):
    url: str = Field(..., max_length=4096, examples=["https://example.com/a/very/long/path?with=params"])
    alias: Optional[str] = Field(None, examples=["my-cv"])
    expires_in_days: Optional[int] = Field(None, ge=1, le=365)


def _error_page(title: str, message: str, status: int) -> HTMLResponse:
    html = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>{escape(title)}</title>
<link rel="stylesheet" href="/static/style.css"></head>
<body><main class="error-page"><p class="eyebrow">{status}</p><h1>{escape(title)}</h1>
<p class="muted">{escape(message)}</p><a class="btn btn--primary" href="/">Make a short link</a></main></body></html>"""
    return HTMLResponse(html, status_code=status)


def _client_ip(request: Request) -> str:
    # Cloudflare puts the visitor's address in this header; locally we use the socket
    ip = request.headers.get("cf-connecting-ip")
    if ip:
        return ip
    return request.client.host if request.client else "unknown"


def create_app(settings: Optional[Settings] = None, worker: bool = False) -> FastAPI:
    """``worker=True`` means running on Cloudflare: use the D1 binding from each request."""
    settings = settings or Settings.from_env()
    limiter = RateLimiter(settings.create_limit_per_minute)

    app = FastAPI(title="Link shortener", version="1.0.0", docs_url="/api/docs", redoc_url=None)

    if not worker:
        from fastapi.staticfiles import StaticFiles

        app.state.store = LinkStore(SqliteDB(settings.database_path))
        app.mount("/static", StaticFiles(directory=PUBLIC / "static"), name="static")

    def store_for(request: Request) -> LinkStore:
        if worker:
            return LinkStore(D1DB(request.scope["env"].DB))
        return app.state.store

    def base_url(request: Request) -> str:
        return (settings.public_base_url or str(request.base_url)).rstrip("/")

    def link_json(request: Request, link, token: Optional[str] = None) -> dict:
        data = {
            "code": link.code,
            "url": link.url,
            "short_url": f"{base_url(request)}/{link.code}",
            "qr_url": f"{base_url(request)}/api/links/{link.code}/qr",
            "created_at": link.created_at.isoformat(),
            "expires_at": link.expires_at.isoformat() if link.expires_at else None,
        }
        if token:
            data["manage_token"] = token
        return data

    def qr_response(data: str, fmt: str, size: int, fg: str, bg: str) -> Response:
        try:
            body, media_type = make_qr(data, fmt, size, parse_color(fg), parse_color(bg))
        except ValueError as exc:
            return JSONResponse({"detail": str(exc)}, status_code=400)
        return Response(body, media_type=media_type, headers={"Cache-Control": "public, max-age=86400"})

    @app.exception_handler(LinkError)
    async def link_error(_request: Request, exc: LinkError):
        return JSONResponse({"detail": str(exc)}, status_code=exc.status)

    # --- API ------------------------------------------------------------------

    @app.post("/api/links", status_code=201)
    async def create_link(body: CreateLink, request: Request):
        if not limiter.allow(_client_ip(request)):
            return JSONResponse({"detail": "Too many links, slow down a little"}, status_code=429)
        url = validate_url(body.url, own_host=urlsplit(base_url(request)).hostname)
        alias = validate_alias(body.alias.strip()) if body.alias and body.alias.strip() else None
        link, token = await store_for(request).create(url, alias=alias, expires_in_days=body.expires_in_days)
        return link_json(request, link, token)

    @app.get("/api/links/{code}")
    async def get_link(code: str, request: Request, days: int = Query(7, ge=1, le=90)):
        store = store_for(request)
        link = await store.get(code)
        if link is None:
            raise LinkError("Link not found", status=404)
        stats = await store.stats(code, days)
        return {**link_json(request, link), "expired": link.is_expired(utcnow()), **stats}

    @app.delete("/api/links/{code}", status_code=204)
    async def delete_link(code: str, request: Request, x_manage_token: str = Header(...)):
        await store_for(request).delete(code, x_manage_token)
        return Response(status_code=204)

    @app.get("/api/links/{code}/qr")
    async def link_qr(
        code: str,
        request: Request,
        format: str = Query("png", pattern="^(png|svg)$"),
        size: int = Query(10, ge=1, le=40),
        fg: str = "13213f",
        bg: str = "ffffff",
    ):
        if await store_for(request).get(code) is None:
            raise LinkError("Link not found", status=404)
        return qr_response(f"{base_url(request)}/{code}", format, size, fg, bg)

    @app.get("/api/qr")
    async def any_qr(
        data: str = Query(..., min_length=1, max_length=2000),
        format: str = Query("png", pattern="^(png|svg)$"),
        size: int = Query(10, ge=1, le=40),
        fg: str = "13213f",
        bg: str = "ffffff",
    ):
        return qr_response(data, format, size, fg, bg)

    @app.get("/healthz")
    async def health():
        return {"ok": True}

    # --- pages ----------------------------------------------------------------

    @app.get("/", include_in_schema=False)
    async def index():
        # on Cloudflare this never runs: the static index.html is served first
        return FileResponse(PUBLIC / "index.html")

    @app.get("/{code}", include_in_schema=False)
    async def follow(code: str, request: Request):
        store = store_for(request)
        link = await store.get(code)
        if link is None:
            return _error_page("This link doesn't exist", "It may have been deleted, or there's a typo.", 404)
        if link.is_expired(utcnow()):
            return _error_page("This link has expired", "The person who made it set it to stop working.", 410)
        await store.record_click(code, request.headers.get("referer"))
        # 302 rather than 301: browsers cache 301s forever, and then repeat visits never
        # reach us, so clicks would stop being counted.
        return RedirectResponse(link.url, status_code=302, headers={"Cache-Control": "no-store"})

    return app
