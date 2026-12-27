"""Small question papers as PDF, written by hand, so that no program is needed."""

from __future__ import annotations

from collections.abc import Sequence

A4 = (595, 842)


def pdf(pages: Sequence[Sequence[tuple[float, float, str]]], size: float = 11) -> bytes:
    """Each page is a list of texts with their place from the left and the top."""
    objects = ["<< /Type /Catalog /Pages 2 0 R >>", ""]
    objects.append("<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    kids = []
    for texts in pages:
        parts = []
        for left, top, text in texts:
            safe = text.replace("\\", r"\\").replace("(", r"\(").replace(")", r"\)")
            place = f"1 0 0 1 {left} {A4[1] - top} Tm"
            parts.append(f"BT /F1 {size} Tf {place} ({safe}) Tj ET")
        stream = "\n".join(parts)
        objects.append(f"<< /Length {len(stream)} >>\nstream\n{stream}\nendstream")
        kids.append(f"{len(objects) + 1} 0 R")
        objects.append(
            f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {A4[0]} {A4[1]}] "
            f"/Contents {len(objects)} 0 R /Resources << /Font << /F1 3 0 R >> >> >>"
        )
    objects[1] = f"<< /Type /Pages /Kids [{' '.join(kids)}] /Count {len(kids)} >>"
    out, places = b"%PDF-1.4\n", []
    for number, body in enumerate(objects, 1):
        places.append(len(out))
        out += f"{number} 0 obj\n{body}\nendobj\n".encode("latin-1")
    table = "".join(f"{place:010} 00000 n \n" for place in places)
    count, start = len(objects) + 1, len(out)
    return (
        out
        + f"xref\n0 {count}\n0000000000 65535 f \n{table}".encode()
        + f"trailer\n<< /Size {count} /Root 1 0 R >>\nstartxref\n{start}\n".encode()
        + b"%%EOF\n"
    )


ASKED = (
    "A satellite moves around the earth in a circular orbit.",
    "The focal length of a convex lens is 20 cm.",
    "Two resistors are joined to a cell of emf 12 V.",
    "The half-life of a radioactive sample is 10 days.",
)


def question(number: int, left: float, top: float) -> list[tuple[float, float, str]]:
    """Four rows: a question of two rows and four options."""
    return [
        (left, top, f"{number}."),
        (left + 22, top, ASKED[number % len(ASKED)][:44]),
        (left + 22, top + 16, "Then the value that is asked for is"),
        (left + 22, top + 32, f"(A) {number} m"),
        (left + 130, top + 32, f"(B) {number + 1} m"),
        (left + 22, top + 48, f"(C) {number + 2} m"),
        (left + 130, top + 48, f"(D) {number + 3} m"),
    ]


def paper(columns: int = 1) -> bytes:
    """Eight questions, with a key on the last page."""
    pages = []
    for page in range(2):
        texts = [(220, 40, "Daily Practice Paper")]
        for index in range(4):
            number = page * 4 + index + 1
            if columns == 2:
                left, row = (40, index) if index < 2 else (310, index - 2)
            else:
                left, row = 40, index
            texts += question(number, left, 90 + row * 110)
        texts.append((280, 815, f"{page + 1}"))
        pages.append(texts)
    key = "   ".join(f"{n}. ({'ABCD'[n % 4]})" for n in range(1, 9))
    pages.append([(250, 60, "ANSWER KEY"), (40, 100, key)])
    return pdf(pages)


__all__ = ["paper", "pdf", "question"]
