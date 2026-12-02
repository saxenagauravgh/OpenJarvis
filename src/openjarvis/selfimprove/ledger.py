"""Monthly spend ledger for paid test runs.

A small JSON file (default ``<gate dir>/ledger.json``) keyed by UTC month.
Writes are atomic and guarded by a file lock so concurrent runs agree.
"""

from __future__ import annotations

import fcntl
import json
import logging
import os
import tempfile
import threading
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Dict, Iterator, Optional

from openjarvis.selfimprove.gate_dir import gate_dir

logger = logging.getLogger(__name__)

DEFAULT_CAP_USD = 5.0
_MAX_ENTRIES = 500


class BudgetExceeded(RuntimeError):
    """The monthly cap would be passed."""


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


class Ledger:
    def __init__(
        self,
        path: Optional[Path] = None,
        cap_usd: Optional[float] = None,
        *,
        clock: Callable[[], datetime] = _utcnow,
    ) -> None:
        self.path = Path(path) if path else gate_dir() / "ledger.json"
        self._clock = clock
        self._explicit_cap = cap_usd
        self._tlock = threading.RLock()

    # -- helpers ---------------------------------------------------------
    def _month(self) -> str:
        return self._clock().astimezone(timezone.utc).strftime("%Y-%m")

    @contextmanager
    def _locked(self) -> Iterator[None]:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        lock_path = self.path.with_name(self.path.name + ".lock")
        with self._tlock:
            with open(lock_path, "a+") as fh:
                fcntl.flock(fh, fcntl.LOCK_EX)
                try:
                    yield
                finally:
                    fcntl.flock(fh, fcntl.LOCK_UN)

    def _load(self) -> Dict[str, Any]:
        try:
            raw = self.path.read_text(encoding="utf-8")
        except FileNotFoundError:
            return {}
        except OSError:
            return {}
        try:
            data = json.loads(raw)
            if not isinstance(data, dict):
                raise ValueError("not an object")
            return data
        except ValueError:
            bad = self.path.with_name(self.path.name + ".bad")
            try:
                os.replace(self.path, bad)
            except OSError:
                pass
            logger.warning(
                "The budget ledger was damaged; it was set aside as %s and a "
                "fresh month started.",
                bad.name,
            )
            return {}

    def _save(self, data: Dict[str, Any]) -> None:
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, prefix=".ledger-")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as fh:
                json.dump(data, fh, indent=2)
                fh.flush()
                os.fsync(fh.fileno())
            os.chmod(tmp, 0o600)
            os.replace(tmp, self.path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise

    def _cap_from(self, data: Dict[str, Any]) -> float:
        env = os.environ.get("JARVIS_MONTHLY_CAP_USD", "").strip()
        if self._explicit_cap is not None:
            return float(self._explicit_cap)
        if env:
            try:
                return float(env)
            except ValueError:
                pass
        value = data.get("cap_usd")
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return float(value)
        return DEFAULT_CAP_USD

    def _spent_from(self, data: Dict[str, Any]) -> float:
        month = (data.get("months") or {}).get(self._month()) or {}
        try:
            return float(month.get("spent_usd", 0.0))
        except (TypeError, ValueError):
            return 0.0

    # -- public ----------------------------------------------------------
    @property
    def cap(self) -> float:
        with self._locked():
            return self._cap_from(self._load())

    def spent(self) -> float:
        with self._locked():
            return self._spent_from(self._load())

    def remaining(self) -> float:
        with self._locked():
            data = self._load()
            return max(0.0, self._cap_from(data) - self._spent_from(data))

    def check(self, estimated_usd: float) -> None:
        with self._locked():
            data = self._load()
            cap = self._cap_from(data)
            spent = self._spent_from(data)
        if spent + max(0.0, estimated_usd) > cap + 1e-9:
            raise BudgetExceeded(
                f"This would pass your monthly test budget: ${spent:.2f} spent "
                f"of ${cap:.2f}, and this step needs about "
                f"${max(0.0, estimated_usd):.2f}. Raise the cap "
                "(JARVIS_MONTHLY_CAP_USD) or wait for next month."
            )

    def record(self, usd: float, label: str, tokens: int = 0) -> None:
        with self._locked():
            data = self._load()
            months = data.setdefault("months", {})
            if not isinstance(months, dict):
                months = data["months"] = {}
            month = months.setdefault(self._month(), {})
            month["spent_usd"] = round(
                float(month.get("spent_usd", 0.0)) + max(0.0, float(usd)), 8
            )
            month["tokens"] = int(month.get("tokens", 0)) + int(tokens)
            entries = month.setdefault("entries", [])
            entries.append(
                {
                    "at": self._clock().astimezone(timezone.utc).isoformat(),
                    "usd": round(max(0.0, float(usd)), 8),
                    "label": str(label)[:120],
                    "tokens": int(tokens),
                }
            )
            del entries[:-_MAX_ENTRIES]
            self._save(data)
