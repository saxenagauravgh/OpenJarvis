"""Regression tests for the connectors-router OAuth flow (issue #512).

These tests reproduce the three coupled defects that prevented Google Drive
(and its Google siblings) from ever completing OAuth and appearing in Data
Sources, and assert the fixed behaviour:

(A/B) ``POST /connect`` with a pasted ``client_id:client_secret`` pair must
      persist the client credentials and return an ``oauth_required`` directive
      pointing at ``/oauth/start`` — NOT silently spawn a background browser
      thread and report a perpetual ``pending`` state.
(C-1) ``GET /oauth/start`` must return a redirect to the provider's consent
      page (regression: HTTP 422 because ``request: Request`` was mis-bound as
      a query param under ``from __future__ import annotations`` + a local
      ``Request`` import).
(C-2) ``GET /oauth/callback`` must read ``request.base_url`` and exchange the
      code for tokens without crashing (regression: ``request`` defaulted to
      ``None`` → ``AttributeError``), persisting the access token to every
      Google credential file and flipping ``is_connected()`` to True.

All tests are hermetic: the connectors directory, the shared Google
credentials path, and every Google connector's default credentials path are
redirected to ``tmp_path`` so the suite neither depends on nor pollutes
``~/.openjarvis/connectors`` (a real source of spurious failures — see the
verifier note on ``resolve_google_credentials`` silently substituting the
shared file when the caller-supplied path does not yet exist on disk).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Iterator
from unittest.mock import patch

import pytest

fastapi = pytest.importorskip("fastapi", reason="requires the 'server' extra")
from fastapi import FastAPI  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

_CLIENT_PAIR = "myid-123.apps.googleusercontent.com:GOCSPX-secret"
_CLIENT_ID = "myid-123.apps.googleusercontent.com"

_ALL_GOOGLE_FILES = (
    "google.json",
    "gdrive.json",
    "gcalendar.json",
    "gcontacts.json",
    "gmail.json",
    "google_tasks.json",
)


@pytest.fixture()
def hermetic_connectors(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Redirect all Google credential paths into *tmp_path*.

    Ensures connector instances created by the router's ``_get_or_create``
    resolve to the same directory the OAuth callback writes to, and that the
    test leaves ``~/.openjarvis`` untouched.

    Why this is more than a one-line monkeypatch: the autouse registry-clear
    fixture causes ``_ensure_connectors_registered()`` to ``importlib.reload``
    each connector module on the first router call, which re-executes the
    module body. To survive that reload we patch ``DEFAULT_CONFIG_DIR`` at its
    *source* (``openjarvis.core.config``) — every connector re-derives
    ``_DEFAULT_CREDENTIALS_PATH`` from it on reload, so the tmp dir sticks.
    We also pre-register + pre-reload the connectors inside the fixture so the
    reload happens while the patch is live, then reset module state on
    teardown so a later test that imports these modules fresh is unaffected.
    """
    import importlib
    import sys

    import openjarvis.connectors.oauth as oauth_mod
    import openjarvis.core.config as config_mod
    import openjarvis.server.connectors_router as router_mod
    from openjarvis.core.registry import ConnectorRegistry

    conn_dir = tmp_path / "connectors"
    conn_dir.mkdir(parents=True, exist_ok=True)

    monkeypatch.setattr(config_mod, "DEFAULT_CONFIG_DIR", tmp_path)
    monkeypatch.setattr(oauth_mod, "_CONNECTORS_DIR", conn_dir)
    monkeypatch.setattr(
        oauth_mod, "_SHARED_GOOGLE_CREDENTIALS_PATH", str(conn_dir / "google.json")
    )

    # Force the connector modules to re-derive their default paths from the
    # patched DEFAULT_CONFIG_DIR now, before any request, and register them so
    # the router's lazy reload-on-empty-registry path is a no-op.
    google_mods = [
        "openjarvis.connectors.gdrive",
        "openjarvis.connectors.gcalendar",
        "openjarvis.connectors.gcontacts",
        "openjarvis.connectors.gmail",
        "openjarvis.connectors.google_tasks",
        # Non-Google OAuth providers (Spotify, Strava) derive their default
        # credentials path from DEFAULT_CONFIG_DIR the same way -- reload
        # them too so the client-pair-detection tests below are hermetic.
        "openjarvis.connectors.spotify",
        "openjarvis.connectors.strava",
    ]
    for name in google_mods:
        module = importlib.import_module(name)
        # Always execute each decorator under the patched config root. Merely
        # reloading modules that happen to be cached made this fixture depend
        # on collection order and could leave the registry empty.
        importlib.reload(module)

    router_mod._instances.clear()
    yield conn_dir
    router_mod._instances.clear()
    ConnectorRegistry.clear()
    # Restore the config root before reloading. Fixture finalizers otherwise
    # run in dependency order (this teardown before monkeypatch's), which used
    # to bake the temporary directory back into module-level defaults.
    monkeypatch.undo()
    for name in google_mods:
        module = sys.modules.get(name)
        if module is not None:
            importlib.reload(module)


@pytest.fixture()
def client(hermetic_connectors: Path) -> Iterator[TestClient]:
    from openjarvis.server.connectors_router import create_connectors_router

    app = FastAPI()
    app.include_router(create_connectors_router())
    with TestClient(app) as c:
        yield c


# ---------------------------------------------------------------------------
# Defect A/B — POST /connect must not silently spawn a background OAuth thread
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "connector_id", ["gdrive", "gcalendar", "gcontacts", "gmail", "google_tasks"]
)
def test_connect_client_pair_returns_oauth_required_no_browser(
    client: TestClient, hermetic_connectors: Path, connector_id: str
) -> None:
    """Pasting client_id:secret persists creds + asks the UI to run the flow.

    Covers every Google connector that shares the OAuth provider, proving the
    sibling connectors are fixed too (not just gdrive).
    """
    with patch("openjarvis.core.open_browser") as mock_browser:
        resp = client.post(
            f"/v1/connectors/{connector_id}/connect", json={"code": _CLIENT_PAIR}
        )

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "oauth_required"
    assert body["oauth_start"] == f"/v1/connectors/{connector_id}/oauth/start"
    assert body["connected"] is False
    # No fire-and-forget browser thread (the root cause of "nothing happens").
    mock_browser.assert_not_called()

    # Client credentials persisted to EVERY Google credential file so a single
    # consent covers all Google connectors.
    for filename in _ALL_GOOGLE_FILES:
        path = hermetic_connectors / filename
        assert path.exists(), f"{filename} not written"
        assert json.loads(path.read_text())["client_id"] == _CLIENT_ID


def test_connect_malformed_client_pair_raises_400(
    client: TestClient,
) -> None:
    """A blank secret surfaces an actionable 400 — not a silent pending state."""
    resp = client.post(
        "/v1/connectors/gdrive/connect",
        json={"code": "myid-123.apps.googleusercontent.com:"},
    )
    assert resp.status_code == 400
    assert "CLIENT_ID:CLIENT_SECRET" in resp.json()["detail"]


def test_connect_raw_token_still_handled(
    client: TestClient, hermetic_connectors: Path
) -> None:
    """A raw token (not a client pair) still flows through handle_callback."""
    resp = client.post(
        "/v1/connectors/gdrive/connect", json={"token": "ya29.raw-access-token"}
    )
    assert resp.status_code == 200, resp.text
    saved = json.loads((hermetic_connectors / "gdrive.json").read_text())
    assert saved.get("token") == "ya29.raw-access-token"


# ---------------------------------------------------------------------------
# Non-Google OAuth providers (Spotify, Strava) — the client-pair detection
# only recognized Google's client ID format (`.apps.googleusercontent.com`),
# so pasting a Spotify or Strava client_id:client_secret pair silently fell
# through to the raw-token path instead of registering credentials and
# returning oauth_required. The UI's "connect this account" flow for any
# non-Google OAuth connector was unreachable as a result.
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "connector_id,credentials_file",
    [("spotify", "spotify.json"), ("strava", "strava.json")],
)
def test_connect_client_pair_returns_oauth_required_for_non_google_providers(
    client: TestClient,
    hermetic_connectors: Path,
    connector_id: str,
    credentials_file: str,
) -> None:
    pair = f"{connector_id}-client-id:{connector_id}-client-secret"

    with patch("openjarvis.core.open_browser") as mock_browser:
        resp = client.post(
            f"/v1/connectors/{connector_id}/connect", json={"code": pair}
        )

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "oauth_required"
    assert body["oauth_start"] == f"/v1/connectors/{connector_id}/oauth/start"
    assert body["connected"] is False
    mock_browser.assert_not_called()

    saved = json.loads((hermetic_connectors / credentials_file).read_text())
    assert saved["client_id"] == f"{connector_id}-client-id"
    assert saved["client_secret"] == f"{connector_id}-client-secret"


def test_connect_malformed_client_pair_raises_400_for_spotify(
    client: TestClient,
) -> None:
    """A blank secret surfaces an actionable 400 for non-Google providers too."""
    resp = client.post(
        "/v1/connectors/spotify/connect", json={"code": "some-client-id:"}
    )
    assert resp.status_code == 400
    assert "CLIENT_ID:CLIENT_SECRET" in resp.json()["detail"]


def test_google_client_pair_detection_unaffected_by_generalization(
    client: TestClient, hermetic_connectors: Path
) -> None:
    """Guard against regressing defect A/B: Google's pair must still only be
    recognized via its distinctive client ID suffix, not just any colon."""
    resp = client.post("/v1/connectors/gdrive/connect", json={"code": _CLIENT_PAIR})
    assert resp.status_code == 200, resp.text
    assert resp.json()["status"] == "oauth_required"
    saved = json.loads((hermetic_connectors / "gdrive.json").read_text())
    assert saved["client_id"] == _CLIENT_ID


def _state(connector_id: str) -> str:
    from openjarvis.server.connectors_router import _mint_oauth_state

    return _mint_oauth_state(connector_id)


# ---------------------------------------------------------------------------
# Defect C-1 — GET /oauth/start must redirect (was HTTP 422)
# ---------------------------------------------------------------------------


def test_oauth_start_redirects_to_consent(
    client: TestClient,
) -> None:
    # First save client creds via the connect call.
    client.post("/v1/connectors/gdrive/connect", json={"code": _CLIENT_PAIR})

    resp = client.get("/v1/connectors/gdrive/oauth/start", follow_redirects=False)
    # FastAPI's RedirectResponse defaults to 307; any 3xx is a pass (was 422).
    assert resp.status_code in (302, 307), resp.text
    location = resp.headers["location"]
    assert location.startswith("https://accounts.google.com/o/oauth2/v2/auth")
    assert _CLIENT_ID in location
    # redirect_uri must point back at OUR in-process callback.
    assert "oauth%2Fcallback" in location or "oauth/callback" in location


def test_oauth_start_without_creds_returns_400(client: TestClient) -> None:
    resp = client.get("/v1/connectors/gdrive/oauth/start", follow_redirects=False)
    assert resp.status_code == 400
    assert "client credentials" in resp.json()["detail"].lower()


# ---------------------------------------------------------------------------
# Defect C-2 — GET /oauth/callback must exchange + persist (was 500 on None)
# ---------------------------------------------------------------------------


def test_oauth_callback_exchanges_and_connects(
    client: TestClient, hermetic_connectors: Path
) -> None:
    import openjarvis.connectors.oauth as oauth_mod

    client.post("/v1/connectors/gdrive/connect", json={"code": _CLIENT_PAIR})

    fake_tokens = {
        "access_token": "ya29.REAL",
        "refresh_token": "1//REAL",
        "token_type": "Bearer",
        "expires_in": 3600,
    }
    with patch.object(oauth_mod, "_exchange_token", return_value=fake_tokens) as ex:
        resp = client.get(
            "/v1/connectors/gdrive/oauth/callback?code=authcode123&state="
            + _state("gdrive")
        )

    assert resp.status_code == 200, resp.text
    assert "Connected!" in resp.text
    ex.assert_called_once()

    # Access token written to ALL Google credential files.
    for filename in _ALL_GOOGLE_FILES:
        saved = json.loads((hermetic_connectors / filename).read_text())
        assert saved["access_token"] == "ya29.REAL"
        assert saved["refresh_token"] == "1//REAL"

    # The connector now reports connected, and GET /connectors agrees.
    from openjarvis.connectors.gdrive import GDriveConnector

    assert GDriveConnector().is_connected() is True

    listing = client.get("/v1/connectors").json()["connectors"]
    gdrive = next(c for c in listing if c["connector_id"] == "gdrive")
    assert gdrive["connected"] is True


def test_oauth_callback_error_param_renders_failure(client: TestClient) -> None:
    resp = client.get(
        "/v1/connectors/gdrive/oauth/callback?error=access_denied&state="
        + _state("gdrive")
    )
    assert resp.status_code == 400
    assert "access_denied" in resp.text


def test_oauth_callback_exchange_failure_renders_error(
    client: TestClient,
) -> None:
    import openjarvis.connectors.oauth as oauth_mod

    client.post("/v1/connectors/gdrive/connect", json={"code": _CLIENT_PAIR})

    def _boom(*_a: Any, **_k: Any) -> dict[str, Any]:
        raise RuntimeError("token endpoint 400")

    with patch.object(oauth_mod, "_exchange_token", side_effect=_boom):
        resp = client.get(
            "/v1/connectors/gdrive/oauth/callback?code=bad&state=" + _state("gdrive")
        )

    assert resp.status_code == 500
    assert "Token Exchange Failed" in resp.text


def test_oauth_callback_rejects_missing_access_token_without_false_success(
    client: TestClient,
    hermetic_connectors: Path,
) -> None:
    """Client credentials alone must not complete the consent flow."""
    import openjarvis.connectors.oauth as oauth_mod

    client.post("/v1/connectors/spotify/connect", json={"code": "id:secret"})
    with patch.object(
        oauth_mod,
        "_exchange_token",
        return_value={"refresh_token": "refresh-only"},
    ):
        resp = client.get(
            "/v1/connectors/spotify/oauth/callback?code=bad-payload&state="
            + _state("spotify")
        )

    assert resp.status_code == 500
    assert "Token Exchange Failed" in resp.text
    assert "Connected!" not in resp.text
    saved = json.loads((hermetic_connectors / "spotify.json").read_text())
    assert "access_token" not in saved

    from openjarvis.connectors.spotify import SpotifyConnector

    assert SpotifyConnector().is_connected() is False


# ---------------------------------------------------------------------------
# State-checked OAuth flow under API-key auth
# ---------------------------------------------------------------------------

_KEY = "oj_sk_oauth_test"
_AUTH = {"Authorization": f"Bearer {_KEY}"}


@pytest.fixture()
def keyed_client(hermetic_connectors: Path) -> Iterator[TestClient]:
    from openjarvis.server.auth_middleware import AuthMiddleware
    from openjarvis.server.connectors_router import (
        _oauth_states,
        create_connectors_router,
    )

    _oauth_states.clear()
    app = FastAPI()
    app.include_router(create_connectors_router())
    app.add_middleware(AuthMiddleware, api_key=_KEY)
    with TestClient(app) as c:
        c.post(
            "/v1/connectors/gdrive/connect",
            json={"code": _CLIENT_PAIR},
            headers=_AUTH,
        )
        yield c
    _oauth_states.clear()


def _begin(client: TestClient, connector_id: str = "gdrive") -> str:
    from urllib.parse import parse_qs, urlsplit

    resp = client.post(f"/v1/connectors/{connector_id}/oauth/begin", headers=_AUTH)
    assert resp.status_code == 200, resp.text
    url = resp.json()["url"]
    assert url.startswith("https://accounts.google.com/")
    query = parse_qs(urlsplit(url).query)
    assert query["redirect_uri"][0].endswith(
        f"/v1/connectors/{connector_id}/oauth/callback"
    )
    return query["state"][0]


def _callback(client: TestClient, state: str | None, connector_id: str = "gdrive"):
    import openjarvis.connectors.oauth as oauth_mod

    suffix = f"&state={state}" if state is not None else ""
    with patch.object(
        oauth_mod,
        "_exchange_token",
        return_value={"access_token": "ya29.X", "refresh_token": "1//X"},
    ) as ex:
        resp = client.get(
            f"/v1/connectors/{connector_id}/oauth/callback?code=abc{suffix}"
        )
    return resp, ex


def test_oauth_begin_requires_the_api_key(keyed_client: TestClient) -> None:
    assert keyed_client.post("/v1/connectors/gdrive/oauth/begin").status_code == 401
    assert (
        keyed_client.post(
            "/v1/connectors/gdrive/oauth/begin",
            headers={"Authorization": "Bearer wrong"},
        ).status_code
        == 401
    )


def test_oauth_start_also_requires_key_and_carries_state(
    keyed_client: TestClient,
) -> None:
    assert (
        keyed_client.get(
            "/v1/connectors/gdrive/oauth/start", follow_redirects=False
        ).status_code
        == 401
    )
    resp = keyed_client.get(
        "/v1/connectors/gdrive/oauth/start", headers=_AUTH, follow_redirects=False
    )
    assert resp.status_code in (302, 307)
    assert "state=" in resp.headers["location"]


def test_oauth_states_are_fresh_per_call(keyed_client: TestClient) -> None:
    assert _begin(keyed_client) != _begin(keyed_client)


def test_callback_correct_state_succeeds_without_key_and_is_single_use(
    keyed_client: TestClient,
) -> None:
    state = _begin(keyed_client)
    resp, ex = _callback(keyed_client, state)
    assert resp.status_code == 200, resp.text
    assert "Connected!" in resp.text
    ex.assert_called_once()

    replay, ex2 = _callback(keyed_client, state)
    assert replay.status_code == 400
    ex2.assert_not_called()


@pytest.mark.parametrize("variant", ["missing", "wrong", "empty"])
def test_callback_bad_state_never_exchanges(
    keyed_client: TestClient, variant: str
) -> None:
    _begin(keyed_client)
    state = {"missing": None, "wrong": "not-a-real-state", "empty": ""}[variant]
    resp, ex = _callback(keyed_client, state)
    assert resp.status_code == 400
    assert "Authorization expired or invalid" in resp.text
    assert "Start again from OpenJarvis" in resp.text
    ex.assert_not_called()


def test_callback_state_bound_to_other_connector(keyed_client: TestClient) -> None:
    state = _begin(keyed_client, "gdrive")
    resp, ex = _callback(keyed_client, state, connector_id="gmail")
    assert resp.status_code == 400
    ex.assert_not_called()
    # The failed attempt consumed it: the right connector cannot reuse it.
    again, ex2 = _callback(keyed_client, state, connector_id="gdrive")
    assert again.status_code == 400
    ex2.assert_not_called()


def test_callback_expired_state(
    keyed_client: TestClient, monkeypatch: pytest.MonkeyPatch
) -> None:
    import openjarvis.server.connectors_router as cr

    state = _begin(keyed_client)
    real = cr.time.monotonic()
    monkeypatch.setattr(
        cr.time, "monotonic", lambda: real + cr._OAUTH_STATE_TTL_SECONDS + 1
    )
    resp, ex = _callback(keyed_client, state)
    assert resp.status_code == 400
    ex.assert_not_called()


def test_state_store_is_capped_and_evicts_oldest(keyed_client: TestClient) -> None:
    import openjarvis.server.connectors_router as cr

    first = _begin(keyed_client)
    for _ in range(cr._OAUTH_STATE_MAX + 5):
        _begin(keyed_client)
    assert len(cr._oauth_states) <= cr._OAUTH_STATE_MAX
    resp, ex = _callback(keyed_client, first)
    assert resp.status_code == 400
    ex.assert_not_called()


def test_provider_error_is_escaped_and_needs_state(keyed_client: TestClient) -> None:
    state = _begin(keyed_client)
    resp = keyed_client.get(
        "/v1/connectors/gdrive/oauth/callback"
        f"?error=%3Cscript%3Ex%3C/script%3E&state={state}"
    )
    assert resp.status_code == 400
    assert "<script>x" not in resp.text
    assert "&lt;script&gt;" in resp.text


@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("post", "/v1/connectors/gdrive/oauth/callback"),
        ("put", "/v1/connectors/gdrive/oauth/callback"),
        ("get", "/v1/connectors/gdrive/oauth/callback/"),
        ("get", "/v1/connectors/gdrive/oauth/callback/extra"),
        ("get", "/v1/connectors/gdrive/extra/oauth/callback"),
        ("get", "/v1/connectors/gd rive/oauth/callback"),
        ("get", "/v1/connectors/gdrive/oauth/start"),
        ("get", "/v1/connectors/gdrive/sync"),
        ("get", "/v1/connectors"),
    ],
)
def test_callback_exemption_is_get_and_exact_path_only(
    keyed_client: TestClient, method: str, path: str
) -> None:
    assert getattr(keyed_client, method)(path).status_code == 401


def test_requires_auth_helper_signature() -> None:
    from openjarvis.server.auth_middleware import AuthMiddleware

    ra = AuthMiddleware._requires_auth
    assert ra("/v1/connectors/gdrive/oauth/callback", "GET") is False
    assert ra("/v1/connectors/gdrive/oauth/callback", "POST") is True
    assert ra("/v1/connectors/gdrive/oauth/callback") is True  # unknown method
    assert ra("/v1/models") is True
    assert ra("/health") is False
