"""Make small deliberate bugs ("mutants") in a module, for the broken-copy check.

A new test is only worth keeping if it notices when the code is wrong. Each
mutant changes exactly one spot: a comparison, an arithmetic or boolean
operator, a True/False constant, a small number, or a ``return`` value.
Mutants are spread over the file and chosen deterministically.
"""

from __future__ import annotations

import ast
import copy
from dataclasses import dataclass
from typing import Iterator

_CMP_SWAP = {
    ast.Eq: ast.NotEq,
    ast.NotEq: ast.Eq,
    ast.Lt: ast.GtE,
    ast.GtE: ast.Lt,
    ast.Gt: ast.LtE,
    ast.LtE: ast.Gt,
    ast.Is: ast.IsNot,
    ast.IsNot: ast.Is,
    ast.In: ast.NotIn,
    ast.NotIn: ast.In,
}
_BIN_SWAP = {
    ast.Add: ast.Sub,
    ast.Sub: ast.Add,
    ast.Mult: ast.Div,
    ast.Div: ast.Mult,
    ast.FloorDiv: ast.Mult,
    ast.Mod: ast.Mult,
}
_BOOL_SWAP = {ast.And: ast.Or, ast.Or: ast.And}


@dataclass
class Mutant:
    line: int
    description: str
    source: str


def _sites(tree: ast.AST) -> Iterator[tuple[ast.AST, str]]:
    in_func: set[int] = set()
    for fn in ast.walk(tree):
        if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for n in ast.walk(fn):
                in_func.add(id(n))
    for node in ast.walk(tree):
        if id(node) not in in_func:
            continue  # only mutate code inside functions, not imports/constants
        if isinstance(node, ast.Compare) and type(node.ops[0]) in _CMP_SWAP:
            yield node, "cmp"
        elif isinstance(node, ast.BinOp) and type(node.op) in _BIN_SWAP:
            yield node, "bin"
        elif isinstance(node, ast.BoolOp) and type(node.op) in _BOOL_SWAP:
            yield node, "bool"
        elif isinstance(node, ast.Constant) and isinstance(node.value, bool):
            yield node, "boolconst"
        elif (
            isinstance(node, ast.Constant)
            and type(node.value) is int
            and abs(node.value) < 1000
        ):
            yield node, "int"
        elif isinstance(node, ast.Return) and node.value is not None:
            if not (isinstance(node.value, ast.Constant) and node.value.value is None):
                yield node, "return"
        elif isinstance(node, ast.UnaryOp) and isinstance(node.op, ast.Not):
            yield node, "not"


def _apply(tree: ast.Module, index: int) -> tuple[ast.Module, str, int] | None:
    new = copy.deepcopy(tree)
    for i, (node, kind) in enumerate(_sites(new)):
        if i != index:
            continue
        line = getattr(node, "lineno", 0)
        if kind == "cmp":
            old = type(node.ops[0])
            node.ops[0] = _CMP_SWAP[old]()
            desc = f"{old.__name__} -> {_CMP_SWAP[old].__name__}"
        elif kind == "bin":
            old = type(node.op)
            node.op = _BIN_SWAP[old]()
            desc = f"{old.__name__} -> {_BIN_SWAP[old].__name__}"
        elif kind == "bool":
            old = type(node.op)
            node.op = _BOOL_SWAP[old]()
            desc = f"{old.__name__} -> {_BOOL_SWAP[old].__name__}"
        elif kind == "boolconst":
            desc = f"{node.value} -> {not node.value}"
            node.value = not node.value
        elif kind == "int":
            desc = f"{node.value} -> {node.value + 1}"
            node.value = node.value + 1
        elif kind == "return":
            desc = "return value -> None"
            node.value = ast.Constant(value=None)
        else:  # not
            return _replace_not(new, node, line)
        ast.fix_missing_locations(new)
        return new, desc, line
    return None


def _replace_not(tree: ast.Module, target: ast.UnaryOp, line: int):
    class T(ast.NodeTransformer):
        def visit_UnaryOp(self, node):  # noqa: N802
            if node is target:
                return node.operand
            return self.generic_visit(node)

    new = T().visit(tree)
    ast.fix_missing_locations(new)
    return new, "remove 'not'", line


def make_mutants(source: str, limit: int = 8) -> list[Mutant]:
    """Up to *limit* single-change mutants, spread evenly over the file."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    total = sum(1 for _ in _sites(tree))
    if total == 0 or limit <= 0:
        return []
    if total <= limit:
        picks = list(range(total))
    else:
        step = total / limit
        picks = sorted({int(i * step + step / 2) for i in range(limit)})
    out: list[Mutant] = []
    for idx in picks:
        got = _apply(tree, idx)
        if got is None:
            continue
        new_tree, desc, line = got
        try:
            text = ast.unparse(new_tree)
        except Exception:  # pragma: no cover - unparse failures are skipped
            continue
        if text != ast.unparse(tree):
            out.append(Mutant(line=line, description=desc, source=text + "\n"))
    return out
