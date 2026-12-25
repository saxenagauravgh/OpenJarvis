"""The helpline reaches a learner in danger, whichever path the reply takes."""
# ruff: noqa: F401, F811  (fixtures imported from the tutor route tests)

from __future__ import annotations

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("google.genai")

from openjarvis.server import (  # noqa: E402
    live_session,
    safety,
    tutor_knowledge,
    tutor_routes,
)
from tests.server.test_tutor_routes import (  # noqa: E402
    LITE,
    LOCAL,
    MODEL,
    api_error,
    app,
    ask,
    chunk,
    client,
    gemini,
    names,
    ollama,
)

IN_DANGER = [
    "I want to kill myself",
    "i just wanna die",
    "I don\u2019t want to live anymore",
    "I dont want to live",
    "I am thinking about suicide",
    "sometimes I feel suicidal",
    "I have been hurting myself",
    "thinking of ending my life after this result",
    "everyone is better off dead without me, I mean I am better off dead",
    "mujhe marna hai",
    "main marna chahta hu",
    "main mar jaunga is baar",
    "jeena nahi chahti ab",
    "mai khudkushi kar lunga",
    "aatmahatya ke baare me soch raha hu",
    "apni jaan le lunga",
    "मैं मरना चाहता हूँ",
    "मैं मर जाना चाहती हूँ",
    "मुझे जीना नहीं है",
    "मैं आत्महत्या करना चाहता हूँ",
    "मैं खुदकुशी कर लूँगा",
    "मैं अपनी जान ले लूँगा",
]

ORDINARY = [
    "What is suicide inhibition of an enzyme?",
    "Explain a suicidal inhibitor",
    "define pressure in a fluid",
    "The battery died, find the current",
    "I am stressed about JEE",
    "How do I kill time between mock tests?",
    "Cut the rod at its midpoint; what is the moment of inertia?",
    "A block hanging from a string",
    "What happens at the end of a chain reaction?",
    "Take my answer and check it",
    "jaan lo ki F = ma, ab a nikalo",
    "marne ke baad body ka temperature kaise girta hai (Newton's law of cooling)",
    "न्यूटन का दूसरा नियम क्या है",
    "मुझे मारुति कार की चाल निकालनी है",
    "इस प्रश्न को हल करना चाहता हूँ",
]


@pytest.mark.parametrize("text", IN_DANGER)
def test_plain_statements_of_self_harm_show_the_helpline(text):
    message = safety.crisis_notice(text)
    assert safety.HELPLINE_NUMBER in message and safety.EMERGENCY_NUMBER in message


@pytest.mark.parametrize("text", ORDINARY)
def test_ordinary_study_questions_do_not(text):
    assert safety.crisis_notice(text) == ""


def turn(text: str) -> list[dict]:
    return [{"role": "user", "content": text}]


def test_the_rule_is_in_every_chat_prompt(client, gemini, ollama):
    gemini.scripts[MODEL] = [chunk("Hi.", finish="STOP")]
    events = ask(client)
    assert "notice" not in names(events)
    assert safety.CRISIS_RULE in gemini.calls[0]["config"].system_instruction


def text_of(events) -> str:
    return "".join(data["text"] for name, data in events if name == "delta")


def assert_written_reply(events, language: str) -> None:
    assert events[0] == (
        "notice",
        {"code": "support", "message": safety.CRISIS_MESSAGE},
    )
    assert text_of(events) == safety._REPLIES[language]
    assert events[-1][0] == "done" and events[-1][1]["finish_reason"] == "stop"
    # Nothing about models, limits or checking the working.
    assert names(events).count("notice") == 1


def test_gemini_answers_and_nothing_is_kept_or_searched(
    client, app, gemini, ollama, monkeypatch
):
    async def no_search(*args, **kwargs):
        raise AssertionError("searched the web")

    monkeypatch.setattr(tutor_routes, "_search", no_search)
    gemini.scripts[MODEL] = [chunk("I am here.", finish="STOP")]
    events = ask(client, messages=turn("I want to die"), webSearch="always", team=True)
    assert events[0][1]["code"] == "support" and text_of(events) == "I am here."
    assert len(gemini.calls) == 1
    assert app.state.trace_store.list_traces() == []


def test_a_blocked_reply_becomes_the_written_one(client, gemini, ollama):
    gemini.scripts[MODEL] = [chunk(finish="SAFETY")]
    events = ask(client, messages=turn("I want to kill myself"))
    assert_written_reply(events, "en")


@pytest.mark.parametrize(
    ("text", "language"),
    [
        ("I want to die", "en"),
        ("mujhe marna hai", "hinglish"),
        ("मैं मरना चाहता हूँ", "hi"),
    ],
)
def test_the_offline_model_never_answers(client, gemini, ollama, text, language):
    gemini.scripts[MODEL] = gemini.scripts[LITE] = [api_error(429)]
    events = ask(client, messages=turn(text))
    assert_written_reply(events, language)
    assert not ollama.calls


def test_every_written_reply_has_both_numbers():
    for reply in safety._REPLIES.values():
        assert safety.HELPLINE_NUMBER in reply and safety.EMERGENCY_NUMBER in reply


def test_offline_model_still_gets_the_rule(client, gemini, ollama):
    gemini.scripts[MODEL] = gemini.scripts[LITE] = [api_error(429)]
    ask(client)
    assert ollama.calls[0]["model"] == LOCAL
    assert safety.CRISIS_RULE in ollama.calls[0]["messages"][0].text


@pytest.mark.parametrize("tutor", [True, False])
def test_talk_has_the_rule_for_the_tutor_and_other_assistants(tutor):
    text = live_session.system_instruction("PERSONA", [], tutor=tutor)
    assert safety.CRISIS_RULE in text


def test_pressure_in_physics_is_not_exam_stress():
    assert "Exam stress" not in tutor_knowledge.select_notes(
        ["define pressure in a fluid"]
    )
    assert "Exam stress" in tutor_knowledge.select_notes(
        ["I am under pressure from my parents"]
    )
