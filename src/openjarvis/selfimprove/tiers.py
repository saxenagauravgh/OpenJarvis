"""Which files Jarvis may change on its own: CORE, FREE or MIDDLE.

* CORE   never changed by the loop (security, approvals, the gate itself,
         the desktop shell, CI, dependency files, tests outside tests/auto).
* FREE   small leaf code the owner has listed as safe; changes still wait
         for the owner's one-click approval until the live copy exists.
* MIDDLE everything else under src/openjarvis; always needs the owner.

The tier comes only from the path. The model cannot choose it, and the owner
file ``<gate>/policy.json`` can move paths to FREE or add CORE patterns but
can never remove a built-in CORE pattern.
"""

from __future__ import annotations

import json
from enum import Enum
from fnmatch import fnmatchcase
from typing import Iterable, Optional

from openjarvis.selfimprove.apply_patch import DEFAULT_DENY, _normalise_path, _Reject
from openjarvis.selfimprove.gate_dir import gate_dir


class Tier(str, Enum):
    CORE = "core"
    FREE = "free"
    MIDDLE = "middle"


BUILTIN_CORE: tuple[str, ...] = tuple(DEFAULT_DENY) + (
    "src/openjarvis/server/origin.py",
    "src/openjarvis/server/app.py",
    "src/openjarvis/security/**",
    "src/openjarvis/core/config.py",
    "src/openjarvis/cli/self_improve_cmd.py",
    "src/openjarvis/cli/report_card_cmd.py",
    "src/openjarvis/evals/report_card.py",
    "src/openjarvis/evals/scorers/tutor_checks.py",
    "src/openjarvis/evals/datasets/tutor_param.py",
    "src/openjarvis/learning/spec_search/**",
    "src/openjarvis/tools/shell_exec.py",
    "src/openjarvis/tools/file_write.py",
    "scripts/**",
    "deploy/**",
    "Cargo.toml",
    "package.json",
    "uv.lock",
)
BUILTIN_FREE: tuple[str, ...] = (
    "src/openjarvis/agents/hybrid/_prices.py",
    "src/openjarvis/workflow/loader.py",
    "src/openjarvis/agents/prompt_loader.py",
    "src/openjarvis/analytics/identity.py",
    "src/openjarvis/recipes/composer.py",
    "src/openjarvis/engine/_async_loop.py",
    "src/openjarvis/evals/backends/_commit_util.py",
    "src/openjarvis/evals/backends/_endpoint_util.py",
    "src/openjarvis/server/tutor_settings.py",
    "tests/auto/test_*.py",
    "ROADMAP.md",
)


def _match(path: str, patterns: Iterable[str]) -> Optional[str]:
    low = path.lower()
    for pat in patterns:
        p = pat.lower()
        if fnmatchcase(low, p) or fnmatchcase(low.rsplit("/", 1)[-1], p):
            return pat
        if p.endswith("/**") and low.startswith(p[:-2]):
            return pat
    return None


def load_policy() -> dict:
    try:
        data = json.loads((gate_dir() / "policy.json").read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _strs(value) -> list[str]:
    if not isinstance(value, list):
        return []
    return [v for v in value if isinstance(v, str) and 0 < len(v) < 200]


def tier_of(path: str, policy: Optional[dict] = None) -> Tier:
    """Tier of a repo-relative path. Unsafe or odd paths are CORE."""
    try:
        norm = _normalise_path(path)
    except _Reject:
        return Tier.CORE
    if fnmatchcase(norm, "tests/auto/test_*.py") and norm.count("/") == 2:
        return Tier.FREE  # the one place under tests/ Jarvis may write
    pol = load_policy() if policy is None else policy
    core = BUILTIN_CORE + tuple(_strs(pol.get("core")))
    if _match(norm, core):
        return Tier.CORE
    free = BUILTIN_FREE + tuple(_strs(pol.get("free")))
    if _match(norm, free):
        return Tier.FREE
    if norm.startswith(("src/openjarvis/", "tests/")):
        return Tier.MIDDLE
    return Tier.CORE


def highest_tier(paths: Iterable[str], policy: Optional[dict] = None) -> Tier:
    order = {Tier.FREE: 0, Tier.MIDDLE: 1, Tier.CORE: 2}
    tiers = [tier_of(p, policy) for p in paths] or [Tier.CORE]
    return max(tiers, key=order.__getitem__)


def describe(tier: Tier) -> str:
    return {
        Tier.CORE: "protected: Jarvis never changes it on its own",
        Tier.FREE: "small leaf code: changes wait for one click from you",
        Tier.MIDDLE: "everything else: always needs your approval",
    }[tier]


__all__ = ["Tier", "tier_of", "highest_tier", "describe"]
