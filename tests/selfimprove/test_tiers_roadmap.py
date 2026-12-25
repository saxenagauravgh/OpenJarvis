import json

import pytest

from openjarvis.selfimprove.roadmap import open_tasks, parse_roadmap
from openjarvis.selfimprove.tiers import Tier, highest_tier, tier_of


@pytest.fixture(autouse=True)
def gate(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_GATE_DIR", str(tmp_path / "gate"))
    return tmp_path / "gate"


@pytest.mark.parametrize(
    "path,tier",
    [
        ("src/openjarvis/server/auth_middleware.py", Tier.CORE),
        ("src/openjarvis/selfimprove/gate.py", Tier.CORE),
        ("src/openjarvis/security/audit.py", Tier.CORE),
        ("frontend/src-tauri/src/lib.rs", Tier.CORE),
        ("tests/test_x.py", Tier.CORE),
        ("../etc/passwd", Tier.CORE),
        ("/abs/path.py", Tier.CORE),
        ("README.md", Tier.CORE),
        ("src/openjarvis/agents/hybrid/_prices.py", Tier.FREE),
        ("tests/auto/test_prices.py", Tier.FREE),
        ("src/openjarvis/engine/ollama.py", Tier.MIDDLE),
    ],
)
def test_builtin_tiers(path, tier):
    assert tier_of(path) is tier


def test_policy_can_add_free_and_core_but_not_remove_core(gate):
    gate.mkdir(parents=True)
    pol = {
        "free": ["src/openjarvis/engine/ollama.py", "src/openjarvis/server/origin.py"],
        "core": ["src/openjarvis/engine/cloud.py"],
    }
    (gate / "policy.json").write_text(json.dumps(pol))
    assert tier_of("src/openjarvis/engine/ollama.py") is Tier.FREE
    assert tier_of("src/openjarvis/engine/cloud.py") is Tier.CORE
    assert tier_of("src/openjarvis/server/origin.py") is Tier.CORE  # stays CORE


def test_bad_policy_is_ignored(gate):
    gate.mkdir(parents=True)
    (gate / "policy.json").write_text("not json")
    assert tier_of("src/openjarvis/engine/ollama.py") is Tier.MIDDLE


def test_highest_tier():
    free = "src/openjarvis/workflow/loader.py"
    assert highest_tier([free]) is Tier.FREE
    assert highest_tier([free, "src/openjarvis/engine/ollama.py"]) is Tier.MIDDLE
    assert highest_tier([free, "uv.lock"]) is Tier.CORE
    assert highest_tier([]) is Tier.CORE


ROADMAP = """# Plan
- [ ] Speed up PDF export (files: src/a.py, src/b.py)
- [x] Done thing
* [ ] Add tests for the loader
not a task
- [ ] Speed up PDF export (files: src/a.py)
"""


def test_parse_roadmap():
    tasks = parse_roadmap(ROADMAP)
    assert [t.done for t in tasks] == [False, True, False, False]
    assert tasks[0].files == ["src/a.py", "src/b.py"]
    assert tasks[0].text == "Speed up PDF export"
    assert tasks[0].task_id == tasks[3].task_id  # same text, same id


def test_open_tasks(tmp_path):
    p = tmp_path / "ROADMAP.md"
    p.write_text(ROADMAP)
    assert len(open_tasks(p)) == 3
    assert open_tasks(tmp_path / "missing.md") == []
