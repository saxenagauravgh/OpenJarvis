"""The self-improve team in order: observer, proposer, gate, reviewer, human.

Everything that talks to a model, the network or git is injectable so tests use
fakes. Nothing here pushes or merges; approval creates a LOCAL branch only.
"""

from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional

from openjarvis.selfimprove import observer, propose, review
from openjarvis.selfimprove.gate_dir import GateConfigError, gate_dir, read_env_file
from openjarvis.selfimprove.roles import Problem, build_proposer_task
from openjarvis.selfimprove.session import Session, SessionStore

DEFAULT_REVIEWER_MODEL = "gemini-3.5-flash-lite"


class WorkflowError(RuntimeError):
    """A problem the owner can understand and act on (not a configuration one)."""


# -- real-world helpers ---------------------------------------------------------
def gemini_reviewer_ask(
    model: str = DEFAULT_REVIEWER_MODEL, ledger: Any = None
) -> Callable[[str], str]:
    """A reviewer call using the owner's EVAL key (not the app's key).

    The call is counted against the monthly budget like every other test call.
    """

    def ask(prompt: str) -> str:
        from openjarvis.engine import google_common as gc
        from openjarvis.selfimprove.ledger import Ledger

        books = ledger if ledger is not None else Ledger()
        # A conservative estimate: ~4 characters per token in, 1,024 tokens out.
        estimate = (len(prompt) / 4 * 0.30 + 1024 * 2.50) / 1_000_000
        books.check(estimate)

        values = read_env_file("eval.env")
        key = values.get("GEMINI_API_KEY", "").strip()
        if not key:
            raise GateConfigError(
                f"{gate_dir() / 'eval.env'} has no GEMINI_API_KEY. Add a line "
                "GEMINI_API_KEY=... and run chmod 600 on the file."
            )
        client = gc.create_client(key)
        try:
            config = gc.build_config(temperature=0.0, max_output_tokens=1024)
            response = client.models.generate_content(
                model=model, contents=prompt, config=config
            )
            text = gc.chunk_text(response)
            books.record(estimate, "reviewer", tokens=int(len(prompt) / 4) + 1024)
            return text
        finally:
            try:
                client.close()
            except Exception:  # noqa: BLE001
                pass

    return ask


def proposer_secrets() -> Dict[str, str]:
    path = gate_dir() / "proposer.env"
    if not path.exists():
        raise GateConfigError(
            f"Create {path} containing NVIDIA_API_KEY=... and run chmod 600 {path}"
        )
    values = read_env_file("proposer.env")
    if not values.get("NVIDIA_API_KEY"):
        raise GateConfigError(
            f"{path} has no NVIDIA_API_KEY. Add a line NVIDIA_API_KEY=... "
            f"and run chmod 600 {path}"
        )
    return {"NVIDIA_API_KEY": values["NVIDIA_API_KEY"]}


def default_run_proposer(files: Dict[str, str], model: str) -> str:
    """Run OpenCode in a scratch folder holding only the task files."""
    secrets = proposer_secrets()
    with tempfile.TemporaryDirectory(prefix="jarvis-proposer-") as tmp:
        scratch = Path(tmp)
        task_dir = scratch / "task"
        task_dir.mkdir()
        for name, text in files.items():
            (task_dir / name).write_text(text, encoding="utf-8")
        env = propose.scratch_env(
            os.environ,
            scratch / "env",
            secrets=secrets,
            config=propose.opencode_config(model, as_json=True),
        )
        run = propose.run_opencode(task_dir, model=model, env=env)
        return run.stdout


def _passed(result: Dict[str, Any]) -> int:
    return sum(1 for r in (result or {}).get("items", []) if r.get("passed"))


def _gate_to_dict(result: Any) -> Dict[str, Any]:
    base = getattr(result, "baseline", None) or {}
    cand = getattr(result, "candidate", None) or {}
    verdict = getattr(result, "verdict", None) or {}
    return {
        "accepted_for_review": bool(getattr(result, "accepted_for_review", False)),
        "reasons": list(getattr(result, "reasons", []) or []),
        "verdict": verdict.get("verdict"),
        "verdict_reasons": list(verdict.get("reasons", []) or []),
        "baseline_passed": _passed(base),
        "candidate_passed": _passed(cand),
        "total": len(cand.get("items", [])) or len(base.get("items", [])),
        "baseline_format_pct": base.get("format_pct"),
        "candidate_format_pct": cand.get("format_pct"),
        "regressions_failed": cand.get("regressions_failed"),
        "after_hashes": dict(
            getattr(getattr(result, "patch", None), "after_hashes", {}) or {}
        ),
    }


def _eval_material(seed: int, count: int) -> tuple:
    try:
        from openjarvis.evals.datasets.tutor_param import build_items

        items = build_items(seed, count)
        return [i.prompt for i in items], [str(i.answer) for i in items]
    except Exception:  # noqa: BLE001
        return [], []


def _finish(
    store: SessionStore, session: Session, status: str, *reasons: str
) -> Session:
    session.status = status
    session.reasons = [r for r in reasons if r] or session.reasons
    store.save(session)
    return session


def _short_headers(diff: str) -> str:
    """Shorten ---/+++ paths to file names for the reviewer.

    review.flag_injection treats a long path as a base64-like blob and would veto
    every real diff; the path is already validated against the allowlist.
    """
    out = []
    for line in diff.splitlines():
        if line.startswith(("--- ", "+++ ")):
            tag, _, path = line.partition(" ")
            prefix = "a/" if tag == "---" else "b/"
            line = f"{tag} {prefix}{path.rsplit('/', 1)[-1]}"
        out.append(line)
    return "\n".join(out) + "\n"


# -- propose and test -----------------------------------------------------------
def propose_and_test(
    repo: Path,
    report: Dict[str, Any],
    *,
    problem_id: Optional[str] = None,
    seed: int,
    count: int = 90,
    model: str = "gemini-3.5-flash-lite",
    port: int = 8100,
    proposer_model: str = propose.DEFAULT_MODEL,
    ask_reviewer: Callable[[str], str],
    run_proposer: Optional[Callable[[Dict[str, str], str], str]] = None,
    evaluate: Optional[Callable[..., Any]] = None,
    store: SessionStore,
    ledger: Any = None,
    feedback: Any = (),
) -> Session:
    repo = Path(repo)
    problems = observer.observe(report, feedback=feedback)
    if not problems:
        raise WorkflowError("The report card shows no problems to work on.")
    if problem_id:
        chosen = next((p for p in problems if p.problem_id == problem_id), None)
        if chosen is None:
            known = ", ".join(p.problem_id for p in problems)
            raise WorkflowError(f"No problem {problem_id}. Choose one of: {known}")
    else:
        chosen = problems[0]
    problem: Problem = chosen

    if run_proposer is None:
        proposer_secrets()  # fail early with an actionable message
        run_proposer = default_run_proposer

    target = repo / problem.target_path
    if not target.is_file():
        raise WorkflowError(f"Study note {problem.target_path} not found in {repo}.")
    target_text = target.read_text(encoding="utf-8")

    session = store.new(
        problem={
            "problem_id": problem.problem_id,
            "topic": problem.topic,
            "summary": problem.summary,
            "target_path": problem.target_path,
        },
        target_files=[problem.target_path],
        seed=seed,
        count=count,
        model=model,
    )
    store.save(session)

    eval_texts, answers = _eval_material(seed, count)
    task = build_proposer_task(
        problem,
        target_text,
        propose.DEFAULT_RULES,
        eval_texts=eval_texts,
        answers=answers,
    )

    output = run_proposer(task.files, proposer_model)
    diff = propose.extract_diff(output or "")
    if diff is None:
        return _finish(
            store,
            session,
            "invalid",
            "The proposer did not return exactly one usable diff block.",
        )
    session.diff = diff

    if evaluate is None:
        from openjarvis.selfimprove import gate

        evaluate = gate.evaluate_patch
    result = evaluate(
        repo,
        diff,
        seed=seed,
        count=count,
        model=model,
        port=port,
        eval_texts=eval_texts or None,
        ledger=ledger,
    )
    session.gate = _gate_to_dict(result)
    session.side_by_side = list(getattr(result, "side_by_side", []) or [])
    session.cost_usd = float(getattr(result, "cost_usd", 0.0) or 0.0)
    session.tree_hash = str(getattr(result, "tree_hash", "") or "")
    patch = getattr(result, "patch", None)
    if patch is not None and getattr(patch, "files_changed", None):
        session.target_files = list(patch.files_changed)

    if not session.gate["accepted_for_review"]:
        reasons = session.gate["reasons"] or session.gate["verdict_reasons"]
        return _finish(store, session, "gated_rejected", *reasons)

    before = [str(r.get("before", "")) for r in session.side_by_side]
    after = [str(r.get("after", "")) for r in session.side_by_side]
    summary = (
        f"verdict={session.gate['verdict']}; passed {session.gate['baseline_passed']}"
        f" -> {session.gate['candidate_passed']} of {session.gate['total']}"
    )
    verdict = review.review(
        _short_headers(diff), before, after, summary, ask=ask_reviewer
    )
    session.reviewer = {"verdict": verdict.verdict, "reasons": list(verdict.reasons)}
    if verdict.vetoed:
        return _finish(store, session, "reviewed_veto", *verdict.reasons)
    return _finish(store, session, "awaiting_human")


# -- human decisions ------------------------------------------------------------
def _git_show(repo: Path, path: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo), "show", f"HEAD:{path}"],
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
    )
    if proc.returncode != 0:
        raise WorkflowError(f"Could not read {path} from HEAD.")
    return proc.stdout


def _post_patch_files(repo: Path, session: Session) -> Dict[str, str]:
    from openjarvis.selfimprove.apply_patch import validate_and_apply

    with tempfile.TemporaryDirectory(prefix="jarvis-approve-") as tmp:
        root = Path(tmp)
        for rel in session.target_files:
            dest = root / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(_git_show(repo, rel), encoding="utf-8")
        result = validate_and_apply(session.diff, root)
        if not result.ok:
            raise WorkflowError(
                "The stored change no longer applies cleanly: "
                + "; ".join(result.reasons)
                + " Re-run: jarvis self-improve propose"
            )
        expected = (session.gate or {}).get("after_hashes") or {}
        if expected and expected != result.after_hashes:
            raise WorkflowError(
                "The change now produces different text than the one that was "
                "tested. Re-run: jarvis self-improve propose"
            )
        return {
            rel: (root / rel).read_text(encoding="utf-8")
            for rel in result.files_changed
        }


def approve(
    session_id: str,
    repo: Path,
    store: SessionStore,
    *,
    promote_mod: Any = None,
    tree_hash_fn: Optional[Callable[[Path], str]] = None,
) -> str:
    """Create the local branch for an awaiting session. Returns the branch name."""
    session = store.load(session_id)
    if session.status != "awaiting_human":
        raise WorkflowError(
            f"Session {session_id} is '{session.status.replace('_', ' ')}', "
            "so it cannot be approved. Only sessions waiting for you can."
        )
    repo = Path(repo)
    if tree_hash_fn is None:
        from openjarvis.selfimprove.snapshot import tree_hash as tree_hash_fn
    now_hash = tree_hash_fn(repo)
    if session.tree_hash and now_hash != session.tree_hash:
        raise WorkflowError(
            "The code has changed since this change was tested, so the test no "
            "longer applies. Re-run: jarvis self-improve propose"
        )
    if promote_mod is None:
        from openjarvis.selfimprove import promote as promote_mod
    files = _post_patch_files(repo, session)
    branch = f"selfimprove/{session.session_id}"
    message = (
        f"Study note update: {session.problem.get('topic', 'tutor')}\n\n"
        f"{session.problem.get('summary', '')}\n\nSelf-improve session {session_id}."
    )
    promote_mod.create_candidate_branch(repo, branch, files, message)
    session.branch = branch
    session.rollback = str(promote_mod.rollback_plan(repo, branch))
    session.status = "branch_created"
    store.save(session)
    return branch


def reject(session_id: str, store: SessionStore, note: str = "") -> Session:
    session = store.load(session_id)
    if session.status in ("branch_created", "rejected"):
        raise WorkflowError(f"Session {session_id} is already {session.status}.")
    session.status = "rejected"
    session.note = note[:500]
    store.save(session)
    return session


__all__: List[str] = [
    "WorkflowError",
    "approve",
    "gemini_reviewer_ask",
    "propose_and_test",
    "reject",
]
