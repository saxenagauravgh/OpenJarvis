"""Self-improve sessions: JSON records and the plain-language approval screen."""

from __future__ import annotations

import hashlib
import json
import os
import re
import tempfile
from dataclasses import asdict, dataclass, field, fields
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List, Optional

STATUSES = (
    "proposed",
    "invalid",
    "gated_rejected",
    "reviewed_veto",
    "awaiting_human",
    "approved",
    "rejected",
    "branch_created",
)
_ID_RE = re.compile(r"^[0-9]{8}-[0-9]{6}-[0-9a-f]{6}$")
_ANSWER_CHARS = 500
_FORBIDDEN_KEYS = ("api_key", "apikey", "secret", "token", "password")


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def new_session_id(seed: str = "") -> str:
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
    digest = hashlib.sha256(f"{stamp}{seed}{os.urandom(8).hex()}".encode()).hexdigest()
    return f"{stamp}-{digest[:6]}"


@dataclass
class Session:
    session_id: str
    status: str = "proposed"
    created_at: str = field(default_factory=_now)
    updated_at: str = field(default_factory=_now)
    problem: Dict[str, Any] = field(default_factory=dict)
    diff: str = ""
    target_files: List[str] = field(default_factory=list)
    reasons: List[str] = field(default_factory=list)  # why invalid / rejected / vetoed
    gate: Dict[str, Any] = field(default_factory=dict)
    reviewer: Dict[str, Any] = field(default_factory=dict)
    side_by_side: List[Dict[str, Any]] = field(default_factory=list)
    cost_usd: float = 0.0
    tree_hash: str = ""
    seed: Optional[int] = None
    count: int = 0
    model: str = ""
    branch: str = ""
    rollback: str = ""
    note: str = ""

    def to_dict(self) -> Dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "Session":
        names = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in data.items() if k in names})


def _scrub(value: Any) -> Any:
    """Drop any key that looks like a credential before writing to disk."""
    if isinstance(value, dict):
        return {
            k: _scrub(v)
            for k, v in value.items()
            if not any(bad in str(k).lower() for bad in _FORBIDDEN_KEYS)
        }
    if isinstance(value, list):
        return [_scrub(v) for v in value]
    return value


class SessionStore:
    def __init__(self, root: Optional[Path] = None) -> None:
        if root is None:
            from openjarvis.selfimprove.gate_dir import gate_dir

            root = gate_dir() / "sessions"
        self.root = Path(root)

    def _dir(self, session_id: str) -> Path:
        if not _ID_RE.match(session_id or ""):
            raise ValueError(f"Not a valid session id: {session_id!r}")
        return self.root / session_id

    def new(self, **kwargs: Any) -> Session:
        return Session(
            session_id=new_session_id(str(kwargs.get("problem", ""))), **kwargs
        )

    def save(self, session: Session) -> Path:
        if session.status not in STATUSES:
            raise ValueError(f"Unknown session status: {session.status}")
        session.updated_at = _now()
        folder = self._dir(session.session_id)
        folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        data = json.dumps(_scrub(session.to_dict()), indent=2, ensure_ascii=False)
        fd, tmp = tempfile.mkstemp(dir=folder, prefix=".session-", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                fh.write(data)
                fh.flush()
                os.fsync(fh.fileno())
            os.chmod(tmp, 0o600)
            os.replace(tmp, folder / "session.json")
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
        return folder / "session.json"

    def load(self, session_id: str) -> Session:
        path = self._dir(session_id) / "session.json"
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            raise KeyError(
                f"No session {session_id}. Run: jarvis self-improve list"
            ) from None
        return Session.from_dict(data)

    def list(self) -> List[Session]:
        out: List[Session] = []
        if not self.root.is_dir():
            return out
        for child in sorted(self.root.iterdir()):
            if _ID_RE.match(child.name) and (child / "session.json").is_file():
                try:
                    out.append(self.load(child.name))
                except (ValueError, KeyError):
                    continue
        return out


# -- the approval screen --------------------------------------------------------
def _trim(text: Any, limit: int = _ANSWER_CHARS) -> str:
    s = " ".join(str(text or "").split())
    return s if len(s) <= limit else s[: limit - 1] + "…"


def _mark(row: Dict[str, Any]) -> str:
    before, after = row.get("before_correct"), row.get("after_correct")
    if after and not before:
        return "BETTER"
    if before and not after:
        return "WORSE"
    return "SAME RESULT" if not row.get("changed") else "REWORDED, same result"


def _scores(session: Session) -> tuple:
    gate = session.gate or {}
    return (
        gate.get("baseline_passed"),
        gate.get("candidate_passed"),
        gate.get("total"),
    )


def risk_label(session: Session) -> str:
    before, after, total = _scores(session)
    files = session.target_files or ["a study note"]
    note = Path(files[0]).name
    scope = (
        "only wording of one study note changed"
        if len(files) == 1
        else f"{len(files)} study notes changed"
    )
    tested = f"tested against {total} questions" if total else "test size unknown"
    score = (
        f"score before {before} -> after {after}"
        if before is not None and after is not None
        else "score unavailable"
    )
    return f"LOW: {scope} ({note}), {tested}, {score}, cost ${session.cost_usd:.2f}"


def render_for_human(session: Session, *, show_diff: bool = False) -> str:
    sid = session.session_id
    problem = session.problem or {}
    target = (session.target_files or [problem.get("target_path", "")])[0]
    note_name = Path(target).name if target else "a study note"
    lines: List[str] = []
    lines.append(
        f'What Jarvis wants to change: the study note "{note_name}", because '
        f"{_trim(problem.get('summary', 'a weak spot was found'), 300)}"
    )
    lines.append("")
    lines.append(f"Status: {session.status.replace('_', ' ')}")
    if session.reasons:
        lines.append(
            "Why it stopped: " + "; ".join(_trim(r, 200) for r in session.reasons)
        )
    rows = (session.side_by_side or [])[:5]
    if rows:
        lines.append("")
        lines.append("Same questions, answered before and after the change:")
        for n, row in enumerate(rows, 1):
            lines.append("")
            lines.append(f"{n}. [{_mark(row)}] {_trim(row.get('question'), 300)}")
            lines.append(f"   Before: {_trim(row.get('before'))}")
            lines.append(f"   After:  {_trim(row.get('after'))}")
    if session.reviewer:
        rv = session.reviewer
        lines.append("")
        if rv.get("verdict") == "no_objection":
            lines.append("Independent reviewer (a different AI): no objection.")
        else:
            lines.append(
                "Independent reviewer (a different AI) objected: "
                + "; ".join(_trim(r, 200) for r in rv.get("reasons", []))
            )
    lines.append("")
    lines.append("Risk: " + risk_label(session))
    if show_diff and session.diff:
        lines += ["", "Exact change (for developers):", session.diff.rstrip()]
    if session.status == "awaiting_human":
        lines += [
            "",
            "To accept (creates a local branch only, nothing is pushed or merged):",
            f"  jarvis self-improve approve {sid}",
            "To reject:",
            f"  jarvis self-improve reject {sid}",
            f"(For the exact text change: jarvis self-improve show {sid} --show-diff)"
            if not show_diff
            else "",
        ]
    elif session.status == "branch_created" and session.branch:
        lines += ["", f"Local branch created: {session.branch}. Nothing was pushed."]
    return "\n".join(
        line for i, line in enumerate(lines) if line or (i and lines[i - 1])
    )
