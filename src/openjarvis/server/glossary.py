"""The same science word in English, Hindi and Hinglish.

A learner may ask "gharshan kya hota hai" about an English book, or in English
about a Hindi one. :func:`concepts` turns a question into the ideas it is about,
each with every way of writing it, so that a search finds all of them.
"""

from __future__ import annotations

import re
import unicodedata
from collections.abc import Iterable
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from openjarvis.connectors.store import SEARCH_WORD

GLOSSARY_FILE = Path(__file__).resolve().parent / "knowledge" / "glossary.txt"

# Zero-width marks shape Hindi letters but split a word for the search index.
_JOINERS = dict.fromkeys((0x200B, 0x200C, 0x200D, 0xFEFF, 0x00AD))

_FALSE_SPACE = re.compile("([\u093e\u093f\u0940\u094b])(?=[\u0905-\u0939])")

# Words too common to show what a question is about.
STOPWORDS = frozenset(
    (
        "a about an and any are answer as at be by can could define definition do "
        "does explain find for from give has have how i if in into is it its let "
        "me my of on one or our please question say says should show solve tell "
        "than that the their them then there these this to us was we what when "
        "where which why will with would you your cm kg km mm "
        # Hinglish
        "aap aur bata batao bataiye bhi diya gaya hai hain hi ho hona hota hote "
        "hoti hua hum iska iske iski ka kaise karen karo kare karna kaun ke ki "
        "kitab kitna kitni ko koi kya kyon kyu kyun likha likho matlab mein meri "
        "mera mere mujhe nahi nikalo nikaalo par pe samjha samjhaiye samjhao se "
        "sirf tak to toh tum uska wala wale woh wo ya yah ye yeh "
        # Hindi
        "अथवा अपने और "
        "इस इसका इसकी "
        "इसके एक का की "
        "के को कोई कौन "
        "क्या क्यों "
        "कर करें किस "
        "किसे कितना "
        "कितनी कैसे "
        "जब तो था दो "
        "नहीं ने पर "
        "बताओ बताइए "
        "भी मुझे में "
        "मेरी यह या "
        "वह समझाओ "
        "समझाइए से ही "
        "है हैं हो होता "
        "होती होते"
    ).split()
)


@dataclass(frozen=True, slots=True)
class Concept:
    """One idea in a question."""

    #: Every way of writing it, as :func:`normalize` returns them.
    forms: frozenset[str]
    #: The same as whole words, for the search index, which has its own endings.
    terms: frozenset[str]
    #: 2 for a science word, which says more about the question than others do.
    weight: int

    def found_in(self, normalized: str) -> bool:
        return any(form in normalized for form in self.forms)


_ACCENTS = re.compile("[\u0300-\u036f]")
# "hybridisation" and "hybridization", but not "rise" or "size".
_BRITISH = re.compile(r"\b([a-z]{4,}?)(i[sz])(e[sd]?|ing|ations?)\b")


def clean(text: str) -> str:
    """*text* with each letter written one way and invisible marks removed."""
    return unicodedata.normalize("NFC", text).translate(_JOINERS)


def words(text: str) -> list[str]:
    """Lower-case words without accents. Hindi words keep their vowel signs."""
    plain = clean(text).lower().replace("_", " ").replace("\u2019", "'")
    if not plain.isascii():
        plain = _ACCENTS.sub("", unicodedata.normalize("NFD", plain))
    # "Bernoulli's" is about Bernoulli, not about "s".
    return SEARCH_WORD.findall(re.sub(r"'s?\b", " ", plain))


def stem(word: str) -> str:
    """Drop plural-like endings so "lens", "lenses" and "waves" all match."""
    while len(word) > 3:
        if word.endswith("es"):
            word = word[:-2]
        elif word.endswith("e") or (word.endswith("s") and not word.endswith("ss")):
            word = word[:-1]
        else:
            break
    return word


def _spellings(phrase: str) -> set[str]:
    """*phrase* in British and American spelling, and as some PDFs give it:
    "नि यम" for "नियम".

    Files printed by Google Docs and Chrome put a false space after these vowel
    signs. Which spaces are false cannot be told, so the text is left as it is.
    """
    plain = " ".join(words(phrase))
    return {
        plain,
        _FALSE_SPACE.sub(r"\1 ", plain),
        _BRITISH.sub(r"\1is\3", plain),
        _BRITISH.sub(r"\1iz\3", plain),
    } - {""}


def normalize(text: str) -> str:
    """Stemmed words, space-padded for phrase matching."""
    return f" {' '.join(stem(w) for w in words(text))} "


@lru_cache(maxsize=1)
def _entries() -> dict[str, frozenset[str]]:
    """Each normalized form of a term, with every way of writing that term."""
    entries: dict[str, frozenset[str]] = {}
    for line in GLOSSARY_FILE.read_text(encoding="utf-8").splitlines():
        if not line.strip() or line.startswith("#"):
            continue
        listed = [term.strip() for term in re.split(r"[:,]", line)]
        terms = {" ".join(words(term)) for term in listed} - {""}
        # "(AP)" is searched for, but "ap" in a question may be "you" in Hinglish.
        for term in (term for term in listed if term and term[0] != "("):
            # A word listed twice keeps every meaning.
            form = normalize(term)
            entries[form] = entries.get(form, frozenset()) | terms
    return entries


def _concept(terms: Iterable[str], weight: int) -> Concept:
    written = frozenset(way for term in terms for way in _spellings(term))
    return Concept(frozenset(map(normalize, written)), written, weight)


def concepts(question: str) -> list[Concept]:
    """The ideas *question* is about, in order, without the common words."""
    asked = words(question)
    entries = _entries()
    longest = max((len(form.split()) for form in entries), default=1)
    found: dict[frozenset[str], Concept] = {}
    at = 0
    while at < len(asked):
        # "kinetic energy" is one idea, not "kinetic" and "energy".
        for size in range(min(longest, len(asked) - at), 0, -1):
            terms = entries.get(normalize(" ".join(asked[at : at + size])))
            if terms:
                found.setdefault(terms, _concept(terms, 2))
                at += size
                break
        else:
            word = asked[at]
            # Numbers are the givens of a problem, not what it is about.
            if len(word) > 1 and not word.isdigit() and word not in STOPWORDS:
                found.setdefault(frozenset({stem(word)}), _concept([word], 1))
            at += 1
    return list(found.values())


__all__ = ["Concept", "STOPWORDS", "clean", "concepts", "normalize", "stem", "words"]
