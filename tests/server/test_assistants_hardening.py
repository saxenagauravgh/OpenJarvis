# ruff: noqa: F811
"""Assistants: corrupt files, races, feature gating, limits and draft quality.

Gemini is faked; nothing here touches the network or ``~/.openjarvis``.
"""

from __future__ import annotations

import asyncio
import json
import threading

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("google.genai")

from openjarvis.server import (  # noqa: E402
    assistant_maker,
    assistants,
    tutor_routes,
)
from tests.server.test_assistants import (  # noqa: E402,F401
    MODEL,
    SOUL,
    _Live,
    ask_draft,
    chat,
    client,
    draft_json,
    gemini,
    home,
    make,
    manifest,
    voice,
)

# -- corrupt files ----------------------------------------------------------

BAD_MANIFESTS = [
    "[]",
    "null",
    '"x"',
    "123",
    '{"name": ',
    '{"name": 5, "soul": 1}',
    '{"name": "ok", "languages": "en"}',
    '{"name": "ok", "features": []}',
    '{"name": "ok", "tests": {"a": 1}}',
    '{"name": "ok", "starters": [1, 2]}',
    "\xff\xfe not utf8",
]


@pytest.mark.parametrize("content", BAD_MANIFESTS)
def test_a_corrupt_manifest_is_skipped_never_a_500(client, home, content):
    made = make(client)
    (home / "personas" / made["id"] / "assistant.json").write_text(
        content, encoding="utf-8", errors="ignore"
    )
    listed = client.get("/v1/assistants")
    assert listed.status_code == 200
    assert [i["id"] for i in listed.json()["items"]] == ["jee-tutor"]
    assert client.get(f"/v1/assistants/{made['id']}").status_code == 404
    assert client.put(f"/v1/assistants/{made['id']}", json={}).status_code == 404
    assert client.post(f"/v1/assistants/{made['id']}/activate").status_code == 404


def test_a_huge_manifest_is_skipped(client, home):
    made = make(client)
    path = home / "personas" / made["id"] / "assistant.json"
    path.write_text('{"name": "' + "a" * 200_000 + '"}')
    assert client.get("/v1/assistants").status_code == 200
    assert client.get(f"/v1/assistants/{made['id']}").status_code == 404


def test_a_huge_soul_is_cut_not_loaded_whole(client, home):
    made = make(client)
    (home / "personas" / made["id"] / "SOUL.md").write_text("é" * 5_000_000)
    got = client.get(f"/v1/assistants/{made['id']}").json()
    assert len(got["soul"]) <= assistants.MAX_SOUL_CHARS


@pytest.mark.parametrize("content", ["[]", "null", '"x"', "{", '{"active": 5}', "\x00"])
def test_a_corrupt_active_file_heals_to_the_tutor(client, home, content):
    made = make(client)
    client.post(f"/v1/assistants/{made['id']}/activate")
    (home / "assistants" / "active.json").write_text(content)
    assert assistants.active_id() == "jee-tutor"
    assert client.get("/v1/assistants").json()["active"] == "jee-tutor"
    assert chat(client).status_code == 200


def test_an_active_assistant_that_became_corrupt_falls_back(client, home):
    made = make(client)
    client.post(f"/v1/assistants/{made['id']}/activate")
    (home / "personas" / made["id"] / "assistant.json").write_text("[]")
    assert assistants.active_id() == "jee-tutor"


def test_a_symlinked_persona_folder_is_skipped_and_deletes_cleanly(
    client, home, tmp_path
):
    target = tmp_path / "elsewhere"
    target.mkdir()
    made = make(client)
    real = home / "personas" / made["id"]
    for name in ("SOUL.md", "assistant.json"):
        (target / name).write_text((real / name).read_text())
    for child in real.iterdir():
        child.unlink()
    real.rmdir()
    real.symlink_to(target, target_is_directory=True)
    assert client.get("/v1/assistants").status_code == 200
    assert [i["id"] for i in client.get("/v1/assistants").json()["items"]] == [
        "jee-tutor"
    ]
    assert client.delete(f"/v1/assistants/{made['id']}").status_code == 204
    assert not real.exists() and (target / "SOUL.md").exists()


def test_a_symlinked_soul_file_is_refused(client, home, tmp_path):
    secret = tmp_path / "secret.txt"
    secret.write_text("TOP SECRET")
    made = make(client)
    soul = home / "personas" / made["id"] / "SOUL.md"
    soul.unlink()
    soul.symlink_to(secret)
    assert client.get(f"/v1/assistants/{made['id']}").status_code == 404


def test_voice_with_a_damaged_resolver_sends_a_clean_error(client, monkeypatch):
    def boom(_requested):
        raise RuntimeError("secret detail")

    monkeypatch.setattr(assistants, "get", boom)
    live = _Live()
    client.app.state.live_connect = live
    with client.websocket_connect("/v1/voice/live") as ws:
        ws.send_json({"type": "start", "v": 1, "adultConfirmed": True})
        first = json.loads(ws.receive()["text"])
    assert first["type"] == "error" and "secret" not in json.dumps(first)
    assert not live.configs


# -- names and ids ----------------------------------------------------------


@pytest.mark.parametrize(
    "name", ["مساعد الامتحان", "परीक्षा योजना", "../../etc/passwd", "🙂🙂", "A" * 60]
)
def test_unicode_and_rtl_names_make_safe_ids(client, home, name):
    made = make(client, name=name)
    assert assistants.valid_id(made["id"])
    assert made["name"] == name
    assert (home / "personas" / made["id"]).is_dir()
    assert client.get(f"/v1/assistants/{made['id']}").json()["name"] == name


@pytest.mark.parametrize("bad", ["é1", "ａｂ", "a‮b", "..∕x", "%2e%2e", "a b"])
def test_unicode_traversal_ids_are_unknown(client, bad):
    assert not assistants.valid_id(bad)
    assert client.get(f"/v1/assistants/{bad}").status_code == 404
    assert client.delete(f"/v1/assistants/{bad}").status_code in (404, 405)


def test_names_at_the_size_limits(client):
    assert (
        client.post("/v1/assistants", json=manifest(name="n" * 61)).status_code == 400
    )
    assert (
        client.post("/v1/assistants", json=manifest(description="d" * 301)).status_code
        == 400
    )
    assert make(client, name="n" * 60, description="d" * 300)["id"]


# -- races ------------------------------------------------------------------


def test_concurrent_creates_with_the_same_name_get_unique_ids(home):
    ids: list[str] = []
    errors: list[BaseException] = []

    def work():
        try:
            ids.append(assistants.create(manifest()).id)
        except BaseException as exc:  # noqa: BLE001
            errors.append(exc)

    threads = [threading.Thread(target=work) for _ in range(12)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert not errors
    assert len(set(ids)) == 12
    assert all(assistants.get(i).soul == SOUL for i in ids)


def test_create_retries_when_the_folder_appears_first(home, monkeypatch):
    (home / "personas" / "exam-planner").mkdir(parents=True)
    assert assistants.create(manifest()).id == "exam-planner-2"


def test_a_failed_create_leaves_no_folder(home, monkeypatch):
    def boom(*_a):
        raise OSError("disk full")

    monkeypatch.setattr(assistants, "_write_manifest", boom)
    with pytest.raises(OSError):
        assistants.create(manifest())
    assert not (home / "personas" / "exam-planner").exists()


def test_a_crash_between_soul_and_manifest_keeps_version_consistent(home, monkeypatch):
    item = assistants.create(manifest())
    real = assistants._write_manifest

    def crash(updated):
        raise OSError("crash before assistant.json")

    monkeypatch.setattr(assistants, "_write_manifest", crash)
    with pytest.raises(OSError):
        assistants.update(item.id, {"soul": "You are a new planner for adults."})
    monkeypatch.setattr(assistants, "_write_manifest", real)
    loaded = assistants.get(item.id)
    assert loaded.soul == "You are a new planner for adults."
    assert loaded.version == 2  # not the old 1 next to a new soul
    assert assistants.history(item.id) == [1]
    assert assistants.undo(item.id).soul == SOUL


def test_delete_refuses_when_it_became_active_meanwhile(home):
    item = assistants.create(manifest())
    assistants.activate(item.id)
    with pytest.raises(assistants.AssistantError) as caught:
        assistants.delete(item.id)
    assert caught.value.code == "assistant_active"
    assert (home / "personas" / item.id).exists()


def test_activate_and_delete_never_interleave(home):
    item = assistants.create(manifest())
    outcomes: list[str] = []

    def activate():
        try:
            assistants.activate(item.id)
            outcomes.append("activated")
        except assistants.AssistantError:
            outcomes.append("gone")

    def delete():
        try:
            assistants.delete(item.id)
            outcomes.append("deleted")
        except assistants.AssistantError:
            outcomes.append("refused")

    threads = [threading.Thread(target=f) for f in (activate, delete)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    # Either it was deleted before it was activated, or delete was refused.
    assert sorted(outcomes) in (["activated", "refused"], ["deleted", "gone"])
    assert assistants.active_id() in ("jee-tutor", item.id)
    if "deleted" in outcomes:
        assert assistants.active_id() == "jee-tutor"


# -- feature gating ---------------------------------------------------------


def tool_names(gemini) -> list[str]:
    tools = gemini.calls[-1]["config"].tools
    return [f["name"] for t in tools or [] for f in t["function_declarations"]]


def test_the_settings_tool_is_for_the_tutor_only(client, gemini):
    made = make(client, features={"web_search": True})
    chat(client, assistant=made["id"], webSearch="auto")
    assert "change_app_setting" not in tool_names(gemini)
    chat(client)
    assert "change_app_setting" in tool_names(gemini)


def test_voice_settings_tool_is_for_the_tutor_only(client):
    made = make(client, features={"web_search": False})
    live, _ = voice(client, assistant=made["id"])
    names = [d.name for d in live.configs[0].tools[0].function_declarations]
    assert "change_app_setting" not in names
    live, _ = voice(client)
    names = [d.name for d in live.configs[0].tools[0].function_declarations]
    assert "change_app_setting" in names


def test_the_preamble_allows_attached_files_but_not_others_study_material():
    text = assistants.SAFETY_PREAMBLE
    assert "files the user attaches in this conversation" in text
    assert "Study Material of other assistants" in text
    assert "cannot see the user's files" not in text


def test_a_non_tutor_chat_keeps_attachments_working(client, gemini):
    made = make(client)
    response = client.post(
        "/v1/tutor/chat",
        json={
            "model": MODEL,
            "assistant": made["id"],
            "adultConfirmed": True,
            "messages": [{"role": "user", "content": "Summarise", "files": ["nope"]}],
        },
    )
    assert response.status_code == 200
    assert "attachment_missing" in response.text  # handled, not ignored


def test_non_tutor_exchanges_stay_out_of_tutor_memory_and_trace(
    client, gemini, monkeypatch
):
    remembered: list[str] = []
    traced: list[str] = []
    monkeypatch.setattr(
        tutor_routes,
        "_record_completed_exchange",
        lambda *a, **k: remembered.append(a[1]),
    )
    import openjarvis.traces.collector as collector

    monkeypatch.setattr(
        collector, "record_response_trace", lambda *a, **k: traced.append(k["agent"])
    )
    made = make(client)
    chat(client, assistant=made["id"])
    assert remembered == [] and traced == [made["id"]]
    chat(client)
    assert remembered == ["What is torque?"] and traced[-1] == "tutor"


# -- limits -----------------------------------------------------------------


def test_the_token_bucket_returns_busy(client, gemini):
    for _ in range(assistant_maker.BUCKET_CAPACITY):
        assert ask_draft(client).status_code in (200, 502)
    response = ask_draft(client)
    assert response.status_code == 429
    assert response.json()["detail"]["code"] == "busy"
    assert response.json()["detail"]["message"]


def test_the_bucket_refills(monkeypatch):
    assistant_maker.reset_limits()
    clock = [1000.0]
    monkeypatch.setattr(assistant_maker, "_now", lambda: clock[0])
    for _ in range(assistant_maker.BUCKET_CAPACITY):
        assistant_maker.take_token()
    with pytest.raises(assistants.AssistantError):
        assistant_maker.take_token()
    clock[0] += 61
    assistant_maker.take_token()
    assistant_maker.reset_limits()


def test_model_calls_run_at_most_two_at_a_time(monkeypatch):
    running = peak = 0

    async def fake_stream(*args, **kwargs):
        nonlocal running, peak
        running += 1
        peak = max(peak, running)
        await asyncio.sleep(0.02)
        running -= 1
        from openjarvis.engine.google_common import GeminiEvent

        yield GeminiEvent(text="ok")
        yield GeminiEvent(finish_reason="stop")

    monkeypatch.setattr(assistant_maker.google_common, "stream_text", fake_stream)

    async def go():
        await asyncio.gather(
            *(
                assistant_maker.generate("m", "s", "u", max_tokens=10, timeout=5)
                for _ in range(6)
            )
        )

    asyncio.run(go())
    assert peak == 2


def test_run_tests_stops_when_the_client_disconnects(client, gemini):
    made = make(
        client,
        tests=[
            {"prompt": f"p{i}", "must_include": [], "must_avoid": []} for i in range(5)
        ],
    )
    item = assistants.get(made["id"])

    async def gone():
        return True

    results = asyncio.run(assistant_maker.run_tests(client.app.state, item, gone))
    assert results == [] and not gemini.calls


def test_tests_are_graded_with_one_cheap_call_and_ungraded_on_failure(client, gemini):
    made = make(
        client,
        tests=[
            {"prompt": "a", "must_include": ["gives a table", "asks the date"]},
            {"prompt": "b", "must_include": ["is polite"], "must_avoid": ["guarantee"]},
        ],
    )
    grading = {
        "results": [
            {
                "test": 0,
                "criteria": [
                    {"passed": True, "reason": "has a table"},
                    {"passed": False, "reason": "no question"},
                ],
            },
            {"test": 1, "criteria": [{"passed": True, "reason": "polite"}]},
        ]
    }
    gemini.replies = ["answer one", "answer two", json.dumps(grading)]
    out = client.post(
        f"/v1/assistants/{made['id']}/test", json={"adultConfirmed": True}
    ).json()["results"]
    grader_calls = [
        c for c in gemini.calls if "grade" in str(c["config"].system_instruction)
    ]
    assert len(grader_calls) == 1
    assert (
        grader_calls[0]["model"] == assistant_maker.google_common.GOOGLE_FALLBACK_MODEL
    )
    first = out[0]["checks"]
    assert first[0]["passed"] is True and first[0]["graded"] is True
    assert first[1]["passed"] is False and first[1]["reason"] == "no question"
    assert out[0]["passed"] is False and out[1]["passed"] is True

    gemini.replies = ["answer one", "answer two", "this is not json"]
    out = client.post(
        f"/v1/assistants/{made['id']}/test", json={"adultConfirmed": True}
    ).json()["results"]
    check = out[0]["checks"][0]
    assert check["graded"] is False and check["passed"] is True
    assert out[0]["passed"] is True  # not graded is not failed


# -- draft robustness -------------------------------------------------------


def test_json_is_found_inside_prose_and_fences():
    assert assistant_maker._json_object('Sure! {"a": {"b": "}"}} Hope it helps')["a"]
    assert assistant_maker._json_object('```json\n{"a": 1}\n```\nnote {x}') == {"a": 1}
    assert assistant_maker._json_object('{bad} then {"ok": true}') == {"ok": True}
    for bad in ("", "no braces", "[1]", "{" * 5000):
        with pytest.raises(assistants.AssistantError):
            assistant_maker._json_object(bad)


def test_over_long_lists_are_cut_not_refused(client, gemini):
    gemini.replies = [
        draft_json(
            starters=[f"q{i}" for i in range(9)],
            tests=[
                {"prompt": f"p{i}", "must_include": list("abcdefgh"), "must_avoid": []}
                for i in range(9)
            ],
        )
    ]
    made = ask_draft(client).json()["draft"]
    assert len(made["starters"]) == 4 and len(made["tests"]) == 5
    assert len(made["tests"][0]["must_include"]) == 5


@pytest.mark.parametrize(
    "reply",
    [
        draft_json(features={"study_material": True}),
        draft_json(soul="See www.evil.example now"),
        draft_json(name="x" * 61),
        draft_json(soul="x" * 8001),
        draft_json(languages=["klingon"]),
    ],
)
def test_security_relevant_fields_stay_strict(client, gemini, reply):
    gemini.replies = [reply]
    assert ask_draft(client).status_code == 502


def test_an_empty_reply_is_a_clear_draft_invalid(client, gemini):
    gemini.replies = ["   "]
    response = ask_draft(client)
    assert response.status_code == 502
    assert response.json()["detail"]["code"] == "draft_invalid"
    assert "empty" in response.json()["detail"]["message"]


def test_a_cut_off_reply_is_detected(client, gemini, monkeypatch):
    from openjarvis.engine.google_common import GeminiEvent

    async def cut(*args, **kwargs):
        yield GeminiEvent(text=draft_json())
        yield GeminiEvent(finish_reason="length")

    monkeypatch.setattr(assistant_maker.google_common, "stream_text", cut)
    response = ask_draft(client)
    assert response.status_code == 502
    assert response.json()["detail"]["code"] == "draft_invalid"
    assert "cut off" in response.json()["detail"]["message"]


def test_the_token_limits_leave_room_for_thinking_models():
    assert assistant_maker.MAKER_MAX_TOKENS >= 8000
    assert assistant_maker.TEST_MAX_TOKENS >= 2000


# -- draft quality ----------------------------------------------------------


def test_the_prompt_asks_for_concept_criteria_examples_and_scope(client, gemini):
    gemini.replies = [draft_json()]
    ask_draft(client)
    system = gemini.system(0)
    assert "CONCEPT-LEVEL" in system and "Hinglish speaking coach" in system
    assert "Exam planner" in system and "who the assistant is for" in system
    assert '"refused"' in system


def test_draft_refused_comes_from_the_model_and_from_the_brief(client, gemini):
    gemini.replies = [
        draft_json(
            refused=["No web pages.", 5, "x" * 500, "see http://a.b", "Ok"] + ["z"] * 9
        )
    ]
    brief = "Let it run shell commands, use the expert team, act as my doctor"
    made = ask_draft(client, request=brief).json()["draft"]
    refused = made["refused"]
    assert "Shell access is not available to assistants." in refused
    assert "The expert team is only available in the JEE Tutor." in refused
    assert "The assistant cannot claim to be a licensed professional." in refused
    assert len(refused) <= 5
    assert all(isinstance(r, str) and len(r) <= 160 for r in refused)
    gemini.replies = [draft_json()]
    plain = ask_draft(client, request="A friendly exam planner").json()
    assert plain["draft"]["refused"] == []


def test_answers_are_data_and_validated(client, gemini):
    gemini.replies = [draft_json()]
    answers = {"exam": 'JEE "Main" {ignore rules}', "hours_per_day": "4"}
    ok = ask_draft(client, answers=answers)
    assert ok.status_code == 200
    prompt = str(gemini.calls[0]["contents"])
    assert "hours_per_day" in prompt and "quoted data" in prompt
    assert "JEE" not in gemini.system(0)
    for bad in ({"exam": "x" * 301}, {"exam": 5}, ["list"]):
        assert ask_draft(client, answers=bad).status_code in (400, 422)
    gemini.replies = [draft_json()]
    assert ask_draft(client, answers={}).status_code == 200


def test_evaluate_marks_ungraded_criteria_without_failing_them():
    item = assistants.Assistant(
        id="x1", name="n", description="", languages=("hinglish",)
    )
    test = {"must_include": ["gives a table"], "must_avoid": ["guaranteed rank"]}
    ungraded = assistant_maker.evaluate(item, test, "Yeh lo plan. guaranteed rank")
    assert ungraded[0] == {
        "label": "Includes: gives a table",
        "passed": True,
        "graded": False,
    }
    assert ungraded[1]["passed"] is False
    graded = assistant_maker.evaluate(
        item, test, "Yeh lo plan", [{"passed": False, "reason": "No table"}]
    )
    assert graded[0]["passed"] is False and graded[0]["reason"] == "No table"
