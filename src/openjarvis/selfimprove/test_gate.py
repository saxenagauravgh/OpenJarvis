"""Gate for one auto-written test file (autonomy level R1: tests only).

Steps, each of which can reject:

1. static allowlist (:mod:`openjarvis.selfimprove.auto_tests`);
2. a clean snapshot of the repo (no ``.git``) with the new file added;
3. sandbox canaries: the owner's settings, keys, git and network must be
   unreachable, or nothing runs;
4. the new tests pass, twice (flaky tests are refused), inside the sandbox;
5. the new tests cover a useful part of the module under test;
6. broken-copy check: the tests must fail on enough deliberately broken
   versions of the module (:mod:`openjarvis.selfimprove.mutate`).

The verdict is computed here, outside the sandbox, from exit codes and the
coverage file; nothing the test prints can change it.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import sys
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Callable, Optional

from openjarvis.security import safe_xml
from openjarvis.selfimprove.auto_tests import check_test_source
from openjarvis.selfimprove.mutate import make_mutants
from openjarvis.selfimprove.sandbox import Sandbox, SandboxRun, canary_check
from openjarvis.selfimprove.snapshot import cleanup_snapshot, export_snapshot

DEFAULT_LIMITS = {
    "min_coverage_pct": 70.0,
    # Of the deliberate bugs, at least this many (or all, if there are fewer).
    "min_mutants_killed": 3,
    "min_kill_rate": 0.6,
    "max_mutants": 10,
    "run_timeout_s": 180,
}


class SandboxLeak(RuntimeError):
    """Something that must be out of reach was reachable. Nothing may run."""


@dataclass
class TestGateResult:
    accepted: bool
    stage: str
    reasons: list[str] = field(default_factory=list)
    tests: list[str] = field(default_factory=list)
    coverage_pct: Optional[float] = None
    mutants_total: int = 0
    mutants_killed: int = 0
    mutant_notes: list[str] = field(default_factory=list)
    canary_leaks: list[str] = field(default_factory=list)
    #: An assertion fails on the real code: a wrong test, or a real bug.
    possible_bug: bool = False
    #: Where the code itself crashed on an input that a test tried.
    crash: str = ""
    output_tail: str = ""

    def to_dict(self) -> dict:
        return asdict(self)

    def summary(self) -> str:
        if self.accepted:
            return (
                f"accepted: {len(self.tests)} tests, coverage "
                f"{self.coverage_pct:.0f}%, caught {self.mutants_killed}/"
                f"{self.mutants_total} deliberate bugs"
            )
        return f"rejected at {self.stage}: " + "; ".join(self.reasons[:3])


def module_path(root: Path, module: str) -> Path:
    rel = Path("src", *module.split("."))
    pkg = root / rel / "__init__.py"
    return pkg if pkg.exists() else root / rel.with_suffix(".py")


SandboxFactory = Callable[[Path], Sandbox]


def _default_sandbox(snapshot: Path) -> Sandbox:
    from openjarvis.selfimprove.tools_env import ensure_tools

    tools = ensure_tools()
    return Sandbox(
        code_roots=[snapshot], python=Path(sys.executable), extra_read=[tools]
    )


def _pytest(sbx: Sandbox, snap: Path, test_rel: str, module: str, cov: bool, timeout):
    args = [
        str(sbx.python),
        "-m",
        "pytest",
        "-q",
        "-x",
        "-p",
        "no:cacheprovider",
        "-o",
        "addopts=",
        "--rootdir",
        str(snap),
        "-c",
        str(snap / "pyproject.toml"),
        "--no-header",
        "--strict-markers",
        "--junitxml",
        str(_reports(sbx) / "junit.xml"),
    ]
    if cov:
        assert sbx.tmp is not None
        # A directory, not a module name: pytest-cov would import the module
        # early and the plugin registries would then register twice.
        cov_dir = module_path(snap, module).parent
        args += [
            f"--cov={cov_dir}",
            "--cov-report=json:" + str(_reports(sbx) / "cov.json"),
        ]
    args.append(str(snap / test_rel))
    pypath = [str(snap / "src")] + [str(p) for p in sbx.extra_read]
    for name in ("junit.xml",) + (("cov.json", ".coverage") if cov else ()):
        _clear(_reports(sbx) / name)
    env = {
        "PYTHONPATH": os.pathsep.join(pypath),
        "COVERAGE_FILE": str(_reports(sbx) / ".coverage"),
        # tests/conftest.py refuses to collect tests/auto without this.
        "JARVIS_AUTO_TESTS_SANDBOX": "1",
    }
    return sbx.run(args, env=env, timeout=timeout)


def _coverage_pct(sbx: Sandbox, file_path: Path) -> Optional[float]:
    assert sbx.tmp is not None
    try:
        data = json.loads((_reports(sbx) / "cov.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    files = data.get("files") or {}
    want = str(file_path.resolve())
    for name, info in files.items():
        if str(Path(name).resolve()) == want:
            return float((info.get("summary") or {}).get("percent_covered", 0.0))
    if len(files) == 1:
        info = next(iter(files.values()))
        return float((info.get("summary") or {}).get("percent_covered", 0.0))
    return None


def _reports(sbx: Sandbox) -> Path:
    """Reports live beside the work folder, out of reach of tmp_path."""
    assert sbx.tmp is not None
    path = sbx.tmp / "reports"
    path.mkdir(mode=0o700, exist_ok=True)
    return path


def _clear(path: Path) -> None:
    if path.is_dir() and not path.is_symlink():
        shutil.rmtree(path, ignore_errors=True)
    else:
        try:
            path.unlink()
        except FileNotFoundError:
            pass


def _junit_counts(sbx: Sandbox) -> Optional[dict]:
    path = _reports(sbx) / "junit.xml"
    if path.is_symlink() or not path.is_file():
        return None
    try:
        root = safe_xml.fromstring(path.read_text(encoding="utf-8")[:2_000_000])
    except (OSError, safe_xml.ParseError):
        return None
    suite = root if root.tag == "testsuite" else root.find("testsuite")
    if suite is None:
        return None
    try:
        keys = ("tests", "failures", "errors", "skipped")
        return {k: int(suite.get(k, "0")) for k in keys}
    except ValueError:
        return None


def _passed(run: SandboxRun, sbx: Optional[Sandbox] = None, want: int = 0) -> bool:
    """Exit code 0 and, when *sbx* is given, no skipped/xfailed/failed tests."""
    if run.returncode != 0 or run.timed_out:
        return False
    if sbx is None:
        return True
    c = _junit_counts(sbx)
    if not c:
        return False
    bad = c["skipped"] + c["failures"] + c["errors"]
    return bad == 0 and c["tests"] >= want


def _only_assertions_failed(run: SandboxRun, sbx: Sandbox) -> bool:
    """Whether the tests ran and an ``assert`` in one of them was false."""
    counts = _junit_counts(sbx)
    if run.timed_out or run.returncode != 1 or not counts or counts["errors"]:
        return False
    return bool(counts["failures"]) and "AssertionError" in run.output


_CRASH = re.compile(r"\bsrc/(openjarvis/[\w/]+\.py):(\d+): (\w+)$", re.M)
_FAILED = re.compile(r"^FAILED \S+?::(\S+)", re.M)


def _crash_in_code(output: str) -> str:
    """Where a test made OpenJarvis itself crash, in a few words, or nothing."""
    found = _CRASH.search(output)
    if not found:
        return ""
    where = f"{found[3]} at src/{found[1]} line {found[2]}"
    test = _FAILED.search(output)
    return f"{where} in {test[1][:100]}" if test else where


def failing_auto_tests(
    repo: Path,
    files: dict[str, str],
    *,
    ref: str = "HEAD",
    timeout: float = 180,
    sandbox_factory: SandboxFactory = _default_sandbox,
) -> list[str]:
    """Which already accepted test files no longer pass on the code at *ref*.

    They passed once, so a failure means that the code has changed: perhaps on
    purpose, perhaps not. That is for the owner to decide.
    """
    if not files:
        return []
    snap = export_snapshot(Path(repo), ref=ref).resolve()
    sbx = None
    try:
        for rel, source in files.items():
            dest = snap / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(source, encoding="utf-8")
        sbx = sandbox_factory(snap)
        leaks = canary_check(sbx, repo_roots=[Path(repo)])
        if leaks:
            raise SandboxLeak("the sandbox is not sealed: " + ", ".join(leaks[:5]))
        failing = []
        for rel in sorted(files):
            run = _pytest(sbx, snap, rel, "", False, timeout)
            if _junit_counts(sbx) is None and not run.timed_out:
                raise RuntimeError(
                    f"The tests could not be run: {run.output.strip()[-200:]}"
                )
            if not _passed(run, sbx):
                failing.append(rel)
        return failing
    finally:
        if sbx is not None:
            sbx.cleanup()
        cleanup_snapshot(snap)


def gate_test_file(
    repo: Path,
    *,
    test_rel: str,
    source: str,
    module: str,
    ref: str = "HEAD",
    limits: Optional[dict] = None,
    sandbox_factory: SandboxFactory = _default_sandbox,
) -> TestGateResult:
    lim = {**DEFAULT_LIMITS, **(limits or {})}
    first_check = check_test_source(source, module, test_rel)
    if not first_check.ok:
        return TestGateResult(False, "static check", first_check.reasons)
    res = TestGateResult(False, "snapshot", tests=first_check.test_names)
    snap = None
    sbx = None
    try:
        snap = export_snapshot(Path(repo), ref=ref).resolve()
        target = module_path(snap, module)
        if not target.is_file():
            res.reasons.append(f"module {module} does not exist at {ref}")
            return res
        # Second pass with the module's code: refuse re-exported names (os...).
        check = check_test_source(
            source, module, test_rel, target.read_text(encoding="utf-8")
        )
        if not check.ok:
            res.stage = "static check"
            res.reasons = check.reasons
            return res
        dest = snap / test_rel
        if dest.exists():
            res.reasons.append(f"{test_rel} already exists")
            return res
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(source, encoding="utf-8")

        res.stage = "sandbox canaries"
        sbx = sandbox_factory(snap)
        leaks = canary_check(sbx, repo_roots=[Path(repo)])
        if leaks:
            res.canary_leaks = leaks
            res.reasons.append("the sandbox is not sealed: " + ", ".join(leaks[:5]))
            return res

        res.stage = "tests pass"
        timeout = float(lim["run_timeout_s"])
        first = _pytest(sbx, snap, test_rel, module, True, timeout)
        res.output_tail = first.output[-1500:]
        if not _passed(first, sbx, len(check.test_names)):
            why = "timed out" if first.timed_out else f"exit code {first.returncode}"
            res.reasons.append(f"the new tests do not pass on the real code ({why})")
            res.possible_bug = _only_assertions_failed(first, sbx)
            res.crash = _crash_in_code(first.output)
            return res
        second = _pytest(sbx, snap, test_rel, module, False, timeout)
        if not _passed(second, sbx, len(check.test_names)):
            res.reasons.append("the new tests are flaky (passed once, then failed)")
            return res

        res.stage = "coverage"
        res.coverage_pct = _coverage_pct(sbx, target)
        if res.coverage_pct is None:
            res.reasons.append("coverage could not be measured")
            return res
        if res.coverage_pct < float(lim["min_coverage_pct"]):
            res.reasons.append(
                f"the tests cover only {res.coverage_pct:.0f}% of {module} "
                f"(need {lim['min_coverage_pct']:.0f}%)"
            )
            return res

        res.stage = "broken-copy check"
        original = target.read_text(encoding="utf-8")
        mutants = make_mutants(original, limit=int(lim["max_mutants"]))
        res.mutants_total = len(mutants)
        if not mutants:
            res.reasons.append("no deliberate bugs could be made for this module")
            return res
        try:
            for m in mutants:
                target.write_text(m.source, encoding="utf-8")
                run = _pytest(sbx, snap, test_rel, module, False, timeout)
                killed = not _passed(run)
                res.mutants_killed += int(killed)
                res.mutant_notes.append(
                    f"line {m.line} {m.description}: {'caught' if killed else 'missed'}"
                )
        finally:
            target.write_text(original, encoding="utf-8")
        rate = res.mutants_killed / res.mutants_total
        needed = min(int(lim["min_mutants_killed"]), res.mutants_total)
        if res.mutants_killed < needed or rate < float(lim["min_kill_rate"]):
            res.reasons.append(
                f"the tests caught only {res.mutants_killed} of "
                f"{res.mutants_total} deliberate bugs"
            )
            return res

        res.stage = "done"
        res.accepted = True
        return res
    finally:
        if sbx is not None:
            sbx.cleanup()
        if snap is not None:
            cleanup_snapshot(snap)


def copy_for_replay(source: str, dest_dir: Path, name: str) -> None:
    dest_dir.mkdir(parents=True, exist_ok=True)
    (dest_dir / name).write_text(source, encoding="utf-8")
