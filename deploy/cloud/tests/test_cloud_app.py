"""End-to-end: DCR → authorize → key page → token → MCP tool call → refresh.

Finviz is never contacted: the key check is faked and the test tool only
reports which key the Finviz client would send.
"""

import asyncio
import base64
import hashlib
import json
import logging
import os
import secrets
import socket
import time
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from threading import Barrier, Thread
from typing import Any, Optional
from urllib.parse import parse_qs, urlparse

import httpx2 as httpx
import pytest
import redis as redis_sync
import uvicorn
from src.finviz_client.base import FinvizClient
from src.request_context import get_request_api_key
from src.server import FinvizFastMCP
from starlette.requests import Request
from starlette.testclient import TestClient

from finviz_cloud.app import (
    CloudSettings,
    _client_key,
    build_app,
    offload_sync_tools,
)
from finviz_cloud.provider import FinvizOAuthProvider
from finviz_cloud.store import (
    RedisStore,
    StoreUnavailableError,
    now_ms,
    user_scope,
)
from finviz_cloud.tokens import ACCESS, TokenCodec

REDIS_URL = os.getenv("TEST_REDIS_URL", "redis://localhost:6379/15")
BASE = "https://finviz.test"
CALLBACK = "https://claude.ai/api/mcp/auth_callback"
CHATGPT = "https://chatgpt.com/connector_platform_oauth_redirect"
KEY_A = "finviz-key-user-a-0001"
KEY_B = "finviz-key-user-b-0002"
VALID = {KEY_A, KEY_B}


@pytest.fixture(autouse=True)
def clean_shared_store(monkeypatch: pytest.MonkeyPatch) -> Any:
    prefix = f"test:{secrets.token_hex(12)}:"
    monkeypatch.setattr("finviz_cloud.store.KEY_PREFIX", prefix)
    yield prefix
    with redis_sync.Redis.from_url(REDIS_URL) as store:
        for key in store.scan_iter(match=prefix + "*"):
            store.delete(key)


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


def register(c: httpx.Client, redirect: str = CALLBACK) -> Any:
    return c.post(
        "/register",
        json={
            "redirect_uris": [redirect],
            "token_endpoint_auth_method": "none",
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "client_name": "ChatGPT" if redirect == CHATGPT else "Claude",
        },
    )


def grant(c: httpx.Client, finviz_key: str, callback: str = CALLBACK) -> dict[str, str]:
    client_id = register(c, callback).json()["client_id"]
    verifier, challenge = pkce()
    r = c.get(
        "/authorize",
        params={
            "response_type": "code",
            "client_id": client_id,
            "redirect_uri": callback,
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
    assert page.status_code == 200 and urlparse(callback).netloc in page.text

    r = c.post("/connect", data={"request": request_token, "finviz_key": finviz_key})
    assert r.status_code == 302, r.text
    back = urlparse(r.headers["location"])
    assert f"{back.scheme}://{back.netloc}{back.path}" == callback
    query = parse_qs(back.query)
    assert query["state"] == ["st-123"]

    return {
        "grant_type": "authorization_code",
        "code": query["code"][0],
        "redirect_uri": callback,
        "client_id": client_id,
        "code_verifier": verifier,
    }


def sign_in(
    c: httpx.Client, finviz_key: str, callback: str = CALLBACK
) -> tuple[str, dict[str, Any]]:
    data = grant(c, finviz_key, callback)
    r = c.post("/token", data=data)
    assert r.status_code == 200, r.text
    return data["client_id"], r.json()


def call_tool(
    c: httpx.Client,
    token: Optional[str],
    name: str,
    arguments: Optional[dict[str, str]] = None,
) -> Any:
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
        "params": {"name": name, "arguments": arguments or {}},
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
    token_key = TokenCodec.generate_key()
    ok_settings = CloudSettings(BASE, token_key, REDIS_URL)
    ok_app = build_app(ok_settings, server=make_server(), verify_key=fake_verify)
    with TestClient(ok_app, base_url=BASE, follow_redirects=False) as ok:
        data = grant(ok, KEY_A)

    down_settings = CloudSettings(BASE, token_key, "unix:///missing/redis.sock")
    app = build_app(down_settings, server=make_server(), verify_key=fake_verify)
    with TestClient(app, base_url=BASE, follow_redirects=False) as c:
        response = c.post("/token", data=data)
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


def test_shared_rate_limiter_window_and_boundaries(
    monkeypatch, clean_shared_store
) -> None:
    now = [1_000_000]
    monkeypatch.setattr("finviz_cloud.store.now_ms", lambda: now[0])
    store = RedisStore(REDIS_URL, window_seconds=60)

    assert asyncio.run(store.allow("call:user", 2)) is True
    assert asyncio.run(store.allow("call:user", 2)) is True
    assert asyncio.run(store.allow("call:user", 2)) is False
    # Another scope has its own window.
    assert asyncio.run(store.allow("call:other", 2)) is True

    now[0] += 60_001
    assert asyncio.run(store.allow("call:user", 2)) is True

    client = redis_sync.Redis.from_url(REDIS_URL)
    try:
        ttl = client.ttl(f"{clean_shared_store}rl:call:user")
        assert 0 < ttl <= 61
    finally:
        client.close()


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


def _settings(calls_per_minute: int = 5, **kwargs: Any) -> CloudSettings:
    return CloudSettings(
        base_url=BASE,
        token_keys=TokenCodec.generate_key(),
        redis_url=REDIS_URL,
        calls_per_minute=calls_per_minute,
        **kwargs,
    )


def test_shared_call_limit_across_instances(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("FINVIZ_API_KEY", raising=False)
    settings = _settings(calls_per_minute=2)
    first_app = build_app(settings, server=make_server(), verify_key=fake_verify)
    second_app = build_app(settings, server=make_server(), verify_key=fake_verify)
    with (
        TestClient(first_app, base_url=BASE, follow_redirects=False) as first,
        TestClient(second_app, base_url=BASE, follow_redirects=False) as second,
    ):
        _, tokens_a = sign_in(first, KEY_A)
        _, tokens_b = sign_in(second, KEY_B)
        assert (
            tool_text(call_tool(first, tokens_a["access_token"], "which_key")) == KEY_A
        )
        assert (
            tool_text(call_tool(second, tokens_a["access_token"], "which_key")) == KEY_A
        )
        limited = call_tool(first, tokens_a["access_token"], "which_key")
        assert "Rate limit" in json.dumps(limited.json())
        assert (
            tool_text(call_tool(second, tokens_b["access_token"], "which_key")) == KEY_B
        )


@pytest.mark.parametrize("hops, suffix", [(1, ""), (2, ", 192.0.2.10")])
def test_shared_verify_limit_across_instances(
    monkeypatch: pytest.MonkeyPatch,
    hops: int,
    suffix: str,
) -> None:
    monkeypatch.delenv("FINVIZ_API_KEY", raising=False)
    calls: list[str] = []

    async def counting_verify(key: str) -> bool:
        calls.append(key)
        return False

    settings = _settings(verify_per_minute=2, trusted_proxy_hops=hops)
    first_app = build_app(settings, server=make_server(), verify_key=counting_verify)
    second_app = build_app(settings, server=make_server(), verify_key=counting_verify)
    with (
        TestClient(first_app, base_url=BASE, follow_redirects=False) as first,
        TestClient(second_app, base_url=BASE, follow_redirects=False) as second,
    ):
        client_id = register(first).json()["client_id"]
        _, challenge = pkce()
        r = first.get(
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
        headers = {"X-Forwarded-For": "203.0.113.5" + suffix}
        payload = {"request": request_token, "finviz_key": "wrong-key-xyz"}
        assert first.post("/connect", headers=headers, data=payload).status_code == 400
        assert second.post("/connect", headers=headers, data=payload).status_code == 400
        limited = second.post(
            "/connect",
            headers={"X-Forwarded-For": "192.0.2.99, 203.0.113.5" + suffix},
            data=payload,
        )
        assert limited.status_code == 429
        assert len(calls) == 2
        other = first.post(
            "/connect",
            headers={"X-Forwarded-For": "203.0.113.6" + suffix},
            data=payload,
        )
        assert other.status_code == 400
        assert len(calls) == 3


def test_revoke_session_is_shared_across_instances(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("FINVIZ_API_KEY", raising=False)
    settings = _settings()
    first_app = build_app(settings, server=make_server(), verify_key=fake_verify)
    second_app = build_app(settings, server=make_server(), verify_key=fake_verify)
    with (
        TestClient(first_app, base_url=BASE, follow_redirects=False) as first,
        TestClient(second_app, base_url=BASE, follow_redirects=False) as second,
    ):
        client_id, tokens = sign_in(first, KEY_A)
        other_client_id, other_tokens = sign_in(second, KEY_B)
        response = second.post(
            "/revoke",
            data={"token": tokens["access_token"], "client_id": client_id},
        )
        assert response.status_code == 200
        assert call_tool(first, tokens["access_token"], "which_key").status_code == 401
        rejected = first.post(
            "/token",
            data={
                "grant_type": "refresh_token",
                "refresh_token": tokens["refresh_token"],
                "client_id": client_id,
            },
        )
        assert rejected.status_code == 400
        assert rejected.json()["error"] == "invalid_grant"
        # Another user's session is unaffected.
        assert (
            tool_text(call_tool(second, other_tokens["access_token"], "which_key"))
            == KEY_B
        )

        # Revoking with the refresh token also kills the access token pair.
        response = first.post(
            "/revoke",
            data={"token": other_tokens["refresh_token"], "client_id": other_client_id},
        )
        assert response.status_code == 200
        assert (
            call_tool(second, other_tokens["access_token"], "which_key").status_code
            == 401
        )


def test_scoped_revocation_user_and_token_jti(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("FINVIZ_API_KEY", raising=False)
    settings = _settings()
    app = build_app(settings, server=make_server(), verify_key=fake_verify)
    provider = app.state.oauth_provider
    with TestClient(app, base_url=BASE, follow_redirects=False) as c:
        _, tokens_a1 = sign_in(c, KEY_A)
        _, tokens_b = sign_in(c, KEY_B)
        jti = provider.codec.open(tokens_a1["access_token"], ACCESS)["jti"]
        asyncio.run(provider.revoke_jti(jti, 60))
        assert call_tool(c, tokens_a1["access_token"], "which_key").status_code == 401
        assert tool_text(call_tool(c, tokens_b["access_token"], "which_key")) == KEY_B

        _, tokens_a2 = sign_in(c, KEY_A)
        asyncio.run(provider.revoke_user_key(KEY_A))
        time.sleep(0.01)
        assert call_tool(c, tokens_a2["access_token"], "which_key").status_code == 401
        rejected = c.post(
            "/token",
            data={
                "grant_type": "refresh_token",
                "refresh_token": tokens_a2["refresh_token"],
                "client_id": provider.codec.open(tokens_a2["refresh_token"], "refresh")[
                    "client_id"
                ],
            },
        )
        assert rejected.status_code == 400

        # A new sign-in after the revocation timestamp works.
        _, tokens_a3 = sign_in(c, KEY_A)
        assert tool_text(call_tool(c, tokens_a3["access_token"], "which_key")) == KEY_A


def test_redis_never_stores_raw_keys_or_tokens(
    clean_shared_store: str,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("FINVIZ_API_KEY", raising=False)
    settings = _settings(calls_per_minute=2)
    app = build_app(settings, server=make_server(), verify_key=fake_verify)
    with TestClient(app, base_url=BASE, follow_redirects=False) as c:
        client_id, tokens = sign_in(c, KEY_A)
        tool_text(call_tool(c, tokens["access_token"], "which_key"))
        c.post(
            "/revoke",
            data={"token": tokens["access_token"], "client_id": client_id},
        )
    store = redis_sync.Redis.from_url(REDIS_URL, decode_responses=True)
    try:
        keys = list(store.scan_iter(match=clean_shared_store + "*"))
        assert any(
            k == f"{clean_shared_store}rl:call:{user_scope(KEY_A)}" for k in keys
        )
        assert any(k.startswith(f"{clean_shared_store}revoked:sid:") for k in keys)
        for key in keys:
            assert KEY_A not in key and KEY_B not in key
            kind = store.type(key)
            if kind == "string":
                value = store.get(key) or ""
                assert KEY_A not in value
                assert tokens["access_token"] not in value
                assert tokens["refresh_token"] not in value
            elif kind == "zset":
                assert all(KEY_A not in member for member in store.zrange(key, 0, -1))
    finally:
        store.close()


def test_store_outage_fails_closed_for_limits_and_revocation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("FINVIZ_API_KEY", raising=False)
    down = "unix:///missing/redis.sock"
    store = RedisStore(down)
    with pytest.raises(StoreUnavailableError):
        asyncio.run(store.allow("call:user", 1))
    with pytest.raises(StoreUnavailableError):
        asyncio.run(
            store.is_token_revoked(
                jti="jti-1", sid="sid-1", user_hash=user_scope(KEY_A), iat_ms=0
            )
        )

    codec = TokenCodec.from_csv(TokenCodec.generate_key())
    provider = FinvizOAuthProvider(codec, BASE, down)
    token = codec.seal(
        ACCESS,
        {
            "client_id": "client-1",
            "scopes": ["finviz"],
            "finviz_key": KEY_A,
            "iat": int(time.time()),
            "iat_ms": now_ms(),
            "sid": "sid-1",
        },
        3600,
    )
    assert asyncio.run(provider.load_access_token(token)) is None

    settings = CloudSettings(BASE, settings_key := TokenCodec.generate_key(), down)
    app = build_app(settings, server=make_server(), verify_key=fake_verify)
    settings_codec = TokenCodec.from_csv(settings_key)
    sealed = settings_codec.seal(
        ACCESS,
        {
            "client_id": "client-1",
            "scopes": ["finviz"],
            "finviz_key": KEY_A,
            "iat": int(time.time()),
            "iat_ms": now_ms(),
            "sid": "sid-1",
        },
        3600,
    )
    with TestClient(app, base_url=BASE, follow_redirects=False) as c:
        response = call_tool(c, sealed, "which_key")
        assert response.status_code == 401
        assert KEY_A not in response.text


def test_key_rotation_preserves_revocation_state() -> None:
    old_key = TokenCodec.generate_key()
    new_key = TokenCodec.generate_key()
    payload = {
        "client_id": "client-1",
        "scopes": ["finviz"],
        "finviz_key": KEY_A,
        "iat": int(time.time()),
        "iat_ms": now_ms(),
        "sid": "sid-rot",
    }
    old_token = TokenCodec.from_csv(old_key).seal(ACCESS, payload, 3600)
    old_provider = FinvizOAuthProvider(TokenCodec.from_csv(old_key), BASE, REDIS_URL)
    assert asyncio.run(old_provider.load_access_token(old_token)) is not None
    asyncio.run(old_provider.revoke_session("sid-rot"))

    rotated = FinvizOAuthProvider(
        TokenCodec.from_csv(f"{new_key},{old_key}"), BASE, REDIS_URL
    )
    assert asyncio.run(rotated.load_access_token(old_token)) is None

    fresh_token = TokenCodec.from_csv(new_key).seal(
        ACCESS, {**payload, "sid": "sid-new"}, 3600
    )
    assert asyncio.run(rotated.load_access_token(fresh_token)) is not None

    new_only = FinvizOAuthProvider(TokenCodec.from_csv(new_key), BASE, REDIS_URL)
    assert asyncio.run(new_only.load_access_token(old_token)) is None


@pytest.mark.parametrize("operation", ["is_token_revoked", "revoke_session"])
def test_revoke_outage_requires_retry(monkeypatch, operation):
    monkeypatch.delenv("FINVIZ_API_KEY", raising=False)
    app = build_app(_settings(), server=make_server(), verify_key=fake_verify)

    async def unavailable(*args, **kwargs):
        raise StoreUnavailableError()

    with TestClient(app, base_url=BASE, follow_redirects=False) as c:
        client_id, tokens = sign_in(c, KEY_A)
        data = {"client_id": client_id, "token": tokens["access_token"]}
        with monkeypatch.context() as patch:
            patch.setattr(app.state.oauth_provider.store, operation, unavailable)
            assert c.post("/revoke", data=data).status_code == 503
        assert c.post("/revoke", data=data).status_code == 200
        assert call_tool(c, tokens["access_token"], "which_key").status_code == 401


def test_refresh_preserves_session_and_user_cutoff(monkeypatch):
    monkeypatch.delenv("FINVIZ_API_KEY", raising=False)
    app = build_app(_settings(), server=make_server(), verify_key=fake_verify)
    provider = app.state.oauth_provider
    with TestClient(app, base_url=BASE, follow_redirects=False) as c:
        client_id, tokens = sign_in(c, KEY_A)
        original = provider.codec.open(tokens["access_token"], ACCESS)
        time.sleep(0.01)
        response = c.post(
            "/token",
            data={
                "grant_type": "refresh_token",
                "refresh_token": tokens["refresh_token"],
                "client_id": client_id,
            },
        )
        assert response.status_code == 200
        renewed = response.json()["access_token"]
        current = provider.codec.open(renewed, ACCESS)
        assert current["sid"] == original["sid"]
        assert current["iat_ms"] == original["iat_ms"]
        assert current["jti"] != original["jti"]
        asyncio.run(provider.revoke_session(original["sid"]))
        assert call_tool(c, renewed, "which_key").status_code == 401


@contextmanager
def loopback_client(app):
    """Real HTTP on a random loopback port, with the configured public Host."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        config = uvicorn.Config(
            app, proxy_headers=False, access_log=False, log_config=None, ws="none"
        )
        server = uvicorn.Server(config)
        thread = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
        thread.start()
        try:
            deadline = time.monotonic() + 10
            while not server.started:
                assert thread.is_alive() and time.monotonic() < deadline
                time.sleep(0.01)
            with httpx.Client(
                base_url=f"http://127.0.0.1:{port}",
                headers={"Host": urlparse(BASE).netloc},
                follow_redirects=False,
                trust_env=False,
            ) as client:
                yield client
        finally:
            server.should_exit = True
            thread.join(timeout=10)
            assert not thread.is_alive()


def test_loopback_client_lifecycle(monkeypatch, caplog):
    """Exercise both callback profiles without contacting either AI service."""
    monkeypatch.delenv("FINVIZ_API_KEY", raising=False)
    labels = {KEY_A: "Fixture Alpha", KEY_B: "Fixture Beta"}
    calls = []

    def fundamentals(self, ticker, data_fields=None):
        assert ticker == "AAPL"
        label = labels[self._effective_api_key()]
        calls.append(label)
        return {"company": label}

    monkeypatch.setattr(FinvizClient, "get_stock_fundamentals", fundamentals)
    settings = _settings(access_ttl=4, calls_per_minute=10)
    app = build_app(settings)

    def company(client, token):
        return tool_text(
            call_tool(client, token, "get_stock_fundamentals", {"ticker": "AAPL"})
        )

    with loopback_client(app) as c:
        metadata = c.get("/.well-known/oauth-authorization-server").json()
        for field, path in (
            ("authorization_endpoint", "/authorize"),
            ("token_endpoint", "/token"),
            ("revocation_endpoint", "/revoke"),
            ("registration_endpoint", "/register"),
        ):
            assert metadata[field] == BASE + path
        profiles = [(CALLBACK, KEY_A), (CHATGPT, KEY_B)]
        sessions = [sign_in(c, key, uri) for uri, key in profiles]
        with ThreadPoolExecutor(2) as pool:
            results = list(
                pool.map(lambda pair: company(c, pair[1]["access_token"]), sessions)
            )
        for index, result in enumerate(results):
            assert labels[profiles[index][1]] in result
            assert labels[profiles[1 - index][1]] not in result
            assert KEY_A not in result and KEY_B not in result

        before = len(calls)
        for _, tokens in sessions:
            url = tool_text(
                call_tool(
                    c,
                    tokens["access_token"],
                    "build_finviz_screener_url",
                    {"filters": "geo_usa"},
                )
            )
            assert url.startswith("https://finviz.com/screener/stocks?")
            assert parse_qs(urlparse(url).query)["f"] == ["geo_usa"]
        assert len(calls) == before

        # Wait for real expiry once for both clients.
        time.sleep(settings.access_ttl + 0.1)
        for (uri, key), (client_id, tokens) in zip(profiles, sessions):
            assert (
                call_tool(
                    c, tokens["access_token"], "get_stock_fundamentals"
                ).status_code
                == 401
            )
            refresh = {
                "grant_type": "refresh_token",
                "client_id": client_id,
                "refresh_token": tokens["refresh_token"],
            }
            response = c.post("/token", data=refresh)
            assert response.status_code == 200
            fresh = response.json()
            assert labels[key] in company(c, fresh["access_token"])
            revoke = {"client_id": client_id, "token": fresh["refresh_token"]}
            assert c.post("/revoke", data=revoke).status_code == 200
            assert (
                call_tool(
                    c, fresh["access_token"], "get_stock_fundamentals"
                ).status_code
                == 401
            )
            assert c.post("/token", data=refresh).json()["error"] == "invalid_grant"
            _, new = sign_in(c, key, uri)
            assert labels[key] in company(c, new["access_token"])
    assert KEY_A not in caplog.text and KEY_B not in caplog.text


def test_redis_recovery_in_same_app(monkeypatch):
    """Reconnect to the same store without restarting the OAuth service."""
    monkeypatch.delenv("FINVIZ_API_KEY", raising=False)
    verified = []

    async def verify(key):
        verified.append(key in VALID)
        return key in VALID

    app = build_app(_settings(), server=make_server(), verify_key=verify)
    with TestClient(app, base_url=BASE, follow_redirects=False) as c:
        client_id, tokens = sign_in(c, KEY_A)
        refresh = {
            "grant_type": "refresh_token",
            "client_id": client_id,
            "refresh_token": tokens["refresh_token"],
        }
        pending_code = grant(c, KEY_B, CHATGPT)
        _, challenge = pkce()
        response = c.get(
            "/authorize",
            params={
                "response_type": "code",
                "client_id": client_id,
                "redirect_uri": CALLBACK,
                "code_challenge": challenge,
                "code_challenge_method": "S256",
            },
        )
        pending = parse_qs(urlparse(response.headers["location"]).query)["request"][0]
        form = {"request": pending, "finviz_key": KEY_A}
        down = RedisStore("unix:///missing/redis.sock")
        offline_client = down._client
        with monkeypatch.context() as patch:
            patch.setattr(RedisStore, "_client", lambda self: offline_client())
            assert c.post("/connect", data=form).status_code == 503
            assert verified == [True, True]
            for payload in (refresh, pending_code):
                rejected = c.post("/token", data=payload)
                assert rejected.status_code == 400
                assert rejected.json()["error"] == "invalid_grant"
            assert call_tool(c, tokens["access_token"], "which_key").status_code == 401
        assert c.post("/connect", data=form).status_code == 302
        assert verified == [True, True, True]
        for payload, expected in ((refresh, KEY_A), (pending_code, KEY_B)):
            recovered = c.post("/token", data=payload)
            assert recovered.status_code == 200
            assert (
                tool_text(call_tool(c, recovered.json()["access_token"], "which_key"))
                == expected
            )
        assert c.post("/token", data=pending_code).status_code == 400


def test_rotation_and_configuration_rollback(monkeypatch):
    """Keep both keys readable while changing the primary, then retire the old key."""
    monkeypatch.delenv("FINVIZ_API_KEY", raising=False)
    old, new = TokenCodec.generate_key(), TokenCodec.generate_key()

    def instance(keys):
        app = build_app(
            CloudSettings(BASE, keys, REDIS_URL),
            server=make_server(),
            verify_key=fake_verify,
        )
        return TestClient(app, base_url=BASE, follow_redirects=False)

    with instance(old) as first:
        old_code = grant(first, KEY_A)
        original = first.post("/token", data=old_code).json()["access_token"]
        client_id, other = sign_in(first, KEY_B, CHATGPT)
        revoked = other["access_token"]
        assert (
            first.post(
                "/revoke", data={"client_id": client_id, "token": revoked}
            ).status_code
            == 200
        )

    with instance(f"{new},{old}") as rotated:
        _, issued = sign_in(rotated, KEY_B, CHATGPT)
        current = issued["access_token"]
        assert TokenCodec.from_csv(new).open(current, ACCESS) is not None
        assert tool_text(call_tool(rotated, original, "which_key")) == KEY_A
        assert call_tool(rotated, revoked, "which_key").status_code == 401

    with instance(f"{old},{new}") as rollback:
        assert tool_text(call_tool(rollback, original, "which_key")) == KEY_A
        assert tool_text(call_tool(rollback, current, "which_key")) == KEY_B
        assert call_tool(rollback, revoked, "which_key").status_code == 401
        assert rollback.post("/token", data=old_code).json()["error"] == "invalid_grant"

    with instance(new) as retired:
        assert call_tool(retired, original, "which_key").status_code == 401
        assert tool_text(call_tool(retired, current, "which_key")) == KEY_B
