"""Thumbs feedback on tutor traces: POST /v1/feedback and the done traceId."""

from __future__ import annotations

from unittest.mock import MagicMock

import pytest

pytest.importorskip("fastapi", reason="openjarvis[server] not installed")
from fastapi.testclient import TestClient  # noqa: E402

from openjarvis.server.app import create_app  # noqa: E402
from openjarvis.server.tutor_routes import _record  # noqa: E402
from openjarvis.traces.store import TraceStore  # noqa: E402

KEY = "oj_sk_test123"


def _engine():
    engine = MagicMock()
    engine.engine_id = "mock"
    engine.health.return_value = True
    engine.list_models.return_value = ["test-model"]
    return engine


def _config():
    from openjarvis.core.config import JarvisConfig

    cfg = JarvisConfig()
    cfg.analytics.enabled = False
    cfg.traces.enabled = False
    return cfg


def _state(tmp_path):
    store = TraceStore(tmp_path / "traces.db")
    state = MagicMock()
    state.trace_store = store
    state.bus = None
    state.memory_service = None
    return store, state


def _candidate():
    c = MagicMock()
    c.provider = "gemini"
    c.model = "gemini-test"
    return c


def _tutor_trace(state):
    return _record(
        state,
        candidate=_candidate(),
        query="why is the sky blue",
        answer="Rayleigh scattering.",
        usage={"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        started_at=1.0,
        first_token_at=1.5,
        remember=False,
    )


@pytest.fixture
def setup(tmp_path):
    store, state = _state(tmp_path)
    app = create_app(_engine(), "test-model", config=_config(), api_key=KEY)
    app.state.trace_store = store
    client = TestClient(app)
    yield client, store, state
    store.close()


AUTH = {"Authorization": f"Bearer {KEY}"}


def test_record_returns_trace_id_that_exists(setup):
    _, store, state = setup
    trace_id = _tutor_trace(state)
    assert trace_id
    assert store.get(trace_id) is not None


def test_record_returns_none_without_store():
    state = MagicMock()
    state.trace_store = None
    state.bus = None
    assert _tutor_trace(state) is None


@pytest.mark.parametrize("score", [1.0, 0.0])
def test_rating_is_stored(setup, score):
    client, store, state = setup
    trace_id = _tutor_trace(state)
    resp = client.post(
        "/v1/feedback", json={"trace_id": trace_id, "score": score}, headers=AUTH
    )
    assert resp.status_code == 200
    assert store.get(trace_id).feedback == score


def test_changing_rating_overwrites(setup):
    client, store, state = setup
    trace_id = _tutor_trace(state)
    for score in (1.0, 0.0):
        client.post(
            "/v1/feedback", json={"trace_id": trace_id, "score": score}, headers=AUTH
        )
    assert store.get(trace_id).feedback == 0.0


def test_unknown_trace_is_404(setup):
    client, _, _ = setup
    resp = client.post(
        "/v1/feedback", json={"trace_id": "nope", "score": 1.0}, headers=AUTH
    )
    assert resp.status_code == 404


@pytest.mark.parametrize("score", [-0.1, 1.5, 7])
def test_out_of_range_score_rejected(setup, score):
    client, store, state = setup
    trace_id = _tutor_trace(state)
    resp = client.post(
        "/v1/feedback", json={"trace_id": trace_id, "score": score}, headers=AUTH
    )
    assert resp.status_code == 422
    assert store.get(trace_id).feedback is None


def test_requires_api_key(setup):
    client, store, state = setup
    trace_id = _tutor_trace(state)
    resp = client.post("/v1/feedback", json={"trace_id": trace_id, "score": 1.0})
    assert resp.status_code == 401
    assert store.get(trace_id).feedback is None


def test_foreign_origin_rejected(setup):
    client, store, state = setup
    trace_id = _tutor_trace(state)
    resp = client.post(
        "/v1/feedback",
        json={"trace_id": trace_id, "score": 1.0},
        headers={**AUTH, "Origin": "https://evil.example"},
    )
    assert resp.status_code == 403
    assert store.get(trace_id).feedback is None


def test_stats_count_thumbs(setup):
    client, store, state = setup
    assert client.get("/v1/feedback/stats", headers=AUTH).json()["with_feedback"] == 0
    ids = [_tutor_trace(state) for _ in range(3)]
    for trace_id, score in zip(ids, (1.0, 1.0, 0.0)):
        client.post(
            "/v1/feedback", json={"trace_id": trace_id, "score": score}, headers=AUTH
        )
    stats = client.get("/v1/feedback/stats", headers=AUTH).json()
    assert stats["total"] == 3
    assert stats["with_feedback"] == 3
    assert stats["positive"] == 2 and stats["negative"] == 1
    assert stats["mean_score"] == pytest.approx(0.6667, abs=1e-3)


def test_stats_need_the_key(setup):
    client, _, _ = setup
    assert client.get("/v1/feedback/stats").status_code == 401
