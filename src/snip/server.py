"""Entry point for uvicorn / Docker: ``uvicorn snip.server:app``."""

from .main import create_app

app = create_app()
