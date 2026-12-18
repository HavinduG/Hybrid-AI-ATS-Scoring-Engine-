"""Real inference: the semantic advisory of the scoring API changes no score (Phase 7.4).

Runs the installed all-MiniLM-L6-v2 through the scoring endpoints, with the network blocked.
Skipped when the model is not installed. Nothing is downloaded.
"""

from __future__ import annotations

import socket
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ats_engine.api.app import create_app
from ats_engine.core.config import Environment, ParserIsolation, Settings
from ats_engine.semantic.models import EmbeddingModel
from tests.compatibility.cases import docx, pdf
from tests.semantic.test_pipeline import CACHE

pytestmark = [
    pytest.mark.requires_models,
    pytest.mark.skipif(
        not EmbeddingModel(cache=CACHE).folder.is_dir(), reason="all-MiniLM-L6-v2 is not installed"
    ),
]

JOBS = (
    "Backend Engineer\n\nRequirements\n- 3+ years of experience with Python (required)\n"
    "- Experience with Docker\n- Experience with Kubernetes (preferred)\n"
    "- Bachelor's degree in Computer Science\n",
    "Support Lead\n\nResponsibilities\n- Train new members of staff\n- Answer support "
    "requests\n\nRequirements\n- Experience with SQL\n- Experience with Terraform or Ansible\n",
)
SCORE_PARTS = ("status", "value", "coverage", "bounds", "contributions", "mandatory", "warnings")


def test_advisory_on_and_off_give_identical_scores(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    connect = socket.socket.connect

    def local_only(sock: socket.socket, address: Any) -> None:
        # asyncio on Windows talks to itself through a loopback socket pair.
        if address[0] not in {"127.0.0.1", "::1"}:
            raise AssertionError("network access")
        connect(sock, address)

    monkeypatch.setattr(socket.socket, "connect", local_only)
    settings = Settings(
        _env_file=None,  # type: ignore[call-arg]
        environment=Environment.TEST,
        parser_isolation=ParserIsolation.IN_PROCESS,
        temp_dir=tmp_path,
        model_cache_dir=CACHE,
        semantic_matching_enabled=True,
    )
    compared = 0
    with TestClient(create_app(settings)) as client:
        for name, content in (("cv.pdf", pdf()), ("cv.docx", docx())):
            for job in JOBS:
                answers: dict[str, Any] = {}
                for semantic in ("off", "advisory"):
                    r = client.post(
                        "/api/v1/scoring/analyze",
                        files={"file": (name, content, "application/octet-stream")},
                        data={"job_description": job, "reference_date": "2026-06-30",
                              "semantic": semantic},
                    )  # fmt: skip
                    assert r.status_code == 200, r.text
                    answers[semantic] = r.json()
                on, off = answers["advisory"], answers["off"]
                assert on["semantic"]["status"] in {"completed", "partial"}, on["semantic"]
                assert on["semantic"]["retrieval"]["texts_encoded"] > 0  # real inference ran
                assert off["semantic"] is None
                for score in ("compatibility", "job_match"):
                    assert on[score] == off[score]
                    for part in SCORE_PARTS:
                        assert on[score][part] == off[score][part]
                assert on["compatibility_issues"] == off["compatibility_issues"]
                assert on["document"] == off["document"]
                compared += 1
    assert compared == 4
