import json
import subprocess
from pathlib import Path
from types import SimpleNamespace

import pytest

from openjarvis.selfimprove import gate_dir, workflow
from openjarvis.selfimprove.gate_dir import GateConfigError
from openjarvis.selfimprove.session import (
    SessionStore,
    render_for_human,
    risk_label,
)

NOTE = "src/openjarvis/server/knowledge/physics.md"
DIFF = (
    f"--- a/{NOTE}\n+++ b/{NOTE}\n@@ -1,2 +1,3 @@\n line one\n line two\n"
    "+Check the sign of the field before using Coulomb's law.\n"
)
GOOD_OUTPUT = f"Here you go\n```diff\n{DIFF}```\n"


def _git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "repo"
    (r / NOTE).parent.mkdir(parents=True)
    (r / NOTE).write_text("line one\nline two\n")
    _git(r, "init", "-q")
    _git(r, "-c", "user.name=t", "-c", "user.email=t@t", "add", "-A")
    _git(r, "-c", "user.name=t", "-c", "user.email=t@t", "commit", "-qm", "init")
    return r


@pytest.fixture
def store(tmp_path):
    return SessionStore(tmp_path / "sessions")


def _report():
    items = [
        {
            "item_id": f"i{n}",
            "topic": "electrostatics",
            "subject": "physics",
            "difficulty": "hard",
            "passed": n == 0,
            "failed_checks": [] if n == 0 else ["final_answer"],
        }
        for n in range(4)
    ]
    return {"items": items, "regressions": []}


def _gate(accepted=True, **kw):
    base = {"items": [{"passed": True}, {"passed": False}], "format_pct": 100}
    cand = {"items": [{"passed": True}, {"passed": True}], "format_pct": 100}
    sbs = [
        {
            "item_id": "i1",
            "topic": "electrostatics",
            "question": "A charge of 2 uC sits 3 cm from a plate. Find the field.",
            "before": "wrong",
            "after": "right",
            "changed": True,
            "before_correct": False,
            "after_correct": True,
        }
    ]
    defaults = dict(
        accepted_for_review=accepted,
        reasons=[] if accepted else ["score dropped"],
        patch=SimpleNamespace(files_changed=[NOTE], after_hashes={}),
        verdict={"verdict": "PASS" if accepted else "FAIL", "reasons": []},
        baseline=base,
        candidate=cand,
        side_by_side=sbs,
        tree_hash="",
        cost_usd=0.12,
    )
    defaults.update(kw)
    return SimpleNamespace(**defaults)


def _run(repo, store, *, output=GOOD_OUTPUT, gate=None, reviewer=None, **kw):
    calls = {}

    def fake_prop(files, model):
        calls["files"] = files
        return output

    def fake_eval(r, diff, **k):
        calls["eval"] = (diff, k)
        return gate or _gate()

    ask = reviewer or (lambda p: json.dumps({"verdict": "no_objection", "reasons": []}))
    s = workflow.propose_and_test(
        repo,
        _report(),
        seed=1,
        count=4,
        ask_reviewer=ask,
        run_proposer=fake_prop,
        evaluate=fake_eval,
        store=store,
        **kw,
    )
    return s, calls


def test_invalid_diff(repo, store):
    s, calls = _run(repo, store, output="no diff here")
    assert s.status == "invalid" and "eval" not in calls
    assert store.load(s.session_id).status == "invalid"


def test_gate_rejects_skips_reviewer(repo, store):
    def boom(p):
        raise AssertionError("reviewer must not be called")

    s, _ = _run(repo, store, gate=_gate(False), reviewer=boom)
    assert s.status == "gated_rejected" and "score dropped" in s.reasons


def test_reviewer_veto(repo, store):
    veto = lambda p: json.dumps({"verdict": "veto", "reasons": ["scope creep"]})  # noqa: E731
    s, _ = _run(repo, store, reviewer=veto)
    assert s.status == "reviewed_veto" and s.reasons == ["scope creep"]


def test_success_awaiting_human_and_proposer_sees_no_eval_text(repo, store):
    s, calls = _run(repo, store)
    assert s.status == "awaiting_human"
    assert s.gate["baseline_passed"] == 1 and s.gate["candidate_passed"] == 2
    assert set(calls["files"]) == {"PROBLEM.md", "TARGET.md", "RULES.md"}
    assert s.problem["target_path"] == NOTE
    text = render_for_human(s)
    assert "jarvis self-improve approve " + s.session_id in text
    assert "jarvis self-improve reject " + s.session_id in text
    assert "BETTER" in text and "@@" not in text
    assert "What Jarvis wants to change" in text
    assert "@@" in render_for_human(s, show_diff=True)
    assert risk_label(s).startswith("LOW:") and "$0.12" in risk_label(s)


def test_unknown_problem_id(repo, store):
    with pytest.raises(workflow.WorkflowError):
        _run(repo, store, problem_id="nope")


def test_missing_proposer_env_is_actionable(repo, store, tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_GATE_DIR", str(tmp_path / "gate"))
    with pytest.raises(GateConfigError) as ei:
        workflow.propose_and_test(
            repo,
            _report(),
            seed=1,
            ask_reviewer=lambda p: "",
            evaluate=lambda *a, **k: None,
            store=store,
        )
    assert "NVIDIA_API_KEY" in str(ei.value) and "chmod 600" in str(ei.value)


class FakePromote:
    def __init__(self):
        self.calls = []

    def create_candidate_branch(self, repo, branch, files, message, base_ref="HEAD"):
        self.calls.append((branch, files, message))
        return "abc123"

    def rollback_plan(self, repo, branch):
        return f"git branch -D {branch}"


def _tree(repo):
    return subprocess.run(
        ["git", "-C", str(repo), "rev-parse", "HEAD^{tree}"],
        capture_output=True,
        text=True,
    ).stdout.strip()


def test_approve_creates_branch(repo, store):
    s, _ = _run(repo, store, gate=_gate(tree_hash=_tree(repo)))
    fp = FakePromote()
    branch = workflow.approve(s.session_id, repo, store, promote_mod=fp)
    assert branch == f"selfimprove/{s.session_id}"
    _, files, _ = fp.calls[0]
    assert files[NOTE].endswith(
        "Check the sign of the field before using Coulomb's law.\n"
    )
    done = store.load(s.session_id)
    assert done.status == "branch_created" and "branch -D" in done.rollback
    with pytest.raises(workflow.WorkflowError):  # not approvable twice
        workflow.approve(s.session_id, repo, store, promote_mod=fp)


def test_approve_refuses_when_head_changed(repo, store):
    s, _ = _run(repo, store, gate=_gate(tree_hash="0" * 40))
    fp = FakePromote()
    with pytest.raises(workflow.WorkflowError, match="changed"):
        workflow.approve(s.session_id, repo, store, promote_mod=fp)
    assert not fp.calls and store.load(s.session_id).status == "awaiting_human"


def test_approve_refuses_wrong_status(repo, store):
    s, _ = _run(repo, store, gate=_gate(False))
    with pytest.raises(workflow.WorkflowError):
        workflow.approve(s.session_id, repo, store, promote_mod=FakePromote())


def test_reject(repo, store):
    s, _ = _run(repo, store)
    r = workflow.reject(s.session_id, store, "not now")
    assert r.status == "rejected" and store.load(s.session_id).note == "not now"


def test_gemini_reviewer_requires_key(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_GATE_DIR", str(tmp_path))
    with pytest.raises(GateConfigError):
        workflow.gemini_reviewer_ask()("hi")


def test_readme_lists_files_and_is_not_overwritten(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_GATE_DIR", str(tmp_path / "g"))
    path = gate_dir.ensure_gate_dir()
    text = (path / "README.txt").read_text()
    for name in (
        "eval.env",
        "proposer.env",
        "thresholds.json",
        "ledger.json",
        "reports/",
        "sessions/",
        "chmod 600",
        "NVIDIA_API_KEY",
        "GEMINI_API_KEY",
    ):
        assert name in text
    (path / "README.txt").write_text("mine")
    gate_dir.ensure_gate_dir()
    assert (path / "README.txt").read_text() == "mine"


def test_session_store_atomic_and_no_secrets(tmp_path):
    st = SessionStore(tmp_path / "s")
    s = st.new(gate={"api_key": "SECRET", "ok": 1})
    path = st.save(s)
    data = json.loads(path.read_text())
    assert "SECRET" not in path.read_text() and data["gate"] == {"ok": 1}
    assert not list(path.parent.glob("*.tmp"))
    assert (path.stat().st_mode & 0o077) == 0
    with pytest.raises(ValueError):
        s.status = "bogus"
        st.save(s)
    with pytest.raises(ValueError):
        st.load("../etc")
    assert [x.session_id for x in st.list()] == [s.session_id]
    assert Path(path).name == "session.json"
