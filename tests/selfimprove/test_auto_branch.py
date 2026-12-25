import subprocess

import pytest

from openjarvis.selfimprove.auto_branch import AUTO_BRANCH, add_auto_tests, auto_files
from openjarvis.selfimprove.promote import PromoteError


def git(repo, *args):
    return subprocess.run(
        ["git", "-C", str(repo), *args], check=True, capture_output=True, text=True
    ).stdout.strip()


@pytest.fixture
def repo(tmp_path):
    r = tmp_path / "r"
    r.mkdir()
    git(r, "init", "-q")
    git(r, "config", "user.name", "Tester")
    git(r, "config", "user.email", "t@example.com")
    (r / "a.txt").write_text("a\n")
    git(r, "add", "-A")
    git(r, "commit", "-q", "-m", "init")
    return r


def state(r):
    return (
        git(r, "rev-parse", "HEAD"),
        git(r, "symbolic-ref", "HEAD"),
        git(r, "status", "--porcelain"),
    )


def test_creates_then_appends_without_touching_checkout(repo):
    before = state(repo)
    c1 = add_auto_tests(
        repo, {"tests/auto/test_a.py": "def test_a():\n    pass\n"}, "m1"
    )
    c2 = add_auto_tests(
        repo, {"tests/auto/test_b.py": "def test_b():\n    pass\n"}, "m2"
    )
    assert state(repo) == before
    assert git(repo, "rev-parse", f"{c2}^") == c1
    assert auto_files(repo) == ["tests/auto/test_a.py", "tests/auto/test_b.py"]
    assert git(repo, "rev-parse", AUTO_BRANCH) == c2


@pytest.mark.parametrize(
    "path",
    ["src/x.py", "tests/auto/conftest.py", "tests/auto/../x.py", "tests/test_a.py"],
)
def test_refuses_non_auto_paths(repo, path):
    with pytest.raises(PromoteError):
        add_auto_tests(repo, {path: "x"}, "m")


def test_refuses_existing_file_and_other_branch(repo):
    add_auto_tests(repo, {"tests/auto/test_a.py": "x\n"}, "m")
    with pytest.raises(PromoteError):
        add_auto_tests(repo, {"tests/auto/test_a.py": "y\n"}, "m")
    with pytest.raises(PromoteError):
        add_auto_tests(repo, {"tests/auto/test_c.py": "y\n"}, "m", branch="main")


def test_no_branch_means_no_files(repo):
    assert auto_files(repo) == []


def test_a_repository_without_a_git_name_works_too(repo, monkeypatch):
    git(repo, "config", "--unset", "user.name")
    git(repo, "config", "--unset", "user.email")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", "/dev/null")
    monkeypatch.setenv("GIT_CONFIG_NOSYSTEM", "1")
    commit = add_auto_tests(repo, {"tests/auto/test_x.py": "X = 1\n"}, "msg")
    assert git(repo, "log", "-1", "--format=%an <%ae>", commit) == (
        "Jarvis <jarvis@localhost>"
    )
