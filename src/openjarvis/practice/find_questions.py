"""Finds the questions of a paper, and their answers, from where its words stand.

A question file is seldom readable as text: fractions, roots and figures get
lost. So only the *place* of each question is worked out here, and the question
itself is later cut out of the page as a picture, exactly as it was printed.

Everything hangs on the question numbers. They stand first in their row, are
written alike, and go up by one; the longest such chain wins over numbered
options and lists. Places are in pixels of the drawn page, from its top left.
"""

from __future__ import annotations

import re
import unicodedata
from bisect import bisect_right
from collections import defaultdict
from collections.abc import Collection, Iterable, Sequence
from dataclasses import dataclass, field
from itertools import groupby, pairwise
from typing import NamedTuple, Optional

#: Stands for a mark in the margin that could not be read.
UNREAD = "?"


class Word(NamedTuple):
    text: str
    left: float
    top: float
    right: float
    bottom: float


class Box(NamedTuple):
    """A part of a page."""

    page: int
    left: float
    top: float
    right: float
    bottom: float
    #: Whether a row of text begins at its top, and not only the page or column.
    at_row: bool = False


@dataclass(slots=True)
class Page:
    width: float
    height: float
    words: list[Word]
    #: Read from a picture, so that letters can be mistaken for others.
    scanned: bool = False


@dataclass(slots=True)
class Row:
    """Words side by side in one column."""

    slot: int
    words: list[Word]
    text: str = ""

    @property
    def top(self) -> float:
        return min(word.top for word in self.words)

    @property
    def bottom(self) -> float:
        return max(word.bottom for word in self.words)


class _Label(NamedTuple):
    """A number that may start a question."""

    row: int
    number: int
    left: float
    right: float
    #: Where in the row's text the number ends.
    end: int
    #: Whether it was only told by its place, as a scan did not show it clearly.
    unread: bool = False


@dataclass(slots=True)
class Found:
    """One question of the paper."""

    number: int
    #: The parts of the pages it stands on, in reading order.
    boxes: list[Box] = field(default_factory=list)
    #: What to paint white in them: its number, or an answer printed in it.
    hide: list[Box] = field(default_factory=list)
    solution: list[Box] = field(default_factory=list)
    hide_in_solution: list[Box] = field(default_factory=list)
    text: str = ""
    answer: str = ""
    #: The numbers that should follow, but were not found: they may be in here.
    missing: list[int] = field(default_factory=list)


#: The styles of question numbers, the surest first.
_STYLES = {
    # Also "5.12", for chapter 5, and a Q that a scan shows as another round letter.
    "Q": r"(?:(?:Q(?:ue|ues|uestion)?|प्रश्न|प्र)\s?\.?\s?(?:No\s?\.?)?\s?[\[(]?\s?|"
    r"[\[(]?[\dOoG]{1,2}\.\s?)(\d{1,3})(?![\d.]\d|\d)\s?[\])]?\s?[.:)\-–]*",
    ".": r"(\d{1,3})\s?\.(?!\d)",
    ")": r"(\d{1,3})\s?\)\.?",
    "[]": r"\[\s?(\d{1,3})\s?\]\.?",
    "()": r"\(\s?(\d{1,3})\s?\)\.?",
    ":": r"(\d{1,3})\s?[:|](?!\d)",
    " ": r"(\d{1,3})(?= [^\d\s=+\-−×/.,])",
}
_LABELS = {style: re.compile(rule, re.IGNORECASE) for style, rule in _STYLES.items()}
#: A Q that a scan shows as a bracket or a digit.
_MISREAD = re.compile(r"[\[(]?\d(?:\.\s?)?([1-9]\d{0,2})\s?[.:)\]]")
_ENOUGH_LABELS = 3
_NO_NUMBER = 50
#: Only a number, without a dot or bracket, needs a longer chain to be believed.
_FEWEST = {" ": 5}

_ANSWER = r"[A-D](?:\s?(?:,|&|and)?\s?[A-D])*(?![A-Za-z])|[1-4](?![\d.])"
_NUMBER = r"[-−]?\d+(?:\.\d+)?(?:\s?/\s?\d+)?"
_GIVES_ANSWER = re.compile(
    r"[\[(]?\s?(?:(?:correct\s)?(?:answer|option|ans)\b|उत्तर)"
    r"(?:\s(?:is|option))?\s?[.:\-–—=)]*\s?",
    re.IGNORECASE,
)
#: Inside a question, where "the answer is" can also be part of what is asked.
_ANSWER_INSIDE = re.compile(
    r"[\[(]\s?(?:ans(?:wer)?|उत्तर)\b\s?[.:\-–—=]*\s?|\bans\s?[.:\-–—=]+\s?|"
    r"\banswer\s?[:=]+\s?",
    re.IGNORECASE,
)
_GIVES_SOLUTION = re.compile(
    r"(?:(?:detailed\s)?solution|sol|soln|explanation|hint|हल)\s?(?:[.:\-–—]|$)",
    re.IGNORECASE,
)
_SOLUTIONS = re.compile(
    r"\b(?:answers?|solutions?|hints?|key|explanations?|उत्तर|हल)\b", re.IGNORECASE
)
_HEADING = re.compile(
    r"\W*(?:section|part|exercise|level|topic|chapter|unit|physics|chemistry|"
    r"math(?:s|ematics)?|answers?|answer\s?keys?|key|solutions?|hints?|numerical|"
    r"integer|single|multiple|one or more|more than one|matrix|assertion|subjective|"
    r"objective|previous|jee|neet|dpp|end of|all the best|space for|rough)\b",
    re.IGNORECASE,
)
_PASSAGE = re.compile(
    r"\W*(?:paragraph|passage|comprehension|directions?|linked)\b", re.IGNORECASE
)
_RANGE = re.compile(r"(\d{1,3})\s?(?:to|and|&|-|–|—)\s?(?:q\S*\s?)?(\d{1,3})", re.I)
_PAGE_NUMBER = re.compile(r"\W*(?:page|pg|p)?\W*\d{1,4}\W*(?:(?:of|/)\s?\d+\W*)?", re.I)
_HEADING_WORDS = 9
_FEWEST_IN_KEY = 5
_FEWEST_NUMBERS = 4
#: With more headings like "Solution", each belongs to one question.
_MOST_SOLUTION_PARTS = 5

#: A page with fewer words is taken as one column.
_FEWEST_IN_COLUMNS = 40
#: Of the rows of a page with two columns, those that run across: its titles.
_MOST_ACROSS = 0.2
_MOST_PLACES = 8
_FEWEST_ROWS = 8
_FOR_ACROSS = 10
_LIKE_THE_OTHERS = 3
#: Of the page's height, where headers and footers stand.
_MARGIN = 0.1
_SAME_HEIGHT = 0.01
#: Of the page's width: the most that stands in front of the text.
_MARGIN_WIDTH = 0.07
#: Of the page's width: numbers this far apart do not stand under each other.
_ALIGNED = 0.015
_NOT_ALIGNED = 0.4
#: What a chain loses by leaving out a number, and by starting again.
_LEFT_OUT = 0.7
_STARTS_AGAIN = 4.0
_AFTER_HEADING = 0.5
_MOST_LEFT_OUT = 3
#: Against the numbers of a list of statements inside a question.
_IN_A_LIST = 0.1
_LATER = 0.001


def _digits(text: str) -> str:
    """*text* with Hindi and other digits as 0-9."""
    return "".join(
        str(unicodedata.digit(ch)) if ch.isdecimal() and ch > "9" else ch for ch in text
    )


def _middle(word: Word) -> float:
    return (word.top + word.bottom) / 2


def _rows(slot: int, words: Iterable[Word]) -> list[Row]:
    """The words of one column, row by row."""
    rows: list[list[Word]] = []
    spans: list[tuple[float, float]] = []
    # The tall words first: they carry the row, and small ones join them.
    for word in sorted(words, key=lambda w: w.top - w.bottom):
        middle = _middle(word)
        near = [
            (abs(top + bottom - 2 * middle), index)
            for index, (top, bottom) in enumerate(spans)
            if top <= middle <= bottom
        ]
        if near:
            rows[min(near)[1]].append(word)
        else:
            rows.append([word])
            spans.append((word.top, word.bottom))
    found = []
    for words_ in rows:
        words_.sort(key=lambda w: w.left)
        text = _digits(" ".join(word.text for word in words_))
        found.append(Row(slot, words_, text))
    return sorted(found, key=lambda row: (row.top, row.words[0].left))


def _gutters(page: Page) -> list[float]:
    """Where a second column of text may start, the likeliest places first.

    There, some rows begin exactly under each other, and few rows run across.
    The end of the first column is too ragged to go by.
    """
    words, width = page.words, page.width
    if len(words) < _FEWEST_IN_COLUMNS:
        return []
    rows = _rows(0, words)
    letter = sorted(w.bottom - w.top for w in words)[len(words) // 2]
    begins = [row.words[0].left for row in rows]
    for row in rows:
        for one, two in pairwise(row.words):
            if two.left - one.right > 0.5 * letter:
                begins.append(two.left)
    near = width * 0.005
    found: list[tuple[float, float]] = []
    for place in sorted({x for x in begins if 0.36 * width < x < 0.66 * width}):
        if found and place - near - found[-1][1] <= near:
            continue
        if sum(0 <= other - place <= near for other in begins) > 1:
            across = _across(rows, place - near, page)
            if across <= _MOST_ACROSS:
                found.append((across, place - near))
    return [place for _, place in sorted(found)[:_MOST_PLACES]]


def _across(rows: Sequence[Row], gutter: float, page: Page) -> float:
    """The share of the rows that run across.

    Solutions below the questions may run across, so they do not count.
    """
    solved = _solutions_at(rows)
    if solved >= _FEWEST_ROWS:
        rows = rows[:solved]
    over = page.width * _ALIGNED
    return sum(_crosses(row, gutter, over) for row in rows) / max(1, len(rows))


def _solutions_at(rows: Sequence[Row]) -> int:
    """The row of the first heading of answers or solutions, or -1."""
    for index in _headings(rows):
        if _SOLUTIONS.search(rows[index].text):
            return index
    return -1


def _crosses(row: Row, gutter: float, over: float) -> bool:
    """Whether the row runs on from one column into the other."""
    # A long formula may stick out a little.
    if any(w.left < gutter - over and w.right > gutter + over for w in row.words):
        return True
    before = [w for w in row.words if w.left + w.right < 2 * gutter]
    after = [w for w in row.words if w.left + w.right >= 2 * gutter]
    if not before or not after:
        return False
    if _KEY_ROW.fullmatch(row.text) and len(_pairs(row.text)) >= _FEWEST_IN_KEY:
        return True  # the numbers go on across, so it is one row of a key
    space = min(w.left for w in after) - max(w.right for w in before)
    # In a table the columns stand equally far apart.
    apart = sorted(two.left - one.right for one, two in pairwise(row.words))
    usual = apart[len(apart) // 2]
    if len(apart) < 6 or apart[len(apart) // 4] < 0.5 * usual:
        usual = 0
    letter = sorted(w.bottom - w.top for w in row.words)[len(row.words) // 2]
    return space < max(0.8 * letter, 1.3 * usual)


def margins(page: Page) -> list[Box]:
    """The strip in front of the text of each column, where numbers stand."""
    # Two columns may turn out to be only a gap between options.
    slots = [
        slot
        for gutter in (None, *_gutters(page)[:2])
        for slot in _slots(0, page, gutter)
    ]
    found = []
    for slot in slots:
        rows = _rows(0, _inside(page.words, slot))
        if len(rows) < 5:
            continue
        starts = sorted(row.words[0].left for row in rows)
        near = page.width * _ALIGNED / 2
        # Where most rows start: numbers are fewer than lines of text.
        text = max(starts, key=lambda x: sum(abs(x - other) < near for other in starts))
        edge = max(slot.left, text - page.width * _MARGIN_WIDTH)
        found.append(slot._replace(left=edge, right=text - near / 2))
    return found


def _slots(number: int, page: Page, gutter: Optional[float]) -> list[Box]:
    """The columns of a page in reading order, above and below wide lines."""
    if gutter is None:
        return [Box(number, 0, 0, page.width, page.height)]
    wide = [
        (row.top, row.bottom)
        for row in _rows(0, page.words)
        if _crosses(row, gutter, page.width * _ALIGNED)
    ]
    lines = page.height * 0.02
    bands: list[list[float]] = []
    for top, bottom in wide:
        if bands and top - bands[-1][1] < lines:
            bands[-1][1] = max(bottom, bands[-1][1])
        else:
            bands.append([top, bottom])
    slots, above = [], 0.0
    for top, bottom in [*bands, [page.height, page.height]]:
        if top > above:
            slots.append(Box(number, 0, above, gutter, top))
            slots.append(Box(number, gutter, above, page.width, top))
        if bottom > top:
            slots.append(Box(number, 0, top, page.width, bottom))
        above = bottom
    return slots


def _running(pages: Sequence[Page]) -> list[tuple[str, float]]:
    """The headers and footers: texts that stand at the same height on several
    pages, near the edge. The height is a share of the page's."""
    places: dict[str, list[float]] = defaultdict(list)
    for page in pages:
        for row in _rows(0, page.words):
            if _edge(row, page) is not None and _plain(row.text):
                places[_plain(row.text)].append(row.top / page.height)
    enough = max(2, len(pages) * 0.3)
    return [
        (text, height)
        for text, heights in places.items()
        for height in heights
        if sum(abs(height - other) < _SAME_HEIGHT for other in heights) >= enough
    ]


def _edge(row: Row, page: Page) -> Optional[int]:
    if row.bottom < page.height * _MARGIN:
        return 0
    return 1 if row.top > page.height * (1 - _MARGIN) else None


def _plain(text: str) -> str:
    return re.sub(r"[\d\W_]+", " ", text).strip().lower()


class _Layout:
    """The pages as one long column of rows."""

    def __init__(self, pages: Sequence[Page], gutters: Sequence[Optional[float]]):
        self.pages = pages
        self.slots: list[Box] = []
        self.rows: list[Row] = []
        running = _running(pages)
        for number, (page, gutter) in enumerate(zip(pages, gutters, strict=True)):
            for slot in _slots(number, page, gutter):
                rows = _rows(len(self.slots), _inside(page.words, slot))
                top, bottom = slot.top, slot.bottom
                while rows and self._runs(rows[0], page, running, 0):
                    top = rows.pop(0).bottom
                while rows and self._runs(rows[-1], page, running, 1):
                    bottom = rows.pop().top
                self.slots.append(slot._replace(top=top, bottom=max(top, bottom)))
                self.rows += rows

    @staticmethod
    def _runs(row: Row, page: Page, running: list[tuple[str, float]], side: int):
        """Whether the outermost row is a header (*side* 0) or a footer (1)."""
        if _edge(row, page) != side:
            return False
        numbered = any(label.match(row.text) for label in _LABELS.values())
        if numbered and len(row.words) > 3:
            return False  # two pages can begin with questions that are alike
        if _GIVES_ANSWER.match(row.text) or _GIVES_SOLUTION.match(row.text):
            return False
        plain, height = _plain(row.text), row.top / page.height
        if any(
            text == plain and abs(place - height) < _SAME_HEIGHT
            for text, place in running
        ):
            return True
        # One such as "Page 3 of 8" that stands on one page only.
        return bool(_PAGE_NUMBER.fullmatch(row.text)) and not any(
            _LABELS[style].match(row.text) for style in (".", ")", "[]")
        )

    def labels(self, style: str) -> list[_Label]:
        found = []
        for index, row in enumerate(self.rows):
            match = _LABELS[style].match(row.text)
            if not match or (style == " " and len(row.words) < 2):
                continue
            number = int(match.group(1))
            if number:
                box = _span(row, 0, match.end())
                found.append(_Label(index, number, box[0], box[2], match.end()))
        if style == "Q" and len(found) >= _ENOUGH_LABELS:
            found = sorted([*found, *self._misread(found)])
        return found

    def _misread(self, labels: Sequence[_Label]) -> Iterable[_Label]:
        """Rows in line with "Q48" that begin like "(249." for "Q49"."""
        rows = {label.row for label in labels}
        near = self.pages[0].width * _ALIGNED / 3
        lefts = sorted({round(label.left) for label in labels})
        # "12." can be the number of a solution, but "249." cannot.
        most = max(label.number for label in labels) + _NO_NUMBER
        for index, row in enumerate(self.rows):
            match = _MISREAD.match(row.text)
            left = row.words[0].left
            if not self.pages[self.slots[row.slot].page].scanned:
                continue
            if (
                match
                and index not in rows
                and int(re.sub(r"\D", "", match.group())) > most
            ):
                if any(abs(left - other) <= near for other in lefts):
                    box = _span(row, 0, match.end())
                    number = int(match.group(1))
                    yield _Label(index, number, box[0], box[2], match.end())

    def between(self, start: tuple[int, float], end: tuple[int, float]) -> list[Box]:
        """What lies between two places, each a slot and a height in it."""
        boxes = []
        for index in range(start[0], min(end[0], len(self.slots) - 1) + 1):
            slot = self.slots[index]
            top = start[1] if index == start[0] else slot.top
            bottom = end[1] if index == end[0] else slot.bottom
            if bottom - top > 2:
                at_row = index == start[0]
                boxes.append(slot._replace(top=top, bottom=bottom, at_row=at_row))
        return boxes

    def place(self, row: int) -> tuple[int, float]:
        """Where the row starts; after the last one, the end of the paper."""
        if row >= len(self.rows):
            return len(self.slots) - 1, self.slots[-1].bottom
        return self.rows[row].slot, self.rows[row].top

    def box(self, row: int, start: int, end: Optional[int] = None) -> Box:
        found = self.rows[row]
        return Box(self.slots[found.slot].page, *_span(found, start, end))


def _inside(words: Iterable[Word], slot: Box) -> list[Word]:
    return [
        word
        for word in words
        if slot.left <= (word.left + word.right) / 2 < slot.right
        and slot.top <= _middle(word) < slot.bottom
    ]


def _span(row: Row, start: int, end: Optional[int] = None) -> tuple[float, ...]:
    """The place of the characters *start* to *end* of the row's text."""
    end = len(row.text) if end is None else end
    boxes, at = [], 0
    for word in row.words:
        length = len(word.text)
        first, last = max(start - at, 0), min(end - at, length)
        if last > first:
            each = (word.right - word.left) / length
            left, right = word.left + first * each, word.left + last * each
            boxes.append((left, word.top, right, word.bottom))
        at += length + 1
    if not boxes:
        return (row.words[0].left, row.top, row.words[0].left, row.bottom)
    left, top, right, bottom = zip(*boxes)
    return min(left), min(top), max(right), max(bottom)


def _is_heading(text: str) -> bool:
    first = next(filter(str.isalpha, text), "")
    return (
        len(text.split()) <= _HEADING_WORDS
        and not first.islower()
        and "?" not in text
        and not text.endswith((".", ","))
        and bool(_HEADING.match(text))
        and not _gives_answer(text)
    )


def _gives_answer(text: str) -> str:
    """The answer in a row such as "Ans. (b)", if it is one."""
    match = _GIVES_ANSWER.match(text)
    return _given(text[match.end() :]) if match else ""


def _headings(rows: Sequence[Row]) -> list[int]:
    """The rows that begin another part of the paper."""
    found = []
    for index, row in enumerate(rows):
        if not _is_heading(row.text):
            continue
        # "Solution" below a question is about that one, unless numbers follow.
        below = rows[index + 1].text if index + 1 < len(rows) else ""
        if _GIVES_SOLUTION.match(row.text) and not any(
            label.match(below) for label in _LABELS.values()
        ):
            continue
        found.append(index)
    return found


def _pairs(text: str) -> list[tuple[int, str]]:
    """The answers in a text such as "1. (b)  2. (c)  3. 12.5", if it is a key.

    The numbers need not be in order, as the columns of a table are read across,
    but none may be left out.
    """
    if re.match(r"\W*[(\[]\s?\d", text):
        return []  # "(1) 171 (2) 85" are options
    text = re.sub(r"(?<=\d)\s?[.)\]:]+(?=\s|[(\[A-Da-d]|$)", " ", text)
    text = re.sub(r"(?<=\d)\s?[-–—=]+\s?(?=[(\[A-Da-d])", " ", text)
    text = re.sub(r"\b([A-Da-d])\s?[,&]\s?(?=[A-Da-d]\b)", r"\1", text)
    tokens = re.sub(r"[()\[\]|;:,]|\.(?!\d)", " ", text).split()
    numbers, answers = tokens[::2], tokens[1::2]
    if not answers or len(numbers) != len(answers):
        return []
    if not all(re.fullmatch(r"\d{1,3}", n) for n in numbers):
        return []
    if not all(map(_is_answer, answers)):
        return []
    known = sorted(map(int, numbers))
    if known != list(range(known[0], known[0] + len(known))):
        return []
    return list(zip(map(int, numbers), map(_tidy, answers)))


def _is_answer(text: str) -> bool:
    return bool(re.fullmatch(rf"[A-Da-d]{{1,4}}|{_NUMBER}", text))


def _tidy(answer: str) -> str:
    """ "a, c" as "AC", and a number with a plain minus."""
    answer = re.sub(r"\s|,|&|\band\b", "", answer).replace("−", "-")
    return answer.upper() if answer[:1].isalpha() else answer


_ROW_NAME = re.compile(
    r"\W*(?:q(?:ue|ues|uestion)?s?\W*(?:no\W*)?|ans(?:wers?)?\W*(?:key\W*)?|a\.\W*)",
    re.IGNORECASE,
)


def _table(numbers: str, answers: str) -> list[tuple[int, str]]:
    """The answers of two rows: the numbers, and the answers under them."""
    above = re.sub(r"[|.]", " ", _ROW_NAME.sub("", numbers, count=1)).split()
    below = re.sub(r"[|()\[\]]", " ", _ROW_NAME.sub("", answers, count=1)).split()
    if len(above) < 3 or len(above) != len(below):
        return []
    if not all(re.fullmatch(r"\d{1,3}", n) for n in above):
        return []
    known = [int(n) for n in above]
    if any(after - before != 1 for before, after in pairwise(known)):
        return []
    if not all(map(_is_answer, below)):
        return []
    return list(zip(known, map(_tidy, below)))


_KEY_ROW = re.compile(r"(?=.*\d)(?:[\d\s().,:;|/\[\]=−–—&-]|\b[A-Da-d]{1,4}\b)+")


def _key(rows: Sequence[Row]) -> tuple[list[dict[int, str]], set[int]]:
    """The answer keys, by the numbers of the questions, and the rows they are in."""
    keys: list[dict[int, str]] = []
    used: set[int] = set()
    asked_for = False
    index = 0

    def take(pairs: list[tuple[int, str]], first: int, end: int) -> None:
        for number, answer in pairs:
            if not keys or number in keys[-1]:
                keys.append({})
            keys[-1][number] = answer
        used.update(range(first, end))

    while index < len(rows):
        text = rows[index].text
        if _is_heading(text):
            asked_for = asked_for or bool(_SOLUTIONS.search(text))
            index += 1
            continue
        below = rows[index + 1].text if index + 1 < len(rows) else ""
        if pairs := _table(text, below):
            take(pairs, index, index + 2)
            index += 2
            continue
        end = index
        while end < len(rows) and _KEY_ROW.fullmatch(rows[end].text):
            end += 1
        if end == index:
            asked_for = asked_for and not _GIVES_SOLUTION.match(text)
            index += 1
            continue
        pairs = _pairs(" ".join(row.text for row in rows[index:end]))
        # Options look the same: "1. 5  2. 10", but there are only four. And a
        # solution can begin with the top of a fraction, as in "2. a".
        at_end = end == len(rows) or _is_heading(rows[end].text)
        if len(pairs) >= (1 if asked_for and at_end else _FEWEST_IN_KEY):
            take(pairs, index, end)
            index = end
        else:
            index += 1
    return keys, used


def _without_misread(key: dict[int, str]) -> None:
    """Leave out what a scan may have made of a letter, such as "(8)" for "(A)".

    Whole numbers as answers come many at a time, after those with options.
    """
    if not any(answer.isalpha() for answer in key.values()):
        return
    for letters, part in groupby(sorted(key), lambda n: key[n].isalpha()):
        numbers = list(part)
        zeros = any(re.match(r"0\d*$", key[n]) for n in numbers)
        if not letters and (len(numbers) < _FEWEST_NUMBERS or zeros):
            for number in numbers:
                del key[number]


def _chain(
    labels: Sequence[_Label], layout: _Layout, headings: Sequence[int]
) -> list[_Label]:
    """The longest row of numbers that go up by one."""
    best: list[float] = []
    before: list[int] = []
    by_number: dict[int, list[int]] = defaultdict(list)
    top, top_at = 0.0, -1
    for index, label in enumerate(labels):
        slot = layout.rows[label.row].slot
        near = layout.pages[layout.slots[slot].page].width * _ALIGNED
        score = 1.0 - (0.3 if label.number > 1 else 0) - min(index, 50) * _LATER
        came_from = -1
        for gap in range(_MOST_LEFT_OUT + 1):
            for other in by_number[label.number - 1 - gap][-8:]:
                last = labels[other]
                value = best[other] + 1 - _LEFT_OUT * gap
                if layout.rows[last.row].slot == slot and not (
                    abs(last.left - label.left) <= near
                    or abs(last.right - label.right) <= near
                ):
                    value -= _NOT_ALIGNED
                if other < index - 1 and labels[index - 1].number == last.number:
                    value -= _IN_A_LIST
                if value > score:
                    score, came_from = value, other
        if top_at >= 0:
            after = labels[top_at].row
            heading = bisect_right(headings, label.row) > bisect_right(headings, after)
            value = top + 1 - (_AFTER_HEADING if heading else _STARTS_AGAIN)
            if value > score:
                score, came_from = value, top_at
        best.append(score)
        before.append(came_from)
        by_number[label.number].append(index)
        if score > top:
            top, top_at = score, index
    chain, at = [], top_at
    while at >= 0:
        chain.append(labels[at])
        at = before[at]
    return chain[::-1]


def _runs(chain: Sequence[_Label]) -> list[list[_Label]]:
    """The chain, cut where its numbers start again."""
    runs: list[list[_Label]] = []
    for label in chain:
        if runs and 0 < label.number - runs[-1][-1].number <= _MOST_LEFT_OUT + 1:
            runs[-1].append(label)
        else:
            runs.append([label])
    return runs


def _with_unread(layout: _Layout, chain: Sequence[_Label]) -> list[_Label]:
    """The chain, with the numbers that a scan did not show clearly.

    Where numbers stand alone in the margin, as many rows that begin in the
    margin as there are numbers missing must be those numbers.
    """
    whole: list[_Label] = list(chain[:1])
    for before, after in pairwise(chain):
        missing = after.number - before.number - 1
        near = layout.pages[0].width * _ALIGNED
        if 0 < missing <= _MOST_LEFT_OUT:
            rows = [
                index
                for index in range(before.row + 1, after.row)
                if min(
                    abs(layout.rows[index].words[0].left - x.left)
                    for x in (before, after)
                )
                <= near
            ]
            if len(rows) == missing:
                for number, row in enumerate(rows, before.number + 1):
                    first = layout.rows[row].words[0]
                    end = len(first.text)
                    whole.append(
                        _Label(row, number, first.left, first.right, end, True)
                    )
        whole.append(after)
    return whole


def _best_chain(
    layout: _Layout, headings: Sequence[int], without: Collection[int] = ()
) -> tuple[str, list[_Label]]:
    """The style of the question numbers and all of them, leaving out some rows."""
    solved = [h for h in headings if _SOLUTIONS.search(layout.rows[h].text)]
    if 0 < len(solved) <= _MOST_SOLUTION_PARTS:
        # The solutions at the end may be numbered in a style of their own.
        first = {*without, *range(solved[0], len(layout.rows))}
        style, found = _longest_chain(layout, headings, first, _LABELS)
        whole = _longest_chain(layout, headings, without, _LABELS)
        # But a key can also stand below the first column, before more questions.
        longest = max(_runs(whole[1]), key=len, default=[])
        if len(found) > 1 and not (longest and longest[0].row < solved[0]):
            return _longest_chain(layout, headings, without, [style])
        return whole
    return _longest_chain(layout, headings, without, _LABELS)


def _longest_chain(
    layout: _Layout,
    headings: Sequence[int],
    without: Collection[int],
    styles: Iterable[str],
) -> tuple[str, list[_Label]]:
    best: tuple[str, list[_Label]] = ("", [])
    longest = 0
    for style in styles:
        labels = [x for x in layout.labels(style) if x.row not in without]
        chain = _chain(labels, layout, headings)
        # Four options after each question make many short runs, so the longest
        # run decides and not the number of labels.
        length = max(map(len, _runs(chain)), default=0)
        if length >= _FEWEST.get(style, 1) and length > longest:
            best, longest = (style, chain), length
    return best


def _two_columns(pages: Sequence[Page]) -> list[Optional[float]]:
    """For each page, where its second column starts, or None if it has one.

    Options side by side also begin under each other. So every place is tried,
    and the one counts with which the question numbers of the page follow on
    from one another, down the first column and then down the second.
    """
    scores: list[dict[float, float]] = []
    for page in pages:
        rows = _rows(0, page.words)
        scores.append(
            {
                gutter: _in_order(page, gutter)
                - _FOR_ACROSS * _across(rows, gutter, page)
                for gutter in _gutters(page)
            }
        )
    single = [_in_order(page, None) for page in pages]
    # A paper has its columns in the same place on every page, or nearly.
    near = pages[0].width * _ALIGNED if pages else 0

    def gain(place: float) -> float:
        return sum(
            max([0.0, *(s - one for at, s in page.items() if abs(at - place) <= near)])
            for page, one in zip(scores, single)
        )

    places = sorted({place for page in scores for place in page})
    usual = max(places, key=gain, default=None)
    if usual is None or gain(usual) <= 0:
        return [None for _ in pages]
    found: list[Optional[float]] = []
    for page, page_scores, one in zip(pages, scores, single):
        best, place = float(one), None
        for gutter, score in page_scores.items():
            if abs(gutter - usual) <= near:
                score += _LIKE_THE_OTHERS
            if score > best:
                best, place = score, gutter
        found.append(place)
    if sum(place is not None for place in found) * 3 < len(pages):
        return found
    # A page with the end of a long solution, say, has no numbers to go by.
    return [
        place or (usual if _fits(page, usual) else None)
        for page, place in zip(pages, found)
    ]


def _in_order(page: Page, gutter: Optional[float]) -> int:
    """How many numbers follow on from one another, and how many answers can be
    read in keys."""
    layout = _Layout([page], [gutter])
    keys, without = _key(layout.rows)
    count = sum(map(len, keys))
    # The questions may be on the same page as their solutions, which are not
    # printed in columns and have numbers of their own.
    parts = [(0, len(layout.rows))]
    solved = _solutions_at(layout.rows)
    if solved > 0:
        parts += [(0, solved), (solved, len(layout.rows))]
    for start, end in parts:
        longest = 0
        for style in _LABELS:
            labels = [
                label
                for label in layout.labels(style)
                if start <= label.row < end and label.row not in without
            ]
            runs = _runs(_chain(labels, layout, []))
            longest = max(longest, *map(len, runs), 0)
        count += longest
    return count


def _fits(page: Page, gutter: float) -> bool:
    rows = _rows(0, page.words)
    return _across(rows, gutter, page) <= _MOST_ACROSS


def _parts(
    layout: _Layout, run: Sequence[_Label], stops: Sequence[int]
) -> Iterable[tuple[_Label, int]]:
    """Each label of the run with the row at which its text ends."""
    for label in run:
        at = bisect_right(stops, label.row)
        yield label, stops[at] if at < len(stops) else len(layout.rows)


def _given(text: str) -> str:
    """The answer at the start of *text*, such as "(b) by symmetry"."""
    match = re.match(rf"\s?[\[(]?\s?({_ANSWER})\s?(?:[\])]|\.(?!\d)|$)", text, re.I)
    if not match:
        match = re.match(rf"\s?[\[(]?\s?({_ANSWER}|{_NUMBER})(?![\w.])", text)
    return _tidy(match.group(1)) if match else ""


def _solved(text: str) -> str:
    """The answer with which a solution opens, such as "(b) As v = at, ...".

    A letter without brackets may be part of a formula.
    """
    for line in text.split("\n")[:2]:
        match = re.match(rf"\s?[\[(]\s?({_ANSWER}|{_NUMBER})\s?[\])]", line, re.I)
        if match:
            return _tidy(match.group(1))
    return ""


def _read(layout: _Layout, label: _Label, end: int) -> Found:
    """The question of *label*, which ends before the row *end*."""
    rows = layout.rows
    hidden = label.end
    if label.unread:  # the rest of it may have been taken for a dash or a dot
        for word in rows[label.row].words[1:]:
            if any(map(str.isalnum, word.text)):
                break
            hidden += 1 + len(word.text)
    number = layout.box(label.row, 0, hidden)
    slot = layout.slots[rows[label.row].slot]
    found = Found(label.number, hide=[number._replace(left=slot.left)])
    last = end
    answers: list[str] = []
    for index in range(label.row, end):
        text = rows[index].text[label.end if index == label.row else 0 :]
        if index > label.row and (answer := _gives_answer(text)):
            answers.append(answer)
            last = min(last, index)
        elif index > label.row and _GIVES_SOLUTION.match(text):
            last = min(last, index)
        elif index < last and (inside := _answer_in(rows[index].text)):
            start, answer = inside
            answers.append(answer)
            found.hide.append(layout.box(index, start))
    # With two answers, one is of a question whose number was not found.
    if len(set(answers)) == 1:
        found.answer = answers[0]
    found.boxes = layout.between(layout.place(label.row), layout.place(last))
    if last < end:
        found.solution = layout.between(layout.place(last), layout.place(end))
    lines = [rows[index].text for index in range(label.row, last)]
    found.text = "\n".join([lines[0][label.end :].strip(), *lines[1:]])
    return found


def _answer_in(text: str) -> Optional[tuple[int, str]]:
    """Where a row gives the answer away at its end, such as "[Ans. 5]"."""
    for match in _ANSWER_INSIDE.finditer(text):
        answer = _given(text[match.end() :])
        if answer and match.start() and len(text) - match.end() < 25:
            return match.start(), answer
    return None


def find(pages: Sequence[Page]) -> list[Found]:
    """The questions on *pages*, in order, with the answers that are given."""
    layout = _Layout(pages, _two_columns(pages))
    rows = layout.rows
    headings = _headings(rows)
    passages = [
        index
        for index, row in enumerate(rows)
        if _PASSAGE.match(row.text) and len(row.words) <= 2 * _HEADING_WORDS
    ]
    keys, key_rows = _key(rows)
    if any(page.scanned for page in pages):
        for key in keys:
            _without_misread(key)
    chain = _with_unread(layout, _best_chain(layout, headings, key_rows)[1])
    if not chain:
        return []
    runs = _runs(chain)
    # Solutions may be numbered in another style than the questions.
    solutions_from = next(
        (h for h in headings if h > chain[-1].row and _SOLUTIONS.search(rows[h].text)),
        None,
    )
    if solutions_from is not None:
        rest = key_rows | set(range(solutions_from))
        runs += _runs(_with_unread(layout, _best_chain(layout, headings, rest)[1]))
    starts = [label.row for run in runs for label in run]
    stops = sorted({*starts, *headings, *passages, *key_rows})

    questions: list[list[Found]] = []
    solutions: list[list[Found]] = []
    last_row = 0
    for run in runs:
        said = [rows[h].text for h in headings if last_row < h < run[0].row]
        parts = [_read(layout, label, end) for label, end in _parts(layout, run, stops)]
        solved = sum(bool(re.match(r"\s?[\[(][A-Da-d1-4][\])]", p.text)) for p in parts)
        if questions and (any(map(_SOLUTIONS.search, said)) or solved * 2 > len(parts)):
            if len(parts) > 1 or len(questions[-1]) == 1:
                solutions.append(parts)
        else:
            _add_passages(layout, parts, run, passages, starts)
            for part, following in pairwise(parts):
                part.missing = list(range(part.number + 1, following.number))
                if part.missing:  # the answer may be of one of those
                    part.answer = ""
            questions.append(parts)
        last_row = run[-1].row
    _give_answers(questions, keys, solutions)
    return [question for run in questions for question in run if question.boxes]


def _add_passages(
    layout: _Layout,
    parts: Sequence[Found],
    run: Sequence[_Label],
    passages: Sequence[int],
    starts: Sequence[int],
) -> None:
    """Put a passage in front of each question that is about it."""
    for row in passages:
        at = bisect_right(starts, row)
        if at == len(starts):
            continue
        following = starts[at]
        text = " ".join(r.text for r in layout.rows[row : min(row + 2, following)])
        named = _RANGE.search(text)
        first = next((label.number for label in run if label.row == following), None)
        if first is None:
            continue
        low, high = map(int, named.groups()) if named else (first, first)
        if not (low == first and low <= high <= low + 10):
            low = high = first
        boxes = layout.between(layout.place(row), layout.place(following))
        lines = "\n".join(r.text for r in layout.rows[row:following])
        for part in parts:
            if low <= part.number <= high:
                part.boxes = boxes + part.boxes
                part.text = f"{lines}\n{part.text}"


def _give_answers(
    questions: Sequence[Sequence[Found]],
    keys: Sequence[dict[int, str]],
    solutions: Sequence[Sequence[Found]],
) -> None:
    def of_run(runs: Sequence[dict], index: int) -> dict:
        if len(runs) == len(questions):
            return runs[index]
        if len(questions) == 1:  # a key in several tables, or with a gap
            return {number: x for run in reversed(runs) for number, x in run.items()}
        return {}

    parts = [{part.number: part for part in run} for run in solutions]
    for index, run in enumerate(questions):
        answers, solved = of_run(keys, index), of_run(parts, index)
        for question in run:
            if part := solved.get(question.number):
                question.solution = part.boxes + part.solution
                question.hide_in_solution = part.hide[:1]
                question.answer = question.answer or part.answer or _solved(part.text)
            question.answer = answers.get(question.number) or question.answer
            # A scan can show the letter A as the number 4 or 8.
            if options_in(question.text) and not re.fullmatch(
                r"[A-D]{1,4}|[1-4]", question.answer
            ):
                question.answer = ""


def options_in(text: str) -> str:
    """The names of the options in a question: "ABCD", "1234", or "".

    One of the four may be missing: a scan often shows one as something else.
    """
    for names in ("ABCD", "1234"):
        place, seen = 0, 0
        for name in names:
            either = f"[{name}{name.lower()}]"
            match = re.search(
                rf"(?:\({either}\)|(?<![\w.]){either}[).](?!\d))", text[place:]
            )
            if match:
                place, seen = place + match.end(), seen + 1
        if seen >= 3:
            return names
    return ""


__all__ = [
    "UNREAD",
    "Box",
    "Found",
    "Page",
    "Word",
    "find",
    "margins",
    "options_in",
]
