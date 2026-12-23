"""Static checks for a test file that Jarvis wrote by itself.

A test file is code that will later run on the owner's Mac (whenever the owner
or a gate runs it), so it is treated as hostile until it passes this
allowlist. Only a small, boring subset of Python is accepted:

* imports of ``pytest``, ``unittest.mock``, a few harmless standard modules,
  and the module under test (which must be imported);
* top-level docstring, constant assignments, ``test_*`` functions and
  ``@pytest.fixture`` functions;
* decorators ``pytest.fixture``, ``pytest.mark.parametrize`` (literal
  arguments only) and ``pytest.mark.asyncio``;
* no module-level calls, no classes, no dynamic code (``eval``, ``exec``,
  ``__import__``, ``getattr`` with strings, dunder attributes, ``open``).

Anything outside the subset is refused with a plain reason.
"""

from __future__ import annotations

import ast
import re
from dataclasses import dataclass, field

AUTO_DIR = "tests/auto"
NAME_RE = re.compile(r"^tests/auto/test_[a-z0-9_]{1,60}\.py$")
MAX_LINES = 200
MAX_BYTES = 12_000
MIN_TESTS = 1
MAX_TESTS = 40

SAFE_STDLIB = frozenset(
    {
        "math",
        "cmath",
        "re",
        "json",
        "datetime",
        "decimal",
        "fractions",
        "itertools",
        "functools",
        "collections",
        "dataclasses",
        "enum",
        "typing",
        "pathlib",
        "textwrap",
        "string",
        "statistics",
        "copy",
        "operator",
        "asyncio",
        "uuid",
        "base64",
        "hashlib",
        "time",
        "random",
        "unittest.mock",
        "__future__",
    }
)
_FORBIDDEN_NAMES = frozenset(
    {
        "eval",
        "exec",
        "compile",
        "__import__",
        "open",
        "input",
        "globals",
        "locals",
        "vars",
        "getattr",
        "setattr",
        "delattr",
        "breakpoint",
        "exit",
        "quit",
        "memoryview",
        "__builtins__",
        "__loader__",
        "__spec__",
    }
)
_ALLOWED_DUNDERS = frozenset({"__name__", "__doc__", "__class__", "__dict__"})
_FORBIDDEN_ATTRS = frozenset(
    {
        "system",
        "popen",
        "spawn",
        "fork",
        "execv",
        "execve",
        "kill",
        "killpg",
        "unlink",
        "rmtree",
        "remove",
        "rmdir",
        "chmod",
        "chown",
        "symlink_to",
        "hardlink_to",
        "setenv",
        "putenv",
        "syspath_prepend",
        "chdir",
    }
)
_BAD_CHARS = set("‪‫‬‭‮⁦⁧⁨⁩​⁠﻿")


@dataclass
class TestFileCheck:
    ok: bool
    reasons: list[str] = field(default_factory=list)
    test_names: list[str] = field(default_factory=list)


def target_test_path(module: str) -> str:
    """``openjarvis.workflow.loader`` -> ``tests/auto/test_workflow_loader.py``."""
    parts = module.split(".")
    if parts and parts[0] == "openjarvis":
        parts = parts[1:]
    name = "_".join(p.strip("_") for p in parts if p.strip("_")).lower()
    name = re.sub(r"[^a-z0-9_]", "_", name)[:60] or "module"
    return f"{AUTO_DIR}/test_{name}.py"


def _is_pytest_attr(node: ast.AST, *names: str) -> bool:
    """Match ``pytest.<a>.<b>`` exactly."""
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if not isinstance(node, ast.Name):
        return False
    parts.append(node.id)
    return tuple(reversed(parts)) == ("pytest", *names)


def _literal(node: ast.AST) -> bool:
    try:
        ast.literal_eval(node)
        return True
    except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
        return False


def _check_decorator(dec: ast.AST) -> str | None:
    if _is_pytest_attr(dec, "fixture") or _is_pytest_attr(dec, "mark", "asyncio"):
        return None
    if isinstance(dec, ast.Call):
        if _is_pytest_attr(dec.func, "fixture"):
            if dec.args or not all(_literal(k.value) for k in dec.keywords):
                return "pytest.fixture() may only take literal keyword arguments"
            return None
        if _is_pytest_attr(dec.func, "mark", "parametrize"):
            if not all(_literal(a) for a in dec.args) or not all(
                _literal(k.value) for k in dec.keywords
            ):
                return "parametrize arguments must be plain literal values"
            return None
    return f"decorator not allowed: {ast.unparse(dec)[:60]}"


class _BodyChecker(ast.NodeVisitor):
    def __init__(self) -> None:
        self.reasons: list[str] = []

    def _bad(self, node: ast.AST, why: str) -> None:
        line = getattr(node, "lineno", "?")
        self.reasons.append(f"line {line}: {why}")

    def visit_Name(self, node: ast.Name) -> None:
        if node.id in _FORBIDDEN_NAMES:
            self._bad(node, f"'{node.id}' is not allowed in tests")
        self.generic_visit(node)

    def visit_Attribute(self, node: ast.Attribute) -> None:
        if node.attr.startswith("__") and node.attr not in _ALLOWED_DUNDERS:
            self._bad(node, f"dunder attribute '{node.attr}' is not allowed")
        if node.attr in _FORBIDDEN_ATTRS:
            self._bad(node, f"'.{node.attr}' is not allowed in tests")
        self.generic_visit(node)

    def visit_Import(self, node: ast.Import) -> None:
        self._bad(node, "imports must be at the top of the file")

    def visit_ImportFrom(self, node: ast.ImportFrom) -> None:
        self._bad(node, "imports must be at the top of the file")

    def visit_Global(self, node: ast.Global) -> None:
        self._bad(node, "'global' is not allowed")

    def visit_Nonlocal(self, node: ast.Nonlocal) -> None:
        self._bad(node, "'nonlocal' is not allowed")

    def visit_ClassDef(self, node: ast.ClassDef) -> None:
        self._bad(node, "classes are not allowed in auto tests")

    def visit_Constant(self, node: ast.Constant) -> None:
        if isinstance(node.value, str) and any(c in _BAD_CHARS for c in node.value):
            self._bad(node, "hidden zero-width or bidi characters")


def check_test_source(source: str, target_module: str, rel_path: str) -> TestFileCheck:
    """Check one auto-written test file. ``ok`` is True only if every rule holds."""
    res = TestFileCheck(ok=False)
    r = res.reasons
    if not NAME_RE.fullmatch(rel_path):
        r.append(f"the file must be tests/auto/test_<name>.py, not {rel_path!r}")
    if not isinstance(source, str) or not source.strip():
        r.append("the test file is empty")
        return res
    if len(source.encode("utf-8")) > MAX_BYTES:
        r.append(f"the test file is larger than {MAX_BYTES} bytes")
    if source.count("\n") + 1 > MAX_LINES:
        r.append(f"the test file is longer than {MAX_LINES} lines")
    if "\x00" in source or any(c in _BAD_CHARS for c in source):
        r.append("the test file has NUL or hidden zero-width/bidi characters")
    if not target_module.startswith("openjarvis.") or not re.fullmatch(
        r"[a-z_][a-z0-9_.]*", target_module
    ):
        r.append(f"bad module under test: {target_module!r}")
    try:
        tree = ast.parse(source)
    except SyntaxError as exc:
        r.append(f"syntax error: {exc.msg} (line {exc.lineno})")
        return res

    imported_target = False
    checker = _BodyChecker()
    for idx, node in enumerate(tree.body):
        if (
            idx == 0
            and isinstance(node, ast.Expr)
            and isinstance(node.value, ast.Constant)
            and isinstance(node.value.value, str)
        ):
            continue
        if isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == target_module:
                    imported_target = True
                elif not (alias.name == "pytest" or alias.name in SAFE_STDLIB):
                    r.append(
                        f"line {node.lineno}: import of {alias.name} is not allowed"
                    )
            continue
        if isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            if node.level:
                r.append(f"line {node.lineno}: relative imports are not allowed")
            elif mod == target_module:
                imported_target = True
                if any(a.name == "*" for a in node.names):
                    r.append(f"line {node.lineno}: 'import *' is not allowed")
            elif not (mod == "pytest" or mod in SAFE_STDLIB):
                r.append(f"line {node.lineno}: import from {mod} is not allowed")
            for a in node.names:
                if a.name.startswith("__") and a.name != "annotations":
                    r.append(f"line {node.lineno}: importing {a.name} is not allowed")
            continue
        if isinstance(node, (ast.Assign, ast.AnnAssign)):
            value = node.value
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            if value is None or not _literal(value):
                r.append(
                    f"line {node.lineno}: top-level values must be plain constants"
                )
            for t in targets:
                if not isinstance(t, ast.Name) or t.id.startswith("__"):
                    r.append(
                        f"line {node.lineno}: only simple constant names may be set"
                    )
                elif t.id in ("pytestmark", "pytest_plugins", "collect_ignore"):
                    r.append(f"line {node.lineno}: {t.id} is not allowed")
            continue
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            is_fixture = any(
                _is_pytest_attr(d, "fixture")
                or (isinstance(d, ast.Call) and _is_pytest_attr(d.func, "fixture"))
                for d in node.decorator_list
            )
            if not (node.name.startswith("test_") or is_fixture):
                r.append(
                    f"line {node.lineno}: function {node.name} must be a test_* "
                    "function or a pytest fixture"
                )
            if node.name.startswith("pytest_"):
                r.append(f"line {node.lineno}: pytest hooks are not allowed")
            for d in node.decorator_list:
                why = _check_decorator(d)
                if why:
                    r.append(f"line {node.lineno}: {why}")
            for default in node.args.defaults + node.args.kw_defaults:
                if default is not None and not _literal(default):
                    r.append(f"line {node.lineno}: argument defaults must be constants")
            for stmt in node.body:
                checker.visit(stmt)
            if node.name.startswith("test_"):
                res.test_names.append(node.name)
            continue
        r.append(
            f"line {getattr(node, 'lineno', '?')}: top-level "
            f"{type(node).__name__} is not allowed (no module-level code)"
        )
    r.extend(checker.reasons)
    if not imported_target:
        r.append(f"the test must import the module under test ({target_module})")
    if len(res.test_names) < MIN_TESTS:
        r.append("the file has no test_* functions")
    if len(res.test_names) > MAX_TESTS:
        r.append(f"too many tests ({len(res.test_names)} > {MAX_TESTS})")
    if len(set(res.test_names)) != len(res.test_names):
        r.append("two tests have the same name")
    res.ok = not r
    return res
