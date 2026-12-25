"""Study Material that follows a folder on this computer.

The learner chooses one folder for the tutor, or for an assistant they made.
New, changed and deleted files are picked up when the app starts, every few
minutes and on request. The files themselves are only ever read.

Scans are read on this computer only: nothing from the folder is sent to Google
in the background. ``study-folders.json`` in the config folder remembers which
version of each file was read.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import os
import sys
import time
from collections.abc import AsyncIterator, Iterator
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any, NamedTuple

from openjarvis.core.config import DEFAULT_CONFIG_DIR
from openjarvis.engine import google_common
from openjarvis.security.file_policy import is_sensitive_file
from openjarvis.security.file_utils import secure_write_text
from openjarvis.server import upload_router as uploads

logger = logging.getLogger("openjarvis.server.study")

FIRST_CHECK_SECONDS = 30.0
CHECK_EVERY_SECONDS = 600.0
MAX_FILES = 500
#: More than this and it is not a study folder.
MAX_SEEN = 5000
MAX_DEPTH = 8
MAX_FILE_BYTES = 150 * 1024 * 1024
#: A file changed more recently may still be being copied.
SETTLE_SECONDS = 10.0

_TYPES = {".txt", ".md", ".csv", ".pdf", ".docx", ".png", ".jpg", ".jpeg", ".webp"}
_SCANS = {".pdf", ".png", ".jpg", ".jpeg", ".webp"}
_WHOLE_ACCOUNT = {
    "applications",
    "desktop",
    "documents",
    "downloads",
    "library",
    "movies",
    "music",
    "pictures",
    "public",
    "videos",
}
# Cloud drives that macOS keeps inside the otherwise private Library folder.
_CLOUD = (("Library", "Mobile Documents"), ("Library", "CloudStorage"))

_LOCK = asyncio.Lock()
#: Shelves whose check should end early, as their folder is being changed.
_ENDING: set[str] = set()
#: Checks that were asked for and are still going, by shelf.
_ASKED: dict[str, asyncio.Task[None]] = {}


class FolderError(ValueError):
    """Why a folder cannot be used, in words for the user."""


# -- which folders may be used ----------------------------------------------


def _home() -> Path:
    return Path.home().resolve()


def _as_on_disk(folder: Path) -> Path:
    """*folder* with the capital letters that it has on the disk.

    A Mac finds ``~/library`` too, and then it must be known for what it is.
    """
    try:
        from fcntl import F_GETPATH, fcntl
    except ImportError:  # only a Mac has it
        return folder
    try:
        opened = os.open(folder, os.O_RDONLY)
    except OSError:
        return folder
    try:
        name = fcntl(opened, F_GETPATH, bytes(1024))
    except OSError:
        return folder
    finally:
        os.close(opened)
    return Path(os.fsdecode(name.rstrip(b"\0"))) if name.strip(b"\0") else folder


def _in_cloud_drive(inside: tuple[str, ...]) -> bool:
    """Whether a path in the home folder is a folder *within* a cloud drive."""
    # Library / CloudStorage / GoogleDrive-name / My Drive / JEE
    return inside[:2] in _CLOUD and len(inside) >= 4


def shown(path: str) -> str:
    """*path* as a person would name it: ``Documents/JEE``."""
    try:
        return Path(path).relative_to(_home()).as_posix() if path else ""
    except ValueError:
        return path


def usable(path: str, *, for_saving: bool = False) -> Path:
    """The folder at *path*, or :class:`FolderError` if it must not be used.

    A whole home folder, Documents or a disk would bring in private papers that
    have nothing to do with studying. Saving a new file in Documents is fine.
    """
    try:
        folder = _as_on_disk(Path(path).expanduser().resolve(strict=True))
    except (OSError, RuntimeError, ValueError):
        raise FolderError("That folder could not be found.") from None
    if not folder.is_dir():
        raise FolderError("That is a file. Choose the folder it is in.")
    home = _home()
    if folder == home or folder in home.parents:
        raise FolderError("That is too much. Choose a folder with only study files.")
    if folder.is_relative_to(home):
        inside = folder.relative_to(home).parts
        whole = len(inside) == 1 and inside[0].lower() in _WHOLE_ACCOUNT
        if whole and not for_saving:
            raise FolderError(
                f"{inside[0]} may hold private papers too. Make a folder inside it, "
                "such as JEE, and choose that."
            )
        private = any(part.startswith(".") for part in inside)
        library = inside[0].lower() == "library"
        if private or (library and not _in_cloud_drive(inside)):
            raise FolderError("That folder belongs to the system. Choose another one.")
        return folder
    if sys.platform == "win32":
        disk = folder.anchor != home.anchor and len(folder.parts) >= 2
    else:
        # A folder on another disk: /Volumes/USB/JEE
        disk = folder.parts[1] in ("Volumes", "media", "mnt") and len(folder.parts) >= 4
    if not disk:
        raise FolderError("Choose a folder in your own account or on another disk.")
    return folder


# -- what is remembered -----------------------------------------------------


def _state_file() -> Path:
    return DEFAULT_CONFIG_DIR / "study-folders.json"


def _load() -> dict[str, dict[str, Any]]:
    """For each shelf: the folder's path, its files and how the last check went."""
    try:
        data = json.loads(_state_file().read_text(encoding="utf-8"))
        return {
            shelf: entry
            for shelf, entry in data["folders"].items()
            if isinstance(entry["path"], str) and isinstance(entry["files"], dict)
        }
    except FileNotFoundError:
        return {}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        logger.warning("The list of study folders is unreadable; starting again")
        return {}


def _store(shelf: str, entry: dict[str, Any] | None) -> None:
    folders = _load()
    if entry is None:
        folders.pop(shelf, None)
    else:
        folders[shelf] = entry
    secure_write_text(_state_file(), json.dumps({"folders": folders}, indent=1))


# -- looking through a folder -----------------------------------------------


class _Found(NamedTuple):
    #: Path inside the folder, with "/" -> size and time of change.
    files: dict[str, tuple[int, float]]
    #: Folders that could not be opened. What is in them is unknown, not gone.
    closed: list[str]


def _entries(folder: Path) -> Iterator[os.DirEntry[str]]:
    with os.scandir(folder) as found:
        yield from sorted(found, key=lambda entry: entry.name)


def _look(root: Path) -> _Found:
    """The files that can be read, without following links out of the folder.

    PDFs that Jarvis saved there are left out: its answers are not a source.
    """
    from openjarvis.server.saved_files import saved_here

    own = saved_here()
    found = _Found({}, [])
    waiting = [(root, "", 0)]
    seen = 0
    while waiting:
        folder, prefix, depth = waiting.pop()
        try:
            entries = list(_entries(folder))
        except OSError:
            if folder == root:
                raise
            found.closed.append(prefix)
            continue
        for entry in entries:
            seen += 1
            if seen > MAX_SEEN:
                raise FolderError(
                    f"This folder has more than {MAX_SEEN} files. Choose a smaller one."
                )
            if entry.name.startswith((".", "~$")) or entry.is_symlink():
                continue
            name = prefix + entry.name
            if entry.is_dir(follow_symlinks=False):
                if depth < MAX_DEPTH:
                    waiting.append((Path(entry.path), f"{name}/", depth + 1))
            elif Path(entry.name).suffix.lower() in _TYPES:
                try:
                    info = entry.stat(follow_symlinks=False)
                except OSError:
                    found.closed.append(name)
                    continue
                if entry.path not in own and not is_sensitive_file(entry.path):
                    found.files[name] = (info.st_size, info.st_mtime)
    return found


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


async def _take_in(
    shelf: str, root: Path, name: str, size: int, changed: float, entry: dict[str, Any]
) -> dict[str, Any]:
    """Read one new or changed file; returns what to remember about it."""
    files = entry["files"]
    earlier = files.get(name, {})
    note: dict[str, Any] = {"size": size, "changed": changed}
    if size > MAX_FILE_BYTES:
        limit = MAX_FILE_BYTES // (1024 * 1024)
        return {**note, "problem": f"It is larger than {limit} MB."}
    ext = PurePosixPath(name).suffix.lower()
    try:
        data = await asyncio.to_thread((root / name).read_bytes)
    except OSError:
        # Perhaps in a cloud drive while offline. No size, so it is tried again.
        problem = "It could not be opened just now. Jarvis will try again."
        return {**earlier, "size": -1, "changed": changed, "problem": problem}
    try:
        # allow_cloud: nobody asked for this file to be sent anywhere.
        text = await uploads.read_document(data, ext, allow_cloud=False)
    except Exception as exc:  # noqa: BLE001 - one bad file must not stop the rest
        google_common.log_failure(logger, "Could not read a file in the folder", exc)
        return {**note, "problem": "It may be damaged or password-protected."}
    digest = hashlib.sha256(data).hexdigest()
    del data
    title = PurePosixPath(name).name
    replaces = earlier.get("doc", "") if earlier.get("own") else ""
    with uploads.open_store() as store:
        same = [
            doc for doc in uploads.same_content(store, shelf, digest) if doc != replaces
        ]
        if same:
            # Already there, under another name or from an upload: keep that one.
            if replaces and not _shared(files, name, replaces):
                store.delete(replaces)
            own = any(f.get("doc") == same[0] and f.get("own") for f in files.values())
            return {**note, "doc": same[0], "own": own}
        if replaces and _shared(files, name, replaces):
            replaces = ""
        saved = await asyncio.to_thread(
            uploads.save_document,
            store,
            text.parts,
            title=title,
            doc_type=ext.lstrip("."),
            digest=digest,
            replaces=replaces,
            shelf=shelf,
            extra={"folder": name},
        )
        if not saved.chunks and replaces:
            store.delete(replaces)
    if not saved.chunks:
        problem = "No text could be read from it."
        if ext in _SCANS:
            problem = (
                "It is a scan or picture that could not be read on this computer. "
                "Add it with Upload Files to have Gemini read it."
            )
        return {**note, "problem": problem}
    note |= {"doc": saved.doc_id, "own": True}
    if text.incomplete:
        note["problem"] = "Only part of it could be read: some pages are scans."
    return note


def _shared(files: dict[str, dict[str, Any]], name: str, doc: str) -> bool:
    """Whether a file other than *name* has the same document."""
    return any(f.get("doc") == doc for other, f in files.items() if other != name)


def _moved(files: dict[str, Any], gone: list[str], size: int, changed: float) -> str:
    """The missing file that a new one with this size and time used to be."""
    for name in gone:
        if (files[name]["size"], files[name]["changed"]) == (size, changed):
            return name
    return ""


async def check(shelf: str) -> None:
    """Bring *shelf* up to date with its folder."""
    async with _LOCK:
        entry = _load().get(shelf)
        if entry is not None:
            await _check(shelf, entry)


async def _check(shelf: str, entry: dict[str, Any]) -> None:
    root = Path(entry["path"])
    files = entry["files"]
    entry["problem"] = ""
    try:
        found = await asyncio.to_thread(_look, root)
    except FolderError as exc:
        entry["problem"] = str(exc)
    except PermissionError:
        entry["problem"] = "Jarvis is not allowed to open this folder."
        if sys.platform == "darwin":
            entry["problem"] += (
                " Allow it in System Settings, Privacy & Security, Files and Folders."
            )
    except OSError:
        # A disk that is not plugged in must not empty the Study Material.
        entry["problem"] = "The folder is not there now. What was read from it is kept."
    if entry["problem"]:
        _store(shelf, entry)
        return

    gone = [
        name
        for name in files
        if name not in found.files
        and not any(name.startswith(closed) for closed in found.closed)
    ]
    # Files read before come first, so that new ones cannot push them out.
    names = sorted(found.files, key=lambda name: (name not in files, name))
    entry["left_out"] = max(0, len(names) - MAX_FILES)
    for name in names[:MAX_FILES]:
        if shelf in _ENDING:
            return
        size, changed = found.files[name]
        known = files.get(name)
        if known and (known["size"], known["changed"]) == (size, changed):
            continue
        if time.time() - changed < SETTLE_SECONDS:
            continue
        before = "" if known else _moved(files, gone, size, changed)
        try:
            if before:
                gone.remove(before)
                files[name] = files.pop(before)
                await asyncio.to_thread(_rename, files[name], name)
            else:
                files[name] = await _take_in(shelf, root, name, size, changed, entry)
        except Exception as exc:  # noqa: BLE001 - tried again at the next check
            google_common.log_failure(logger, "Could not save a file's text", exc)
            continue
        # After each file, so that closing the app loses nothing.
        _store(shelf, entry)
    for name in gone:
        lost = files.pop(name)
        if lost.get("own") and not _shared(files, name, lost["doc"]):
            with uploads.open_store() as store:
                store.delete(lost["doc"])
    entry["checked"] = _now()
    _store(shelf, entry)


def _rename(known: dict[str, Any], name: str) -> None:
    """Show a moved file's document under its new name."""
    if not known.get("own"):
        return
    with uploads.open_store() as store, store._conn:
        store._conn.execute(
            "UPDATE knowledge_chunks SET title = ?, metadata = "
            "json_set(metadata, '$.folder', ?, '$.title', ?) WHERE doc_id = ?",
            (
                PurePosixPath(name).name,
                name,
                PurePosixPath(name).name,
                known["doc"],
            ),
        )


# -- for the app ------------------------------------------------------------


@asynccontextmanager
async def _changing(shelf: str) -> AsyncIterator[None]:
    """The lock, without waiting for a long check of *shelf* to finish."""
    _ENDING.add(shelf)
    try:
        async with _LOCK:
            _ENDING.discard(shelf)
            yield
    finally:
        _ENDING.discard(shelf)


async def choose(shelf: str, path: str) -> None:
    """Follow the folder at *path* from now on. Raises :class:`FolderError`."""
    folder = await asyncio.to_thread(usable, path)
    async with _changing(shelf):
        current = _load().get(shelf)
        if current and current["path"] == str(folder):
            return
        if current:
            await asyncio.to_thread(_drop, shelf, current)
        _store(shelf, {"path": str(folder), "files": {}, "checked": "", "problem": ""})


def check_soon(shelf: str) -> None:
    """Check without making the caller wait: big books take minutes to read."""
    if shelf in _ASKED:
        return

    async def run() -> None:
        try:
            await check(shelf)
        except Exception as exc:  # noqa: BLE001 - the next check may work
            google_common.log_failure(logger, "Could not check a study folder", exc)
        finally:
            _ASKED.pop(shelf, None)

    _ASKED[shelf] = asyncio.create_task(run())


def _drop(shelf: str, entry: dict[str, Any]) -> None:
    with uploads.open_store() as store:
        for doc in {f["doc"] for f in entry["files"].values() if f.get("own")}:
            store.delete(doc)
    _store(shelf, None)


async def stop(shelf: str) -> None:
    """Stop following the folder and take out what was read from it."""
    async with _changing(shelf):
        entry = _load().get(shelf)
        if entry:
            await asyncio.to_thread(_drop, shelf, entry)


def path_of(shelf: str) -> str:
    """The folder that is followed, or "" if there is none."""
    return _load().get(shelf, {}).get("path", "")


def status(shelf: str) -> dict[str, Any]:
    """The folder and how it is going; an empty path when there is none."""
    entry = _load().get(shelf)
    if entry is None:
        return {"path": ""}
    files = entry["files"]
    with uploads.open_store() as store:
        # Not from *files*: a document can also be deleted from the list.
        documents = store._conn.execute(
            "SELECT COUNT(DISTINCT doc_id) FROM knowledge_chunks WHERE source = ? "
            "AND json_extract(metadata, '$.folder') <> '' AND deleted_at IS NULL",
            (shelf,),
        ).fetchone()[0]
    return {
        "path": entry["path"],
        "files": documents,
        #: When it was last looked through; "" before the first time has ended.
        "checked": entry.get("checked", ""),
        "checking": shelf in _ASKED,
        "problem": entry.get("problem", ""),
        "leftOut": entry.get("left_out", 0),
        "limit": MAX_FILES,
        "unread": [
            {"name": name, "why": f["problem"]}
            for name, f in sorted(files.items())
            if f.get("problem")
        ],
    }


async def check_all() -> None:
    for shelf in _load():
        try:
            await check(shelf)
        except Exception as exc:  # noqa: BLE001 - the next check may work
            google_common.log_failure(logger, "Could not check a study folder", exc)


async def keep_up_to_date() -> None:
    """Check the folders for as long as the app runs."""
    await asyncio.sleep(FIRST_CHECK_SECONDS)
    while True:
        await check_all()
        await asyncio.sleep(CHECK_EVERY_SECONDS)


__all__ = [
    "FolderError",
    "check",
    "check_all",
    "check_soon",
    "choose",
    "keep_up_to_date",
    "status",
    "stop",
    "usable",
]
