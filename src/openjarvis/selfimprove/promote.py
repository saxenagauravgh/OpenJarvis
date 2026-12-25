"""Turn an accepted patch into a local branch, using git plumbing only.

A temporary index is used, so the live checkout's working tree, index and
current branch are never touched. Nothing is pushed.
"""

from __future__ import annotations

import os
import re
import subprocess
import tempfile
from pathlib import Path
from typing import Dict

from openjarvis.selfimprove.apply_patch import (
    DEFAULT_ALLOW,
    DEFAULT_DENY,
    _matches_allow,
    _matches_deny,
    _normalise_path,
    _Reject,
)

BRANCH_RE = re.compile(r"^selfimprove/[a-z0-9][a-z0-9._-]{2,60}$")


class PromoteError(RuntimeError):
    pass


def _git(repo: Path, *args: str, env=None, input_text=None) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        input=input_text,
        stdin=None if input_text is not None else subprocess.DEVNULL,
        env=env,
    )
    if proc.returncode != 0:
        raise PromoteError(f"git {args[0]} failed: {proc.stderr.strip()[:200]}")
    return proc.stdout.strip()


def _branch_exists(repo: Path, branch: str) -> bool:
    return (
        subprocess.run(
            [
                "git",
                "-C",
                str(repo),
                "show-ref",
                "--verify",
                "--quiet",
                f"refs/heads/{branch}",
            ],
            stdin=subprocess.DEVNULL,
        ).returncode
        == 0
    )


def create_candidate_branch(
    repo: Path,
    branch: str,
    patch_files: Dict[str, str],
    message: str,
    base_ref: str = "HEAD",
    *,
    allow=DEFAULT_ALLOW,
    deny=DEFAULT_DENY,
) -> str:
    """Commit *patch_files* on a new local branch; return the commit hash."""
    repo = Path(repo)
    if not BRANCH_RE.fullmatch(branch):
        raise PromoteError("The branch name must look like selfimprove/<name>.")
    if not patch_files:
        raise PromoteError("There is nothing to commit.")
    clean: Dict[str, str] = {}
    for raw, content in patch_files.items():
        try:
            path = _normalise_path(raw)
        except _Reject as exc:
            raise PromoteError(str(exc)) from None
        if not _matches_allow(path, allow) or _matches_deny(path, deny):
            raise PromoteError(f"{path} is not an allowed knowledge note.")
        if not isinstance(content, str):
            raise PromoteError("File contents must be text.")
        clean[path] = content
    if _branch_exists(repo, branch):
        raise PromoteError(f"The branch {branch} already exists.")
    name = _git(repo, "config", "--default", "", "user.name")
    email = _git(repo, "config", "--default", "", "user.email")
    if not name or not email:
        raise PromoteError("git user.name and user.email must be set.")
    base = _git(repo, "rev-parse", "--verify", f"{base_ref}^{{commit}}")

    fd, index = tempfile.mkstemp(prefix="jarvis-index-")
    os.close(fd)
    os.unlink(index)  # git wants to create it itself
    env = {**os.environ, "GIT_INDEX_FILE": index}
    env.update(
        GIT_AUTHOR_NAME=name,
        GIT_AUTHOR_EMAIL=email,
        GIT_COMMITTER_NAME=name,
        GIT_COMMITTER_EMAIL=email,
    )
    try:
        _git(repo, "read-tree", base, env=env)
        for path, content in clean.items():
            blob = _git(repo, "hash-object", "-w", "--stdin", input_text=content)
            _git(
                repo,
                "update-index",
                "--add",
                "--cacheinfo",
                f"100644,{blob},{path}",
                env=env,
            )
        tree = _git(repo, "write-tree", env=env)
        commit = _git(repo, "commit-tree", tree, "-p", base, "-m", message, env=env)
        # Old value all-zeros: the update fails if the branch appeared meanwhile.
        _git(repo, "update-ref", f"refs/heads/{branch}", commit, "0" * 40)
    finally:
        try:
            os.unlink(index)
        except OSError:
            pass
    return commit


def rollback_plan(repo: Path, branch: str) -> str:
    """Text only: the commands to undo or drop the branch. Nothing is run."""
    repo = Path(repo)
    if not BRANCH_RE.fullmatch(branch):
        raise PromoteError("The branch name must look like selfimprove/<name>.")
    head = _git(repo, "rev-parse", "--verify", f"refs/heads/{branch}^{{commit}}")
    parent = _git(repo, "rev-parse", "--verify", f"{head}^")
    tree_before = _git(repo, "rev-parse", f"{parent}^{{tree}}")
    tree_after = _git(repo, "rev-parse", f"{head}^{{tree}}")
    return "\n".join(
        [
            f"Before: commit {parent} (tree {tree_before})",
            f"After:  commit {head} (tree {tree_after})",
            "If it was merged, undo it with:",
            f"  git revert {head}",
            "To drop the candidate without merging:",
            f"  git branch -D {branch}",
        ]
    )


def branch_diff(repo: Path, branch: str, base_ref: str = "HEAD") -> str:
    if not BRANCH_RE.fullmatch(branch):
        raise PromoteError("The branch name must look like selfimprove/<name>.")
    return _git(
        Path(repo),
        "diff",
        "--no-color",
        "--no-ext-diff",
        f"{base_ref}...refs/heads/{branch}",
    )
