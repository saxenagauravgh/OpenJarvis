"""Choosing and showing practice questions.

A question is named ``<kind>.<seed>``. The same name always gives the same
question, so the server can mark an answer without the app ever being sent it.
"""

from __future__ import annotations

import random
import re
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache
from typing import Optional

from openjarvis.evals.datasets import tutor_param

SEEDS = 1_000_000
SUBJECTS = {"physics": "Physics", "chemistry": "Chemistry", "mathematics": "Maths"}
LEVELS = {"easy": "Easy", "medium": "Medium", "hard": "Harder"}

#: Each topic's name for the learner, and the class it is taught in.
CHAPTERS: dict[str, tuple[str, int]] = {
    "kinematics": ("Motion", 11),
    "newton_laws_friction": ("Laws of motion and friction", 11),
    "work_energy": ("Work, energy and power", 11),
    "rotational_dynamics": ("Rotational motion", 11),
    "thermodynamics": ("Heat and thermodynamics", 11),
    "electrostatics": ("Electric charges and capacitors", 12),
    "current_electricity": ("Current electricity", 12),
    "optics": ("Ray and wave optics", 12),
    "mole_concept_stoichiometry": ("Mole concept", 11),
    "gaseous_state": ("Gases", 11),
    "thermochemistry": ("Chemical thermodynamics", 11),
    "chemical_equilibrium": ("Equilibrium", 11),
    "organic_basics": ("Organic chemistry basics", 11),
    "electrochemistry": ("Electrochemistry", 12),
    "algebra_quadratics": ("Quadratic equations", 11),
    "sequences_series": ("Sequences and series", 11),
    "trigonometry": ("Trigonometry", 11),
    "coordinate_geometry": ("Coordinate geometry", 11),
    "limits_derivatives": ("Limits, derivatives, maxima and minima", 11),
    "integrals": ("Integrals", 12),
    "vectors": ("Vectors", 12),
    "probability": ("Probability", 12),
}

_UNITS = {
    "degC": "°C",
    "degrees": "°",
    "m/s^2": "m/s²",
    "rad/s^2": "rad/s²",
}

#: Questions that cannot fairly be worked out by hand: they need a sine or its
#: angle, a logarithm, or a power of e.
_NEED_TABLES = {"p_snell", "p_isoth", "c_ph", "m_angle", "m_xexp"}
#: Answers that come out only when there is nothing to work out: equal
#: concentrations, two urns that are alike, and a point on the line.
_TRIVIAL = {"c_nernst": 1.1, "m_bayes": 0.5, "m_ptline": 0.0}

_SUPER = str.maketrans("0123456789+-nxk", "⁰¹²³⁴⁵⁶⁷⁸⁹⁺⁻ⁿˣᵏ")
_SUB = str.maketrans("0123456789", "₀₁₂₃₄₅₆₇₈₉")
_FORMULA = re.compile(r"(?<![A-Za-z])(\d*)((?:[A-Z][a-z]?\d*){1,6})(?![A-Za-z\d+])")
_OPTION = re.compile(r"^([A-D])\) (.+)$")


@dataclass(frozen=True, slots=True)
class Kind:
    """One type of question, such as "projectile range"."""

    name: str
    subject: str
    topic: str
    level: str


@dataclass(frozen=True, slots=True)
class Question:
    name: str
    kind: Kind
    #: Plain text, ready to show.
    prompt: str
    unit: str
    #: ``number``, ``choice`` or ``expression``.
    asks_for: str
    options: tuple[tuple[str, str], ...]
    answer: str
    tolerance: float
    hint: str
    steps: tuple[str, ...]

    @property
    def needs_tables(self) -> bool:
        """Whether it needs a calculator or tables, which JEE Main does not allow."""
        return self.kind.name in _NEED_TABLES

    @property
    def shown_answer(self) -> str:
        """The answer as the learner reads it."""
        if self.asks_for == "choice":
            return f"{self.answer}) {dict(self.options)[self.answer]}"
        if self.asks_for == "expression":
            return pretty(self.answer.replace("**", "^").replace("*", ""), "")
        gap = "" if self.unit in ("", "°", "°C") else " "
        return f"{self.answer}{gap}{self.unit}"


@lru_cache(maxsize=1)
def _templates() -> dict[str, tutor_param._Template]:
    return {t.fn.__name__.strip("_"): t for t in tutor_param._TEMPLATES}


@lru_cache(maxsize=1)
def kinds() -> dict[str, Kind]:
    """Every type of question, by its lasting name."""
    return {
        name: Kind(name, t.subject, t.topic, t.difficulty)
        for name, t in _templates().items()
    }


def _micro(match: re.Match[str]) -> str:
    return f" µ{match.group(1).upper()}"


def _formulae(match: re.Match[str]) -> str:
    count, formula = match.groups()
    return count + formula.translate(_SUB)


def pretty(text: str, subject: str) -> str:
    """*text* with proper powers, signs and formulae instead of typed ones."""
    text = re.sub(r"\be\^\(1x\)", "eˣ", text)
    text = re.sub(
        r"\^(?:\((-?[\dnxk]+)\)|(-?\d+|[nxk]))",
        lambda m: (m.group(1) or m.group(2)).translate(_SUPER),
        text,
    )
    text = re.sub(r"(?<=\d) x (?=10[⁰¹²³⁴⁵⁶⁷⁸⁹⁻])", " × ", text)
    text = re.sub(r"(?<=\d)\*(?=\d)", " × ", text)
    text = text.replace("<=>", "⇌").replace("->", "→").replace("sqrt(", "√(")
    text = re.sub(r"(?<=\d) degrees C\b", "°C", text).replace("degrees C", "°C")
    text = re.sub(r"(?<=\d) degrees\b", "°", text)
    text = re.sub(r"(?<=\d) ohm\b", " Ω", text)
    text = re.sub(r"(?<=\d) micro(c|f)(?:oulomb|arad)\b", _micro, text)
    text = text.replace("!=", "≠").replace("log10", "log₁₀")
    text = re.sub(r"\b(\d+)\.0\b(?!\d)", r"\1", text)
    # "1x² + 0y + -3" is "x² - 3", and "x³ + 0." is "x³.".
    text = re.sub(r"(?<![\d.])1(?=[xy](?![a-z]))", "", text)
    text = re.sub(r" [+-] 0(?:[xy](?![a-z⁰¹²³⁴⁵⁶⁷⁸⁹])|(?!\.\d)(?![\w,]))", "", text)
    text = re.sub(r"  +(?==)", " ", text).replace("+ -", "- ")
    if subject == "chemistry":
        text = re.sub(r"\b(Zn|Cu)2\+", r"\1²⁺", text)
        text = text.replace("[H+]", "[H⁺]").replace("E0cell", "E°cell")
        text = re.sub(r"\bE0\b", "E°", text)
        text = _FORMULA.sub(_formulae, text)
    return text


def load(name: str) -> Optional[Question]:
    """The question called *name*, or None if there is no such question."""
    match = re.fullmatch(r"([a-z]\w{1,30})\.(\d{1,6})", name, re.ASCII)
    template = _templates().get(match.group(1)) if match else None
    if match is None or template is None:
        return None
    spec = template.fn(random.Random(f"practice:{name}"))
    kind = kinds()[match.group(1)]
    lines = spec.prompt.split("\n")
    options: list[tuple[str, str]] = []
    if spec.kind == "mcq":
        found = [_OPTION.match(line) for line in lines]
        options = [(m.group(1), pretty(m.group(2), "")) for m in found if m]
        lines = [line for line, m in zip(lines, found) if not m]
    return Question(
        name=name,
        kind=kind,
        prompt=pretty("\n".join(lines), kind.subject),
        unit=_UNITS.get(spec.unit, spec.unit),
        asks_for={"mcq": "choice", "symbolic": "expression"}.get(spec.kind, "number"),
        options=tuple(options),
        answer=spec.answer,
        tolerance=spec.tolerance,
        hint=spec.hint,
        steps=spec.steps,
    )


def trivial(question: Question) -> bool:
    """Whether its numbers happen to leave nothing to work out."""
    answer = _TRIVIAL.get(question.kind.name)
    return answer is not None and float(question.answer) == answer


def new_question(kind: str, rng: Optional[random.Random] = None) -> Question:
    """A question of type *kind* with new numbers."""
    question = load(f"{kind}.{(rng or random).randrange(SEEDS)}")
    if question is None:
        raise KeyError(kind)
    return question


def choose_kind(
    asked: dict[str, int],
    last: str = "",
    *,
    topic: str = "",
    level: str = "",
    rng: Optional[random.Random] = None,
) -> Optional[str]:
    """A type of question to ask next: one of those asked least, not *last*."""

    def fits(kind: Kind) -> bool:
        return topic in ("", kind.topic) and level in ("", kind.level)

    names: Sequence[str] = [name for name, kind in kinds().items() if fits(kind)]
    names = [name for name in names if name != last] or names
    if not names:
        return None
    fewest = min(asked.get(name, 0) for name in names)
    return (rng or random).choice([n for n in names if asked.get(n, 0) == fewest])


__all__ = [
    "CHAPTERS",
    "LEVELS",
    "SUBJECTS",
    "Kind",
    "Question",
    "choose_kind",
    "kinds",
    "load",
    "new_question",
    "pretty",
    "trivial",
]
