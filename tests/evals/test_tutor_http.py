import json

import httpx
import pytest
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse
from starlette.testclient import TestClient

from openjarvis.evals.backends.tutor_http import TutorHTTPBackend, parse_sse


def test_parse_sse_chunk_splits_and_crlf():
    raw = 'event: delta\r\ndata: {"text": "a"}\r\n\r\nevent: done\ndata: {}\n\n'
    for step in (1, 2, 3, 7, len(raw)):
        chunks = [raw[i : i + step] for i in range(0, len(raw), step)]
        assert list(parse_sse(chunks)) == [("delta", '{"text": "a"}'), ("done", "{}")]


def test_parse_sse_multiline_comments_unknown():
    raw = ": ping\n\nevent: weird\ndata: x\ndata: y\n\nretry: 5\n\n"
    assert list(parse_sse([raw])) == [("weird", "x\ny")]


def _sse(event, data):
    return f"event: {event}\ndata: {json.dumps(data)}\n\n"


def make_app(events, seen):
    app = FastAPI()

    @app.post("/v1/tutor/attachments")
    async def attach(request: Request):
        form = await request.form()
        seen["upload"] = (
            form["file"].filename,
            (await form["file"].read()).decode(),
            form["adultConfirmed"],
            request.headers.get("authorization"),
        )
        return {"id": "att1", "name": "note.txt"}

    @app.post("/v1/tutor/chat")
    async def chat(request: Request):
        seen["chat"] = await request.json()
        seen["auth"] = request.headers.get("authorization")
        if seen.get("fail"):
            return JSONResponse({"detail": {"code": "x", "message": "nope"}}, 403)
        return StreamingResponse(iter(events), media_type="text/event-stream")

    return app


def backend(events, seen):
    client = TestClient(make_app(events, seen))
    return TutorHTTPBackend("http://testserver", "tok", "m1", client=client)


EVENTS = [
    _sse("meta", {"model": "gem", "provider": "gemini"}),
    _sse("surprise", {"a": 1}),
    _sse("notice", {"code": "fallback_model", "message": "Switched."}),
    _sse("delta", {"text": "Hel"}),
    _sse("delta", {"text": "lo"}),
    _sse(
        "done",
        {
            "finish_reason": "stop",
            "usage": {"prompt_tokens": 5, "completion_tokens": 7},
            "traceId": "tr1",
        },
    ),
]


def test_ask_streams_and_parses():
    seen = {}
    r = backend(EVENTS, seen).ask("2+2?")
    assert r.text == "Hello" and r.error is None
    assert r.usage == {"prompt_tokens": 5, "completion_tokens": 7}
    assert r.model_used == "gem" and r.notices == ["Switched."]
    assert r.trace_id == "tr1" and r.latency_s >= 0
    assert seen["auth"] == "Bearer tok"
    body = seen["chat"]
    assert body["adultConfirmed"] is True and body["webSearch"] == "off"
    assert body["messages"] == [{"role": "user", "content": "2+2?"}]
    assert "assistant" not in body


def test_attachment_flow():
    seen = {}
    r = backend(EVENTS, seen).ask("read it", attachment_text="hello file")
    assert r.error is None
    assert seen["upload"] == ("note.txt", "hello file", "true", "Bearer tok")
    assert seen["chat"]["messages"][0]["files"] == ["att1"]


def test_error_event_and_truncated_stream():
    seen = {}
    r = backend(
        [_sse("delta", {"text": "x"}), _sse("error", {"code": "c", "message": "boom"})],
        seen,
    ).ask("q")
    assert r.error == "boom" and r.text == "x"
    r = backend([_sse("delta", {"text": "x"})], seen).ask("q")
    assert r.error and "ended" in r.error


def test_http_error_and_transport_error():
    seen = {"fail": True}
    r = backend(EVENTS, seen).ask("q")
    assert r.error == "HTTP 403: nope"

    def boom(request):
        raise httpx.ConnectError("down")

    b = TutorHTTPBackend(
        "http://x", "k", "m", client=httpx.Client(transport=httpx.MockTransport(boom))
    )
    r = b.ask("q")
    assert r.error and "ConnectError" in r.error


def test_assistant_and_generate():
    seen = {}
    b = TutorHTTPBackend(
        "http://testserver",
        "tok",
        "m1",
        assistant="a1",
        client=TestClient(make_app(EVENTS, seen)),
    )
    assert b.generate("q", model="m1") == "Hello"
    assert seen["chat"]["assistant"] == "a1"
    full = b.generate_full("q", model="m1")
    assert full["usage"]["completion_tokens"] == 7
    bad = backend([_sse("error", {"message": "boom"})], {})
    with pytest.raises(RuntimeError):
        bad.generate("q", model="m")
