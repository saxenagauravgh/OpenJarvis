# ruff: noqa: E501
import os
import subprocess
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

import pytest

from openjarvis.evals import report_card as rc
from openjarvis.evals.backends.tutor_http import TutorReply
from openjarvis.selfimprove import gate as g
from openjarvis.selfimprove import snapshot as sn
from openjarvis.selfimprove.ledger import Ledger

REL = "src/openjarvis/server/knowledge/physics.md"
MARK = "ZETAMARK"
NOTE = "".join(f"note line {i}\n" for i in range(1, 21))


@dataclass
class Item:
    item_id: str
    subject: str
    topic: str
    difficulty: int
    prompt: str
    answer: str


@dataclass
class Check:
    name: str
    passed: bool


def fake_items(seed, count):
    return [
        Item(f"i{k}", ["maths", "physics"][k % 2], ["alg", "kin", "opt"][k % 3], 1,
             f"Question number {k} about widgets", str(100 + k))
        for k in range(count)
    ]  # fmt: skip


def score(item, text):
    return [Check("final_answer", item.answer in text), Check("x", True)]


class Backend:
    model = "gem-x"

    def __init__(self, items, right, model_used="gem-x"):
        self.by = {i.prompt: i for i in items}
        self.right = right
        self.model_used = model_used

    def ask(self, prompt, **kw):
        item = self.by[prompt]
        text = f"Answer {item.answer}." if self.right else "I do not know."
        return TutorReply(
            text=text, usage={"prompt_tokens": 10, "completion_tokens": 10},
            model_used=self.model_used,
        )  # fmt: skip


def git(repo, *a):
    subprocess.run(["git", "-C", str(repo), *a], check=True, capture_output=True)


def make_repo(tmp_path, note=NOTE):
    r = tmp_path / "repo"
    (r / "src/openjarvis/server/knowledge").mkdir(parents=True, exist_ok=True)
    (r / REL).write_text(note)
    git(r, "init", "-q")
    git(r, "config", "user.name", "T")
    git(r, "config", "user.email", "t@e.com")
    git(r, "add", "-A")
    git(r, "commit", "-q", "-m", "i")
    return r


def add_diff(text="add the marker"):
    return (
        f"--- a/{REL}\n+++ b/{REL}\n@@ -9,5 +9,6 @@\n note line 9\n note line 10\n"
        f"+{text}\n note line 11\n note line 12\n note line 13\n"
    )


def rem_diff():
    return (
        f"--- a/{REL}\n+++ b/{REL}\n@@ -9,5 +9,4 @@\n note line 9\n note line 10\n"
        "-note line 11\n note line 12\n note line 13\n"
    )


class Env:
    """Fake factory and runner that never start a real server."""

    def __init__(self, tmp_path, rule, model_used="gem-x"):
        self.rule = rule
        self.model_used = model_used
        self.active = 0
        self.max_active = 0
        self.started = 0
        self.roots = []
        self.ledger = Ledger(path=tmp_path / "ledger.json", cap_usd=50)

    @contextmanager
    def factory(self, root):
        self.active += 1
        self.started += 1
        self.max_active = max(self.max_active, self.active)
        self.roots.append(Path(root))
        try:
            yield SimpleNamespace(base_url="http://x", api_key="k")
        finally:
            self.active -= 1

    def runner(self, info, *, snapshot, seed, count, model, regression, ledger, items):
        note = (Path(snapshot) / REL).read_text()
        return rc.run_report_card(
            Backend(items, self.rule(note), self.model_used), seed=seed, count=count,
            regression=False, ledger=ledger, items=items, score=score, keep_answers=True,
        )  # fmt: skip


@pytest.fixture(autouse=True)
def _patch(monkeypatch, tmp_path):
    monkeypatch.setattr(g, "build_items", fake_items)
    monkeypatch.setenv("JARVIS_GATE_DIR", str(tmp_path / "gate"))


def run(tmp_path, env, diff, repo=None, **kw):
    repo = repo or make_repo(tmp_path)
    return g.evaluate_patch(
        repo, diff, seed=1, count=8, model="gem-x", ledger=env.ledger,
        server_factory=env.factory, report_runner=env.runner, **kw,
    )  # fmt: skip


def test_invalid_patch_starts_nothing(tmp_path):
    env = Env(tmp_path, lambda n: True)
    bad = add_diff().replace(REL, "src/openjarvis/server/auth_middleware.py")
    res = run(tmp_path, env, bad)
    assert not res.accepted_for_review and env.started == 0
    assert res.cost_usd == 0 and env.ledger.spent() == 0
    assert "refused" in res.reasons[0]


def test_contamination_uses_same_items(tmp_path):
    env = Env(tmp_path, lambda n: True)
    leak = "Question number 3 about widgets"
    repo = make_repo(tmp_path)
    res = run(tmp_path, env, add_diff(leak), repo=repo)
    assert not res.accepted_for_review and env.started == 0
    res = run(tmp_path, env, add_diff("the final answer is 103"), repo=repo)
    assert not res.accepted_for_review and env.started == 0


def test_better_note_accepted_with_side_by_side(tmp_path):
    env = Env(tmp_path, lambda note: MARK in note)
    res = run(tmp_path, env, add_diff(MARK + " use the trick"))
    assert res.accepted_for_review, res.reasons
    assert res.verdict["verdict"] == "PASS"
    assert res.candidate["answers"] and res.baseline["answers"]
    assert 1 <= len(res.side_by_side) <= 5
    assert all(e["after_correct"] and not e["before_correct"] for e in res.side_by_side)
    assert res.cost_usd > 0 and res.tree_hash
    assert res.snapshot_hashes["before"] != res.snapshot_hashes["after"]
    data = res.to_json()
    assert data["accepted_for_review"] and data["candidate"]["answers"]
    path = g.save_session(res)
    assert path.exists() and (path.stat().st_mode & 0o777) == 0o600
    assert str(path).startswith(str(tmp_path / "gate" / "sessions"))


def test_worse_note_fails(tmp_path):
    repo = make_repo(tmp_path, NOTE.replace("note line 12", f"{MARK} line 12"))
    env = Env(tmp_path, lambda note: MARK in note)
    diff = (
        f"--- a/{REL}\n+++ b/{REL}\n@@ -10,4 +10,3 @@\n note line 10\n note line 11\n"
        f"-{MARK} line 12\n note line 13\n"
    )
    res = run(tmp_path, env, diff, repo=repo)
    assert res.verdict["verdict"] == "FAIL" and not res.accepted_for_review


def test_neutral_note_inconclusive(tmp_path):
    env = Env(tmp_path, lambda note: False)
    res = run(tmp_path, env, add_diff("some neutral words"))
    assert res.verdict["verdict"] == "INCONCLUSIVE"
    assert not res.accepted_for_review
    assert any("No clear improvement" in r for r in res.reasons)


def test_fallback_model_flagged(tmp_path):
    env = Env(tmp_path, lambda note: MARK in note, model_used="other-model")
    res = run(tmp_path, env, add_diff(MARK))
    assert not res.accepted_for_review
    assert any("different" in r for r in res.verdict["reasons"])


def test_servers_never_overlap_and_snapshots_cleaned(tmp_path):
    env = Env(tmp_path, lambda note: MARK in note)
    res = run(tmp_path, env, add_diff(MARK))
    assert res.accepted_for_review
    assert env.started == 2 and env.max_active == 1
    assert len(set(env.roots)) == 2 and all(not r.exists() for r in env.roots)


def test_cleanup_on_exception(tmp_path):
    env = Env(tmp_path, lambda note: True)
    made = []

    def snaps(r, ref):
        p = sn.export_snapshot(r, None, ref)
        made.append(p)
        return p

    def boom(*a, **k):
        raise RuntimeError("server died")

    with pytest.raises(RuntimeError):
        g.evaluate_patch(
            make_repo(tmp_path), add_diff(), seed=1, count=8, model="gem-x",
            ledger=env.ledger, server_factory=env.factory, report_runner=boom,
            snapshot_factory=snaps,
        )  # fmt: skip
    assert made and all(not p.exists() for p in made) and env.active == 0


def test_repo_untouched(tmp_path):
    repo = make_repo(tmp_path)
    env = Env(tmp_path, lambda note: MARK in note)
    run(tmp_path, env, add_diff(MARK), repo=repo)
    assert (repo / REL).read_text() == NOTE
    out = subprocess.run(["git", "-C", str(repo), "status", "--porcelain"],
                         capture_output=True, text=True).stdout  # fmt: skip
    assert out == ""


def test_budget_refusal_stops_cleanly(tmp_path):
    env = Env(tmp_path, lambda note: True)
    env.ledger = Ledger(path=tmp_path / "tiny.json", cap_usd=0.0)
    res = run(tmp_path, env, add_diff(MARK))
    assert not res.accepted_for_review
    assert "stopped early" in " ".join(res.reasons)
    assert env.started == 1  # the candidate never ran


def test_baseline_reuse_and_mismatch(tmp_path):
    env = Env(tmp_path, lambda note: MARK in note)
    repo = make_repo(tmp_path)
    first = run(tmp_path, env, add_diff(MARK), repo=repo)
    base = first.baseline
    assert base["tree_hash"] == first.tree_hash
    env2 = Env(tmp_path, lambda note: MARK in note)
    res = run(tmp_path, env2, add_diff(MARK), repo=repo, baseline=base)
    assert env2.started == 1 and res.accepted_for_review
    env3 = Env(tmp_path, lambda note: MARK in note)
    run(tmp_path, env3, add_diff(MARK), repo=repo, baseline={**base, "seed": 99})
    assert env3.started == 2


def test_side_by_side_order():
    def rows(passed):
        return [
            {"item_id": f"i{k}", "topic": "t", "passed": p}
            for k, p in enumerate(passed)
        ]

    base = {
        "items": rows([True, False, True, False, True, True, False]),
        "answers": {"i0": "same", "i1": "wrong", "i2": "abc", "i3": "dunno",
                    "i4": "xyz", "i5": "kept", "i6": "never"},
    }  # fmt: skip
    cand = {
        "items": rows([False, True, True, False, True, True, False]),
        "answers": {"i0": "now bad", "i1": "right", "i2": "totally different words",
                    "i3": "dunno", "i4": "xyz!", "i5": "kept", "i6": "never"},
    }  # fmt: skip
    prompts = {f"i{k}": f"q{k}" for k in range(7)}
    out = g.build_side_by_side(base, cand, prompts)
    ids = [e["item_id"] for e in out]
    assert ids[:2] == ["i0", "i1"]  # pass status flipped first
    assert ids[2:4] == ["i2", "i4"]  # then most-changed text first
    assert ids[4] in ("i3", "i6") and len(ids) == 5
    assert (
        out[0]["question"] == "q0" and out[0]["changed"] and not out[0]["after_correct"]
    )


def test_policy_can_only_add_denies(tmp_path):
    gate = tmp_path / "gate"
    gate.mkdir()
    (gate / "policy.json").write_text(
        '{"deny": ["src/openjarvis/server/knowledge/x.md"]}'
    )
    pol = g.load_policy()
    assert "src/openjarvis/selfimprove/**" in pol["deny"]
    assert "src/openjarvis/server/knowledge/x.md" in pol["deny"]


@pytest.mark.slow
@pytest.mark.skipif(os.environ.get("JARVIS_GATE_SMOKE") != "1", reason="smoke only")
def test_smoke_real_server_boot(tmp_path):
    import httpx

    repo = Path(__file__).resolve().parents[2]
    snap = sn.export_snapshot(repo)
    try:
        with rc.managed_server(
            port=8100, gemini_key="fake-not-a-real-key", pythonpath=snap / "src"
        ) as info:
            r = httpx.get(f"{info.base_url}/health",
                          headers={"Authorization": f"Bearer {info.api_key}"}, timeout=5)  # fmt: skip
            assert r.status_code == 200
    finally:
        sn.cleanup_snapshot(snap)
