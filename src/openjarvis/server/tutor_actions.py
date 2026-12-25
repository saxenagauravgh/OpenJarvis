"""What an assistant may offer to do with files, when the user asks for it.

* Save an answer as a PDF in a folder of the user.
* Follow a folder of the user, as Study Material of an assistant.

As with :mod:`tutor_settings`, the model only *proposes*. The app shows exactly
which folder it would be, and nothing happens until the user presses the button.
Finding the folder reads names of folders only, and only in the places below.
"""

from __future__ import annotations

import logging
import os
import re
from collections import deque
from collections.abc import Iterable, Iterator, Mapping
from difflib import SequenceMatcher
from pathlib import Path
from typing import Any, NamedTuple, Optional

from openjarvis.server import assistants, study_folder
from openjarvis.server.tutor_knowledge import shelf_of

logger = logging.getLogger("openjarvis.server.tutor")

SAVE_TOOL = "save_as_pdf"
FOLDER_TOOL = "follow_study_folder"
TOOLS = frozenset({SAVE_TOOL, FOLDER_TOOL})

PLACES = ("Downloads", "Documents", "Desktop")
MAX_DEPTH = 3
MAX_FOLDERS = 3000
#: How alike a folder's name must be to what was asked for, from 0 to 1.
ALIKE = 0.7
#: A shorter reply than this only says that something will be saved.
SHORTEST_ANSWER = 200
_SKIP = (".app", ".photoslibrary", ".bundle", ".xcodeproj")
_SKIP_NAMES = {"node_modules", "__pycache__", "venv", "site-packages"}
_FILLER = re.compile(
    r"\b(?:my|the|folder|folders|directory|wala|wali)\b", re.IGNORECASE
)

#: For the reply that is written only after the model asked to save it.
WRITE_FIRST = (
    "## This reply will be saved\n"
    "The app is offering to save this reply as a PDF, so do not write about saving "
    "or files. Write only what the PDF should hold, complete, starting with a title."
)


def _folder_arguments() -> dict[str, Any]:
    return {
        "folder": {
            "type": "STRING",
            "description": "The folder's name as the user said it, or its full path.",
        },
        "inside": {
            "type": "STRING",
            "enum": [*PLACES, "unknown"],
            "description": "Where the user said the folder is.",
        },
    }


def declarations(
    current: Optional[assistants.Assistant] = None,
) -> list[dict[str, Any]]:
    """The Gemini function declarations for files and folders."""
    current = current or assistants.get(assistants.BUILTIN_ID)
    names = list(dict.fromkeys([current.name, *(a.name for a in _all())]))
    return [
        {
            "name": SAVE_TOOL,
            "description": (
                "Offer to save an answer as a PDF file in a folder on the user's "
                "computer. Call it whenever they ask to save, download or export, or "
                "to make a file, a PDF, a document or a handout. Never say that you "
                "cannot make or save files. Only PDF is possible: if they want "
                "another kind, say so and offer the PDF. what: previous_answer for "
                "'save this', 'save it' or 'save that'; this_answer if they want "
                "something new in the file: then write it completely first, and call "
                "this after it. Give folder and inside only if they named a folder. "
                "The user must press Save, so never say that it is saved."
            ),
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    "what": {
                        "type": "STRING",
                        "enum": ["previous_answer", "this_answer"],
                    },
                    **_folder_arguments(),
                },
                "required": ["what"],
            },
        },
        {
            "name": FOLDER_TOOL,
            "description": (
                "Offer to give an assistant a folder on the user's computer as Study "
                "Material. It then reads the books and notes in it and keeps up with "
                "changes. Call it when they ask to add, use, read, learn from or "
                "connect a folder. Never say that you cannot reach folders. "
                "assistant: who should get it; leave it out for "
                f"{current.name}, who is speaking. The user must press Apply, so "
                "never say that it is done. Do not call it for single files."
            ),
            "parameters": {
                "type": "OBJECT",
                "properties": {
                    **_folder_arguments(),
                    "assistant": {"type": "STRING", "enum": names},
                },
                "required": ["folder"],
            },
        },
    ]


def _all() -> list[assistants.Assistant]:
    try:
        return assistants.list_all()
    except Exception:  # noqa: BLE001 - a broken one must not stop the answer
        logger.warning("Could not list the assistants", exc_info=True)
        return []


# -- finding the folder that was meant ---------------------------------------


def _plain(name: str) -> str:
    return re.sub(r"[\W_]+", "", name.casefold())


def likeness(asked: str, name: str) -> float:
    """1 for the same name, less for a misspelt or a longer one."""
    a, b = _plain(asked), _plain(name)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    if len(a) >= 3 and a in b:
        return 0.8 + 0.15 * len(a) / len(b)
    return 0.95 * SequenceMatcher(None, a, b, autojunk=False).ratio()


def _folders(place: Path) -> Iterator[Path]:
    """The folders in *place*, nearest first. Links are not followed."""
    waiting = deque([(place, 0)])
    seen = 0
    while waiting:
        folder, depth = waiting.popleft()
        try:
            with os.scandir(folder) as found:
                inside = sorted(
                    (e for e in found if e.is_dir(follow_symlinks=False)),
                    key=lambda e: e.name.casefold(),
                )
        except OSError:
            if folder == place:
                raise
            continue
        for entry in inside:
            hidden = entry.name.startswith(".") or entry.name in _SKIP_NAMES
            if hidden or entry.name.lower().endswith(_SKIP):
                continue
            seen += 1
            if seen > MAX_FOLDERS:
                return
            yield Path(entry.path)
            if depth + 1 < MAX_DEPTH:
                waiting.append((Path(entry.path), depth + 1))


class _Search(NamedTuple):
    #: The best first.
    folders: list[Path]
    #: Places that macOS does not let Jarvis look into.
    closed: list[str]


def find(asked: str, places: Iterable[str]) -> _Search:
    """Folders with a name like *asked* in the user's *places*."""
    scored: list[tuple[float, int, str, Path]] = []
    closed: list[str] = []
    for place in places:
        try:
            for folder in _folders(study_folder._home() / place):
                score = likeness(asked, folder.name)
                if score >= ALIKE:
                    scored.append((-score, len(folder.parts), str(folder), folder))
        except FileNotFoundError:
            continue
        except OSError:
            closed.append(place)
    return _Search([folder for *_, folder in sorted(scored)], closed)


class _Chosen(NamedTuple):
    folder: Optional[Path]
    #: Why there is none, or which other folders have a name like it.
    note: str = ""


def _choose(args: Mapping[str, Any], *, for_saving: bool) -> _Chosen:
    asked = str(args.get("folder") or "").strip()[:300]
    inside = str(args.get("inside") or "").strip().title()
    places = [inside] if inside in PLACES else list(PLACES)
    where = inside if inside in PLACES else "Downloads, Documents or on the Desktop"
    others: list[Path] = []
    if asked.startswith(("/", "~")):
        folder = Path(asked)
    else:
        name = _FILLER.sub(" ", asked).strip() or asked
        place = next((p for p in PLACES if _plain(p) == _plain(name)), "")
        if place or (not _plain(name) and inside in PLACES):
            folder = study_folder._home() / (place or inside)
        else:
            found = find(name, places)
            if not found.folders:
                if found.closed:
                    return _Chosen(
                        None,
                        f"macOS does not let me look in {' and '.join(found.closed)}. "
                        "Allow it in System Settings, Privacy & Security, Files and "
                        "Folders, then ask me again.",
                    )
                return _Chosen(
                    None, f"I could not find a folder called “{name}” in {where}."
                )
            folder, *others = found.folders
    try:
        folder = study_folder.usable(str(folder), for_saving=for_saving)
    except study_folder.FolderError as exc:
        return _Chosen(None, str(exc))
    if not others:
        return _Chosen(folder)
    names = ", ".join(study_folder.shown(str(other)) for other in others[:3])
    return _Chosen(folder, f"There is also {names}: tell me if you meant that one.")


# -- the proposals -----------------------------------------------------------


class Proposal(NamedTuple):
    #: What the app shows with a button, or ``None`` if it cannot be done.
    action: Optional[dict[str, str]]
    #: What the assistant says with it. Empty when the button says it all.
    spoken: str


def propose_save(args: Mapping[str, Any], *, this: bool) -> Proposal:
    """Offer to save this reply, or the one before it. Reads folder names."""
    action = {"setting": "save_answer", "value": "this" if this else "previous"}
    note = ""
    if str(args.get("folder") or "").strip():
        chosen = _choose(args, for_saving=True)
        note = chosen.note
        if chosen.folder:
            action |= {
                "path": str(chosen.folder),
                "label": study_folder.shown(str(chosen.folder)),
            }
        else:
            note += " You can still save it in your usual folder."
    if this:
        # Anything said here would end up in the PDF.
        return Proposal(action, "")
    return Proposal(
        action, f"Press Save to keep my last answer as a PDF. {note}".strip()
    )


def propose_folder(
    args: Mapping[str, Any], current: Optional[assistants.Assistant] = None
) -> Proposal:
    """Offer to follow a folder for an assistant. Reads folder names."""
    who = current or assistants.get(assistants.BUILTIN_ID)
    asked = str(args.get("assistant") or "").strip()
    if asked and asked.casefold() != who.name.casefold():
        close = max(_all(), key=lambda a: likeness(asked, a.name), default=None)
        if close is None or likeness(asked, close.name) < ALIKE:
            return Proposal(None, f"There is no assistant called “{asked[:60]}”.")
        who = close
    chosen = _choose(args, for_saving=False)
    if chosen.folder is None:
        return Proposal(
            None,
            f"{chosen.note} You can also choose it yourself: open Study Material, "
            "then Follow a folder.",
        )
    shelf_id = "" if who.builtin else who.id
    label = study_folder.shown(str(chosen.folder))
    now = study_folder.path_of(shelf_of(shelf_id))
    if now == str(chosen.folder):
        return Proposal(None, f"{who.name} already uses {label}.")
    action = {
        "setting": "study_folder",
        "value": str(chosen.folder),
        "label": label,
        "assistant": shelf_id,
        "assistantName": who.name,
        "replaces": study_folder.shown(now),
        "previous": now,
    }
    return Proposal(
        action,
        f"I found {label}. Press Apply to give it to {who.name}. {chosen.note}".strip(),
    )


__all__ = [
    "FOLDER_TOOL",
    "SAVE_TOOL",
    "SHORTEST_ANSWER",
    "TOOLS",
    "WRITE_FIRST",
    "Proposal",
    "declarations",
    "find",
    "likeness",
    "propose_folder",
    "propose_save",
]
