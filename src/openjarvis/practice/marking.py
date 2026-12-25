"""Marking an answer, and saying what kind of slip a wrong one looks like."""

from __future__ import annotations

import math
import re
import unicodedata
from typing import NamedTuple, Optional

from openjarvis.evals.scorers.tutor_checks import (
    _equivalent,
    _parse_number,
    _ParseError,
    _sym_value,
)
from openjarvis.practice.questions import Question

MAX_ANSWER_CHARS = 60
_SPOKEN = {"°": "degrees"}
# Fewer figures than this say too little: 0.2 for 0.1667.
_ENOUGH_FIGURES = 2


class Verdict(NamedTuple):
    correct: bool
    message: str
    #: False if the answer could not be read; it then does not count.
    readable: bool = True


def _unreadable(message: str) -> Verdict:
    return Verdict(False, message, False)


def _tidy(text: str) -> str:
    """*text* with Hindi and other digits as 0-9, and no line breaks."""
    return "".join(
        str(unicodedata.digit(ch)) if ch.isdigit() and ch.isdecimal() else ch
        for ch in " ".join(text.split())
    )


def _number(text: str) -> Optional[float]:
    # Towers of powers could take for ever to work out.
    if text.count("^") + text.count("**") > 2 or re.search(r"\)\s*(\^|\*\*)", text):
        return None
    value = _parse_number(text)
    return value / 100 if value is not None and "%" in text else value


def _rounded_right(text: str, got: float, want: float) -> bool:
    """Whether *got* is *want* correctly rounded, to at least two figures."""
    match = re.fullmatch(r"[-+−]?(\d*)\.?(\d*)", re.split(r"[^\d.+\-−]", text)[0])
    if not match:
        return False
    whole, decimals = match.groups()
    if len((whole + decimals).lstrip("0")) < _ENOUGH_FIGURES:
        return False
    return abs(got - want) <= 0.5 * 10 ** -len(decimals) * (1 + 1e-9)


def _slip(got: float, want: float, unit: str) -> str:
    """What the wrong number *got* suggests went wrong."""
    in_unit = f" The answer should be in {_SPOKEN.get(unit, unit)}." if unit else ""
    if want and math.isclose(got, -want, rel_tol=0.01):
        return "The size is right but the sign is not."
    if unit == "°" and math.isclose(math.degrees(got), want, rel_tol=0.01):
        return "That is the angle in radians. Give it in degrees."
    if got and want and got * want > 0:
        power = math.log10(got / want)
        if round(power) and abs(power - round(power)) < 0.005:
            return "The digits are right but the decimal point is not." + in_unit
        if abs(got - want) <= 0.05 * abs(want):
            return "Very close. Keep 4 figures until the end, then round."
        for factor in (2, 0.5):
            if math.isclose(got, want * factor, rel_tol=0.01):
                more = "twice" if factor == 2 else "half"
                return f"That is {more} the right answer. Look for a lost factor of 2."
    return "Not quite."


def mark(question: Question, given: str) -> Verdict:
    """Whether *given* answers *question*, and what to tell the learner."""
    text = _tidy(given)
    if not text:
        return _unreadable("Type your answer first.")
    if len(text) > MAX_ANSWER_CHARS:
        return _unreadable("Type only the final answer.")

    if question.asks_for == "choice":
        letter = text.strip(" ().").upper()
        if letter not in dict(question.options):
            return _unreadable("Choose one of the options.")
        right = letter == question.answer
        return Verdict(right, "Correct." if right else "Not quite.")

    if question.asks_for == "expression":
        unread = _unreadable("Type an expression in x, like 3x^2 + 2x - 5.")
        if text.count("^") + text.count("**") > 6 or re.search(r"\)\s*\^", text):
            return unread
        try:
            # "f(x) = ..." and "y = ..." are fine: only the right side counts.
            right, _ = _equivalent(_sym_value(text), _sym_value(question.answer))
        except (_ParseError, ValueError, TypeError):
            return unread
        return Verdict(right, "Correct." if right else "Not quite.")

    got = _number(text)
    if got is None:
        return _unreadable("Type a number, like 12.5, 3/4 or 2.1 x 10^-3.")
    want = float(question.answer)
    if question.tolerance == 0:
        right = abs(got - want) < 1e-9
    else:
        allowed = question.tolerance * abs(want) or question.tolerance
        right = abs(got - want) <= allowed or _rounded_right(text, got, want)
    if right:
        return Verdict(True, "Correct.")
    return Verdict(False, _slip(got, want, question.unit))


__all__ = ["MAX_ANSWER_CHARS", "Verdict", "mark"]
