"""The owner's gate folder (default ``~/Jarvis-Gate``), kept outside the repo.

It holds the eval key file, the thresholds, the budget ledger and reports.
Values read from it are never logged.
"""

from __future__ import annotations

import json
import os
import stat
from pathlib import Path
from typing import Any, Dict

DEFAULT_THRESHOLDS: Dict[str, float] = {
    "format_pct_min": 100,
    "regressions_failed_max": 0,
    "correctness_drop_max_items": 0,
    "topic_drop_max_pct": 10,
}

_README = """Jarvis Gate folder
==================
This folder belongs to you. The self-check tools read it; the app never does.
Keep it private (chmod 700) and never put it in a git repository.

  eval.env         GEMINI_API_KEY=...   your own key for test runs and the
                   independent reviewer. Not the app's key.
  proposer.env     NVIDIA_API_KEY=...   key for the AI that proposes a study-note
                   fix (used only by `jarvis self-improve propose`).
  thresholds.json  pass/fail limits for the report card (optional)
  ledger.json      what test runs have cost this month (monthly cap)
  reports/         saved report cards
  sessions/        one folder per `jarvis self-improve` run: the proposal, test
                   results and your decision

Every key file must be readable only by you. After creating one, run:
  chmod 600 ~/Jarvis-Gate/eval.env ~/Jarvis-Gate/proposer.env
"""


class GateConfigError(RuntimeError):
    """A problem with the gate folder that the owner can fix."""


def gate_dir() -> Path:
    env = os.environ.get("JARVIS_GATE_DIR", "").strip()
    return Path(env).expanduser() if env else Path.home() / "Jarvis-Gate"


def ensure_gate_dir() -> Path:
    path = gate_dir()
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    readme = path / "README.txt"
    if not readme.exists():
        try:
            with open(readme, "x", encoding="utf-8") as fh:
                fh.write(_README)
        except FileExistsError:
            pass
    return path


def read_env_file(name: str) -> Dict[str, str]:
    """Read a KEY=VALUE file from the gate dir. Must be mode 0600."""
    path = gate_dir() / name
    try:
        st = path.stat()
    except FileNotFoundError:
        raise GateConfigError(f"{path} does not exist.") from None
    if not stat.S_ISREG(st.st_mode):
        raise GateConfigError(f"{path} is not a regular file.")
    if st.st_mode & 0o077:
        raise GateConfigError(
            f"{path} can be read by other users. Run: chmod 600 {path}"
        )
    values: Dict[str, str] = {}
    for raw in path.read_text(encoding="utf-8").splitlines():
        line = raw.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        if line.startswith("export "):
            line = line[7:].lstrip()
        key, _, value = line.partition("=")
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
            value = value[1:-1]
        key = key.strip()
        if key:
            values[key] = value
    return values


def thresholds() -> Dict[str, Any]:
    out: Dict[str, Any] = dict(DEFAULT_THRESHOLDS)
    path = gate_dir() / "thresholds.json"
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return out
    if isinstance(data, dict):
        for key in DEFAULT_THRESHOLDS:
            value = data.get(key)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                out[key] = value
    return out
