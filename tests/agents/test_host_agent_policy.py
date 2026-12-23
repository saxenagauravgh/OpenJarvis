"""Host-executing agents are blocked at every entry point that takes a name."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from openjarvis.agents._policy import host_agent_blocked

BLOCKED = ["claude_code", "opencode", "openhands", "mini_swe_agent"]


@pytest.fixture(autouse=True)
def _no_override(monkeypatch):
    monkeypatch.delenv("OPENJARVIS_ALLOW_HOST_AGENTS", raising=False)


class TestPolicy:
    @pytest.mark.parametrize("name", BLOCKED)
    def test_blocked_by_default(self, name):
        assert host_agent_blocked(name)

    @pytest.mark.parametrize(
        "name",
        [
            "Claude_Code",
            " claude_code ",
            "claude-code",
            "CLAUDE-CODE",
            "Mini-SWE-Agent",
        ],
    )
    def test_names_are_normalised(self, name):
        assert host_agent_blocked(name)

    @pytest.mark.parametrize(
        "name", [None, "", "simple", "native_react", "monitor_operative"]
    )
    def test_ordinary_agents_pass(self, name):
        assert not host_agent_blocked(name)

    def test_native_openhands_not_listed(self):
        """It only runs code through the confirmation-gated code_interpreter."""
        from openjarvis.tools.code_interpreter import CodeInterpreterTool

        assert not host_agent_blocked("native_openhands")
        assert CodeInterpreterTool().spec.requires_confirmation

    @pytest.mark.parametrize("value", ["1", "true", "TRUE", "True", " 1 "])
    def test_env_accepts(self, monkeypatch, value):
        monkeypatch.setenv("OPENJARVIS_ALLOW_HOST_AGENTS", value)
        assert not host_agent_blocked("claude_code")

    @pytest.mark.parametrize("value", ["0", "", "false", "yes", "on", "2"])
    def test_env_rejects(self, monkeypatch, value):
        monkeypatch.setenv("OPENJARVIS_ALLOW_HOST_AGENTS", value)
        assert host_agent_blocked("claude_code")


class TestEntryPoints:
    def test_executor_ephemeral_and_stored_row(self):
        from openjarvis.agents.errors import FatalError
        from openjarvis.agents.executor import AgentExecutor

        ex = AgentExecutor(manager=MagicMock(), event_bus=MagicMock())
        with pytest.raises(FatalError):
            ex.run_ephemeral("claude-code", "s", "hi")
        with pytest.raises(FatalError):
            ex._invoke_agent_impl({"agent_type": "opencode", "config": {}})

    def test_manager_refuses_create_and_update(self, tmp_path):
        from openjarvis.agents.manager import AgentManager

        mgr = AgentManager(db_path=str(tmp_path / "m.db"))
        with pytest.raises(ValueError):
            mgr.create_agent(name="x", agent_type="claude_code")
        with pytest.raises(ValueError):
            mgr.create_agent(name="x", agent_type="Mini-SWE-Agent")
        ok = mgr.create_agent(name="ok", agent_type="simple")
        with pytest.raises(ValueError):
            mgr.update_agent(ok["id"], agent_type="openhands")
        assert mgr.get_agent(ok["id"])["agent_type"] == "simple"
        mgr.close()

    def test_manager_allows_with_override(self, tmp_path, monkeypatch):
        from openjarvis.agents.manager import AgentManager

        monkeypatch.setenv("OPENJARVIS_ALLOW_HOST_AGENTS", "true")
        mgr = AgentManager(db_path=str(tmp_path / "m.db"))
        assert mgr.create_agent(name="x", agent_type="claude_code")["id"]
        mgr.close()

    def test_agent_spawn_tool(self):
        from openjarvis.tools.agent_tools import AgentSpawnTool

        res = AgentSpawnTool().execute(agent_type="claude_code")
        assert res.success is False
        assert "OPENJARVIS_ALLOW_HOST_AGENTS" in res.content
        assert AgentSpawnTool().execute(agent_type="simple").success is True

    def test_agents_http_route(self):
        pytest.importorskip("fastapi")
        from fastapi.testclient import TestClient

        from openjarvis.core.config import JarvisConfig
        from openjarvis.server.app import create_app

        engine = MagicMock()
        engine.health.return_value = True
        cfg = JarvisConfig()
        cfg.analytics.enabled = False
        cfg.traces.enabled = False
        client = TestClient(create_app(engine, "m", config=cfg))
        r = client.post("/v1/agents", json={"agent_type": "claude_code"})
        assert r.status_code >= 400
        assert "OPENJARVIS_ALLOW_HOST_AGENTS" in r.text

    def test_system_ask_with_caller_chosen_agent(self):
        from openjarvis.core.config import JarvisConfig
        from openjarvis.core.events import EventBus
        from openjarvis.core.types import Message, Role
        from openjarvis.system import QueryOrchestrator

        system = SimpleNamespace(
            config=JarvisConfig(),
            bus=EventBus(),
            engine=None,
            agent_name="",
            tools=[],
            capability_policy=None,
        )
        orch = QueryOrchestrator(system)
        out = orch._run_agent(
            "hi", [Message(role=Role.USER, content="hi")], "claude_code", None, 0.7, 64
        )
        assert out["error"] is True
        assert "OPENJARVIS_ALLOW_HOST_AGENTS" in out["content"]

    def test_stream_managed_agent_refuses_stored_row(self):
        import asyncio

        from fastapi import HTTPException

        from openjarvis.server.agent_manager_routes import _stream_managed_agent

        with pytest.raises(HTTPException) as exc:
            asyncio.run(
                _stream_managed_agent(
                    manager=MagicMock(),
                    agent_record={"id": "a", "agent_type": "openhands"},
                    user_content="hi",
                    message_id="m",
                    engine=MagicMock(),
                    bus=MagicMock(),
                )
            )
        assert exc.value.status_code == 400
