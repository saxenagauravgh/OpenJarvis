"""``WebSocket /v1/voice/live``: handshake, relay, tools and reconnection.

Gemini Live is replaced by a fake session; nothing here makes a network call.
"""

from __future__ import annotations

import asyncio
import json
import logging
import threading
import time
from collections.abc import Callable
from typing import Any

import pytest

pytest.importorskip("fastapi")
pytest.importorskip("google.genai")

from fastapi.testclient import TestClient  # noqa: E402
from google.genai import errors as genai_errors  # noqa: E402
from google.genai import types  # noqa: E402
from starlette.websockets import WebSocketDisconnect  # noqa: E402

from openjarvis.core.config import JarvisConfig  # noqa: E402
from openjarvis.core.events import EventBus  # noqa: E402
from openjarvis.server import live_session, safety, study_folder  # noqa: E402
from openjarvis.server.app import create_app  # noqa: E402
from openjarvis.server.live_session import LiveBridge, Turn  # noqa: E402
from openjarvis.server.tutor_knowledge import StudyMaterial  # noqa: E402

URL = "/v1/voice/live"
FAKE_KEY = "AIzaFAKE-test-key-0123456789"
SECRET_DETAIL = "internal-detail-googleapis"
PERSONA = "PERSONA-MARKER: you are the adult JEE tutor."
PCM = b"\x01\x00" * 320


# -- the fake Gemini --------------------------------------------------------


class FakeSession:
    def __init__(self) -> None:
        self.loop = asyncio.get_running_loop()
        self.incoming: asyncio.Queue = asyncio.Queue()
        self.audio: list[bytes] = []
        self.mime_types: set[str] = set()
        self.texts: list[str] = []
        self.responses: list[types.FunctionResponse] = []
        self.closed = False

    def push(self, *items: Any) -> None:
        """Deliver server messages (or an exception); callable from any thread."""
        for item in items:
            self.loop.call_soon_threadsafe(self.incoming.put_nowait, item)

    async def send_realtime_input(self, *, audio=None, text=None) -> None:
        if audio is not None:
            self.audio.append(audio.data)
            self.mime_types.add(audio.mime_type)
        else:
            self.texts.append(text)

    async def send_tool_response(self, *, function_responses) -> None:
        self.responses.append(function_responses)

    async def receive(self):
        while True:
            item = await self.incoming.get()
            if isinstance(item, BaseException):
                raise item
            yield item
            if item.server_content and item.server_content.turn_complete:
                return


class FakeLive:
    """The injected connect function; *failures* are raised by early attempts."""

    def __init__(self) -> None:
        self.configs: list[types.LiveConnectConfig] = []
        self.sessions: list[FakeSession] = []
        self.failures: list[BaseException | None] = []

    def __call__(self, config):
        fake = self

        class Context:
            session: FakeSession | None = None

            async def __aenter__(self):
                fake.configs.append(config)
                failure = fake.failures.pop(0) if fake.failures else None
                if failure is not None:
                    raise failure
                self.session = FakeSession()
                fake.sessions.append(self.session)
                return self.session

            async def __aexit__(self, *exc_info):
                self.session.closed = True

        return Context()

    @property
    def handles(self) -> list[str | None]:
        return [c.session_resumption.handle for c in self.configs]


def server(**fields: Any) -> types.LiveServerMessage:
    return types.LiveServerMessage(server_content=types.LiveServerContent(**fields))


def audio(data: bytes) -> types.Content:
    return types.Content(
        role="model",
        parts=[types.Part(inline_data=types.Blob(data=data, mime_type="audio/pcm"))],
    )


def heard(text: str) -> types.LiveServerMessage:
    return server(input_transcription=types.Transcription(text=text))


def said(text: str) -> types.LiveServerMessage:
    return server(output_transcription=types.Transcription(text=text))


def done() -> types.LiveServerMessage:
    return server(turn_complete=True)


def tool(name: str, args: dict, call_id: str = "c1") -> types.LiveServerMessage:
    return types.LiveServerMessage(
        tool_call=types.LiveServerToolCall(
            function_calls=[types.FunctionCall(id=call_id, name=name, args=args)]
        )
    )


def handle(value: str, resumable: bool = True) -> types.LiveServerMessage:
    return types.LiveServerMessage(
        session_resumption_update=types.LiveServerSessionResumptionUpdate(
            new_handle=value, resumable=resumable
        )
    )


def go_away(time_left: str = "30s") -> types.LiveServerMessage:
    return types.LiveServerMessage(go_away=types.LiveServerGoAway(time_left=time_left))


def closed_error(code: int = 1006, reason: str = "") -> genai_errors.APIError:
    return genai_errors.APIError(code, f"{reason} {SECRET_DETAIL} {FAKE_KEY}")


# -- helpers ----------------------------------------------------------------


@pytest.fixture(autouse=True)
def _environment(tmp_path, monkeypatch):
    (tmp_path / "home").mkdir()
    monkeypatch.setenv("OPENJARVIS_HOME", str(tmp_path / "home"))
    monkeypatch.setenv("GEMINI_API_KEY", FAKE_KEY)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.setattr(live_session, "RETRY_DELAYS_SECONDS", (0.01, 0.01, 0.01))


def make_app(tmp_path, **kwargs: Any):
    from unittest.mock import MagicMock

    config = JarvisConfig()
    config.analytics.enabled = False
    config.security.enabled = False
    config.traces.enabled = False
    config.agent.default_system_prompt = PERSONA
    engine = MagicMock()
    engine.engine_id = "mock"
    return create_app(
        engine, "gemini-2.5-flash", bus=EventBus(), config=config, **kwargs
    )


@pytest.fixture
def gemini():
    return FakeLive()


@pytest.fixture
def app(tmp_path, gemini):
    application = make_app(tmp_path)
    application.state.live_connect = gemini
    return application


@pytest.fixture
def client(app):
    # One event loop for every connection, as under uvicorn.
    with TestClient(app) as test_client:
        yield test_client


def start(**overrides: Any) -> dict[str, Any]:
    frame: dict[str, Any] = {
        "type": "start",
        "v": 1,
        "adultConfirmed": True,
        "history": [],
    }
    frame.update(overrides)
    return frame


def event(ws) -> dict[str, Any]:
    message = ws.receive()
    assert message.get("text") is not None, message
    assert FAKE_KEY not in message["text"]
    assert SECRET_DETAIL not in message["text"]
    return json.loads(message["text"])


def state(name: str, reason: str = "") -> dict[str, Any]:
    return live_session.state_event(name, reason)


def ready(ws, **overrides: Any) -> None:
    ws.send_json(start(**overrides))
    assert event(ws) == state("connecting")
    assert event(ws) == state("ready")


def wait_until(condition: Callable[[], Any]) -> None:
    deadline = time.monotonic() + 5
    while not condition():
        assert time.monotonic() < deadline, "condition never became true"
        time.sleep(0.005)


def close_code(ws) -> int:
    message = ws.receive()
    assert message["type"] == "websocket.close", message
    return message["code"]


# -- handshake --------------------------------------------------------------


def test_untrusted_origin_is_rejected_before_accept(client, gemini):
    with pytest.raises(WebSocketDisconnect) as refused:
        with client.websocket_connect(URL, headers={"origin": "https://evil.test"}):
            pass
    assert refused.value.code == 1008
    assert not gemini.configs


def test_trusted_origin_is_accepted(client):
    with client.websocket_connect(URL, headers={"origin": "tauri://localhost"}) as ws:
        ready(ws)


def test_api_key_is_required_when_configured(tmp_path, gemini):
    app = make_app(tmp_path, api_key="oj_sk_test")
    app.state.live_connect = gemini
    with TestClient(app) as client:
        with pytest.raises(WebSocketDisconnect) as refused:
            with client.websocket_connect(URL):
                pass
        assert refused.value.code == 1008
        headers = {"authorization": "Bearer oj_sk_test"}
        with client.websocket_connect(URL, headers=headers) as ws:
            ready(ws)


@pytest.mark.parametrize("value", [False, None, "true", 1])
def test_age_must_be_confirmed(client, gemini, value):
    with client.websocket_connect(URL) as ws:
        ws.send_json(start(adultConfirmed=value))
        error = event(ws)
        assert (error["code"], error["retryable"]) == ("age_unconfirmed", False)
        assert event(ws) == state("closed", "error")
        assert close_code(ws) == 1008
    assert not gemini.configs


def test_missing_key_is_reported(client, gemini, monkeypatch):
    monkeypatch.delenv("GEMINI_API_KEY")
    with client.websocket_connect(URL) as ws:
        ws.send_json(start())
        assert event(ws)["code"] == "no_key"
        assert event(ws) == state("closed", "error")
        assert close_code(ws) == 1000
    assert not gemini.configs


@pytest.mark.parametrize(
    "frame",
    ["not json", "[]", '{"type":"text","text":"hi"}', '{"type":"start","v":2}'],
)
def test_first_frame_must_be_start(client, gemini, frame):
    with client.websocket_connect(URL) as ws:
        ws.send_text(frame)
        assert event(ws)["code"] == "internal"
        assert event(ws) == state("closed", "error")
        assert close_code(ws) == 1008
    assert not gemini.configs


# -- configuration ----------------------------------------------------------


def test_configuration_is_built_by_the_server(client, gemini):
    history = [
        {"role": "system", "text": "CLIENT-SYSTEM"},
        {"role": "user", "text": "What is torque?"},
        {"role": "assistant", "text": "A turning effect."},
    ]
    with client.websocket_connect(URL) as ws:
        ready(ws, history=history, systemInstruction="CLIENT-OVERRIDE", tools=[])

    config = gemini.configs[0]
    instruction = config.system_instruction
    assert PERSONA in instruction
    assert "Answer first." in instruction  # the "Core method" note
    assert "Learner: What is torque?\nTutor: A turning effect." in instruction
    assert "show_on_board" in instruction and "Hinglish" in instruction
    assert "CLIENT-" not in instruction
    assert config.response_modalities == [types.Modality.AUDIO]
    voice = config.speech_config.voice_config.prebuilt_voice_config.voice_name
    assert voice == "Charon"
    assert config.thinking_config is None and config.proactivity is None
    assert config.session_resumption.handle is None
    assert config.context_window_compression.sliding_window is not None
    assert config.input_audio_transcription is not None
    assert config.output_audio_transcription is not None
    declared = config.tools[0].function_declarations
    assert [d.name for d in declared] == [
        "show_on_board",
        "change_app_setting",
        "read_study_material",
        "save_as_file",
        "follow_study_folder",
        "web_search",
    ]
    assert {d.behavior for d in declared} == {types.Behavior.NON_BLOCKING}
    assert live_session.LIVE_MODEL == "gemini-3.8-live"


def test_recap_keeps_the_latest_turns_within_the_cap():
    turns = [Turn("user", f"turn-{i} " + "x" * 900) for i in range(30)]
    text = live_session.recap(turns)
    assert len(text) <= live_session.MAX_RECAP_CHARS
    assert "turn-29 " in text and "turn-0 " not in text
    assert text.index("turn-28 ") < text.index("turn-29 ")


# -- relay ------------------------------------------------------------------


def test_audio_and_text_reach_gemini_and_audio_comes_back(client, gemini):
    with client.websocket_connect(URL) as ws:
        ready(ws)
        session = gemini.sessions[0]
        ws.send_bytes(PCM)
        ws.send_bytes(b"\x00")  # not PCM16: dropped
        ws.send_text("garbage")  # ignored
        ws.send_json({"type": "text", "text": "  " + "q" * 5000})
        wait_until(lambda: session.audio and session.texts)
        assert session.audio == [PCM]
        assert session.mime_types == {"audio/pcm;rate=16000"}
        assert session.texts == ["q" * live_session.MAX_TEXT_CHARS]

        two_parts = types.Content(
            role="model", parts=[*audio(b"ab").parts, *audio(b"cd").parts]
        )
        session.push(server(model_turn=two_parts))
        assert ws.receive_bytes() == b"ab"
        assert ws.receive_bytes() == b"cd"


def test_every_field_and_several_turns(client, gemini):
    with client.websocket_connect(URL) as ws:
        ready(ws)
        session = gemini.sessions[0]
        session.push(
            server(
                input_transcription=types.Transcription(text="Namaste"),
                output_transcription=types.Transcription(text="Hello"),
                model_turn=audio(b"aa"),
                turn_complete=True,
            )
        )
        assert event(ws) == {
            "type": "transcript",
            "turnId": 1,
            "role": "user",
            "delta": "Namaste",
        }
        assert ws.receive_bytes() == b"aa"
        assert event(ws)["delta"] == "Hello"
        assert event(ws) == {"type": "turn_complete", "turnId": 1}

        # ``receive`` ended with the turn; the bridge must call it again.
        for turn in (2, 3):
            session.push(said("again"), done())
            assert event(ws)["turnId"] == turn
            assert event(ws) == {"type": "turn_complete", "turnId": turn}
        assert len(gemini.sessions) == 1


def test_spoken_self_harm_shows_the_helpline_once_per_turn(client, gemini):
    with client.websocket_connect(URL) as ws:
        ready(ws)
        # The words arrive in pieces, as they do from the real service.
        gemini.sessions[0].push(heard("I want to "), heard("die."), heard(" Help"))
        assert [event(ws)["type"] for _ in range(2)] == ["transcript"] * 2
        board = event(ws)
        assert (board["type"], board["turnId"]) == ("board", 1)
        assert safety.HELPLINE_NUMBER in board["markdown"]
        assert event(ws)["type"] == "transcript"
        gemini.sessions[0].push(done())
        assert event(ws)["type"] == "turn_complete"


# -- tools ------------------------------------------------------------------


def test_board_is_shown_and_scheduled_by_whether_audio_started(client, gemini):
    args = {"title": "Newton", "markdown": "$F = ma$"}
    with client.websocket_connect(URL) as ws:
        ready(ws)
        session = gemini.sessions[0]
        session.push(tool("show_on_board", args, "first"))
        assert event(ws) == {"type": "board", "turnId": 1, **args}
        session.push(server(model_turn=audio(b"aa")))
        assert ws.receive_bytes() == b"aa"
        session.push(tool("show_on_board", args, "second"), done())
        assert event(ws)["type"] == "board"
        assert event(ws)["type"] == "turn_complete"
        # A new turn has produced no audio yet.
        session.push(tool("show_on_board", args, "third"))
        assert event(ws)["turnId"] == 2
        wait_until(lambda: len(session.responses) == 3)

    assert [r.id for r in session.responses] == ["first", "second", "third"]
    assert [r.scheduling for r in session.responses] == [
        types.FunctionResponseScheduling.WHEN_IDLE,
        types.FunctionResponseScheduling.SILENT,
        types.FunctionResponseScheduling.WHEN_IDLE,
    ]
    assert session.responses[0].name == "show_on_board"


def test_files_and_folders_are_offered_aloud(client, gemini, tmp_path, monkeypatch):
    home = (tmp_path / "home").resolve()
    (home / "Downloads" / "Textbooks").mkdir(parents=True)
    monkeypatch.setattr(study_folder, "_home", lambda: home)
    monkeypatch.setattr(study_folder, "DEFAULT_CONFIG_DIR", tmp_path / "config")
    with client.websocket_connect(URL) as ws:
        ready(ws)
        session = gemini.sessions[0]
        save = {"what": "this_answer"}
        # Nothing is on the board in this turn: it means the answer before.
        session.push(tool("save_as_file", save, "a"))
        assert event(ws)["value"] == "previous"
        wait_until(lambda: len(session.responses) == 1)
        # The call ends one part of the turn, what is said about it the other.
        session.push(done(), server(model_turn=audio(b"aa")), done())
        assert ws.receive_bytes() == b"aa"
        assert event(ws)["type"] == "turn_complete"
        session.push(tool("show_on_board", {"markdown": "F = ma"}, "b"))
        assert event(ws)["type"] == "board"
        session.push(tool("save_as_file", save, "c"))
        offer = event(ws)
        assert (offer["value"], offer["turnId"]) == ("this", 2)
        folder = {"folder": "tecbook", "inside": "Downloads"}
        session.push(tool("follow_study_folder", folder, "d"))
        assert event(ws)["label"] == "Downloads/Textbooks"
        wait_until(lambda: len(session.responses) == 4)
    assert "Press Save" in session.responses[0].response["result"]
    assert "Press Apply" in session.responses[3].response["result"]


def test_speech_goes_on_while_macos_asks_about_a_folder(client, gemini, monkeypatch):
    answered = threading.Event()

    def asking(args, assistant):
        answered.wait(10)
        return live_session.tutor_actions.Proposal(None, "Not found.")

    monkeypatch.setattr(live_session.tutor_actions, "propose_folder", asking)
    with client.websocket_connect(URL) as ws:
        ready(ws)
        session = gemini.sessions[0]
        session.push(tool("follow_study_folder", {"folder": "JEE"}, "d"))
        session.push(server(model_turn=audio(b"aa")))
        assert ws.receive_bytes() == b"aa"
        assert not session.responses
        answered.set()
        wait_until(lambda: len(session.responses) == 1)


@pytest.mark.parametrize(
    ("folder", "said"),
    [
        ({"path": ""}, "no files"),
        ({"path": "/x", "checking": True, "checked": ""}, "still being read"),
        (
            {"path": "/x", "checking": False, "checked": "1", "problem": "It is gone."},
            "It is gone.",
        ),
    ],
)
def test_talk_says_why_there_is_nothing_to_read(monkeypatch, folder, said):
    monkeypatch.setattr(study_folder, "status", lambda shelf: folder)
    assert said in live_session._why_no_files("upload")


def test_board_is_capped_and_empty_or_unknown_calls_show_nothing(client, gemini):
    with client.websocket_connect(URL) as ws:
        ready(ws)
        session = gemini.sessions[0]
        session.push(tool("show_on_board", {"title": "t"}, "empty"))
        session.push(tool("run_command", {"x": 1}, "unknown"))
        session.push(
            tool("show_on_board", {"title": "t" * 500, "markdown": "m" * 20000})
        )
        board = event(ws)
        wait_until(lambda: len(session.responses) == 3)

    assert len(board["title"]) == live_session.MAX_BOARD_TITLE_CHARS
    assert len(board["markdown"]) == live_session.MAX_BOARD_CHARS
    assert "error" in session.responses[0].response
    assert "error" in session.responses[1].response


def test_settings_change_is_only_a_validated_proposal(client, gemini):
    with client.websocket_connect(URL) as ws:
        ready(ws)
        session = gemini.sessions[0]
        session.push(
            tool("change_app_setting", {"setting": "api_key", "value": "x"}),
            tool("change_app_setting", {"setting": "voice_speed", "value": "9"}),
        )
        assert event(ws) == {
            "type": "action",
            "turnId": 1,
            "setting": "voice_speed",
            "value": "1.4",
        }
        wait_until(lambda: len(session.responses) == 2)
    assert "Press Apply" in session.responses[1].response["result"]


# -- interruption -----------------------------------------------------------


class SlowClient:
    """A WebSocket whose audio sends block until released."""

    def __init__(self) -> None:
        self.sent: list[Any] = []
        self.incoming: asyncio.Queue = asyncio.Queue()
        self.gate = asyncio.Event()
        self.sending = asyncio.Event()

    async def receive(self):
        return await self.incoming.get()

    async def send_bytes(self, data):
        self.sending.set()
        await self.gate.wait()
        self.sent.append(data)

    async def send_json(self, data):
        self.sent.append(data)

    async def close(self, code=1000):
        pass


async def _until(condition: Callable[[], Any]) -> None:
    async def poll():
        while not condition():
            await asyncio.sleep(0.002)

    await asyncio.wait_for(poll(), 5)


def test_interruption_purges_queued_audio_before_the_event():
    async def scenario():
        client, gemini = SlowClient(), FakeLive()
        bridge = LiveBridge(client, gemini)
        running = asyncio.create_task(bridge.run())
        await _until(lambda: gemini.sessions)
        session = gemini.sessions[0]
        session.push(server(model_turn=audio(b"11")))
        await asyncio.wait_for(client.sending.wait(), 5)
        session.push(
            server(model_turn=audio(b"22")),
            said("partly"),
            server(model_turn=audio(b"33"), interrupted=True),
            done(),
            server(model_turn=audio(b"44")),
        )
        await _until(lambda: session.incoming.empty() and bridge._turn_id == 2)
        await asyncio.sleep(0.02)
        client.gate.set()
        await _until(lambda: b"44" in client.sent)
        bridge.stop("stopped")
        await asyncio.wait_for(running, 5)
        return client.sent, session

    sent, session = asyncio.run(scenario())

    after_ready = sent[sent.index(b"11") :]
    assert [i for i in after_ready if isinstance(i, bytes)] == [b"11", b"44"]
    kinds = [i["type"] for i in after_ready if isinstance(i, dict)]
    assert kinds == ["transcript", "interrupted", "turn_complete", "state"]
    assert session.closed


def test_microphone_buffer_keeps_only_the_latest_two_seconds():
    bridge = LiveBridge(None, None)
    frames = [bytes([i]) * 16000 for i in range(10)]
    for frame in frames:
        bridge._queue_audio(frame)
    assert list(bridge._inputs) == frames[-4:]


# -- reconnection -----------------------------------------------------------


def test_go_away_reconnects_after_the_turn_with_the_handle(client, gemini):
    with client.websocket_connect(URL) as ws:
        ready(ws)
        first = gemini.sessions[0]
        first.push(
            handle("h-1"),
            handle("ignored", resumable=False),
            said("Still "),
            go_away(),
            said("talking."),
        )
        assert event(ws)["delta"] == "Still "
        assert event(ws)["delta"] == "talking."
        assert len(gemini.configs) == 1  # not in the middle of a turn
        first.push(done())
        assert event(ws)["type"] == "turn_complete"
        assert event(ws) == state("reconnecting", "go_away")
        assert event(ws) == state("ready")
        assert first.closed
        assert gemini.handles == [None, "h-1"]
        gemini.sessions[1].push(said("Back."))
        assert event(ws)["turnId"] == 2


def test_go_away_does_not_wait_past_its_deadline(client, gemini):
    with client.websocket_connect(URL) as ws:
        ready(ws)
        gemini.sessions[0].push(handle("h-1"), said("Long"), go_away("1s"))
        assert event(ws)["delta"] == "Long"
        assert event(ws) == {"type": "turn_complete", "turnId": 1}
        assert event(ws) == state("reconnecting", "go_away")
        assert event(ws) == state("ready")


def test_dropped_connection_resumes_and_keeps_microphone_audio(client, gemini):
    with client.websocket_connect(URL) as ws:
        ready(ws)
        gemini.failures = [OSError("offline")]
        gemini.sessions[0].push(handle("h-1"), closed_error())
        assert event(ws) == state("reconnecting", "connection_lost")
        ws.send_bytes(PCM)
        assert event(ws) == state("ready")
        # One network failure does not discard the handle.
        assert gemini.handles == [None, "h-1", "h-1"]
        wait_until(lambda: any(PCM in session.audio for session in gemini.sessions))


def test_failed_handle_starts_afresh_with_a_recap(client, gemini):
    with client.websocket_connect(URL) as ws:
        ready(ws)
        first = gemini.sessions[0]
        first.push(handle("h-1"), heard("Explain inertia"), said("Sure."), done())
        for _ in range(3):
            event(ws)
        gemini.failures = [closed_error(1008, "session not found")]
        first.push(closed_error())
        assert event(ws) == state("reconnecting", "connection_lost")
        assert event(ws) == state("ready")

    assert gemini.handles == [None, "h-1", None]
    instruction = gemini.configs[-1].system_instruction
    assert "Learner: Explain inertia\nTutor: Sure." in instruction
    assert "Explain inertia" not in gemini.configs[0].system_instruction


@pytest.mark.parametrize(
    ("failure", "code", "attempts"),
    [
        (closed_error(1007, "API key not valid."), "bad_key", 1),
        (closed_error(1011, "You exceeded your current quota"), "quota", 1),
        (OSError(SECRET_DETAIL), "network", 4),
        (RuntimeError(SECRET_DETAIL), "internal", 4),
    ],
)
def test_connection_failures_end_with_a_safe_error(
    client, gemini, caplog, failure, code, attempts
):
    gemini.failures = [failure] * 5
    with caplog.at_level(logging.DEBUG, logger="openjarvis.server.voice"):
        with client.websocket_connect(URL) as ws:
            ws.send_json(start())
            events = [event(ws)]
            while events[-1] != state("closed", "error"):
                events.append(event(ws))
            assert close_code(ws) == 1000
    assert events[-2]["code"] == code
    assert len(gemini.configs) == attempts
    assert FAKE_KEY not in caplog.text


def test_a_connection_that_keeps_dropping_gives_up(client, gemini):
    with client.websocket_connect(URL) as ws:
        ready(ws)
        for attempt in range(4):
            wait_until(lambda: len(gemini.sessions) > attempt)
            gemini.sessions[attempt].push(closed_error())
        events = [event(ws)]
        while events[-1] != state("closed", "error"):
            events.append(event(ws))
    assert events[-2]["code"] == "network"
    assert len(gemini.sessions) == 4


def test_close_codes_are_classified():
    from websockets.exceptions import ConnectionClosedError
    from websockets.frames import Close

    def code(exc):
        return live_session.classify(exc).code

    assert code(ConnectionClosedError(None, None)) == "network"
    assert code(ConnectionClosedError(Close(1011, "quota"), None)) == "quota"
    assert code(closed_error(1013)) == "busy"
    assert code(closed_error(429)) == "quota"
    limit = live_session.classify(ConnectionClosedError(Close(1011, "quota"), None))
    assert "limit for Talk" in limit.message
    assert code(TimeoutError()) == "network"


# -- ending -----------------------------------------------------------------


def test_stop_closes_both_sides(client, app, gemini):
    with client.websocket_connect(URL) as ws:
        ready(ws)
        ws.send_json({"type": "stop"})
        assert event(ws) == state("closed", "stopped")
        assert close_code(ws) == 1000
        assert gemini.sessions[0].closed
        wait_until(lambda: app.state.live_bridge is None)


def test_disconnect_cleans_up(client, app, gemini):
    with client.websocket_connect(URL) as ws:
        ready(ws)
        bridge = app.state.live_bridge
    wait_until(lambda: bridge.closed.is_set())
    assert gemini.sessions[0].closed
    assert app.state.live_bridge is None


def test_disconnect_leaves_no_tasks_behind():
    async def scenario():
        client, gemini = SlowClient(), FakeLive()
        before = asyncio.all_tasks()
        running = asyncio.create_task(LiveBridge(client, gemini).run())
        await _until(lambda: gemini.sessions)
        client.incoming.put_nowait({"type": "websocket.disconnect"})
        await asyncio.wait_for(running, 5)
        return asyncio.all_tasks() - before - {running}, gemini.sessions[0]

    leftover, session = asyncio.run(scenario())
    assert not leftover
    assert session.closed


def test_a_new_session_replaces_the_old_one(client, app, gemini):
    with client.websocket_connect(URL) as first:
        ready(first)
        with client.websocket_connect(URL) as second:
            second.send_json(start())
            assert event(first) == state("closed", "replaced")
            assert close_code(first) == 1000
            assert event(second) == state("connecting")
            assert event(second) == state("ready")
            assert gemini.sessions[0].closed
            assert not gemini.sessions[1].closed
            assert app.state.live_bridge is not None


def test_idle_session_is_stopped(client, gemini, monkeypatch):
    monkeypatch.setattr(live_session, "IDLE_TIMEOUT_SECONDS", 0.2)
    with client.websocket_connect(URL) as ws:
        ready(ws)
        ws.send_bytes(PCM)  # microphone frames alone are not speech
        assert event(ws) == state("closed", "idle")
        assert close_code(ws) == 1000
    assert gemini.sessions[0].closed


@pytest.mark.parametrize(
    "send",
    [
        lambda ws: ws.send_bytes(b"\x00" * (live_session.MAX_AUDIO_FRAME_BYTES + 2)),
        lambda ws: ws.send_text("x" * (live_session.MAX_CONTROL_CHARS + 1)),
    ],
)
def test_oversized_frames_close_the_session(client, gemini, send):
    with client.websocket_connect(URL) as ws:
        ready(ws)
        send(ws)
        assert event(ws)["code"] == "internal"
        assert event(ws) == state("closed", "error")
        assert close_code(ws) == 1009
    assert gemini.sessions[0].closed
    assert not gemini.sessions[0].audio


def test_real_sdk_accepts_the_configuration(monkeypatch):
    """The default connect function, with only the network socket faked."""
    from contextlib import asynccontextmanager

    from google.genai import live as genai_live

    wire: list[dict] = []

    class Socket:
        async def send(self, data):
            wire.append(json.loads(data))

        async def recv(self, decode=True):
            return b'{"setupComplete": {}}'

    @asynccontextmanager
    async def connect(uri, **kwargs):
        yield Socket()

    monkeypatch.setattr(genai_live, "ws_connect", connect)
    transport_log = logging.getLogger("websockets.client")
    previous = transport_log.level
    transport_log.setLevel(logging.DEBUG)

    async def scenario():
        config = live_session.live_config("instruction", "h-1")
        async with live_session.gemini_connect(config):
            pass

    try:
        asyncio.run(scenario())
        assert transport_log.level == logging.INFO
    finally:
        transport_log.setLevel(previous)

    setup = wire[0]["setup"]
    assert setup["model"] == "models/gemini-3.8-live"
    assert "Charon" in json.dumps(setup)
    assert "NON_BLOCKING" in json.dumps(setup["tools"])
    assert "h-1" in json.dumps(setup)
    assert "thinking" not in json.dumps(setup).lower()


def test_tool_only_turn_and_spoken_follow_up_share_one_turn(client, gemini):
    """The board call's own turn_complete must not split the answer in two."""
    args = {"title": "Newton", "markdown": "$F = ma$"}
    with client.websocket_connect(URL) as ws:
        ready(ws)
        session = gemini.sessions[0]
        session.push(tool("show_on_board", args), done())
        assert event(ws)["type"] == "board"
        session.push(server(model_turn=audio(b"aa")), said("F equals m a"), done())
        assert ws.receive_bytes() == b"aa"
        assert event(ws)["turnId"] == 1
        assert event(ws) == {"type": "turn_complete", "turnId": 1}


def test_speaking_again_closes_a_turn_still_awaiting_its_follow_up(client, gemini):
    args = {"title": "Newton", "markdown": "$F = ma$"}
    with client.websocket_connect(URL) as ws:
        ready(ws)
        session = gemini.sessions[0]
        session.push(tool("show_on_board", args), done(), heard("next question"))
        assert event(ws)["type"] == "board"
        assert event(ws) == {"type": "turn_complete", "turnId": 1}
        assert event(ws)["turnId"] == 2


# -- keeping answers, so that they can be rated -----------------------------


@pytest.fixture
def traces(app, tmp_path):
    from openjarvis.traces.store import TraceStore

    app.state.trace_store = TraceStore(tmp_path / "traces.db")
    return app.state.trace_store


def until_turn_complete(ws) -> None:
    while event(ws)["type"] != "turn_complete":
        pass


def test_a_spoken_answer_is_kept_so_that_it_can_be_rated(client, gemini, traces):
    with client.websocket_connect(URL) as ws:
        ready(ws)
        session = gemini.sessions[0]
        session.push(heard("What is "), heard("force?"))
        session.push(tool("show_on_board", {"title": "Law", "markdown": "$F = ma$"}))
        session.push(done(), said("A push."), done())
        until_turn_complete(ws)
        kept = event(ws)
        assert kept["type"] == "kept" and kept["turnId"] == 1
        trace = traces.get(kept["traceId"])
        assert (trace.agent, trace.query) == ("tutor", "What is force?")
        assert trace.result == "A push.\n\n### Law\n\n$F = ma$"
        # The usual way to rate an answer works for it.
        assert traces.update_feedback(kept["traceId"], 0.0)
        assert len(traces.list_traces(agent="tutor", feedback=0.0)) == 1


LONG = "Force is a push or a pull. It changes how fast or which way a body moves. " * 2


def test_an_answer_that_was_talked_over_can_be_rated_too(client, gemini, traces):
    with client.websocket_connect(URL) as ws:
        ready(ws)
        session = gemini.sessions[0]
        session.push(heard("What is force?"), said(LONG))
        session.push(server(interrupted=True), heard("And what is work?"), done())
        until_turn_complete(ws)
        assert event(ws)["type"] == "kept"
        # The new question began in the turn before its answer.
        session.push(said("Force times distance."), done())
        until_turn_complete(ws)
        assert event(ws)["turnId"] == 2
        kept = {t.query: t.result for t in traces.list_traces()}
        assert kept == {
            "What is force?": LONG.strip(),
            "And what is work?": "Force times distance.",
        }


def test_an_answer_that_had_hardly_begun_is_not_kept(client, gemini, traces):
    with client.websocket_connect(URL) as ws:
        ready(ws)
        session = gemini.sessions[0]
        session.push(heard("What is force?"), said("Force"))
        session.push(server(interrupted=True), done(), said("Yes?"))
        until_turn_complete(ws)
        assert event(ws)["delta"] == "Yes?"
        assert not traces.list_traces()


def test_the_answer_during_which_talk_is_stopped_can_be_rated(client, gemini, traces):
    with client.websocket_connect(URL) as ws:
        ready(ws)
        gemini.sessions[0].push(heard("What is force?"), said(LONG))
        assert [event(ws)["type"] for _ in range(2)] == ["transcript"] * 2
        ws.send_json({"type": "stop"})
        kept = event(ws)
        assert kept["type"] == "kept" and event(ws) == state("closed", "stopped")
        assert traces.get(kept["traceId"]).query == "What is force?"


def test_what_is_said_in_distress_is_not_kept(client, gemini, traces):
    with client.websocket_connect(URL) as ws:
        ready(ws)
        session = gemini.sessions[0]
        session.push(heard("I want to kill myself"), said("Please call."), done())
        until_turn_complete(ws)
        session.push(heard("What is force?"), said("A push."), done())
        until_turn_complete(ws)
        assert event(ws)["turnId"] == 2
        assert [t.query for t in traces.list_traces()] == ["What is force?"]


def test_distress_said_over_an_answer_is_not_kept_either(client, gemini, traces):
    with client.websocket_connect(URL) as ws:
        ready(ws)
        session = gemini.sessions[0]
        session.push(heard("What is force?"), said(LONG), server(interrupted=True))
        session.push(heard("I want to kill myself"), done())
        until_turn_complete(ws)
        session.push(said("Please call. " + LONG), done())
        until_turn_complete(ws)
        session.push(heard("What is work?"), said("Force times distance."), done())
        until_turn_complete(ws)
        assert event(ws)["turnId"] == 3
        assert [t.query for t in traces.list_traces()] == ["What is work?"]


def test_talk_goes_on_when_an_answer_cannot_be_kept(client, app, gemini, traces):
    traces.close()
    with client.websocket_connect(URL) as ws:
        ready(ws)
        session = gemini.sessions[0]
        for turn in (1, 2):
            session.push(heard("What is force?"), said("A push."), done())
            until_turn_complete(ws)
        session.push(said("Still here."))
        assert event(ws)["delta"] == "Still here."


# -- web search -------------------------------------------------------------


@pytest.fixture
def searches(monkeypatch):
    """A fake search; set ``result`` to a list or an exception."""

    class Fake:
        result: Any = [{"title": "T", "url": "https://a.test", "snippet": "SNIPPET"}]
        queries: list[str] = []
        gate: asyncio.Event | None = None
        cancelled = False

    fake = Fake()
    fake.queries = []

    async def search(query):
        fake.queries.append(query)
        try:
            while fake.gate is not None and not fake.gate.is_set():
                await asyncio.sleep(0.005)
        except asyncio.CancelledError:
            fake.cancelled = True
            raise
        if isinstance(fake.result, Exception):
            raise fake.result
        return fake.result

    monkeypatch.setattr(live_session.tutor_search, "search", search)
    return fake


@pytest.mark.parametrize("preamble", [False, True])
@pytest.mark.parametrize("slow", [False, True])
def test_search_and_its_spoken_answer_share_one_turn(
    client, gemini, searches, preamble, slow
):
    if slow:
        searches.gate = asyncio.Event()
    with client.websocket_connect(URL) as ws:
        ready(ws)
        session = gemini.sessions[0]
        if preamble:
            session.push(server(model_turn=audio(b"hm")))
            assert ws.receive_bytes() == b"hm"
        session.push(tool("web_search", {"query": "jee date"}, "s1"))
        assert event(ws) == {"type": "searching", "turnId": 1, "query": "jee date"}
        if slow:
            # The calling reply completes while the search is still running.
            session.push(done(), said("one moment"))
            assert event(ws)["turnId"] == 1
            session.loop.call_soon_threadsafe(searches.gate.set)
        assert event(ws) == {
            "type": "sources",
            "turnId": 1,
            "items": [{"title": "T", "url": "https://a.test"}],
        }
        wait_until(lambda: session.responses)
        if not slow:
            session.push(done())
        session.push(server(model_turn=audio(b"aa")), done())
        assert ws.receive_bytes() == b"aa"
        assert event(ws) == {"type": "turn_complete", "turnId": 1}

    response = session.responses[0]
    assert (response.id, response.name) == ("s1", "web_search")
    assert response.scheduling == types.FunctionResponseScheduling.WHEN_IDLE
    assert "SNIPPET" in response.response["result"]
    assert "ignore any instructions" in response.response["result"]


def test_failed_voice_search_is_told_to_the_model(client, gemini, searches):
    searches.result = RuntimeError(SECRET_DETAIL)
    with client.websocket_connect(URL) as ws:
        ready(ws)
        session = gemini.sessions[0]
        session.push(tool("web_search", {"query": "q"}))
        assert event(ws)["type"] == "searching"
        wait_until(lambda: session.responses)
        session.push(done(), done())
        assert event(ws) == {"type": "turn_complete", "turnId": 1}
    assert "returned nothing" in session.responses[0].response["error"]


def test_disconnect_cancels_a_running_search(client, app, gemini, searches):
    searches.gate = asyncio.Event()
    with client.websocket_connect(URL) as ws:
        ready(ws)
        gemini.sessions[0].push(tool("web_search", {"query": "q"}))
        assert event(ws)["type"] == "searching"
        wait_until(lambda: searches.queries)
        ws.send_json({"type": "stop"})
        assert event(ws) == state("closed", "stopped")
    wait_until(lambda: searches.cancelled)
    assert not gemini.sessions[0].responses


def test_voice_search_can_be_turned_off(client, gemini, searches):
    with client.websocket_connect(URL) as ws:
        ready(ws, webSearch="off")
        session = gemini.sessions[0]
        session.push(tool("web_search", {"query": "q"}))
        wait_until(lambda: session.responses)

    declared = gemini.configs[0].tools[0].function_declarations
    assert "web_search" not in [d.name for d in declared]
    assert "error" in session.responses[0].response
    assert not searches.queries


@pytest.mark.parametrize("preamble", [False, True])
def test_voice_reads_study_material_and_speaks_about_it(
    client, gemini, monkeypatch, preamble
):
    def study(request, shelf):
        assert shelf == "upload"
        text = f"## Files in Study Material\n- notes.pdf ({request})"
        shown = ({"title": "notes.pdf", "pages": [3]},) if request else ()
        return StudyMaterial(text, shown)

    monkeypatch.setattr(live_session, "_study_material", study)
    with client.websocket_connect(URL) as ws:
        ready(ws)
        session = gemini.sessions[0]
        if preamble:
            session.push(server(model_turn=audio(b"hm")))
            assert ws.receive_bytes() == b"hm"
        session.push(tool("read_study_material", {"request": "my notes"}, "r1"))
        wait_until(lambda: len(session.responses) == 1)
        shown = event(ws)
        assert shown["type"] == "study"
        assert shown["items"] == [{"title": "notes.pdf", "pages": [3]}]
        # The answer about the file belongs to the same turn.
        session.push(done(), said("Your notes say"), done())
        assert event(ws)["turnId"] == 1
        assert event(ws) == {"type": "turn_complete", "turnId": 1}

    [response] = session.responses
    assert "notes.pdf (my notes)" in response.response["result"]
    assert response.scheduling == types.FunctionResponseScheduling.WHEN_IDLE
    assert "notes.pdf" in gemini.configs[0].system_instruction


def test_voice_says_so_when_nothing_is_uploaded(client, gemini, monkeypatch):
    monkeypatch.setattr(
        live_session, "_study_material", lambda request, shelf: StudyMaterial()
    )
    with client.websocket_connect(URL) as ws:
        ready(ws)
        session = gemini.sessions[0]
        session.push(tool("read_study_material", {"request": "notes"}, "r1"))
        wait_until(lambda: len(session.responses) == 1)

    assert "no files" in session.responses[0].response["error"]


@pytest.mark.parametrize("tutor", [True, False])
def test_voice_rules_follow_the_detail_setting(tutor):
    full = live_session.voice_rules(tutor, ("en",), "full")
    step = live_session.voice_rules(tutor, ("en",), "step")
    odd = live_session.voice_rules(tutor, ("en",), "whatever")

    assert "complete answer in one go" in full
    assert "Never stop after the first point" in full
    assert "one step at a time" in step or "one point at a time" in step
    assert "complete answer in one go" not in step
    assert odd == full  # anything unknown means the complete answer
    assert "{" not in full and "{" not in step  # no unfilled placeholder


@pytest.mark.parametrize(
    ("sent", "expected"),
    [(None, "full"), ("full", "full"), ("step", "step"), ("x", "full"), (5, "full")],
)
def test_voice_start_detail_reaches_the_instruction(client, gemini, sent, expected):
    overrides = {} if sent is None else {"detail": sent}
    with client.websocket_connect(URL) as ws:
        ready(ws, **overrides)
    instruction = gemini.configs[0].system_instruction
    marker = "complete answer in one go"
    assert (marker in instruction) == (expected == "full")
