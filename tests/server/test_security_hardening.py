"""Security hardening: host allowlist, approvals, host agents, confirmations."""

from __future__ import annotations

import re
from pathlib import Path
from unittest.mock import MagicMock

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from openjarvis.agents._policy import host_agent_blocked  # noqa: E402
from openjarvis.server.app import create_app  # noqa: E402
from openjarvis.tools.approval_store import (  # noqa: E402
    STATUS_PENDING,
    TIER_LOW,
    ApprovalStore,
)


def _engine():
    engine = MagicMock()
    engine.engine_id = "mock"
    engine.health.return_value = True
    engine.list_models.return_value = ["test-model"]
    return engine


def _config():
    from openjarvis.core.config import JarvisConfig

    cfg = JarvisConfig()
    cfg.analytics.enabled = False
    cfg.traces.enabled = False
    return cfg


def _app(**kw):
    return create_app(_engine(), "test-model", config=_config(), **kw)


# --- Host allowlist ------------------------------------------------------


class TestHostAllowlist:
    @pytest.mark.parametrize("path", ["/health", "/v1/models"])
    def test_foreign_host_rejected(self, path):
        client = TestClient(_app())
        assert client.get(path, headers={"Host": "evil.example"}).status_code == 400
        assert (
            client.get(path, headers={"Host": "evil.example:8000"}).status_code == 400
        )

    @pytest.mark.parametrize(
        "host", ["127.0.0.1:8000", "localhost:8000", "127.0.0.1", "[::1]:8000"]
    )
    def test_loopback_host_accepted(self, host):
        client = TestClient(_app())
        assert client.get("/health", headers={"Host": host}).status_code == 200

    def test_env_extends_allowlist(self, monkeypatch):
        monkeypatch.setenv("OPENJARVIS_ALLOWED_HOSTS", "box.tailnet.example")
        client = TestClient(_app())
        r = client.get("/health", headers={"Host": "box.tailnet.example"})
        assert r.status_code == 200

    def test_websocket_handshake_host_checked(self):
        """A real ws route: foreign Host refused, good Host + key connects."""
        key = "oj_sk_ws_test"
        auth = {"Authorization": f"Bearer {key}"}
        client = TestClient(_app(api_key=key), base_url="http://127.0.0.1:8000")
        from starlette.testclient import WebSocketDenialResponse

        with pytest.raises(WebSocketDenialResponse) as refused:
            with client.websocket_connect(
                "/v1/chat/stream", headers={**auth, "Host": "evil.example"}
            ):
                pass
        # The Host check fails the upgrade itself (HTTP 400), before any
        # handler could accept or close with a policy code.
        assert refused.value.status_code == 400
        with client.websocket_connect("/v1/chat/stream", headers=auth) as ws:
            ws.send_text("not json")
            assert ws.receive_json()["type"] == "error"

    @pytest.mark.parametrize("host", ["[evil", "evil.com", "127.0.0.1.evil.com"])
    def test_bracket_special_case_does_not_open_other_hosts(self, host):
        client = TestClient(_app())
        assert client.get("/health", headers={"Host": host}).status_code == 400


# --- Approvals -----------------------------------------------------------


@pytest.fixture
def approvals(tmp_path):
    import openjarvis.server.approval_routes as ar

    store = ApprovalStore(db_path=str(tmp_path / "a.db"))
    original = ar._store
    ar._store = store
    yield store
    ar._store = original
    store.close()


def _propose(store, ttl_hours=1):
    return store.queue_action(
        action_type="t",
        description="d",
        payload={},
        permission_key="t:x",
        tier=TIER_LOW,
        ttl_hours=ttl_hours,
    )


class TestApprovals:
    def test_foreign_origin_forbidden(self, approvals):
        client = TestClient(_app())
        h = {"Origin": "https://evil.example"}
        assert client.get("/v1/approvals/pending", headers=h).status_code == 403
        assert client.post("/v1/approvals/x/approve", headers=h).status_code == 403
        assert client.post("/v1/approvals/x/deny", headers=h).status_code == 403

    def test_state_machine(self, approvals):
        client = TestClient(_app())
        a = _propose(approvals)
        aid = a.id if hasattr(a, "id") else a
        assert client.post(f"/v1/approvals/{aid}/approve").status_code == 200
        assert client.post(f"/v1/approvals/{aid}/deny").status_code == 409
        assert client.post("/v1/approvals/nope/approve").status_code == 404

    def test_expired_rejected(self, approvals):
        client = TestClient(_app())
        a = _propose(approvals, ttl_hours=-1)
        aid = a.id if hasattr(a, "id") else a
        assert client.post(f"/v1/approvals/{aid}/approve").status_code == 409
        # The expired action is not decided by the rejected attempt.
        assert approvals.get_action(aid).status == STATUS_PENDING


# --- Host agents ---------------------------------------------------------


class TestHostAgents:
    def test_policy(self, monkeypatch):
        monkeypatch.delenv("OPENJARVIS_ALLOW_HOST_AGENTS", raising=False)
        assert host_agent_blocked("claude_code")
        assert host_agent_blocked("opencode")
        assert not host_agent_blocked("simple")
        monkeypatch.setenv("OPENJARVIS_ALLOW_HOST_AGENTS", "1")
        assert not host_agent_blocked("claude_code")

    def test_executor_blocks(self, monkeypatch):
        from openjarvis.agents.errors import FatalError
        from openjarvis.agents.executor import AgentExecutor

        monkeypatch.delenv("OPENJARVIS_ALLOW_HOST_AGENTS", raising=False)
        ex = AgentExecutor(manager=MagicMock(), event_bus=MagicMock())
        with pytest.raises(FatalError):
            ex.run_ephemeral("claude_code", "sys", "hi")
        with pytest.raises(FatalError):
            ex._invoke_agent_impl({"agent_type": "openhands", "config": {}})

    def _managed_client(self, tmp_path):
        from openjarvis.agents.manager import AgentManager

        mgr = AgentManager(db_path=str(tmp_path / "m.db"))
        return TestClient(_app(agent_manager=mgr)), mgr

    def test_routes_block(self, tmp_path, monkeypatch):
        monkeypatch.delenv("OPENJARVIS_ALLOW_HOST_AGENTS", raising=False)
        client, mgr = self._managed_client(tmp_path)
        r = client.post(
            "/v1/managed-agents", json={"name": "x", "agent_type": "claude_code"}
        )
        assert r.status_code == 400
        assert "OPENJARVIS_ALLOW_HOST_AGENTS" in r.text
        assert mgr.list_agents() == []
        ok = client.post(
            "/v1/managed-agents", json={"name": "y", "agent_type": "simple"}
        )
        assert ok.status_code == 200
        aid = ok.json()["id"]
        assert (
            client.patch(
                f"/v1/managed-agents/{aid}", json={"agent_type": "opencode"}
            ).status_code
            == 400
        )
        # A stored host agent cannot be run or messaged.
        monkeypatch.setenv("OPENJARVIS_ALLOW_HOST_AGENTS", "1")
        hid = mgr.create_agent(name="h", agent_type="mini_swe_agent")["id"]
        monkeypatch.delenv("OPENJARVIS_ALLOW_HOST_AGENTS")
        assert client.post(f"/v1/managed-agents/{hid}/run").status_code == 400
        r = client.post(
            f"/v1/managed-agents/{hid}/messages",
            json={"content": "hi", "mode": "immediate"},
        )
        assert r.status_code == 400

    def test_routes_allowed_with_override(self, tmp_path, monkeypatch):
        monkeypatch.setenv("OPENJARVIS_ALLOW_HOST_AGENTS", "1")
        client, _ = self._managed_client(tmp_path)
        r = client.post(
            "/v1/managed-agents", json={"name": "x", "agent_type": "claude_code"}
        )
        assert r.status_code == 200


# --- Confirmations -------------------------------------------------------


class TestConfirmationRefused:
    @pytest.mark.parametrize(
        "relpath",
        [
            "server/agent_manager_routes.py",
            "server/api_routes.py",
            "server/routes.py",
            "agents/executor.py",
            "agents/manager.py",
            "agents/scheduler.py",
            "server/channel_bridge.py",
        ],
    )
    def test_no_auto_approve_callbacks_in_server_paths(self, relpath):
        """No always-True confirm callback, whatever the lambda's spelling."""
        import ast

        root = Path(__file__).parents[2] / "src/openjarvis"
        tree = ast.parse((root / relpath).read_text())
        offenders = [
            node.lineno
            for node in ast.walk(tree)
            if isinstance(node, ast.Lambda)
            and isinstance(node.body, ast.Constant)
            and node.body.value is True
        ]
        assert offenders == [], f"{relpath}: always-True lambda at {offenders}"

    def test_ast_check_catches_every_spelling(self):
        import ast

        for src in (
            "f = lambda prompt: True",
            "f = lambda _prompt: True",
            "f = lambda *_: True",
            "f = lambda p: True",
            "f = lambda *a, **k: True",
        ):
            lam = next(n for n in ast.walk(ast.parse(src)) if isinstance(n, ast.Lambda))
            assert isinstance(lam.body, ast.Constant) and lam.body.value is True

    def test_confirming_tool_refused(self):
        from openjarvis.core.types import ToolCall
        from openjarvis.server.agent_manager_routes import _refuse_confirmation
        from openjarvis.tools._stubs import ToolExecutor
        from openjarvis.tools.shell_exec import ShellExecTool

        ex = ToolExecutor(
            tools=[ShellExecTool()],
            interactive=True,
            confirm_callback=_refuse_confirmation,
        )
        res = ex.execute(
            ToolCall(id="1", name="shell_exec", arguments='{"command":"echo hi"}')
        )
        assert res.success is False
        assert "denied" in res.content


# --- Shell env + code interpreter ---------------------------------------


class TestShellEnv:
    def test_secrets_not_passed(self, monkeypatch):
        import sys

        from openjarvis.tools.shell_exec import ShellExecTool

        monkeypatch.setenv("GEMINI_API_KEY", "sekret1")
        monkeypatch.setenv("OPENAI_API_KEY", "sekret2")
        monkeypatch.setenv("FOO_TOKEN", "sekret3")
        code = "import os;print([k for k in os.environ if 'KEY' in k or 'TOKEN' in k])"
        cmd = f'"{sys.executable}" -c "{code}"'
        res = ShellExecTool().execute(
            command=cmd,
            env_passthrough=["GEMINI_API_KEY", "OPENAI_API_KEY", "FOO_TOKEN"],
        )
        assert "sekret" not in res.content
        assert "GEMINI_API_KEY" in res.content  # only in the dropped note
        assert "dropped" in res.content
        assert "[]" in res.content

    def test_code_interpreter_refused_through_the_executor(self, tmp_path):
        from openjarvis.core.types import ToolCall
        from openjarvis.server.agent_manager_routes import _refuse_confirmation
        from openjarvis.tools._stubs import ToolExecutor
        from openjarvis.tools.code_interpreter import CodeInterpreterTool

        marker = tmp_path / "ran"
        code = f"open({str(marker)!r}, 'w').write('x')"
        ex = ToolExecutor(
            tools=[CodeInterpreterTool()],
            interactive=True,
            confirm_callback=_refuse_confirmation,
        )
        res = ex.execute(
            ToolCall(
                id="1",
                name="code_interpreter",
                arguments=__import__("json").dumps({"code": code}),
            )
        )
        assert res.success is False
        assert "denied" in res.content
        assert not marker.exists()


# --- API key ------------------------------------------------------------


def _gate_routes():
    """Every route under /v1 or /api, built from the real app so that a newly
    added router is covered without touching this test."""
    from starlette.routing import WebSocketRoute

    app = _app(api_key="oj_sk_gate", webhook_config={})
    out = []
    for route in app.routes:
        path = getattr(route, "path", "")
        if not (path.startswith("/v1/") or path.startswith("/api/")):
            continue
        dummy = re.sub(r"\{[^}]+\}", "dummy", path)
        if isinstance(route, WebSocketRoute) or type(route).__name__ == (
            "APIWebSocketRoute"
        ):
            out.append(("WS", dummy))
        else:
            for method in sorted(getattr(route, "methods", None) or []):
                if method not in ("HEAD", "OPTIONS"):
                    out.append((method, dummy))
    return out


# Documented exemptions: the browser OAuth redirect cannot carry a header and
# validates a one-time ``state`` itself (see connectors_router).
_GATE_EXEMPT = {
    ("GET", re.compile(r"^/v1/connectors/[A-Za-z0-9_-]+/oauth/callback$")),
}


def _exempt(method, path):
    return any(m == method and rx.match(path) for m, rx in _GATE_EXEMPT)


_GATE_ROUTES = [r for r in _gate_routes() if not _exempt(*r)]


class TestApiKeyGate:
    def test_route_list_is_not_trivially_empty(self):
        assert len(_GATE_ROUTES) > 50
        assert any(m == "WS" for m, _ in _GATE_ROUTES)

    @pytest.mark.parametrize(
        ("method", "path"), _GATE_ROUTES, ids=lambda v: str(v).replace("/", "_")
    )
    def test_every_route_rejects_missing_key(self, method, path):
        from starlette.websockets import WebSocketDisconnect

        client = TestClient(
            _app(api_key="oj_sk_gate", webhook_config={}),
            base_url="http://127.0.0.1:8000",
        )
        if method == "WS":
            with pytest.raises(WebSocketDisconnect):
                with client.websocket_connect(path):
                    pass
            return
        resp = client.request(method, path)
        assert resp.status_code in (401, 403), (method, path, resp.status_code)

    def test_exempt_callback_is_reachable_without_key(self):
        client = TestClient(_app(api_key="oj_sk_gate"))
        resp = client.get("/v1/connectors/gdrive/oauth/callback?code=x")
        assert resp.status_code == 400  # bad state, not 401

    def test_bearer_required(self):
        client = TestClient(_app(api_key="oj_sk_test"))
        auth = {"Authorization": "Bearer oj_sk_test"}
        assert client.post("/v1/cloud/reload", json={"keys": {}}).status_code == 401
        assert client.get("/v1/approvals/pending").status_code == 401
        assert (
            client.post("/v1/cloud/reload", json={"keys": {}}, headers=auth).status_code
            != 401
        )
        assert client.get("/v1/approvals/pending", headers=auth).status_code == 200
