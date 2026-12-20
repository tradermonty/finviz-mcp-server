"""End-to-end: DCR → authorize → key page → token → MCP tool call → refresh.

Finviz is never contacted: the key check is faked and the test tool only
reports which key the Finviz client would send.
"""

import base64
import hashlib
import json
import logging
import os
import secrets
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from typing import Any, Optional
from urllib.parse import parse_qs, urlparse

import pytest
from src.finviz_client.base import FinvizClient
from src.request_context import get_request_api_key
from src.server import FinvizFastMCP
from starlette.requests import Request
from starlette.testclient import TestClient

from finviz_cloud.app import (
    CloudSettings,
    PerUserRateLimiter,
    _client_key,
    build_app,
    offload_sync_tools,
)
from finviz_cloud.tokens import TokenCodec

REDIS_URL = os.getenv("TEST_REDIS_URL", "redis://localhost:6379/15")
BASE = "https://finviz.test"
CALLBACK = "https://claude.ai/api/mcp/auth_callback"
KEY_A = "finviz-key-user-a-0001"
KEY_B = "finviz-key-user-b-0002"
VALID = {KEY_A, KEY_B}


async def fake_verify(key: str) -> bool:
    return key in VALID


def make_server() -> FinvizFastMCP:
    server = FinvizFastMCP("test")

    @server.tool()
    def which_key() -> str:
        # Exactly what the package's clients would put in Finviz's auth=.
        return FinvizClient(api_key="operator")._effective_api_key() or "<none>"

    @server.tool()
    async def which_key_async() -> str:
        return get_request_api_key() or "<none>"

    return server


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Any:
    monkeypatch.delenv("FINVIZ_API_KEY", raising=False)
    settings = CloudSettings(
        base_url=BASE,
        token_keys=TokenCodec.generate_key(),
        redis_url=REDIS_URL,
        calls_per_minute=5,
    )
    app = build_app(settings, server=make_server(), verify_key=fake_verify)
    with TestClient(app, base_url=BASE, follow_redirects=False) as c:
        yield c


def pkce() -> tuple[str, str]:
    verifier = secrets.token_urlsafe(48)
    digest = hashlib.sha256(verifier.encode()).digest()
    return verifier, base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


def register(c: TestClient, redirect: str = CALLBACK) -> Any:
    return c.post(
        "/register",
        json={
            "redirect_uris": [redirect],
            "token_endpoint_auth_method": "none",
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "client_name": "Claude",
        },
    )


def grant(c: TestClient, finviz_key: str) -> dict[str, str]:
    client_id = register(c).json()["client_id"]
    verifier, challenge = pkce()
    r = c.get(
        "/authorize",
        params={
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": CALLBACK,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "state": "st-123",
            "scope": "finviz",
            "resource": f"{BASE}/mcp",
        },
    )
    assert r.status_code == 302, r.text
    connect = urlparse(r.headers["location"])
    assert connect.path == "/connect"
    request_token = parse_qs(connect.query)["request"][0]

    page = c.get("/connect", params={"request": request_token})
    assert page.status_code == 200 and "claude.ai" in page.text

    r = c.post("/connect", data={"request": request_token, "finviz_key": finviz_key})
    assert r.status_code == 302, r.text
    back = urlparse(r.headers["location"])
    assert f"{back.scheme}://{back.netloc}{back.path}" == CALLBACK
    query = parse_qs(back.query)
    assert query["state"] == ["st-123"]

    return {
        "grant_type": "authorization_code",
        "code": query["code"][0],
        "redirect_uri": CALLBACK,
        "client_id": client_id,
        "code_verifier": verifier,
    }


def sign_in(c: TestClient, finviz_key: str) -> tuple[str, dict[str, Any]]:
    data = grant(c, finviz_key)
    r = c.post("/token", data=data)
    assert r.status_code == 200, r.text
    return data["client_id"], r.json()


def call_tool(c: TestClient, token: Optional[str], name: str) -> Any:
    headers = {
        "Accept": "application/json, text/event-stream",
        "Content-Type": "application/json",
        "MCP-Protocol-Version": "2025-06-18",
    }
    if token:
        headers["Authorization"] = f"Bearer {token}"
    body = {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "tools/call",
        "params": {"name": name, "arguments": {}},
    }
    return c.post("/mcp", headers=headers, content=json.dumps(body))


def tool_text(r: Any) -> str:
    assert r.status_code == 200, r.text
    result = r.json()["result"]
    assert not result.get("isError"), result
    return result["content"][0]["text"]


def test_full_flow_isolates_users_and_hides_keys(
    client: TestClient, caplog: pytest.LogCaptureFixture
) -> None:
    caplog.set_level(logging.DEBUG)
    _, tokens_a = sign_in(client, KEY_A)
    _, tokens_b = sign_in(client, KEY_B)

    # The tokens are opaque: the key is never visible in them.
    for tokens in (tokens_a, tokens_b):
        for field in ("access_token", "refresh_token"):
            assert KEY_A not in tokens[field] and KEY_B not in tokens[field]

    assert tool_text(call_tool(client, tokens_a["access_token"], "which_key")) == KEY_A
    assert tool_text(call_tool(client, tokens_b["access_token"], "which_key")) == KEY_B
    assert (
        tool_text(call_tool(client, tokens_a["access_token"], "which_key_async"))
        == KEY_A
    )

    assert KEY_A not in caplog.text and KEY_B not in caplog.text


def test_mcp_requires_a_valid_token(client: TestClient) -> None:
    r = call_tool(client, None, "which_key")
    assert r.status_code == 401
    assert "resource_metadata" in r.headers.get("www-authenticate", "")
    assert call_tool(client, "forged-token", "which_key").status_code == 401


def test_refresh_keeps_the_same_user(client: TestClient) -> None:
    client_id, tokens = sign_in(client, KEY_B)
    r = client.post(
        "/token",
        data={
            "grant_type": "refresh_token",
            "refresh_token": tokens["refresh_token"],
            "client_id": client_id,
        },
    )
    assert r.status_code == 200, r.text
    fresh = r.json()["access_token"]
    assert tool_text(call_tool(client, fresh, "which_key")) == KEY_B

    # A refresh token cannot be used as an access token, nor the reverse.
    assert call_tool(client, tokens["refresh_token"], "which_key").status_code == 401


def test_bad_key_is_rejected_without_echo(client: TestClient) -> None:
    client_id = register(client).json()["client_id"]
    _, challenge = pkce()
    r = client.get(
        "/authorize",
        params={
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": CALLBACK,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "state": "s",
        },
    )
    request_token = parse_qs(urlparse(r.headers["location"]).query)["request"][0]
    r = client.post(
        "/connect", data={"request": request_token, "finviz_key": "wrong-key-xyz"}
    )
    assert r.status_code == 400
    assert "wrong-key-xyz" not in r.text


@pytest.mark.parametrize("suffix", ["", ", 192.0.2.10"])
def test_connect_verification_is_rate_limited(
    suffix: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("FINVIZ_API_KEY", raising=False)
    calls: list[str] = []

    async def counting_verify(key: str) -> bool:
        calls.append(key)
        return False

    settings = CloudSettings(
        base_url=BASE,
        token_keys=TokenCodec.generate_key(),
        redis_url=REDIS_URL,
        verify_per_minute=2,
        trusted_proxy_hops=2 if suffix else 1,
    )
    app = build_app(settings, server=make_server(), verify_key=counting_verify)
    with TestClient(app, base_url=BASE, follow_redirects=False) as c:
        client_id = register(c).json()["client_id"]
        _, challenge = pkce()
        r = c.get(
            "/authorize",
            params={
                "response_type": "code",
                "client_id": client_id,
                "redirect_uri": CALLBACK,
                "code_challenge": challenge,
                "code_challenge_method": "S256",
                "state": "s",
            },
        )
        request_token = parse_qs(urlparse(r.headers["location"]).query)["request"][0]
        for index in range(2):
            response = c.post(
                "/connect",
                headers={"X-Forwarded-For": f"198.51.100.{index}, 203.0.113.5{suffix}"},
                data={"request": request_token, "finviz_key": "wrong-key-xyz"},
            )
            assert response.status_code == 400
        limited = c.post(
            "/connect",
            headers={"X-Forwarded-For": f"198.51.100.9, 203.0.113.5{suffix}"},
            data={"request": request_token, "finviz_key": "wrong-key-xyz"},
        )
        assert limited.status_code == 429
        assert "wrong-key-xyz" not in limited.text
        assert len(calls) == 2
        # A different caller behind the proxy is unaffected.
        other = c.post(
            "/connect",
            headers={"X-Forwarded-For": f"203.0.113.6{suffix}"},
            data={"request": request_token, "finviz_key": "wrong-key-xyz"},
        )
        assert other.status_code == 400
        assert len(calls) == 3


def test_only_known_ai_callbacks_can_register(client: TestClient) -> None:
    assert register(client).status_code == 201
    assert register(client, "https://evil.example/cb").status_code == 400


def test_per_user_rate_limit(client: TestClient) -> None:
    _, tokens_a = sign_in(client, KEY_A)
    _, tokens_b = sign_in(client, KEY_B)
    for _ in range(5):
        tool_text(call_tool(client, tokens_a["access_token"], "which_key"))
    limited = call_tool(client, tokens_a["access_token"], "which_key")
    assert "Rate limit" in json.dumps(limited.json())
    # Another user is unaffected.
    assert tool_text(call_tool(client, tokens_b["access_token"], "which_key")) == KEY_B


def test_sync_tools_run_off_the_event_loop() -> None:
    server = make_server()
    offload_sync_tools(server)
    tools = {t.name: t for t in server._tool_manager.list_tools()}
    assert tools["which_key"].is_async


def test_refuses_to_start_with_an_operator_key(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("FINVIZ_API_KEY", "operator-key")
    with pytest.raises(RuntimeError, match="FINVIZ_API_KEY"):
        build_app(
            CloudSettings(
                base_url=BASE, token_keys=TokenCodec.generate_key(), redis_url=REDIS_URL
            ),
            server=make_server(),
            verify_key=fake_verify,
        )


def test_every_package_tool_runs_off_the_event_loop() -> None:
    from src.server import server as package_server

    offload_sync_tools(package_server)
    tools = package_server._tool_manager.list_tools()
    assert len(tools) >= 40
    assert all(t.is_async for t in tools)


def test_code_claim_across_instances(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FINVIZ_API_KEY", raising=False)
    settings = CloudSettings(BASE, TokenCodec.generate_key(), REDIS_URL)

    def instance() -> TestClient:
        app = build_app(settings, server=make_server(), verify_key=fake_verify)
        return TestClient(app, base_url=BASE, follow_redirects=False)

    with instance() as first, instance() as second:
        data = grant(first, KEY_A)
        bad = dict(data, code_verifier=pkce()[0])
        assert first.post("/token", data=bad).status_code == 400
        ready = Barrier(2, timeout=10)

        def exchange(c: TestClient) -> int:
            ready.wait()
            return c.post("/token", data=data).status_code

        with ThreadPoolExecutor(2) as pool:
            assert sorted(pool.map(exchange, [first, second])) == [200, 400]
        for c in (first, second):
            rejected = c.post("/token", data=data)
            assert rejected.status_code == 400
            assert rejected.json()["error"] == "invalid_grant"


def test_store_failure_denies_exchange(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FINVIZ_API_KEY", raising=False)
    settings = CloudSettings(
        BASE, TokenCodec.generate_key(), "unix:///missing/redis.sock"
    )
    app = build_app(settings, server=make_server(), verify_key=fake_verify)
    with TestClient(app, base_url=BASE, follow_redirects=False) as c:
        response = c.post("/token", data=grant(c, KEY_A))
        assert response.status_code == 400
        assert response.json()["error"] == "invalid_grant"
        assert KEY_A not in response.text


def test_hosted_instructions(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FINVIZ_API_KEY", raising=False)
    settings = CloudSettings(BASE, TokenCodec.generate_key(), REDIS_URL)
    app = build_app(settings, verify_key=fake_verify)
    with TestClient(app, base_url=BASE, follow_redirects=False) as c:
        _, tokens = sign_in(c, KEY_A)
        response = c.post(
            "/mcp",
            headers={
                "Authorization": "Bearer " + tokens["access_token"],
                "Accept": "application/json, text/event-stream",
            },
            json={
                "jsonrpc": "2.0",
                "id": 1,
                "method": "initialize",
                "params": {
                    "protocolVersion": "2025-06-18",
                    "capabilities": {},
                    "clientInfo": {"name": "test", "version": "1"},
                },
            },
        )
        instructions = response.json()["result"]["instructions"]
        assert "provided per user through OAuth" in instructions
        assert "Elite API key is missing" not in instructions
        assert KEY_A not in instructions


def test_rate_limiter_reclaims_idle_windows(monkeypatch: pytest.MonkeyPatch) -> None:
    now = [0.0]
    monkeypatch.setattr("finviz_cloud.app.time.monotonic", lambda: now[0])
    limiter = PerUserRateLimiter(calls_per_minute=5)
    for index in range(1000):
        limiter.check(f"user-{index}")
    assert len(limiter._calls) == 1000

    now[0] = 120.0
    limiter.check("new-user")
    assert set(limiter._calls) == {"new-user"}


def test_rate_limiter_preserves_active_window_and_boundaries(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    now = [0.0]
    monkeypatch.setattr("finviz_cloud.app.time.monotonic", lambda: now[0])
    limiter = PerUserRateLimiter(calls_per_minute=2)
    limiter.check("active")
    now[0] = 30.0
    limiter.check("active")
    now[0] = 60.0
    limiter.check("other")
    assert set(limiter._calls) == {"active", "other"}
    with pytest.raises(RuntimeError, match="Rate limit reached"):
        limiter.check("active")

    now[0] = 61.0
    limiter.check("active")
    assert len(limiter._calls["active"]) == 2
    assert limiter._calls["other"][0] == 60.0


def test_client_key_trust_boundary() -> None:
    def request(chain: bytes) -> Request:
        return Request(
            {
                "type": "http",
                "client": ("192.0.2.1", 1234),
                "headers": [(b"x-forwarded-for", chain)],
            }
        )

    assert _client_key(request(b"203.0.113.5"), 0) == "192.0.2.1"
    assert _client_key(request(b"203.0.113.5"), 2) == "unknown"
    assert _client_key(request(b"203.0.113.5, , 192.0.2.10"), 2) == "unknown"
    assert _client_key(request(b"2001:db8::0001, 192.0.2.10"), 2) == "2001:db8::1"
