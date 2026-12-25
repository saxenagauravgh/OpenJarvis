"""XML from outside: ordinary documents are read, definitions are refused."""

import pytest

from openjarvis.security import safe_xml

BOMB = """<?xml version="1.0"?>
<!DOCTYPE a [<!ENTITY x "ha"><!ENTITY y "&x;&x;&x;&x;">]>
<a>&y;</a>"""


def test_an_ordinary_document_is_read():
    root = safe_xml.fromstring('<svg width="4"><!-- note --><g>a &lt; b</g></svg>')
    assert root.tag == "svg" and root[0].text == "a < b"


@pytest.mark.parametrize(
    "text",
    [
        BOMB,
        BOMB.replace("DOCTYPE", "doctype"),
        '<!DOCTYPE a SYSTEM "file:///etc/passwd"><a/>',
        "<a>",
    ],
)
def test_definitions_and_broken_documents_are_refused(text):
    with pytest.raises(safe_xml.ParseError):
        safe_xml.fromstring(text)
