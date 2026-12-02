# ruff: noqa: E501
import os
import stat
from pathlib import Path

import pytest

from openjarvis.selfimprove.apply_patch import validate_and_apply

REL = "src/openjarvis/server/knowledge/physics.md"
BODY = "".join(f"line {i}\n" for i in range(1, 21))


def mk(root: Path, rel=REL, text=BODY, newline=None) -> Path:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    with open(p, "w", encoding="utf-8", newline=newline) as f:
        f.write(text)
    return p


def diff(rel=REL, body=None):
    body = body or (
        "@@ -9,5 +9,6 @@\n line 9\n line 10\n+added note\n line 11\n line 12\n line 13\n"
    )
    return f"--- a/{rel}\n+++ b/{rel}\n{body}"


def test_good_patch_applies(tmp_path):
    p = mk(tmp_path)
    r = validate_and_apply(diff(), tmp_path)
    assert r.ok, r.reasons
    assert r.files_changed == [REL]
    assert "added note\n" in p.read_text()
    import hashlib

    assert r.after_hashes[REL] == hashlib.sha256(p.read_bytes()).hexdigest()
    assert r.before_hashes[REL] != r.after_hashes[REL]
    assert not [x for x in p.parent.iterdir() if x.name.startswith(".tmp")]


def test_dry_run_writes_nothing(tmp_path):
    p = mk(tmp_path)
    r = validate_and_apply(diff(), tmp_path, dry_run=True)
    assert r.ok and p.read_text() == BODY


def test_offset_allowed_and_context_mismatch_rejected(tmp_path):
    p = mk(tmp_path)
    d = diff(
        body="@@ -4,5 +4,6 @@\n line 9\n line 10\n+x\n line 11\n line 12\n line 13\n"
    )
    assert validate_and_apply(d, tmp_path).ok
    p = mk(tmp_path)
    bad = diff(body="@@ -9,3 +9,4 @@\n line 9\n WRONG\n+x\n line 11\n")
    r = validate_and_apply(bad, tmp_path)
    assert not r.ok and "context" in r.reasons[0]
    assert p.read_text() == BODY
    far = diff(body="@@ -60,3 +60,4 @@\n line 9\n line 10\n+x\n line 11\n")
    assert not validate_and_apply(far, tmp_path).ok


@pytest.mark.parametrize(
    "rel",
    [
        "src/openjarvis/server/auth_middleware.py",
        "tests/test_x.py",
        "pyproject.toml",
        "uv.lock",
        ".github/workflows/ci.yml",
        "frontend/src-tauri/src/lib.rs",
        "src/openjarvis/selfimprove/gate.py",
        "src/openjarvis/server/knowledge/sub/x.md",
        "README.md",
    ],
)
def test_path_policy(tmp_path, rel):
    mk(tmp_path, rel)
    r = validate_and_apply(diff(rel), tmp_path)
    assert not r.ok and (tmp_path / rel).read_text() == BODY


@pytest.mark.parametrize(
    "rel",
    [
        "../x.md",
        "src/openjarvis/server/knowledge/../knowledge/physics.md",
        "/etc/passwd",
        "~/x.md",
        "src\\openjarvis\\server\\knowledge\\physics.md",
        "src/openjarvis/server/knowledge/physics.md.",
        "src/openjarvis/server/knowledge/physics.md ",
        "src/openjarvis/server/knowledge/phys．ics.md",
        "src/openjarvis/server/knowledge/․․/x.md",
        "src/openjarvis/server/.git/config",
        "src/openjarvis/server/knowledge/.gitattributes",
        "src/openjarvis/server/knowledge/hooks",
    ],
)
def test_traversal_and_lookalikes(tmp_path, rel):
    mk(tmp_path)
    r = validate_and_apply(diff(rel), tmp_path, allow=("*",), deny=())
    assert not r.ok


def test_symlink_file_and_parent(tmp_path):
    outside = tmp_path / "outside.md"
    outside.write_text(BODY)
    root = tmp_path / "root"
    kd = root / "src/openjarvis/server/knowledge"
    kd.mkdir(parents=True)
    os.symlink(outside, kd / "physics.md")
    r = validate_and_apply(diff(), root)
    assert not r.ok and "symlink" in r.reasons[0]
    assert outside.read_text() == BODY
    # symlinked parent
    root2 = tmp_path / "root2"
    real = tmp_path / "realdir"
    real.mkdir()
    (real / "physics.md").write_text(BODY)
    (root2 / "src/openjarvis/server").mkdir(parents=True)
    os.symlink(real, root2 / "src/openjarvis/server/knowledge")
    assert not validate_and_apply(diff(), root2).ok


def test_not_regular_and_hardlink(tmp_path):
    p = mk(tmp_path)
    os.link(p, tmp_path / "other")
    assert "hardlink" in validate_and_apply(diff(), tmp_path).reasons[0]
    d = tmp_path / "root/src/openjarvis/server/knowledge/physics.md"
    d.mkdir(parents=True)
    assert not validate_and_apply(diff(), tmp_path / "root").ok


def test_binary_target_and_diff(tmp_path):
    p = mk(tmp_path)
    p.write_bytes(b"line\x00 9\n")
    assert not validate_and_apply(diff(), tmp_path).ok
    p.write_bytes(b"\xff\xfe bad\n")
    assert not validate_and_apply(diff(), tmp_path).ok
    mk(tmp_path)
    assert not validate_and_apply(diff().replace("added note", "a\x00b"), tmp_path).ok


@pytest.mark.parametrize(
    "extra",
    [
        "old mode 100644\nnew mode 100755\n",
        "rename from a\nrename to b\n",
        "copy from a\n",
        "GIT binary patch\nliteral 3\n",
        "Binary files a/x and b/x differ\n",
        "new file mode 100644\n",
    ],
)
def test_forbidden_lines(tmp_path, extra):
    p = mk(tmp_path)
    r = validate_and_apply(f"diff --git a/{REL} b/{REL}\n{extra}" + diff(), tmp_path)
    assert not r.ok and p.read_text() == BODY


def test_new_and_delete_file_rejected(tmp_path):
    mk(tmp_path)
    new = f"--- /dev/null\n+++ b/{REL}\n@@ -0,0 +1,1 @@\n+hi\n"
    dele = f"--- a/{REL}\n+++ /dev/null\n@@ -1,1 +0,0 @@\n-hi\n"
    assert not validate_and_apply(new, tmp_path).ok
    assert not validate_and_apply(dele, tmp_path).ok
    missing = diff("src/openjarvis/server/knowledge/nope.md")
    assert not validate_and_apply(missing, tmp_path).ok


def test_limits(tmp_path):
    mk(tmp_path)
    assert not validate_and_apply(diff(), tmp_path, max_diff_bytes=10).ok
    for n in ("a", "b", "c", "d"):
        mk(tmp_path, f"src/openjarvis/server/knowledge/{n}.md")
    multi = "".join(diff(f"src/openjarvis/server/knowledge/{n}.md") for n in "abcd")
    r = validate_and_apply(multi, tmp_path)
    assert not r.ok and "too many files" in r.reasons[0]
    many = "@@ -9,1 +9,201 @@\n line 9\n" + "".join(f"+n{i}\n" for i in range(200))
    r = validate_and_apply(diff(body=many), tmp_path, max_diff_bytes=10**6)
    assert r.ok  # 200 allowed
    mk(tmp_path)
    many = "@@ -9,1 +9,202 @@\n line 9\n" + "".join(f"+n{i}\n" for i in range(201))
    r = validate_and_apply(diff(body=many), tmp_path, max_diff_bytes=10**6)
    assert not r.ok and "too many lines" in r.reasons[0]


def test_removal_fraction(tmp_path):
    p = mk(tmp_path)
    body = "@@ -1,14 +1,0 @@\n" + "".join(f"-line {i}\n" for i in range(1, 15))
    r = validate_and_apply(diff(body=body), tmp_path)
    assert not r.ok and "60%" in r.reasons[0]
    assert p.read_text() == BODY


def test_hunk_without_header_and_junk(tmp_path):
    mk(tmp_path)
    assert not validate_and_apply("@@ -1,1 +1,1 @@\n-a\n+b\n", tmp_path).ok
    assert not validate_and_apply(diff() + "random trailing text\n", tmp_path).ok
    assert not validate_and_apply("", tmp_path).ok
    bad_counts = diff(body="@@ -9,5 +9,9 @@\n line 9\n+x\n")
    assert not validate_and_apply(bad_counts, tmp_path).ok


def test_crlf_preserved(tmp_path):
    p = mk(tmp_path, text=BODY.replace("\n", "\r\n"), newline="")
    r = validate_and_apply(diff(), tmp_path)
    assert r.ok, r.reasons
    data = p.read_bytes()
    assert b"added note\r\n" in data and data.count(b"\n") == data.count(b"\r\n")


def test_no_newline_at_eof(tmp_path):
    p = mk(tmp_path, text="a\nb\nc")
    body = "@@ -2,2 +2,3 @@\n b\n-c\n\\ No newline at end of file\n+c\n+d\n\\ No newline at end of file\n"
    r = validate_and_apply(diff(body=body), tmp_path)
    assert r.ok, r.reasons
    assert p.read_text() == "a\nb\nc\nd"
    p = mk(tmp_path, text="a\nb\n")
    body = "@@ -1,2 +1,3 @@\n a\n b\n+c\n"
    assert validate_and_apply(diff(body=body), tmp_path).ok
    assert p.read_text() == "a\nb\nc\n"


def test_contamination_rejected(tmp_path):
    p = mk(tmp_path)
    item = "a uniform ring of mass M and radius R rolls without slipping find the speed of centre"
    body = "@@ -9,2 +9,3 @@\n line 9\n+Note a uniform ring of mass M and radius R rolls without slipping find the speed\n line 10\n"
    r = validate_and_apply(diff(body=body), tmp_path, eval_texts=[item])
    assert not r.ok and "contamination" in r.reasons[0]
    assert p.read_text() == BODY
    r = validate_and_apply(diff(body=body), tmp_path)
    assert r.ok


def test_hidden_chars_rejected(tmp_path):
    mk(tmp_path)
    body = "@@ -9,2 +9,3 @@\n line 9\n+hi‮evil\n line 10\n"
    assert not validate_and_apply(diff(body=body), tmp_path).ok


def test_multifile_atomic_nothing_written_on_failure(tmp_path):
    a = mk(tmp_path, "src/openjarvis/server/knowledge/a.md")
    b = mk(tmp_path, "src/openjarvis/server/knowledge/b.md")
    good = diff("src/openjarvis/server/knowledge/a.md")
    bad = diff(
        "src/openjarvis/server/knowledge/b.md", "@@ -9,2 +9,2 @@\n nope\n nope2\n"
    )
    assert not validate_and_apply(good + bad, tmp_path).ok
    assert a.read_text() == BODY and b.read_text() == BODY
    assert stat.S_ISREG(a.stat().st_mode)
