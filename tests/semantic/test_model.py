"""Loader tests that never load a model (``..._without_a_model``) and real inference tests.

The real ones are marked ``requires_models`` and skipped when the model is not installed.
Leave them out with ``-m "not requires_models"``.
"""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest
from evaluation.semantic.model import EmbeddingModel, cosine, get_model
from scripts.embedding_model import model_names, read_lock

from ats_engine.core.config import PROJECT_ROOT, get_settings
from ats_engine.core.errors import DependencyUnavailableError
from ats_engine.semantic.segments import segment

CACHE = get_settings().model_cache_dir  # read at import: tests clear ATS_* variables
INSTALLED = EmbeddingModel(cache=CACHE).folder.is_dir()
real = [
    pytest.mark.requires_models,
    pytest.mark.skipif(not INSTALLED, reason="all-MiniLM-L6-v2 is not installed"),
]


MPNET = "all-mpnet-base-v2"
real_mpnet = [
    pytest.mark.requires_models,
    pytest.mark.skipif(
        not EmbeddingModel(MPNET, CACHE).folder.is_dir(), reason=f"{MPNET} is not installed"
    ),
]


def run_python(code: str) -> str:
    return run_args("-c", code).strip().splitlines()[-1]


def run_args(*args: str) -> str:
    result = subprocess.run(
        [sys.executable, *args],
        capture_output=True,
        encoding="utf-8",
        check=True,
        cwd=PROJECT_ROOT,
        env={**os.environ, "ATS_MODEL_CACHE_DIR": str(CACHE)},
    )
    return result.stdout


def test_missing_model_is_an_error_and_downloads_nothing_without_a_model(tmp_path: Path) -> None:
    with pytest.raises(DependencyUnavailableError, match="Nothing was downloaded"):
        EmbeddingModel(cache=tmp_path).encode(["text"])
    assert list(tmp_path.iterdir()) == []


def test_damaged_file_is_named_without_a_model(tmp_path: Path) -> None:
    model = EmbeddingModel(cache=tmp_path)
    model.folder.mkdir(parents=True)
    (model.folder / "config.json").write_text("{}")
    with pytest.raises(DependencyUnavailableError, match=r"config\.json"):
        model.verify()


def test_creating_the_wrapper_loads_no_ml_library_without_a_model() -> None:
    code = (
        "import sys; from evaluation.semantic.model import get_model; get_model();"
        "print([m for m in ('torch', 'transformers', 'sentence_transformers') if m in sys.modules])"
    )
    assert run_python(code) == "[]"


def test_the_model_is_chosen_by_name_without_a_model() -> None:
    assert model_names("embedding") == ["all-MiniLM-L6-v2", MPNET]
    assert model_names("cross-encoder") == ["ms-marco-MiniLM-L6-v2"]
    assert model_names("nli") == ["nli-deberta-v3-small"]
    assert len(model_names()) == 4
    assert get_model().lock["model_id"] == "sentence-transformers/all-MiniLM-L6-v2"
    assert get_model(MPNET).lock["model_id"] == f"sentence-transformers/{MPNET}"
    assert get_model(MPNET) is get_model(MPNET)
    for name in ("all-mpnet", "../models/all-mpnet-base-v2"):
        with pytest.raises(ValueError, match="Known models"):
            EmbeddingModel(name)


def test_asking_for_another_model_releases_the_first_without_a_model() -> None:
    get_model()
    get_model(MPNET)
    assert get_model.cache_info().currsize == 1


@pytest.mark.parametrize("name", model_names())
def test_registry_is_pinned_and_lists_only_needed_files_without_a_model(name: str) -> None:
    lock = read_lock(name)
    assert len(lock["revision"]) == 40
    assert lock["license"] == "apache-2.0"
    assert all(len(f["hash"]) in {40, 64} and f["size"] > 0 for f in lock["files"].values())
    tokenizer = ["spm.model"] if lock["type"] == "nli" else []
    other = [f for f in lock["files"] if not f.endswith(".json")]
    assert other == ["model.safetensors", *tokenizer]
    assert "tokenizer.json" in lock["files"]


def test_missing_mpnet_names_its_own_install_command_without_a_model(tmp_path: Path) -> None:
    with pytest.raises(DependencyUnavailableError, match=f"install --model {MPNET}"):
        EmbeddingModel(MPNET, tmp_path).encode(["text"])
    assert list(tmp_path.iterdir()) == []


@pytest.fixture(scope="module")
def model() -> EmbeddingModel:
    return EmbeddingModel(cache=CACHE)


class TestRealInference:
    pytestmark = real

    def test_vectors(self, model: EmbeddingModel) -> None:
        texts = ["Led a team of five developers.", "Baked bread.", ""]
        v = model.encode(texts)
        assert v.shape == (3, model.lock["embedding_dimension"]) == (3, 384)
        assert np.isfinite(v).all()
        np.testing.assert_allclose(np.linalg.norm(v, axis=1), 1.0, atol=1e-5)
        scores = cosine(v, v)
        assert scores.min() >= -1.0
        assert scores.max() <= 1.0
        np.testing.assert_allclose(np.diag(scores), 1.0, atol=1e-5)
        np.testing.assert_allclose(model.encode(texts), v, atol=1e-6)
        np.testing.assert_allclose(model.encode(texts, batch_size=1), v, atol=1e-5)

    def test_long_text_is_refused_not_cut(self, model: EmbeddingModel) -> None:
        assert model.max_tokens == 254
        assert len(model.offsets("stock " * 300)) == 300
        model.encode(["stock " * 254])
        with pytest.raises(ValueError, match="segment them first"):
            model.encode(["stock " * 255])

    def test_denial_near_the_limit_stays_whole(self, model: EmbeddingModel) -> None:
        denial = "I have no hands-on experience with Terraform."
        for before in range(240, 258):
            text = "stock " * before + "ends. " + denial + " Then more work followed."
            parts = segment(text, model.offsets, model.max_tokens)
            assert any(denial in p.text for p in parts)
            assert all(text[p.start : p.end] == p.text for p in parts)
            model.encode([p.text for p in parts])  # raises if any is too long

    def test_inference_works_with_the_network_blocked(self) -> None:
        # The last request proves that the block itself works.
        code = """
import json
from evaluation.semantic import run
run.block_network()
shape = run.get_model().encode(["text"]).shape
during = len(run.network_attempts)
try:
    import urllib.request
    urllib.request.urlopen("https://huggingface.co", timeout=5)
    reached = True
except OSError:
    reached = False
print(json.dumps([list(shape), during, reached, len(run.network_attempts) > during]))
"""
        assert json.loads(run_python(code)) == [[1, 384], 0, False, True]


class TestRealMpnet:
    """In separate processes, so that the two models are never in memory together."""

    pytestmark = real_mpnet

    def test_check_command_passes_offline(self) -> None:
        # Covers the pinned revision, hashes, metadata, vectors and the blocked network.
        out = json.loads(run_args("scripts/embedding_model.py", "check", "--model", MPNET))
        assert out["ok"]
        assert all(out["checks"].values())
        assert out["revision"] == "e8c3b32edf5434bc2275fc9bab85f82640a19130"
        assert out["actual"]["architecture"] == "MPNetModel"
        assert out["actual"]["embedding_dimension"] == 768
        assert out["actual"]["max_sequence_length"] == 384

    def test_own_length_limit_is_enforced(self) -> None:
        code = f"""
import json
from evaluation.semantic.model import get_model
m = get_model({MPNET!r})
shape = m.encode(["stock " * 382]).shape
try:
    m.encode(["stock " * 383])
    refused = False
except ValueError:
    refused = True
print(json.dumps([m.max_tokens, shape, refused]))
"""
        assert json.loads(run_python(code)) == [382, [1, 768], True]
