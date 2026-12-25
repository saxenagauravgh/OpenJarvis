# ruff: noqa: E501
"""Safe, pure-Python unified-diff validator/applier for tier-0 knowledge notes.

The proposer's diff is hostile data. Nothing here shells out to ``patch`` or
``git``. All new contents are computed in memory and verified before any write.
"""

from __future__ import annotations

import hashlib
import os
import re
import stat
import tempfile
import unicodedata
from dataclasses import dataclass, field
from fnmatch import fnmatchcase
from pathlib import Path
from typing import Sequence

from openjarvis.selfimprove.contamination import has_final_answer_leak, ngram_hits

DEFAULT_ALLOW = ("src/openjarvis/server/knowledge/*.md",)
DEFAULT_DENY = (
    "src/openjarvis/server/auth_middleware.py",
    "src/openjarvis/server/origin.py",
    "src/openjarvis/server/approval_routes.py",
    "src/openjarvis/agents/_policy.py",
    "src/openjarvis/server/assistants.py",
    "src/openjarvis/server/tutor_attachments.py",
    "src/openjarvis/server/attachments.py",
    "frontend/src-tauri/**",
    ".github/**",
    "tests/**",
    "pyproject.toml",
    "*.lock",
    "uv.lock",
    "Cargo.lock",
    "src/openjarvis/learning/spec_search/plan/risk_tier.py",
    "src/openjarvis/selfimprove/**",
    "~*",
)

MAX_ADDED_LINES = 200
MAX_REMOVED_FRACTION = 0.6
MAX_OFFSET = 20

_FORBIDDEN_PREFIXES = (
    "old mode",
    "new mode",
    "rename from",
    "rename to",
    "copy from",
    "copy to",
    "similarity index",
    "dissimilarity index",
    "GIT binary patch",
    "Binary files",
    "new file mode",
    "deleted file mode",
)
_BAD_CHARS = set("‪‫‬‭‮⁦⁧⁨⁩​⁠﻿")
_HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")


@dataclass
class PatchResult:
    ok: bool
    reasons: list[str] = field(default_factory=list)
    files_changed: list[str] = field(default_factory=list)
    before_hashes: dict[str, str] = field(default_factory=dict)
    after_hashes: dict[str, str] = field(default_factory=dict)
    diff_bytes: int = 0


class _Reject(Exception):
    pass


@dataclass
class _Hunk:
    old_start: int
    old_count: int
    new_count: int
    lines: list[tuple[str, str]]  # (kind, text) kind in ' ', '+', '-'
    nonl_after: list[int]  # indexes into lines followed by "\ No newline"


@dataclass
class _FileDiff:
    path: str
    hunks: list[_Hunk] = field(default_factory=list)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _normalise_path(raw: str) -> str:
    if raw == "" or "\x00" in raw:
        raise _Reject(f"empty or NUL path: {raw!r}")
    if "\\" in raw:
        raise _Reject(f"backslash in path: {raw!r}")
    if raw.startswith(("/", "~")) or re.match(r"^[A-Za-z]:", raw):
        raise _Reject(f"absolute or home path: {raw!r}")
    if unicodedata.normalize("NFKC", raw) != raw or not raw.isascii():
        raise _Reject(f"non-ASCII or look-alike characters in path: {raw!r}")
    if any(ord(c) < 32 or ord(c) == 127 for c in raw):
        raise _Reject(f"control characters in path: {raw!r}")
    parts = raw.split("/")
    for p in parts:
        if p in ("", ".", ".."):
            raise _Reject(f"path traversal or empty component: {raw!r}")
        if p.endswith((".", " ")):
            raise _Reject(f"trailing dot or space in path component: {raw!r}")
        low = p.lower()
        if low.startswith(".git") or low == "hooks":
            raise _Reject(f"git or hooks path component not allowed: {raw!r}")
    return "/".join(parts)


def _matches_allow(path: str, patterns: Sequence[str]) -> bool:
    for pat in patterns:
        if fnmatchcase(path, pat) and path.count("/") == pat.count("/"):
            return True
    return False


def _matches_deny(path: str, patterns: Sequence[str]) -> str | None:
    low = path.lower()
    for pat in patterns:
        p = pat.lower()
        if fnmatchcase(low, p) or fnmatchcase(os.path.basename(low), p):
            return pat
        if p.endswith("/**") and low.startswith(p[:-2]):
            return pat
    return None


def _strip_header_path(token: str) -> str:
    token = token.split("\t", 1)[0].rstrip()
    if token == "/dev/null":
        raise _Reject("new-file or delete-file diffs are not allowed")
    if token.startswith('"'):
        raise _Reject("quoted paths are not allowed")
    if token.startswith(("a/", "b/")):
        token = token[2:]
    return token


def _parse(diff_text: str) -> list[_FileDiff]:
    lines = diff_text.replace("\r\n", "\n").split("\n")
    while lines and lines[-1] == "":
        lines.pop()
    files: list[_FileDiff] = []
    seen: set[str] = set()
    i = 0
    cur: _FileDiff | None = None
    old_path: str | None = None
    while i < len(lines):
        line = lines[i]
        for pref in _FORBIDDEN_PREFIXES:
            if line.startswith(pref):
                raise _Reject(f"unsupported diff line ({pref}): {line[:60]!r}")
        if line.startswith("--- "):
            if i + 1 >= len(lines) or not lines[i + 1].startswith("+++ "):
                raise _Reject("'---' header without '+++' header")
            old_path = _strip_header_path(line[4:])
            new_path = _strip_header_path(lines[i + 1][4:])
            if old_path != new_path:
                raise _Reject(f"rename not allowed: {old_path} -> {new_path}")
            path = _normalise_path(new_path)
            if path in seen:
                raise _Reject(f"file appears twice in diff: {path}")
            seen.add(path)
            cur = _FileDiff(path)
            files.append(cur)
            i += 2
            continue
        if line.startswith("@@"):
            if cur is None:
                raise _Reject("hunk without a file header")
            m = _HUNK_RE.match(line)
            if not m:
                raise _Reject(f"malformed hunk header: {line[:80]!r}")
            oc = int(m.group(2)) if m.group(2) is not None else 1
            nc = int(m.group(4)) if m.group(4) is not None else 1
            hunk = _Hunk(int(m.group(1)), oc, nc, [], [])
            i += 1
            o = n = 0
            while i < len(lines) and (o < oc or n < nc or lines[i].startswith("\\")):
                body = lines[i]
                if body.startswith("\\"):
                    if not hunk.lines:
                        raise _Reject("stray 'No newline' marker")
                    hunk.nonl_after.append(len(hunk.lines) - 1)
                elif body.startswith("+"):
                    hunk.lines.append(("+", body[1:]))
                    n += 1
                elif body.startswith("-"):
                    hunk.lines.append(("-", body[1:]))
                    o += 1
                elif body.startswith(" ") or body == "":
                    hunk.lines.append((" ", body[1:]))
                    o += 1
                    n += 1
                else:
                    raise _Reject(f"unexpected line inside hunk: {body[:60]!r}")
                i += 1
            if o != oc or n != nc:
                raise _Reject("hunk line counts do not match its header")
            cur.hunks.append(hunk)
            continue
        if line.startswith("diff --git ") or line.startswith("index "):
            cur = None if line.startswith("diff --git ") else cur
            i += 1
            continue
        raise _Reject(f"unexpected line outside a hunk: {line[:60]!r}")
    if not files:
        raise _Reject("no file headers found in diff")
    for f in files:
        if not f.hunks:
            raise _Reject(f"no hunks for {f.path}")
    return files


def _check_fs(root: Path, rel: str) -> Path:
    cur = root
    parts = rel.split("/")
    for idx, p in enumerate(parts):
        cur = cur / p
        try:
            st = os.lstat(cur)
        except FileNotFoundError:
            raise _Reject(f"target does not exist (new files not allowed): {rel}")
        if stat.S_ISLNK(st.st_mode):
            raise _Reject(f"symlink in path: {rel}")
        if idx < len(parts) - 1:
            if not stat.S_ISDIR(st.st_mode):
                raise _Reject(f"parent is not a directory: {rel}")
        else:
            if not stat.S_ISREG(st.st_mode):
                raise _Reject(f"not a regular file: {rel}")
            if st.st_nlink > 1:
                raise _Reject(f"hardlinked file not allowed: {rel}")
    return cur


def _apply_hunks(old_text: str, fd: _FileDiff) -> tuple[str, int, int]:
    eol = "\r\n" if "\r\n" in old_text else "\n"
    ends_nl = old_text.endswith("\n")
    body = old_text[:-1] if ends_nl else old_text
    if old_text == "":
        flines: list[str] = []
    else:
        flines = [x[:-1] if x.endswith("\r") else x for x in body.split("\n")]
    out: list[str] = []
    pos = 0  # next unconsumed index in flines
    added = removed = 0
    new_ends_nl = ends_nl
    for h in fd.hunks:
        old_seq = [t for k, t in h.lines if k in " -"]
        want = max(h.old_start - 1, 0) if h.old_count else h.old_start
        found = None
        for off in sorted(range(-MAX_OFFSET, MAX_OFFSET + 1), key=abs):
            s = want + off
            if s < pos or s + len(old_seq) > len(flines):
                continue
            if flines[s : s + len(old_seq)] == old_seq:
                found = s
                break
        if found is None:
            raise _Reject(f"{fd.path}: hunk context does not match the file")
        out.extend(flines[pos:found])
        for idx, (k, t) in enumerate(h.lines):
            if k == "+":
                out.append(t)
                added += 1
            elif k == "-":
                removed += 1
            else:
                out.append(t)
        pos = found + len(old_seq)
        if pos == len(flines) and h.lines:
            idxs = [i for i, (k, _) in enumerate(h.lines) if k != "-"]
            if idxs:
                li = idxs[-1]
                if li in h.nonl_after:
                    new_ends_nl = False
                elif h.lines[li][0] == "+":
                    new_ends_nl = True
            else:
                new_ends_nl = True
    out.extend(flines[pos:])
    text = eol.join(out)
    if out and new_ends_nl:
        text += eol
    return text, added, removed


def validate_and_apply(
    diff_text: str,
    root: Path,
    *,
    allow: Sequence[str] = DEFAULT_ALLOW,
    deny: Sequence[str] = DEFAULT_DENY,
    max_diff_bytes: int = 20_000,
    max_files: int = 3,
    eval_texts: Sequence[str] = (),
    answers: Sequence[str] = (),
    max_added_lines: int = MAX_ADDED_LINES,
    dry_run: bool = False,
) -> PatchResult:
    result = PatchResult(ok=False)
    try:
        _run(
            diff_text,
            Path(root),
            result,
            allow,
            deny,
            max_diff_bytes,
            max_files,
            eval_texts,
            answers,
            max_added_lines,
            dry_run,
        )
        result.ok = True
    except _Reject as exc:
        result.ok = False
        result.reasons.append(str(exc))
        result.files_changed = []
        result.after_hashes = {}
    return result


def _run(
    diff_text,
    root,
    result,
    allow,
    deny,
    max_bytes,
    max_files,
    eval_texts,
    answers,
    max_added,
    dry_run,
):
    if not isinstance(diff_text, str) or not diff_text.strip():
        raise _Reject("empty diff")
    raw = diff_text.encode("utf-8", errors="surrogatepass")
    result.diff_bytes = len(raw)
    if len(raw) > max_bytes:
        raise _Reject(f"diff too large: {len(raw)} bytes > {max_bytes}")
    if "\x00" in diff_text:
        raise _Reject("NUL byte in diff")
    files = _parse(diff_text)
    if len(files) > max_files:
        raise _Reject(f"too many files: {len(files)} > {max_files}")
    new_contents: dict[str, bytes] = {}
    paths: dict[str, Path] = {}
    total_added = 0
    added_text: list[str] = []
    for fd in files:
        hit = _matches_deny(fd.path, deny)
        if hit:
            raise _Reject(f"path is on the deny list ({hit}): {fd.path}")
        if not _matches_allow(fd.path, allow):
            raise _Reject(f"path is outside the allowlist: {fd.path}")
        fpath = _check_fs(root, fd.path)
        data = fpath.read_bytes()
        if b"\x00" in data:
            raise _Reject(f"binary file (NUL bytes): {fd.path}")
        try:
            old_text = data.decode("utf-8")
        except UnicodeDecodeError:
            raise _Reject(f"binary file (invalid UTF-8): {fd.path}")
        new_text, added, removed = _apply_hunks(old_text, fd)
        n_old = max(len(old_text.splitlines()), 1)
        if removed / n_old > MAX_REMOVED_FRACTION:
            raise _Reject(f"removes more than 60% of {fd.path}")
        total_added += added
        for h in fd.hunks:
            for k, t in h.lines:
                if k == "+":
                    added_text.append(t)
                    if any(c in _BAD_CHARS for c in t):
                        raise _Reject(
                            f"hidden zero-width or bidi characters in added text: {fd.path}"
                        )
        result.before_hashes[fd.path] = _sha(data)
        new_bytes = new_text.encode("utf-8")
        result.after_hashes[fd.path] = _sha(new_bytes)
        new_contents[fd.path] = new_bytes
        paths[fd.path] = fpath
    if total_added > max_added:
        raise _Reject(f"diff adds too many lines: {total_added} > {max_added}")
    joined = "\n".join(added_text)
    hits = ngram_hits(joined, eval_texts)
    if hits:
        raise _Reject(
            "contamination: added text overlaps eval items: " + " | ".join(hits[:3])
        )
    if has_final_answer_leak(joined, answers):
        raise _Reject("contamination: added text pairs a question with a gold answer")
    changed = [
        p for p in new_contents if result.before_hashes[p] != result.after_hashes[p]
    ]
    if not changed:
        raise _Reject("diff makes no change")
    if dry_run:
        result.files_changed = changed
        return
    _write_atomic(paths, new_contents, result.before_hashes, changed)
    result.files_changed = changed


def _write_atomic(paths, contents, before, changed):
    originals: dict[str, bytes] = {}
    for p in changed:  # re-check nothing moved under us
        cur = paths[p].read_bytes()
        if _sha(cur) != before[p]:
            raise _Reject(f"file changed during validation: {p}")
        originals[p] = cur
    done: list[str] = []
    try:
        for p in changed:
            _replace(paths[p], contents[p])
            done.append(p)
    except OSError as exc:
        for p in done:
            try:
                _replace(paths[p], originals[p])
            except OSError:
                pass
        raise _Reject(f"write failed, rolled back: {exc}")


def _replace(path: Path, data: bytes) -> None:
    fd, tmp = tempfile.mkstemp(dir=path.parent, prefix=".tmp-patch-")
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, stat.S_IMODE(os.stat(path).st_mode))
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise
