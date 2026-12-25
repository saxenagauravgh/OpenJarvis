import json

from openjarvis.selfimprove.observer import observe, target_for
from openjarvis.selfimprove.roles import build_proposer_task

GOLD = "Final answer: 42.7 m/s"


def _item(i, topic, subject, passed, failed=(), diff="medium"):
    return {
        "item_id": f"x{i}",
        "topic": topic,
        "subject": subject,
        "difficulty": diff,
        "passed": passed,
        "failed_checks": list(failed),
        "answer_excerpt": GOLD,
    }


def _report():
    items = (
        [_item(i, "optics", "physics", i < 2) for i in range(4)]  # 2/4
        + [_item(10 + i, "integrals", "mathematics", i < 3) for i in range(4)]  # 3/4
        + [_item(20, "organic_basics", "chemistry", True)]
    )
    items[0]["failed_checks"] = []
    items[2]["failed_checks"] = ["final_answer"]
    items[3]["failed_checks"] = ["final_answer", "latex_balanced"]
    items[7]["failed_checks"] = ["final_answer"]
    return {
        "items": items,
        "regressions": [{"case_id": "voice_rule", "passed": False, "failed": ["x"]}],
    }


def test_ranking_lowest_pass_rate_first():
    probs = observe(_report())
    topics = [p.topic for p in probs]
    assert topics.index("optics") < topics.index("integrals")
    assert "organic_basics" not in topics
    assert probs[0].topic == "optics" or probs[0].topic == "past_bugs"


def test_format_problem_separate_and_targets():
    probs = {p.topic: p for p in observe(_report())}
    assert probs["formats"].target_path.endswith("presentation.md")
    assert "latex_balanced" in probs["formats"].summary
    assert probs["optics"].target_path.endswith("physics.md")
    assert probs["integrals"].target_path.endswith("mathematics.md")
    assert probs["past_bugs"].target_path.endswith("pedagogy.md")


def test_no_leakage_and_limits():
    for p in observe(_report()):
        blob = json.dumps(p.__dict__)
        assert "42.7" not in blob and "Final answer:" not in blob
        assert len(p.failing_examples) <= 3
        assert all(len(e) <= 200 for e in p.failing_examples)
    # roles' own leak check passes
    p = observe(_report())[0]
    build_proposer_task(p, "t", "r", eval_texts=["some eval prompt"], answers=["42.7"])


def test_feedback_only_thumbs_down_and_trimmed():
    fb = [
        {"trace_id": "a", "query_excerpt": "q" * 500, "score": 0},
        {"trace_id": "b", "query_excerpt": "good one", "score": 1},
    ]
    probs = observe({"items": []}, feedback=fb)
    assert len(probs) == 1 and probs[0].topic == "feedback"
    assert probs[0].failing_examples == ["q" * 200]
    assert probs[0].target_path.endswith("pedagogy.md")


def test_stable_ids_and_determinism():
    a = [p.problem_id for p in observe(_report())]
    b = [p.problem_id for p in observe(json.loads(json.dumps(_report())))]
    assert a == b and len(set(a)) == len(a)


def test_max_problems_and_empty():
    assert len(observe(_report(), max_problems=1)) == 1
    assert observe({"items": [_item(1, "optics", "physics", True)]}) == []


def test_target_for_map():
    assert target_for("chemistry").endswith("chemistry.md")
    assert target_for("format").endswith("presentation.md")
    assert target_for("", "mystery").endswith("pedagogy.md")
