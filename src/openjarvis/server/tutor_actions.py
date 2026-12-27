"""What an assistant may offer to do with files, when the user asks for it.

* Save an answer as a PDF or Word file in a folder of the user.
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

from openjarvis.server import assistants, saved_files, study_folder
from openjarvis.server.tutor_knowledge import shelf_of

logger = logging.getLogger("openjarvis.server.tutor")

SAVE_TOOL = "save_as_file"
FOLDER_TOOL = "follow_study_folder"
TOOLS = frozenset({SAVE_TOOL, FOLDER_TOOL})

PLACES = ("Downloads", "Documents", "Desktop")
MAX_DEPTH = 3
MAX_FOLDERS = 3000
#: How alike a folder's name must be to what was asked for, from 0 to 1.
ALIKE = 0.7
_SKIP = (".app", ".photoslibrary", ".bundle", ".xcodeproj")
_SKIP_NAMES = {"node_modules", "__pycache__", "venv", "site-packages"}
_FILLER = re.compile(
    r"\b(?:my|the|folder|folders|directory|wala|wali)\b", re.IGNORECASE
)

#: "... in Downloads", "... Downloads mein"
_PLACE_SAID = re.compile(
    r"\s+(?:in|inside|under|from|of)\s+(?:my\s+|the\s+)?"
    r"(downloads?|documents?|desktop)\b.*$"
    r"|\s+(downloads?|documents?|desktop)\s+(?:mein|me|main|ke|ka|में|के|का)\b.*$",
    re.IGNORECASE,
)
_FOLDER_SAID = re.compile(r"\bfolders?\b|फ़ोल्डर|फ़ोल्डर|फोल्डर", re.IGNORECASE)
_SAVE_SAID = re.compile(
    r"\b(?:save|export|download|pdf|docx?)\b|सेव|पीडीएफ|डाउनलोड"
    # "word" alone is as a rule a word whose meaning they ask for.
    r"|\b(?:in|as|to|ms|microsoft)\s+word\b"
    r"|\b(?:word|वर्ड)\s+(?:file|document|format|mein|फ़ाइल|फाइल|में)(?!\w)",
    re.IGNORECASE,
)
_THAT_SAID = re.compile(
    r"\b(?:this|that|it|last|previous|above|isko|ise|isse|yeh|ye|usko)\b|इसे|इसको|यह|ये",
    re.IGNORECASE,
)
#: What an answer has and "Sure, I will save it" has not.
_SUBSTANCE = re.compile(r"[$=|#]|\n\s*(?:[-*]|\d+[.)])\s|\\\(|\\\[")
_LONG_ANSWER = 200

#: For the reply that is written only after the model asked to save it.
WRITE_FIRST = (
    "## This reply will be saved\n"
    "The app is offering to save this reply as a file, so do not write about saving "
    "or files. Write only what the file should hold, complete, starting with a title."
)


def only_about_files(typed: str) -> bool:
    """Whether *typed* asks to save an answer or for a folder, and nothing else.

    Such a request is not something to search the web for or to give the experts.
    """
    if len(typed) > 160:
        return False
    if _FOLDER_SAID.search(typed):
        return True
    return bool(_SAVE_SAID.search(typed) and _THAT_SAID.search(typed))


def is_answer(text: str) -> bool:
    """Whether *text* is worth a file, unlike "Sure, I will save it"."""
    return len(text) >= _LONG_ANSWER or bool(_SUBSTANCE.search(text))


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
                "Offer to save an answer as a PDF or Word file in a folder on the "
                "user's computer. Call it whenever they ask to save, download or "
                "export, or to make a file, a PDF, a Word document or a handout. "
                "Never say that you cannot make or save files. kind: word if they ask "
                "for Word, docx or a file they can edit, otherwise pdf. No other kind "
                "is possible: if they want one, say so and offer these two. "
                "what: previous_answer for "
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
                    "kind": {"type": "STRING", "enum": ["pdf", "word"]},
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


def _place(said: str) -> str:
    """ "Downloads" for "my downloads folder", or "" if it is none of the places."""
    plain = _plain(_FILLER.sub(" ", said)).rstrip("s")
    return next((p for p in PLACES if _plain(p).rstrip("s") == plain), "")


def _search_for(asked: str, inside: str) -> tuple[list[Path], str]:
    """Folders that *asked* may mean, best first, or why there are none."""
    if said := _PLACE_SAID.search(asked):
        inside = _place(said[1] or said[2]) or inside
        asked = asked[: said.start()]
    parts = [part.strip() for part in re.split(r"[/\\>]", asked) if part.strip()]
    home = study_folder._home()
    if len(parts) > 1 and home.joinpath(*parts).is_dir():
        # As Jarvis itself names folders: Downloads/Textbooks
        return [home.joinpath(*parts)], ""
    if len(parts) > 1 and (place := _place(parts[0])):
        inside, parts = place, parts[1:]
    *parents, name = parts or [""]
    name = _FILLER.sub(" ", name).strip() or name
    if not parents and (place := _place(name) or ("" if _plain(name) else inside)):
        return [home / place], ""
    found = find(name, [inside] if inside else PLACES)
    within = [f for f in found.folders if _is_within(f, parents)]
    if within or found.folders:
        return within or found.folders, ""
    if found.closed:
        return [], (
            f"macOS does not let me look in {' and '.join(found.closed)}. Allow it in "
            "System Settings, Privacy & Security, Files and Folders, then ask me again."
        )
    where = inside or "Downloads, Documents or on the Desktop"
    return [], f"I could not find a folder called “{name}” in {where}."


def _is_within(folder: Path, parents: list[str]) -> bool:
    return not parents or likeness(parents[-1], folder.parent.name) >= ALIKE


def _choose(args: Mapping[str, Any], *, for_saving: bool) -> _Chosen:
    asked = str(args.get("folder") or "").strip()[:300]
    if asked.startswith(("/", "~")):
        folders = [Path(asked)]
    else:
        folders, problem = _search_for(asked, _place(str(args.get("inside") or "")))
        if problem:
            return _Chosen(None, problem)
    folder, *others = folders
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
    """Offer to save this reply, or the one before it. Reads folder names.

    The offer always names the folder, and the file goes there and nowhere else.
    """
    kind = "word" if args.get("kind") == "word" else "pdf"
    folder, note = saved_files.usual_folder(), ""
    if str(args.get("folder") or "").strip():
        chosen = _choose(args, for_saving=True)
        note = chosen.note
        if chosen.folder:
            folder = chosen.folder
        else:
            note += " So it would go to your usual folder."
    action = {
        "setting": "save_answer",
        "value": "this" if this else "previous",
        "kind": kind,
        "path": str(folder),
        "label": study_folder.shown(str(folder)),
        "note": note,
    }
    # Beside a new answer nothing is said: it would end up in the file.
    button = "Save as Word" if kind == "word" else "Save as PDF"
    spoken = "" if this else f"Press {button} to keep my last answer. {note}"
    return Proposal(action, spoken.strip())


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
    "TOOLS",
    "WRITE_FIRST",
    "Proposal",
    "declarations",
    "find",
    "likeness",
    "is_answer",
    "only_about_files",
    "propose_folder",
    "propose_save",
]
