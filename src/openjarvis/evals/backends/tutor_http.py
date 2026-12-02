"""Backend that drives the real tutor route (``POST /v1/tutor/chat``, SSE).

Unlike ``jarvis_direct`` it goes through the persona, notes and fallbacks the
app really uses. The API key is only sent as a bearer header and never logged.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from typing import Any, Dict, Iterable, Iterator, List, Optional, Tuple

import httpx

from openjarvis.evals.core.backend import InferenceBackend


@dataclass
class TutorReply:
    text: str = ""
    usage: Dict[str, int] = field(
        default_factory=lambda: {"prompt_tokens": 0, "completion_tokens": 0}
    )
    model_used: str = ""
    notices: List[str] = field(default_factory=list)
    error: Optional[str] = None
    latency_s: float = 0.0
    trace_id: Optional[str] = None


def parse_sse(chunks: Iterable[str]) -> Iterator[Tuple[str, str]]:
    """Yield ``(event, data)`` from text chunks split anywhere.

    Handles CRLF/CR/LF, multi-line ``data:``, comments and unknown fields.
    """
    buf = ""
    event = ""
    data: List[str] = []

    def flush() -> Optional[Tuple[str, str]]:
        nonlocal event, data
        out = None
        if data or event:
            out = (event or "message", "\n".join(data))
        event, data = "", []
        return out

    for chunk in chunks:
        buf += chunk
        buf = buf.replace("\r\n", "\n")
        # A lone trailing CR may be half of a CRLF split across chunks.
        tail = ""
        if buf.endswith("\r"):
            buf, tail = buf[:-1], "\r"
        buf = buf.replace("\r", "\n")
        *lines, buf = buf.split("\n")
        buf += tail
        for line in lines:
            if line == "":
                item = flush()
                if item:
                    yield item
            elif line.startswith(":"):
                continue
            else:
                name, _, value = line.partition(":")
                if value.startswith(" "):
                    value = value[1:]
                if name == "event":
                    event = value
                elif name == "data":
                    data.append(value)
    buf = buf.replace("\r", "")
    if buf:
        name, _, value = buf.partition(":")
        value = value[1:] if value.startswith(" ") else value
        if name == "data":
            data.append(value)
        elif name == "event":
            event = value
    item = flush()
    if item:
        yield item


def _error_text(response: httpx.Response) -> str:
    try:
        body = response.json()
        detail = body.get("detail", body) if isinstance(body, dict) else body
        if isinstance(detail, dict) and detail.get("message"):
            return f"HTTP {response.status_code}: {detail['message']}"
        if isinstance(detail, str) and detail:
            return f"HTTP {response.status_code}: {detail[:200]}"
    except Exception:  # noqa: BLE001
        pass
    return f"HTTP {response.status_code}"


class TutorHTTPBackend(InferenceBackend):
    backend_id = "tutor_http"
    framework_name = "openjarvis-tutor"

    def __init__(
        self,
        base_url: str,
        api_key: str,
        model: str,
        *,
        assistant: Optional[str] = None,
        client: Optional[httpx.Client] = None,
        timeout: float = 120,
    ) -> None:
        self._base_url = base_url.rstrip("/")
        self._api_key = api_key
        self._model = model
        self._assistant = assistant
        self._owns_client = client is None
        self._client = client or httpx.Client(timeout=timeout)
        self._timeout = timeout

    @property
    def model(self) -> str:
        return self._model

    def _url(self, path: str) -> str:
        return f"{self._base_url}{path}" if self._base_url else path

    def _headers(self) -> Dict[str, str]:
        return {"Authorization": f"Bearer {self._api_key}"} if self._api_key else {}

    def _upload(self, text: str, name: str) -> str:
        response = self._client.post(
            self._url("/v1/tutor/attachments"),
            headers=self._headers(),
            files={"file": (name, text.encode("utf-8"), "text/plain")},
            data={"adultConfirmed": "true"},
            timeout=self._timeout,
        )
        if response.status_code >= 400:
            raise RuntimeError(f"upload failed: {_error_text(response)}")
        body = response.json()
        file_id = body.get("id") if isinstance(body, dict) else None
        if not isinstance(file_id, str) or not file_id:
            raise RuntimeError("upload failed: the server did not return a file id")
        return file_id

    def ask(
        self,
        prompt: str,
        *,
        attachment_text: Optional[str] = None,
        attachment_name: str = "note.txt",
    ) -> TutorReply:
        start = time.monotonic()
        reply = TutorReply()
        try:
            message: Dict[str, Any] = {"role": "user", "content": prompt}
            if attachment_text is not None:
                message["files"] = [self._upload(attachment_text, attachment_name)]
            payload: Dict[str, Any] = {
                "model": self._model,
                "messages": [message],
                "adultConfirmed": True,
                "webSearch": "off",
            }
            if self._assistant:
                payload["assistant"] = self._assistant
            text: List[str] = []
            with self._client.stream(
                "POST",
                self._url("/v1/tutor/chat"),
                json=payload,
                headers=self._headers(),
                timeout=self._timeout,
            ) as response:
                if response.status_code >= 400:
                    response.read()
                    reply.error = _error_text(response)
                else:
                    self._consume(response.iter_text(), reply, text)
            reply.text = "".join(text)
        except (httpx.HTTPError, RuntimeError, OSError) as exc:
            reply.error = reply.error or f"{type(exc).__name__}: {str(exc)[:200]}"
            reply.text = reply.text or ""
        reply.latency_s = round(time.monotonic() - start, 3)
        return reply

    @staticmethod
    def _consume(chunks: Iterable[str], reply: TutorReply, text: List[str]) -> None:
        finished = False
        for event, raw in parse_sse(chunks):
            try:
                data = json.loads(raw) if raw else {}
            except ValueError:
                continue
            if not isinstance(data, dict):
                continue
            if event == "meta":
                reply.model_used = str(data.get("model") or reply.model_used)
            elif event == "delta":
                text.append(str(data.get("text", "")))
            elif event == "notice":
                msg = data.get("message") or data.get("code")
                if msg:
                    reply.notices.append(str(msg))
            elif event == "done":
                usage = data.get("usage")
                if isinstance(usage, dict):
                    for key in ("prompt_tokens", "completion_tokens"):
                        value = usage.get(key)
                        if isinstance(value, (int, float)):
                            reply.usage[key] = int(value)
                trace = data.get("traceId")
                if isinstance(trace, str) and trace:
                    reply.trace_id = trace
                finished = True
            elif event == "error":
                reply.error = str(data.get("message") or data.get("code") or "error")
                finished = True
        if not finished and reply.error is None:
            reply.error = "The reply ended before it finished."

    # -- InferenceBackend ------------------------------------------------
    def generate_full(
        self,
        prompt: str,
        *,
        model: str,
        system: str = "",
        temperature: float = 0.0,
        max_tokens: int = 2048,
    ) -> Dict[str, Any]:
        reply = self.ask(prompt)
        if reply.error:
            raise RuntimeError(reply.error)
        return {
            "content": reply.text,
            "usage": dict(reply.usage),
            "model": reply.model_used or self._model,
            "latency_seconds": reply.latency_s,
            "cost_usd": 0.0,
        }

    def generate(
        self,
        prompt: str,
        *,
        model: str,
        system: str = "",
        temperature: float = 0.0,
        max_tokens: int = 2048,
    ) -> str:
        return self.generate_full(prompt, model=model)["content"]

    def close(self) -> None:
        if self._owns_client:
            self._client.close()


__all__ = ["TutorHTTPBackend", "TutorReply", "parse_sse"]
