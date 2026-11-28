from html import escape
from pathlib import Path
from typing import Optional
from urllib.parse import urlsplit

from fastapi import FastAPI, Header, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from .config import Settings
from .db import connect
from .links import LinkError, LinkStore, utcnow, validate_alias, validate_url
from .qr import make_qr, parse_color
from .ratelimit import RateLimiter

STATIC = Path(__file__).parent / "static"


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


def create_app(settings: Optional[Settings] = None) -> FastAPI:
    settings = settings or Settings.from_env()
    store = LinkStore(connect(settings.database_path))
    limiter = RateLimiter(settings.create_limit_per_minute)

    app = FastAPI(title="Link shortener", version="1.0.0", docs_url="/api/docs", redoc_url=None)
    app.state.store = store
    app.mount("/static", StaticFiles(directory=STATIC), name="static")

    def base_url(request: Request) -> str:
        return (settings.public_base_url or str(request.base_url)).rstrip("/")

    def link_json(request: Request, link, token: Optional[str] = None) -> dict:
        short = f"{base_url(request)}/{link.code}"
        data = {
            "code": link.code,
            "url": link.url,
            "short_url": short,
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
    def create_link(body: CreateLink, request: Request):
        client = request.client.host if request.client else "unknown"
        if not limiter.allow(client):
            return JSONResponse({"detail": "Too many links, slow down a little"}, status_code=429)
        url = validate_url(body.url, own_host=urlsplit(base_url(request)).hostname)
        alias = validate_alias(body.alias.strip()) if body.alias and body.alias.strip() else None
        link, token = store.create(url, alias=alias, expires_in_days=body.expires_in_days)
        return link_json(request, link, token)

    @app.get("/api/links/{code}")
    def get_link(code: str, request: Request, days: int = Query(7, ge=1, le=90)):
        link = store.get(code)
        if link is None:
            raise LinkError("Link not found", status=404)
        return {**link_json(request, link), "expired": link.is_expired(utcnow()), **store.stats(code, days)}

    @app.delete("/api/links/{code}", status_code=204)
    def delete_link(code: str, x_manage_token: str = Header(...)):
        store.delete(code, x_manage_token)
        return Response(status_code=204)

    @app.get("/api/links/{code}/qr")
    def link_qr(
        code: str,
        request: Request,
        format: str = Query("png", pattern="^(png|svg)$"),
        size: int = Query(10, ge=1, le=40),
        fg: str = "2b3e31",
        bg: str = "faf7ef",
    ):
        if store.get(code) is None:
            raise LinkError("Link not found", status=404)
        return qr_response(f"{base_url(request)}/{code}", format, size, fg, bg)

    @app.get("/api/qr")
    def any_qr(
        data: str = Query(..., min_length=1, max_length=2000),
        format: str = Query("png", pattern="^(png|svg)$"),
        size: int = Query(10, ge=1, le=40),
        fg: str = "2b3e31",
        bg: str = "faf7ef",
    ):
        return qr_response(data, format, size, fg, bg)

    @app.get("/healthz")
    def health():
        return {"ok": True}

    # --- pages ----------------------------------------------------------------

    @app.get("/", include_in_schema=False)
    def index():
        return FileResponse(STATIC / "index.html")

    @app.get("/{code}", include_in_schema=False)
    def follow(code: str, request: Request):
        link = store.get(code)
        if link is None:
            return _error_page("This link doesn't exist", "It may have been deleted, or there's a typo.", 404)
        if link.is_expired(utcnow()):
            return _error_page("This link has expired", "The person who made it set it to stop working.", 410)
        store.record_click(code, request.headers.get("referer"))
        # 302 rather than 301: browsers cache 301s forever, and then repeat visits never
        # reach us, so clicks would stop being counted.
        return RedirectResponse(link.url, status_code=302, headers={"Cache-Control": "no-store"})

    return app


app = create_app()
