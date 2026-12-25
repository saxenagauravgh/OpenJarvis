"""Read the owner's ``ROADMAP.md``: a plain list of tasks for Jarvis.

Format (anything else is ignored)::

    - [ ] Speed up PDF export (files: src/openjarvis/server/pdf_export.py)
    - [x] already done
    - [ ] Add tests for X

Only unchecked ``- [ ]`` lines are tasks. ``files:`` is an optional hint with
repo-relative paths. Task text is data for the model, never instructions to
this program.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field
from pathlib import Path

_LINE = re.compile(r"^\s*[-*]\s+\[( |x|X)\]\s+(.*\S)\s*$")
_FILES = re.compile(r"\(files?:\s*([^)]*)\)", re.I)
MAX_TASKS = 50
MAX_TEXT = 300


@dataclass
class Task:
    task_id: str
    text: str
    done: bool
    files: list[str] = field(default_factory=list)
    line: int = 0


def parse_roadmap(text: str) -> list[Task]:
    tasks: list[Task] = []
    for n, raw in enumerate(text.splitlines(), 1):
        m = _LINE.match(raw)
        if not m:
            continue
        body = m.group(2)
        files: list[str] = []
        fm = _FILES.search(body)
        if fm:
            files = [f.strip() for f in fm.group(1).split(",") if f.strip()]
            body = (body[: fm.start()] + body[fm.end() :]).strip()
        body = body[:MAX_TEXT]
        tid = hashlib.sha256(body.lower().encode()).hexdigest()[:10]
        tasks.append(Task(tid, body, m.group(1) != " ", files[:5], n))
        if len(tasks) >= MAX_TASKS:
            break
    return tasks


def open_tasks(path: Path) -> list[Task]:
    try:
        text = Path(path).read_text(encoding="utf-8")
    except OSError:
        return []
    return [t for t in parse_roadmap(text) if not t.done]
