"""Answers and worksheets, as the app shows them, turned into a Word document.

Takes the HTML that would go on paper. Formulae become real Word equations, made
from the MathML that KaTeX puts beside every formula, so they can be edited, and
lists become real lists, so that the numbers stay right when one is taken out.
"""

from __future__ import annotations

import base64
import binascii
import io
import logging
import re
import unicodedata
from typing import Any, Optional

from docx import Document
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.image.exceptions import UnrecognizedImageError
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Cm, Pt, RGBColor
from lxml import html as lxml_html

logger = logging.getLogger("openjarvis.server.tutor")

_PICTURE = re.compile(r"^data:image/(?:png|jpeg);base64,([A-Za-z0-9+/=\s]+)$")
#: As wide as the text beside the number of a question.
_WIDEST = Cm(15.8)
#: How far each level of a list is moved in.
_STEP = 0.75
_PIXELS_PER_CM = 96 / 2.54
#: Marks that steer a program but have no shape of their own.
_INVISIBLE = dict.fromkeys(map(ord, "\u2061\u2062\u2063\u2064\u200b\ufeff"))
#: Stands where Word would show an empty box to be filled in.
_NOTHING = "\u200b"
#: Letters of number sets, which every program shows, and other kinds of letters.
_SETS = dict(zip("CNPQRZ", "ℂℕℙℚℝℤ"))
_KINDS = {"double-struck": "double-struck", "script": "script", "fraktur": "fraktur"}
_LIMIT_NAMES = {"lim", "max", "min", "sup", "inf", "lim sup", "lim inf"}
_CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")
_ACCENTS = {"^": "\u0302", "ˆ": "\u0302", "~": "\u0303", "˜": "\u0303"}
_ACCENTS |= {"→": "\u20d7", "⃗": "\u20d7", "˙": "\u0307", "¨": "\u0308"}
_BARS = ("‾", "¯", "ˉ")
_BRACES = {"⏟": "bot", "⏞": "top"}
_SUMS = "∑∏∫∬∭∮⋃⋂"
#: Where the sum or integral ends.
_ENDS = ("=", "+", "−", "-", "≈", "≠", "<", ">", "≤", "≥", "→", "⇒", ",")
_LIMITS = {"munderover": ("sub", "sup"), "msubsup": ("sub", "sup")}
_LIMITS |= {"munder": ("sub",), "msub": ("sub",)}
_SCRIPTS = ("msub", "msup", "msubsup")
_BLOCKS = {"p", "ul", "ol", "table", "pre", "blockquote", "hr", "figure", "div"}
_BLOCKS |= {"section", "h1", "h2", "h3", "h4", "h5", "h6"}


# -- formulae ---------------------------------------------------------------


def _m(tag: str, *children: Any, **values: str) -> Any:
    element = OxmlElement(f"m:{tag}")
    for name, value in values.items():
        element.set(qn(f"m:{name}"), value)
    element.extend(children)
    return element


def _classes(node: Any) -> list[str]:
    return (node.get("class") or "").split()


def _letters(text: str, style: str = "") -> list[Any]:
    text = _CONTROL.sub("", text.translate(_INVISIBLE)).replace("\xa0", " ")
    # Makes one sign of an ∈ and the line through it.
    text = unicodedata.normalize("NFC", text)
    return [_run(text, style)] if text else []


def _run(text: str, style: str = "") -> Any:
    run = _m("r")
    if style == "text":
        run.append(_m("rPr", _m("nor")))
    elif style in _KINDS:
        run.append(_m("rPr", _m("scr", val=style), _m("sty", val="p")))
    elif style:
        run.append(_m("rPr", _m("sty", val=style)))
    letters = _m("t")
    letters.text = text
    letters.set("{http://www.w3.org/XML/1998/namespace}space", "preserve")
    run.append(letters)
    return run


def _is_text(part: Any) -> bool:
    return (
        part.tag == qn("m:r") and part.find(f"{qn('m:rPr')}/{qn('m:nor')}") is not None
    )


def _joined(parts: list[Any]) -> list[Any]:
    """*parts* with "N" and "a" beside each other made one "Na"."""
    made: list[Any] = []
    for part in parts:
        if made and _is_text(part) and _is_text(made[-1]):
            made[-1].find(qn("m:t")).text += part.find(qn("m:t")).text
        else:
            made.append(part)
    return made


def _sign(node: Any) -> str:
    return (node.text or "").strip() if node.tag == "mo" else ""


def _fence(node: Any) -> str:
    return _sign(node) if node.get("fence") == "true" else ""


def _brackets(begin: str, end: str, inside: list[Any]) -> list[Any]:
    look = _m("dPr", _m("begChr", val=begin), _m("endChr", val=end))
    return [_m("d", look, _m("e", *inside))]


def _is_bar(node: Any) -> bool:
    return node.tag == "mi" and (node.text or "") in ("∣", "∥")


def _limits(node: Any) -> Optional[tuple[str, dict[str, Any]]]:
    """The sign and limits of a sum or integral, or ``None`` for anything else."""
    kids = list(node)
    sign = _sign(kids[0]) if kids else ""
    if node.tag in _LIMITS and sign and sign in _SUMS:
        return sign, dict(zip(_LIMITS[node.tag], kids[1:]))
    return None


def _row(nodes: list[Any]) -> list[Any]:
    """The parts of a row, joined where Word wants one part around another."""
    begin, end = (_fence(nodes[0]), _fence(nodes[-1])) if nodes else ("", "")
    if len(nodes) >= 2 and (begin or end):
        # Brackets have to grow with what is in them. One side may be missing.
        inner = nodes[1 if begin else 0 : -1 if end else None]
        return _brackets(begin.replace("∣", "|"), end.replace("∣", "|"), _row(inner))
    made: list[Any] = []
    at = 0
    while at < len(nodes):
        node = nodes[at]
        at += 1
        if _is_bar(node):
            close = next((i for i in range(at, len(nodes)) if _is_bar(nodes[i])), 0)
            if close > at:
                bar = "|" if node.text == "∣" else "‖"
                made += _brackets(bar, bar, _row(nodes[at:close]))
                at = close + 1
                continue
        if limits := _limits(node):
            # What is summed goes inside: up to the next = or +.
            stop = at
            while stop < len(nodes) and _sign(nodes[stop]) not in _ENDS:
                stop += 1
            if stop > at:
                made.append(_sum(*limits, _row(nodes[at:stop])))
                at = stop
                continue
        if _is_limit(node) and at < len(nodes):
            name = _m(
                "limLow", _m("e", *_formula(node[0])), _m("lim", *_formula(node[1]))
            )
            made.append(_m("func", _m("fName", name), _m("e", *_formula(nodes[at]))))
            at += 1
            continue
        if node.tag in _SCRIPTS and _is_empty(node[0]) and not _is_degree(node):
            if all(_is_empty(script) for script in node[1:]):
                continue  # it only keeps room for the next one
            if _is_before(node) and at < len(nodes):
                made += _before(node, nodes[at])
                at += 1
                continue
            parts = _formula(node)
            # Chemistry: the 2 of H2 is written beside the H, not on it.
            base = made.pop() if made else _run(_NOTHING)
            parts[0].find(qn("m:e")).append(base)
            made += parts
            continue
        made += _formula(node)
    return _joined(made)


def _is_degree(node: Any) -> bool:
    return (
        node.tag == "msup"
        and len(node) == 2
        and "".join(node[1].itertext()).strip() == "∘"
    )


def _is_limit(node: Any) -> bool:
    """Whether *node* is "lim" or the like with what is written below it."""
    if node.tag not in ("munder", "msub") or len(node) != 2:
        return False
    name = "".join(node[0].itertext()).translate(_INVISIBLE).replace("\u2009", " ")
    return name.strip() in _LIMIT_NAMES


def _is_empty(node: Any) -> bool:
    """Whether nothing of *node* can be seen."""
    if node.tag == "mphantom":
        return True
    text = (node.text or "").translate(_INVISIBLE).strip()
    return not text and all(_is_empty(child) for child in node)


def _is_before(node: Any) -> bool:
    """Whether the numbers of *node* belong to what follows, as in ¹⁴C."""
    pulled = any(p.get("lspace") == "-1width" for p in node.iter("mpadded"))
    return pulled or (node[0].tag == "mrow" and not len(node[0]))


def _before(node: Any, owner: Any) -> list[Any]:
    scripts = {"msub": ("sub",), "msup": ("sup",), "msubsup": ("sub", "sup")}[node.tag]
    found = {n: _formula(k) for n, k in zip(scripts, node[1:]) if not _is_empty(k)}
    if len(found) == 2:
        ends = [_m(name, *found[name]) for name in ("sub", "sup")]
        return [_m("sPre", *ends, _m("e", *_formula(owner)))]
    ((name, script),) = found.items()
    single = _m(f"s{name.capitalize()}", _m("e", _run(_NOTHING)), _m(name, *script))
    return [single, *_formula(owner)]


def _sum(sign: str, limits: dict[str, Any], inside: list[Any]) -> Any:
    where = "subSup" if sign in "∫∬∭∮" else "undOvr"
    look = _m("naryPr", _m("chr", val=sign), _m("limLoc", val=where))
    for name in ("sub", "sup"):
        if name not in limits:
            look.append(_m(f"{name}Hide", val="1"))
    ends = [
        _m(name, *(_formula(limits[name]) if name in limits else []))
        for name in ("sub", "sup")
    ]
    return _m("nary", look, *ends, _m("e", *inside))


def _over(base: Any, mark: Any) -> list[Any]:
    sign = _sign(mark)
    inside = _m("e", *_formula(base))
    if sign in _BARS:
        return [_m("bar", _m("barPr", _m("pos", val="top")), inside)]
    if sign in _BRACES:
        return [_brace(sign, inside)]
    if sign in _ACCENTS and base.tag in ("mi", "mn", "mrow", "mtext"):
        return [_m("acc", _m("accPr", _m("chr", val=_ACCENTS[sign])), inside)]
    above = _formula(mark)
    return [_m("limUpp", inside, _m("lim", *above))] if above else _formula(base)


def _brace(sign: str, inside: Any) -> Any:
    side = _m("pos", val=_BRACES[sign])
    return _m("groupChr", _m("groupChrPr", _m("chr", val=sign), side), inside)


def _formula(node: Any) -> list[Any]:
    """Word's equation parts for one MathML element."""
    tag, kids = node.tag, [k for k in node if isinstance(k.tag, str)]

    def part(name: str, index: int) -> Any:
        return _m(name, *(_formula(kids[index]) if index < len(kids) else []))

    if tag in ("mi", "mo", "mn", "mtext") and kids:
        return _row(kids)
    if tag == "mi":
        text, look = (node.text or ""), node.get("mathvariant") or ""
        if look == "double-struck" and text in _SETS:
            return _letters(_SETS[text], "p")
        if look in _KINDS:
            return _letters(text, look)
        if look == "normal":
            return _letters(text, "text")
        name = len(text.strip()) > 1 and not look
        return _letters(text, "b" if "bold" in look else "p" if name else "")
    if tag == "mo":
        return _letters(node.text or "")
    if tag == "mn":
        return _letters(node.text or "", "p")
    if tag in ("mtext", "ms"):
        return _letters(node.text or "", "text")
    if tag == "mspace":
        width = node.get("width") or "0"
        return [] if width.startswith(("0", "-")) else _letters(" ", "text")
    if tag in ("mphantom", "annotation"):
        return []
    if tag == "semantics":
        return _formula(kids[0]) if kids else []
    if tag == "mfrac":
        thick = (node.get("linethickness") or "1").strip()
        look = [_m("fPr", _m("type", val="noBar"))] if thick.startswith("0") else []
        return [_m("f", *look, part("num", 0), part("den", 1))]
    if tag == "msqrt":
        hide = _m("radPr", _m("degHide", val="1"))
        return [_m("rad", hide, _m("deg"), _m("e", *_row(kids)))]
    if tag == "mroot":
        return [_m("rad", part("deg", 1), part("e", 0))]
    if tag == "msup":
        if _is_degree(node):
            return [*_formula(kids[0]), *_letters("°", "text")]
        return [_m("sSup", part("e", 0), part("sup", 1))]
    if tag == "msub":
        return [_m("sSub", part("e", 0), part("sub", 1))]
    if tag == "msubsup":
        return [_m("sSubSup", part("e", 0), part("sub", 1), part("sup", 2))]
    if tag == "munder":
        if len(kids) == 2 and _sign(kids[1]) in _BRACES:
            return [_brace(_sign(kids[1]), part("e", 0))]
        return [_m("limLow", part("e", 0), part("lim", 1))]
    if tag == "munderover":
        below = _m("limLow", part("e", 0), part("lim", 1))
        return [_m("limUpp", _m("e", below), part("lim", 2))]
    if tag == "mover" and len(kids) == 2:
        return _over(*kids)
    if tag == "menclose" and "box" in (node.get("notation") or ""):
        return [_m("borderBox", _m("e", *_row(kids)))]
    if tag == "menclose" and "strike" in (node.get("notation") or ""):
        hidden = (
            _m(f"hide{side}", val="1") for side in ("Top", "Bot", "Left", "Right")
        )
        up = "strikeBLTR" if "updiagonal" in node.get("notation") else "strikeH"
        look = _m("borderBoxPr", *hidden, _m(up, val="1"))
        return [_m("borderBox", look, _m("e", *_row(kids)))]
    if tag == "mtable":
        return _matrix(node, kids)
    return _row(kids)


def _matrix(node: Any, rows: list[Any]) -> list[Any]:
    if node.get("width") == "100%":
        # A formula with its number at the edge of the page: \\tag{1}
        made = [_row(list(cell)) for row in rows for cell in row]
        formula, *number = [cell for cell in made if cell] or [[]]
        return [*formula, *_letters("\u2003", "text"), *sum(number, [])]
    made = [
        _m("mr", *(_m("e", *(_row(list(c)) or [_run(_NOTHING)])) for c in row))
        for row in rows
        if len(row)
    ]
    if not made:
        return []
    look = _m("mPr")
    if not (node.get("columnspacing") or "1").strip("0em "):
        # The two sides of an = that is written under another =.
        look.extend([_m("cGpRule", val="3"), _m("cGp", val="0")])
    sides = (node.get("columnalign") or "").split()
    columns = _m("mcs")
    for at in range(max(len(row) for row in made)):
        side = sides[at] if at < len(sides) else "center"
        columns.append(_m("mc", _m("mcPr", _m("count", val="1"), _m("mcJc", val=side))))
    look.append(columns)
    return [_m("m", look, *made)]


def _equation(node: Any) -> Optional[Any]:
    """The Word equation for one KaTeX formula, if it can be read."""
    math = next(node.iter("math"), None)
    if math is None:
        return None
    try:
        parts = _formula(math)
    except Exception:  # noqa: BLE001 - one formula must not cost the whole file
        logger.warning("A formula could not be made for Word", exc_info=True)
        return None
    return _m("oMath", *parts) if parts else None


def _source(node: Any) -> str:
    """A formula as it was typed, for when it cannot be an equation."""
    typed = next(node.iter("annotation"), None)
    return node.text_content() if typed is None else typed.text_content()


# -- text -------------------------------------------------------------------


def _write(paragraph: Any, text: Optional[str], look: frozenset[str]) -> None:
    text = _CONTROL.sub("", text or "")
    if "code" not in look and "lines" not in look:
        text = re.sub(r"[ \t\r\n]+", " ", text)
        if not paragraph.runs and not len(paragraph._p.findall(qn("m:oMath"))):
            text = text.lstrip()
    if not text:
        return
    run = paragraph.add_run(text)
    run.bold = run.font.cs_bold = "bold" in look or None
    run.italic = run.font.cs_italic = "italic" in look or None
    run.font.strike = "strike" in look or None
    run.font.superscript = "sup" in look or None
    run.font.subscript = "sub" in look or None
    if "code" in look:
        run.font.name = "Menlo"
        run.font.size = Pt(9.5)


_LOOKS = {"strong": "bold", "b": "bold", "th": "bold", "em": "italic", "i": "italic"}
_LOOKS |= {"code": "code", "pre": "code", "sup": "sup", "sub": "sub"}
_LOOKS |= {"del": "strike", "s": "strike"}
#: What the classes of the app's own pages mean on paper.
_CLASS_LOOKS = {"print-question": "bold", "font-semibold": "bold"}
_CLASS_LOOKS |= {"whitespace-pre-wrap": "lines"}


def _look(node: Any, look: frozenset[str] = frozenset()) -> frozenset[str]:
    mine = [_LOOKS.get(node.tag), *(_CLASS_LOOKS.get(c) for c in _classes(node))]
    return look.union(name for name in mine if name)


def _is_hidden(node: Any) -> bool:
    return (
        node.tag in ("button", "script", "style", "svg")
        or node.get("data-no-print") is not None
    )


def _picture(paragraph: Any, node: Any) -> None:
    found = _PICTURE.match(node.get("src") or "")
    try:
        data = base64.b64decode(found[1]) if found else b""
        shape = paragraph.add_run().add_picture(io.BytesIO(data))
    except (binascii.Error, ValueError, OSError, UnrecognizedImageError):
        _write(paragraph, f"[{node.get('alt') or 'Picture'}]", frozenset({"italic"}))
        return
    for side in "TBLR":
        # LibreOffice adds a margin where none is given.
        shape._inline.set(f"dist{side}", "0")
    if (node.get("width") or "").isdigit() and shape.width:
        # Pictures are sent sharper than they are shown.
        shown = Cm(int(node.get("width")) / _PIXELS_PER_CM)
        shape.height = int(shape.height * shown / shape.width)
        shape.width = shown
    if shape.width > _WIDEST:
        shape.height = int(shape.height * _WIDEST / shape.width)
        shape.width = _WIDEST


def _inline(paragraph: Any, node: Any, look: frozenset[str] = frozenset()) -> None:
    """Write what is inside *node*, but not what follows it."""
    _write(paragraph, node.text, look)
    for child in node:
        if isinstance(child.tag, str):
            _one(paragraph, child, look)
        _write(paragraph, child.tail, look)


def _one(paragraph: Any, node: Any, look: frozenset[str]) -> None:
    if "katex" in _classes(node):
        equation = _equation(node)
        if equation is not None:
            paragraph._p.append(equation)
        else:
            _write(paragraph, _source(node), look)
    elif node.tag == "br":
        paragraph.add_run().add_break()
    elif node.tag == "img":
        _picture(paragraph, node)
    elif node.tag == "input":
        _write(paragraph, "☑ " if node.get("checked") is not None else "☐ ", look)
    elif not _is_hidden(node):
        _inline(paragraph, node, _look(node, look))


# -- blocks -----------------------------------------------------------------


def _table(document: Any, node: Any) -> None:
    rows = [[c for c in row if c.tag in ("td", "th")] for row in node.iter("tr")]
    rows = [row for row in rows if row]
    if not rows:
        return
    table = document.add_table(len(rows), max(map(len, rows)), style="Table Grid")
    for r, row in enumerate(rows):
        for c, cell in enumerate(row):
            bold = frozenset({"bold"}) if cell.tag == "th" else frozenset()
            _inline(table.cell(r, c).paragraphs[0], cell, bold)
    document.add_paragraph()


#: The kinds of lists: their number in the file, and what stands before a line.
_NUMBERS, _BULLETS, _QUESTIONS = 90, 91, 92


def _w(tag: str, *children: Any, **values: Any) -> Any:
    element = OxmlElement(f"w:{tag}")
    for name, value in values.items():
        element.set(qn(f"w:{name}"), str(value))
    element.extend(children)
    return element


def _twips(cm: float) -> int:
    return round(cm * 1440 / 2.54)


def _add_list_kinds(document: Any) -> None:
    numbering = document.part.numbering_part.element
    first = numbering.find(qn("w:num"))
    for kind in (_NUMBERS, _BULLETS, _QUESTIONS):
        abstract = _w("abstractNum", abstractNumId=kind)
        abstract.append(_w("multiLevelType", val="multilevel"))
        for level in range(9):
            sign = "•–"[level % 2] if kind == _BULLETS else f"%{level + 1}."
            place = _w("ind", left=_twips(_STEP * (level + 1)), hanging=_twips(0.6))
            layout = _w(
                "lvl",
                _w("start", val=1),
                _w("numFmt", val="bullet" if kind == _BULLETS else "decimal"),
                _w("lvlText", val=sign),
                _w("lvlJc", val="left"),
                _w("pPr", place),
                ilvl=level,
            )
            if kind == _QUESTIONS:
                layout.append(_w("rPr", _w("b")))
            abstract.append(layout)
        first.addprevious(abstract)


def _new_list(document: Any, kind: int, level: int = 0, start: int = 1) -> int:
    """A list that begins to count at *start*, whatever came before it."""
    made = document.part.numbering_part.element.add_num(kind)
    made.add_lvlOverride(ilvl=level).add_startOverride(start)
    return made.numId


def _in_list(paragraph: Any, number: int, level: int = 0) -> None:
    place = paragraph._p.get_or_add_pPr().get_or_add_numPr()
    place.get_or_add_ilvl().val = level
    place.get_or_add_numId().val = number


def _count(text: Optional[str]) -> int:
    found = re.match(r"\s*(\d{1,6})", text or "")
    return int(found[1]) if found else 1


def _list(document: Any, node: Any, depth: int) -> None:
    items = [item for item in node if item.tag == "li"]
    if any("sheet-question" in _classes(item) for item in items):
        _questions(document, items)
        return
    level = min(depth, 8)
    kind = _NUMBERS if node.tag == "ol" else _BULLETS
    number = _new_list(document, kind, level, _count(node.get("start")))
    for item in items:
        paragraph = document.add_paragraph()
        _in_list(paragraph, number, level)
        paragraph.paragraph_format.space_after = Pt(3)
        _flow(document, item, depth + 1, paragraph)


def _questions(document: Any, items: list[Any]) -> None:
    """The questions of a worksheet, each kept together on one page."""
    number = 0
    body = document.element.body
    for item in items:
        if (subject := item.find("h2")) is not None:
            _inline(document.add_heading(level=2), subject)
        count, asked = item.find("div")
        number = number or _new_list(
            document, _QUESTIONS, start=_count(count.text_content())
        )
        begin = len(body) - 1  # the last part of the body is the page's own layout
        paragraph = document.add_paragraph()
        _in_list(paragraph, number)
        # The number stands at the top of a question that is a picture.
        paragraph._p.get_or_add_pPr().append(_w("textAlignment", val="top"))
        _flow(document, asked, 1, paragraph)
        for made in body[begin : len(body) - 2]:
            if made.tag == qn("w:p"):
                made.get_or_add_pPr().get_or_add_keepNext()


def _is_block(node: Any) -> bool:
    return isinstance(node.tag, str) and (
        node.tag in _BLOCKS or "katex-display" in _classes(node)
    )


def _flow(document: Any, node: Any, depth: int = 0, first: Any = None) -> None:
    """Write *node*, whose text and blocks may be mixed. *first* is used up first."""
    current = first

    def line() -> Any:
        nonlocal current
        if current is None:
            current = document.add_paragraph()
            if depth:
                current.paragraph_format.left_indent = Cm(0.75 * depth)
        return current

    look = _look(node)
    if (node.text or "").strip():
        _write(line(), node.text, look)
    for child in node:
        if _is_block(child):
            if _is_hidden(child):
                continue
            # A list item often holds one paragraph: it stays beside the number.
            if child.tag == "p" and current is not None and current is first:
                _inline(current, child, _look(child, look))
            else:
                _block(document, child, depth)
            current = None
        elif isinstance(child.tag, str) and not _is_hidden(child):
            _one(line(), child, look)
        # A lone space counts between two words, but not between two blocks.
        if (child.tail or "").strip() or (child.tail and current is not None):
            _write(line(), child.tail, look)


def _block(document: Any, node: Any, depth: int) -> None:
    tag, classes = node.tag, _classes(node)
    if "katex-display" in classes:
        _display(document.add_paragraph(), node)
    elif "code-block-wrapper" in classes:
        # Without the line that names the language.
        for code in node.iter("pre"):
            _block(document, code, depth)
    elif "sheet-space" in classes:
        document.add_paragraph().paragraph_format.space_after = Cm(1.5)
    elif tag == "figure":
        _figure(document, node)
    elif tag[0] == "h" and tag[1:].isdigit():
        _inline(document.add_heading(level=min(int(tag[1:]), 5)), node)
    elif tag in ("ul", "ol"):
        _list(document, node, depth)
    elif tag == "table":
        _table(document, node)
    elif tag == "pre":
        _inline(document.add_paragraph(), node, frozenset({"code"}))
    elif tag == "hr":
        document.add_paragraph()
    elif tag == "blockquote":
        _flow(document, node, depth + 1)
    else:
        _flow(document, node, depth)


def _display(paragraph: Any, node: Any) -> None:
    """A formula on a line of its own."""
    paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
    equation = _equation(node)
    if equation is None:
        _write(paragraph, _source(node), frozenset())
        return
    middle = _m("oMathParaPr", _m("jc", val="center"))
    paragraph._p.append(_m("oMathPara", middle, equation))


def _figure(document: Any, node: Any) -> None:
    """A drawing or graph, with its name above and its legend below."""
    for part in node:
        if not isinstance(part.tag, str) or _is_hidden(part):
            continue
        paragraph = document.add_paragraph()
        paragraph.alignment = WD_ALIGN_PARAGRAPH.CENTER
        paragraph.paragraph_format.keep_with_next = part.getnext() is not None
        if part.tag != "div":
            _one(paragraph, part, frozenset())
            continue
        for entry in part:
            _one(paragraph, entry, frozenset())
            _write(paragraph, "    ", frozenset({"lines"}))


def _new_document(title: str) -> Any:
    document = Document()
    document.core_properties.title = title[:255]
    document.core_properties.author = "Jarvis"
    document.core_properties.comments = ""
    page = document.sections[0]
    page.page_width, page.page_height = Cm(21), Cm(29.7)
    page.left_margin = page.right_margin = Cm(2.2)
    page.top_margin = page.bottom_margin = Cm(2)
    text = document.styles["Normal"]
    text.font.size = Pt(11)
    # Hindi has a size of its own in Word.
    text.element.get_or_add_rPr().append(_w("szCs", val=22))
    for level in range(1, 6):
        document.styles[f"Heading {level}"].font.color.rgb = RGBColor(0, 0, 0)
    # The empty file that python-docx starts from leaves this out.
    document.settings.element.find(qn("w:zoom")).set(qn("w:percent"), "100")
    _add_list_kinds(document)
    return document


def make(title: str, page: str) -> bytes:
    """A Word file called *title* with what is in the HTML *page*."""
    root = lxml_html.fragment_fromstring(page, create_parent="div")
    document = _new_document(title)
    _flow(document, root)
    out = io.BytesIO()
    document.save(out)
    return out.getvalue()


__all__ = ["make"]
