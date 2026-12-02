"""Policy for agents that drive coding tools directly on the host machine."""

from __future__ import annotations

import os

# Agents that run arbitrary commands / edit files on the host outside the
# normal tool-confirmation flow. Blocked for managed agents unless the
# operator opts in with OPENJARVIS_ALLOW_HOST_AGENTS=1.
HOST_EXEC_AGENTS = frozenset({"opencode", "claude_code", "openhands", "mini_swe_agent"})


def host_agent_blocked(agent_type: str | None) -> bool:
    """Whether *agent_type* is a host-executing agent that is not allowed."""
    if (agent_type or "") not in HOST_EXEC_AGENTS:
        return False
    return os.environ.get("OPENJARVIS_ALLOW_HOST_AGENTS", "").strip() != "1"


def host_agent_message(agent_type: str) -> str:
    return (
        f"Agent type '{agent_type}' runs commands directly on this computer and "
        "is disabled. Set OPENJARVIS_ALLOW_HOST_AGENTS=1 to allow it."
    )


__all__ = ["HOST_EXEC_AGENTS", "host_agent_blocked", "host_agent_message"]
