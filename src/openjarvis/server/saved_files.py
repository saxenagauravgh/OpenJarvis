"""Saving answers and worksheets as PDF files in a folder of the user.

The app makes the PDF and sends it here when the user presses a button; a model
cannot. A file is always new: nothing on the disk is ever changed or replaced.
"""

from __future__ import annotations

import json
import logging
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from openjarvis.core.config import DEFAULT_CONFIG_DIR
from openjarvis.security.file_utils import secure_write_text
from openjarvis.server import study_folder
from openjarvis.server.origin import require_trusted_origin

logger = logging.getLogger("openjarvis.server.saved_files")

router = APIRouter(
    prefix="/v1/saved-files",
    tags=["saved-files"],
    dependencies=[Depends(require_trusted_origin)],
)

MAX_BYTES = 60 * 1024 * 1024
#: How many saved files are remembered, so that they are not read as sources.
_REMEMBERED = 1000
_LONGEST_NAME = 70
_UNSAFE = re.compile(r'[\\/:*?"<>|$`~#%{}\x00-\x1f\u200b-\u200f\u202a-\u202e]+')


class FolderRequest(BaseModel):
    path: str = Field(min_length=1, max_length=2000)


class ShowRequest(BaseModel):
    name: str = Field(min_length=1, max_length=300)


def _state_file() -> Path:
    return DEFAULT_CONFIG_DIR / "saved-files.json"


def _state() -> tuple[str, list[str]]:
    """The chosen folder ("" if none was) and the files saved so far."""
    try:
        data = json.loads(_state_file().read_text(encoding="utf-8"))
        return str(data["folder"]), [str(file) for file in data["files"]]
    except (OSError, ValueError, KeyError, TypeError):
        return "", []


def _remember(folder: str, files: list[str]) -> None:
    state = {"folder": folder, "files": files[-_REMEMBERED:]}
    secure_write_text(_state_file(), json.dumps(state, indent=1))


def saved_here() -> frozenset[str]:
    """Paths of files that Jarvis wrote itself."""
    return frozenset(_state()[1])


def _folder() -> Path:
    """The chosen folder, or Documents/Jarvis if none was chosen."""
    chosen = _state()[0]
    if chosen:
        return study_folder.usable(chosen, for_saving=True)
    folder = study_folder._home() / "Documents" / "Jarvis"
    folder.mkdir(parents=True, exist_ok=True)
    return folder.resolve()


def file_name(title: str) -> str:
    """*title* as a file name that every system accepts, without its ending."""
    name = " ".join(_UNSAFE.sub(" ", title).split())
    if len(name) > _LONGEST_NAME:
        name = name[:_LONGEST_NAME].rsplit(" ", 1)[0]
    return name.strip(" .-_") or "Notes from Jarvis"


def write_new(folder: Path, name: str, data: bytes) -> Path:
    """Write *data* to a PDF that did not exist before."""
    for number in range(1, 1000):
        ending = "" if number == 1 else f" ({number})"
        path = folder / f"{name}{ending}.pdf"
        try:
            with open(path, "xb") as out:
                out.write(data)
            return path
        except FileExistsError:
            continue
    raise OSError("too many files of this name")


@router.get("")
def where() -> dict[str, Any]:
    """The folder that was chosen, or the one that would be made."""
    return {"folder": study_folder.shown(_state()[0]) or "Documents/Jarvis"}


@router.post("/folder")
def choose(body: FolderRequest) -> dict[str, Any]:
    """Save in this folder from now on."""
    try:
        folder = study_folder.usable(body.path, for_saving=True)
    except study_folder.FolderError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    _remember(str(folder), _state()[1])
    return {"folder": study_folder.shown(str(folder))}


@router.post("")
def save(file: UploadFile = File(...), title: str = Form("")) -> dict[str, Any]:
    data = file.file.read(MAX_BYTES + 1)
    if len(data) > MAX_BYTES:
        raise HTTPException(status_code=413, detail="This PDF is too large to save.")
    if not data.startswith(b"%PDF-"):
        raise HTTPException(status_code=415, detail="Only PDF files can be saved.")
    try:
        folder = _folder()
        path = write_new(folder, file_name(title), data)
    except study_folder.FolderError as exc:
        raise HTTPException(
            status_code=409, detail=f"{exc} Choose another folder for your files."
        ) from None
    except PermissionError:
        raise HTTPException(
            status_code=403,
            detail="Your computer does not let Jarvis write in that folder. Choose "
            "another one, or allow it in System Settings, Privacy & Security, "
            "Files and Folders.",
        ) from None
    except OSError:
        logger.warning("Could not save a PDF", exc_info=True)
        raise HTTPException(
            status_code=500, detail="The file could not be saved in that folder."
        ) from None
    chosen, files = _state()
    _remember(chosen, [*files, str(path)])
    return {"name": path.name, "folder": study_folder.shown(str(folder))}


@router.post("/show")
def show(body: ShowRequest) -> dict[str, bool]:
    """Show a file that was saved here in Finder, or in the file manager."""
    saved = (Path(file) for file in reversed(_state()[1]))
    path = next((file for file in saved if file.name == body.name), None)
    if path is None or not path.is_file():
        raise HTTPException(status_code=404, detail="That file is no longer there.")
    if sys.platform == "darwin":
        command = ["/usr/bin/open", "-R", str(path)]
    elif sys.platform == "win32":
        command = ["explorer", f"/select,{path}"]
    else:
        command = ["xdg-open", str(path.parent)]
    subprocess.Popen(command, stdin=subprocess.DEVNULL)
    return {"shown": True}


__all__ = ["file_name", "router", "saved_here", "write_new"]
