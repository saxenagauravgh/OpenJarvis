import ast

from openjarvis.selfimprove.mutate import make_mutants

SRC = """
LIMIT = 5


def f(a, b):
    if a > b and not False:
        return a + b
    return a * 2
"""


def test_mutants_are_single_valid_changes():
    ms = make_mutants(SRC, limit=20)
    assert ms
    originals = ast.unparse(ast.parse(SRC))
    for m in ms:
        ast.parse(m.source)
        assert m.source.strip() != originals.strip()
        assert "LIMIT = 5" in m.source  # module-level constants untouched


def test_mutants_change_behaviour():
    ms = make_mutants(SRC, limit=20)
    ns0 = {}
    exec(compile(SRC, "o", "exec"), ns0)
    changed = 0
    for m in ms:
        ns = {}
        exec(compile(m.source, "m", "exec"), ns)
        if any(ns["f"](a, b) != ns0["f"](a, b) for a, b in [(3, 1), (1, 3), (2, 2)]):
            changed += 1
    assert changed >= len(ms) - 1


def test_limit_and_determinism():
    a = make_mutants(SRC, limit=3)
    b = make_mutants(SRC, limit=3)
    assert len(a) <= 3
    assert [m.source for m in a] == [m.source for m in b]


def test_bad_or_empty_source():
    assert make_mutants("def (:") == []
    assert make_mutants("X = 1\n") == []
