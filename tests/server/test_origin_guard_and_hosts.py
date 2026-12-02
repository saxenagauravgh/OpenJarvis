"""Global Origin guard, Host allowlist deployment modes and the health proof."""

from __future__ import annotations

import hashlib
import hmac
from unittest.mock import MagicMock

import pytest

pytest.importorskip("fastapi")
from fastapi.testclient import TestClient  # noqa: E402

from openjarvis.server.app import create_app  # noqa: E402

KEY = "oj_sk_origin_test"
AUTH = {"Authorization": f"Bearer {KEY}"}
EVIL = {"Origin": "https://evil.example"}


def _app(**kw):
    from openjarvis.core.config import JarvisConfig

    engine = MagicMock()
    engine.engine_id = "mock"
    engine.health.return_value = True
    engine.list_models.return_value = ["test-model"]
    cfg = JarvisConfig()
    cfg.analytics.enabled = False
    cfg.traces.enabled = False
    return create_app(engine, "test-model", config=cfg, **kw)


@pytest.fixture(params=["keyless", "keyed"])
def client_and_headers(request, tmp_path):
    from openjarvis.agents.manager import AgentManager

    mgr = AgentManager(db_path=str(tmp_path / "m.db"))
    key = KEY if request.param == "keyed" else ""
    headers = dict(AUTH) if key else {}
    yield TestClient(_app(api_key=key, agent_manager=mgr)), headers
    mgr.close()


class TestOriginGuard:
    def test_foreign_origin_post_is_403_before_handler(self, client_and_headers):
        client, auth = client_and_headers
        r = client.post("/v1/cloud/reload", json={"keys": {}}, headers={**auth, **EVIL})
        assert r.status_code == 403
        assert r.json()["detail"]["code"] == "untrusted_origin"

    def test_text_plain_form_post_is_blocked(self, client_and_headers):
        client, auth = client_and_headers
        r = client.post(
            "/v1/cloud/reload",
            content='{"keys":{}}',
            headers={**auth, **EVIL, "Content-Type": "text/plain"},
        )
        assert r.status_code == 403

    @pytest.mark.parametrize("method", ["post", "patch", "put", "delete"])
    def test_managed_agent_routes_blocked(self, client_and_headers, method):
        client, auth = client_and_headers
        r = getattr(client, method)(
            "/v1/managed-agents/anything", headers={**auth, **EVIL}
        )
        assert r.status_code == 403

    def test_api_prefix_is_guarded_too(self, client_and_headers):
        client, auth = client_and_headers
        r = client.post("/api/anything", headers={**auth, **EVIL})
        assert r.status_code == 403

    def test_handler_never_runs(self, client_and_headers):
        client, auth = client_and_headers
        before = client.app.state.agent_manager.list_agents()
        r = client.post(
            "/v1/managed-agents",
            json={"name": "x", "agent_type": "simple"},
            headers={**auth, **EVIL},
        )
        assert r.status_code == 403
        assert client.app.state.agent_manager.list_agents() == before

    @pytest.mark.parametrize(
        "origin",
        ["tauri://localhost", "http://tauri.localhost", "http://localhost:5173"],
    )
    def test_trusted_origins_pass(self, client_and_headers, origin):
        client, auth = client_and_headers
        r = client.post(
            "/v1/cloud/reload", json={"keys": {}}, headers={**auth, "Origin": origin}
        )
        assert r.status_code != 403

    def test_no_origin_passes(self, client_and_headers):
        client, auth = client_and_headers
        r = client.post("/v1/cloud/reload", json={"keys": {}}, headers=auth)
        assert r.status_code != 403

    def test_safe_methods_and_preflight_unaffected(self, client_and_headers):
        client, auth = client_and_headers
        assert client.get("/health", headers=EVIL).status_code == 200
        r = client.options(
            "/v1/cloud/reload",
            headers={
                "Origin": "tauri://localhost",
                "Access-Control-Request-Method": "POST",
            },
        )
        assert r.status_code == 200
        assert r.headers["access-control-allow-origin"] == "tauri://localhost"

    def test_foreign_origin_websocket_refused_good_one_connects(self):
        from starlette.websockets import WebSocketDisconnect

        client = TestClient(_app(api_key=KEY), base_url="http://127.0.0.1:8000")
        with pytest.raises(WebSocketDisconnect):
            with client.websocket_connect("/v1/chat/stream", headers={**AUTH, **EVIL}):
                pass
        with client.websocket_connect(
            "/v1/chat/stream", headers={**AUTH, "Origin": "tauri://localhost"}
        ):
            pass


class TestHostModes:
    def test_non_loopback_bind_accepts_custom_host(self):
        client = TestClient(_app(allowed_hosts=["*"]))
        assert (
            client.get("/health", headers={"Host": "jarvis.corp.example"}).status_code
            == 200
        )

    def test_default_rejects_custom_host(self):
        client = TestClient(_app())
        assert (
            client.get("/health", headers={"Host": "jarvis.corp.example"}).status_code
            == 400
        )

    @pytest.mark.parametrize("host", ["[evil", "evil.com", "127.0.0.1.evil.com"])
    def test_hostile_hosts_rejected(self, host):
        client = TestClient(_app())
        assert client.get("/health", headers={"Host": host}).status_code == 400
        assert client.get("/v1/models", headers={"Host": host}).status_code == 400

    def test_bracketed_ipv6_loopback_ok(self):
        client = TestClient(_app())
        assert client.get("/health", headers={"Host": "[::1]:8000"}).status_code == 200

    def test_testserver_only_under_pytest(self, monkeypatch):
        import sys

        monkeypatch.delitem(sys.modules, "pytest")
        client = TestClient(_app(), base_url="http://testserver")
        monkeypatch.setitem(sys.modules, "pytest", pytest)
        assert client.get("/health").status_code == 400

    def test_serve_passes_wildcard_only_for_non_loopback(self):
        import importlib
        import inspect

        src = inspect.getsource(importlib.import_module("openjarvis.cli.serve"))
        assert 'allowed_hosts=None if _bind_is_loop else ["*"]' in src

    def test_websocket_foreign_host_refused_good_host_and_key_connects(self):
        from starlette.websockets import WebSocketDisconnect

        client = TestClient(_app(api_key=KEY), base_url="http://127.0.0.1:8000")
        with pytest.raises(Exception) as refused:
            with client.websocket_connect(
                "/v1/chat/stream", headers={**AUTH, "Host": "evil.example"}
            ):
                pass
        assert not isinstance(refused.value, AssertionError)
        # Good Host and key: the handshake completes.
        with client.websocket_connect("/v1/chat/stream", headers=AUTH) as ws:
            ws.send_text("not json")
            assert ws.receive_json()["type"] == "error"
        # Good Host, no key: refused with the policy close code.
        with pytest.raises(WebSocketDisconnect) as nokey:
            with client.websocket_connect("/v1/chat/stream"):
                pass
        assert nokey.value.code == 1008


class TestHealthProof:
    def test_proof_header_is_hmac_of_the_key(self):
        r = TestClient(_app(api_key=KEY)).get("/health")
        assert r.status_code == 200
        assert r.json() == {"status": "ok"}
        expected = hmac.new(
            KEY.encode(), b"openjarvis-health-v1", hashlib.sha256
        ).hexdigest()
        assert r.headers["X-OpenJarvis-Proof"] == expected

    def test_proof_differs_per_key(self):
        a = TestClient(_app(api_key=KEY)).get("/health").headers["x-openjarvis-proof"]
        b = TestClient(_app(api_key=KEY + "x")).get("/health")
        assert a != b.headers["x-openjarvis-proof"]

    def test_no_header_without_key(self):
        r = TestClient(_app()).get("/health")
        assert "x-openjarvis-proof" not in r.headers
        assert r.json() == {"status": "ok"}
