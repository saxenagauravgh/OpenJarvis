"""The candidate gate: test one proposed knowledge-note patch against HEAD.

The patch is validated first (no server, no spend if it is invalid). Then the
baseline (HEAD) and the candidate (HEAD plus patch) run the Report Card one
after the other, each from its own snapshot, and ``compare`` decides.
Only a clear PASS is accepted for the human to review; nothing is promoted here.
"""

from __future__ import annotations

import contextlib
import difflib
import json
import shutil
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Sequence

from openjarvis.evals.datasets.tutor_param import build_items
from openjarvis.evals.report_card import (
    compare,
    managed_server,
    run_report_card,
    save_result,
)
from openjarvis.selfimprove.apply_patch import (
    DEFAULT_ALLOW,
    DEFAULT_DENY,
    PatchResult,
    validate_and_apply,
)
from openjarvis.selfimprove.gate_dir import gate_dir
from openjarvis.selfimprove.gate_dir import thresholds as load_thresholds
from openjarvis.selfimprove.ledger import Ledger
from openjarvis.selfimprove.snapshot import (
    cleanup_snapshot,
    export_snapshot,
    tree_hash,
)

MAX_SIDE_BY_SIDE = 5


@dataclass
class GateResult:
    accepted_for_review: bool
    reasons: List[str] = field(default_factory=list)
    patch: Optional[PatchResult] = None
    verdict: Dict[str, Any] = field(default_factory=dict)
    baseline: Dict[str, Any] = field(default_factory=dict)
    candidate: Dict[str, Any] = field(default_factory=dict)
    side_by_side: List[Dict[str, Any]] = field(default_factory=list)
    tree_hash: str = ""
    snapshot_hashes: Dict[str, Any] = field(default_factory=dict)
    cost_usd: float = 0.0
    started_at: str = ""
    seed: int = 0
    count: int = 0
    model: str = ""

    def to_json(self) -> Dict[str, Any]:
        """Plain data, no secrets (none are ever held here), answers included."""
        return json.loads(json.dumps(asdict(self), default=str))


def save_session(result: GateResult, dir: Optional[Path] = None) -> Path:
    out = Path(dir) if dir else gate_dir() / "sessions"
    out.mkdir(mode=0o700, parents=True, exist_ok=True)
    stamp = "".join(c for c in result.started_at if c.isalnum()) or "run"
    return save_result(result.to_json(), out / f"{stamp}-seed{result.seed}.json")


def load_policy() -> Dict[str, Sequence[str]]:
    """Frozen policy from the gate folder. Deny rules can only be added to."""
    allow: Sequence[str] = DEFAULT_ALLOW
    deny: Sequence[str] = DEFAULT_DENY
    try:
        data = json.loads((gate_dir() / "policy.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        data = None
    if isinstance(data, dict):
        a = data.get("allow")
        if isinstance(a, list) and a and all(isinstance(x, str) for x in a):
            allow = tuple(a)
        d = data.get("deny")
        if isinstance(d, list) and all(isinstance(x, str) for x in d):
            deny = tuple(DEFAULT_DENY) + tuple(d)
    return {"allow": allow, "deny": deny}


def _default_server_factory(port: int, model: str):
    def factory(snapshot: Path):
        return managed_server(port=port, model=model, pythonpath=Path(snapshot) / "src")

    return factory


def _default_report_runner(
    info, *, snapshot, seed, count, model, regression, ledger, items
):
    from openjarvis.evals.backends.tutor_http import TutorHTTPBackend

    backend = TutorHTTPBackend(info.base_url, info.api_key, model)
    return run_report_card(
        backend,
        seed=seed,
        count=count,
        regression=regression,
        ledger=ledger,
        items=items,
        keep_answers=True,
    )


def _reusable(baseline, *, seed, count, model, tree) -> bool:
    return bool(
        baseline
        and baseline.get("answers")
        and baseline.get("seed") == seed
        and baseline.get("count") == count
        and baseline.get("model_requested") == model
        and baseline.get("tree_hash") == tree
        and not baseline.get("stopped_early")
    )


def _sha_files(root: Path, rels: Sequence[str]) -> Dict[str, str]:
    import hashlib

    out = {}
    for rel in rels:
        try:
            out[rel] = hashlib.sha256((root / rel).read_bytes()).hexdigest()
        except OSError:
            out[rel] = ""
    return out


def build_side_by_side(
    baseline: Dict[str, Any],
    candidate: Dict[str, Any],
    prompts: Dict[str, str],
    limit: int = MAX_SIDE_BY_SIDE,
) -> List[Dict[str, Any]]:
    b_rows = {r["item_id"]: r for r in baseline.get("items", [])}
    b_ans = baseline.get("answers") or {}
    c_ans = candidate.get("answers") or {}
    entries = []
    for row in candidate.get("items", []):
        iid = row["item_id"]
        if iid not in b_rows:
            continue
        before = b_ans.get(iid, "")
        after = c_ans.get(iid, "")
        entries.append(
            {
                "item_id": iid,
                "topic": row.get("topic", ""),
                "question": prompts.get(iid, ""),
                "before": before,
                "after": after,
                "changed": before != after,
                "before_correct": bool(b_rows[iid].get("passed")),
                "after_correct": bool(row.get("passed")),
            }
        )
    flipped = [e for e in entries if e["before_correct"] != e["after_correct"]]
    rest = [e for e in entries if e not in flipped]
    changed = sorted(
        (e for e in rest if e["changed"]),
        key=lambda e: difflib.SequenceMatcher(None, e["before"], e["after"]).ratio(),
    )
    failing = [e for e in rest if not e["after_correct"] and e not in changed]
    return (flipped + changed + failing)[:limit]


def evaluate_patch(
    repo: Path,
    diff_text: str,
    *,
    seed: int,
    count: int = 90,
    model: str = "gemini-3.5-flash-lite",
    port: int = 8100,
    thresholds: Optional[dict] = None,
    regression: bool = True,
    eval_texts=None,
    ledger=None,
    server_factory: Optional[Callable[[Path], Any]] = None,
    report_runner: Optional[Callable[..., Dict[str, Any]]] = None,
    baseline: Optional[dict] = None,
    snapshot_factory: Optional[Callable[[Path, str], Path]] = None,
) -> GateResult:
    repo = Path(repo)
    result = GateResult(
        accepted_for_review=False,
        started_at=datetime.now(timezone.utc).isoformat(),
        seed=seed,
        count=count,
        model=model,
    )
    policy = load_policy()
    items = list(build_items(seed, count))
    prompts = {i.item_id: i.prompt for i in items}
    texts = [i.prompt for i in items] + list(eval_texts or [])
    answers = [i.answer for i in items]
    thr = {**load_thresholds(), **(thresholds or {})}
    snap = snapshot_factory or (lambda r, ref: export_snapshot(r, None, ref))
    run = report_runner or _default_report_runner
    factory = server_factory or _default_server_factory(port, model)
    result.tree_hash = tree_hash(repo, "HEAD")

    snaps: List[Path] = []
    try:
        cand_root = snap(repo, "HEAD")
        snaps.append(cand_root)
        patch = validate_and_apply(
            diff_text,
            cand_root,
            allow=policy["allow"],
            deny=policy["deny"],
            eval_texts=texts,
            answers=answers,
        )
        result.patch = patch
        result.snapshot_hashes = {
            "before": dict(patch.before_hashes),
            "after": dict(patch.after_hashes),
        }
        if not patch.ok:
            result.reasons = ["The patch was refused: " + r for r in patch.reasons]
            result.verdict = {"verdict": "REJECTED", "reasons": patch.reasons}
            return result
        ledger = ledger or Ledger()

        def measure(root: Path) -> Dict[str, Any]:
            with factory(root) as info:
                return run(
                    info,
                    snapshot=root,
                    seed=seed,
                    count=count,
                    model=model,
                    regression=regression,
                    ledger=ledger,
                    items=items,
                )

        reused = _reusable(
            baseline, seed=seed, count=count, model=model, tree=result.tree_hash
        )
        if reused:
            base = dict(baseline)  # type: ignore[arg-type]
        else:
            base_root = snap(repo, "HEAD")
            snaps.append(base_root)
            base = measure(base_root)
            base["tree_hash"] = result.tree_hash
            cleanup_snapshot(base_root)  # the server is already stopped
        result.baseline = base
        result.cost_usd = 0.0 if reused else float(base.get("cost_usd", 0))

        if base.get("stopped_early"):
            result.verdict = {
                "verdict": "FAIL",
                "reasons": [
                    "The baseline run stopped early: " + str(base["stopped_early"])
                ],
                "notes": [],
                "inconclusive": False,
            }
            result.reasons = list(result.verdict["reasons"])
            return result

        cand = measure(cand_root)
        cand["tree_hash"] = result.tree_hash
        result.candidate = cand
        result.cost_usd = round(result.cost_usd + float(cand.get("cost_usd", 0)), 6)

        verdict = dict(compare(base, cand, thr))
        reasons = list(verdict["reasons"])
        if float(cand.get("format_pct", 0)) < 100:
            reasons.append("Candidate answers must keep every format check at 100%.")
            verdict["verdict"] = "FAIL"
        if verdict["verdict"] == "PASS" and verdict.get("inconclusive"):
            verdict["verdict"] = "INCONCLUSIVE"
            reasons.append("No clear improvement over the baseline.")
        verdict["reasons"] = reasons
        result.verdict = verdict
        result.reasons = reasons + list(verdict.get("notes", []))
        result.accepted_for_review = verdict["verdict"] == "PASS"
        result.side_by_side = build_side_by_side(base, cand, prompts)
        return result
    finally:
        for path in snaps:
            with contextlib.suppress(Exception):
                if not cleanup_snapshot(path):
                    shutil.rmtree(path, ignore_errors=True)


__all__ = [
    "GateResult",
    "build_side_by_side",
    "evaluate_patch",
    "load_policy",
    "save_session",
]
