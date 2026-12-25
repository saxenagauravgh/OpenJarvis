"""Worksheets for paper: a set of questions, with an answer key for the teacher.

They are kept apart from the mistake book, which belongs to whoever practises in
the app. A sheet is known by its number and chapters, never by a learner's name.
"""

from __future__ import annotations

import json
import random
import threading
from collections import Counter
from collections.abc import Collection, Iterable
from dataclasses import asdict, dataclass, field
from datetime import date
from pathlib import Path
from typing import Optional

from openjarvis.security.file_utils import secure_write_text

MOST_QUESTIONS = 40
#: New questions for each type that went wrong.
FOLLOW_UP_EACH = 3
#: The oldest sheets beyond this many are dropped.
KEPT = 200

_LOCK = threading.Lock()


@dataclass
class Worksheet:
    number: int
    made: str
    topics: list[str]
    #: Names of the questions, in the order they are printed.
    questions: list[str]
    level: str = ""
    #: The sheet whose wrong answers this one practises.
    follows: Optional[int] = None
    #: Positions, from 1, of the wrong answers; None until the sheet is marked.
    wrong: Optional[list[int]] = field(default=None)


def _in_order(names: Iterable[str]) -> list[str]:
    """By subject and chapter as in the book, then from easy to harder."""
    from openjarvis.practice.questions import CHAPTERS, LEVELS, SUBJECTS, kinds

    known, subjects = kinds(), list(SUBJECTS)
    chapters, levels = list(CHAPTERS), list(LEVELS)

    def place(name: str) -> tuple[int, int, int, str]:
        kind = known[name.partition(".")[0]]
        return (
            subjects.index(kind.subject),
            chapters.index(kind.topic),
            levels.index(kind.level),
            kind.name,
        )

    return sorted(names, key=place)


def _new(kind: str, printed: set[tuple], rng: random.Random) -> Optional[str]:
    """A question of type *kind* that is not on the sheet yet."""
    from openjarvis.practice.questions import new_question

    for _ in range(30):
        question = new_question(kind, rng)
        text = (question.prompt, question.options)
        if text not in printed:
            printed.add(text)
            return question.name
    return None  # this type has few versions, and all are used


def choose(
    topics: Collection[str],
    level: str,
    count: int,
    rng: Optional[random.Random] = None,
) -> list[str]:
    """*count* questions, shared fairly among the chapters and their types.

    There can be fewer, as some types come in only a few versions.
    """
    from openjarvis.practice.questions import kinds

    rng = rng or random.Random()
    types: dict[str, list[str]] = {}
    for kind in kinds().values():
        if kind.topic in topics and level in ("", kind.level):
            types.setdefault(kind.topic, []).append(kind.name)
    turn = sorted(types)
    rng.shuffle(turn)  # with fewer questions than chapters, any may be left out
    used: Counter[str] = Counter()
    printed: set[tuple] = set()
    names: list[str] = []
    while turn and len(names) < min(count, MOST_QUESTIONS):
        topic = turn.pop(0)
        fewest = min(used[k] for k in types[topic])
        kind = rng.choice([k for k in types[topic] if used[k] == fewest])
        name = _new(kind, printed, rng)
        if name is None:
            types[topic].remove(kind)
        else:
            names.append(name)
            used[kind] += 1
        if types[topic]:
            turn.append(topic)
    return _in_order(names)


def choose_again(wrong: Iterable[str], rng: Optional[random.Random] = None) -> list:
    """New numbers for each type of question among *wrong*."""
    from openjarvis.practice.questions import kinds

    rng = rng or random.Random()
    types = sorted({name.partition(".")[0] for name in wrong} & set(kinds()))
    each = max(1, min(FOLLOW_UP_EACH, MOST_QUESTIONS // max(1, len(types))))
    printed: set[tuple] = set()
    found = [_new(kind, printed, rng) for kind in types for _ in range(each)]
    return _in_order(name for name in found if name)


class Worksheets:
    """The sheets made so far, in one small file."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def _read(self) -> tuple[int, list[Worksheet]]:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return 0, []
        return data["last"], [Worksheet(**sheet) for sheet in data["sheets"]]

    def _write(self, last: int, sheets: list[Worksheet]) -> None:
        # *last* outlives deleted sheets: a number on paper is never used again.
        data = {"last": last, "sheets": [asdict(s) for s in sheets[-KEPT:]]}
        secure_write_text(self.path, json.dumps(data))

    def all(self) -> list[Worksheet]:
        """The newest first."""
        with _LOCK:
            return self._read()[1][::-1]

    def get(self, number: int) -> Optional[Worksheet]:
        return next((s for s in self.all() if s.number == number), None)

    def add(
        self,
        questions: list[str],
        made: date,
        *,
        topics: Iterable[str],
        level: str = "",
        follows: Optional[int] = None,
    ) -> Worksheet:
        with _LOCK:
            last, sheets = self._read()
            sheet = Worksheet(
                number=last + 1,
                made=made.isoformat(),
                topics=list(topics),
                questions=questions,
                level=level,
                follows=follows,
            )
            self._write(last + 1, [*sheets, sheet])
        return sheet

    def mark(self, number: int, wrong: Iterable[int]) -> Optional[Worksheet]:
        with _LOCK:
            last, sheets = self._read()
            for sheet in sheets:
                if sheet.number == number:
                    sheet.wrong = sorted(set(wrong))
                    self._write(last, sheets)
                    return sheet
        return None

    def remove(self, number: int) -> bool:
        with _LOCK:
            last, sheets = self._read()
            left = [s for s in sheets if s.number != number]
            if len(left) < len(sheets):
                self._write(last, left)
        return len(left) < len(sheets)


__all__ = [
    "MOST_QUESTIONS",
    "Worksheet",
    "Worksheets",
    "choose",
    "choose_again",
]
