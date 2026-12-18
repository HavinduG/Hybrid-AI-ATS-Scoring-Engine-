"""Run the API server: ``python -m ats_engine`` (or the ``ats-engine`` script)."""

from __future__ import annotations

import uvicorn

from ats_engine.core.config import get_settings


def main() -> None:
    settings = get_settings()
    uvicorn.run(
        "ats_engine.main:app",
        host=settings.host,
        port=settings.port,
        log_config=None,  # our own structured logging is configured by create_app
        access_log=False,
    )


if __name__ == "__main__":
    main()
