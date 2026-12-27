"""Worksheets for paper: a set of questions, with an answer key for the teacher.

They are kept apart from the mistake book, which belongs to whoever practises in
the app. Students are only known by a letter, which the app gives out itself, so
that no name gets into the file.
"""

from __future__ import annotations

import json
import math
import random
import threading
from collections import Counter
from collections.abc import Collection, Iterable
from dataclasses import asdict, dataclass, field, fields
from datetime import date, datetime
from pathlib import Path
from typing import Any, Optional

from openjarvis.practice.results import (
    FIRST_STUDENT,
    REASONS,
    Loss,
    Marks,
    Test,
    Worksheet,
)
from openjarvis.security.file_utils import secure_write_text

MOST_QUESTIONS = 40
#: More of one type is copying the method, not practising it.
MOST_OF_A_KIND = 5
#: Questions for a type that was lost: of the same type, and of other types of
#: the chapter that are not harder. Who misread needs to tell types apart; who
#: did not know the method needs easier ones as well.
FOLLOW_UP = {
    "concept": (2, 2),
    "misread": (1, 2),
    "time": (3, 0),
    "calculation": (3, 0),
}
FOLLOW_UP_EACH = 3
#: Of JEE Main: 3 hours for 75 questions.
MINUTES_EACH = 180 / 75
#: The oldest sheets beyond this many are dropped.
KEPT = 2000
#: Older sheets lose their printed text, which can be made again.
KEPT_PRINTED = 200

_LOCK = threading.Lock()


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


def _same(question) -> tuple[str, str]:
    """Equal for two questions that only have their options in another order."""
    answer = dict(question.options).get(question.answer, question.answer)
    return question.prompt, answer


def _seen(names: Iterable[str], types: Collection[str]) -> set[tuple]:
    from openjarvis.practice.questions import load

    alike = [name for name in names if name.partition(".")[0] in types]
    return {_same(question) for question in map(load, alike) if question}


def _new(
    kind: str,
    printed: set[tuple],
    rng: random.Random,
    earlier: Collection[tuple] = (),
) -> Optional[str]:
    """A question of type *kind* that is not on the sheet, nor on *earlier* ones."""
    from openjarvis.practice.questions import new_question, trivial

    for _ in range(60):
        question = new_question(kind, rng)
        this = _same(question)
        if this not in printed and this not in earlier and not trivial(question):
            printed.add(this)
            return question.name
    return None  # this type has few versions, and all are used


def choose(
    topics: Collection[str],
    level: str,
    count: int,
    rng: Optional[random.Random] = None,
    seen: Iterable[str] = (),
) -> list[str]:
    """*count* questions, shared fairly among the chapters and their types.

    There can be fewer: a type comes only a few times on a sheet, and some have
    few versions. A question of *seen* comes back only when there is no other.
    """
    from openjarvis.practice.questions import kinds

    rng = rng or random.Random()
    types: dict[str, list[str]] = {}
    for kind in kinds().values():
        if kind.topic in topics and level in ("", kind.level):
            types.setdefault(kind.topic, []).append(kind.name)
    earlier = _seen(seen, {name for names in types.values() for name in names})
    turn = sorted(types)
    rng.shuffle(turn)  # with fewer questions than chapters, any may be left out
    used: Counter[str] = Counter()
    all_seen: set[str] = set()
    printed: set[tuple] = set()
    names: list[str] = []
    while turn and len(names) < min(count, MOST_QUESTIONS):
        topic = turn.pop(0)
        fewest = min(used[k] for k in types[topic])
        kind = rng.choice([k for k in types[topic] if used[k] == fewest])
        name = None if kind in all_seen else _new(kind, printed, rng, earlier)
        if name is None:
            all_seen.add(kind)
            name = _new(kind, printed, rng)
        if name is not None:
            names.append(name)
            used[kind] += 1
        if name is None or used[kind] == MOST_OF_A_KIND:
            types[topic].remove(kind)
        if types[topic]:
            turn.append(topic)
    return _in_order(names)


def _plan(losses: Iterable[Loss]) -> Counter[str]:
    """How many questions of each type to practise after *losses*."""
    from openjarvis.practice.questions import LEVELS, kinds

    known, levels = kinds(), list(LEVELS)
    chapters: dict[str, list[str]] = {}
    for kind in sorted(known.values(), key=lambda k: levels.index(k.level)):
        chapters.setdefault(kind.topic, []).append(kind.name)
    worst: dict[str, int] = {}
    others: Counter[str] = Counter()
    ranks = {reason: rank for rank, reason in enumerate(REASONS)}
    for loss in losses:
        name = loss.question.partition(".")[0]
        if name in known:
            rank = ranks.get(loss.reason, len(REASONS))
            worst[name] = min(rank, worst.get(name, rank))
        elif types := chapters.get(loss.chapter, []):
            # From a test: a few of the chapter, the easiest first.
            for turn in range(max(FOLLOW_UP_EACH, len(types))):
                type_ = types[turn % len(types)]
                others[type_] = max(others[type_], 1 + turn // len(types))
    plan: Counter[str] = Counter()
    for name, rank in worst.items():
        same, more = FOLLOW_UP.get((*REASONS, "")[rank], (FOLLOW_UP_EACH, 0))
        level = levels.index(known[name].level)
        easier = [
            type_
            for type_ in chapters[known[name].topic]
            if type_ != name and levels.index(known[type_].level) <= level
        ]
        for type_ in easier[:more]:
            others[type_] = max(others[type_], 1)
        plan[name] = same + more - len(easier[:more])
    for type_, number in others.items():
        plan[type_] = max(plan[type_], number)
    return plan


def choose_again(
    losses: Iterable[Loss],
    seen: Iterable[str] = (),
    rng: Optional[random.Random] = None,
) -> list[str]:
    """New questions to practise what was lost, chosen by the reason it was lost.

    None of them is among *seen*, unless a type has no other versions.
    """
    rng = rng or random.Random()
    plan = _plan(losses)
    earlier = _seen(seen, plan)
    printed: set[tuple] = set()
    names: list[str] = []
    all_seen: set[str] = set()
    for turn in range(max(plan.values(), default=0)):
        for kind, number in plan.items():
            if turn >= number or len(names) == MOST_QUESTIONS or kind in all_seen:
                continue
            name = _new(kind, printed, rng, earlier)
            if name is None:
                all_seen.add(kind)
                name = _new(kind, printed, rng) if turn == 0 else None
            if name is not None:
                names.append(name)
    return _in_order(names)


def minutes_for(losses: Collection[Loss], count: int) -> Optional[int]:
    """Time for *count* questions, when many were lost for want of time."""
    short = sum(loss.reason == "time" for loss in losses)
    if not short or short * 3 < len(losses):
        return None
    return 5 * math.ceil(count * MINUTES_EACH / 5)


def _letter(number: int) -> str:
    """A to Z, then AA, AB and so on."""
    letters = ""
    while number:
        number, rest = divmod(number - 1, 26)
        letters = chr(ord("A") + rest) + letters
    return letters


def _known(cls: type, data: dict[str, Any]) -> dict[str, Any]:
    """*data* without what only a later version of the app knows."""
    names = {f.name for f in fields(cls)}
    return {key: value for key, value in data.items() if key in names}


def _sheet(data: dict[str, Any]) -> Worksheet:
    marks = {
        student: Marks(**_known(Marks, found))
        for student, found in data.get("marks", {}).items()
    }
    # Until version 1.3 there was one student, and only right or wrong.
    if data.get("wrong") is not None:
        marks.setdefault(FIRST_STUDENT, Marks(wrong=data["wrong"], when=data["made"]))
    return Worksheet(**{**_known(Worksheet, data), "marks": marks})


def _test(data: dict[str, Any]) -> Test:
    marks = Marks(**_known(Marks, data["marks"]))
    return Test(**{**_known(Test, data), "marks": marks})


@dataclass
class Book:
    """Everything in the file."""

    last: int = 0
    sheets: list[Worksheet] = field(default_factory=list)
    last_test: int = 0
    tests: list[Test] = field(default_factory=list)
    last_student: int = 1
    students: list[str] = field(default_factory=lambda: [FIRST_STUDENT])
    #: For each student, when a chapter was last taught again.
    taught: dict[str, dict[str, str]] = field(default_factory=dict)


def _now() -> str:
    return datetime.now().isoformat()


class Worksheets:
    """The students, their worksheets and tests, in one small file."""

    def __init__(self, path: Path) -> None:
        self.path = path

    def _read(self) -> Book:
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
        except FileNotFoundError:
            return Book()
        book = Book(**_known(Book, data))
        book.sheets = [_sheet(sheet) for sheet in data["sheets"]]
        book.tests = [_test(test) for test in data.get("tests", [])]
        return book

    def _write(self, book: Book) -> None:
        # *last* outlives deleted sheets: a number on paper is never used again.
        book.sheets = book.sheets[-KEPT:]
        for sheet in book.sheets[:-KEPT_PRINTED]:
            sheet.printed = []
        secure_write_text(self.path, json.dumps(asdict(book)))

    def book(self) -> Book:
        """All of it, with the newest first."""
        with _LOCK:
            book = self._read()
        book.sheets.reverse()
        book.tests.reverse()
        return book

    def add(
        self,
        questions: list[str],
        made: date,
        *,
        topics: Iterable[str],
        level: str = "",
        follows: Optional[int] = None,
        printed: Iterable[dict[str, Any]] = (),
        student: str = "",
        minutes: Optional[int] = None,
    ) -> Worksheet:
        with _LOCK:
            book = self._read()
            book.last += 1
            sheet = Worksheet(
                number=book.last,
                made=made.isoformat(),
                topics=list(topics),
                questions=questions,
                level=level,
                follows=follows,
                printed=list(printed),
                student=student,
                minutes=minutes,
            )
            book.sheets.append(sheet)
            self._write(book)
        return sheet

    def mark(self, number: int, student: str, marks: Marks) -> Optional[Worksheet]:
        with _LOCK:
            book = self._read()
            for sheet in book.sheets:
                if sheet.number == number:
                    before = sheet.marks.get(student)
                    marks.when = before.when if before else _now()
                    sheet.marks[student] = marks
                    self._write(book)
                    return sheet
        return None

    def remove(self, number: int) -> bool:
        with _LOCK:
            book = self._read()
            left = [s for s in book.sheets if s.number != number]
            removed = len(left) < len(book.sheets)
            if removed:
                book.sheets = left
                self._write(book)
        return removed

    def save_test(self, test: Test) -> Optional[Test]:
        """Add *test*, or change the one that has its number."""
        with _LOCK:
            book = self._read()
            if not test.number:
                book.last_test += 1
                test.number = book.last_test
                test.made = date.today().isoformat()
                test.marks.when = _now()
                book.tests.append(test)
            else:
                numbers = [t.number for t in book.tests]
                if test.number not in numbers:
                    return None
                place = numbers.index(test.number)
                before = book.tests[place]
                test.made, test.marks.when = before.made, before.marks.when
                book.tests[place] = test
            self._write(book)
        return test

    def remove_test(self, number: int) -> bool:
        with _LOCK:
            book = self._read()
            left = [t for t in book.tests if t.number != number]
            removed = len(left) < len(book.tests)
            if removed:
                book.tests = left
                self._write(book)
        return removed

    def add_student(self) -> str:
        """The next letter. One that was removed is never given out again."""
        with _LOCK:
            book = self._read()
            book.last_student += 1
            book.students.append(_letter(book.last_student))
            self._write(book)
        return book.students[-1]

    def remove_student(self, student: str) -> bool:
        """Forget *student*, with all marks and tests. The papers stay."""
        with _LOCK:
            book = self._read()
            if student not in book.students:
                return False
            book.students.remove(student)
            if not book.students:
                book.last_student += 1
                book.students.append(_letter(book.last_student))
            book.taught.pop(student, None)
            book.tests = [test for test in book.tests if test.student != student]
            for sheet in book.sheets:
                sheet.marks.pop(student, None)
                if sheet.student == student:
                    sheet.student = ""
            self._write(book)
        return True

    def set_taught(self, student: str, chapter: str, taught: bool) -> None:
        with _LOCK:
            book = self._read()
            chapters = book.taught.setdefault(student, {})
            if taught:
                chapters[chapter] = _now()
            else:
                chapters.pop(chapter, None)
            self._write(book)


__all__ = [
    "MOST_QUESTIONS",
    "Book",
    "Worksheets",
    "choose",
    "choose_again",
    "minutes_for",
]
