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
    git(r, "init", "-q", "-b", "main")
    git(r, "config", "user.name", "T")
    git(r, "config", "user.email", "t@e")
    git(r, "add", "-A")
    git(r, "commit", "-q", "-m", "init")
    return r


@pytest.fixture
def ledger(tmp_path):
    return Ledger(tmp_path / "ledger.json", cap_usd=1.0)


@pytest.fixture(autouse=True)
def gate_folder(tmp_path, monkeypatch):
    monkeypatch.setenv("JARVIS_GATE_DIR", str(tmp_path / "gate"))


def all_pass(repo, files, *, ref):
    return []


def cycle(repo, ask, **options):
    """A cycle that does not start a sandbox."""
    options.setdefault("recheck", all_pass)
    options.setdefault("clock", clock)
    return run_test_cycle(repo, ask, **options)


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
    rep = cycle(
        repo,
        ask,
        ledger=ledger,
        modules=MODS,
        gate=gate_accepting,
        record_dir=tmp_path / "cycles",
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
    # One commit for each, so that a later problem loses nothing.
    assert git(repo, "rev-list", "--count", "main..jarvis/auto") == "2"
    # A second cycle has nothing left to do.
    rep2 = cycle(
        repo,
        FakeAsk([]),
        ledger=ledger,
        modules=MODS,
        gate=gate_accepting,
        record_dir=tmp_path / "c2",
    )
    assert rep2.accepted == [] and "no module left" in rep2.stopped_reason


def test_rejection_gets_one_revision_with_feedback(repo, ledger, tmp_path):
    ask = FakeAsk([block(CODE), block(CODE)])
    rep = cycle(
        repo,
        ask,
        ledger=ledger,
        modules=MODS[:1],
        gate=gate_rejecting,
        record_dir=tmp_path / "c",
    )
    assert rep.accepted == [] and len(rep.attempts) == 2
    assert "only 5%" in ask.prompts[1]
    assert auto_files(repo) == []


def test_no_code_block(repo, ledger, tmp_path):
    rep = cycle(
        repo,
        FakeAsk(["no code", "still none"]),
        ledger=ledger,
        modules=MODS[:1],
        gate=gate_accepting,
        record_dir=tmp_path / "c",
    )
    assert rep.accepted == [] and rep.attempts[0].verdict == "no single python block"


def test_budget_stops_cycle(repo, tmp_path):
    led = Ledger(tmp_path / "l.json", cap_usd=0.0)
    ask = FakeAsk([block(CODE)])
    rep = cycle(
        repo,
        ask,
        ledger=led,
        modules=MODS,
        gate=gate_accepting,
        record_dir=tmp_path / "c",
    )
    assert ask.prompts == [] and "budget" in rep.stopped_reason


def test_per_cycle_cap(repo, ledger, tmp_path):
    ask = FakeAsk([block(CODE)] * 5)
    rep = cycle(
        repo,
        ask,
        ledger=ledger,
        modules=MODS,
        gate=gate_rejecting,
        per_cycle_usd=0.031,
        record_dir=tmp_path / "c",
    )
    assert len(ask.prompts) == 1 and "per-cycle" in rep.stopped_reason


def test_sandbox_leak_stops_everything(repo, ledger, tmp_path):
    def leaky(repo, **kw):
        r = TestGateResult(False, "sandbox canaries", ["leak"])
        r.canary_leaks = ["read /x"]
        return r

    rep = cycle(
        repo,
        FakeAsk([block(CODE)] * 4),
        ledger=ledger,
        modules=MODS,
        gate=leaky,
        record_dir=tmp_path / "c",
    )
    assert not rep.ok and len(rep.attempts) == 1


def test_errors_are_reported_not_raised(repo, ledger, tmp_path):
    def boom(prompt):
        raise RuntimeError("network down")

    rep = cycle(
        repo,
        boom,
        ledger=ledger,
        modules=MODS,
        gate=gate_accepting,
        record_dir=tmp_path / "c",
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


def test_an_error_in_one_module_does_not_lose_the_other(repo, ledger):
    asked = []

    def ask(prompt):
        asked.append(prompt)
        if len(asked) == 2:
            raise RuntimeError("network down")
        return ModelReply(block(CODE), 1000, 500, "fake")

    rep = cycle(repo, ask, ledger=ledger, modules=MODS, gate=gate_accepting)
    assert rep.accepted == ["tests/auto/test_alpha.py"] == auto_files(repo)
    assert not rep.ok and "openjarvis.beta: RuntimeError: network down" in rep.error


def test_a_module_that_keeps_failing_rests_until_it_changes(repo, ledger):
    def night(gate=gate_rejecting):
        ask = FakeAsk([block(CODE)] * 2)
        rep = cycle(repo, ask, ledger=ledger, modules=MODS, gate=gate, max_targets=1)
        return rep, [a.target.rsplit(".", 1)[-1] for a in rep.attempts]

    # Not the same module night after night, and never more than twice.
    tried = [night()[1] for _ in range(4)]
    assert tried == [["alpha"] * 2, ["beta"] * 2, ["alpha"] * 2, ["beta"] * 2]
    rep, tried = night()
    assert tried == [] and rep.resting == list(MODS) and rep.spent_usd == 0
    assert not rep.empty  # nothing to do is not a wasted night

    (repo / "src/openjarvis/beta.py").write_text("def g():\n    return 3\n")
    git(repo, "commit", "-qam", "change")
    rep, tried = night(gate_accepting)
    assert tried == ["beta"] and rep.resting == ["openjarvis.alpha"]


def test_tests_are_written_for_main_not_for_what_is_checked_out(repo, ledger):
    git(repo, "checkout", "-qb", "experiment")
    (repo / "src/openjarvis/alpha.py").write_text("def f():\n    return 'draft'\n")
    git(repo, "commit", "-qam", "draft")
    ask, refs = FakeAsk([block(CODE)]), []

    def gate(repo, *, ref, **kwargs):
        refs.append(ref)
        return gate_accepting(repo, ref=ref, **kwargs)

    cycle(repo, ask, ledger=ledger, modules=MODS[:1], gate=gate)
    assert refs == ["refs/heads/main"]
    assert "return 1" in ask.prompts[0] and "draft" not in ask.prompts[0]


def test_earlier_tests_that_now_fail_are_reported(repo, ledger):
    options = {"ledger": ledger, "modules": MODS[:1], "gate": gate_accepting}
    cycle(repo, FakeAsk([block(CODE)]), **options)
    seen = {}

    def recheck(repo, files, *, ref):
        seen.update(files)
        return list(files)

    rep = cycle(repo, FakeAsk([]), recheck=recheck, **options)
    assert seen == {"tests/auto/test_alpha.py": CODE}
    assert "! tests/auto/test_alpha.py" in rep.summary()


def test_a_test_that_disagrees_with_the_code_is_kept_for_the_owner(repo, ledger):
    def gate(repo, **kwargs):
        return TestGateResult(False, "tests pass", ["exit 1"], possible_bug=True)

    options = {"ledger": ledger, "modules": MODS[:1], "gate": gate}
    rep = cycle(repo, FakeAsk([block(CODE)] * 2), **options)
    (note,) = rep.possible_bugs
    kept = note.partition("see ")[2]
    assert CODE in open(kept, encoding="utf-8").read()
    assert rep.empty and "Perhaps a bug" in rep.summary()


def test_the_second_try_shows_the_writer_its_first_answer(repo, ledger):
    ask = FakeAsk([block(CODE)] * 2)
    cycle(repo, ask, ledger=ledger, modules=MODS[:1], gate=gate_rejecting)
    assert "previous attempt" not in ask.prompts[0]
    assert f"<<<PREVIOUS\n{CODE}" in ask.prompts[1]


def test_a_reply_that_was_cut_off_says_so(repo, ledger):
    def ask(prompt):
        return ModelReply("```python\nimport", 10, 10, cut_off=True)

    rep = cycle(repo, ask, ledger=ledger, modules=MODS[:1])
    assert [a.verdict for a in rep.attempts] == [
        "the reply was too long and was cut off"
    ] * 2


@pytest.mark.parametrize("status", [401, 403, 404])
def test_a_key_that_cannot_use_the_model_stops_the_night(
    repo, ledger, monkeypatch, status
):
    import httpx

    from openjarvis.selfimprove.test_writer import nvidia_ask

    calls = []

    def post(url, **kwargs):
        calls.append(url)
        return httpx.Response(status, text="Not found for account 'secret-id'")

    monkeypatch.setattr(httpx, "post", post)
    ask = nvidia_ask("the-key", model="some/model")
    rep = cycle(repo, ask, ledger=ledger, modules=MODS)
    assert len(calls) == 1 and not rep.ok and rep.spent_usd == 0
    assert "cannot use the model some/model" in rep.error
    assert "secret-id" not in rep.error and "the-key" not in rep.error


def test_a_crash_is_reported_even_if_the_next_try_is_accepted(repo, ledger):
    tries = []

    def gate(repo, **kwargs):
        tries.append(1)
        if len(tries) == 2:
            return gate_accepting(repo, **kwargs)
        return TestGateResult(False, "tests pass", ["exit 1"], crash="TypeError at x")

    rep = cycle(
        repo, FakeAsk([block(CODE)] * 2), ledger=ledger, modules=MODS[:1], gate=gate
    )
    assert rep.accepted and rep.crashes == ["TypeError at x"]
    assert "? TypeError at x" in rep.summary()
