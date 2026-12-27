"""Word files made from what the app shows: real equations, lists and pictures."""

from __future__ import annotations

import base64
import io
import struct
import zlib

import pytest

docx = pytest.importorskip("docx")

from docx.oxml.ns import qn  # noqa: E402

from openjarvis.server import word_file  # noqa: E402


def made(page: str):
    return docx.Document(io.BytesIO(word_file.make("Test", page)))


def formula(math: str, display: bool = False) -> str:
    page = (
        f'<span class="katex"><math><semantics><mrow>{math}</mrow></semantics></math>'
    )
    page += "</span>"
    return f'<div class="katex-display">{page}</div>' if display else f"<p>{page}</p>"


def equation(math: str):
    """The one equation in a document, as Word keeps it."""
    [found] = made(formula(math)).element.body.iter(qn("m:oMath"))
    return found


def shape(part) -> str:
    """An equation written short: f(num(a) den(b))."""
    name = part.tag.split("}")[1]
    if name == "r":
        return part.find(qn("m:t")).text.replace("\u200b", "0")
    inside = [shape(kid) for kid in part if not kid.tag.endswith("Pr")]
    return f"{name}({' '.join(inside)})"


def png(width: int, height: int) -> str:
    def chunk(kind: bytes, data: bytes) -> bytes:
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    head = struct.pack(">IIBBBBB", width, height, 8, 0, 0, 0, 0)
    rows = zlib.compress((b"\0" + b"\xff" * width) * height)
    data = b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", head)
    data += chunk(b"IDAT", rows) + chunk(b"IEND", b"")
    return "data:image/png;base64," + base64.b64encode(data).decode()


PHANTOM = '<mpadded width="0px"><mphantom><mi>X</mi></mphantom></mpadded>'


def pulled(number: str) -> str:
    return f'<mpadded lspace="-1width" width="0px"><mn>{number}</mn></mpadded>'


@pytest.mark.parametrize(
    ("math", "expected"),
    [
        ("<mfrac><mi>a</mi><mi>b</mi></mfrac>", "f(num(a) den(b))"),
        ("<msup><mi>x</mi><mn>2</mn></msup>", "sSup(e(x) sup(2))"),
        ("<msqrt><mi>x</mi></msqrt>", "rad(deg() e(x))"),
        ("<msup><mn>30</mn><mo>∘</mo></msup>", "30 °"),
        ("<mi>x</mi><mo>∈\u0338</mo><mi>A</mi>", "x ∉ A"),
        ("<mn>30</mn><msup><mrow/><mo>∘</mo></msup><mi>C</mi>", "30 ° C"),
        ('<mi>x</mi><mo>∈</mo><mi mathvariant="double-struck">R</mi>', "x ∈ ℝ"),
        # A name written over a sign, as in \overset
        (
            "<mo><mover><mo><mo>=</mo></mo><mtext>def</mtext></mover></mo>",
            "limUpp(e(=) lim(def))",
        ),
        # A limit has its name above and stands before what it is taken of.
        (
            "<munder><mrow><mi>lim</mi><mo>\u2061</mo></mrow><mi>x</mi></munder>"
            "<mi>f</mi>",
            "func(fName(limLow(e(lim) lim(x))) e(f))",
        ),
        (
            "<msub><mrow><mi>lim</mi><mo>\u2061</mo></mrow><mi>x</mi></msub><mi>f</mi>",
            "func(fName(limLow(e(lim) lim(x))) e(f))",
        ),
        # H2O: the 2 is written on the H before it.
        (
            f'<mi mathvariant="normal">H</mi><msub>{PHANTOM}<mn>2</mn></msub>'
            '<mi mathvariant="normal">O</mi>',
            "sSub(e(H) sub(2)) O",
        ),
        # 14C and 238U: the numbers are written before the letter.
        (
            f"<msubsup>{PHANTOM}<mphantom/><mphantom><mn>14</mn></mphantom></msubsup>"
            f"<msubsup>{PHANTOM}<mrow/>{pulled('14')}</msubsup>"
            '<mi mathvariant="normal">C</mi>',
            "sSup(e(0) sup(14)) C",
        ),
        (
            f"<mo>+</mo><msubsup>{PHANTOM}{pulled('92')}{pulled('238')}</msubsup>"
            '<mi mathvariant="normal">U</mi>',
            "+ sPre(sub(92) sup(238) e(U))",
        ),
        ("<msup><mrow/><mi>n</mi></msup><mi>C</mi>", "sSup(e(0) sup(n)) C"),
        # The letters of a symbol are one piece, so that they stand together.
        (
            '<mi mathvariant="normal">N</mi><mi mathvariant="normal">a</mi>',
            "Na",
        ),
    ],
)
def test_formulas_become_equations(math, expected):
    assert " ".join(shape(part) for part in equation(math)) == expected


def test_a_formula_that_cannot_be_read_stands_as_it_was_typed(monkeypatch):
    def broken(node):
        raise AttributeError

    monkeypatch.setattr(word_file, "_formula", broken)
    page = '<p>So <span class="katex"><math><semantics><mi>x</mi><annotation>x_1'
    page += "</annotation></semantics></math></span> is known.</p>"
    assert made(page).paragraphs[0].text == "So x_1 is known."


def test_no_part_of_an_equation_is_an_empty_box():
    table = "<mtable><mtr><mtd><mi>a</mi></mtd><mtd></mtd></mtr></mtable>"
    assert shape(equation(table)[0]) == "m(mr(e(a) e(0)))"


def test_equal_signs_stand_under_each_other():
    table = (
        '<mtable columnalign="right left" columnspacing="0em"><mtr>'
        "<mtd><mi>v</mi></mtd><mtd><mo>=</mo><mi>u</mi></mtd></mtr></mtable>"
    )
    look = equation(table)[0].find(qn("m:mPr"))
    assert [side.get(qn("m:val")) for side in look.iter(qn("m:mcJc"))] == [
        "right",
        "left",
    ]
    assert look.find(qn("m:cGp")).get(qn("m:val")) == "0"


def test_a_numbered_formula_keeps_its_number():
    table = (
        '<mtable width="100%"><mtr><mtd></mtd><mtd><mi>x</mi></mtd><mtd></mtd>'
        "<mtd><mtext>(1)</mtext></mtd></mtr></mtable>"
    )
    assert "".join(shape(part) for part in equation(table)) == "x\u2003(1)"


def test_a_formula_on_its_own_line_is_in_the_middle():
    [found] = made(formula("<mi>x</mi>", display=True)).element.body.iter(
        qn("m:oMathPara")
    )
    assert (
        found.find(f"{qn('m:oMathParaPr')}/{qn('m:jc')}").get(qn("m:val")) == "center"
    )


def test_text_keeps_its_look_and_its_spaces():
    [line] = made(
        "<p><strong>Remember:</strong> <em>slowly</em>, <del>no</del>"
        "<button>Copy</button><span data-no-print>hidden</span></p>"
    ).paragraphs
    assert line.text == "Remember: slowly, no"
    looks = {run.text: (run.bold, run.italic, run.font.strike) for run in line.runs}
    assert looks["Remember:"] == (True, None, None)
    assert looks["slowly"] == (None, True, None)
    assert looks["no"] == (None, None, True)


def test_every_list_counts_for_itself():
    document = made(
        "<ol><li>a<ul><li>inside</li></ul></li><li>b</li></ol>"
        '<ol start="5"><li><p>c</p></li></ol>'
    )
    places = [p._p.pPr.numPr for p in document.paragraphs]
    assert [p.text for p in document.paragraphs] == ["a", "inside", "b", "c"]
    assert [place.ilvl.val for place in places] == [0, 1, 0, 0]
    numbers = [place.numId.val for place in places]
    assert numbers[0] == numbers[2] and len(set(numbers)) == 3
    numbering = document.part.numbering_part.element
    [start] = numbering.num_having_numId(numbers[3]).iter(qn("w:startOverride"))
    assert start.val == 5


SHEET = """
<div><h1>Worksheet 3: Motion</h1>
<div><p>Name: ____ &nbsp; Date: ____</p></div>
<ol>
<li class="sheet-question"><h2>Physics</h2>
 <div class="flex"><span>1.</span>
 <div><p class="whitespace-pre-wrap">Find v.
Take g = 10.</p>
 <p>A) 1</p><div class="sheet-space"></div><p>Answer: ____ m/s</p></div></div></li>
<li class="sheet-question">
 <div class="flex"><span>2.</span><div><p>Find s.</p></div></div></li>
</ol></div>
"""


def test_the_questions_of_a_worksheet_are_a_list_that_can_be_edited():
    document = made(SHEET)
    texts = [p.text for p in document.paragraphs]
    assert texts[0] == "Worksheet 3: Motion"
    assert texts[2:] == [
        "Physics",
        "Find v.\nTake g = 10.",
        "A) 1",
        "",
        "Answer: ____ m/s",
        "Find s.",
    ]
    numbered = [p for p in document.paragraphs if p._p.xpath("w:pPr/w:numPr")]
    assert [p.text[:6] for p in numbered] == ["Find v", "Find s"]
    assert len({p._p.pPr.numPr.numId.val for p in numbered}) == 1
    # A question is not torn apart at the end of a page, but the next may start there.
    together = [bool(p.paragraph_format.keep_with_next) for p in document.paragraphs]
    assert together[3:] == [True, True, True, False, False]


def test_a_picture_is_as_wide_as_it_was_shown():
    page = f'<figure><img alt="Graph" width="300" src="{png(900, 600)}"></figure>'
    [picture] = made(page).inline_shapes
    assert picture.width.cm == pytest.approx(300 / 96 * 2.54, abs=0.01)
    assert picture.width / picture.height == pytest.approx(1.5, abs=0.01)


def test_a_question_can_be_a_picture():
    cut = f'<img alt="Question 2" width="600" src="{png(1800, 300)}">'
    document = made(SHEET.replace("<p>Find s.</p>", cut))
    question = document.paragraphs[-1]
    assert question._p.xpath("w:pPr/w:numPr") and question._p.xpath(".//pic:pic")
    # Its number stands at the top, and there is room beside it on the line.
    assert question._p.xpath("w:pPr/w:textAlignment/@w:val") == ["top"]
    section = document.sections[0]
    room = section.page_width - section.left_margin - section.right_margin
    [picture] = document.inline_shapes
    assert picture._inline.get("distL") == picture._inline.get("distR") == "0"
    assert picture.width < room - docx.shared.Cm(0.75)


@pytest.mark.parametrize(
    "source",
    [
        "",
        "https://example.com/a.png",
        "file:///etc/passwd",
        "data:image/png;base64,AAAA",
    ],
)
def test_other_pictures_are_named_and_never_fetched(source):
    document = made(f'<p><img alt="Circuit" src="{source}"></p>')
    assert document.paragraphs[0].text == "[Circuit]"
    assert not document.inline_shapes


def test_the_page_is_a4_and_a_table_stays_a_table():
    document = made(
        "<table><tr><th>Name</th></tr><tr><td>Force</td></tr></table>"
        '<div class="code-block-wrapper"><div><span>python</span></div>'
        "<pre><code>a\n  b</code></pre></div>"
    )
    page = document.sections[0]
    assert (round(page.page_width.cm, 1), round(page.page_height.cm, 1)) == (21, 29.7)
    [table] = document.tables
    assert [cell.text for cell in table.columns[0].cells] == ["Name", "Force"]
    assert "a\n  b" in [p.text for p in document.paragraphs]
    assert "python" not in [p.text for p in document.paragraphs]
