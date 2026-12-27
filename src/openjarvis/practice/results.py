"""What a student's marked papers say: which chapters to teach next, and why.

A paper is a worksheet of this app, or a test from elsewhere of which the
teacher entered the lost questions. Students are only known by a letter.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field

FIRST_STUDENT = "A"
#: Why an answer was lost, the most serious first: it decides what to practise.
REASONS = ("concept", "misread", "time", "calculation")
#: Older answers to a type of question do not count once there are this many
#: newer ones: they show how it goes now. The sheets always count as a whole.
NEWEST_ANSWERS = 3
#: Fewer answers in a chapter say little about it.
FEWEST_ANSWERS = 3
WEAK_SHARE = 0.6
#: Only so many of the newest tests count.
NEWEST_TESTS = 3
#: A single slip in a test does not make a chapter weak.
LOST_IN_TESTS = 2
MOST_WEAK = 5
#: The newest papers from which the reasons are counted.
RECENT_PAPERS = 5


@dataclass
class Marks:
    """How one student did on one paper. Questions are known by their number."""

    wrong: list[int] = field(default_factory=list)
    skipped: list[int] = field(default_factory=list)
    #: One of REASONS for some of the lost questions, by the number as text.
    reasons: dict[str, str] = field(default_factory=dict)
    #: When it was marked first.
    when: str = ""

    @property
    def lost(self) -> list[int]:
        return sorted({*self.wrong, *self.skipped})

    def reason(self, number: int) -> str:
        return self.reasons.get(str(number), "")


@dataclass
class Worksheet:
    number: int
    made: str
    topics: list[str]
    #: Names of the questions, in the order they are printed.
    questions: list[str]
    level: str = ""
    #: The sheet whose lost questions this one practises.
    follows: int | None = None
    #: The questions and answers as they were printed. A later version of the
    #: app may word or number them differently, but the paper stays as it is.
    printed: list[dict] = field(default_factory=list)
    #: Whom it was made for. Others can get it too, so the marks are kept apart.
    student: str = ""
    #: Time to print on the paper, if it is to be done against the clock.
    minutes: int | None = None
    marks: dict[str, Marks] = field(default_factory=dict)


@dataclass
class Test:
    """A test from elsewhere, such as an official mock test."""

    __test__ = False  # not for pytest

    number: int
    made: str
    student: str
    name: str
    exam: str
    count: int
    marks: Marks
    #: The chapter of each lost question, by its number as text.
    chapters: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True, slots=True)
class Loss:
    """A question that was not answered right."""

    chapter: str
    #: Its name, if it is one of the app's own questions.
    question: str = ""
    reason: str = ""


@dataclass
class WeakChapter:
    """A chapter that goes badly now."""

    chapter: str
    right: int = 0
    answered: int = 0
    lost_in_tests: int = 0
    #: The newest first.
    losses: list[Loss] = field(default_factory=list)

    @property
    def share(self) -> float:
        return self.right / self.answered if self.answered else 0.0

    @property
    def weak(self) -> bool:
        if self.answered >= FEWEST_ANSWERS and self.share < WEAK_SHARE:
            return True
        return self.lost_in_tests >= LOST_IN_TESTS or any(
            loss.reason == "concept" and not loss.question for loss in self.losses
        )


def losses_of(sheet: Worksheet, student: str) -> list[Loss]:
    """What *student* lost on *sheet*."""
    from openjarvis.practice.questions import kinds

    known, marks = kinds(), sheet.marks.get(student, Marks())
    lost = []
    for number in marks.lost:
        name = sheet.questions[number - 1]
        kind = known.get(name.partition(".")[0])
        if kind is not None:  # a type that a later version no longer has
            lost.append(Loss(kind.topic, name, marks.reason(number)))
    return lost


def weak_chapters(
    sheets: Iterable[Worksheet],
    tests: Iterable[Test],
    student: str,
    taught: Mapping[str, str] | None = None,
) -> list[WeakChapter]:
    """What to teach *student* next: where most was lost comes first.

    *taught* tells when a chapter was taught again; papers marked before that
    do not count for it.
    """
    from openjarvis.practice.questions import kinds

    known, taught = kinds(), taught or {}
    marked = [(s.marks[student], s) for s in sheets if student in s.marks]
    marked.sort(key=lambda pair: (pair[0].when, pair[1].number), reverse=True)
    counted: Counter[str] = Counter()
    chapters: dict[str, WeakChapter] = {}
    newest: dict[str, str] = {}
    for marks, sheet in marked:
        enough = {name for name, n in counted.items() if n >= NEWEST_ANSWERS}
        lost = set(marks.lost)
        for number, name in enumerate(sheet.questions, 1):
            kind = known.get(name.partition(".")[0])
            if kind is None or kind.name in enough:
                continue
            if marks.when <= taught.get(kind.topic, ""):
                continue
            counted[kind.name] += 1
            newest.setdefault(kind.topic, marks.when)
            chapter = chapters.setdefault(kind.topic, WeakChapter(kind.topic))
            chapter.answered += 1
            if number in lost:
                reason = marks.reason(number)
                chapter.losses.append(Loss(kind.topic, name, reason))
            else:
                chapter.right += 1
    good = {
        chapter.chapter: newest[chapter.chapter]
        for chapter in chapters.values()
        if chapter.answered >= FEWEST_ANSWERS and chapter.share >= WEAK_SHARE
    }
    mine = [test for test in tests if test.student == student]
    mine.sort(key=lambda test: (test.marks.when, test.number), reverse=True)
    for test in mine[:NEWEST_TESTS]:
        when = test.marks.when
        for number in test.marks.lost:
            id_ = test.chapters.get(str(number), "")
            if not id_ or when <= max(taught.get(id_, ""), good.get(id_, "")):
                continue
            chapter = chapters.setdefault(id_, WeakChapter(id_))
            chapter.lost_in_tests += 1
            chapter.losses.append(Loss(id_, reason=test.marks.reason(number)))
    weak = [chapter for chapter in chapters.values() if chapter.weak]
    weak.sort(key=lambda chapter: (-len(chapter.losses), chapter.share))
    return weak[:MOST_WEAK]


def why_lost(
    sheets: Iterable[Worksheet], tests: Iterable[Test], student: str
) -> dict[str, int]:
    """How often each reason was given on the newest papers, the commonest first."""
    papers = [s.marks[student] for s in sheets if student in s.marks]
    papers += [test.marks for test in tests if test.student == student]
    papers.sort(key=lambda marks: marks.when, reverse=True)
    found: Counter[str] = Counter()
    for marks in papers[:RECENT_PAPERS]:
        found.update(filter(None, map(marks.reason, marks.lost)))
    return dict(found.most_common())


__all__ = [
    "FIRST_STUDENT",
    "REASONS",
    "Loss",
    "Marks",
    "Test",
    "WeakChapter",
    "Worksheet",
    "losses_of",
    "weak_chapters",
    "why_lost",
]
