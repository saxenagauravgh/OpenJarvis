"""Key check, the "Fix key" notice and the daily limit, in words a student gets."""
# ruff: noqa: F401, F811  (fixtures imported from the tutor route tests)

from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("google.genai")

from openjarvis.engine import google_common  # noqa: E402
from tests.server.test_tutor_routes import (  # noqa: E402
    FAKE_KEY,
    LITE,
    MODEL,
    SECRET_DETAIL,
    api_error,
    app,
    ask,
    client,
    gemini,
    names,
    ollama,
)

PER_DAY = "GenerateRequestsPerDayPerProjectPerModel-FreeTier"
PER_MINUTE = "GenerateRequestsPerMinutePerProjectPerModel-FreeTier"


@pytest.fixture
def model_info(monkeypatch):
    """Answers ``models.get``; set ``.error`` to make Google refuse."""
    state = SimpleNamespace(error=None, asked=[], closed=0)

    class Models:
        async def get(self, *, model):
            state.asked.append(model)
            if state.error:
                raise state.error
            return object()

    async def close(_client):
        state.closed += 1

    monkeypatch.setenv("GEMINI_API_KEY", FAKE_KEY)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    fake = SimpleNamespace(aio=SimpleNamespace(models=Models()))
    monkeypatch.setattr(google_common, "create_client", lambda key: fake)
    monkeypatch.setattr(google_common, "close_client", close)
    return state


def test_a_good_key_passes_without_generating_anything(client, model_info):
    reply = client.post("/v1/tutor/key-check").json()
    assert reply == {"ok": True, "code": "", "message": ""}
    assert model_info.asked == [LITE] and model_info.closed == 1


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (api_error(400, "API key not valid. API_KEY_INVALID"), "bad_key"),
        (api_error(403), "bad_key"),
        (TimeoutError(), "network"),
    ],
)
def test_a_refused_key_is_explained_without_secrets(client, model_info, error, code):
    model_info.error = error
    response = client.post("/v1/tutor/key-check")
    reply = response.json()
    assert (reply["ok"], reply["code"]) == (False, code) and reply["message"]
    assert FAKE_KEY not in response.text and SECRET_DETAIL not in response.text


def test_no_key_is_reported(client, model_info, monkeypatch):
    monkeypatch.setattr(google_common, "load_api_key", lambda: "")
    assert client.post("/v1/tutor/key-check").json()["code"] == "no_key"
    assert not model_info.asked


def test_other_websites_cannot_ask(client, model_info):
    reply = client.post(
        "/v1/tutor/key-check", headers={"Origin": "https://evil.example"}
    )
    assert reply.status_code == 403 and not model_info.asked


@pytest.mark.parametrize(
    ("error", "code"),
    [
        (api_error(400, "API key not valid"), "fallback_key"),
        (ConnectionError(), "fallback_local"),
    ],
)
def test_only_key_problems_ask_for_the_key(client, gemini, ollama, error, code):
    gemini.scripts[MODEL] = [error]
    events = ask(client)
    assert events[1][0] == "notice" and events[1][1]["code"] == code


def test_daily_limit_says_when_it_resets(client, gemini, ollama):
    gemini.scripts[MODEL] = gemini.scripts[LITE] = [api_error(429, PER_DAY)]
    first = next(data["message"] for name, data in ask(client) if name == "notice")
    assert "today's Gemini limit is used up (it resets at about" in first


def test_a_busy_minute_is_not_called_a_daily_limit():
    minute = google_common.classify_error(api_error(429, PER_MINUTE))
    assert minute.retryable and "Today" not in minute.message
    day = google_common.classify_error(api_error(429, PER_DAY))
    assert not day.retryable and day.message.startswith("Today's Gemini limit")


@pytest.mark.parametrize(
    ("now", "expected"),
    [
        (datetime(2026, 12, 25, 13, 0, tzinfo=timezone.utc), "1:30 PM"),
        (datetime(2026, 6, 25, 13, 0, tzinfo=timezone.utc), "12:30 PM"),
    ],
)
def test_reset_time_in_india(now, expected):
    local = now.astimezone(ZoneInfo("Asia/Kolkata"))
    assert google_common._daily_reset(local) == expected
