"""The text layer of each page of a PDF.

PDFium is used first: on a 600-page book it needs about 30 MB and a second,
where pdfplumber needed 2 GB and half a minute, and it keeps Hindi vowel signs
in place.
"""

from __future__ import annotations

import io
import logging
import re

from openjarvis.server.ocr import _pdfium_lock

logger = logging.getLogger(__name__)

# Fonts from before Unicode, common in Hindi textbooks. They draw Hindi but
# store unrelated Latin letters, so such a page can only be read as a picture.
_LEGACY_HINDI = re.compile(
    r"kruti|devlys|chanakya|walkman|shusha|shivaji|agra ?hindi|aps-dv|dv-?tt|"
    r"bhaskar ?hindi|susha|yogesh|akruti",
    re.IGNORECASE,
)
# Enough pieces of text to tell which font a page is set in.
_FONT_SAMPLE = 60


class PdfReaderMissing(RuntimeError):
    """No library that reads PDFs is installed."""


def _is_legacy(page, text_type) -> bool:
    """Whether most of the sampled text is in a pre-Unicode Hindi font."""
    seen = legacy = 0
    for item in page.get_objects(max_depth=3):
        if not isinstance(item, text_type):
            continue
        try:
            name = item.get_font().get_base_name()
        except Exception:  # noqa: BLE001 — an unnamed font says nothing
            name = ""
        seen += 1
        legacy += bool(_LEGACY_HINDI.search(name))
        if seen == _FONT_SAMPLE:
            break
    return legacy * 2 > seen


def _with_pdfium(data: bytes) -> list[str]:
    import pypdfium2 as pdfium

    pages: list[str] = []
    with _pdfium_lock:
        document = pdfium.PdfDocument(data)
        count = len(document)
    try:
        for index in range(count):
            text = ""
            # Let go between pages, so that a long book holds nothing else up.
            with _pdfium_lock:
                page = None
                try:
                    page = document[index]
                    if not _is_legacy(page, pdfium.PdfTextObj):
                        layer = page.get_textpage()
                        text = layer.get_text_bounded()
                        layer.close()
                except Exception:  # noqa: BLE001 — one bad page is not fatal
                    logger.debug("Could not read the text of a PDF page")
                finally:
                    if page is not None:
                        page.close()
            pages.append(text.replace("\r\n", "\n").replace("\x00", ""))
    finally:
        with _pdfium_lock:
            document.close()
    return pages


def _with_pdfplumber(data: bytes) -> list[str]:
    import pdfplumber

    pages: list[str] = []
    with pdfplumber.open(io.BytesIO(data)) as pdf:
        for page in pdf.pages:
            pages.append(page.extract_text() or "")
            page.close()  # frees what it holds; a book needs gigabytes otherwise
    return pages


def read_pages(data: bytes) -> list[str]:
    """Each page's text; empty where there is none that can be used."""
    for reader in (_with_pdfium, _with_pdfplumber):
        try:
            return reader(data)
        except ImportError:
            continue
    raise PdfReaderMissing("PDF parsing requires pypdfium2 or pdfplumber.")


__all__ = ["PdfReaderMissing", "read_pages"]
