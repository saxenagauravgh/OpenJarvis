"""The tutor's own questions, as pictures cut from the files they added.

A folder on this computer holds the files, a picture of each question and of its
solution, and one list of them all. A question is used on worksheets only after
the tutor has looked at it.
"""

from __future__ import annotations

import hashlib
import json
import random
import re
import threading
from collections import Counter
from collections.abc import Collection, Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field, fields
from datetime import date
from itertools import islice, zip_longest
from pathlib import Path
from typing import Any, Optional

from openjarvis.practice.find_questions import options_in
from openjarvis.security.file_utils import secure_create, secure_mkdir

LEVELS = {"board": "Board", "main": "JEE Main", "advanced": "JEE Advanced"}
#: What the student gives as the answer.
ASKS_FOR = ("choice", "several", "number", "written")
#: ``new`` was not looked at yet. ``out`` is no longer used, but it stands on
#: papers that were printed.
STATES = ("new", "ready", "out")
#: Questions of the bank are on worksheets under this name and their number.
PREFIX = "bank."
#: After a lost question of a chapter: so many from the bank, and of a chapter
#: at least and at most this many.
AGAIN_EACH = 2
AGAIN_LEAST = 3
AGAIN_MOST = 10
#: With fewer letters than this, two questions are not taken for the same one.
TEXT_TO_COMPARE = 40

_SUFFIXES = {
    "application/pdf": ".pdf",
    "image/png": ".png",
    "image/jpeg": ".jpg",
    "image/webp": ".webp",
    "image/gif": ".gif",
}
_PICTURE = re.compile(r"\d+-[qs]\d+(?:-\d+)?\.png")
_LOCK = threading.RLock()


@dataclass
class Picture:
    #: Of the PNG in the folder.
    name: str
    #: On paper, in points: 72 to an inch.
    width: float


@dataclass
class BankQuestion:
    id: int
    file: int
    #: As printed in the file, and the page on which it begins, from 1.
    number: int
    page: int = 1
    pictures: list[Picture] = field(default_factory=list)
    solution: list[Picture] = field(default_factory=list)
    text: str = ""
    chapter: str = ""
    level: str = "main"
    asks_for: str = "choice"
    answer: str = ""
    state: str = "new"
    #: Numbers of questions that were not found, and may be in the pictures.
    missing: list[int] = field(default_factory=list)

    @property
    def name(self) -> str:
        return f"{PREFIX}{self.id}"

    @property
    def lacks(self) -> str:
        """What the tutor must add before it can be used, or ""."""
        if not self.chapter:
            return "chapter"
        if not self.answer and not self.solution:
            return "answer"
        return ""


@dataclass
class BankFile:
    id: int
    name: str
    mime: str
    pages: int
    added: str
    #: To notice when the same file is added again.
    sha: str
    chapter: str = ""
    level: str = "main"


@dataclass
class Bank:
    """Everything in the list."""

    last_file: int = 0
    last_question: int = 0
    files: list[BankFile] = field(default_factory=list)
    questions: list[BankQuestion] = field(default_factory=list)

    def file(self, id_: int) -> Optional[BankFile]:
        return next((f for f in self.files if f.id == id_), None)

    def question(self, id_: int) -> Optional[BankQuestion]:
        return next((q for q in self.questions if q.id == id_), None)

    def of_file(self, id_: int) -> list[BankQuestion]:
        return [q for q in self.questions if q.file == id_]

    def by_name(self) -> dict[str, BankQuestion]:
        return {question.name: question for question in self.questions}

    @property
    def ready(self) -> list[BankQuestion]:
        return [q for q in self.questions if q.state == "ready"]


@dataclass
class NewQuestion:
    """A question to add, with its pictures as PNG and their width in points."""

    number: int
    pictures: Sequence[tuple[bytes, float]]
    page: int = 1
    solution: Sequence[tuple[bytes, float]] = ()
    text: str = ""
    chapter: str = ""
    level: str = "main"
    asks_for: str = "choice"
    answer: str = ""
    missing: Sequence[int] = ()


def tidy_answer(asks_for: str, answer: str, options: str = "") -> Optional[str]:
    """The answer as it is stored, or None if it cannot be one of this kind.

    *options* are the names printed in the question, "ABCD" or "1234". Many keys
    use the other ones.
    """
    answer = " ".join(answer.split())
    if not answer:
        return ""
    if asks_for in ("choice", "several"):
        letters = re.sub(r"[\s,;&()\[\].]|\band\b", "", answer, flags=re.I).upper()
        names = "ABCD" if letters[:1].isalpha() else "1234"
        if not letters or not set(letters) <= set(names):
            return None
        if asks_for == "choice" and len(letters) != 1:
            return None
        if options:
            letters = letters.translate(str.maketrans(names, options))
        return "".join(sorted(set(letters)))
    if asks_for == "number":
        answer = re.sub(r"^[−–—]", "-", answer).replace(" ", "")
        return answer if re.fullmatch(r"-?\d+(?:\.\d+)?(?:/\d+)?", answer) else None
    return answer[:200]


def _known(cls: type, data: dict[str, Any]) -> dict[str, Any]:
    """*data* without what only a later version of the app knows."""
    names = {f.name for f in fields(cls)}
    return {key: value for key, value in data.items() if key in names}


def _pictures(data: Iterable[dict[str, Any]]) -> list[Picture]:
    return [Picture(**_known(Picture, one)) for one in data]


def _question(data: dict[str, Any]) -> BankQuestion:
    question = BankQuestion(**_known(BankQuestion, data))
    question.pictures = _pictures(data.get("pictures", []))
    question.solution = _pictures(data.get("solution", []))
    return question


class QuestionBank:
    """The folder with the questions, and all changes to it."""

    def __init__(self, folder: Path) -> None:
        self.folder = folder

    # -- the list -----------------------------------------------------------

    def bank(self) -> Bank:
        try:
            data = json.loads((self.folder / "bank.json").read_text(encoding="utf-8"))
        except FileNotFoundError:
            return Bank()
        bank = Bank(**_known(Bank, data))
        bank.files = [BankFile(**_known(BankFile, one)) for one in data["files"]]
        bank.questions = [_question(one) for one in data["questions"]]
        return bank

    def _write(self, bank: Bank) -> None:
        self._write_file("bank.json", json.dumps(asdict(bank)).encode())

    def _write_file(self, name: str, data: bytes) -> None:
        secure_mkdir(self.folder)
        path = self.folder / name
        # First beside it, so that a full disk cannot leave half a list behind.
        partial = path.with_name(path.name + ".partial")
        partial.unlink(missing_ok=True)
        secure_create(partial)
        partial.write_bytes(data)
        partial.replace(path)

    def _forget(self, names: Iterable[str]) -> None:
        for name in names:
            (self.folder / name).unlink(missing_ok=True)

    # -- files --------------------------------------------------------------

    @staticmethod
    def sha(data: bytes) -> str:
        return hashlib.sha256(data).hexdigest()

    def path_of(self, file: BankFile) -> Path:
        return self.folder / f"file-{file.id}{_SUFFIXES[file.mime]}"

    def add_file(
        self,
        name: str,
        mime: str,
        data: bytes,
        pages: int,
        questions: Iterable[NewQuestion],
        *,
        chapter: str = "",
        level: str = "main",
    ) -> BankFile:
        with _LOCK:
            bank = self.bank()
            bank.last_file += 1
            file = BankFile(
                id=bank.last_file,
                name=name,
                mime=mime,
                pages=pages,
                added=date.today().isoformat(),
                sha=self.sha(data),
                chapter=chapter,
                level=level,
            )
            self._write_file(self.path_of(file).name, data)
            bank.files.append(file)
            for new in questions:
                self._add(bank, file.id, new)
            self._write(bank)
        return file

    def remove_file(self, id_: int, used: Collection[str]) -> bool:
        """Remove a file and its questions, but not those on printed papers."""
        with _LOCK:
            bank = self.bank()
            file = bank.file(id_)
            if file is None:
                return False
            self._drop(bank, bank.of_file(id_), used)
            bank.files.remove(file)
            self._write(bank)
            self._forget([self.path_of(file).name])
        return True

    # -- questions ----------------------------------------------------------

    def _save_pictures(
        self, id_: int, kind: str, pictures: Sequence[tuple[bytes, float]]
    ) -> list[Picture]:
        saved = []
        for index, (png, width) in enumerate(pictures, 1):
            # A new name each time: a sheet may show the one it was printed with.
            name, turn = f"{id_}-{kind}{index}.png", 1
            while (self.folder / name).exists():
                turn += 1
                name = f"{id_}-{kind}{index}-{turn}.png"
            self._write_file(name, png)
            saved.append(Picture(name, round(width, 1)))
        return saved

    def _add(self, bank: Bank, file: int, new: NewQuestion) -> BankQuestion:
        bank.last_question += 1
        id_ = bank.last_question
        question = BankQuestion(
            id=id_,
            file=file,
            number=new.number,
            page=new.page,
            pictures=self._save_pictures(id_, "q", new.pictures),
            solution=self._save_pictures(id_, "s", new.solution),
            text=new.text,
            chapter=new.chapter,
            level=new.level,
            asks_for=new.asks_for,
            answer=new.answer,
            missing=list(new.missing),
        )
        bank.questions.append(question)
        return question

    def add_question(self, file: int, new: NewQuestion) -> Optional[BankQuestion]:
        """One that the tutor cut out by hand. It takes its place by its number."""
        with _LOCK:
            bank = self.bank()
            if bank.file(file) is None:
                return None
            question = self._add(bank, file, new)
            bank.questions.remove(question)
            place = (new.page, new.number)
            before = [
                index
                for index, other in enumerate(bank.questions)
                if other.file == file and (other.page, other.number) < place
            ]
            at = before[-1] + 1 if before else len(bank.questions)
            bank.questions.insert(at, question)
            for other in bank.of_file(file):
                other.missing = [n for n in other.missing if n != new.number]
            self._write(bank)
        return question

    def change(self, id_: int, **changes: Any) -> Optional[BankQuestion]:
        with _LOCK:
            bank = self.bank()
            question = bank.question(id_)
            if question is None:
                return None
            for key, value in changes.items():
                setattr(question, key, value)
            if question.lacks and question.state == "ready":
                question.state = "new"
            self._write(bank)
        return question

    def cut_again(
        self,
        id_: int,
        pictures: Sequence[tuple[bytes, float]],
        *,
        solution: bool,
        used: Collection[str],
    ) -> Optional[BankQuestion]:
        """Put other pictures in the place of the question or of its solution."""
        with _LOCK:
            bank = self.bank()
            question = bank.question(id_)
            if question is None:
                return None
            kind = "solution" if solution else "pictures"
            before = [picture.name for picture in getattr(question, kind)]
            saved = self._save_pictures(id_, "s" if solution else "q", pictures)
            setattr(question, kind, saved)
            self._write(bank)
            if question.name not in used:
                self._forget(before)
        return question

    def approve(self, file: int) -> tuple[int, int]:
        """Allow every new question of a file that has all it needs.

        Gives how many those were, and how many still lack something.
        """
        with _LOCK:
            bank = self.bank()
            new = [q for q in bank.of_file(file) if q.state == "new"]
            whole = [question for question in new if not question.lacks]
            for question in whole:
                question.state = "ready"
            self._write(bank)
        return len(whole), len(new) - len(whole)

    def set_answers(self, file: int, answers: Mapping[int, str]) -> list[int]:
        """Give many answers at once, by the printed number.

        Gives the numbers for which it was not clear where the answer belongs, or
        which had another answer before.
        """
        unclear = []
        with _LOCK:
            bank = self.bank()
            by_number: dict[int, list[BankQuestion]] = {}
            for question in bank.of_file(file):
                if question.state != "out":
                    by_number.setdefault(question.number, []).append(question)
            for number, answer in answers.items():
                found = by_number.get(number, [])
                if len(found) != 1:
                    unclear.append(number)
                    continue
                question = found[0]
                options, tidy = options_in(question.text), None
                for asks_for in (question.asks_for, *ASKS_FOR):
                    tidy = tidy_answer(asks_for, answer, options)
                    if tidy is not None:
                        break
                if question.answer and question.answer != tidy:
                    unclear.append(number)
                question.asks_for, question.answer = asks_for, tidy or ""
            self._write(bank)
        return unclear

    def _drop(
        self, bank: Bank, questions: Iterable[BankQuestion], used: Collection[str]
    ) -> None:
        for question in list(questions):
            if question.name in used:
                question.state = "out"
                continue
            bank.questions.remove(question)
            self._forget(p.name for p in (*question.pictures, *question.solution))

    def remove_question(self, id_: int, used: Collection[str]) -> bool:
        with _LOCK:
            bank = self.bank()
            question = bank.question(id_)
            if question is None:
                return False
            self._drop(bank, [question], used)
            self._write(bank)
        return True

    def picture(self, name: str) -> Optional[bytes]:
        if not _PICTURE.fullmatch(name):
            return None
        try:
            return (self.folder / name).read_bytes()
        except FileNotFoundError:
            return None


# ---------------------------------------------------------------------------
# Choosing questions for a worksheet
# ---------------------------------------------------------------------------


def _place(question: BankQuestion) -> tuple[int, int, int, int]:
    """By chapter as in the syllabus, then from easier to harder."""
    from openjarvis.practice.syllabus import chapters

    order, levels = list(chapters()), list(LEVELS)
    chapter = order.index(question.chapter) if question.chapter in order else 999
    return chapter, levels.index(question.level), question.file, question.id


def choose(
    questions: Iterable[BankQuestion],
    chapters: Collection[str],
    level: str,
    count: int,
    used: Sequence[str] = (),
    rng: Optional[random.Random] = None,
) -> list[str]:
    """*count* questions, shared fairly among the chapters.

    *used* names those that were given before, the newest first. They come back
    only when there is no other, the oldest first. The same question may be in
    several files: it comes once, and counts as given if one of them was.
    """
    rng = rng or random.Random()
    questions = list(questions)
    known = {question.name: _asked(question) for question in questions}
    ago = {known.get(name): turn for turn, name in reversed(list(enumerate(used)))}
    by_chapter: dict[str, list[BankQuestion]] = {}
    for question in questions:
        if question.state == "ready" and question.chapter in chapters:
            if level in ("", question.level):
                by_chapter.setdefault(question.chapter, []).append(question)
    for found in by_chapter.values():
        rng.shuffle(found)
        # The best stands last, to be taken with pop.
        found.sort(key=lambda q: ago.get(known[q.name], len(used)))
    turn = sorted(by_chapter)
    rng.shuffle(turn)
    chosen: dict[tuple[str, ...], BankQuestion] = {}
    while turn and len(chosen) < count:
        chapter = turn.pop(0)
        while by_chapter[chapter]:
            question = by_chapter[chapter].pop()
            if known[question.name] not in chosen:
                chosen[known[question.name]] = question
                turn.append(chapter)
                break
    return [question.name for question in sorted(chosen.values(), key=_place)]


def _asked(question: BankQuestion) -> tuple[str, ...]:
    """The same for the same question in two files, as far as its text shows."""
    text = "".join(question.text.split())
    if len(text) < TEXT_TO_COMPARE:
        return (question.name,)
    return (text, question.answer)


def choose_again(
    questions: Iterable[BankQuestion],
    losses: Iterable[tuple[str, str]],
    used: Sequence[str] = (),
    rng: Optional[random.Random] = None,
    limit: int = 40,
) -> list[str]:
    """Questions to practise what was lost: for each loss its chapter and level.

    The level is "" for a question from elsewhere. None is harder than the
    hardest that was lost, unless that is not known.
    """
    rng = rng or random.Random()
    questions, levels = list(questions), list(LEVELS)
    lost: Counter[str] = Counter()
    hardest: dict[str, int] = {}
    for chapter, level in losses:
        lost[chapter] += 1
        rank = levels.index(level) if level in LEVELS else len(levels)
        hardest[chapter] = max(rank, hardest.get(chapter, 0))
    found: list[list[str]] = []
    for chapter, number in lost.items():
        fitting = [
            question
            for question in questions
            if question.chapter == chapter
            and levels.index(question.level) <= hardest[chapter]
        ]
        most = min(AGAIN_MOST, max(AGAIN_LEAST, AGAIN_EACH * number))
        found.append(choose(fitting, [chapter], "", most, used, rng))
    # With many chapters each gets its turn, until the sheet is full.
    turns = (name for turn in zip_longest(*found) for name in turn if name)
    return list(islice(turns, limit))


__all__ = [
    "ASKS_FOR",
    "LEVELS",
    "PREFIX",
    "Bank",
    "BankFile",
    "BankQuestion",
    "NewQuestion",
    "Picture",
    "QuestionBank",
    "choose",
    "choose_again",
    "tidy_answer",
]
