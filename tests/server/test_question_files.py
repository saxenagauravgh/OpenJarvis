"""Finding the questions of a file and cutting them out as pictures."""

from __future__ import annotations

import io

import pytest

pytest.importorskip("pypdfium2")
pytest.importorskip("PIL")

import numpy as np  # noqa: E402
from PIL import Image  # noqa: E402

from openjarvis.practice import find_questions as finder  # noqa: E402
from openjarvis.server import ocr  # noqa: E402
from openjarvis.server import question_files as files  # noqa: E402
from tests.server.question_pdf import paper, pdf, question  # noqa: E402

KEY = {n: "ABCD"[n % 4] for n in range(1, 9)}


def _cuts(data: bytes) -> list[files.Cut]:
    return files.take_questions(files.open_source(data, ocr.PDF_MIME))


def _ink(picture: files.Picture) -> int:
    return int(
        (np.asarray(Image.open(io.BytesIO(picture.png)).convert("L")) < 128).sum()
    )


@pytest.mark.parametrize("columns", [1, 2])
def test_every_question_is_found_with_its_answer(columns):
    cuts = _cuts(paper(columns))
    assert {c.found.number: c.found.answer for c in cuts} == KEY
    assert [c.found.number for c in cuts] == list(KEY)
    for cut in cuts:
        assert finder.options_in(cut.found.text) == "ABCD"
        assert not cut.found.missing and not cut.solution
        (picture,) = cut.question
        # As wide as the text is on paper, so that it is printed at its own size.
        assert 100 < picture.width < 300 and _ink(picture) > 500


def test_the_number_is_not_in_the_picture():
    # The sheet gives the question a number of its own.
    (first, _) = _cuts(pdf([question(1, 40, 90) + question(2, 40, 300)]))
    (alone,) = files.cut_by_hand(
        files.open_source(pdf([question(1, 40, 90)[1:]]), ocr.PDF_MIME),
        [(0, 0, 0, 1, 1)],
    )
    assert _ink(first.question[0]) == _ink(alone)
    assert first.question[0].width == alone.width


def test_a_thin_blank_to_fill_in_is_no_speck():
    page = Image.new("L", (800, 200), 255)
    pixels = np.asarray(page).copy()
    pixels[50:70, 50:300] = 0  # the question, and "____." after it
    pixels[68:69, 340:440] = 0
    pixels[66:69, 444:447] = 0
    box = finder.Box(0, 0, 0, 800, 200)
    typed, scanned = (
        files._Ink(Image.fromarray(pixels), 0.36, scan).cut(box) for scan in (0, 1)
    )
    assert typed.width == pytest.approx((447 - 50 + 2 * files._ROOM) * 0.36, abs=1)
    # On a scan so little ink can be anything, and a crumb is never kept.
    assert scanned.width < typed.width
    pixels[60:66, 700:706] = 0
    again = files._Ink(Image.fromarray(pixels), 0.36, False).cut(box)
    assert again.width == typed.width


def test_a_question_can_go_on_in_the_next_column():
    rows = question(1, 40, 90) + question(2, 40, 700)[:3]
    rows += [(332, 90, "(A) 2 m"), (332, 106, "(B) 3 m"), (332, 122, "(C) 4 m")]
    rows += question(3, 310, 200) + question(4, 310, 320) + question(5, 310, 440)
    cuts = {c.found.number: c for c in _cuts(pdf([rows]))}
    assert list(cuts) == [1, 2, 3, 4, 5]
    assert len(cuts[2].question) == 2 and "(C) 4 m" in cuts[2].found.text


def test_solutions_are_cut_apart_from_the_questions():
    asked = [x for n in (1, 2, 3) for x in question(n, 40, 80 + n * 90)]
    solved = [(200, 60, "HINTS AND SOLUTIONS")]
    for n, letter in ((1, "B"), (2, "D"), (3, "A")):
        solved += [
            (40, 40 + n * 60, f"{n}. ({letter}) By the law of motion."),
            (62, 56 + n * 60, "So the value follows at once."),
        ]
    cuts = _cuts(pdf([asked, solved]))
    assert [c.found.answer for c in cuts] == ["B", "D", "A"]
    assert all(len(c.solution) == 1 for c in cuts)


def test_an_answer_below_a_question_is_not_shown():
    rows = []
    for n in (1, 2, 3):
        rows += question(n, 40, n * 120) + [(62, n * 120 + 64, "Answer: (C)")]
    cuts = _cuts(pdf([rows]))
    assert [c.found.answer for c in cuts] == ["C"] * 3
    assert all("Answer" not in c.found.text for c in cuts)
    without = _cuts(pdf([[r for r in rows if "Answer" not in r[2]]]))
    assert [_ink(c.question[0]) for c in cuts] == [_ink(c.question[0]) for c in without]


def test_numbers_inside_a_question_are_no_questions():
    rows = question(1, 40, 90)
    rows += [(40, 200, "2."), (62, 200, "Which of these statements are correct?")]
    for n, text in enumerate(("Energy is conserved.", "Momentum is.", "Mass is."), 1):
        rows.append((62, 200 + 16 * n, f"{n}. {text}"))
    rows += [(62, 270, "(A) 1 and 2"), (200, 270, "(B) 2 and 3"), (330, 270, "(C) all")]
    rows += question(3, 40, 320) + question(4, 40, 420)
    cuts = {c.found.number: c.found for c in _cuts(pdf([rows]))}
    assert list(cuts) == [1, 2, 3, 4] and "Momentum" in cuts[2].text


def test_a_number_that_was_not_found_is_told_and_no_answer_is_guessed():
    rows = []
    for n in range(1, 6):
        rows += question(n, 40, n * 120)[n == 3 :]  # the third without its number
        rows.append((62, n * 120 + 64, f"Answer: ({'ABCDA'[n - 1]})"))
    cuts = {c.found.number: c.found for c in _cuts(pdf([rows]))}
    assert list(cuts) == [1, 2, 4, 5]
    # Question 3 is still in the picture of question 2.
    assert cuts[2].missing == [3] and cuts[2].answer == ""
    assert cuts[1].answer == "A" and cuts[4].answer == "D"


@pytest.mark.parametrize(
    ("rows", "answers"),
    [
        (["1. (b)  2. (c)  3. 12.5  4. (a)  5. (a, c)"], "B C 12.5 A AC"),
        (["1-B  2-C  3-D  4-A  5-B"], "B C D A B"),
        # A row can end between a number and its answer.
        (["1. (A) 2. (B) 3.", "(C) 4. (D) 5. (A)"], "A B C D A"),
        (["Q. 1 2 3 4 5", "Ans. A C 4 B D"], "A C 4 B D"),
        # Options look like a key, but their answers are never taken.
        (["(1) 171 (2) 85 (3) 99 (4) 197 (5) 3"], ""),
        (["1. (A) 2. (B) 4. (C) 5. (D) 6. (A)"], ""),
    ],
)
def test_answer_keys(rows, answers):
    found = [finder.Row(0, [], text) for text in ("ANSWER KEY", *rows)]
    keys, _ = finder._key(found)
    given = [key[number] for key in keys for number in sorted(key)]
    assert given == answers.split()


def test_a_misread_letter_in_the_key_of_a_scan_is_left_out():
    key = dict(enumerate("AB8C", 1)) | {5: "00", 6: "D"}
    key |= {7: "25", 8: "3", 9: "12", 10: "7"}  # whole numbers come many at a time
    finder._without_misread(key)
    assert key == {1: "A", 2: "B", 4: "C", 6: "D", 7: "25", 8: "3", 9: "12", 10: "7"}


def test_a_part_can_be_cut_out_by_hand():
    source = files.open_source(paper(), ocr.PDF_MIME)
    png, width, height = files.page_picture(source, 0)
    assert Image.open(io.BytesIO(png)).size == (width, height)
    first = (0, 0.05, 80 / 842, 0.9, 150 / 842)
    (picture,) = files.cut_by_hand(source, [first])
    (found, *_) = files.take_questions(source)
    # The frame has the number in it as well.
    assert found.question[0].width < picture.width < found.question[0].width + 40
    assert files.cut_by_hand(source, [(0, 0.9, 0.5, 1.0, 0.6)]) == []


def test_only_files_with_pages_are_taken(monkeypatch):
    assert files.as_pages(paper())[1] == "application/pdf"
    out = io.BytesIO()
    Image.new("L", (40, 40), 255).save(out, "PNG")
    assert files.as_pages(out.getvalue())[1] == "image/png"
    for data in (b"", b"only words", b"\x89PNG\r\n\x1a\nbroken"):
        with pytest.raises(files.NoQuestions):
            files.as_pages(data)
    monkeypatch.setattr(files.shutil, "which", lambda name: None)
    monkeypatch.setattr(files, "_OFFICE", ())
    with pytest.raises(files.NoQuestions, match="save it as a PDF"):
        files.as_pages(b"PK\x03\x04 a Word file")
    with pytest.raises(files.NoQuestions, match="could not be opened"):
        files.open_source(b"%PDF-1.4 broken", ocr.PDF_MIME)


def test_a_scan_needs_tesseract(monkeypatch):
    out = io.BytesIO()
    Image.new("L", (400, 600), 255).save(out, "PNG")
    monkeypatch.setattr(ocr, "tesseract_path", lambda: None)
    with pytest.raises(files.NoQuestions, match="Tesseract"):
        files.take_questions(files.open_source(out.getvalue(), "image/png"))


@pytest.mark.skipif(ocr.tesseract_path() is None, reason="needs Tesseract")
def test_a_scan_is_read_and_cut():
    pages = files.open_source(paper(), ocr.PDF_MIME)
    images = [
        Image.open(io.BytesIO(files.page_picture(pages, n)[0]))
        .convert("L")
        .rotate(0.5, fillcolor=255)
        for n in range(3)
    ]
    out = io.BytesIO()
    images[0].save(out, "PDF", save_all=True, append_images=images[1:], resolution=200)
    cuts = _cuts(out.getvalue())
    assert [c.found.number for c in cuts] == list(KEY)
    # An answer may be missing, but never wrong.
    assert all(c.found.answer in ("", KEY[c.found.number]) for c in cuts)
