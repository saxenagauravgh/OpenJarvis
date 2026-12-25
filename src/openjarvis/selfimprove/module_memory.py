"""What happened with each module, so that a night never repeats a dead end.

Kept in the gate folder. A module whose tests are rejected twice rests until
its code changes; otherwise the same first modules would be tried, and paid
for, every night.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
from pathlib import Path
from typing import Any, Optional

from openjarvis.selfimprove.gate_dir import ensure_gate_dir

logger = logging.getLogger(__name__)

REJECTIONS_BEFORE_REST = 2


def _hash(source: str) -> str:
    return hashlib.sha256(source.encode("utf-8")).hexdigest()


class ModuleMemory:
    def __init__(self, path: Optional[Path] = None) -> None:
        self.path = Path(path) if path else ensure_gate_dir() / "modules.json"
        self._data: dict[str, dict[str, Any]] = {}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            self._data = {k: v for k, v in data.items() if isinstance(v, dict)}
        except FileNotFoundError:
            pass
        except (OSError, ValueError, AttributeError):
            logger.warning("The module memory is unreadable; starting again")

    def _of(self, module: str, source: str) -> dict[str, Any]:
        """The record for this version of the module's code."""
        found = self._data.get(module, {})
        return found if found.get("code") == _hash(source) else {}

    def resting(self, module: str, source: str) -> bool:
        return self._of(module, source).get("rejected", 0) >= REJECTIONS_BEFORE_REST

    def tried(self, module: str, source: str) -> int:
        """How many nights this version was tried without success."""
        return int(self._of(module, source).get("rejected", 0))

    def rejected(self, module: str, source: str) -> None:
        self._data[module] = {
            "code": _hash(source),
            "rejected": self.tried(module, source) + 1,
        }
        self._save()

    def accepted(self, module: str) -> None:
        if self._data.pop(module, None) is not None:
            self._save()

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps(self._data, indent=2), encoding="utf-8")
        os.chmod(tmp, 0o600)
        os.replace(tmp, self.path)


__all__ = ["REJECTIONS_BEFORE_REST", "ModuleMemory"]
