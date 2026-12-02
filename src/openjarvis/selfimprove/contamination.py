"""Contamination checks: keep eval items and gold answers out of proposed notes."""

from __future__ import annotations

import re
import unicodedata
from typing import Sequence

_PUNCT = "!\"#$%&'()*+,-./:;<=>?@[\\]^_`{|}~।‘’“”…–—"
_MAX_SNIPPETS = 10
_QUESTION_RE = re.compile(
    r"\?|\b(what|find|calculate|compute|determine|how\s+(?:much|many)|solve|"
    r"answer|ans|result|value\s+of|kya|kitna|kitne|kya\s+hoga)\b|"
    r"(क्या|कितना|कितने|"
    r"ज्ञात|उत्तर)",
    re.IGNORECASE,
)


def tokenize(text: str) -> list[str]:
    """Lowercased NFKC word tokens; numbers and unit symbols are preserved."""
    norm = unicodedata.normalize("NFKC", text).lower()
    out = []
    for raw in norm.split():
        tok = raw.strip(_PUNCT)
        if tok:
            out.append(tok)
    return out


def ngram_hits(added_text: str, eval_texts: Sequence[str], n: int = 8) -> list[str]:
    """Return snippets of ``added_text`` that share an n-word run with an eval text.

    Eval texts shorter than ``n`` tokens (but at least 4) must appear whole.
    Output is capped at 10 snippets.
    """
    if not added_text or not eval_texts or n < 1:
        return []
    added = tokenize(added_text)
    if not added:
        return []
    grams: set[tuple[str, ...]] = set()
    short: list[tuple[str, ...]] = []
    for text in eval_texts:
        toks = tokenize(text or "")
        if len(toks) >= n:
            for i in range(len(toks) - n + 1):
                grams.add(tuple(toks[i : i + n]))
        elif len(toks) >= min(4, n):
            short.append(tuple(toks))
    hits: list[str] = []
    seen: set[str] = set()
    if grams and len(added) >= n:
        i = 0
        while i <= len(added) - n and len(hits) < _MAX_SNIPPETS:
            if tuple(added[i : i + n]) in grams:
                j = i + n
                while j < len(added) and tuple(added[j - n + 1 : j + 1]) in grams:
                    j += 1
                snippet = " ".join(added[i:j])[:200]
                if snippet not in seen:
                    seen.add(snippet)
                    hits.append(snippet)
                i = j
            else:
                i += 1
    for seq in short:
        if len(hits) >= _MAX_SNIPPETS:
            break
        m = len(seq)
        for i in range(len(added) - m + 1):
            if tuple(added[i : i + m]) == seq:
                snippet = " ".join(seq)[:200]
                if snippet not in seen:
                    seen.add(snippet)
                    hits.append(snippet)
                break
    return hits


def has_final_answer_leak(added_text: str, answers: Sequence[str]) -> bool:
    """True if one added line pairs a question-like phrase with an exact gold answer.

    Answers shorter than 2 characters are ignored (too many false positives).
    """
    if not added_text or not answers:
        return False
    gold = []
    for a in answers:
        toks = tokenize(str(a))
        if toks and len(" ".join(toks)) >= 2:
            gold.append(tuple(toks))
    if not gold:
        return False
    for line in added_text.splitlines():
        if not _QUESTION_RE.search(unicodedata.normalize("NFKC", line)):
            continue
        toks = tokenize(line)
        for g in gold:
            m = len(g)
            for i in range(len(toks) - m + 1):
                if tuple(toks[i : i + m]) == g:
                    return True
    return False
