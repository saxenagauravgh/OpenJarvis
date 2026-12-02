"""Observer: turns a saved Report Card and thumbs-down feedback into ranked problems.

Pure and deterministic. The output goes to the proposer, which must never see eval
items or gold answers, so problems carry only the *type* of failing question
(topic, difficulty, failed check names) and, for feedback, the student's own
question text (trimmed). Never answers, never the tutor's replies.
"""

from __future__ import annotations

import hashlib
import re
from typing import Any, Dict, List, Mapping, Sequence

from openjarvis.selfimprove.roles import Problem

KNOWLEDGE_DIR = "src/openjarvis/server/knowledge"
PRESENTATION = f"{KNOWLEDGE_DIR}/presentation.md"
PEDAGOGY = f"{KNOWLEDGE_DIR}/pedagogy.md"
SUBJECT_FILES = {
    "physics": f"{KNOWLEDGE_DIR}/physics.md",
    "chemistry": f"{KNOWLEDGE_DIR}/chemistry.md",
    "mathematics": f"{KNOWLEDGE_DIR}/mathematics.md",
}
# Anything not listed here (and not final_answer) is a formatting/language problem.
CORRECTNESS_CHECKS = {"final_answer"}
NO_ANSWER_CHECKS = {"no_answer"}
LANGUAGE_CHECKS = {"language_ok", "hindi_or_hinglish_reply"}
MAX_EXAMPLE_CHARS = 200
MAX_EXAMPLES = 3

_TOPIC_SUBJECT_HINTS = {
    "mechanics": "physics",
    "kinematics": "physics",
    "optics": "physics",
    "organic": "chemistry",
    "mole": "chemistry",
    "equilibrium": "chemistry",
    "algebra": "mathematics",
    "calculus": "mathematics",
    "probability": "mathematics",
}


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")[:40] or "problem"


def make_problem_id(kind: str, key: str) -> str:
    digest = hashlib.sha256(f"{kind}:{key}".encode("utf-8")).hexdigest()[:8]
    return f"{_slug(key)}-{digest}"


def target_for(subject: str, topic: str = "") -> str:
    """Fixed map from subject/topic to the one knowledge note that may change."""
    subj = (subject or "").lower()
    if subj in SUBJECT_FILES:
        return SUBJECT_FILES[subj]
    if subj in ("format", "formats", "language", "presentation"):
        return PRESENTATION
    if subj in ("pedagogy", "teaching", "feedback", "regressions"):
        return PEDAGOGY
    low = (topic or "").lower()
    for hint, mapped in _TOPIC_SUBJECT_HINTS.items():
        if hint in low:
            return SUBJECT_FILES[mapped]
    return PEDAGOGY


def _clean_check(name: Any) -> str:
    return re.sub(r"[^a-z0-9_]", "", str(name).lower())[:40]


def _example_for_item(item: Mapping[str, Any]) -> str:
    checks = ", ".join(_clean_check(c) for c in item.get("failed_checks") or []) or "?"
    diff = _slug(str(item.get("difficulty", ""))) or "unknown"
    topic = str(item.get("topic", "")).replace("_", " ")
    return f"A {diff}-difficulty {topic} question (failed checks: {checks})"[
        :MAX_EXAMPLE_CHARS
    ]


def _feedback_questions(feedback: Sequence[Mapping[str, Any]]) -> List[str]:
    out: List[str] = []
    for rec in feedback:
        score = rec.get("score")
        try:
            if score is None or float(score) > 0:
                continue  # only thumbs-down
        except (TypeError, ValueError):
            continue
        q = " ".join(str(rec.get("query_excerpt") or "").split())
        if q:
            out.append(q[:MAX_EXAMPLE_CHARS])
    return out


def _problem(kind, key, topic, summary, examples, target) -> Problem:
    return Problem(
        problem_id=make_problem_id(kind, key),
        topic=topic,
        summary=summary,
        failing_examples=list(examples)[:MAX_EXAMPLES],
        target_path=target,
    )


def observe(
    report: Mapping[str, Any],
    *,
    feedback: Sequence[Mapping[str, Any]] = (),
    max_problems: int = 5,
) -> List[Problem]:
    """Ranked problems, worst first. Deterministic for the same input."""
    items = [i for i in (report.get("items") or []) if isinstance(i, Mapping)]
    scored: List[tuple] = []  # (severity, count, problem)

    # 1. Weak topics (answer correctness).
    topics: Dict[str, List[Mapping[str, Any]]] = {}
    for it in items:
        topics.setdefault(str(it.get("topic", "unknown")), []).append(it)
    for topic, rows in topics.items():
        failed = [r for r in rows if not r.get("passed")]
        if not failed:
            continue
        total = len(rows)
        subject = str(rows[0].get("subject", ""))
        diffs = sorted(
            {str(r.get("difficulty", "")) for r in failed if r.get("difficulty")}
        )
        summary = (
            f"The tutor answered {len(failed)} of {total} {topic.replace('_', ' ')} "
            f"questions wrongly or without a usable final answer"
            + (f" (difficulty: {', '.join(diffs)})" if diffs else "")
            + ". The study note may be missing a method or caution for this topic."
        )
        prob = _problem(
            "topic",
            topic,
            topic,
            summary,
            [_example_for_item(r) for r in failed],
            target_for(subject, topic),
        )
        scored.append((len(failed) / total, len(failed), prob))

    # 2. Format/language failures as their own problem.
    fmt_names: Dict[str, int] = {}
    fmt_items = 0
    fmt_examples: List[str] = []
    for it in items:
        names = [
            _clean_check(c)
            for c in it.get("failed_checks") or []
            if _clean_check(c) not in CORRECTNESS_CHECKS | NO_ANSWER_CHECKS
        ]
        if names:
            fmt_items += 1
            fmt_examples.append(_example_for_item(it))
            for n in set(names):
                fmt_names[n] = fmt_names.get(n, 0) + 1
    if fmt_items:
        top = sorted(fmt_names.items(), key=lambda kv: (-kv[1], kv[0]))
        listing = ", ".join(f"{n} ({c}x)" for n, c in top)
        lang = any(n in LANGUAGE_CHECKS for n in fmt_names)
        summary = (
            f"{fmt_items} answers broke formatting or language rules: {listing}. "
            "The presentation note should say how to write maths, chemistry, "
            "diagrams and plots so they display correctly"
            + (" and to reply only in English, Hindi or Hinglish" if lang else "")
            + "."
        )
        prob = _problem(
            "format", "answer-formats", "formats", summary, fmt_examples, PRESENTATION
        )
        scored.append((fmt_items / max(1, len(items)), fmt_items, prob))

    # 3. Past-bug regressions that failed.
    regs = [r for r in (report.get("regressions") or []) if not r.get("passed", True)]
    if regs:
        names = sorted({_clean_check(c) for r in regs for c in r.get("failed") or []})
        summary = (
            f"{len(regs)} known past bug(s) came back (failed checks: "
            f"{', '.join(n for n in names if n) or 'unknown'}). "
            "The teaching-style note may need a reminder about this behaviour."
        )
        prob = _problem(
            "regression",
            "past-bugs",
            "past_bugs",
            summary,
            [
                f"Past-bug check failed: {_clean_check(r.get('case_id', ''))}"
                for r in regs
            ],
            PEDAGOGY,
        )
        scored.append(
            (len(regs) / max(1, len(report.get("regressions") or [])), len(regs), prob)
        )

    # 4. Student thumbs-down questions.
    qs = _feedback_questions(feedback)
    if qs:
        summary = (
            f"Students marked {len(qs)} answer(s) as unhelpful. The listed questions "
            "are what they asked; the teaching-style note may need to explain "
            "more clearly."
        )
        prob = _problem(
            "feedback", "student-thumbs-down", "feedback", summary, qs, PEDAGOGY
        )
        scored.append((min(1.0, len(qs) / 10), len(qs), prob))

    scored.sort(key=lambda t: (-t[0], -t[1], t[2].problem_id))
    return [p for _, _, p in scored[: max(0, max_problems)]]
