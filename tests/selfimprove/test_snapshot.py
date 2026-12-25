import os
import subprocess
from pathlib import Path

import pytest

from openjarvis.selfimprove import snapshot as sn


def run(repo, *args):
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)


def make_repo(path: Path, link_target=None) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    run(path, "init", "-q")
    run(path, "config", "user.name", "T")
    run(path, "config", "user.email", "t@example.com")
    (path / "a.txt").write_text("hello\n")
    (path / "sub").mkdir()
    (path / "sub" / "b.txt").write_text("b\n")
    if link_target:
        os.symlink(link_target, path / "link")
    run(path, "add", "-A")
    run(path, "commit", "-q", "-m", "init")
    return path


def test_export_has_files_no_git_and_mode(tmp_path):
    repo = make_repo(tmp_path / "r", link_target="a.txt")
    (repo / "untracked.txt").write_text("x")
    snap = sn.export_snapshot(repo)
    try:
        assert snap.name.startswith(sn.SNAP_PREFIX)
        assert (snap.stat().st_mode & 0o777) == 0o700
        assert (snap / "a.txt").read_text() == "hello\n"
        assert (snap / "sub" / "b.txt").exists()
        assert not (snap / ".git").exists()
        assert not (snap / "untracked.txt").exists()
        assert (snap / "link").is_symlink()
    finally:
        assert sn.cleanup_snapshot(snap)
    assert not snap.exists()


def test_escaping_symlink_refused_and_cleaned(tmp_path, monkeypatch):
    repo = make_repo(tmp_path / "r", link_target="../../etc/passwd")
    made = []
    real = sn.tempfile.mkdtemp
    monkeypatch.setattr(
        sn.tempfile, "mkdtemp", lambda **k: made.append(real(**k)) or made[-1]
    )
    with pytest.raises(sn.SnapshotError):
        sn.export_snapshot(repo)
    assert made and not Path(made[0]).exists()


def test_absolute_symlink_refused(tmp_path):
    repo = make_repo(tmp_path / "r", link_target="/etc/hosts")
    with pytest.raises(sn.SnapshotError):
        sn.export_snapshot(repo, tmp_path / "out")
    assert not (tmp_path / "out").exists()


def test_refuses_nonempty_dest(tmp_path):
    repo = make_repo(tmp_path / "r")
    dest = tmp_path / "d"
    dest.mkdir()
    (dest / "keep").write_text("1")
    with pytest.raises(sn.SnapshotError):
        sn.export_snapshot(repo, dest)
    assert (dest / "keep").exists()


def test_explicit_empty_dest_and_tree_hash(tmp_path):
    repo = make_repo(tmp_path / "r")
    snap = sn.export_snapshot(repo, tmp_path / "fresh")
    assert (snap / "a.txt").exists()
    h = sn.tree_hash(repo, "HEAD")
    assert len(h) == 40 and h == sn.tree_hash(repo)


def test_cleanup_only_prefixed(tmp_path):
    other = tmp_path / "keepme"
    other.mkdir()
    assert not sn.cleanup_snapshot(other)
    assert other.exists()
