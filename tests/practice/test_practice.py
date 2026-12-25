"""Practice questions: how they read, how they are marked, what is remembered."""

from __future__ import annotations

import random
import re
import stat
from datetime import date, timedelta
from fractions import Fraction

import pytest

pytest.importorskip("sympy")

from openjarvis.evals.datasets import tutor_param  # noqa: E402
from openjarvis.practice import questions  # noqa: E402
from openjarvis.practice.marking import mark  # noqa: E402
from openjarvis.practice.store import GAPS, HINT, STEPS, PracticeStore  # noqa: E402

DAY = date(2026, 12, 25)
KINDS = sorted(questions.kinds())


def _find(kind: str, wanted) -> questions.Question:
    for seed in range(4000):
        question = questions.load(f"{kind}.{seed}")
        if wanted(question):
            return question
    raise AssertionError("no such question")


@pytest.mark.parametrize("kind", KINDS)
def test_every_type_reads_well_and_accepts_its_own_answer(kind):
    for seed in range(40):
        question = questions.load(f"{kind}.{seed}")
        shown = question.prompt + " ".join(text for _, text in question.options)
        assert not re.search(
            r"\^|\*|<=>|->|!=|sqrt|\bohm\b|\+ -|in°|degrees C|(?<!\d)1x\b", shown
        ), shown
        assert shown.count("(") == shown.count(")"), shown
        assert mark(question, question.answer).correct, question
        if question.asks_for != "choice":
            assert mark(question, question.shown_answer).correct, question
        else:
            assert len(question.options) == 4
            assert len({text for _, text in question.options}) == 4


@pytest.mark.parametrize("kind", KINDS)
def test_a_hint_never_gives_the_answer(kind):
    for seed in range(40):
        question = questions.load(f"{kind}.{seed}")
        # One figure answers such as 2 turn up in any formula.
        if len(question.answer) >= 3:
            assert question.answer not in question.hint


def test_the_same_name_gives_the_same_question():
    question = questions.new_question("p_proj", random.Random(1))
    assert questions.load(question.name) == question
    for name in ("", "p_proj", "p_proj.", "nope.1", "p_proj.-1", "p_proj.1234567"):
        assert questions.load(name) is None


def test_every_topic_has_a_chapter_name():
    assert {k.topic for k in questions.kinds().values()} == set(questions.CHAPTERS)
    assert {k.subject for k in questions.kinds().values()} == set(questions.SUBJECTS)
    assert {k.level for k in questions.kinds().values()} == set(questions.LEVELS)


def test_the_least_asked_type_comes_next_and_not_the_last_one():
    kinds = [k for k, v in questions.kinds().items() if v.topic == "optics"]
    asked = {kinds[0]: 3, kinds[1]: 1, kinds[2]: 1}
    chosen = {
        questions.choose_kind(asked, kinds[1], topic="optics", rng=random.Random(n))
        for n in range(20)
    }
    assert chosen == {kinds[2]}
    assert questions.choose_kind({}, topic="nothing") is None


ANGLE = _find("p_snell", lambda q: q.answer == "22.08")
CHANCE = _find("m_balls", lambda q: q.answer == "0.2692")
SMALL = _find("c_kp", lambda q: float(q.answer) < 0.1)
COUNT = _find("c_isomers", lambda q: q.answer == "9")


@pytest.mark.parametrize(
    ("question", "given"),
    [
        (ANGLE, "22"),
        (ANGLE, "22.08 degrees"),
        (ANGLE, " 22.1° "),
        (ANGLE, "\u0968\u0968.\u0966\u096e"),
        (CHANCE, "7/26"),
        (CHANCE, "0.27"),
        (CHANCE, "26.92%"),
        (CHANCE, "7/26 = 0.269"),
        (SMALL, f"{float(SMALL.answer):.3e}"),
        (SMALL, f"{float(SMALL.answer) * 1000:.4g} x 10^-3"),
        (SMALL, f"{float(SMALL.answer) * 1000:.4g} × 10⁻³"),
        (COUNT, "9 isomers"),
    ],
)
def test_right_answers_in_other_forms(question, given):
    assert mark(question, given).correct


@pytest.mark.parametrize(
    ("question", "given", "message"),
    [
        (ANGLE, "-22.08", "sign"),
        (ANGLE, "2.208", "decimal point"),
        (ANGLE, "0.3854", "radians"),
        (ANGLE, "22.8", "Very close"),
        (ANGLE, "44.16", "twice"),
        (ANGLE, "70", "Not quite"),
        (CHANCE, "0.3", "Not quite"),
        (CHANCE, "0", "Not quite"),
        (_find("m_sumk", lambda q: q.answer == "70"), "69", "Very close"),
    ],
)
def test_a_wrong_answer_says_what_kind_of_slip(question, given, message):
    verdict = mark(question, given)
    assert not verdict.correct and verdict.readable
    assert message in verdict.message


@pytest.mark.parametrize(
    "given", ["", "  ", "no idea", "9^9^9^9", "(9)^9", "1" * 200, "__import__('os')"]
)
def test_an_answer_that_cannot_be_read_does_not_count(given):
    verdict = mark(ANGLE, given)
    assert not verdict.readable and not verdict.correct


def test_choices_and_expressions():
    choice = questions.load("p_atwood.1")
    wrong = next(a for a, _ in choice.options if a != choice.answer)
    assert mark(choice, f"({choice.answer.lower()})").correct
    assert not mark(choice, wrong).correct
    assert not mark(choice, "E").readable
    slope = questions.load("m_dsym.1")
    assert mark(slope, f"f'(x) = {slope.shown_answer}").correct
    assert not mark(slope, "3x").correct
    assert not mark(slope, "hello").readable
    assert not mark(slope, "(x+1)^200").readable


# -- the mistake book -------------------------------------------------------


@pytest.fixture
def store():
    with PracticeStore(":memory:") as opened:
        yield opened


def _later(days: int) -> date:
    return DAY + timedelta(days=days)


def _q(seed: int, kind: str = "p_proj") -> questions.Question:
    return questions.load(f"{kind}.{seed}")


def test_a_mistake_comes_back_until_it_is_learned(store):
    due = store.answered(_q(0), False, DAY).due
    day = DAY
    for number, gap in enumerate(GAPS, start=1):
        day += timedelta(days=gap)
        assert due == day.isoformat()
        recorded = store.answered(_q(number), True, day)
        assert recorded.learned == (number == len(GAPS))
        due = recorded.due
    assert store.mistakes() == []
    assert store.topics() == {"kinematics": {"answered": 5, "correct": 4}}


def test_only_the_first_answer_decides(store):
    assert store.answered(_q(1), False, DAY).tries == 1
    recorded = store.answered(_q(1), True, DAY)
    assert recorded.tries == 2 and recorded.due == _later(1).isoformat()
    assert store.topics()["kinematics"] == {"answered": 1, "correct": 0}
    assert store.mistakes()[0]["times"] == 1


def test_right_before_it_is_due_changes_nothing(store):
    store.answered(_q(1), False, DAY)
    assert store.answered(_q(2), True, DAY).due == _later(1).isoformat()


def test_a_hint_keeps_the_gap_and_steps_count_as_wrong(store):
    store.answered(_q(1), False, DAY)
    store.helped(_q(2), HINT, _later(1))
    assert store.answered(_q(2), True, _later(1)).due == _later(2).isoformat()
    store.helped(_q(3), STEPS, _later(2))
    assert store.answered(_q(3), True, _later(2)).due == _later(3).isoformat()
    assert store.mistakes()[0]["times"] == 2


def test_help_after_the_answer_does_not_count(store):
    store.answered(_q(1), True, DAY)
    store.helped(_q(1), STEPS, DAY)
    assert store.mistakes() == []


def test_a_slip_later_starts_again_from_one_day(store):
    store.answered(_q(1), False, DAY)
    store.answered(_q(2), True, _later(1))
    assert store.mistakes()[0]["step"] == 1
    store.answered(_q(3), False, _later(4))
    (row,) = store.mistakes()
    assert (row["step"], row["due"], row["question"]) == (
        0,
        _later(5).isoformat(),
        "p_proj.3",
    )
    assert store.forget("p_proj") and not store.forget("p_proj")


def test_the_record_is_private_and_survives_a_restart(tmp_path):
    path = tmp_path / "practice.db"
    with PracticeStore(path) as first:
        first.answered(_q(1), False, DAY)
    with PracticeStore(path) as again:
        assert again.last_kind() == "p_proj" and again.asked() == {"p_proj": 1}
    assert stat.S_IMODE(path.stat().st_mode) == 0o600


@pytest.mark.parametrize(
    ("value", "shown"),
    [
        (Fraction(5, 32), "0.1563"),
        (0.15625, "0.1563"),
        (0.0000707107, "0.00007071"),
        (13840.2, "13840"),
        (-2.5, "-2.5"),
        (9.99996, "10"),
        (20, "20"),
        (0, "0"),
        (5.9e-126, "0"),
    ],
)
def test_numbers_are_rounded_as_at_school(value, shown):
    assert tutor_param._fmt(value) == shown


def test_fuels_give_as_much_heat_as_real_ones():
    for seed in range(200):
        steps = " ".join(questions.load(f"c_bomb.{seed}").steps)
        prompt = questions.load(f"c_bomb.{seed}").prompt
        grams = float(re.search(r"Burning ([\d.]+) g", prompt).group(1))
        heat = float(re.search(r"= ([\d.]+)\$ kJ", steps).group(1))
        assert 15 <= heat / grams <= 56


def test_formulae_leave_out_nothing_but_the_zero():
    assert questions.pretty("x + 3y + 0 = 0", "") == "x + 3y = 0"
    assert questions.pretty("x^2 - 3x + 0 < 0", "") == "x² - 3x < 0"
