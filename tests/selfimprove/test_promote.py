import subprocess
from pathlib import Path

import pytest

from openjarvis.selfimprove import promote as pr

REL = "src/openjarvis/server/knowledge/physics.md"


def git(repo, *args):
    return subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True
    ).stdout.strip()


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "r"
    (r / "src/openjarvis/server/knowledge").mkdir(parents=True)
    git(r, "init", "-q")
    git(r, "config", "user.name", "Tester")
    git(r, "config", "user.email", "t@example.com")
    (r / REL).write_text("old\n")
    (r / "other.txt").write_text("o\n")
    git(r, "add", "-A")
    git(r, "commit", "-q", "-m", "init")
    return r


def snapshot_state(repo):
    return (
        git(repo, "rev-parse", "HEAD"),
        git(repo, "symbolic-ref", "HEAD"),
        git(repo, "status", "--porcelain"),
        git(repo, "ls-files", "-s"),
        (repo / REL).read_text(),
    )


def test_creates_branch_without_touching_checkout(repo):
    (repo / "dirty.txt").write_text("untracked")
    before = snapshot_state(repo)
    commit = pr.create_candidate_branch(
        repo, "selfimprove/note-1", {REL: "new text\n"}, "Improve note"
    )
    assert snapshot_state(repo) == before
    assert git(repo, "rev-parse", "selfimprove/note-1") == commit
    assert git(repo, "show", f"{commit}:{REL}") == "new text"
    assert git(repo, "show", f"{commit}:other.txt") == "o"
    assert git(repo, "rev-parse", f"{commit}^") == before[0]
    assert git(repo, "log", "-1", "--format=%an <%ae>", commit) == (
        "Tester <t@example.com>"
    )
    assert "new text" in pr.branch_diff(repo, "selfimprove/note-1")
    assert not git(repo, "remote")


def test_refuses_bad_paths_names_and_existing(repo):
    with pytest.raises(pr.PromoteError):
        pr.create_candidate_branch(repo, "selfimprove/ok-name", {"other.txt": "x"}, "m")
    with pytest.raises(pr.PromoteError):
        pr.create_candidate_branch(
            repo, "selfimprove/ok-name", {"../evil.md": "x"}, "m"
        )
    with pytest.raises(pr.PromoteError):
        pr.create_candidate_branch(
            repo,
            "selfimprove/ok-name",
            {"src/openjarvis/server/knowledge/.git.md": "x"},
            "m",
        )
    for bad in (
        "main",
        "selfimprove/",
        "selfimprove/Bad",
        "selfimprove/a",
        "x/selfimprove/abc",
    ):
        with pytest.raises(pr.PromoteError):
            pr.create_candidate_branch(repo, bad, {REL: "x"}, "m")
    pr.create_candidate_branch(repo, "selfimprove/dup-1", {REL: "x\n"}, "m")
    with pytest.raises(pr.PromoteError):
        pr.create_candidate_branch(repo, "selfimprove/dup-1", {REL: "y\n"}, "m")
    assert "refs/heads/selfimprove/ok-name" not in git(repo, "show-ref")


def test_rollback_plan_is_text_only(repo):
    commit = pr.create_candidate_branch(repo, "selfimprove/rb-1", {REL: "n\n"}, "m")
    head = git(repo, "rev-parse", "HEAD")
    text = pr.rollback_plan(repo, "selfimprove/rb-1")
    assert f"git revert {commit}" in text and "git branch -D selfimprove/rb-1" in text
    assert head in text and commit in text
    assert git(repo, "rev-parse", "selfimprove/rb-1") == commit


def test_no_index_file_left(repo, tmp_path, monkeypatch):
    seen = []
    real = pr.tempfile.mkstemp
    monkeypatch.setattr(
        pr.tempfile,
        "mkstemp",
        lambda **k: (lambda r: (seen.append(r[1]), r)[1])(real(**k)),
    )
    pr.create_candidate_branch(repo, "selfimprove/idx-1", {REL: "n\n"}, "m")
    assert seen and not Path(seen[0]).exists()
