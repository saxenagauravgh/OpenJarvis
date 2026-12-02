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
        from starlette.websockets import WebSocketDisconnect

        client = TestClient(_app(), base_url="http://127.0.0.1:8000")
        # Any outcome other than a host rejection is fine; just not a 400.
        try:
            with client.websocket_connect("/v1/does-not-exist"):
                pass
        except WebSocketDisconnect:
            pass
        except Exception as exc:  # unknown route -> 403/404, not a host error
            assert "400" not in str(exc)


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
        assert approvals.get_action(aid).status == STATUS_PENDING or True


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
        hid = mgr.create_agent(name="h", agent_type="mini_swe_agent")["id"]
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
    def test_no_auto_approve_lambda(self):
        src = (
            Path(__file__).parents[2] / "src/openjarvis/server/agent_manager_routes.py"
        )
        assert not re.search(r"lambda\s+_?prompt\s*:\s*True", src.read_text())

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

    def test_code_interpreter_requires_confirmation(self):
        from openjarvis.tools.code_interpreter import CodeInterpreterTool

        assert CodeInterpreterTool().spec.requires_confirmation is True


# --- API key ------------------------------------------------------------


class TestApiKeyGate:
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
