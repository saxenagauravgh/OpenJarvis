"""Worksheets to print and the marks on them, under ``/v1/worksheets``.

For a teacher: a question paper, an answer key with worked steps, and the right
next sheet after a worksheet or after a test from elsewhere. Students are only
known by a letter. Nothing here uses an AI or the network.
"""

from __future__ import annotations

from collections.abc import Collection
from dataclasses import asdict
from datetime import date
from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from openjarvis.core.config import get_config_dir
from openjarvis.server.bank_routes import the_bank, with_images
from openjarvis.server.origin import require_trusted_origin

#: A new sheet has no question of this many sheets before it.
RECENT = 50
#: Of a test from elsewhere: a whole JEE paper has 75, some have up to 200.
MOST_IN_A_TEST = 200

router = APIRouter(
    prefix="/v1/worksheets",
    tags=["worksheets"],
    dependencies=[Depends(require_trusted_origin)],
)

Reason = Literal["concept", "misread", "time", "calculation"]


class ForStudent(BaseModel):
    student: str = Field("A", max_length=3)


class NewSheet(ForStudent):
    topics: list[str] = Field(min_length=1, max_length=70)
    #: From Jarvis's own questions, or from the tutor's question bank.
    source: Literal["jarvis", "bank"] = "jarvis"
    level: str = Field("", max_length=20)
    count: int = Field(10, ge=1, le=40)


class MarksGiven(ForStudent):
    #: The numbers printed beside the questions that were not answered right.
    wrong: list[int] = Field(max_length=MOST_IN_A_TEST)
    skipped: list[int] = Field([], max_length=MOST_IN_A_TEST)
    #: Why, for some of them.
    reasons: dict[int, Reason] = {}

    def marks(self, count: int):
        """These marks for a paper of *count* questions."""
        from openjarvis.practice.results import Marks

        wrong, skipped = set(self.wrong), set(self.skipped)
        if wrong & skipped:
            raise HTTPException(
                status_code=422, detail="A question is either wrong or skipped."
            )
        if not all(1 <= n <= count for n in wrong | skipped):
            raise HTTPException(
                status_code=422, detail="This paper has no question of that number."
            )
        reasons = {
            str(n): self.reasons[n]
            for n in sorted(wrong | skipped)
            if n in self.reasons
        }
        return Marks(sorted(wrong), sorted(skipped), reasons)


class TestGiven(MarksGiven):
    __test__ = False  # not for pytest

    name: str = Field(min_length=1, max_length=80)
    exam: Literal["main", "advanced", "other"] = "main"
    count: int = Field(ge=1, le=MOST_IN_A_TEST)
    #: The chapter of each question that was lost.
    chapters: dict[int, str] = {}


class Taught(ForStudent):
    chapter: str = Field(max_length=60)
    taught: bool = True


def _sheets():
    from openjarvis.practice.worksheets import Worksheets

    return Worksheets(get_config_dir() / "worksheets.json")


def _found(paper, what: str = "worksheet"):
    if paper is None:
        raise HTTPException(status_code=404, detail=f"There is no such {what}.")
    return paper


def _student(book, student: str) -> str:
    if student not in book.students:
        raise HTTPException(status_code=404, detail="There is no such student.")
    return student


def _title(topics: list[str]) -> str:
    from openjarvis.practice.questions import CHAPTERS
    from openjarvis.practice.syllabus import chapters

    names = [chapter.name for id_, chapter in chapters().items() if id_ in topics]
    if set(CHAPTERS) <= set(topics):
        return "All chapters"
    if len(names) > 3:
        return f"{', '.join(names[:2])} and {len(names) - 2} more chapters"
    return ", ".join(names)


def _marks(marks) -> Optional[dict[str, Any]]:
    return marks and {
        "wrong": marks.wrong,
        "skipped": marks.skipped,
        "reasons": marks.reasons,
    }


def _line(sheet, student: str) -> dict[str, Any]:
    return {
        "number": sheet.number,
        "made": sheet.made,
        "title": _title(sheet.topics),
        "count": len(sheet.questions),
        "follows": sheet.follows,
        "minutes": sheet.minutes,
        #: Whom it was made for, and whose marks these are.
        "madeFor": sheet.student,
        "student": student,
        "marks": _marks(sheet.marks.get(student)),
        "markedFor": sorted(sheet.marks, key=lambda code: (len(code), code)),
    }


def _from_bank(question) -> dict[str, Any]:
    """A question of the tutor's own, whose words are in its pictures."""
    from openjarvis.practice.bank import LEVELS
    from openjarvis.practice.questions import SUBJECTS
    from openjarvis.practice.syllabus import chapters

    chapter = chapters()[question.chapter]
    return {
        "id": question.name,
        "type": "bank",
        "subject": SUBJECTS[chapter.subject],
        "topic": chapter.id,
        "chapter": chapter.name,
        "level": LEVELS[question.level],
        "prompt": "",
        "asksFor": question.asks_for,
        "unit": "",
        "options": [],
        "review": False,
        "answer": question.answer,
        "steps": [],
        "tables": False,
        "pictures": [asdict(picture) for picture in question.pictures],
        "solution": [asdict(picture) for picture in question.solution],
    }


def _printed(names: list[str], bank) -> list[dict[str, Any]]:
    from openjarvis.practice.questions import load
    from openjarvis.server.practice_routes import _shown, _worked

    own, printed = bank.by_name(), []
    for number, name in enumerate(names, 1):
        if name in own:
            printed.append({"number": number, **_from_bank(own[name])})
        elif question := load(name):  # a later version may not have the type
            printed.append(
                {
                    "number": number,
                    **_shown(question),
                    **_worked(question),
                    "tables": question.needs_tables,
                }
            )
    return printed


def _whole(sheet, student: str, book) -> dict[str, Any]:
    questions = sheet.printed or _printed(sheet.questions, the_bank().bank())
    return {
        **_line(sheet, student),
        "students": book.students,
        "questions": [
            {
                **question,
                "pictures": with_images(question["pictures"]),
                "solution": with_images(question["solution"]),
            }
            if question.get("pictures")
            else question
            for question in questions
        ],
    }


def _add(sheets, book, names: list[str], student: str, **more) -> dict[str, Any]:
    from openjarvis.practice.results import place_of
    from openjarvis.practice.syllabus import chapters

    bank = the_bank().bank()
    of_bank = _chapters_of(bank)
    of_all = {name: place_of(name, of_bank)[0] for name in names}
    topics = [id_ for id_ in chapters() if id_ in of_all.values()]
    if any(name in of_bank for name in names):
        # Together by chapter, whoever the question is from.
        names = sorted(names, key=lambda name: topics.index(of_all[name]))
    sheet = sheets.add(
        names,
        date.today(),
        topics=topics,
        printed=_printed(names, bank),
        student=student,
        **more,
    )
    return _whole(sheet, student, book)


def _chapters_of(bank) -> dict[str, str]:
    """The chapter of each of the tutor's own questions that has one."""
    return {name: q.chapter for name, q in bank.by_name().items() if q.chapter}


def _given(book, student: str) -> list[str]:
    """The questions on all sheets, those of *student* first, then the newest."""
    mine, others = [], []
    for sheet in book.sheets:
        for_student = student == sheet.student or student in sheet.marks
        (mine if for_student else others).extend(sheet.questions)
    return mine + others


def _seen(book) -> list[str]:
    # Looking through the newest sheets is enough, and quick.
    return [name for sheet in book.sheets[:RECENT] for name in sheet.questions]


def _weak(chapter, in_bank: Collection[str]) -> dict[str, Any]:
    from openjarvis.practice.questions import load
    from openjarvis.practice.syllabus import chapters

    known = chapters()[chapter.chapter]
    # A question of the bank is a picture, which cannot be put into words.
    lost = (load(loss.question) for loss in chapter.losses if loss.question)
    example = next((question.prompt for question in lost if question), "")
    return {
        "chapter": known.id,
        "name": known.name,
        "right": chapter.right,
        "answered": chapter.answered,
        "lostInTests": chapter.lost_in_tests,
        "hasQuestions": known.built_in or known.id in in_bank,
        "example": example,
    }


def _test(test) -> dict[str, Any]:
    return {**asdict(test), "marks": _marks(test.marks)}


def _next_sheet(sheets, book, losses, student: str, **more) -> dict[str, Any]:
    """A sheet to practise *losses*.

    A type of question that Jarvis makes itself is practised with others of that
    type. For the rest the tutor's own questions come first.
    """
    from openjarvis.practice import bank as own
    from openjarvis.practice.worksheets import (
        MOST_QUESTIONS,
        choose_again,
        minutes_for,
    )

    bank = the_bank().bank()
    by_name = bank.by_name()
    others = [x for x in losses if not x.question or x.question in by_name]
    levels = [
        (x.chapter, by_name[x.question].level if x.question else "") for x in others
    ]
    names = own.choose_again(
        bank.ready, levels, _given(book, student), limit=MOST_QUESTIONS
    )
    done = {by_name[name].chapter for name in names}
    rest = [x for x in losses if x not in others or x.chapter not in done]
    names = [*choose_again(rest, _seen(book)), *names][:MOST_QUESTIONS]
    if not names:
        raise HTTPException(
            status_code=409,
            detail="Neither Jarvis nor your question bank has questions on this.",
        )
    minutes = minutes_for(losses, len(names))
    return _add(sheets, book, names, student, minutes=minutes, **more)


@router.get("")
def everything(student: str = "A") -> dict[str, Any]:
    from openjarvis.practice.results import weak_chapters, why_lost

    book = _sheets().book()
    if student not in book.students:  # one that was removed
        student = book.students[0]
    taught, bank = book.taught.get(student, {}), the_bank().bank()
    of_bank = _chapters_of(bank)
    weak = weak_chapters(book.sheets, book.tests, student, taught, of_bank)
    ready = {question.chapter for question in bank.ready}
    return {
        "students": book.students,
        "student": student,
        "worksheets": [_line(sheet, student) for sheet in book.sheets],
        "tests": [_test(test) for test in book.tests if test.student == student],
        "weak": [_weak(chapter, ready) for chapter in weak],
        "why": why_lost(book.sheets, book.tests, student),
    }


@router.get("/chapters")
def all_chapters() -> list[dict[str, Any]]:
    """Every chapter of JEE, to sort the lost questions of a test."""
    from openjarvis.practice.questions import SUBJECTS
    from openjarvis.practice.syllabus import chapters

    ready = {question.chapter for question in the_bank().bank().ready}
    return [
        {
            "id": chapter.id,
            "name": chapter.name,
            "subject": SUBJECTS[chapter.subject],
            "advancedOnly": chapter.advanced_only,
            #: Jarvis has questions of its own on it, or the question bank has.
            "hasQuestions": chapter.built_in or chapter.id in ready,
        }
        for chapter in chapters().values()
    ]


@router.post("")
def make(body: NewSheet) -> dict[str, Any]:
    from openjarvis.practice import bank as own
    from openjarvis.practice.questions import CHAPTERS
    from openjarvis.practice.worksheets import choose

    sheets = _sheets()
    book = sheets.book()
    student = _student(book, body.student)
    if body.source == "bank":
        ready, given = the_bank().bank().ready, _given(book, student)
        names = own.choose(ready, body.topics, body.level, body.count, given)
    else:
        topics = {t for t in body.topics if t in CHAPTERS}
        names = choose(topics, body.level, body.count, seen=_seen(book))
    if not names:
        raise HTTPException(
            status_code=404,
            detail="These chapters have no questions of this level. "
            "Choose another level or more chapters.",
        )
    return _add(sheets, book, names, student, level=body.level)


@router.post("/weak")
def weak_points(body: ForStudent) -> dict[str, Any]:
    """A new sheet on the weak chapters of a student, from all marked papers."""
    from openjarvis.practice.results import weak_chapters

    sheets = _sheets()
    book = sheets.book()
    student = _student(book, body.student)
    taught = book.taught.get(student, {})
    of_bank = _chapters_of(the_bank().bank())
    weak = weak_chapters(book.sheets, book.tests, student, taught, of_bank)
    losses = [loss for chapter in weak for loss in chapter.losses]
    return _next_sheet(sheets, book, losses, student)


@router.post("/taught")
def taught(body: Taught) -> dict[str, bool]:
    """A chapter was taught again: earlier marks no longer count for it."""
    from openjarvis.practice.syllabus import chapters

    sheets = _sheets()
    _student(sheets.book(), body.student)
    if body.chapter not in chapters():
        raise HTTPException(status_code=404, detail="There is no such chapter.")
    sheets.set_taught(body.student, body.chapter, body.taught)
    return {"taught": body.taught}


@router.post("/students")
def add_student() -> dict[str, str]:
    return {"student": _sheets().add_student()}


@router.delete("/students/{student}")
def remove_student(student: str) -> dict[str, bool]:
    """Forget a student with all marks and tests. The printed papers stay."""
    return {"removed": _sheets().remove_student(student)}


def _save_test(body: TestGiven, number: int) -> dict[str, Any]:
    from openjarvis.practice.results import Test
    from openjarvis.practice.syllabus import chapters

    sheets = _sheets()
    _student(sheets.book(), body.student)
    marks, known = body.marks(body.count), chapters()
    test = Test(
        number=number,
        made="",
        student=body.student,
        name=body.name.strip(),
        exam=body.exam,
        count=body.count,
        marks=marks,
        chapters={
            str(n): body.chapters[n]
            for n in marks.lost
            if body.chapters.get(n) in known
        },
    )
    return _test(_found(sheets.save_test(test), "test"))


@router.post("/tests")
def add_test(body: TestGiven) -> dict[str, Any]:
    return _save_test(body, 0)


@router.get("/tests/{number}")
def one_test(number: int) -> dict[str, Any]:
    tests = _sheets().book().tests
    return _test(_found(next((t for t in tests if t.number == number), None), "test"))


@router.put("/tests/{number}")
def change_test(number: int, body: TestGiven) -> dict[str, Any]:
    if number < 1:
        raise HTTPException(status_code=404, detail="There is no such test.")
    return _save_test(body, number)


@router.post("/tests/{number}/follow-up")
def after_test(number: int) -> dict[str, Any]:
    """A new sheet on the chapters that were lost in one test."""
    from openjarvis.practice.results import Loss

    sheets = _sheets()
    book = sheets.book()
    test = _found(next((t for t in book.tests if t.number == number), None), "test")
    losses = [
        Loss(test.chapters[str(n)], reason=test.marks.reason(n))
        for n in test.marks.lost
        if str(n) in test.chapters
    ]
    return _next_sheet(sheets, book, losses, test.student)


@router.delete("/tests/{number}")
def remove_test(number: int) -> dict[str, bool]:
    return {"removed": _sheets().remove_test(number)}


@router.get("/{number}")
def one(number: int, student: str = "") -> dict[str, Any]:
    book = _sheets().book()
    sheet = _found(next((s for s in book.sheets if s.number == number), None))
    if student not in book.students:
        student = sheet.student or book.students[0]
    return _whole(sheet, student, book)


@router.post("/{number}/marks")
def marks(number: int, body: MarksGiven) -> dict[str, Any]:
    sheets = _sheets()
    book = sheets.book()
    student = _student(book, body.student)
    sheet = _found(next((s for s in book.sheets if s.number == number), None))
    marked = sheets.mark(number, student, body.marks(len(sheet.questions)))
    return _whole(_found(marked), student, book)


@router.post("/{number}/follow-up")
def follow_up(number: int, body: ForStudent) -> dict[str, Any]:
    """A new sheet to practise what one student lost on this one."""
    from openjarvis.practice.results import losses_of

    sheets = _sheets()
    book = sheets.book()
    student = _student(book, body.student)
    sheet = _found(next((s for s in book.sheets if s.number == number), None))
    losses = losses_of(sheet, student, _chapters_of(the_bank().bank()))
    if not losses:
        raise HTTPException(
            status_code=409, detail="First mark which answers were wrong."
        )
    return _next_sheet(sheets, book, losses, student, follows=number)


@router.delete("/{number}")
def remove(number: int) -> dict[str, bool]:
    return {"removed": _sheets().remove(number)}


__all__ = ["router"]
