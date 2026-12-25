"""``/v1/study``: the folder that Study Material follows, and web notes.

``assistant`` in every request says whose Study Material it is about; the
tutor's when it is empty.
"""

from __future__ import annotations

import asyncio
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from openjarvis.server import assistant_maker, study_folder, study_notes
from openjarvis.server.assistants import AssistantError
from openjarvis.server.origin import require_trusted_origin
from openjarvis.server.upload_router import open_store, shelf_for

router = APIRouter(
    prefix="/v1/study",
    tags=["study"],
    dependencies=[Depends(require_trusted_origin)],
)


class ForAssistant(BaseModel):
    assistant: str = Field("", max_length=60)


class FolderRequest(ForAssistant):
    path: str = Field(max_length=2000)


class DraftRequest(ForAssistant):
    topic: str = Field(max_length=500)
    #: The note to bring up to date, if it is not a new one.
    note: str = Field("", max_length=40)
    adultConfirmed: Any = False


class Source(BaseModel):
    title: str = Field("", max_length=500)
    url: str = Field(max_length=2000)


class NoteRequest(ForAssistant):
    topic: str = Field(max_length=500)
    title: str = Field(max_length=500)
    text: str = Field(max_length=20_000)
    sources: list[Source] = Field(max_length=10)
    note: str = Field("", max_length=40)


def _http(exc: AssistantError) -> HTTPException:
    return HTTPException(status_code=exc.status, detail=exc.message)


# -- folder -----------------------------------------------------------------


@router.get("/folder")
def folder(assistant: str = "") -> dict[str, Any]:
    return study_folder.status(shelf_for(assistant))


@router.post("/folder")
async def choose_folder(body: FolderRequest) -> dict[str, Any]:
    """Follow a folder. ``checking`` is true while it is being read."""
    shelf = await asyncio.to_thread(shelf_for, body.assistant)
    try:
        await study_folder.choose(shelf, body.path)
    except study_folder.FolderError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from None
    study_folder.check_soon(shelf)
    return await asyncio.to_thread(study_folder.status, shelf)


@router.post("/folder/check")
async def check_folder(body: ForAssistant) -> dict[str, Any]:
    """Look for new, changed and deleted files now."""
    shelf = await asyncio.to_thread(shelf_for, body.assistant)
    study_folder.check_soon(shelf)
    return await asyncio.to_thread(study_folder.status, shelf)


@router.delete("/folder")
async def stop_folder(assistant: str = "") -> dict[str, Any]:
    """Stop following it. The files stay where they are."""
    shelf = await asyncio.to_thread(shelf_for, assistant)
    await study_folder.stop(shelf)
    return await asyncio.to_thread(study_folder.status, shelf)


# -- web notes --------------------------------------------------------------


@router.post("/notes/draft")
async def draft_note(body: DraftRequest, request: Request) -> dict[str, Any]:
    """Research a topic and write a draft. Nothing is saved."""
    # Google's terms require adults; only a literal JSON ``true`` confirms.
    if body.adultConfirmed is not True:
        raise HTTPException(
            status_code=403, detail="Please confirm that you are 18 or older."
        )
    shelf = await asyncio.to_thread(shelf_for, body.assistant)
    try:
        earlier = ""
        if body.note:
            note = await asyncio.to_thread(study_notes.load, body.note)
            if note["shelf"] != shelf:
                raise study_notes.NoteError(404, "no_note", "That note is not here.")
            earlier = study_notes.shown(note)["text"]
        model = assistant_maker.model_for(request.app.state)
        return await study_notes.draft(body.topic, model, earlier)
    except AssistantError as exc:
        raise _http(exc) from None


@router.post("/notes")
def save_note(body: NoteRequest) -> dict[str, Any]:
    """Keep a draft that the learner has read."""
    shelf = shelf_for(body.assistant)
    try:
        return study_notes.save(
            shelf,
            body.topic,
            body.title,
            body.text,
            [source.model_dump() for source in body.sources],
            body.note,
        )
    except AssistantError as exc:
        raise _http(exc) from None


@router.get("/notes/{note_id}")
def read_note(note_id: str) -> dict[str, Any]:
    try:
        return study_notes.shown(study_notes.load(note_id))
    except AssistantError as exc:
        raise _http(exc) from None


@router.post("/notes/{note_id}/undo")
def undo_note(note_id: str) -> dict[str, Any]:
    """Back to the version before; ``{"note": null}`` once there is none."""
    try:
        return {"note": study_notes.undo(note_id)}
    except AssistantError as exc:
        raise _http(exc) from None


async def forget_assistant(shelf: str) -> None:
    """Take away everything on the shelf of an assistant that was deleted."""
    await study_folder.stop(shelf)

    def clear() -> None:
        study_notes.forget_shelf(shelf)
        with open_store() as store:
            store.delete_by_source(shelf)

    await asyncio.to_thread(clear)


__all__ = ["forget_assistant", "router"]
