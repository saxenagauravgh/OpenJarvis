"""The Report Card with the real questions and scorers, against fake tutors."""

import json

import pytest
from fastapi import FastAPI, Request
from fastapi.responses import StreamingResponse
from starlette.testclient import TestClient

from openjarvis.evals import report_card as rc
from openjarvis.evals.backends.tutor_http import TutorHTTPBackend
from openjarvis.evals.datasets.tutor_param import build_items
from openjarvis.selfimprove.ledger import Ledger

SEED, COUNT = 11, 30


def _sse(event, data):
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


def fake_tutor(answer_for):
    """A fake tutor: *answer_for(prompt)* returns its whole reply."""
    app = FastAPI()
    seen = []

    @app.post("/v1/tutor/chat")
    async def chat(request: Request):
        body = await request.json()
        prompt = body["messages"][-1]["content"]
        seen.append(prompt)
        text = answer_for(prompt)

        def stream():
            yield _sse("meta", {"model": "fake-tutor"})
            yield _sse("delta", {"text": text})
            yield _sse(
                "done",
                {
                    "finish_reason": "stop",
                    "usage": {"prompt_tokens": 100, "completion_tokens": 50},
                    "traceId": "t1",
                },
            )

        return StreamingResponse(stream(), media_type="text/event-stream")

    @app.post("/v1/tutor/attachments")
    async def attach():
        return {"id": "att1", "name": "note.txt"}

    app.state.seen = seen
    return app


def run(app, tmp_path, **kwargs):
    client = TestClient(app, base_url="http://127.0.0.1:8100")
    backend = TutorHTTPBackend(
        "http://127.0.0.1:8100", "k", "fake-tutor", client=client
    )
    ledger = Ledger(path=tmp_path / "ledger.json", cap_usd=50)
    return rc.run_report_card(
        backend, seed=SEED, count=COUNT, regression=False, ledger=ledger, **kwargs
    )


def gold_by_prompt():
    return {item.prompt: item for item in build_items(SEED, COUNT)}


def test_a_tutor_that_knows_the_answers_scores_full_marks(tmp_path):
    golds = gold_by_prompt()
    app = fake_tutor(
        lambda p: (
            f"Working shown here.\n\nFinal answer: {golds[p].answer} {golds[p].unit}"
        )
    )
    result = run(app, tmp_path)
    total = sum(v["total"] for v in result["by_subject"].values())
    passed = sum(v["passed"] for v in result["by_subject"].values())
    assert total == COUNT and passed == COUNT
    assert result["format_pct"] == 100 and result["errors"] == 0
    assert result["model_measured"]


def test_a_broken_tutor_scores_low_and_fails_against_the_baseline(tmp_path):
    golds = gold_by_prompt()
    good = run(
        fake_tutor(lambda p: f"Final answer: {golds[p].answer} {golds[p].unit}"),
        tmp_path,
    )
    bad = run(fake_tutor(lambda p: "Final answer: 42424242"), tmp_path)
    assert sum(v["passed"] for v in bad["by_subject"].values()) <= COUNT // 4
    verdict = rc.compare(good, bad, None)
    assert verdict["verdict"] == "FAIL" and verdict["reasons"]


def test_same_seed_asks_the_same_questions(tmp_path):
    app1 = fake_tutor(lambda p: "Final answer: 1")
    app2 = fake_tutor(lambda p: "Final answer: 1")
    run(app1, tmp_path)
    run(app2, tmp_path)
    assert app1.state.seen == app2.state.seen and len(app1.state.seen) == COUNT


def test_the_report_is_plain_language(tmp_path):
    golds = gold_by_prompt()
    app = fake_tutor(lambda p: f"Final answer: {golds[p].answer}")
    text = rc.render_report(run(app, tmp_path))
    assert "Physics" in text and "Mathematics" in text and "Chemistry" in text
    assert "cost" in text.lower() and "$" in text


def test_broken_formats_are_reported(tmp_path):
    golds = gold_by_prompt()
    app = fake_tutor(
        lambda p: f"Here: $x^2\n\nFinal answer: {golds[p].answer} {golds[p].unit}"
    )
    result = run(app, tmp_path)
    assert result["format_pct"] < 100


@pytest.mark.parametrize("count", [7, 90])
def test_every_item_is_unique(count):
    ids = [i.item_id for i in build_items(3, count)]
    assert len(ids) == len(set(ids)) == count


def test_answers_from_another_model_are_flagged_and_invalidate_the_score(tmp_path):
    golds = gold_by_prompt()
    app = fake_tutor(lambda p: f"Final answer: {golds[p].answer} {golds[p].unit}")

    # The fake answers as 'fake-tutor'; ask for a different model, as a tutor
    # that silently fell back to a local model would look.
    client = TestClient(app, base_url="http://127.0.0.1:8100")
    backend = TutorHTTPBackend(
        "http://127.0.0.1:8100", "k", "gemini-3.5-flash-lite", client=client
    )
    ledger = Ledger(path=tmp_path / "ledger.json", cap_usd=50)
    result = rc.run_report_card(
        backend, seed=SEED, count=COUNT, regression=False, ledger=ledger
    )

    assert result["fallback_answers"] == COUNT
    assert result["model_requested"] == "gemini-3.5-flash-lite"
    assert "fake-tutor" in result["models_seen"]
    text = rc.render_report(result)
    assert "WARNING" in text and "does not measure" in text
    verdict = rc.compare(None, result, None)
    assert verdict["verdict"] == "FAIL"
    assert any("different model" in r for r in verdict["reasons"])


def test_no_warning_when_the_asked_model_answers(tmp_path):
    golds = gold_by_prompt()
    app = fake_tutor(lambda p: f"Final answer: {golds[p].answer} {golds[p].unit}")
    result = run(app, tmp_path)
    assert result["fallback_answers"] == 0
    assert "WARNING" not in rc.render_report(result)
