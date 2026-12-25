"""Daily copies of the chats, which otherwise live only in the app's web storage.

One JSON file per day in ``<config dir>/chat-backups``, readable only by the
owner. The app sends its chats while it is open; the newest ``KEEP_DAYS`` files
are kept.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import tempfile
from datetime import date
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request

from openjarvis.core.paths import get_config_dir
from openjarvis.server.origin import require_trusted_origin

logger = logging.getLogger("openjarvis.server.chat_backup")

KEEP_DAYS = 14
MAX_BYTES = 25 * 1024 * 1024
_NAME = re.compile(r"^chats-(\d{4}-\d{2}-\d{2})\.json$")
_DATE = re.compile(r"^\d{4}-\d{2}-\d{2}$")

router = APIRouter(
    prefix="/v1/chat-backups",
    tags=["chat-backups"],
    dependencies=[Depends(require_trusted_origin)],
)


def _folder() -> Path:
    return get_config_dir() / "chat-backups"


def _files() -> list[tuple[str, Path]]:
    """(date, file) for every backup, newest first."""
    folder = _folder()
    if not folder.is_dir():
        return []
    found = [(m.group(1), p) for p in folder.iterdir() if (m := _NAME.match(p.name))]
    return sorted(found, reverse=True)


def _with_earlier(chats: list[Any], path: Path) -> list[Any]:
    """*chats* and those that only the copy at *path* has.

    A chat that was deleted, or lost, stays in the copy of its last day.
    """
    try:
        earlier = load(path)
    except FileNotFoundError:
        return chats
    except (OSError, ValueError):
        logger.warning("Today's chat backup could not be read and is replaced")
        return chats
    now = {chat.get("id") for chat in chats if isinstance(chat, dict)}
    gone = [c for c in earlier if isinstance(c, dict) and c.get("id") not in now]
    return [*chats, *gone]


def save(chats: list[Any], day: str) -> None:
    folder = _folder()
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    chats = _with_earlier(chats, folder / f"chats-{day}.json")
    # Written beside the old copy and swapped in, so a crash cannot spoil it.
    handle, name = tempfile.mkstemp(dir=folder, prefix=".chats-")
    try:
        with os.fdopen(handle, "w", encoding="utf-8") as out:
            json.dump({"version": 1, "chats": chats}, out, ensure_ascii=False)
        os.replace(name, folder / f"chats-{day}.json")
    except BaseException:
        Path(name).unlink(missing_ok=True)
        raise
    for _, old in _files()[KEEP_DAYS:]:
        old.unlink(missing_ok=True)


def load(path: Path) -> list[Any]:
    data = json.loads(path.read_text(encoding="utf-8"))
    chats = data.get("chats") if isinstance(data, dict) else None
    if not isinstance(chats, list):
        raise ValueError("not a chat backup")
    return chats


def _listing() -> list[dict[str, Any]]:
    found = []
    for day, path in _files():
        try:
            found.append({"date": day, "chats": len(load(path))})
        except (OSError, ValueError):
            logger.warning("The chat backup of %s could not be read", day)
    return found


@router.get("")
async def list_backups() -> dict[str, Any]:
    return {"backups": await asyncio.to_thread(_listing)}


@router.get("/{day}")
async def read_backup(day: str) -> dict[str, Any]:
    path = _folder() / f"chats-{day}.json"
    if not _DATE.fullmatch(day) or not path.is_file():
        raise HTTPException(404, "There is no backup for that day.")
    try:
        return {"chats": await asyncio.to_thread(load, path)}
    except (OSError, ValueError):
        raise HTTPException(422, "This backup could not be read.") from None


@router.post("")
async def write_backup(request: Request) -> dict[str, Any]:
    body = bytearray()
    async for piece in request.stream():
        body += piece
        if len(body) > MAX_BYTES:
            raise HTTPException(413, "The chats are too large to back up.")
    try:
        chats = json.loads(bytes(body))["chats"]
    except (ValueError, KeyError, TypeError):
        raise HTTPException(400, "Send the chats as JSON.") from None
    if not isinstance(chats, list) or not chats:
        raise HTTPException(400, "There are no chats to back up.")
    await asyncio.to_thread(save, chats, date.today().isoformat())
    return {"saved": len(chats)}


__all__ = ["KEEP_DAYS", "router"]
