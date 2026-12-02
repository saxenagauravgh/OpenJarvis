"""Export a clean copy of a git ref (no ``.git``) for the gate to test.

Nothing here touches the live working tree or index; it only reads git objects.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Optional

SNAP_PREFIX = "jarvis-snap-"


class SnapshotError(RuntimeError):
    """The snapshot could not be made safely."""


def _git(repo: Path, *args: str) -> str:
    proc = subprocess.run(
        ["git", "-C", str(repo), *args],
        capture_output=True,
        text=True,
        stdin=subprocess.DEVNULL,
    )
    if proc.returncode != 0:
        raise SnapshotError(f"git {args[0]} failed: {proc.stderr.strip()[:200]}")
    return proc.stdout.strip()


def tree_hash(repo: Path, ref: str = "HEAD") -> str:
    return _git(Path(repo), "rev-parse", f"{ref}^{{tree}}")


def _check_symlinks(root: Path) -> None:
    real_root = root.resolve()
    for dirpath, dirnames, filenames in os.walk(root, followlinks=False):
        for name in dirnames + filenames:
            p = Path(dirpath) / name
            if not p.is_symlink():
                continue
            target = os.readlink(p)
            resolved = (p.parent / target).resolve()
            if os.path.isabs(target) or not resolved.is_relative_to(real_root):
                raise SnapshotError(
                    f"The snapshot has a link that points outside it: "
                    f"{p.relative_to(root)}"
                )


def export_snapshot(repo: Path, dest: Optional[Path] = None, ref: str = "HEAD") -> Path:
    repo = Path(repo)
    made_here = dest is None
    if made_here:
        dest = Path(tempfile.mkdtemp(prefix=SNAP_PREFIX))
        os.chmod(dest, 0o700)
    else:
        dest = Path(dest)
        if dest.exists() and (not dest.is_dir() or any(dest.iterdir())):
            raise SnapshotError(f"{dest} exists and is not empty.")
        dest.mkdir(mode=0o700, parents=True, exist_ok=True)
    try:
        archive = subprocess.Popen(
            ["git", "-C", str(repo), "archive", "--format=tar", ref],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            stdin=subprocess.DEVNULL,
        )
        extract = subprocess.run(
            ["tar", "-x", "-f", "-", "-C", str(dest)],
            stdin=archive.stdout,
            capture_output=True,
        )
        assert archive.stdout is not None
        archive.stdout.close()
        err = archive.stderr.read() if archive.stderr else b""
        if archive.stderr:
            archive.stderr.close()
        if archive.wait() != 0 or extract.returncode != 0:
            raise SnapshotError(
                "Could not export the snapshot: "
                + (err or extract.stderr).decode("utf-8", "replace")[:200]
            )
        _check_symlinks(dest)
    except BaseException:
        if made_here:
            shutil.rmtree(dest, ignore_errors=True)
        else:
            cleanup_snapshot(dest, _force=True)
        raise
    return dest


def cleanup_snapshot(path: Path, *, _force: bool = False) -> bool:
    """Remove a snapshot made by :func:`export_snapshot`; refuse anything else."""
    p = Path(path)
    if not _force and not p.name.startswith(SNAP_PREFIX):
        return False
    if p.is_symlink() or not p.is_dir() or p == Path(p.anchor):
        return False
    shutil.rmtree(p, ignore_errors=True)
    return True
