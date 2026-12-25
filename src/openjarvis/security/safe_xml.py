"""Reading XML that an AI or a test run wrote.

Python's own parser can be made to use up all memory through entities that a
document defines for itself. Nothing read here needs them, so a document with
its own definitions is refused before it is parsed.
"""

from __future__ import annotations

import re

# The declarations this parser is weak against are refused in ``fromstring``.
# nosemgrep: python.lang.security.use-defused-xml.use-defused-xml
import xml.etree.ElementTree as ET

Element = ET.Element
ParseError = ET.ParseError

_DEFINITIONS = re.compile(r"<!\s*(DOCTYPE|ENTITY)", re.IGNORECASE)


def fromstring(text: str) -> Element:
    """The root of *text*, or :class:`ParseError`."""
    if _DEFINITIONS.search(text):
        raise ParseError("a document type or entity definition is not allowed")
    return ET.fromstring(text)


__all__ = ["Element", "ParseError", "fromstring"]
