"""Practice questions and the mistake book, under ``/v1/practice``.

Nothing here uses an AI or the network. The app never receives an answer before
the learner has tried twice, got it right, or asked to see the steps.
"""

from __future__ import annotations

from datetime import date
from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from openjarvis.core.config import get_config_dir
from openjarvis.server.origin import require_trusted_origin

router = APIRouter(
    prefix="/v1/practice",
    tags=["practice"],
    dependencies=[Depends(require_trusted_origin)],
)

#: Wrong answers before the steps are shown.
MAX_TRIES = 2


class NextRequest(BaseModel):
    """Which question to give. Without a choice, anything."""

    topic: str = Field("", max_length=60)
    level: str = Field("", max_length=20)
    #: Another question of this type.
    like: str = Field("", max_length=60)
    #: Only from the mistake book, what is due today.
    due: bool = False


class QuestionRequest(BaseModel):
    question: str = Field(max_length=60)


class AnswerRequest(QuestionRequest):
    answer: str = Field(max_length=400)


def _store():
    from openjarvis.practice.store import PracticeStore

    return PracticeStore(get_config_dir() / "practice.db")


def practised() -> dict[str, dict[str, int]]:
    """For each topic, how many questions were answered and got right."""
    if not (get_config_dir() / "practice.db").exists():
        return {}
    with _store() as store:
        return store.topics()


def mistakes_in(topic: str) -> list[str]:
    """The questions of *topic* in the mistake book."""
    if not (get_config_dir() / "practice.db").exists():
        return []
    with _store() as store:
        return [m["question"] for m in store.mistakes() if m["topic"] == topic]


def _today() -> date:
    return date.today()


def _load(name: str):
    # Imported when first used: SymPy would slow down every start of the app.
    from openjarvis.practice import questions

    question = questions.load(name)
    if question is None:
        raise HTTPException(status_code=404, detail="There is no such question.")
    return question


def _shown(question, review: bool = False) -> dict[str, Any]:
    from openjarvis.practice.questions import CHAPTERS, LEVELS, SUBJECTS

    return {
        "id": question.name,
        "type": question.kind.name,
        "subject": SUBJECTS[question.kind.subject],
        "topic": question.kind.topic,
        "chapter": CHAPTERS[question.kind.topic][0],
        "level": LEVELS[question.kind.level],
        "prompt": question.prompt,
        "asksFor": question.asks_for,
        "unit": question.unit,
        "options": [{"letter": a, "text": b} for a, b in question.options],
        "review": review,
    }


def _worked(question) -> dict[str, Any]:
    return {"answer": question.shown_answer, "steps": list(question.steps)}


def _due(mistakes: list[dict[str, Any]], known) -> list[dict[str, Any]]:
    today = _today().isoformat()
    return [m for m in mistakes if m["due"] <= today and m["kind"] in known]


@router.get("/chapters")
def chapters() -> dict[str, Any]:
    """Every chapter with how it is going, and how much is due for review."""
    from openjarvis.practice.questions import CHAPTERS, LEVELS, SUBJECTS, kinds

    known = kinds()
    with _store() as store:
        done, due = store.topics(), _due(store.mistakes(), known)
    levels: dict[str, set[str]] = {}
    subjects: dict[str, str] = {}
    for kind in known.values():
        subjects[kind.topic] = kind.subject
        levels.setdefault(kind.topic, set()).add(kind.level)
    return {
        "chapters": [
            {
                "topic": topic,
                "name": name,
                "class": year,
                "subject": SUBJECTS[subjects[topic]],
                "levels": [
                    {"id": level, "name": LEVELS[level]}
                    for level in LEVELS
                    if level in levels[topic]
                ],
                **done.get(topic, {"answered": 0, "correct": 0}),
                "due": sum(1 for m in due if m["topic"] == topic),
            }
            for topic, (name, year) in CHAPTERS.items()
        ],
        "due": len(due),
    }


@router.get("/due")
def due_today() -> dict[str, int]:
    """How much is waiting for review. Quick enough for the start screen."""
    if not (get_config_dir() / "practice.db").exists():
        return {"due": 0}
    today = _today().isoformat()
    with _store() as store:
        return {"due": sum(1 for m in store.mistakes() if m["due"] <= today)}


@router.post("/next")
def next_question(body: NextRequest) -> dict[str, Any]:
    """A question with new numbers."""
    from openjarvis.practice.questions import choose_kind, kinds, new_question

    known = kinds()
    with _store() as store:
        if body.due:
            waiting = [
                m
                for m in _due(store.mistakes(), known)
                if body.topic in ("", m["topic"])
            ]
            if not waiting:
                raise HTTPException(
                    status_code=404, detail="Nothing is due for review today."
                )
            return _shown(new_question(waiting[0]["kind"]), review=True)
        if body.like:
            kind = body.like if body.like in known else None
        else:
            kind = choose_kind(
                store.asked(), store.last_kind(), topic=body.topic, level=body.level
            )
    if kind is None:
        raise HTTPException(status_code=404, detail="There are no such questions.")
    return _shown(new_question(kind))


@router.post("/hint")
def hint(body: QuestionRequest) -> dict[str, str]:
    from openjarvis.practice.store import HINT

    question = _load(body.question)
    with _store() as store:
        store.helped(question, HINT, _today())
    return {"hint": question.hint}


@router.post("/steps")
def steps(body: QuestionRequest) -> dict[str, Any]:
    """The answer and worked steps. Before an answer, this counts as wrong."""
    from openjarvis.practice.store import STEPS

    question = _load(body.question)
    with _store() as store:
        store.helped(question, STEPS, _today())
    return _worked(question)


@router.post("/answer")
def answer(body: AnswerRequest) -> dict[str, Any]:
    """Mark an answer, with the steps once the question is finished."""
    from openjarvis.practice.marking import mark

    question = _load(body.question)
    verdict = mark(question, body.answer)
    reply: dict[str, Any] = {
        "correct": verdict.correct,
        "readable": verdict.readable,
        "message": verdict.message,
        "finished": False,
    }
    if not verdict.readable:
        return reply
    with _store() as store:
        recorded = store.answered(question, verdict.correct, _today())
    finished = verdict.correct or recorded.tries >= MAX_TRIES
    # A choice with one option crossed off is a different question.
    finished = finished or question.asks_for == "choice"
    reply |= {
        "finished": finished,
        "due": recorded.due,
        "learned": recorded.learned,
    }
    return reply | _worked(question) if finished else reply


@router.get("/mistakes")
def mistakes() -> dict[str, Any]:
    """The mistake book: each type that went wrong, with the last example."""
    from openjarvis.practice.questions import CHAPTERS, kinds, load
    from openjarvis.practice.store import GAPS

    with _store() as store:
        rows = store.mistakes()
    today, found = _today().isoformat(), []
    for row in rows:
        example = load(row["question"])
        if example is None or row["kind"] not in kinds():
            continue  # a type that a later version no longer has
        found.append(
            {
                "type": row["kind"],
                "topic": row["topic"],
                "chapter": CHAPTERS[row["topic"]][0],
                "example": example.prompt,
                "due": row["due"],
                "isDue": row["due"] <= today,
                "times": row["times"],
                "passed": row["step"],
                "of": len(GAPS),
            }
        )
    return {"mistakes": found}


@router.delete("/mistakes/{kind}")
def forget(kind: str) -> dict[str, bool]:
    with _store() as store:
        return {"removed": store.forget(kind)}


__all__ = ["mistakes_in", "practised", "router"]
