"""``/v1/assistants``: list, make, test, switch and undo assistants.

Errors are ``{"detail": {"code", "message"}}``. Nothing is activated except by
``POST /v1/assistants/{id}/activate``.
"""

from __future__ import annotations

import asyncio
from typing import Any, List, Optional

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel

from openjarvis.server import assistant_maker, assistants
from openjarvis.server.assistants import AssistantError
from openjarvis.server.origin import require_trusted_origin
from openjarvis.server.study_routes import forget_assistant
from openjarvis.server.tutor_knowledge import shelf_of

router = APIRouter(
    prefix="/v1/assistants",
    tags=["assistants"],
    dependencies=[Depends(require_trusted_origin)],
)


def _http(exc: AssistantError) -> HTTPException:
    return HTTPException(
        status_code=exc.status, detail={"code": exc.code, "message": exc.message}
    )


def _adult(value: Any) -> None:
    # Only a literal JSON ``true`` confirms.
    if value is not True:
        raise HTTPException(
            status_code=403,
            detail={
                "code": "age_unconfirmed",
                "message": "Please confirm that you are 18 or older.",
            },
        )


async def _run(function, *args):
    """Run a storage call off the event loop, turning refusals into HTTP errors."""
    try:
        return await asyncio.to_thread(function, *args)
    except AssistantError as exc:
        raise _http(exc) from None


class DraftRequest(BaseModel):
    request: str
    languages: Optional[List[str]] = None
    #: Optional guided answers: exam, hours_per_day, weak_topics (300 chars each).
    answers: Optional[dict[str, Any]] = None
    adultConfirmed: Any = False


class TestRequest(BaseModel):
    adultConfirmed: Any = False


class ReviseRequest(BaseModel):
    feedback: str
    adultConfirmed: Any = False


class AssistantBody(BaseModel):
    name: Optional[str] = None
    description: Optional[str] = None
    soul: Optional[str] = None
    languages: Optional[List[str]] = None
    features: Optional[dict[str, Any]] = None
    starters: Optional[List[str]] = None
    tests: Optional[List[dict[str, Any]]] = None


def _detail(item: assistants.Assistant) -> dict[str, Any]:
    return item.detail(assistants.history(item.id))


@router.get("")
async def list_assistants() -> dict[str, Any]:
    items = await _run(assistants.list_all)
    active = await _run(assistants.active_id)
    return {"active": active, "items": [item.summary() for item in items]}


@router.post("/draft")
async def draft(body: DraftRequest, request: Request) -> dict[str, Any]:
    _adult(body.adultConfirmed)
    try:
        made = await assistant_maker.draft(
            request.app.state, body.request, body.languages, body.answers
        )
    except AssistantError as exc:
        raise _http(exc) from None
    return {"draft": made}


@router.post("", status_code=201)
async def create(body: AssistantBody) -> dict[str, Any]:
    item = await _run(assistants.create, body.model_dump())
    return await _run(_detail, item)


@router.get("/{assistant_id}")
async def read(assistant_id: str) -> dict[str, Any]:
    item = await _run(assistants.get, assistant_id)
    return await _run(_detail, item)


@router.put("/{assistant_id}")
async def update(assistant_id: str, body: AssistantBody) -> dict[str, Any]:
    patch = body.model_dump(exclude_unset=True)
    item = await _run(assistants.update, assistant_id, patch)
    return await _run(_detail, item)


@router.post("/{assistant_id}/test")
async def test(assistant_id: str, body: TestRequest, request: Request) -> dict:
    _adult(body.adultConfirmed)
    item = await _run(assistants.get, assistant_id)
    if not item.tests:
        raise HTTPException(
            status_code=400,
            detail={"code": "no_tests", "message": "This assistant has no tests."},
        )
    try:
        results = await assistant_maker.run_tests(
            request.app.state, item, request.is_disconnected
        )
    except AssistantError as exc:
        raise _http(exc) from None
    return {"results": results}


@router.post("/{assistant_id}/revise")
async def revise(
    assistant_id: str, body: ReviseRequest, request: Request
) -> dict[str, str]:
    _adult(body.adultConfirmed)
    item = await _run(assistants.get, assistant_id)
    try:
        soul = await assistant_maker.revise(request.app.state, item, body.feedback)
    except AssistantError as exc:
        raise _http(exc) from None
    return {"soul": soul}


@router.post("/{assistant_id}/activate")
async def activate(assistant_id: str) -> dict[str, str]:
    return {"active": await _run(assistants.activate, assistant_id)}


@router.post("/{assistant_id}/undo")
async def undo(assistant_id: str) -> dict[str, Any]:
    item = await _run(assistants.undo, assistant_id)
    return await _run(_detail, item)


@router.delete("/{assistant_id}", status_code=204)
async def delete(assistant_id: str) -> Response:
    await _run(assistants.delete, assistant_id)
    # A new assistant could get the same id, and must not find these files.
    await forget_assistant(shelf_of(assistant_id))
    return Response(status_code=204)


__all__ = ["router"]
