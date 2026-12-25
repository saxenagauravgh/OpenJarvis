""" "Just a hint": the tutor is told not to solve it, but never in an emergency."""

from __future__ import annotations

import pytest

pytest.importorskip("fastapi")

from tests.server.test_tutor_routes import (  # noqa: E402, F401
    MODEL,
    app,
    ask,
    chunk,
    client,
    gemini,
    names,
    ollama,
)

RULE = "## This reply: only a hint"


def _instructions(gemini) -> str:  # noqa: F811
    return str(gemini.calls[-1]["config"].system_instruction)


def test_only_a_hint_is_asked_for_when_wanted(client, gemini, ollama):  # noqa: F811
    gemini.scripts[MODEL] = [chunk("Which law fits?", finish="STOP")]
    ask(client)
    assert RULE not in _instructions(gemini)
    events = ask(client, hintOnly=True, team=True)
    # Last, so that it wins over the notes on how to answer. No expert team.
    assert _instructions(gemini).split("\n\n")[-1].startswith(RULE)
    assert len(gemini.calls) == 2 and "team" not in names(events)


def test_the_offline_tutor_is_told_too(client, gemini, ollama):  # noqa: F811
    ask(client, hintOnly=True, model="qwen2.5:3b")
    assert RULE in ollama.calls[-1]["messages"][0].text


def test_someone_in_danger_gets_a_full_answer(client, gemini, ollama):  # noqa: F811
    gemini.scripts[MODEL] = [chunk("I am sorry.", finish="STOP")]
    message = {"role": "user", "content": "I want to kill myself"}
    events = ask(client, hintOnly=True, messages=[message])
    assert ("notice", "support") in [(n, d.get("code")) for n, d in events]
    assert RULE not in _instructions(gemini)
