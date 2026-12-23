"""One tests-only improvement cycle (autonomy level R1).

pick under-tested module -> model writes a test file (text only) -> test gate
(static allowlist, sandbox canaries, passes twice, coverage, broken-copy
check) -> one revision on rejection -> accepted files go to ``jarvis/auto``.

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

from openjarvis.selfimprove.auto_branch import AUTO_BRANCH, add_auto_tests, auto_files
from openjarvis.selfimprove.gate_dir import ensure_gate_dir
from openjarvis.selfimprove.ledger import BudgetExceeded, Ledger
from openjarvis.selfimprove.test_gate import TestGateResult, gate_test_file
from openjarvis.selfimprove.test_writer import (
    DEFAULT_FREE_MODULES,
    Ask,
    ModelReply,
    Target,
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
    stopped_reason: Optional[str] = None
    error: Optional[str] = None

    @property
    def ok(self) -> bool:
        return self.error is None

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


def run_test_cycle(
    repo: Path,
    ask: Ask,
    *,
    ledger: Optional[Ledger] = None,
    modules: Sequence[str] = DEFAULT_FREE_MODULES,
    max_targets: int = DEFAULT_MAX_TARGETS,
    attempts: int = DEFAULT_ATTEMPTS,
    per_cycle_usd: float = DEFAULT_PER_CYCLE_USD,
    base_ref: str = "HEAD",
    gate: GateFn = gate_test_file,
    record_dir: Optional[Path] = None,
    clock: Callable[[], datetime] = _now,
    skip_modules: Sequence[str] = (),
    free_writer: bool = False,
) -> CycleReport:
    repo = Path(repo)
    started = clock()
    cycle_id = started.strftime("%Y%m%dT%H%M%SZ")
    report = CycleReport(cycle_id=cycle_id, started=started.isoformat())
    base = record_dir or (ensure_gate_dir() / "cycles")
    rec = base / cycle_id
    rec.mkdir(parents=True, exist_ok=True, mode=0o700)
    ledger = ledger or Ledger()
    p_in, p_out = _price()
    accepted_files: dict[str, str] = {}

    try:
        done = auto_files(repo)
        targets = pick_targets(repo, modules=modules, done=done, skip=skip_modules)
        if not targets:
            report.stopped_reason = "every listed module already has auto tests"
        for target in targets[: max(0, max_targets)]:
            feedback: Optional[str] = None
            for n in range(1, max(1, attempts) + 1):
                est = 0.0 if free_writer else EST_CALL_USD
                if report.spent_usd + est > per_cycle_usd + 1e-9:
                    report.stopped_reason = (
                        f"per-cycle budget ${per_cycle_usd:.2f} reached"
                    )
                    break
                try:
                    ledger.check(est)
                except BudgetExceeded as exc:
                    report.stopped_reason = str(exc)
                    break
                tag = f"{target.module}.try{n}"
                prompt = build_prompt(target, feedback)
                (rec / f"{tag}.prompt.txt").write_text(prompt, encoding="utf-8")
                reply: ModelReply = ask(prompt)
                usd = (
                    reply.prompt_tokens / 1e6 * p_in
                    + reply.completion_tokens / 1e6 * p_out
                )
                if reply.free:
                    usd = 0.0
                elif usd == 0.0:
                    usd = EST_CALL_USD  # usage missing: count the estimate
                ledger.record(
                    usd,
                    f"auto-tests {target.module}",
                    reply.prompt_tokens + reply.completion_tokens,
                )
                report.spent_usd += usd
                (rec / f"{tag}.reply.txt").write_text(reply.text, encoding="utf-8")
                code = extract_python(reply.text)
                if code is None:
                    att = Attempt(target.module, n, "no single python block", usd=usd)
                    report.attempts.append(att)
                    feedback = "Reply with exactly one ```python fenced block."
                    continue
                result = gate(
                    repo,
                    test_rel=target.test_rel,
                    source=code,
                    module=target.module,
                    ref=base_ref,
                )
                (rec / f"{tag}.verdict.json").write_text(
                    json.dumps(result.to_dict(), indent=2), encoding="utf-8"
                )
                if result.canary_leaks:
                    report.attempts.append(
                        Attempt(target.module, n, "sandbox leak", result.reasons, usd)
                    )
                    report.error = "the sandbox let something through; stopping"
                    return report
                report.attempts.append(
                    Attempt(
                        target.module,
                        n,
                        result.summary()
                        if result.accepted
                        else f"rejected at {result.stage}",
                        [] if result.accepted else result.reasons,
                        usd,
                    )
                )
                if result.accepted:
                    accepted_files[target.test_rel] = code
                    break
                feedback = "\n".join(result.reasons) + (
                    "\nTest output (data):\n" + result.output_tail[-1200:]
                    if result.output_tail
                    else ""
                )
            if report.stopped_reason and "budget" in report.stopped_reason:
                break
        if accepted_files:
            msg = (
                "Jarvis: add auto tests\n\n"
                + "\n".join(f"- {p}" for p in sorted(accepted_files))
                + f"\n\nCycle {cycle_id}. Gated: static allowlist, sandbox, "
                "coverage, broken-copy check."
            )
            report.commit = add_auto_tests(repo, accepted_files, msg, base_ref=base_ref)
            report.accepted = sorted(accepted_files)
    except Exception as exc:  # noqa: BLE001 - reported to the owner, never raised at 3 a.m.
        report.error = f"{type(exc).__name__}: {str(exc)[:300]}"
    finally:
        (rec / "report.json").write_text(
            json.dumps(report.to_dict(), indent=2), encoding="utf-8"
        )
        (rec / "summary.txt").write_text(report.summary() + "\n", encoding="utf-8")
    return report


__all__ = ["CycleReport", "Target", "run_test_cycle"]
