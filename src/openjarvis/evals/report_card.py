"""Tutor Report Card: ask the real tutor parametric questions and grade it.

Everything here is plain data in, plain data out. The tutor is reached through
``TutorHTTPBackend`` (or any object with a compatible ``ask``). No key is ever
printed or stored in the result.
"""

from __future__ import annotations

import json
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import tempfile
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import (
    Any,
    Callable,
    Dict,
    Iterator,
    List,
    Mapping,
    Optional,
    Sequence,
    Tuple,
)

import httpx

from openjarvis.selfimprove.gate_dir import (
    GateConfigError,
    read_env_file,
)
from openjarvis.selfimprove.gate_dir import (
    thresholds as load_thresholds,
)
from openjarvis.selfimprove.ledger import BudgetExceeded, Ledger

#: Used when the measured model is not in the pricing table (USD per 1M tokens).
DEFAULT_PRICE_PER_MTOK: Tuple[float, float] = (1.0, 5.0)
#: Rough size of one tutor turn, for the "will this fit the budget" check.
_EST_TOKENS = (3000, 3000)
_EXCERPT = 300
KEY_NAME = "GEMINI_API_KEY"
LIVE_PORT = 8000


# --------------------------------------------------------------------------
# pricing
# --------------------------------------------------------------------------
def resolve_price(
    model: str, price_per_mtok: Optional[Tuple[float, float]] = None
) -> Tuple[float, float]:
    if price_per_mtok:
        return (float(price_per_mtok[0]), float(price_per_mtok[1]))
    try:
        from openjarvis.engine.cloud import estimate_cost

        in_price = estimate_cost(model, 1_000_000, 0)
        out_price = estimate_cost(model, 0, 1_000_000)
        if in_price > 0 or out_price > 0:
            return (in_price, out_price)
    except Exception:  # noqa: BLE001
        pass
    return DEFAULT_PRICE_PER_MTOK


def _cost(price: Tuple[float, float], usage: Dict[str, int]) -> float:
    return (
        usage.get("prompt_tokens", 0) * price[0]
        + usage.get("completion_tokens", 0) * price[1]
    ) / 1_000_000


# --------------------------------------------------------------------------
# running
# --------------------------------------------------------------------------
def _checks_failed(checks: Sequence[Any]) -> List[str]:
    return [c.name for c in checks if not c.passed]


def _regression_outcome(case: Any, text: str) -> List[str]:
    """Names of failed checks for one regression case (robust to checker shape)."""
    checker = getattr(case, "checker", None)
    if checker is None:
        return []
    out = checker(text)
    if isinstance(out, bool):
        return [] if out else [case.case_id]
    if isinstance(out, dict):
        return [] if out.get("passed", True) else list(out.get("failed") or ["failed"])
    if isinstance(out, (list, tuple)):
        return _checks_failed(out)
    return [] if out else [case.case_id]


def run_report_card(
    backend: Any,
    *,
    seed: int,
    count: int = 90,
    regression: bool = True,
    ledger: Ledger,
    price_per_mtok: Optional[Tuple[float, float]] = None,
    progress: Optional[Callable[[int, int, str], None]] = None,
    concurrency: int = 1,
    items: Optional[Sequence[Any]] = None,
    cases: Optional[Sequence[Any]] = None,
    score: Optional[Callable[[Any, str], Sequence[Any]]] = None,
    keep_answers: bool = False,
) -> Dict[str, Any]:
    """Run the report card. ``items``/``cases``/``score`` are for tests.

    ``keep_answers`` adds ``answers`` (full text by item id, and by case id for
    regression cases); off by default so saved reports stay small.
    """
    if items is None:
        from openjarvis.evals.datasets.tutor_param import build_items

        items = build_items(seed, count)
    if score is None:
        from openjarvis.evals.scorers.tutor_checks import score_answer as score
    if regression and cases is None:
        from openjarvis.evals.scorers.tutor_checks import regression_cases

        cases = regression_cases()
    cases = list(cases or []) if regression else []
    model = getattr(backend, "model", "") or ""
    price = resolve_price(model, price_per_mtok)
    estimate = _cost(
        price, dict(zip(("prompt_tokens", "completion_tokens"), _EST_TOKENS))
    )
    concurrency = max(1, min(2, int(concurrency)))

    lock = threading.Lock()
    answers: Dict[str, str] = {}
    state: Dict[str, Any] = {
        "cost": 0.0,
        "tokens": 0,
        "done": 0,
        "refused": None,
        "model_used": "",
        "models": {},
        "fallback": 0,
    }
    total_jobs = len(items) + len([c for c in cases if not c.manual])

    def call(
        prompt: str, label: str, attachment: Optional[str] = None
    ) -> Optional[Any]:
        """Ask once under the budget; None if the budget refused."""
        if state["refused"]:
            return None
        try:
            ledger.check(estimate)
        except BudgetExceeded as exc:
            with lock:
                state["refused"] = state["refused"] or str(exc)
            return None
        if attachment is not None:
            reply = backend.ask(prompt, attachment_text=attachment)
        else:
            reply = backend.ask(prompt)
        usd = _cost(price, reply.usage)
        tokens = sum(reply.usage.values())
        ledger.record(usd, f"report-card:{label}", tokens=tokens)
        with lock:
            state["cost"] += usd
            state["tokens"] += tokens
            state["done"] += 1
            if reply.model_used:
                state["model_used"] = reply.model_used
                state["models"][reply.model_used] = (
                    state["models"].get(reply.model_used, 0) + 1
                )
            # A different model answering (or a fallback notice) means the score
            # does not measure the model that was asked for.
            switched = (
                bool(model) and bool(reply.model_used) and reply.model_used != model
            )
            noticed = any("fallback" in str(n).lower() for n in reply.notices)
            if switched or noticed:
                state["fallback"] += 1
            if progress:
                try:
                    progress(state["done"], total_jobs, label)
                except Exception:  # noqa: BLE001
                    pass
        return reply

    def do_item(item: Any) -> Optional[Dict[str, Any]]:
        reply = call(item.prompt, item.item_id)
        if reply is None:
            return None
        if keep_answers:
            answers[item.item_id] = reply.text or ""
        base = {
            "item_id": item.item_id,
            "topic": item.topic,
            "subject": item.subject,
            "difficulty": item.difficulty,
            "latency_s": reply.latency_s,
        }
        if reply.error:
            return {
                **base,
                "passed": False,
                "format_ok": False,
                "error": reply.error[:200],
                "failed_checks": ["no_answer"],
                "answer_excerpt": (reply.text or "")[:_EXCERPT],
            }
        checks = list(score(item, reply.text))
        failed = _checks_failed(checks)
        return {
            **base,
            "passed": "final_answer" not in failed,
            "format_ok": all(n == "final_answer" for n in failed),
            "failed_checks": failed,
            "answer_excerpt": reply.text[:_EXCERPT],
        }

    def do_case(case: Any) -> Optional[Dict[str, Any]]:
        attach = getattr(case, "attachment_text", None)
        reply = call(case.prompt, f"regression:{case.case_id}", attach)
        if reply is None:
            return None
        if keep_answers:
            answers[case.case_id] = reply.text or ""
        if reply.error:
            return {
                "case_id": case.case_id,
                "passed": False,
                "failed": ["no_answer"],
                "error": reply.error[:200],
            }
        failed = _regression_outcome(case, reply.text)
        return {"case_id": case.case_id, "passed": not failed, "failed": failed}

    started = datetime.now(timezone.utc).isoformat()
    with ThreadPoolExecutor(max_workers=concurrency) as pool:
        item_rows = list(pool.map(do_item, items))
        runnable = [c for c in cases if not c.manual]
        case_rows = list(pool.map(do_case, runnable))
    item_rows = [r for r in item_rows if r is not None]
    case_rows = [r for r in case_rows if r is not None]

    by_subject: Dict[str, Dict[str, int]] = {}
    by_topic: Dict[str, Dict[str, int]] = {}
    for row in item_rows:
        for table, key in ((by_subject, row["subject"]), (by_topic, row["topic"])):
            cell = table.setdefault(key, {"passed": 0, "total": 0})
            cell["total"] += 1
            cell["passed"] += int(row["passed"])
    answered = [r for r in item_rows if "error" not in r]
    format_pct = (
        round(100.0 * sum(r["format_ok"] for r in answered) / len(answered), 1)
        if answered
        else 0.0
    )
    for row in item_rows:
        row.pop("format_ok", None)
    result: Dict[str, Any] = {
        "model_measured": state["model_used"] or model,
        "model_requested": model,
        "models_seen": dict(state["models"]),
        "fallback_answers": state["fallback"],
        "seed": seed,
        "count": len(items),
        "started_at": started,
        "by_subject": by_subject,
        "by_topic": by_topic,
        "items": item_rows,
        "format_pct": format_pct,
        "regressions": [
            {"case_id": r["case_id"], "passed": r["passed"], "failed": r["failed"]}
            for r in case_rows
        ],
        "regressions_failed": sum(1 for r in case_rows if not r["passed"]),
        "manual": [
            {"case_id": c.case_id, "description": c.description}
            for c in cases
            if c.manual
        ],
        "cost_usd": round(state["cost"], 6),
        "cost_is_estimate": True,
        "tokens": state["tokens"],
        "errors": sum(1 for r in item_rows if "error" in r)
        + sum(1 for r in case_rows if "error" in r),
        "completed": len(item_rows),
        "stopped_early": state["refused"],
        "month_spent_usd": round(ledger.spent(), 4),
        "month_cap_usd": ledger.cap,
    }
    if keep_answers:
        result["answers"] = answers
    return result


# --------------------------------------------------------------------------
# comparing and rendering
# --------------------------------------------------------------------------
def _passed_count(result: Dict[str, Any]) -> int:
    return sum(1 for r in result.get("items", []) if r.get("passed"))


def _thr(thresholds: Optional[Dict[str, Any]]) -> Dict[str, Any]:
    from openjarvis.selfimprove.gate_dir import DEFAULT_THRESHOLDS

    return {**DEFAULT_THRESHOLDS, **(thresholds or {})}


def compare(
    baseline: Optional[Dict[str, Any]],
    candidate: Dict[str, Any],
    thresholds: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    """Verdict PASS, FAIL or INCONCLUSIVE (only noise-level drops)."""
    t = _thr(thresholds)
    hard: List[str] = []
    noise: List[str] = []
    if candidate.get("stopped_early"):
        hard.append("The run stopped early, so it cannot be judged.")
    for label, side in (("This run", candidate), ("The baseline", baseline or {})):
        if side.get("fallback_answers"):
            hard.append(
                f"{label} had {side['fallback_answers']} answers from a different "
                "model than the one asked for, so it does not measure that model."
            )
    fmt = float(candidate.get("format_pct", 0))
    if fmt < t["format_pct_min"]:
        hard.append(
            f"Answer formats were {fmt:g}% valid; at least "
            f"{t['format_pct_min']:g}% is needed."
        )
    rf = int(candidate.get("regressions_failed", 0))
    if rf > t["regressions_failed_max"]:
        hard.append(
            f"{rf} past bug(s) came back; at most "
            f"{t['regressions_failed_max']:g} allowed."
        )
    if baseline is not None:
        drop = _passed_count(baseline) - _passed_count(candidate)
        if drop > t["correctness_drop_max_items"]:
            msg = (
                f"Correct answers fell by {drop} "
                f"({_passed_count(baseline)} to {_passed_count(candidate)}); "
                f"at most {t['correctness_drop_max_items']:g} allowed."
            )
            (noise if drop <= 1 else hard).append(
                msg + (" This is within noise (one question)." if drop <= 1 else "")
            )
        for topic, base in (baseline.get("by_topic") or {}).items():
            cand = (candidate.get("by_topic") or {}).get(topic)
            if not cand or not base.get("total") or not cand.get("total"):
                continue
            items_drop = base["passed"] - cand["passed"]
            pct_drop = 100.0 * (
                base["passed"] / base["total"] - cand["passed"] / cand["total"]
            )
            if pct_drop > t["topic_drop_max_pct"]:
                msg = (
                    f"{topic} dropped by {pct_drop:.0f}% "
                    f"({base['passed']}/{base['total']} to "
                    f"{cand['passed']}/{cand['total']}); at most "
                    f"{t['topic_drop_max_pct']:g}% allowed."
                )
                (noise if items_drop <= 1 else hard).append(msg)
    if hard:
        verdict = "FAIL"
    elif noise:
        verdict = "INCONCLUSIVE"
    else:
        verdict = "PASS"
    notes: List[str] = []
    if baseline is not None:
        delta = _passed_count(candidate) - _passed_count(baseline)
        if abs(delta) <= 1:
            notes.append("The difference from the baseline is within noise.")
    return {
        "verdict": verdict,
        "reasons": hard + noise,
        "notes": notes,
        "inconclusive": verdict == "INCONCLUSIVE" or bool(notes),
    }


def _fmt_subject(name: str) -> str:
    return name.replace("_", " ").title()


def render_report(
    result: Dict[str, Any],
    thresholds: Optional[Dict[str, Any]] = None,
    baseline: Optional[Dict[str, Any]] = None,
) -> str:
    n_items = len(result.get("items", []))
    lines = [
        f"Measured model: {result.get('model_measured') or 'unknown'} "
        f"(seed {result.get('seed')}, {n_items} questions)"
    ]
    if result.get("fallback_answers"):
        lines.append(
            f"WARNING: {result['fallback_answers']} answers came from a different "
            f"model than {result.get('model_requested') or 'the one asked for'} "
            "(a fallback), so this score does not measure that model. Check the "
            "key and the free-tier limit, then run again."
        )
    subj = result.get("by_subject") or {}
    if subj:
        lines.append(
            " / ".join(
                f"{_fmt_subject(s)} {c['passed']}/{c['total']}"
                for s, c in sorted(subj.items())
            )
        )
    topics = [(t, c) for t, c in (result.get("by_topic") or {}).items() if c["total"]]
    weak = sorted(topics, key=lambda tc: (tc[1]["passed"] / tc[1]["total"], tc[0]))
    weak = [tc for tc in weak if tc[1]["passed"] < tc[1]["total"]][:3]
    if weak:
        lines.append(
            "Weakest topics: "
            + ", ".join(f"{t} ({c['passed']}/{c['total']})" for t, c in weak)
        )
    else:
        lines.append("Weakest topics: none, every topic was fully correct.")
    lines.append(f"Answer formats: {result.get('format_pct', 0):g}% valid")
    regs = result.get("regressions", [])
    manual = result.get("manual", [])
    lines.append(
        f"Past bugs: {result.get('regressions_failed', 0)} of {len(regs)} "
        f"came back ({len(manual)} need manual checking)"
    )
    for r in regs:
        if not r["passed"]:
            lines.append(f"  - came back: {r['case_id']}")
    if result.get("errors"):
        lines.append(
            f"Problems: {result['errors']} question(s) got no answer "
            "(counted as wrong)."
        )
    lines.append(
        f"Cost this run: ~${result.get('cost_usd', 0):.2f} (estimate); "
        f"this month: ${result.get('month_spent_usd', 0):.2f} of "
        f"${result.get('month_cap_usd', 0):.2f}"
    )
    if result.get("stopped_early"):
        lines.append(f"Stopped early: {result['stopped_early']}")
    verdict = compare(baseline, result, thresholds)
    word = {"PASS": "PASS", "FAIL": "FAIL", "INCONCLUSIVE": "INCONCLUSIVE"}[
        verdict["verdict"]
    ]
    lines.append(
        f"Verdict vs thresholds: {word}"
        + (" (compared with the baseline)" if baseline is not None else "")
    )
    for reason in verdict["reasons"] + verdict["notes"]:
        lines.append(f"  - {reason}")
    return "\n".join(lines)


def save_result(result: Dict[str, Any], path: Path) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(json.dumps(result, indent=2), encoding="utf-8")
    os.chmod(tmp, 0o600)
    os.replace(tmp, path)
    return path


# --------------------------------------------------------------------------
# managed server
# --------------------------------------------------------------------------
_PASS_THROUGH = ("PATH", "LANG", "TMPDIR")
_SECRET_NAME = re.compile(r"key|token|secret|password|credential|auth", re.I)


def build_child_env(
    *,
    port: int,
    api_key: str,
    home: Path,
    gemini_key: str,
    parent_env: Optional[Dict[str, str]] = None,
    pythonpath: Optional[str] = None,
    extra_env: Optional[Mapping[str, str]] = None,
) -> Dict[str, str]:
    """A minimal environment for the test server: nothing secret is inherited."""
    parent = os.environ if parent_env is None else parent_env
    env = {k: parent[k] for k in _PASS_THROUGH if k in parent}
    env.update(
        {
            "OPENJARVIS_HOME": str(home),
            "OPENJARVIS_API_KEY": api_key,
            "HOME": str(home),
            "PORT": str(port),
            "PYTHONHASHSEED": "0",
            KEY_NAME: gemini_key,
        }
    )
    if pythonpath:
        env["PYTHONPATH"] = str(pythonpath)
    for name, value in (extra_env or {}).items():
        if _SECRET_NAME.search(name) or not re.fullmatch(
            r"[A-Za-z_][A-Za-z0-9_]*", name
        ):
            raise GateConfigError(f"The environment name {name!r} is not allowed.")
        if name in env:
            raise GateConfigError(f"The environment name {name!r} is reserved.")
        env[name] = str(value)
    return env


@dataclass
class ServerInfo:
    base_url: str
    api_key: str
    home: Path
    process: Any


def _wait_healthy(base_url: str, proc: Any, timeout: float, api_key: str) -> None:
    deadline = time.monotonic() + timeout
    last = ""
    while time.monotonic() < deadline:
        if proc.poll() is not None:
            raise RuntimeError(
                f"The test server exited early (code {proc.returncode})."
            )
        try:
            r = httpx.get(
                f"{base_url}/health",
                headers={"Authorization": f"Bearer {api_key}"},
                timeout=2,
            )
            if r.status_code == 200:
                return
            last = f"HTTP {r.status_code}"
        except httpx.HTTPError as exc:
            last = type(exc).__name__
        time.sleep(0.5)
    raise RuntimeError(f"The test server did not become ready ({last}).")


@contextmanager
def managed_server(
    *,
    port: int = 8100,
    model: str = "gemini-3.5-flash-lite",
    engine: str = "cloud",
    agent: str = "orchestrator",
    command: Optional[Sequence[str]] = None,
    gemini_key: Optional[str] = None,
    startup_timeout: float = 90,
    wait: bool = True,
    pythonpath: Optional[Any] = None,
    extra_env: Optional[Mapping[str, str]] = None,
) -> Iterator[ServerInfo]:
    """Run a throwaway tutor server on *port* with a fresh home and its own key.

    The Gemini key comes only from ``eval.env`` in the gate folder (unless
    *gemini_key* is passed). The live port and ``~/.openjarvis`` are never used.
    """
    if int(port) == LIVE_PORT:
        raise GateConfigError(
            f"Port {LIVE_PORT} belongs to your running app. Use another port."
        )
    if gemini_key is None:
        values = read_env_file("eval.env")
        gemini_key = values.get(KEY_NAME, "")
        if not gemini_key:
            raise GateConfigError(
                f"eval.env has no {KEY_NAME}. Add your own Gemini key as "
                f"{KEY_NAME}=... to it, then chmod 600."
            )
    api_key = secrets.token_urlsafe(32)
    home = Path(tempfile.mkdtemp(prefix="jarvis-reportcard-"))
    try:
        env = build_child_env(
            port=port,
            api_key=api_key,
            home=home,
            gemini_key=gemini_key,
            pythonpath=str(pythonpath) if pythonpath else None,
            extra_env=extra_env,
        )
    except BaseException:
        shutil.rmtree(home, ignore_errors=True)
        raise
    cmd = list(command) if command else [
        sys.executable, "-m", "openjarvis.cli", "serve",
        "--host", "127.0.0.1", "--port", str(port),
        "--engine", engine, "--model", model, "--agent", agent,
    ]  # fmt: skip
    base_url = f"http://127.0.0.1:{port}"
    proc = subprocess.Popen(
        cmd,
        env=env,
        stdin=subprocess.DEVNULL,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
        start_new_session=True,
    )
    try:
        if wait:
            _wait_healthy(base_url, proc, startup_timeout, api_key)
        yield ServerInfo(base_url, api_key, home, proc)
    finally:
        try:
            os.killpg(os.getpgid(proc.pid), signal.SIGTERM)
        except (ProcessLookupError, PermissionError, OSError):
            pass
        try:
            proc.wait(timeout=10)
        except subprocess.TimeoutExpired:
            try:
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            except (ProcessLookupError, PermissionError, OSError):
                pass
        shutil.rmtree(home, ignore_errors=True)


__all__ = [
    "build_child_env",
    "compare",
    "load_thresholds",
    "managed_server",
    "render_report",
    "resolve_price",
    "run_report_card",
    "save_result",
]
