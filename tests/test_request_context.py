"""Per-request Finviz keys for hosted deployments.

Local behaviour must not change; a hosted request's key must always win,
never fall back to the operator key, and never leak into logs or errors.
"""

import asyncio
import contextvars
import logging
from typing import Any, Optional

import pytest

from mcp.server.mcpserver.exceptions import ToolError
from src.finviz_client.base import FinvizAuthenticationError, FinvizClient
from src.request_context import (
    get_request_api_key,
    request_api_key_active,
    use_request_api_key,
)
from src.server import FinvizFastMCP
from src.utils.diagnostics import (
    RequestLogFilter,
    sanitize_diagnostics,
    sanitize_exception,
)

ENV_KEY = "env-operator-key-123"
CLIENT_KEY = "client-own-key-456"
USER_KEY = "user-a-key-789"


@pytest.fixture(autouse=True)
def _env_key(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("FINVIZ_API_KEY", ENV_KEY)


def test_no_request_key_keeps_local_behaviour() -> None:
    assert not request_api_key_active()
    assert FinvizClient(api_key=CLIENT_KEY)._require_api_key() == CLIENT_KEY
    assert FinvizClient()._require_api_key() == ENV_KEY


def test_request_key_wins_over_client_and_env_keys() -> None:
    client = FinvizClient(api_key=CLIENT_KEY)
    with use_request_api_key(USER_KEY):
        assert request_api_key_active()
        assert client._require_api_key() == USER_KEY
        assert client._effective_api_key() == USER_KEY
    assert client._require_api_key() == CLIENT_KEY


@pytest.mark.parametrize("empty", [None, "", "   "])
def test_empty_request_key_never_falls_back(empty: Optional[str]) -> None:
    client = FinvizClient(api_key=CLIENT_KEY)
    with use_request_api_key(empty):
        assert client._effective_api_key() is None
        with pytest.raises(FinvizAuthenticationError):
            client._require_api_key()


def test_ticker_params_use_request_key(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, Any] = {}

    def fake_fetch(self: FinvizClient, params: dict[str, Any]) -> Any:
        captured.update(params)
        import pandas as pd

        return pd.DataFrame()

    monkeypatch.setattr(FinvizClient, "_fetch_ticker_fundamentals", fake_fetch)
    client = FinvizClient(api_key=CLIENT_KEY)
    with use_request_api_key(USER_KEY):
        client.get_stock_fundamentals("AAPL")
    assert captured["auth"] == USER_KEY

    captured.clear()
    with use_request_api_key(""):
        client.get_multiple_stocks_fundamentals(["AAPL", "MSFT"])
    assert captured and "auth" not in captured


def test_request_key_is_redacted() -> None:
    url = f"https://elite.finviz.com/export.ashx?v=111&auth={USER_KEY}"
    with use_request_api_key(USER_KEY):
        assert USER_KEY not in sanitize_diagnostics(f"failed {USER_KEY} at {url}")
        assert USER_KEY not in sanitize_exception(RuntimeError(f"bad {USER_KEY}"))

        record = logging.LogRecord(
            "urllib3", logging.INFO, __file__, 1, "GET %s", (url,), None
        )
        RequestLogFilter().filter(record)
        assert USER_KEY not in record.getMessage()


def _make_server() -> FinvizFastMCP:
    server = FinvizFastMCP("test")

    @server.tool()
    def which_key_sync() -> str:
        return FinvizClient(api_key=CLIENT_KEY)._effective_api_key() or "<none>"

    @server.tool()
    async def which_key_async(delay: float) -> str:
        await asyncio.sleep(delay)
        return get_request_api_key() or "<none>"

    return server


def _text(result: Any) -> str:
    blocks = (
        result.content
        if hasattr(result, "content")
        else (result[0] if isinstance(result, tuple) else result)
    )
    return blocks[0].text


def test_server_without_resolver_is_unchanged() -> None:
    server = _make_server()
    result = asyncio.run(server.call_tool("which_key_sync", {}))
    assert _text(result) == CLIENT_KEY


def test_server_resolver_sets_key_and_none_means_no_key() -> None:
    server = _make_server()
    key: dict[str, Optional[str]] = {"value": USER_KEY}

    async def resolver(ctx: Any) -> Optional[str]:
        return key["value"]

    server.api_key_resolver = resolver
    assert _text(asyncio.run(server.call_tool("which_key_sync", {}))) == USER_KEY
    key["value"] = None
    assert _text(asyncio.run(server.call_tool("which_key_sync", {}))) == "<none>"
    assert not request_api_key_active()


def test_concurrent_calls_keep_their_own_keys() -> None:
    server = _make_server()
    caller: contextvars.ContextVar[str] = contextvars.ContextVar("caller")

    async def resolver(ctx: Any) -> Optional[str]:
        return caller.get()

    server.api_key_resolver = resolver

    async def call_as(user_key: str, delay: float) -> str:
        caller.set(user_key)
        result = await server.call_tool("which_key_async", {"delay": delay})
        return _text(result)

    async def main() -> list[str]:
        return await asyncio.gather(
            call_as("key-user-a", 0.05),
            call_as("key-user-b", 0.0),
            call_as("key-user-c", 0.02),
        )

    assert asyncio.run(main()) == ["key-user-a", "key-user-b", "key-user-c"]


def test_unexpected_tool_errors_are_sanitized_inside_request_context() -> None:
    server = FinvizFastMCP("test")
    secret = "request-secret-123"

    @server.tool()
    def leak() -> str:
        raise ValueError(f"provider failed with {secret}")

    @server.tool()
    def explode() -> str:
        raise RuntimeError(f"raw runtime {secret}")

    async def resolver(_ctx: Any) -> Optional[str]:
        return secret

    server.api_key_resolver = resolver
    with pytest.raises(ToolError) as leaked:
        asyncio.run(server.call_tool("leak", {}))
    assert secret not in str(leaked.value)
    assert "[REDACTED]" in str(leaked.value)

    with pytest.raises(ToolError, match="Tool execution failed") as unexpected:
        asyncio.run(server.call_tool("explode", {}))
    assert secret not in str(unexpected.value)
