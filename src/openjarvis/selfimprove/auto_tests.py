"""Static checks for a test file that Jarvis wrote by itself.

A test file is code that will run later, so it is treated as hostile until
it passes this allowlist. Only a small, boring subset of Python is accepted:

* imports: ``pytest``, a few pure standard modules (no file, process,
  network or reflection access), and ``from <module under test> import
  <names>`` where every name is defined in that module (not something the
  module itself imported, such as ``os``);
* top level: a docstring, those imports, UPPER_CASE constants, ``test_*``
  functions and ``@pytest.fixture`` functions;
* ``pytest.<x>`` only for raises, approx, mark.parametrize, mark.asyncio,
  fixture, param and warns (no skip, xfail, fail or importorskip);
* no classes, lambdas, nested functions, annotations, defaults, dunder or
  private names, strings containing ``__``, absolute/home/parent paths, or
  file, process and reflection helpers.

Inside the sandbox this is a second layer; outside it (if the owner ever runs
``tests/auto`` directly) it is the only layer, so it errs on refusing.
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

# Pure modules only: nothing that opens files, runs processes, reaches the
# network, imports by name, or hands out arbitrary attribute access.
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
        "collections",
        "dataclasses",
        "enum",
        "typing",
        "string",
        "statistics",
        "copy",
        "textwrap",
    }
)
PYTEST_ATTRS = frozenset(
    {
        ("raises",),
        ("approx",),
        ("fixture",),
        ("param",),
        ("warns",),
        ("mark",),
        ("mark", "parametrize"),
        ("mark", "asyncio"),
    }
)
ALLOWED_FIXTURES = frozenset({"tmp_path", "monkeypatch", "capsys", "caplog"})
_FORBIDDEN_NAMES = frozenset(
    {
        "eval",
        "exec",
        "compile",
        "open",
        "input",
        "globals",
        "locals",
        "vars",
        "dir",
        "getattr",
        "setattr",
        "delattr",
        "hasattr",
        "breakpoint",
        "exit",
        "quit",
        "memoryview",
        "type",
        "object",
        "super",
        "classmethod",
        "staticmethod",
        "property",
        "print",
    }
)
# Attributes that reach files outside tmp_path, processes, or the environment.
_FORBIDDEN_ATTRS = frozenset(
    {
        "system",
        "popen",
        "Popen",
        "run",
        "call",
        "check_call",
        "check_output",
        "spawn",
        "posix_spawn",
        "fork",
        "kill",
        "killpg",
        "unlink",
        "rmtree",
        "remove",
        "rmdir",
        "rename",
        "replace",
        "chmod",
        "chown",
        "symlink_to",
        "hardlink_to",
        "setenv",
        "putenv",
        "syspath_prepend",
        "chdir",
        "home",
        "cwd",
        "expanduser",
        "resolve",
        "absolute",
        "parent",
        "parents",
        "anchor",
        "root",
        "drive",
        "with_name",
        "with_stem",
        "joinpath",
        "readlink",
        "iterdir",
        "glob",
        "rglob",
        "walk",
        "open",
        "load_module",
        "exec_module",
        "f_globals",
        "f_back",
        "gi_frame",
        "cr_frame",
        "tb_frame",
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


def _attr_chain(node: ast.AST) -> tuple[str, ...] | None:
    parts: list[str] = []
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if not isinstance(node, ast.Name):
        return None
    parts.append(node.id)
    return tuple(reversed(parts))


def _is_pytest(node: ast.AST, *names: str) -> bool:
    return _attr_chain(node) == ("pytest", *names)


def _literal(node: ast.AST) -> bool:
    try:
        ast.literal_eval(node)
        return True
    except (ValueError, TypeError, SyntaxError, MemoryError, RecursionError):
        return False


def module_definitions(source: str) -> tuple[set[str], set[str]]:
    """(names the module defines itself, names it got by importing)."""
    defined: set[str] = set()
    imported: set[str] = set()
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return defined, imported
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            defined.add(node.name)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            for a in node.names:
                imported.add((a.asname or a.name).split(".")[0])
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for t in targets:
                for n in ast.walk(t):
                    if isinstance(n, ast.Name):
                        defined.add(n.id)
    return defined - imported, imported


def _check_decorator(dec: ast.AST) -> str | None:
    if _is_pytest(dec, "fixture") or _is_pytest(dec, "mark", "asyncio"):
        return None
    if isinstance(dec, ast.Call):
        if _is_pytest(dec.func, "fixture"):
            if dec.args or not all(_literal(k.value) for k in dec.keywords):
                return "pytest.fixture() may only take literal keyword arguments"
            return None
        if _is_pytest(dec.func, "mark", "parametrize"):
            if not all(_literal(a) for a in dec.args) or not all(
                _literal(k.value) for k in dec.keywords
            ):
                return "parametrize arguments must be plain literal values"
            return None
    return f"decorator not allowed: {ast.unparse(dec)[:60]}"


class _Checker(ast.NodeVisitor):
    def __init__(self) -> None:
        self.reasons: list[str] = []

    def _bad(self, node: ast.AST, why: str) -> None:
        self.reasons.append(f"line {getattr(node, 'lineno', '?')}: {why}")

    def visit_Name(self, node: ast.Name) -> None:
        if node.id in _FORBIDDEN_NAMES:
            self._bad(node, f"'{node.id}' is not allowed in tests")
        if node.id.startswith("__"):
            self._bad(node, f"dunder name '{node.id}' is not allowed")
        self.generic_visit(node)

    def visit_Attribute(self, node: ast.Attribute) -> None:
        if node.attr.startswith("_"):
            self._bad(node, f"private or dunder attribute '{node.attr}'")
        if node.attr in _FORBIDDEN_ATTRS:
            self._bad(node, f"'.{node.attr}' is not allowed in tests")
        chain = _attr_chain(node)
        if chain and chain[0] == "pytest" and chain[1:] not in PYTEST_ATTRS:
            self._bad(node, f"pytest.{'.'.join(chain[1:])} is not allowed")
        if chain and chain[0] == "pytest":
            return  # do not re-check the inner pytest.mark part
        self.generic_visit(node)

    def visit_Constant(self, node: ast.Constant) -> None:
        if isinstance(node.value, str):
            v = node.value
            if any(c in _BAD_CHARS for c in v):
                self._bad(node, "hidden zero-width or bidi characters")
            if "__" in v:
                self._bad(node, "strings containing '__' are not allowed")
            if v.startswith(("/", "~")) or "../" in v or v == "..":
                self._bad(node, "absolute, home or parent paths are not allowed")
        elif isinstance(node.value, bytes):
            self._bad(node, "bytes literals are not allowed")

    def visit_arg(self, node: ast.arg) -> None:
        if node.annotation is not None:
            self._bad(node, "annotations are not allowed in auto tests")

    def visit_Import(self, node):  # noqa: N802
        self._bad(node, "imports must be at the top of the file")

    visit_ImportFrom = visit_Import

    def visit_Global(self, node):  # noqa: N802
        self._bad(node, "'global' is not allowed")

    def visit_Nonlocal(self, node):  # noqa: N802
        self._bad(node, "'nonlocal' is not allowed")

    def visit_ClassDef(self, node):  # noqa: N802
        self._bad(node, "classes are not allowed in auto tests")

    def visit_AnnAssign(self, node):  # noqa: N802
        self._bad(node, "annotations are not allowed in auto tests")

    def visit_Lambda(self, node):  # noqa: N802
        self._bad(node, "lambda is not allowed in auto tests")

    def visit_FunctionDef(self, node):  # noqa: N802
        self._bad(node, "nested functions are not allowed in auto tests")

    visit_AsyncFunctionDef = visit_FunctionDef


def check_test_source(
    source: str,
    target_module: str,
    rel_path: str,
    target_source: str | None = None,
) -> TestFileCheck:
    """Check one auto-written test file. ``ok`` is True only if every rule holds.

    *target_source* (the module's code) lets the checker refuse importing
    names the module merely re-exports, such as ``os`` or ``subprocess``.
    """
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

    if target_source is not None:
        defined, reexported = module_definitions(target_source)
    else:
        defined, reexported = None, set()
    imported_target = False
    checker = _Checker()
    for idx, node in enumerate(tree.body):
        line = getattr(node, "lineno", "?")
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
                    r.append(
                        f"line {line}: use 'from {target_module} import <names>' "
                        "instead of importing the whole module"
                    )
                elif alias.asname or not (
                    alias.name == "pytest" or alias.name in SAFE_STDLIB
                ):
                    r.append(f"line {line}: import of {alias.name} is not allowed")
            continue
        if isinstance(node, ast.ImportFrom):
            mod = node.module or ""
            if node.level:
                r.append(f"line {line}: relative imports are not allowed")
            elif mod == target_module:
                imported_target = True
                for a in node.names:
                    if a.name == "*":
                        r.append(f"line {line}: 'import *' is not allowed")
                    elif a.name.startswith("__"):
                        r.append(f"line {line}: importing {a.name} is not allowed")
                    elif a.name in reexported:
                        r.append(
                            f"line {line}: {a.name} is imported by the module, "
                            "not defined in it"
                        )
                    elif defined is not None and a.name not in defined:
                        r.append(
                            f"line {line}: {a.name} is not defined in {target_module}"
                        )
            elif mod == "__future__":
                if any(a.name != "annotations" for a in node.names):
                    r.append(f"line {line}: only 'annotations' from __future__")
            elif mod not in SAFE_STDLIB:
                r.append(f"line {line}: import from {mod} is not allowed")
            for a in node.names:
                if a.asname and a.asname != a.name:
                    r.append(f"line {line}: renaming imports is not allowed")
            continue
        if isinstance(node, ast.Assign):
            if not _literal(node.value):
                r.append(f"line {line}: top-level values must be plain constants")
            for t in node.targets:
                if not isinstance(t, ast.Name) or not re.fullmatch(
                    r"[A-Z][A-Z0-9_]*", t.id
                ):
                    r.append(f"line {line}: top-level names must be UPPER_CASE")
            checker.visit(node.value)
            continue
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            is_fixture = any(
                _is_pytest(d, "fixture")
                or (isinstance(d, ast.Call) and _is_pytest(d.func, "fixture"))
                for d in node.decorator_list
            )
            if not (node.name.startswith("test_") or is_fixture):
                r.append(
                    f"line {line}: function {node.name} must be a test_* "
                    "function or a pytest fixture"
                )
            if node.name.startswith(("pytest_", "_")) or node.name in ALLOWED_FIXTURES:
                r.append(f"line {line}: the name {node.name} is not allowed")
            if node.returns is not None:
                r.append(f"line {line}: annotations are not allowed in auto tests")
            for d in node.decorator_list:
                why = _check_decorator(d)
                if why:
                    r.append(f"line {line}: {why}")
                checker.visit(d)
            a = node.args
            if a.vararg or a.kwarg:
                r.append(f"line {line}: *args/**kwargs are not allowed")
            if a.defaults or any(d is not None for d in a.kw_defaults):
                r.append(f"line {line}: argument defaults are not allowed")
            for arg in a.posonlyargs + a.args + a.kwonlyargs:
                checker.visit(arg)
            for stmt in node.body:
                checker.visit(stmt)
            if node.name.startswith("test_"):
                res.test_names.append(node.name)
            continue
        r.append(
            f"line {line}: top-level {type(node).__name__} is not allowed "
            "(no module-level code)"
        )
    r.extend(checker.reasons)
    if not imported_target:
        r.append(f"the test must use 'from {target_module} import <names>'")
    if len(res.test_names) < MIN_TESTS:
        r.append("the file has no test_* functions")
    if len(res.test_names) > MAX_TESTS:
        r.append(f"too many tests ({len(res.test_names)} > {MAX_TESTS})")
    if len(set(res.test_names)) != len(res.test_names):
        r.append("two tests have the same name")
    res.ok = not r
    return res
