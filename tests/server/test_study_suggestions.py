"""Unhelpful answers and weak chapters become notes, only if the learner agrees."""

from __future__ import annotations

import time
from datetime import date

import pytest

pytest.importorskip("fastapi")

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from openjarvis.practice.questions import kinds, load  # noqa: E402
from openjarvis.server import (  # noqa: E402
    assistant_maker,
    practice_routes,
    study_routes,
    study_suggestions,
    tutor_search,
)
from openjarvis.traces.collector import record_response_trace  # noqa: E402
from openjarvis.traces.store import TraceStore  # noqa: E402
from tests.server.test_study_notes import DRAFT, SOURCES, web  # noqa: E402, F401

URL = "/v1/study/suggestions"
KIND = next(iter(kinds()))
QUESTION = "Rahul asks: why is the zog effect 5 zeb?"


@pytest.fixture
def client(web, tmp_path, monkeypatch):  # noqa: F811
    monkeypatch.setattr(study_suggestions, "DEFAULT_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(practice_routes, "get_config_dir", lambda: tmp_path)
    app = FastAPI()
    app.include_router(study_routes.router)
    app.state.trace_store = TraceStore(tmp_path / "traces.db")
    client = TestClient(app)
    client.traces = app.state.trace_store
    client.web = web
    return client


def answered(client, question=QUESTION, score=0.0, agent="tutor") -> str:
    now = time.time()
    trace = record_response_trace(
        client.traces,
        query=question,
        result="It is 5 zeb.",
        agent=agent,
        started_at=now,
        ended_at=now,
    )
    client.traces.update_feedback(trace.trace_id, score)
    return f"answer-{trace.trace_id}"


def practise(tmp_path, right: int, wrong: int) -> str:
    """Answer questions of one type; returns its topic."""
    with practice_routes._store() as store:
        for seed in range(right + wrong):
            question = load(f"{KIND}.{seed}")
            store.answered(question, seed < right, date(2026, 12, 25))
    return question.kind.topic


def items(client, assistant="") -> list[dict]:
    return client.get(URL, params={"assistant": assistant}).json()["items"]


def propose(client, suggestion, **more):
    body = {"suggestion": suggestion, "adultConfirmed": True, **more}
    return client.post(f"{URL}/draft", json=body)


def script(client, monkeypatch, *replies) -> list[tuple[str, str]]:
    """What Gemini says, one reply for each call; returns what it was asked."""
    asked, left = [], list(replies)

    async def generate(model, system, user, **kwargs):
        asked.append((system, user))
        return left.pop(0)

    monkeypatch.setattr(assistant_maker, "generate", generate)
    return asked


def test_only_unhelpful_answers_of_this_assistant_are_suggested(client):
    first = answered(client)
    answered(client, "a good one", score=1.0)
    answered(client, "about cooking", agent="cook")
    (item,) = items(client)
    assert item == {"id": first, "kind": "answer", "title": QUESTION}


def test_a_note_is_proposed_from_an_unhelpful_answer(client, monkeypatch):
    suggestion = answered(client)
    asked = script(client, monkeypatch, "zog effect", DRAFT)
    found = propose(client, suggestion).json()
    assert found["draft"]["title"] == "The zog effect" and found["earlier"] is None
    assert found["question"] == QUESTION
    # Only the topic is searched for, never what the learner wrote.
    assert client.web["searched"] == ["zog effect"]
    assert "DATA" in asked[0][0] and QUESTION in asked[1][1]
    # Nothing has been saved, so it is still suggested.
    assert items(client)

    draft = found["draft"]
    body = {k: draft[k] for k in ("topic", "title", "text", "sources")}
    saved = client.post("/v1/study/notes", json={**body, "suggestion": suggestion})
    assert saved.status_code == 200 and not items(client)


def test_a_second_one_on_the_topic_updates_the_note(client, monkeypatch):
    body = {"topic": "zog effect", "title": "Zog", "text": "5 zeb [1] [2]"}
    note = client.post("/v1/study/notes", json={**body, "sources": SOURCES}).json()
    asked = script(client, monkeypatch, "Zog Effect.", DRAFT)
    found = propose(client, answered(client)).json()
    assert found["earlier"]["id"] == note["id"]
    assert "5 zeb [1] [2]" in asked[1][1]


def test_a_question_without_a_topic_is_said_so(client, monkeypatch):
    script(client, monkeypatch, "NONE")
    response = propose(client, answered(client, "hello"))
    assert response.status_code == 422 and not client.web["searched"]


def test_one_can_be_turned_down(client):
    suggestion = answered(client)
    client.post(f"{URL}/close", json={"suggestion": suggestion})
    assert not items(client)


def test_a_weak_chapter_gets_a_revision_note(client, tmp_path, monkeypatch):
    topic = practise(tmp_path, right=1, wrong=3)
    assert not items(client)  # four answers say little
    practise(tmp_path, right=1, wrong=4)
    (item,) = items(client)
    assert item["id"] == f"chapter-{topic}" and item["kind"] == "chapter"
    assert (item["answered"], item["correct"]) == (5, 1)

    asked = script(client, monkeypatch, DRAFT)
    assert propose(client, item["id"]).status_code == 200
    assert item["title"] in client.web["searched"][0]
    assert "got wrong" in asked[0][1]

    # Turned down, it comes back only after ten more answers.
    client.post(f"{URL}/close", json={"suggestion": item["id"]})
    assert not items(client)
    practise(tmp_path, right=1, wrong=14)
    assert items(client)


def test_a_chapter_that_goes_well_is_left_alone(client, tmp_path):
    practise(tmp_path, right=6, wrong=2)
    assert not items(client)


def test_age_ownership_and_unknown_ones(client, monkeypatch):
    mine, other = answered(client), answered(client, agent="cook")
    assert propose(client, mine, adultConfirmed="yes").status_code == 403
    for name in (other, "answer-nothing", "chapter-nothing", "x"):
        assert propose(client, name).status_code == 404, name
    client.app.state.trace_store = None
    assert not items(client)


def test_a_failed_search_changes_nothing(client, monkeypatch):
    suggestion = answered(client)
    script(client, monkeypatch, "zog effect")

    async def search(query, limit):
        raise tutor_search.SearchError("busy")

    monkeypatch.setattr(tutor_search, "search", search)
    assert propose(client, suggestion).status_code == 502
    assert items(client)


def test_a_new_assistant_does_not_inherit_old_answers(client):
    answered(client, agent="cook")
    assert study_suggestions.suggestions("upload:cook", client.traces)
    study_suggestions.forget_shelf("upload:cook")
    assert not study_suggestions.suggestions("upload:cook", client.traces)
