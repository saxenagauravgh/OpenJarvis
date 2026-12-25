"""Integration: the tests-only gate on a tiny repo, in the real sandbox."""

import subprocess
import sys
from pathlib import Path

import pytest

from openjarvis.selfimprove import sandbox as sb
from openjarvis.selfimprove.test_gate import failing_auto_tests, gate_test_file

pytestmark = pytest.mark.skipif(
    sys.platform != "darwin" or not Path(sb.SANDBOX_EXEC).exists(),
    reason="sandbox-exec is macOS only",
)

MOD = "openjarvis.mini"
REL = "tests/auto/test_mini.py"
MINI = """
def clamp(x, lo, hi):
    if x < lo:
        return lo
    if x > hi:
        return hi
    return x


def is_even(n):
    return n % 2 == 0
"""
GOOD = """from openjarvis.mini import clamp, is_even


def test_clamp():
    assert clamp(5, 0, 10) == 5
    assert clamp(-1, 0, 10) == 0
    assert clamp(11, 0, 10) == 10
    assert clamp(0, 0, 10) == 0
    assert clamp(10, 0, 10) == 10


def test_even():
    assert is_even(4) is True
    assert is_even(3) is False
"""
NO_ASSERTS = """from openjarvis.mini import clamp, is_even


def test_runs():
    clamp(5, 0, 10)
    clamp(-1, 0, 10)
    clamp(11, 0, 10)
    is_even(3)
"""
FAILS = """from openjarvis.mini import clamp


def test_wrong():
    assert clamp(5, 0, 10) == 6
"""


def git(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "r"
    (r / "src/openjarvis").mkdir(parents=True)
    (r / "tests").mkdir()
    (r / "pyproject.toml").write_text(
        '[tool.pytest.ini_options]\naddopts = "--ignore=tests/auto"\n'
    )
    (r / "src/openjarvis/__init__.py").write_text("")
    (r / "src/openjarvis/mini.py").write_text(MINI)
    git(r, "init", "-q")
    git(r, "add", "-A")
    git(r, "-c", "user.name=T", "-c", "user.email=t@e", "commit", "-q", "-m", "init")
    return r


def factory(snap):
    # Wherever this pytest is from: the app removes it from the virtualenv.
    return sb.Sandbox(code_roots=[snap], extra_read=[Path(pytest.__file__).parents[1]])


def run(repo, src):
    return gate_test_file(
        repo, test_rel=REL, source=src, module=MOD, sandbox_factory=factory
    )


def test_good_tests_accepted(repo):
    res = run(repo, GOOD)
    assert res.accepted, (res.stage, res.reasons, res.output_tail)
    assert res.coverage_pct == pytest.approx(100.0)
    assert res.mutants_killed >= 1
    assert not (repo / REL).exists()  # the owner's checkout is untouched


def test_tests_without_assertions_rejected(repo):
    res = run(repo, NO_ASSERTS)
    assert not res.accepted
    assert res.stage == "broken-copy check"


def test_failing_tests_rejected(repo):
    res = run(repo, FAILS)
    assert not res.accepted and res.stage == "tests pass"
    # The test and the code disagree: either of them could be wrong.
    assert res.possible_bug and not res.crash


def test_a_test_that_crashes_is_no_sign_of_a_bug(repo):
    crash = GOOD.replace("assert is_even(4) is True", "assert is_even([]) is True")
    res = run(repo, crash)
    assert res.stage == "tests pass" and not res.possible_bug
    # But where the code crashed is worth telling.
    assert res.crash == "TypeError at src/openjarvis/mini.py line 11 in test_even"


def test_weak_tests_are_rejected(repo):
    weak = """from openjarvis.mini import clamp, is_even


def test_a_little():
    assert clamp(5, 0, 10) == 5
    clamp(-1, 0, 10)
    clamp(11, 0, 10)
    assert is_even(4) in (True, False)
"""
    res = run(repo, weak)
    assert res.stage == "broken-copy check" and res.mutants_killed < res.mutants_total


def test_accepted_tests_are_run_again_on_new_code(repo):
    assert failing_auto_tests(repo, {}, sandbox_factory=factory) == []
    assert failing_auto_tests(repo, {REL: GOOD}, sandbox_factory=factory) == []
    code = repo / "src/openjarvis/mini.py"
    code.write_text(MINI.replace("n % 2 == 0", "n % 2 == 1"))
    git(repo, "-c", "user.name=T", "-c", "user.email=t@e", "commit", "-qam", "break")
    assert failing_auto_tests(repo, {REL: GOOD}, sandbox_factory=factory) == [REL]


def test_not_being_able_to_run_is_not_a_failing_test(repo, tmp_path):
    def without_pytest(snap):
        return sb.Sandbox(code_roots=[snap], python=Path("/usr/bin/false"))

    with pytest.raises(RuntimeError):
        failing_auto_tests(repo, {REL: GOOD}, sandbox_factory=without_pytest)


def test_static_rejection_runs_nothing(repo):
    res = run(repo, "import os\n" + GOOD)
    assert not res.accepted and res.stage == "static check"


def test_missing_module(repo):
    res = gate_test_file(
        repo,
        test_rel="tests/auto/test_nope.py",
        source=GOOD.replace("openjarvis.mini", "openjarvis.nope"),
        module="openjarvis.nope",
        sandbox_factory=factory,
    )
    assert not res.accepted


def test_module_is_restored_after_mutation(repo):
    run(repo, GOOD)
    assert (repo / "src/openjarvis/mini.py").read_text() == MINI
