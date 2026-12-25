"""What the learner has practised, and the mistake book.

A type of question that went wrong comes back with new numbers after 1, 3, 7
and 14 days. Getting it right each time takes it out of the book.
"""

from __future__ import annotations

import sqlite3
import time
from datetime import date, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any, NamedTuple, Optional

if TYPE_CHECKING:  # it brings in SymPy, which is slow to load
    from openjarvis.practice.questions import Question

GAPS = (1, 3, 7, 14)

NO_HELP, HINT, STEPS = 0, 1, 2

_TABLES = """
CREATE TABLE IF NOT EXISTS attempts (
    question  TEXT PRIMARY KEY,
    kind      TEXT NOT NULL,
    topic     TEXT NOT NULL,
    -- The first answer decides: 1 right, 0 wrong, NULL not answered yet.
    correct   INTEGER,
    -- 1 if the hint was seen before that, 2 if the worked steps were.
    help      INTEGER NOT NULL DEFAULT 0,
    tries     INTEGER NOT NULL DEFAULT 0,
    day       TEXT NOT NULL,
    at        REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_attempts_kind ON attempts(kind);
CREATE TABLE IF NOT EXISTS mistakes (
    kind      TEXT PRIMARY KEY,
    topic     TEXT NOT NULL,
    -- How many of GAPS have been passed.
    step      INTEGER NOT NULL DEFAULT 0,
    due       TEXT NOT NULL,
    times     INTEGER NOT NULL DEFAULT 1,
    question  TEXT NOT NULL
);
"""


class Recorded(NamedTuple):
    tries: int
    #: The day this type of question comes back, if it is in the mistake book.
    due: Optional[str]
    #: It was in the mistake book and has now been learned.
    learned: bool


class PracticeStore:
    """SQLite record of practice. Use it as a context manager."""

    def __init__(self, path: str | Path) -> None:
        if str(path) != ":memory:":
            from openjarvis.security.file_utils import secure_create

            secure_create(Path(path))
        self._db = sqlite3.connect(str(path), timeout=5)
        self._db.row_factory = sqlite3.Row
        self._db.executescript(_TABLES)

    def __enter__(self) -> "PracticeStore":
        return self

    def __exit__(self, *_: object) -> None:
        self._db.close()

    # -- recording ----------------------------------------------------------

    def _open(self, question: Question, today: date) -> None:
        self._db.execute(
            "INSERT OR IGNORE INTO attempts (question, kind, topic, day, at) "
            "VALUES (?, ?, ?, ?, ?)",
            (
                question.name,
                question.kind.name,
                question.kind.topic,
                today.isoformat(),
                time.time(),
            ),
        )

    def helped(self, question: Question, level: int, today: date) -> None:
        """Note help seen before an answer. Seeing the steps counts as wrong."""
        with self._db:
            self._open(question, today)
            changed = self._db.execute(
                "UPDATE attempts SET help = MAX(help, ?) "
                "WHERE question = ? AND correct IS NULL",
                (level, question.name),
            ).rowcount
            if level == STEPS and changed:
                self._decide(question, False, today)

    def answered(self, question: Question, correct: bool, today: date) -> Recorded:
        """Note an answer. Only the first one for a question decides."""
        learned = False
        with self._db:
            self._open(question, today)
            self._db.execute(
                "UPDATE attempts SET tries = tries + 1 WHERE question = ?",
                (question.name,),
            )
            row = self._attempt(question.name)
            if row["correct"] is None:
                learned = self._decide(question, correct, today)
        mistake = self._mistake(question.kind.name)
        return Recorded(row["tries"], mistake["due"] if mistake else None, learned)

    def _attempt(self, name: str) -> sqlite3.Row:
        return self._db.execute(
            "SELECT * FROM attempts WHERE question = ?", (name,)
        ).fetchone()

    def _mistake(self, kind: str) -> Optional[sqlite3.Row]:
        return self._db.execute(
            "SELECT * FROM mistakes WHERE kind = ?", (kind,)
        ).fetchone()

    def _decide(self, question: Question, correct: bool, today: date) -> bool:
        """Settle the question and move its type in the mistake book."""
        kind = question.kind.name
        self._db.execute(
            "UPDATE attempts SET correct = ? WHERE question = ?",
            (int(correct), question.name),
        )

        def due(step: int) -> str:
            return (today + timedelta(days=GAPS[step])).isoformat()

        if not correct:
            self._db.execute(
                "INSERT INTO mistakes (kind, topic, due, question) "
                "VALUES (?, ?, ?, ?) ON CONFLICT(kind) DO UPDATE SET "
                "step = 0, due = excluded.due, times = times + 1, "
                "question = excluded.question",
                (kind, question.kind.topic, due(0), question.name),
            )
            return False
        mistake = self._mistake(kind)
        # Right too early proves little: the gap is what makes it stick.
        if mistake is None or mistake["due"] > today.isoformat():
            return False
        # With a hint it stays at the same gap.
        step = mistake["step"] + (self._attempt(question.name)["help"] == NO_HELP)
        if step == len(GAPS):
            self._db.execute("DELETE FROM mistakes WHERE kind = ?", (kind,))
            return True
        self._db.execute(
            "UPDATE mistakes SET step = ?, due = ? WHERE kind = ?",
            (step, due(step), kind),
        )
        return False

    def forget(self, kind: str) -> bool:
        """Take one type of question out of the mistake book."""
        with self._db:
            return bool(
                self._db.execute(
                    "DELETE FROM mistakes WHERE kind = ?", (kind,)
                ).rowcount
            )

    # -- reading ------------------------------------------------------------

    def asked(self) -> dict[str, int]:
        """How often each type of question has been answered."""
        rows = self._db.execute(
            "SELECT kind, COUNT(*) AS n FROM attempts "
            "WHERE correct IS NOT NULL GROUP BY kind"
        )
        return {row["kind"]: row["n"] for row in rows}

    def last_kind(self) -> str:
        row = self._db.execute(
            "SELECT kind FROM attempts ORDER BY at DESC, rowid DESC LIMIT 1"
        ).fetchone()
        return row["kind"] if row else ""

    def topics(self) -> dict[str, dict[str, int]]:
        """For each topic, how many questions were answered and got right."""
        rows = self._db.execute(
            "SELECT topic, COUNT(*) AS answered, SUM(correct) AS correct "
            "FROM attempts WHERE correct IS NOT NULL GROUP BY topic"
        )
        return {
            row["topic"]: {"answered": row["answered"], "correct": row["correct"]}
            for row in rows
        }

    def mistakes(self) -> list[dict[str, Any]]:
        """The mistake book, what is due first at the top."""
        return [
            dict(row)
            for row in self._db.execute("SELECT * FROM mistakes ORDER BY due, rowid")
        ]


__all__ = ["GAPS", "HINT", "NO_HELP", "STEPS", "PracticeStore", "Recorded"]
