"""A small private folder with the test tools (pytest, pytest-cov, ...).

The desktop app runs ``uv sync`` on every launch, which removes development
packages from the shared virtualenv. The gate therefore keeps its own copy of
the few test tools and puts it on ``PYTHONPATH`` inside the sandbox, after
the code under test.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

TOOLS = ("pytest>=8", "pytest-asyncio>=0.24", "pytest-cov>=5")


def tools_dir() -> Path:
    env = os.environ.get("JARVIS_TEST_TOOLS_DIR", "").strip()
    if env:
        return Path(env).expanduser()
    ver = f"py{sys.version_info.major}.{sys.version_info.minor}"
    return Path.home() / "Library" / "Caches" / "openjarvis-test-tools" / ver


def _has_tools(path: Path) -> bool:
    return (path / "pytest").is_dir() and (path / "pytest_cov").is_dir()


def ensure_tools() -> Path:
    path = tools_dir()
    if _has_tools(path):
        return path
    uv = shutil.which("uv") or next(
        (
            p
            for p in ("/opt/homebrew/bin/uv", str(Path.home() / ".local/bin/uv"))
            if Path(p).exists()
        ),
        None,
    )
    if not uv:
        raise RuntimeError("uv is needed to install the test tools for the gate.")
    path.mkdir(parents=True, exist_ok=True)
    proc = subprocess.run(
        [
            uv,
            "pip",
            "install",
            "--quiet",
            "--python",
            sys.executable,
            "--target",
            str(path),
            *TOOLS,
        ],
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
        timeout=600,
    )
    if proc.returncode != 0 or not _has_tools(path):
        raise RuntimeError(
            "Could not install the test tools: " + proc.stderr.strip()[-300:]
        )
    return path
