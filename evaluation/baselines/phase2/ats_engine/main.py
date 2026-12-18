"""ASGI entrypoint: ``uvicorn ats_engine.main:app``."""

from ats_engine.api.app import create_app

app = create_app()
