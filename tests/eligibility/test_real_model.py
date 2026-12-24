"""Real all-MiniLM-L6-v2 on CVs with excluded text: the advisory changes no score and no eligibility.

Skipped when the model is not installed. Nothing is downloaded; the network is blocked.
"""

from __future__ import annotations

import socket
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from ats_engine.api.app import create_app
from ats_engine.semantic.models import EmbeddingModel
from tests.eligibility import documents as d
from tests.eligibility.conftest import NEW, Api, settings_for
from tests.semantic.test_pipeline import CACHE

pytestmark = [
    pytest.mark.requires_models,
    pytest.mark.skipif(
        not EmbeddingModel(cache=CACHE).folder.is_dir(), reason="all-MiniLM-L6-v2 is not installed"
    ),
]
SCORE_PARTS = ("status", "value", "coverage", "bounds", "contributions", "mandatory", "warnings")


def test_real_advisory_is_isolated(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    connect = socket.socket.connect

    def local_only(sock: socket.socket, address: Any) -> None:
        if address[0] not in {"127.0.0.1", "::1"}:
            raise AssertionError("network access")
        connect(sock, address)

    monkeypatch.setattr(socket.socket, "connect", local_only)
    settings = settings_for(tmp_path, model_cache_dir=CACHE, semantic_matching_enabled=True, **NEW)
    cases = {
        "white": d.pdf(d.insert(d.CV, "Engineer who builds", d.styled(d.SKILL, "white"))),
        "vanish": d.docx(d.insert(d.CV, "Engineer who builds", d.styled(d.SKILL, "vanish"))),
        "keywords": d.pdf(
            [
                *d.CV,
                ("Keywords", 13, True, "normal"),
                ("PostgreSQL Kubernetes Terraform AWS Docker", 10, False, "normal"),
            ]
        ),
    }
    with TestClient(create_app(settings)) as client:
        api = Api(client)
        for name, content in cases.items():
            file = "cv.docx" if name == "vanish" else "cv.pdf"
            off = api.post("scoring/analyze", content, d.JOB, file)
            on = api.post("scoring/analyze", content, d.JOB, file, semantic="advisory")
            assert on["semantic"]["status"] in {"completed", "partial"}, on["semantic"]
            assert on["semantic"]["retrieval"]["texts_encoded"] > 0  # real inference ran
            for part in SCORE_PARTS:
                assert on["job_match"][part] == off["job_match"][part], (name, part)
            assert on["evidence_eligibility"] == off["evidence_eligibility"]
            assert off["evidence_eligibility"]["regions"], name
