"""Every worked step is recalculated: a wrong line would teach the wrong thing."""

from __future__ import annotations

import math
import random
import re

import pytest

sympy = pytest.importorskip("sympy")

from openjarvis.evals.datasets import tutor_param  # noqa: E402

SEEDS = 60
TEMPLATES = tutor_param._TEMPLATES


def _group(text: str, start: int) -> tuple[str, int]:
    """The content of the ``{...}`` at *start*, and where it ends."""
    depth = 0
    for at in range(start, len(text)):
        depth += {"{": 1, "}": -1}.get(text[at], 0)
        if depth == 0:
            return text[start + 1 : at], at + 1
    raise ValueError(text)


def _plain(latex: str) -> str:
    """LaTeX arithmetic as a Python expression."""
    out, at = "", 0
    while at < len(latex):
        if latex.startswith(r"\frac{", at):
            top, at = _group(latex, at + 5)
            bottom, at = _group(latex, at)
            out += f"(({_plain(top)})/({_plain(bottom)}))"
        elif latex.startswith(r"\sqrt{", at):
            inside, at = _group(latex, at + 5)
            out += f"(({_plain(inside)})**0.5)"
        elif latex.startswith(r"\times", at):
            out, at = out + "*", at + 6
        elif latex.startswith("^{", at):
            inside, at = _group(latex, at + 1)
            out += f"**({_plain(inside)})"
        else:
            out, at = out + ("**" if latex[at] == "^" else latex[at]), at + 1
    return out


def _value(latex: str) -> float | None:
    """What *latex* comes to, or None if it is not only numbers."""
    plain = _plain(latex.strip()).replace(" ", "")
    if not plain or not re.fullmatch(r"[\d.+\-*/()]+", plain):
        return None
    return float(eval(plain, {"__builtins__": {}}))  # noqa: S307 — digits only


def _values(step: str) -> list[float]:
    """The numbers a step says are equal, for each part it writes with "="."""
    found = []
    for maths in re.findall(r"\$([^$]*)\$", step):
        sides = [_value(side) for side in maths.split("=")]
        numbers = [side for side in sides if side is not None]
        for one, other in zip(numbers, numbers[1:]):
            # Values are shown to 4 figures, so small differences are rounding.
            assert math.isclose(one, other, rel_tol=6e-3, abs_tol=1e-9), step
        found += numbers
    return found


@pytest.mark.parametrize("template", TEMPLATES, ids=lambda t: t.fn.__name__.strip("_"))
def test_worked_steps_are_right(template):
    checked = 0
    for seed in range(SEEDS):
        spec = template.fn(random.Random(seed))
        text = " ".join(spec.steps)
        assert spec.hint and spec.steps
        assert not re.search(
            r"<\w+!?>|\bFraction\b|\bNone\b|\bnan\b", spec.hint + text
        ), text
        assert (spec.hint + text).count("$") % 2 == 0, text
        numbers = [number for step in spec.steps for number in _values(step)]
        checked += len(numbers)
        if spec.kind == "numeric":
            want = float(spec.answer)
            assert any(
                math.isclose(n, want, rel_tol=6e-3, abs_tol=1e-9)
                for n in (*numbers, *map(float, re.findall(r"-?\d+(?:\.\d+)?", text)))
            ), (spec.answer, text)
        elif spec.kind == "mcq":
            option = re.search(rf"(?m)^{spec.answer}\) (\S+)", spec.prompt).group(1)
            assert any(math.isclose(n, float(option), rel_tol=6e-3) for n in numbers)
        else:
            # The answer is an expression in x, which the last step writes out.
            last = re.findall(r"\$([^$]*)\$", spec.steps[-1])[-1]
            ours = _plain(last).replace(" ", "")
            ours = re.sub(r"(\d)x", r"\1*x", ours)
            assert sympy.expand(sympy.sympify(ours) - sympy.sympify(spec.answer)) == 0
    if template.fn.__name__ not in ("_m_simplify", "_m_dsym"):
        assert checked >= SEEDS, "nothing in these steps was checked"


def test_the_checker_notices_a_wrong_line():
    assert _values(r"$\frac{3}{4}\times2^{2} = 3$") == [3.0, 3.0]
    with pytest.raises(AssertionError):
        _values(r"$\sqrt{16} + 1 = 6$")


def test_isomers_by_chain_add_up():
    for carbons, chains in tutor_param._ISOMERS_BY_CHAIN.items():
        total = sum(count for _, count in chains)
        assert total == tutor_param.alkane_isomer_count(carbons)
