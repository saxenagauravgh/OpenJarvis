import json

import pytest
from click.testing import CliRunner

from openjarvis.cli import cli
from openjarvis.selfimprove import workflow
from openjarvis.selfimprove.ledger import BudgetExceeded
from openjarvis.selfimprove.session import SessionStore


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_GATE_DIR", str(tmp_path / "gate"))
    store = SessionStore()
    s = store.new(
        problem={
            "topic": "optics",
            "summary": "weak on lenses",
            "target_path": "x/physics.md",
        },
        target_files=["x/physics.md"],
        diff="@@ -1 +1 @@\n-a\n+b\n",
        status="awaiting_human",
        gate={"baseline_passed": 1, "candidate_passed": 2, "total": 4},
    )
    store.save(s)
    return store, s


def run(*args, **kw):
    return CliRunner().invoke(cli, ["self-improve", *args], **kw)


def test_list_and_empty(env, tmp_path, monkeypatch):
    _, s = env
    r = run("list")
    assert r.exit_code == 0 and s.session_id in r.output
    monkeypatch.setenv("JARVIS_GATE_DIR", str(tmp_path / "other"))
    assert "No sessions yet" in run("list").output


def test_show_hides_diff_by_default(env):
    _, s = env
    r = run("show", s.session_id)
    assert r.exit_code == 0 and "approve" in r.output and "@@" not in r.output
    assert "@@" in run("show", s.session_id, "--show-diff").output
    assert run("show", "20200101-000000-aaaaaa").exit_code != 0


def test_approve_confirm_and_yes(env, monkeypatch):
    store, s = env
    seen = []

    def fake(sid, repo, st):
        seen.append(sid)
        x = st.load(sid)
        x.status, x.rollback = "branch_created", "undo me"
        st.save(x)
        return f"selfimprove/{sid}"

    monkeypatch.setattr(workflow, "approve", fake)
    monkeypatch.setattr("openjarvis.cli.self_improve_cmd._repo_root", lambda: ".")
    r = run("approve", s.session_id, input="n\n")
    assert "Nothing is pushed or merged. [y/N]" in r.output and not seen
    r = run("approve", s.session_id, "--yes")
    assert r.exit_code == 0 and seen == [s.session_id] and "undo me" in r.output


def test_approve_error_message(env, monkeypatch):
    _, s = env

    def boom(*a):
        raise workflow.WorkflowError("code changed")

    monkeypatch.setattr(workflow, "approve", boom)
    monkeypatch.setattr("openjarvis.cli.self_improve_cmd._repo_root", lambda: ".")
    r = run("approve", s.session_id, "--yes")
    assert r.exit_code == 1 and "code changed" in r.output


def test_reject(env):
    store, s = env
    r = run("reject", s.session_id, "--note", "no")
    assert r.exit_code == 0 and store.load(s.session_id).status == "rejected"
    assert run("reject", s.session_id).exit_code != 0


def _report(tmp_path):
    p = tmp_path / "r.json"
    p.write_text(json.dumps({"items": [], "regressions": []}))
    return str(p)


def test_propose_exit_codes(env, tmp_path, monkeypatch):
    monkeypatch.setattr("openjarvis.cli.self_improve_cmd._repo_root", lambda: tmp_path)

    def budget(*a, **k):
        raise BudgetExceeded("over the cap")

    monkeypatch.setattr(workflow, "propose_and_test", budget)
    monkeypatch.setattr(workflow, "gemini_reviewer_ask", lambda: lambda p: "")
    r = run("propose", "--report", _report(tmp_path), "--seed", "1")
    assert r.exit_code == 2 and "over the cap" in r.output

    from openjarvis.selfimprove.gate_dir import GateConfigError

    def cfg(*a, **k):
        raise GateConfigError("missing proposer.env")

    monkeypatch.setattr(workflow, "propose_and_test", cfg)
    r = run("propose", "--report", _report(tmp_path), "--seed", "1")
    assert r.exit_code == 3 and "chmod 600" in r.output


def test_propose_prints_screen(env, tmp_path, monkeypatch):
    store, s = env
    monkeypatch.setattr("openjarvis.cli.self_improve_cmd._repo_root", lambda: tmp_path)
    monkeypatch.setattr(workflow, "propose_and_test", lambda *a, **k: s)
    monkeypatch.setattr(workflow, "gemini_reviewer_ask", lambda: lambda p: "")
    r = run("propose", "--report", _report(tmp_path), "--seed", "1")
    assert r.exit_code == 0 and "What Jarvis wants to change" in r.output
