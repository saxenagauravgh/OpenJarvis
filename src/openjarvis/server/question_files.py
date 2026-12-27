"""Reads a file of questions and cuts each question out of its pages.

Nothing leaves this computer. A page that has no text to copy is read with
Tesseract, which only has to find the question numbers and the answer key.
"""

from __future__ import annotations

import io
import os
import re
import shutil
import statistics
import subprocess
import tempfile
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path
from typing import NamedTuple, Optional

import numpy as np
from PIL import Image, ImageFilter

from openjarvis.practice.find_questions import (
    UNREAD,
    Box,
    Found,
    Page,
    Word,
    find,
    margins,
)
from openjarvis.server import ocr
from openjarvis.server.pdf_text import _is_legacy

#: The first this many pages are read.
MOST_PAGES = 100
_POINTS = 72
_A4_WIDTH = 595.0
#: Darker than this is ink. Watermarks and yellowed paper are lighter.
_INK = 150
#: Of the page: longer lines are its frame, or stand between two columns.
_FRAME = 0.4
_RULE = 0.6
#: In pixels: longer lines belong to a table. Fractions and roots are shorter.
_LINE_ACROSS = 260
_LINE_DOWN = 90
#: Room left around a picture, and the least height of one, in pixels.
_ROOM = 6
_LEAST = 8
#: How far above its number a question may begin, as tall fractions do.
_LIFT = 70
_GAP = 4
_GRAYS = 16
#: In pixels: less ink than this, this far from the rest, is dust.
_SPECK = 60
_APART = 25
#: Of ordinary print: from the top of a letter to its foot, in points.
_LETTER = 7.5
#: Of the height of a letter: a gap that parts two words.
_SPACE = 0.15
#: A page with fewer words is not looked at more closely.
_FEW_WORDS = 20
#: "31.1fA=", where a scan has "31. If A =".
_IF = re.compile(r"(?<![1-9])1f(?![a-z])|(?<=\d[.)])1f")
_LABEL = re.compile(r"(?:Q\.?)?[\[(]?\d{1,3}[.)\]]+", re.IGNORECASE)


class NoQuestions(ValueError):
    """Why nothing could be taken from the file, in words for the user."""


@dataclass(slots=True)
class Picture:
    """A piece of a page as a PNG, and how wide it is on paper, in points."""

    png: bytes
    width: float


@dataclass(slots=True)
class Cut:
    """A question that was found, with its pictures."""

    found: Found
    question: list[Picture] = field(default_factory=list)
    solution: list[Picture] = field(default_factory=list)


@dataclass(slots=True)
class Source:
    """An open file: how many pages it has, and each of them as a picture."""

    data: bytes
    mime: str
    pages: int
    #: Points for each pixel, where the file does not say how large it is.
    scale: float = 0.0

    def image(self, index: int) -> tuple[Image.Image, float]:
        """A page in shades of gray, and the points that one pixel stands for."""
        image, dpi = ocr._page_image(self.data, self.mime, index)
        if dpi:
            return image, _POINTS / dpi
        return image, self.scale or _A4_WIDTH / image.width


def open_source(data: bytes, mime: str) -> Source:
    try:
        return Source(data, mime, ocr._page_count(data, mime))
    except Exception as exc:
        raise NoQuestions(
            "This file could not be opened. It may be damaged or need a password."
        ) from exc


# ---------------------------------------------------------------------------
# Words
# ---------------------------------------------------------------------------


def _printed_words(data: bytes, index: int) -> Optional[Page]:
    """The words of a PDF page, unless it has no text that can be used."""
    import pypdfium2 as pdfium
    import pypdfium2.raw as raw

    with ocr._pdfium_lock:
        document = pdfium.PdfDocument(data)
        try:
            page = document[index]
            if _is_legacy(page, pdfium.PdfTextObj):
                return None
            # The same size as the picture of the page, so that places agree.
            scale = ocr._page_scale(*page.get_size())
            width, height = (max(1, round(side * scale)) for side in page.get_size())
            place = pdfium.PdfPosConv(page, (0, 0, width, height, 0)).to_bitmap
            layer = page.get_textpage()
            letters = []
            for at in range(layer.count_chars()):
                char = chr(raw.FPDFText_GetUnicode(layer, at) or 32)
                if char.isspace() or not char.isprintable():
                    continue
                boxes = []
                for loose in (False, True):  # its ink, and the room it takes up
                    left, bottom, right, top = layer.get_charbox(at, loose=loose)
                    one, other = place(left, bottom), place(right, top)
                    boxes += [*map(min, one, other), *map(max, one, other)]
                letters.append(_Letter(char, *boxes[:5], boxes[6]))
            layer.close()
            picture = next(page.get_objects([raw.FPDF_PAGEOBJ_IMAGE]), None)
            page.close()
        finally:
            document.close()
    words = _join(letters)
    # A page with only a short table is not a scan, but one with only a stamp is.
    if not words or (picture and ocr.is_empty_page("".join(w.text for w in words))):
        return None
    return Page(width, height, _without_watermark(words))


class _Letter(NamedTuple):
    char: str
    left: float
    top: float
    right: float
    bottom: float
    #: Where the room begins and ends that it takes up in its line.
    begins: float
    ends: float


def _join(letters: Sequence[_Letter]) -> list[Word]:
    """The words, by the gaps between the letters.

    The spaces of a PDF do not tell: some have one inside a number, and there is
    none between the cells of a table.
    """
    heights = [x.bottom - x.top for x in letters if x.char.isalnum()]
    size = statistics.median(heights) if heights else 1
    words: list[Word] = []
    current: list[_Letter] = []

    def close() -> None:
        if current:
            text, left, top, right, bottom, *_ = zip(*current)
            words.append(
                Word("".join(text), min(left), min(top), max(right), max(bottom))
            )
            current.clear()

    for letter in letters:
        if current:
            last = current[-1]
            gap = letter.begins - last.ends
            text = "".join(x.char for x in current)
            if (
                not -4 * size < gap <= size * _SPACE
                or letter.top > last.bottom + size / 2
                or letter.bottom < last.top - size / 2
                # "12.A body" is a number and a word, but 12.5 is not.
                or (
                    _LABEL.fullmatch(text)
                    and not (letter.char.isdigit() or letter.char in ".)]")
                )
            ):
                close()
        current.append(letter)
    close()
    return words


def _without_watermark(words: list[Word]) -> list[Word]:
    """Huge letters across the page would hold all its rows together."""
    if not words:
        return words
    usual = statistics.median(word.bottom - word.top for word in words)
    return [word for word in words if word.bottom - word.top <= 6 * max(usual, 1)]


def _scanned_words(source: Source, index: int) -> Page:
    image, dpi = ocr._page_image(source.data, source.mime, index)
    image = _without_frame(_clean(image))
    read = ocr.words_of(_without_lines(image), dpi)
    words = [Word(_IF.sub("If", text), *place) for text, *place in read]
    words = _without_watermark(words)
    page = Page(image.width, image.height, words, scanned=True)
    _read_margins(image, dpi, page)
    if not dpi and words and not source.scale:
        # A photo or a screenshot: go by the size of its letters.
        letter = statistics.median(word.bottom - word.top for word in words)
        source.scale = min(_LETTER / max(letter, 1), _A4_WIDTH / image.width)
    return page


def _without_lines(image: Image.Image) -> Image.Image:
    """The page without the lines of its tables, which hide what is in the cells.

    Only for reading: the pictures keep their tables.
    """

    gray = np.array(image)
    dark = gray < _INK
    for ink, white, length in (
        (dark, gray, _LINE_ACROSS),
        (dark.T, gray.T, _LINE_DOWN),
    ):
        if ink.shape[1] <= length:
            continue
        # Where *length* dark pixels stand side by side, and then all of those.
        total = np.cumsum(np.pad(ink, ((0, 0), (1, 0))), axis=1, dtype=np.int32)
        starts = total[:, length:] - total[:, :-length] >= length * 0.97
        spread = np.cumsum(
            np.pad(starts, ((0, 0), (1, length))), axis=1, dtype=np.int32
        )
        end = np.arange(ink.shape[1]) + 1
        line = spread[:, end] - spread[:, np.maximum(end - length, 0)] > 0
        white[line] = 255
    return Image.fromarray(gray)


def _read_margins(image: Image.Image, dpi: Optional[int], page: Page) -> None:
    """Add the numbers in front of the text, which Tesseract often passes over."""

    if len(page.words) < _FEW_WORDS:
        return
    letter = statistics.median(word.bottom - word.top for word in page.words)
    dark = np.asarray(image) < _INK
    marks: list[Box] = []
    for _, left, top, right, bottom, _ in margins(page):
        strip = dark[int(top) : int(bottom), int(left) : int(right)]
        inked = np.flatnonzero(strip.sum(axis=1) > 1)
        for lines in np.split(inked, np.flatnonzero(np.diff(inked) > 3) + 1):
            if not 0.5 * letter < len(lines) < 2.5 * letter:
                continue
            columns = np.flatnonzero(strip[lines[0] : lines[-1] + 1].any(axis=0))
            place = (columns[0], lines[0], columns[-1] + 1, lines[-1] + 1)
            corner = (int(left), int(top)) * 2
            mark = Box(0, *(float(a + b) for a, b in zip(place, corner)))
            if not any(_touch(mark, Word("", *other[1:5])) for other in marks):
                marks.append(mark)
    # What was read there as a dash or a dot is one of these numbers.
    read = [w for w in page.words if any(map(str.isdigit, w.text))]
    marks = [mark for mark in marks if not any(_touch(mark, word) for word in read)]
    if not marks:
        return
    # All of them one under another, so that they are read in one go.
    line = int(3 * letter)
    slip = Image.new("L", (int(8 * letter), line * len(marks)), 255)
    for index, mark in enumerate(marks):
        slip.paste(
            image.crop(tuple(map(int, mark[1:5]))), (line // 2, index * line + 9)
        )
    found = ocr.words_of(
        slip, dpi, "--psm", "6", "-c", "tessedit_char_whitelist=0123456789.()Q"
    )
    texts: dict[int, str] = {}
    for text, _, top, _, bottom in found:
        index = int((top + bottom) / 2 // line)
        texts[index] = texts.get(index, "") + text
    page.words = [w for w in page.words if not any(_touch(m, w) for m in marks)]
    for index, mark in enumerate(marks):
        page.words.append(Word(texts.get(index) or UNREAD, *mark[1:5]))


def _touch(mark: Box, word: Word) -> bool:
    return (
        word.left < mark.right
        and word.right > mark.left
        and word.top < mark.bottom
        and word.bottom > mark.top
        and word.right < mark.right + (mark.right - mark.left)
    )


def _clean(image: Image.Image) -> Image.Image:
    """A scan or photo with even, white paper and level lines."""

    small = image.resize((max(1, image.width // 16), max(1, image.height // 16)))
    paper = small.filter(ImageFilter.MaxFilter(5)).filter(ImageFilter.GaussianBlur(4))
    paper = np.asarray(paper.resize(image.size), dtype=np.float32)
    even = np.asarray(image, dtype=np.float32) / np.maximum(paper, 40) * 255
    image = Image.fromarray(np.clip(even * 1.06, 0, 255).astype(np.uint8))
    return image.rotate(_slant(image), Image.Resampling.BICUBIC, fillcolor=255)


def _slant(image: Image.Image) -> float:
    """By how many degrees to turn the page so that its lines are level.

    Then the blank strips between the lines are blankest, and the sums of ink
    from row to row differ most.
    """

    width = min(image.width, 700)
    small = image.resize((width, max(1, image.height * width // image.width)))
    ink = Image.fromarray(255 - np.asarray(small))

    def sharpness(angle: float) -> float:
        turned = np.asarray(ink.rotate(angle), dtype=np.float32)
        return float(np.square(np.diff(turned.sum(axis=1))).sum())

    rough = max((n / 2 for n in range(-10, 11)), key=sharpness)
    return max((rough + n / 10 for n in range(-5, 6)), key=sharpness)


def _without_frame(image: Image.Image) -> Image.Image:
    """The page without its frame and the line between its columns."""

    gray = np.array(image)
    dark = gray < _INK
    for line in np.flatnonzero(dark.mean(axis=0) > _FRAME):
        gray[:, max(line - 2, 0) : line + 3] = 255
    for line in np.flatnonzero(dark.mean(axis=1) > _RULE):
        gray[max(line - 2, 0) : line + 3, :] = 255
    return Image.fromarray(gray)


# ---------------------------------------------------------------------------
# Pictures
# ---------------------------------------------------------------------------


class _Ink:
    """The page as numbers, for cutting pictures out of it."""

    def __init__(self, image: Image.Image, points: float, scanned: bool) -> None:

        self.gray = np.array(image)
        self.points = points
        self.scanned = scanned

    def lift(self, box: Box, place: float) -> int:
        """The blank strip above *place*, where one question can be cut off."""
        at = max(int(place), 0)
        strip = self.gray[max(at - _LIFT, 0) : at, int(box.left) : int(box.right)]
        inked = (strip < _INK).any(axis=1)
        blank = 0
        for up, dark in enumerate(inked[::-1]):
            blank = 0 if dark else blank + 1
            if blank == _GAP:
                return at - up + _GAP // 2 - 1
        return max(at - 2, 0)

    def sink(self, box: Box, place: float) -> int:
        """Below *place*, where the header that ends there is over."""
        at = max(int(place), 0)
        strip = self.gray[at : at + _LIFT, int(box.left) : int(box.right)]
        blank = np.flatnonzero(~(strip < _INK).any(axis=1))
        return at + int(blank[0]) if len(blank) else at

    def erase(self, box: Box) -> None:
        top, bottom = int(box.top) - 2, int(box.bottom) + 3
        left, right = int(box.left) - 2, int(box.right) + 2
        self.gray[max(top, 0) : bottom, max(left, 0) : right] = 255

    def cut(self, box: Box) -> Optional[Picture]:

        piece = self.gray[
            max(int(box.top), 0) : int(box.bottom),
            max(int(box.left), 0) : int(box.right),
        ]
        dark = piece < _INK
        # On a scan one dark pixel in a line can be anything. On a typed page it
        # can be the thin line of a blank to fill in.
        least = 2 if self.scanned else 1
        rows = _without_specks(dark.sum(axis=1), least)
        columns = _without_specks(dark.sum(axis=0), least)
        if not len(rows) or not len(columns) or rows[-1] - rows[0] < _LEAST:
            return None
        piece = piece[
            max(rows[0] - _ROOM, 0) : rows[-1] + _ROOM + 1,
            max(columns[0] - _ROOM, 0) : columns[-1] + _ROOM + 1,
        ]
        step = 255 / (_GRAYS - 1)
        few = (np.round(np.round(piece / step) * step)).astype(np.uint8)
        out = io.BytesIO()
        image = Image.fromarray(few).quantize(_GRAYS)
        image.save(out, format="PNG", optimize=True)
        return Picture(out.getvalue(), round(piece.shape[1] * self.points, 1))


def _without_specks(ink: np.ndarray, least: int) -> np.ndarray:
    """The lines that have ink in them, without specks at either end.

    A speck is dust, or a crumb of what stands beside the question.
    """
    lines = np.flatnonzero(ink >= least)
    parts = np.split(lines, np.flatnonzero(np.diff(lines) > _APART) + 1)
    while parts and len(parts[0]) and ink[parts[0]].sum() < _SPECK:
        parts.pop(0)
    while parts and len(parts[-1]) and ink[parts[-1]].sum() < _SPECK:
        parts.pop()
    return np.concatenate(parts) if parts else lines[:0]


def _ink(source: Source, index: int, scanned: bool) -> _Ink:
    image, points = source.image(index)
    whole = _without_frame(_clean(image) if scanned else image)
    return _Ink(whole, points, scanned)


def take_questions(
    source: Source, progress: Callable[[int, int], None] = lambda done, of: None
) -> list[Cut]:
    """Every question of the file, as pictures, with the answers it gives."""
    count = min(source.pages, MOST_PAGES)
    pages: list[Page] = []
    scanned: list[bool] = []
    for index in range(count):
        page = None
        if source.mime == ocr.PDF_MIME:
            page = _printed_words(source.data, index)
        scanned.append(page is None)
        if page is None:
            if ocr.tesseract_path() is None:
                raise NoQuestions(
                    "This file is a scan or a photo. To read those, Jarvis needs "
                    "the free program Tesseract, which is not on this computer."
                )
            page = _scanned_words(source, index)
        pages.append(page)
        progress(index + 1, count)
    cuts = [Cut(found) for found in find(pages)]
    for index in range(count):
        _cut_page(source, index, scanned[index], cuts)
    return [cut for cut in cuts if cut.question]


def _cut_page(source: Source, index: int, scanned: bool, cuts: Sequence[Cut]) -> None:
    jobs = []
    for cut in cuts:
        found = cut.found
        for boxes, hide, into in (
            (found.boxes, found.hide, cut.question),
            (found.solution, found.hide_in_solution, cut.solution),
        ):
            here = [box for box in boxes if box.page == index]
            if here:
                jobs.append((here, [box for box in hide if box.page == index], into))
    if not jobs:
        return
    ink = _ink(source, index, scanned)
    # First find all the places to cut at: the numbers are part of the ink.
    lifted = [
        [
            box._replace(
                top=(ink.lift if box.at_row else ink.sink)(box, box.top),
                bottom=ink.lift(box, box.bottom),
            )
            for box in here
        ]
        for here, _, _ in jobs
    ]
    for _, hide, _ in jobs:
        for box in hide:
            ink.erase(box)
    for boxes, (_, _, into) in zip(lifted, jobs):
        into += filter(None, map(ink.cut, boxes))


def _is_scan(source: Source, index: int) -> bool:
    return source.mime != ocr.PDF_MIME or _printed_words(source.data, index) is None


def page_picture(source: Source, index: int) -> tuple[bytes, int, int]:
    """A page as a PNG, as it is before it is cut, with its width and height."""
    image = Image.fromarray(_ink(source, index, _is_scan(source, index)).gray)
    return ocr._encode(image, "PNG"), image.width, image.height


def cut_by_hand(
    source: Source, frames: Sequence[tuple[int, float, float, float, float]]
) -> list[Picture]:
    """The parts of the pages that the user drew a frame around.

    A frame is the page and its left, top, right and bottom, as shares of the
    width and height of the page.
    """
    pictures = []
    for index, left, top, right, bottom in frames:
        ink = _ink(source, index, _is_scan(source, index))
        height, width = ink.gray.shape
        picture = ink.cut(
            Box(index, left * width, top * height, right * width, bottom * height)
        )
        if picture:
            pictures.append(picture)
    return pictures


# ---------------------------------------------------------------------------
# Files
# ---------------------------------------------------------------------------

_OFFICE = (
    "/Applications/LibreOffice.app/Contents/MacOS/soffice",
    "/opt/homebrew/bin/soffice",
    "/usr/local/bin/soffice",
    r"C:\Program Files\LibreOffice\program\soffice.exe",
)
_OFFICE_SECONDS = 180


def as_pages(data: bytes) -> tuple[bytes, str]:
    """The file as a PDF or a picture, with its type, told by its content."""
    from openjarvis.server.attachments import MAX_IMAGE_PIXELS, _image_mime

    if not data:
        raise NoQuestions("This file is empty.")
    if mime := _image_mime(data[:16]):
        try:
            with Image.open(io.BytesIO(data)) as image:
                pixels = image.width * image.height
        except Exception as exc:
            raise NoQuestions(
                "This picture could not be opened. It may be damaged."
            ) from exc
        if pixels > MAX_IMAGE_PIXELS:
            raise NoQuestions("This picture has too many pixels. Resize it first.")
        return data, mime
    if data.lstrip(b"\xef\xbb\xbf \t\r\n").startswith(b"%PDF-"):
        return data, ocr.PDF_MIME
    # A Word file is a ZIP, and an older one an OLE file.
    if data.startswith((b"PK\x03\x04", b"\xd0\xcf\x11\xe0")):
        return _word_as_pdf(data), ocr.PDF_MIME
    raise NoQuestions("Jarvis can take questions from a PDF, a picture or a Word file.")


def _word_as_pdf(data: bytes) -> bytes:
    """A Word file as PDF, with LibreOffice if it is on this computer."""
    office = shutil.which("soffice") or next(
        (path for path in _OFFICE if os.path.isfile(path)), None
    )
    advice = NoQuestions(
        "Open this Word file, save it as a PDF, and add the PDF here. Then the "
        "formulas stay as they are."
    )
    if office is None:
        raise advice
    suffix = ".docx" if data.startswith(b"PK") else ".doc"
    with tempfile.TemporaryDirectory(prefix="jarvis-questions-") as folder:
        place = Path(folder)
        (place / f"questions{suffix}").write_bytes(data)
        try:
            subprocess.run(
                [
                    office,
                    # Its own settings, so that an open LibreOffice is no obstacle.
                    f"-env:UserInstallation={(place / 'settings').as_uri()}",
                    "--headless",
                    "--convert-to",
                    "pdf:writer_pdf_Export",
                    "--outdir",
                    folder,
                    str(place / f"questions{suffix}"),
                ],
                capture_output=True,
                stdin=subprocess.DEVNULL,
                timeout=_OFFICE_SECONDS,
                check=False,
            )
            return (place / "questions.pdf").read_bytes()
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise advice from exc


__all__ = [
    "MOST_PAGES",
    "Cut",
    "NoQuestions",
    "Picture",
    "Source",
    "as_pages",
    "cut_by_hand",
    "open_source",
    "page_picture",
    "take_questions",
]
