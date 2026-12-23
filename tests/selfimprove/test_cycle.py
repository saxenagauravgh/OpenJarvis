import json
import subprocess
from datetime import datetime, timezone

import pytest

from openjarvis.selfimprove.auto_branch import auto_files
from openjarvis.selfimprove.cycle import run_test_cycle
from openjarvis.selfimprove.ledger import Ledger
from openjarvis.selfimprove.test_gate import TestGateResult
from openjarvis.selfimprove.test_writer import ModelReply, extract_python, pick_targets

MODS = ("openjarvis.alpha", "openjarvis.beta")
CODE = "from openjarvis.alpha import f\n\n\ndef test_f():\n    assert f() == 1\n"


def git(repo, *args):
    return subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True
    ).stdout.strip()


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "r"
    (r / "src/openjarvis").mkdir(parents=True)
    (r / "src/openjarvis/alpha.py").write_text("def f():\n    return 1\n")
    (r / "src/openjarvis/beta.py").write_text("def g():\n    return 2\n")
    git(r, "init", "-q")
    git(r, "config", "user.name", "T")
    git(r, "config", "user.email", "t@e")
    git(r, "add", "-A")
    git(r, "commit", "-q", "-m", "init")
    return r


@pytest.fixture
def ledger(tmp_path):
    return Ledger(tmp_path / "ledger.json", cap_usd=1.0)


def clock():
    return datetime(2026, 12, 24, 3, 0, tzinfo=timezone.utc)


class FakeAsk:
    def __init__(self, replies):
        self.replies = list(replies)
        self.prompts = []

    def __call__(self, prompt):
        self.prompts.append(prompt)
        return ModelReply(self.replies.pop(0), 1000, 500, "fake")


def gate_accepting(repo, *, test_rel, source, module, ref):
    return TestGateResult(
        True,
        "done",
        tests=["test_f"],
        coverage_pct=90.0,
        mutants_total=3,
        mutants_killed=3,
    )


def gate_rejecting(repo, *, test_rel, source, module, ref):
    return TestGateResult(False, "coverage", ["only 5%"])


def block(code):
    return "Here:\n```python\n" + code + "```\n"


def test_accepted_tests_land_on_auto_branch(repo, ledger, tmp_path):
    ask = FakeAsk([block(CODE), block(CODE.replace("alpha", "beta"))])
    rep = run_test_cycle(
        repo,
        ask,
        ledger=ledger,
        modules=MODS,
        gate=gate_accepting,
        record_dir=tmp_path / "cycles",
        clock=clock,
    )
    assert rep.ok and rep.accepted == [
        "tests/auto/test_alpha.py",
        "tests/auto/test_beta.py",
    ]
    assert auto_files(repo) == rep.accepted
    assert git(repo, "status", "--porcelain") == ""
    rec = tmp_path / "cycles" / rep.cycle_id
    assert (rec / "report.json").exists() and (rec / "summary.txt").exists()
    assert "MODULE_SOURCE" in ask.prompts[0] and "def f()" in ask.prompts[0]
    assert ledger.spent() > 0
    # A second cycle has nothing left to do.
    rep2 = run_test_cycle(
        repo,
        FakeAsk([]),
        ledger=ledger,
        modules=MODS,
        gate=gate_accepting,
        record_dir=tmp_path / "c2",
        clock=clock,
    )
    assert rep2.accepted == [] and "already" in rep2.stopped_reason


def test_rejection_gets_one_revision_with_feedback(repo, ledger, tmp_path):
    ask = FakeAsk([block(CODE), block(CODE)])
    rep = run_test_cycle(
        repo,
        ask,
        ledger=ledger,
        modules=MODS[:1],
        gate=gate_rejecting,
        record_dir=tmp_path / "c",
        clock=clock,
    )
    assert rep.accepted == [] and len(rep.attempts) == 2
    assert "only 5%" in ask.prompts[1]
    assert auto_files(repo) == []


def test_no_code_block(repo, ledger, tmp_path):
    rep = run_test_cycle(
        repo,
        FakeAsk(["no code", "still none"]),
        ledger=ledger,
        modules=MODS[:1],
        gate=gate_accepting,
        record_dir=tmp_path / "c",
        clock=clock,
    )
    assert rep.accepted == [] and rep.attempts[0].verdict == "no single python block"


def test_budget_stops_cycle(repo, tmp_path):
    led = Ledger(tmp_path / "l.json", cap_usd=0.0)
    ask = FakeAsk([block(CODE)])
    rep = run_test_cycle(
        repo,
        ask,
        ledger=led,
        modules=MODS,
        gate=gate_accepting,
        record_dir=tmp_path / "c",
        clock=clock,
    )
    assert ask.prompts == [] and "budget" in rep.stopped_reason


def test_per_cycle_cap(repo, ledger, tmp_path):
    ask = FakeAsk([block(CODE)] * 5)
    rep = run_test_cycle(
        repo,
        ask,
        ledger=ledger,
        modules=MODS,
        gate=gate_rejecting,
        per_cycle_usd=0.031,
        record_dir=tmp_path / "c",
        clock=clock,
    )
    assert len(ask.prompts) == 1 and "per-cycle" in rep.stopped_reason


def test_sandbox_leak_stops_everything(repo, ledger, tmp_path):
    def leaky(repo, **kw):
        r = TestGateResult(False, "sandbox canaries", ["leak"])
        r.canary_leaks = ["read /x"]
        return r

    rep = run_test_cycle(
        repo,
        FakeAsk([block(CODE)] * 4),
        ledger=ledger,
        modules=MODS,
        gate=leaky,
        record_dir=tmp_path / "c",
        clock=clock,
    )
    assert not rep.ok and len(rep.attempts) == 1


def test_errors_are_reported_not_raised(repo, ledger, tmp_path):
    def boom(prompt):
        raise RuntimeError("network down")

    rep = run_test_cycle(
        repo,
        boom,
        ledger=ledger,
        modules=MODS,
        gate=gate_accepting,
        record_dir=tmp_path / "c",
        clock=clock,
    )
    assert not rep.ok and "network down" in rep.error
    data = json.loads((tmp_path / "c" / rep.cycle_id / "report.json").read_text())
    assert data["ok"] is False


def test_extract_python_requires_exactly_one_block():
    assert extract_python(block(CODE)) == CODE
    assert extract_python(block(CODE) + block(CODE)) is None
    assert extract_python("nothing") is None


def test_pick_targets_skips_done_and_missing(repo):
    t = pick_targets(
        repo,
        modules=("openjarvis.alpha", "openjarvis.missing", "openjarvis.beta"),
        done=["tests/auto/test_beta.py"],
    )
    assert [x.module for x in t] == ["openjarvis.alpha"]
