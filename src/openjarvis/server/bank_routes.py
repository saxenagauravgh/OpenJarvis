"""The tutor's own question files, under ``/v1/question-bank``.

A file is cut into its questions on this computer; nothing is sent anywhere. The
tutor looks at every question before it can be printed on a worksheet.
"""

from __future__ import annotations

import base64
import logging
import threading
from collections import Counter
from collections.abc import Iterable
from typing import Any, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from openjarvis.core.config import get_config_dir
from openjarvis.server.origin import require_trusted_origin

logger = logging.getLogger(__name__)

MAX_FILE_BYTES = 50 * 1024 * 1024
#: The form around the file.
_OVERHEAD = 64 * 1024
#: Questions are shown a few at a time, as each has its pictures with it.
AT_ONCE = 20

router = APIRouter(
    prefix="/v1/question-bank",
    tags=["question-bank"],
    dependencies=[Depends(require_trusted_origin)],
)

Level = Literal["board", "main", "advanced"]
AsksFor = Literal["choice", "several", "number", "written"]

_ANSWER_HELP = {
    "choice": "Give the answer as one option: A, B, C or D, or 1 to 4.",
    "several": "Give all the right options, such as ABD.",
    "number": "Give the answer as a number, such as -3 or 2.5.",
}


def the_bank():
    from openjarvis.practice.bank import QuestionBank

    return QuestionBank(get_config_dir() / "question-bank")


def on_paper() -> set[str]:
    """The names of all questions that stand on a worksheet."""
    from openjarvis.practice.worksheets import Worksheets

    book = Worksheets(get_config_dir() / "worksheets.json").book()
    return {name for sheet in book.sheets for name in sheet.questions}


def with_images(pictures: Iterable[Any]) -> list[dict[str, Any]]:
    """Pictures for the screen and the printer, which take them as data."""
    bank, shown = the_bank(), []
    for picture in pictures:
        name, width = (
            (picture["name"], picture["width"])
            if isinstance(picture, dict)
            else (picture.name, picture.width)
        )
        png = bank.picture(name)
        if png:
            src = f"data:image/png;base64,{base64.b64encode(png).decode()}"
            shown.append({"src": src, "width": width})
    return shown


# ---------------------------------------------------------------------------
# Reading a file, which can take minutes for a scan
# ---------------------------------------------------------------------------


class _Work:
    """The one file that is being read now, or the last one."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.busy = False
        self.name = ""
        self.done = self.of = 0
        self.file: Optional[int] = None
        self.error = ""

    def start(self, name: str) -> bool:
        with self.lock:
            if self.busy:
                return False
            self.busy, self.name = True, name
            self.done, self.of, self.file, self.error = 0, 0, None, ""
        return True

    def shown(self) -> Optional[dict[str, Any]]:
        if not self.name:
            return None
        return {
            "busy": self.busy,
            "name": self.name,
            "page": self.done,
            "pages": self.of,
            "file": self.file,
            "error": self.error,
        }


_work = _Work()


def _new_question(cut, chapter: str, subject: str, level: str):
    """A question that was cut out, as the bank keeps it."""
    from openjarvis.practice.bank import NewQuestion, tidy_answer
    from openjarvis.practice.chapter_words import suggest
    from openjarvis.practice.find_questions import options_in

    found = cut.found
    options = options_in(found.text)
    answer = found.answer
    if options or answer[:1].isalpha():
        asks_for = "choice" if len(answer) < 2 else "several"
    else:
        asks_for = "number" if answer else "written"
    return NewQuestion(
        number=found.number,
        page=found.boxes[0].page + 1,
        pictures=[(p.png, p.width) for p in cut.question],
        solution=[(p.png, p.width) for p in cut.solution],
        text=found.text,
        chapter=chapter or suggest(found.text, subject),
        level=level,
        asks_for=asks_for,
        answer=tidy_answer(asks_for, answer, options) or "",
        missing=found.missing,
    )


def _read(data: bytes, mime: str, chapter: str, subject: str, level: str) -> None:
    from openjarvis.server import question_files as files

    def progress(done: int, of: int) -> None:
        _work.done, _work.of = done, of

    try:
        source = files.open_source(data, mime)
        cuts = files.take_questions(source, progress)
        file = the_bank().add_file(
            _work.name,
            mime,
            data,
            source.pages,
            [_new_question(cut, chapter, subject, level) for cut in cuts],
            chapter=chapter,
            level=level,
        )
        _work.file = file.id
    except files.NoQuestions as exc:
        _work.error = str(exc)
    except Exception as exc:
        # The message could hold words of the file.
        logger.error("Could not read a question file: %s", type(exc).__name__)
        _work.error = "This file could not be read. Try to save it as a PDF again."
    finally:
        _work.busy = False


def _known_chapter(chapter: str) -> str:
    from openjarvis.practice.syllabus import chapters

    if chapter and chapter not in chapters():
        raise HTTPException(status_code=422, detail="There is no such chapter.")
    return chapter


def _too_large() -> HTTPException:
    return HTTPException(
        status_code=413,
        detail=f"Files can be up to {MAX_FILE_BYTES // 1024**2} MB. "
        "Split this one into parts.",
    )


@router.post("/files", status_code=202)
async def add_file(request: Request) -> dict[str, Any]:
    """Read a file (multipart ``file``, ``chapter``, ``subject``, ``level``)."""
    from openjarvis.server.tutor_routes import _BodyTooLarge, _capped_request

    # The form is read here, so that an oversized request is refused early.
    limit = MAX_FILE_BYTES + _OVERHEAD
    declared = request.headers.get("content-length", "")
    if declared.isdigit() and int(declared) > limit:
        raise _too_large()
    try:
        form = await _capped_request(request, limit).form(max_files=1, max_fields=5)
    except _BodyTooLarge:
        raise _too_large() from None
    except Exception as exc:
        logger.warning("Could not read an upload: %s", type(exc).__name__)
        raise HTTPException(
            status_code=422, detail="The upload could not be read. Please try again."
        ) from None
    try:
        upload = form.get("file")
        if not isinstance(upload, UploadFile):
            raise HTTPException(status_code=422, detail="Choose a file to add.")
        data = await upload.read()
        name = upload.filename
        given = {key: str(form.get(key) or "") for key in ("chapter", "subject")}
        level = str(form.get("level") or "main")
    finally:
        await form.close()
    return await run_in_threadpool(_start, data, name, level, **given)


def _start(
    data: bytes, name: Optional[str], level: str, chapter: str, subject: str
) -> dict[str, Any]:
    from openjarvis.practice.bank import LEVELS
    from openjarvis.practice.questions import SUBJECTS
    from openjarvis.server import question_files as files
    from openjarvis.server.attachments import clean_name

    _known_chapter(chapter)
    # The screen knows a subject by its name.
    subject = next((id_ for id_, name_ in SUBJECTS.items() if name_ == subject), "")
    if level not in LEVELS:
        raise HTTPException(status_code=422, detail="There is no such level.")
    if len(data) > MAX_FILE_BYTES:
        raise _too_large()
    name = clean_name(name)
    if not _work.start(name):
        raise HTTPException(
            status_code=409,
            detail="Jarvis is still reading another file. Wait until it is done.",
        )
    try:
        data, mime = files.as_pages(data)
        sha = the_bank().sha(data)
        twin = next((f for f in the_bank().bank().files if f.sha == sha), None)
        if twin:
            raise files.NoQuestions(
                f"This file is already in your question bank, as “{twin.name}”."
            )
    except files.NoQuestions as exc:
        _work.busy, _work.name = False, ""
        raise HTTPException(status_code=422, detail=str(exc)) from None
    except BaseException:
        _work.busy, _work.name = False, ""
        raise
    threading.Thread(
        target=_read,
        args=(data, mime, chapter, subject, level),
        name="question-file",
        daemon=True,
    ).start()
    return {"working": _work.shown()}


@router.get("/working")
def working() -> dict[str, Any]:
    return {"working": _work.shown()}


# ---------------------------------------------------------------------------
# The bank
# ---------------------------------------------------------------------------


def _found(thing, what: str):
    if thing is None:
        raise HTTPException(status_code=404, detail=f"There is no such {what}.")
    return thing


def _file_line(bank, file) -> dict[str, Any]:
    questions = bank.of_file(file.id)
    states = Counter(question.state for question in questions)
    new = [question for question in questions if question.state == "new"]
    return {
        "id": file.id,
        "name": file.name,
        "added": file.added,
        "pages": file.pages,
        "chapter": file.chapter,
        "level": file.level,
        "ready": states["ready"],
        "new": states["new"],
        #: Of the new ones, those that cannot be allowed yet.
        "lacking": sum(bool(question.lacks) for question in new),
    }


def _shown(question) -> dict[str, Any]:
    return {
        "id": question.id,
        "file": question.file,
        "number": question.number,
        "page": question.page,
        "pictures": with_images(question.pictures),
        "solution": with_images(question.solution),
        "chapter": question.chapter,
        "level": question.level,
        "asksFor": question.asks_for,
        "answer": question.answer,
        "state": question.state,
        "lacks": question.lacks,
        "missing": question.missing,
    }


@router.get("")
def everything() -> dict[str, Any]:
    from openjarvis.practice.syllabus import chapters

    bank = the_bank().bank()
    counts: dict[str, Counter[str]] = {}
    for question in bank.ready:
        counts.setdefault(question.chapter, Counter())[question.level] += 1
    return {
        "files": [_file_line(bank, file) for file in reversed(bank.files)],
        "ready": len(bank.ready),
        #: How many can be used of each chapter and level.
        "chapters": {id_: counts[id_] for id_ in chapters() if id_ in counts},
        "working": _work.shown(),
    }


@router.get("/files/{id_}")
def one_file(
    id_: int, start: int = 0, only: Literal["", "new", "ready"] = ""
) -> dict[str, Any]:
    """A file with some of its questions, from place *start* on."""
    bank = the_bank().bank()
    file = _found(bank.file(id_), "file")
    questions = [
        question
        for question in bank.of_file(id_)
        if question.state != "out" and only in ("", question.state)
    ]
    start = max(0, start)
    return {
        **_file_line(bank, file),
        "count": len(questions),
        "start": start,
        "questions": [_shown(q) for q in questions[start : start + AT_ONCE]],
    }


@router.delete("/files/{id_}")
def remove_file(id_: int) -> dict[str, bool]:
    """Remove a file with its questions. Printed papers keep theirs."""
    return {"removed": the_bank().remove_file(id_, on_paper())}


@router.post("/files/{id_}/approve")
def approve(id_: int) -> dict[str, int]:
    """Allow all new questions of a file that have an answer and a chapter."""
    bank = the_bank()
    _found(bank.bank().file(id_), "file")
    allowed, left = bank.approve(id_)
    return {"allowed": allowed, "left": left}


class Answers(BaseModel):
    answers: dict[int, str] = Field(max_length=500)


@router.post("/files/{id_}/answers")
def answers(id_: int, body: Answers) -> dict[str, list[int]]:
    """Give the answers of a whole key at once."""
    bank = the_bank()
    _found(bank.bank().file(id_), "file")
    return {"check": bank.set_answers(id_, body.answers)}


class Change(BaseModel):
    chapter: Optional[str] = Field(None, max_length=60)
    level: Optional[Level] = None
    asksFor: Optional[AsksFor] = None
    answer: Optional[str] = Field(None, max_length=200)
    ready: Optional[bool] = None


@router.put("/questions/{id_}")
def change(id_: int, body: Change) -> dict[str, Any]:
    from openjarvis.practice.bank import tidy_answer

    bank = the_bank()
    question = _found(bank.bank().question(id_), "question")
    changes: dict[str, Any] = {}
    if body.chapter is not None:
        changes["chapter"] = _known_chapter(body.chapter)
    if body.level is not None:
        changes["level"] = body.level
    asks_for = body.asksFor or question.asks_for
    given = question.answer if body.answer is None else body.answer
    answer = tidy_answer(asks_for, given)
    if answer is None and body.answer is None:
        answer = ""  # it was the answer to another kind of question
    if answer is None:
        raise HTTPException(status_code=422, detail=_ANSWER_HELP[asks_for])
    changes |= {"asks_for": asks_for, "answer": answer}
    if body.ready is not None:
        changes["state"] = "ready" if body.ready else "new"
    changed = _found(bank.change(id_, **changes), "question")
    if body.ready and changed.lacks:
        detail = (
            "Choose the chapter first."
            if changed.lacks == "chapter"
            else "Enter the answer first."
        )
        raise HTTPException(status_code=409, detail=detail)
    return _shown(changed)


@router.delete("/questions/{id_}")
def remove_question(id_: int) -> dict[str, bool]:
    return {"removed": the_bank().remove_question(id_, on_paper())}


# ---------------------------------------------------------------------------
# Cutting by hand
# ---------------------------------------------------------------------------


def _source(id_: int):
    from openjarvis.server.question_files import NoQuestions, open_source

    bank = the_bank()
    file = _found(bank.bank().file(id_), "file")
    try:
        return open_source(bank.path_of(file).read_bytes(), file.mime)
    except (OSError, NoQuestions):
        raise HTTPException(
            status_code=404, detail="The file is no longer on this computer."
        ) from None


@router.get("/files/{id_}/pages/{number}")
def page(id_: int, number: int) -> dict[str, Any]:
    """A page as a picture, on which the tutor draws a frame. Counted from 1."""
    from openjarvis.server.question_files import page_picture

    source = _source(id_)
    if not 1 <= number <= source.pages:
        raise HTTPException(status_code=404, detail="There is no such page.")
    png, width, height = page_picture(source, number - 1)
    return {
        "src": f"data:image/png;base64,{base64.b64encode(png).decode()}",
        "width": width,
        "height": height,
        "pages": source.pages,
    }


class Frame(BaseModel):
    """A part of a page, in shares of its width and height."""

    page: int = Field(ge=1)
    left: float = Field(ge=0, le=1)
    top: float = Field(ge=0, le=1)
    right: float = Field(ge=0, le=1)
    bottom: float = Field(ge=0, le=1)


class ByHand(BaseModel):
    frames: list[Frame] = Field(min_length=1, max_length=6)
    #: The question that gets the new picture, or None for a new question.
    question: Optional[int] = None
    solution: bool = False
    number: int = Field(1, ge=1, le=999)


@router.post("/files/{id_}/cut")
def cut(id_: int, body: ByHand) -> dict[str, Any]:
    from openjarvis.practice.bank import NewQuestion
    from openjarvis.server.question_files import cut_by_hand

    source = _source(id_)
    if any(frame.page > source.pages for frame in body.frames):
        raise HTTPException(status_code=404, detail="There is no such page.")
    pictures = cut_by_hand(
        source,
        [(f.page - 1, f.left, f.top, f.right, f.bottom) for f in body.frames],
    )
    if not pictures:
        raise HTTPException(status_code=422, detail="There is nothing in this frame.")
    bank, cuts = the_bank(), [(p.png, p.width) for p in pictures]
    if body.question is not None:
        old = bank.bank().question(body.question)
        if old is None or old.file != id_:
            raise HTTPException(status_code=404, detail="There is no such question.")
        question = bank.cut_again(
            body.question, cuts, solution=body.solution, used=on_paper()
        )
    else:
        file = _found(bank.bank().file(id_), "file")
        question = bank.add_question(
            id_,
            NewQuestion(
                body.number,
                cuts,
                page=body.frames[0].page,
                chapter=file.chapter,
                level=file.level,
            ),
        )
    return _shown(_found(question, "question"))


__all__ = ["on_paper", "router", "the_bank", "with_images"]
