"""One tests-only improvement cycle (autonomy level R1).

pick under-tested module -> model writes a test file (text only) -> test gate
(static allowlist, sandbox canaries, passes twice, coverage, broken-copy
check) -> one revision on rejection -> accepted files go to ``jarvis/auto``.
Before that, the tests accepted on earlier nights are run again.

Every input and output is recorded under ``<gate>/cycles/<id>/`` so a cycle
can be replayed and audited later.
"""

from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Callable, Optional, Sequence

from openjarvis.selfimprove.auto_branch import (
    AUTO_BRANCH,
    add_auto_tests,
    default_base,
    read_auto_files,
)
from openjarvis.selfimprove.gate_dir import ensure_gate_dir
from openjarvis.selfimprove.ledger import BudgetExceeded, Ledger
from openjarvis.selfimprove.module_memory import ModuleMemory
from openjarvis.selfimprove.snapshot import cleanup_snapshot, export_snapshot
from openjarvis.selfimprove.test_gate import (
    SandboxLeak,
    TestGateResult,
    failing_auto_tests,
    gate_test_file,
)
from openjarvis.selfimprove.test_writer import (
    DEFAULT_FREE_MODULES,
    Ask,
    ModelReply,
    Target,
    WriterUnavailable,
    build_prompt,
    extract_python,
    pick_targets,
)

DEFAULT_PER_CYCLE_USD = 0.25
DEFAULT_MAX_TARGETS = 2
DEFAULT_ATTEMPTS = 2
# Conservative price guess (USD per million tokens) when the owner has not
# set one; the NVIDIA API may well be free, but the ledger must not undercount.
DEFAULT_PRICE_IN = 0.60
DEFAULT_PRICE_OUT = 2.40
EST_CALL_USD = 0.03


def _price() -> tuple[float, float]:
    def f(name: str, default: float) -> float:
        try:
            return float(os.environ.get(name, "").strip() or default)
        except ValueError:
            return default

    return f("JARVIS_WRITER_USD_PER_MTOK_IN", DEFAULT_PRICE_IN), f(
        "JARVIS_WRITER_USD_PER_MTOK_OUT", DEFAULT_PRICE_OUT
    )


@dataclass
class Attempt:
    target: str
    attempt: int
    verdict: str
    reasons: list[str] = field(default_factory=list)
    usd: float = 0.0


@dataclass
class CycleReport:
    cycle_id: str
    started: str
    accepted: list[str] = field(default_factory=list)
    attempts: list[Attempt] = field(default_factory=list)
    spent_usd: float = 0.0
    commit: Optional[str] = None
    #: Accepted on an earlier night, but they fail on today's code.
    now_failing: list[str] = field(default_factory=list)
    #: Tests that disagree with the code even after a second look.
    possible_bugs: list[str] = field(default_factory=list)
    #: Inputs that made the code itself crash, whatever became of the test.
    crashes: list[str] = field(default_factory=list)
    #: Rejected too often; left alone until their code changes.
    resting: list[str] = field(default_factory=list)
    stopped_reason: Optional[str] = None
    error: Optional[str] = None

    @property
    def ok(self) -> bool:
        return self.error is None

    @property
    def empty(self) -> bool:
        """It had something to do, but nothing came of it."""
        return bool(self.attempts) and not self.accepted

    def to_dict(self) -> dict:
        d = asdict(self)
        d["ok"] = self.ok
        return d

    def summary(self) -> str:
        lines = [f"Jarvis self-improvement cycle {self.cycle_id} ({self.started})"]
        if self.accepted:
            lines.append(
                f"Added {len(self.accepted)} new test file(s) to "
                f"the {AUTO_BRANCH} branch:"
            )
            lines += [f"  + {p}" for p in self.accepted]
        else:
            lines.append("No new tests were accepted this time.")
        for a in self.attempts:
            why = f" ({'; '.join(a.reasons[:2])})" if a.reasons else ""
            lines.append(f"  - {a.target} try {a.attempt}: {a.verdict}{why}")
        if self.now_failing:
            lines.append("Earlier tests that fail on today's code (please look):")
            lines += [f"  ! {p}" for p in self.now_failing]
        if self.crashes:
            lines.append("The code crashed on something a test tried (may be fine):")
            lines += [f"  ? {p}" for p in self.crashes]
        if self.possible_bugs:
            lines.append("Perhaps a bug, or a wrong test (please look):")
            lines += [f"  ? {p}" for p in self.possible_bugs]
        if self.resting:
            lines.append(
                f"{len(self.resting)} module(s) rest until their code changes."
            )
        lines.append(f"Cost this cycle: about ${self.spent_usd:.3f}")
        if self.stopped_reason:
            lines.append(f"Stopped early: {self.stopped_reason}")
        if self.error:
            lines.append(f"Error: {self.error}")
        lines.append("Your tutor was not changed. Nothing was pushed or merged.")
        return "\n".join(lines)


def _now() -> datetime:
    return datetime.now(timezone.utc)


GateFn = Callable[..., TestGateResult]


class _BudgetReached(Exception):
    """No more model calls tonight."""


@dataclass
class _Cycle:
    """What the steps of one cycle share."""

    repo: Path
    ask: Ask
    ledger: Ledger
    gate: GateFn
    base_ref: str
    record: Path
    per_cycle_usd: float
    free_writer: bool
    report: CycleReport

    def call_model(
        self, target: Target, tag: str, feedback: Optional[str], previous: str = ""
    ):
        """One paid call, within both budgets: ``(reply, cost)``."""
        est = 0.0 if self.free_writer else EST_CALL_USD
        if self.report.spent_usd + est > self.per_cycle_usd + 1e-9:
            raise _BudgetReached(f"per-cycle budget ${self.per_cycle_usd:.2f} reached")
        try:
            self.ledger.check(est)
        except BudgetExceeded as exc:
            raise _BudgetReached(str(exc)) from None
        prompt = build_prompt(target, feedback, previous)
        self._note(f"{tag}.prompt.txt", prompt)
        reply: ModelReply = self.ask(prompt)
        p_in, p_out = _price()
        usd = reply.prompt_tokens / 1e6 * p_in + reply.completion_tokens / 1e6 * p_out
        if reply.free:
            usd = 0.0
        elif usd == 0.0:
            usd = EST_CALL_USD  # usage missing: count the estimate
        self.ledger.record(
            usd,
            f"auto-tests {target.module}",
            reply.prompt_tokens + reply.completion_tokens,
        )
        self.report.spent_usd += usd
        self._note(f"{tag}.reply.txt", reply.text)
        return reply, usd

    def _note(self, name: str, text: str) -> None:
        (self.record / name).write_text(text, encoding="utf-8")

    def write_tests(self, target: Target, attempts: int) -> bool:
        """Ask for tests of one module until they are accepted, or give up."""
        feedback: Optional[str] = None
        suspect = previous = ""
        for n in range(1, max(1, attempts) + 1):
            tag = f"{target.module}.try{n}"
            reply, usd = self.call_model(target, tag, feedback, previous)
            code = extract_python(reply.text)
            if code is None:
                problem = "the reply was too long and was cut off"
                if not reply.cut_off:
                    problem = "no single python block"
                self.report.attempts.append(Attempt(target.module, n, problem, usd=usd))
                feedback = "Reply with exactly one ```python fenced block."
                if reply.cut_off:
                    feedback += " Be brief: the last reply was too long."
                continue
            previous = code
            result = self.gate(
                self.repo,
                test_rel=target.test_rel,
                source=code,
                module=target.module,
                ref=self.base_ref,
            )
            self._note(f"{tag}.verdict.json", json.dumps(result.to_dict(), indent=2))
            if result.canary_leaks:
                self.report.attempts.append(
                    Attempt(target.module, n, "sandbox leak", result.reasons, usd)
                )
                raise SandboxLeak("the sandbox let something through; stopping")
            verdict = f"rejected at {result.stage}"
            self.report.attempts.append(
                Attempt(
                    target.module,
                    n,
                    result.summary() if result.accepted else verdict,
                    [] if result.accepted else result.reasons,
                    usd,
                )
            )
            if result.accepted:
                self.commit(target, code)
                return True
            suspect = f"{tag}.reply.txt" if result.possible_bug else ""
            if result.crash:
                self.report.crashes.append(result.crash)
            feedback = "\n".join(result.reasons) + (
                "\nTest output (data):\n" + result.output_tail[-1200:]
                if result.output_tail
                else ""
            )
        if suspect:
            # Told of the failure, the writer still expects something else.
            self.report.possible_bugs.append(
                f"{target.module}: see {self.record / suspect}"
            )
        return False

    def commit(self, target: Target, code: str) -> None:
        """At once, so that nothing later in the night can lose it."""
        self.report.commit = add_auto_tests(
            self.repo,
            {target.test_rel: code},
            f"Jarvis: add auto tests for {target.module}\n\n"
            f"Cycle {self.report.cycle_id}. Gated: static allowlist, sandbox, "
            "coverage, broken-copy check.",
            base_ref=self.base_ref,
        )
        self.report.accepted.append(target.test_rel)


def run_test_cycle(
    repo: Path,
    ask: Ask,
    *,
    ledger: Optional[Ledger] = None,
    modules: Sequence[str] = DEFAULT_FREE_MODULES,
    max_targets: int = DEFAULT_MAX_TARGETS,
    attempts: int = DEFAULT_ATTEMPTS,
    per_cycle_usd: float = DEFAULT_PER_CYCLE_USD,
    base_ref: Optional[str] = None,
    gate: GateFn = gate_test_file,
    recheck: Callable[..., list[str]] = failing_auto_tests,
    memory: Optional[ModuleMemory] = None,
    record_dir: Optional[Path] = None,
    clock: Callable[[], datetime] = _now,
    free_writer: bool = False,
) -> CycleReport:
    """*base_ref*: the code to write tests for; the main branch when left out."""
    repo = Path(repo)
    base_ref = base_ref or default_base(repo)
    started = clock()
    cycle_id = started.strftime("%Y%m%dT%H%M%SZ")
    report = CycleReport(cycle_id=cycle_id, started=started.isoformat())
    rec = (record_dir or (ensure_gate_dir() / "cycles")) / cycle_id
    rec.mkdir(parents=True, exist_ok=True, mode=0o700)
    cycle = _Cycle(
        repo=repo,
        ask=ask,
        ledger=ledger or Ledger(),
        gate=gate,
        base_ref=base_ref,
        record=rec,
        per_cycle_usd=per_cycle_usd,
        free_writer=free_writer,
        report=report,
    )
    snap = None
    try:
        memory = memory or ModuleMemory()
        earlier = read_auto_files(repo)
        if earlier:
            report.now_failing = recheck(repo, earlier, ref=base_ref)
        # The code at the base, not what is checked out in the folder just now.
        snap = export_snapshot(repo, ref=base_ref)
        todo = pick_targets(snap, modules=modules, done=earlier)
        targets = [t for t in todo if not memory.resting(t.module, t.source)]
        report.resting = [t.module for t in todo if t not in targets]
        targets.sort(key=lambda t: memory.tried(t.module, t.source))
        if not targets:
            report.stopped_reason = "there is no module left to write tests for"
        errors: list[str] = []
        for target in targets[: max(0, max_targets)]:
            try:
                if cycle.write_tests(target, attempts):
                    memory.accepted(target.module)
                else:
                    memory.rejected(target.module, target.source)
            except (_BudgetReached, SandboxLeak, WriterUnavailable):
                raise
            except Exception as exc:  # noqa: BLE001 - the next module may work
                errors.append(f"{target.module}: {_words(exc)}")
        if errors:
            report.error = "; ".join(errors)
    except _BudgetReached as exc:
        report.stopped_reason = str(exc)
    except (SandboxLeak, WriterUnavailable) as exc:
        report.error = str(exc)
    except Exception as exc:  # noqa: BLE001 - reported to the owner, never raised at 3 a.m.
        report.error = _words(exc)
    finally:
        if snap is not None:
            cleanup_snapshot(snap)
        (rec / "report.json").write_text(
            json.dumps(report.to_dict(), indent=2), encoding="utf-8"
        )
        (rec / "summary.txt").write_text(report.summary() + "\n", encoding="utf-8")
    return report


def _words(exc: Exception) -> str:
    return f"{type(exc).__name__}: {str(exc)[:300]}"


__all__ = ["CycleReport", "Target", "run_test_cycle"]
