"""Worksheets to print, under ``/v1/worksheets``.

For a teacher: a question paper, an answer key with worked steps, and a second
sheet on what went wrong. Nothing here uses an AI or the network.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from openjarvis.core.config import get_config_dir
from openjarvis.server.origin import require_trusted_origin

#: A new sheet has no question of this many sheets before it.
RECENT = 50

router = APIRouter(
    prefix="/v1/worksheets",
    tags=["worksheets"],
    dependencies=[Depends(require_trusted_origin)],
)


class NewSheet(BaseModel):
    topics: list[str] = Field(min_length=1, max_length=60)
    level: str = Field("", max_length=20)
    count: int = Field(10, ge=1, le=40)


class Marks(BaseModel):
    #: The numbers printed beside the questions that were answered wrongly.
    wrong: list[int] = Field(max_length=40)


def _sheets():
    from openjarvis.practice.worksheets import Worksheets

    return Worksheets(get_config_dir() / "worksheets.json")


def _found(sheet):
    if sheet is None:
        raise HTTPException(status_code=404, detail="There is no such worksheet.")
    return sheet


def _title(topics: list[str]) -> str:
    from openjarvis.practice.questions import CHAPTERS

    names = [CHAPTERS[t][0] for t in CHAPTERS if t in topics]
    if len(names) == len(CHAPTERS):
        return "All chapters"
    if len(names) > 3:
        return f"{', '.join(names[:2])} and {len(names) - 2} more chapters"
    return ", ".join(names)


def _line(sheet) -> dict[str, Any]:
    return {
        "number": sheet.number,
        "made": sheet.made,
        "title": _title(sheet.topics),
        "count": len(sheet.questions),
        "follows": sheet.follows,
        "wrong": sheet.wrong,
    }


def _printed(names: list[str]) -> list[dict[str, Any]]:
    from openjarvis.practice.questions import load
    from openjarvis.server.practice_routes import _shown, _worked

    return [
        {"number": number, **_shown(question), **_worked(question)}
        for number, question in enumerate(map(load, names), 1)
        if question is not None  # a type that a later version no longer has
    ]


def _whole(sheet) -> dict[str, Any]:
    questions = sheet.printed or _printed(sheet.questions)
    return {**_line(sheet), "questions": questions}


def _add(sheets, names: list[str], **more) -> dict[str, Any]:
    from openjarvis.practice.questions import CHAPTERS, kinds

    used = {kinds()[name.partition(".")[0]].topic for name in names}
    topics = [topic for topic in CHAPTERS if topic in used]
    sheet = sheets.add(
        names, date.today(), topics=topics, printed=_printed(names), **more
    )
    return _whole(sheet)


def _weak(chapter) -> dict[str, Any]:
    from openjarvis.practice.questions import CHAPTERS, load

    return {
        "topic": chapter.topic,
        "chapter": CHAPTERS[chapter.topic][0],
        "right": chapter.right,
        "answered": chapter.answered,
        "example": load(chapter.wrong[0]).prompt,
    }


@router.get("")
def all_sheets() -> dict[str, Any]:
    from openjarvis.practice.worksheets import weak_chapters

    sheets = _sheets().all()
    return {
        "worksheets": [_line(sheet) for sheet in sheets],
        "weak": [_weak(chapter) for chapter in weak_chapters(sheets)],
    }


@router.post("")
def make(body: NewSheet) -> dict[str, Any]:
    from openjarvis.practice.questions import CHAPTERS
    from openjarvis.practice.worksheets import choose

    names = choose({t for t in body.topics if t in CHAPTERS}, body.level, body.count)
    if not names:
        raise HTTPException(
            status_code=404,
            detail="These chapters have no questions of this level. "
            "Choose another level or more chapters.",
        )
    return _add(_sheets(), names, level=body.level)


@router.post("/weak")
def weak_points() -> dict[str, Any]:
    """A new sheet on what went wrong in the weak chapters, from all sheets."""
    from openjarvis.practice.worksheets import choose_again, weak_chapters

    sheets = _sheets()
    done = sheets.all()
    wrong = [name for chapter in weak_chapters(done) for name in chapter.wrong]
    # Looking through the newest sheets is enough, and quick.
    seen = [name for sheet in done[:RECENT] for name in sheet.questions]
    names = choose_again(wrong, seen)
    if not names:
        raise HTTPException(status_code=409, detail="There is nothing weak right now.")
    return _add(sheets, names)


@router.get("/{number}")
def one(number: int) -> dict[str, Any]:
    return _whole(_found(_sheets().get(number)))


@router.post("/{number}/marks")
def marks(number: int, body: Marks) -> dict[str, Any]:
    sheets = _sheets()
    sheet = _found(sheets.get(number))
    if not all(1 <= n <= len(sheet.questions) for n in body.wrong):
        raise HTTPException(
            status_code=422, detail="This worksheet has no question of that number."
        )
    return _whole(_found(sheets.mark(number, body.wrong)))


@router.post("/{number}/follow-up")
def follow_up(number: int) -> dict[str, Any]:
    """A new sheet with the types of question that went wrong on this one."""
    from openjarvis.practice.worksheets import choose_again

    sheets = _sheets()
    sheet = _found(sheets.get(number))
    wrong = [sheet.questions[n - 1] for n in sheet.wrong or []]
    names = choose_again(wrong, sheet.questions)
    if not names:
        raise HTTPException(
            status_code=409, detail="First mark which answers were wrong."
        )
    return _add(sheets, names, follows=number)


@router.delete("/{number}")
def remove(number: int) -> dict[str, bool]:
    return {"removed": _sheets().remove(number)}


__all__ = ["router"]
