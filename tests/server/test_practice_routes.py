"""The practice API: answers stay on the server until a question is finished."""

from __future__ import annotations

import json
import subprocess
import sys
import tempfile
from datetime import date

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("sympy")

from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

from openjarvis.practice.questions import load  # noqa: E402
from openjarvis.server import practice_routes  # noqa: E402

URL = "/v1/practice"


@pytest.fixture
def today(monkeypatch):
    now = [date(2026, 12, 25)]
    monkeypatch.setattr(practice_routes, "_today", lambda: now[0])
    return now


@pytest.fixture
def client(tmp_path, monkeypatch, today):
    monkeypatch.setattr(practice_routes, "get_config_dir", lambda: tmp_path)
    app = FastAPI()
    app.include_router(practice_routes.router)
    return TestClient(app)


def _post(client, path, **body):
    response = client.post(f"{URL}/{path}", json=body)
    assert response.status_code == 200, response.text
    return response.json()


def test_chapters_are_listed_with_progress(client):
    body = client.get(f"{URL}/chapters").json()
    assert len(body["chapters"]) == 22 and body["due"] == 0
    motion = body["chapters"][0]
    assert motion["name"] == "Motion" and motion["class"] == 11
    assert motion["subject"] == "Physics" and motion["answered"] == 0
    subjects = [chapter["subject"] for chapter in body["chapters"]]
    assert {s: subjects.count(s) for s in subjects} == {
        "Physics": 8,
        "Chemistry": 6,
        "Maths": 8,
    }


def test_nothing_is_due_before_the_first_practice(client, tmp_path):
    assert client.get(f"{URL}/due").json() == {"due": 0}
    assert not list(tmp_path.iterdir())


def test_the_start_screen_does_not_load_the_maths_library():
    code = (
        "import sys; from pathlib import Path; "
        "from openjarvis.server import practice_routes as p; "
        "p.get_config_dir = lambda: Path(sys.argv[1]); p._store(); p.due_today(); "
        "sys.exit('sympy' in sys.modules)"
    )
    with tempfile.TemporaryDirectory() as folder:
        done = subprocess.run([sys.executable, "-c", code, folder], check=False)
    assert done.returncode == 0


def test_a_question_comes_without_its_answer(client):
    for _ in range(30):
        shown = _post(client, "next", level="hard")
        assert set(shown) == {
            "id",
            "type",
            "subject",
            "topic",
            "chapter",
            "level",
            "prompt",
            "asksFor",
            "unit",
            "options",
            "review",
        }
        assert load(shown["id"]).hint not in json.dumps(shown, ensure_ascii=False)


def test_two_wrong_answers_show_the_steps(client):
    shown = _post(client, "next", topic="gaseous_state", like="c_ideal")
    first = _post(client, "answer", question=shown["id"], answer="0.000123")
    assert not first["correct"] and not first["finished"]
    assert "steps" not in first and "answer" not in first
    unread = _post(client, "answer", question=shown["id"], answer="what?")
    assert not unread["readable"] and not unread["finished"]
    second = _post(client, "answer", question=shown["id"], answer="0.000124")
    assert second["finished"] and second["steps"] and second["answer"]
    assert second["due"] == "2026-12-26"


def test_a_right_answer_finishes_at_once(client):
    shown = _post(client, "next", like="m_ap")
    right = load(shown["id"]).answer
    marked = _post(client, "answer", question=shown["id"], answer=right)
    assert marked["correct"] and marked["finished"] and marked["due"] is None
    (chapter,) = [
        c
        for c in client.get(f"{URL}/chapters").json()["chapters"]
        if c["topic"] == "sequences_series"
    ]
    assert (chapter["answered"], chapter["correct"]) == (1, 1)


def test_a_choice_has_one_try(client):
    shown = _post(client, "next", like="p_atwood")
    right = load(shown["id"]).answer
    wrong = next(o["letter"] for o in shown["options"] if o["letter"] != right)
    assert _post(client, "answer", question=shown["id"], answer=wrong)["finished"]


def test_a_mistake_is_reviewed_with_new_numbers(client, today):
    shown = _post(client, "next", like="p_proj")
    assert _post(client, "steps", question=shown["id"])["steps"]
    assert client.post(f"{URL}/next", json={"due": True}).status_code == 404
    (entry,) = client.get(f"{URL}/mistakes").json()["mistakes"]
    assert entry["example"] == shown["prompt"] and not entry["isDue"]
    today[0] = date(2026, 12, 27)
    assert client.get(f"{URL}/chapters").json()["due"] == 1
    assert client.get(f"{URL}/due").json() == {"due": 1}
    again = _post(client, "next", due=True)
    assert again["review"] and again["type"] == "p_proj"
    assert again["id"] != shown["id"]
    right = load(again["id"]).answer
    marked = _post(client, "answer", question=again["id"], answer=right)
    assert marked["due"] == "2026-12-30" and not marked["learned"]
    assert client.delete(f"{URL}/mistakes/p_proj").json() == {"removed": True}
    assert client.get(f"{URL}/mistakes").json() == {"mistakes": []}


def test_a_hint_is_given_on_request(client):
    shown = _post(client, "next", like="p_lens")
    assert _post(client, "hint", question=shown["id"])["hint"] == load(shown["id"]).hint


@pytest.mark.parametrize("path", ["hint", "steps", "answer"])
def test_unknown_questions_are_refused(client, path):
    body = {"question": "nope.1", "answer": "1"}
    assert client.post(f"{URL}/{path}", json=body).status_code == 404


def test_other_websites_are_refused(client):
    for method, path in (("get", "chapters"), ("get", "mistakes"), ("post", "next")):
        response = getattr(client, method)(
            f"{URL}/{path}", headers={"Origin": "https://evil.example"}
        )
        assert response.status_code == 403
