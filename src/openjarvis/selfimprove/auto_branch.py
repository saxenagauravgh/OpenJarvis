"""Add accepted auto tests to the local ``jarvis/auto`` branch.

Git plumbing only, with a temporary index: the owner's working tree, index
and current branch are never touched, and nothing is pushed. The branch
update is a compare-and-swap, so two runs can never overwrite each other.
"""

from __future__ import annotations

import os
import subprocess
import tempfile
from pathlib import Path
from typing import Dict

from openjarvis.selfimprove.auto_tests import NAME_RE
from openjarvis.selfimprove.promote import PromoteError, _git

AUTO_BRANCH = "jarvis/auto"


def _clean_env(**extra: str) -> dict[str, str]:
    """Minimal environment for git: no inherited GIT_DIR, GIT_* or config."""
    env = {
        "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
        "HOME": os.environ.get("HOME", ""),
        "LANG": "C",
        "GIT_CONFIG_NOSYSTEM": "1",
        "GIT_TERMINAL_PROMPT": "0",
    }
    env.update(extra)
    return env


def _tip(repo: Path, branch: str) -> str | None:
    proc = subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "rev-parse",
            "--verify",
            "--quiet",
            f"refs/heads/{branch}^{{commit}}",
        ],
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
    )
    if proc.returncode != 0:
        return None
    return proc.stdout.strip() or None


def _exists_in(repo: Path, commit: str, path: str) -> bool:
    return (
        subprocess.run(
            ["git", "-C", str(repo), "cat-file", "-e", f"{commit}:{path}"],
            capture_output=True,
            stdin=subprocess.DEVNULL,
        ).returncode
        == 0
    )


def auto_files(repo: Path, branch: str = AUTO_BRANCH) -> list[str]:
    tip = _tip(Path(repo), branch)
    if not tip:
        return []
    out = _git(Path(repo), "ls-tree", "-r", "--name-only", tip, "--", "tests/auto")
    return [line for line in out.splitlines() if line]


def read_auto_files(repo: Path, branch: str = AUTO_BRANCH) -> dict[str, str]:
    """The accepted test files with their text."""
    return {
        path: _git(Path(repo), "show", f"refs/heads/{branch}:{path}") + "\n"
        for path in auto_files(repo, branch)
        if NAME_RE.fullmatch(path)
    }


def default_base(repo: Path) -> str:
    """The code to write tests for: the main line, not whatever is checked out."""
    for ref in ("refs/remotes/origin/main", "refs/heads/main"):
        proc = subprocess.run(
            ["git", "-C", str(repo), "rev-parse", "--verify", "--quiet", ref],
            capture_output=True,
            stdin=subprocess.DEVNULL,
        )
        if proc.returncode == 0:
            return ref
    return "HEAD"


def add_auto_tests(
    repo: Path,
    files: Dict[str, str],
    message: str,
    *,
    base_ref: str = "HEAD",
    branch: str = AUTO_BRANCH,
) -> str:
    """Commit new ``tests/auto/test_*.py`` files onto *branch*; return the commit."""
    repo = Path(repo)
    if branch != AUTO_BRANCH:
        raise PromoteError(f"Auto tests only go to {AUTO_BRANCH}.")
    if not files:
        raise PromoteError("There is nothing to commit.")
    for path, content in files.items():
        if not NAME_RE.fullmatch(path):
            raise PromoteError(f"{path} is not an auto-test path.")
        if not isinstance(content, str):
            raise PromoteError("File contents must be text.")
    old = _tip(repo, branch)
    parent = old or _git(repo, "rev-parse", "--verify", f"{base_ref}^{{commit}}")
    for path in files:
        if _exists_in(repo, parent, path):
            raise PromoteError(f"{path} already exists on {branch}.")
    name = _git(repo, "config", "--default", "", "user.name")
    email = _git(repo, "config", "--default", "", "user.email")
    fd, index = tempfile.mkstemp(prefix="jarvis-index-")
    os.close(fd)
    os.unlink(index)
    env = _clean_env(
        GIT_INDEX_FILE=index,
        GIT_AUTHOR_NAME=f"Jarvis (for {name})" if name else "Jarvis",
        GIT_AUTHOR_EMAIL=email or "jarvis@localhost",
        GIT_COMMITTER_NAME=name or "Jarvis",
        GIT_COMMITTER_EMAIL=email or "jarvis@localhost",
    )
    try:
        _git(repo, "read-tree", parent, env=env)
        for path, content in files.items():
            blob = _git(
                repo,
                "hash-object",
                "-w",
                "--stdin",
                input_text=content,
                env=_clean_env(),
            )
            _git(
                repo,
                "update-index",
                "--add",
                "--cacheinfo",
                f"100644,{blob},{path}",
                env=env,
            )
        tree = _git(repo, "write-tree", env=env)
        commit = _git(repo, "commit-tree", tree, "-p", parent, "-m", message, env=env)
        _git(
            repo,
            "update-ref",
            f"refs/heads/{branch}",
            commit,
            old or "0" * 40,
            env=_clean_env(),
        )
    finally:
        try:
            os.unlink(index)
        except OSError:
            pass
    return commit
