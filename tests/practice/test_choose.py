"""Choosing questions from the tutor's bank."""

from __future__ import annotations

import random

import pytest

from openjarvis.practice.bank import BankQuestion, choose
from openjarvis.practice.find_questions import options_in

LONG = "Two blocks of 2 kg and 3 kg hang from a light string. Their acceleration is"


def _question(number: int, text: str = "", answer: str = "A") -> BankQuestion:
    return BankQuestion(
        id=number,
        file=1,
        number=number,
        text=text,
        chapter="motion",
        answer=answer,
        state="ready",
    )


def test_the_same_question_of_two_files_comes_once() -> None:
    bank = [
        _question(1, LONG),
        _question(2, LONG.replace(" ", "\n")),
        _question(3, LONG, "B"),
        _question(4, "Find x."),
        _question(5, "Find x."),
    ]
    # Another answer, or too little text to tell, is another question.
    for seed in range(10):
        names = choose(bank, ["motion"], "", 9, rng=random.Random(seed))
        assert len(names) == 4
        assert len({"bank.1", "bank.2"} & set(names)) == 1


def test_a_question_counts_as_given_if_its_twin_was() -> None:
    bank = [_question(1, LONG), _question(2, LONG), _question(3)]
    for seed in range(10):
        names = choose(bank, ["motion"], "", 1, ["bank.2"], random.Random(seed))
        assert names == ["bank.3"]


@pytest.mark.parametrize(
    ("text", "options"),
    [
        ("(a) 1 (b) 2 (c) 3 (d) 4", "ABCD"),
        ("1) 5 N 2) 6 N 3) 7 N 4) 8 N", "1234"),
        # From scans: "(1) 1 A" and "(2) 1 : 2" were read as something else.
        ("(ILA (2)2A\n(3)3A (4)4A", "1234"),
        ("(1) 22:1 2)1:2V2\n(3)2:1 (4) 1:2", "1234"),
        ("The mass is 5 kg (see 1). Find the force in N.", ""),
        ("A body moves (a) up and (b) down. Find its speed.", ""),
    ],
)
def test_the_options_are_seen_even_if_one_is_unreadable(
    text: str, options: str
) -> None:
    assert options_in(text) == options
