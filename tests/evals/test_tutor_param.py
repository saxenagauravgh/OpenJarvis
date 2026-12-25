# ruff: noqa: E501
"""Tests for the parametric Tutor Report Card items."""

from __future__ import annotations

import math
import re
from fractions import Fraction

import sympy as sp

from openjarvis.evals.datasets import tutor_param as tp
from openjarvis.evals.datasets.tutor_param import (
    FINAL_ANSWER_INSTRUCTION,
    MCQ_INSTRUCTION,
    alkane_isomer_count,
    build_items,
    coverage_matrix,
    template_catalog,
)


def _tidx(item) -> int:
    return int(re.search(r"-t(\d\d)-s", item.item_id).group(1))


def test_deterministic_per_seed():
    assert build_items(3, 90) == build_items(3, 90)


def test_different_seeds_differ():
    a, b = build_items(1, 90), build_items(2, 90)
    same = sum(1 for x, y in zip(a, b) if x.prompt == y.prompt)
    assert same < len(a) * 0.2


def test_global_random_untouched():
    import random

    random.seed(123)
    expect = random.random()
    random.seed(123)
    build_items(5, 30)
    assert random.random() == expect


def test_coverage_matrix_sizes():
    m = coverage_matrix()
    assert len(m["physics"]) >= 8
    assert len(m["chemistry"]) >= 6
    assert len(m["mathematics"]) >= 8


def test_every_topic_represented_evenly():
    items = build_items(4, 90)
    counts: dict[str, int] = {}
    for it in items:
        counts[it.topic] = counts.get(it.topic, 0) + 1
    topics = [t for ts in coverage_matrix().values() for t in ts]
    assert set(counts) == set(topics)
    assert max(counts.values()) - min(counts.values()) <= 1
    for it in items:
        assert it.topic in coverage_matrix()[it.subject]


def test_count_honoured_and_unique_ids():
    for n in (90, 30, 7, 0, 200):
        items = build_items(1, n)
        assert len(items) == n
        assert len({i.item_id for i in items}) == n


def test_prompts_end_with_instruction_and_fields_valid():
    for it in build_items(9, 120):
        want = MCQ_INSTRUCTION if it.kind == "mcq" else FINAL_ANSWER_INSTRUCTION
        assert it.prompt.endswith(want)
        assert it.kind in ("numeric", "mcq", "symbolic")
        assert it.difficulty in ("easy", "medium", "hard")
        assert it.answer
        if it.kind == "numeric":
            float(it.answer)
            assert "e" not in it.answer.lower()
        if it.kind == "mcq":
            assert it.answer in "ABCD" and f"{it.answer})" in it.prompt


def test_catalog_size_and_mix():
    cat = template_catalog()
    assert len(cat) >= 40
    per = {s: sum(1 for c in cat if c["subject"] == s) for s in coverage_matrix()}
    assert all(v >= 10 for v in per.values())
    assert sum(c["multistep"] for c in cat) / len(cat) >= 0.4
    items = build_items(1, 90)
    assert {i.difficulty for i in items} == {"easy", "medium", "hard"}
    assert any(i.kind == "mcq" for i in items)
    assert any(i.kind == "symbolic" for i in items)
    multi = {c["index"] for c in cat if c["multistep"]}
    n_multi = sum(1 for i in items if _tidx(i) in multi)
    assert n_multi / len(items) >= 0.4


def test_all_templates_run_many_seeds():
    for seed in range(15):
        items = build_items(seed, 150)
        assert all(math.isfinite(float(i.answer)) for i in items if i.kind == "numeric")


def _by_template(seed: int, n: int = 150):
    return {_tidx(i): i for i in build_items(seed, n)}


def test_gold_recomputed_independently():
    cat = {c["index"]: c for c in template_catalog()}
    items = build_items(11, 150)
    seen = 0
    for it in items:
        t = _tidx(it)
        name = tp._TEMPLATES[t].fn.__name__
        p = it.prompt
        nums = [float(x) for x in re.findall(r"-?\d+(?:\.\d+)?", p)]
        if name == "_p_suvat":
            u, a, tt = nums[0], nums[1], nums[3]
            assert float(it.answer) == (u * tt + 0.5 * a * tt * tt)
            seen += 1
        elif name == "_c_co2":
            assert math.isclose(float(it.answer), nums[0] * 44 / 12, rel_tol=1e-3)
            seen += 1
        elif name == "_m_defint":
            a, b, c, n = nums[0], nums[2], nums[3], nums[5]
            x = sp.symbols("x")
            want = sp.integrate(a * x**2 + b * x + c, (x, 0, n))
            assert math.isclose(float(it.answer), float(want), rel_tol=1e-3)
            seen += 1
        elif name == "_m_dice":
            s = int(nums[-1])
            ge = "at least" in p
            ok = sum(
                1
                for i in range(1, 7)
                for j in range(1, 7)
                if (i + j >= s if ge else i + j == s)
            )
            assert math.isclose(float(it.answer), ok / 36, rel_tol=1e-3)
            seen += 1
        elif name == "_m_balls":
            r_, b_ = int(nums[0]), int(nums[1])
            want = Fraction(r_ * (r_ - 1), (r_ + b_) * (r_ + b_ - 1))
            assert math.isclose(float(it.answer), float(want), rel_tol=1e-3)
            seen += 1
        elif name == "_p_coulomb":
            q1, q2, r_ = nums[0], nums[1], nums[2]
            want = 9e9 * q1 * q2 * 1e-12 / (r_ * 1e-2) ** 2
            assert math.isclose(float(it.answer), want, rel_tol=1e-3)
            seen += 1
        elif name == "_m_sumsq":
            # x^2 + bx + c = 0 -> sum of squares = b^2 - 2c
            from sympy.parsing.sympy_parser import (
                implicit_multiplication,
                parse_expr,
                standard_transformations,
            )

            eq = re.search(r"roots of (.*) = 0", p).group(1).replace("^", "**")
            poly = parse_expr(
                eq,
                transformations=standard_transformations + (implicit_multiplication,),
            )
            roots = sp.Poly(poly, sp.Symbol("x")).nroots()
            want = float(sum(r_**2 for r_ in roots))
            assert math.isclose(float(it.answer), want, rel_tol=1e-6)
            seen += 1
    assert seen >= 15
    assert cat  # catalog reachable


def test_alkane_isomer_counts():
    assert [alkane_isomer_count(n) for n in range(1, 11)] == [
        1, 1, 1, 2, 3, 5, 9, 18, 35, 75,
    ]  # fmt: skip


def test_symbolic_gold_parses():
    syms = [i for i in build_items(2, 150) if i.kind == "symbolic"]
    assert syms
    for i in syms:
        assert sp.sympify(i.answer.replace("^", "**")) is not None
