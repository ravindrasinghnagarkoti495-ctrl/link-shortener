"""Entry point for Cloudflare Python Workers (see wrangler.jsonc)."""

from workers import asgi

from snip.main import create_app

app = create_app(worker=True)

Default = asgi.entrypoint(app)
