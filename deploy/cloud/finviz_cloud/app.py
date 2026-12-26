"""Hosted, multi-user Finviz MCP server (Streamable HTTP + OAuth).

Reuses every tool from the PyPI package unchanged. Each caller signs in by
pasting their own Finviz Elite key once; the key then travels only inside
their encrypted OAuth tokens and is used for the duration of one tool call.

Environment:
  FINVIZ_CLOUD_BASE_URL          public https origin, e.g. https://finviz.example.com
  FINVIZ_CLOUD_TOKEN_KEYS        comma-separated Fernet keys (Secret Manager)
  FINVIZ_CLOUD_REDIS_URL         shared Redis for spent code IDs
  FINVIZ_CLOUD_REDIRECT_URIS     optional comma-separated callback allowlist
  FINVIZ_CLOUD_CALLS_PER_MINUTE  optional per-user tool-call limit (default 30)
  FINVIZ_CLOUD_VERIFY_PER_MINUTE optional per-IP key-verification limit (default 10)
  FINVIZ_CLOUD_TRUSTED_PROXY_HOPS  trusted X-Forwarded-For entries (default 0)
  FINVIZ_CLOUD_ACCESS_TTL        optional access-token lifetime in seconds
  FINVIZ_CLOUD_REFRESH_TTL       optional refresh-token lifetime in seconds
"""

from __future__ import annotations

import functools
import html
import ipaddress
import logging
import os
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable, Optional, cast
from urllib.parse import urlparse

import anyio
from mcp.server.auth.provider import construct_redirect_uri
from mcp.server.auth.settings import (
    AuthSettings,
    ClientRegistrationOptions,
    RevocationOptions,
)
from mcp.server.transport_security import TransportSecuritySettings
from pydantic import AnyHttpUrl
from src.finviz_client.base import FinvizAuthenticationError, FinvizClient
from src.request_context import use_request_api_key
from src.server import FinvizFastMCP
from src.server import server as finviz_server
from src.server_instructions import server_instructions
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse, Response
from starlette.types import ASGIApp, Receive, Scope, Send

from .provider import (
    DEFAULT_REDIRECT_URIS,
    SCOPE,
    FinvizAccessToken,
    FinvizOAuthProvider,
    revocation_request,
)
from .store import (
    RateLimitExceededError,
    RedisStore,
    StoreUnavailableError,
    client_scope,
    user_scope,
)
from .tokens import TokenCodec

logger = logging.getLogger(__name__)

KeyVerifier = Callable[[str], Awaitable[bool]]


class RevocationMiddleware:
    """Distinguish store outages from unknown tokens at the SDK revoke endpoint."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] != "http"
            or scope["path"].rstrip("/").split("/")[-1] != "revoke"
        ):
            await self.app(scope, receive, send)
            return
        marker = revocation_request.set(True)
        try:
            await self.app(scope, receive, send)
        except StoreUnavailableError:
            logger.warning("Revocation store unavailable during revoke")
            response = Response(
                status_code=503,
                headers={"Cache-Control": "no-store", "Retry-After": "5"},
            )
            await response(scope, receive, send)
        finally:
            revocation_request.reset(marker)


@dataclass(frozen=True)
class CloudSettings:
    base_url: str
    token_keys: str = field(repr=False)
    redis_url: str = field(repr=False)
    redirect_uris: tuple[str, ...] = DEFAULT_REDIRECT_URIS
    calls_per_minute: int = 30
    verify_per_minute: int = 10
    trusted_proxy_hops: int = 0
    access_ttl: int = 3600
    refresh_ttl: int = 30 * 24 * 3600

    @classmethod
    def from_env(cls) -> "CloudSettings":
        def required(name: str) -> str:
            value = os.getenv(name, "").strip()
            if not value:
                raise RuntimeError(f"{name} is required")
            return value

        uris = os.getenv("FINVIZ_CLOUD_REDIRECT_URIS", "").strip()
        return cls(
            base_url=required("FINVIZ_CLOUD_BASE_URL").rstrip("/"),
            redis_url=required("FINVIZ_CLOUD_REDIS_URL"),
            token_keys=required("FINVIZ_CLOUD_TOKEN_KEYS"),
            redirect_uris=(
                tuple(u.strip() for u in uris.split(",") if u.strip())
                if uris
                else DEFAULT_REDIRECT_URIS
            ),
            calls_per_minute=int(os.getenv("FINVIZ_CLOUD_CALLS_PER_MINUTE", "30")),
            verify_per_minute=int(os.getenv("FINVIZ_CLOUD_VERIFY_PER_MINUTE", "10")),
            trusted_proxy_hops=int(os.getenv("FINVIZ_CLOUD_TRUSTED_PROXY_HOPS", "0")),
            access_ttl=int(os.getenv("FINVIZ_CLOUD_ACCESS_TTL", "3600")),
            refresh_ttl=int(os.getenv("FINVIZ_CLOUD_REFRESH_TTL", str(30 * 24 * 3600))),
        )


async def verify_with_finviz(finviz_key: str) -> bool:
    """True if Finviz accepts the key (same check as the ChatGPT setup page)."""

    def check() -> bool:
        with use_request_api_key(finviz_key):
            try:
                return bool(FinvizClient().get_stock_fundamentals("AAPL"))
            except FinvizAuthenticationError:
                return False

    return await anyio.to_thread.run_sync(check)


def _client_key(request: Request, trusted_hops: int) -> str:
    """Use the peer unless ingress guarantees a fixed trusted suffix."""
    if not trusted_hops:
        return request.client.host if request.client else "unknown"
    forwarded = ",".join(request.headers.getlist("x-forwarded-for"))
    entries = forwarded.split(",")
    if len(entries) < trusted_hops:
        return "unknown"
    try:
        # Keep empty positions. Never shift into a caller-controlled prefix.
        suffix = [item.strip() for item in entries[-trusted_hops:]]
        if any("%" in item for item in suffix):
            return "unknown"
        addresses = [ipaddress.ip_address(item) for item in suffix]
        return str(addresses[0])
    except ValueError:
        return "unknown"


def offload_sync_tools(server: FinvizFastMCP) -> None:
    """Run the package's blocking tools in worker threads.

    The tools use ``requests`` and ``time.sleep``; run inline they would block
    every other user's call. anyio copies the context into the thread, so the
    per-request key travels with the call.
    """
    for tool in server._tool_manager.list_tools():
        if tool.is_async:
            continue
        sync_fn = tool.fn

        async def run_in_thread(_fn: Any = sync_fn, **kwargs: Any) -> Any:
            return await anyio.to_thread.run_sync(functools.partial(_fn, **kwargs))

        tool.fn = run_in_thread
        tool.is_async = True


def _connect_page(request_token: str, destination: str, error: str = "") -> str:
    error_html = f'<p class="err">{html.escape(error)}</p>' if error else ""
    return f"""<!DOCTYPE html>
<html lang="ja"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>Finviz MCP – connect</title>
<style>
body{{font:16px/1.6 system-ui,sans-serif;max-width:520px;margin:48px auto;padding:0 16px;color:#111}}
input{{width:100%;font-size:16px;padding:10px;box-sizing:border-box}}
button{{margin-top:12px;font-size:16px;padding:10px 18px}}
.err{{color:#b00020}} small{{color:#555}}
</style></head><body>
<h1>Finviz MCP</h1>
<p>Finviz Elite の API キーを入力してください。<br>
Enter your Finviz Elite API key.</p>
<p><small>接続先 / Returning to: <b>{html.escape(destination)}</b></small></p>
{error_html}
<form method="post" action="/connect" autocomplete="off">
<input type="hidden" name="request" value="{html.escape(request_token)}">
<input type="password" name="finviz_key" required placeholder="API key"
 autocomplete="off" spellcheck="false">
<button type="submit">確認して接続 / Verify and connect</button>
</form>
<p><small>キーは暗号化したトークンの中にだけ入り、サーバーには保存されません。
チャットにキーを貼らないでください。<br>
The key is kept only inside your encrypted token; this server does not store
it. Never paste it into a chat.</small></p>
</body></html>"""


def _hosted_server(
    source: FinvizFastMCP,
    *,
    auth: AuthSettings,
    provider: FinvizOAuthProvider,
    instructions: str,
) -> FinvizFastMCP:
    """Clone the package server with 2.x constructor auth and shared registries."""
    server = FinvizFastMCP(
        getattr(source, "name", "Finviz MCP Server"),
        title=getattr(source, "title", None),
        description=getattr(source, "description", None),
        version=getattr(source, "version", ""),
        instructions=instructions,
        auth=auth,
        auth_server_provider=provider,
    )
    server._tool_manager = source._tool_manager
    server._prompt_manager = source._prompt_manager
    return server


def build_app(
    settings: CloudSettings,
    server: FinvizFastMCP = finviz_server,
    verify_key: KeyVerifier = verify_with_finviz,
) -> Starlette:
    if os.getenv("FINVIZ_API_KEY"):
        raise RuntimeError(
            "Unset FINVIZ_API_KEY: the hosted server must only use callers' keys."
        )

    codec = TokenCodec.from_csv(settings.token_keys)
    provider = FinvizOAuthProvider(
        codec,
        settings.base_url,
        settings.redis_url,
        settings.redirect_uris,
        access_ttl=settings.access_ttl,
        refresh_ttl=settings.refresh_ttl,
    )
    if settings.trusted_proxy_hops < 0 or settings.verify_per_minute <= 0:
        raise ValueError("Invalid proxy hop count or verification limit")
    store = RedisStore(settings.redis_url)
    host = urlparse(settings.base_url).netloc

    auth_settings = AuthSettings(
        issuer_url=AnyHttpUrl(settings.base_url),
        resource_server_url=AnyHttpUrl(f"{settings.base_url}/mcp"),
        validate_token_resource=False,  # tokens are sealed for this server only
        client_registration_options=ClientRegistrationOptions(
            enabled=True, valid_scopes=[SCOPE], default_scopes=[SCOPE]
        ),
        revocation_options=RevocationOptions(enabled=True),
        required_scopes=[SCOPE],
    )
    server = _hosted_server(
        server,
        auth=auth_settings,
        provider=provider,
        instructions=server_instructions(hosted=True),
    )
    transport_security = TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=[host],
        allowed_origins=[settings.base_url],
    )

    async def resolve_key(ctx: Any) -> Optional[str]:
        request = getattr(ctx.request_context, "request", None)
        token = getattr(getattr(request, "user", None), "access_token", None)
        if not isinstance(token, FinvizAccessToken):
            return None
        key = token.finviz_key.get_secret_value()
        try:
            allowed = await store.allow(
                f"call:{user_scope(key)}", settings.calls_per_minute
            )
        except StoreUnavailableError:
            raise RuntimeError(
                "Rate limit service is unavailable; try again in a minute."
            ) from None
        if not allowed:
            raise RateLimitExceededError(
                "Rate limit reached for this Finviz key; try again in a minute."
            )
        return key

    server.api_key_resolver = resolve_key
    offload_sync_tools(server)

    @server.custom_route(  # type: ignore[untyped-decorator]
        "/connect", methods=["GET", "POST"]
    )
    async def connect(request: Request) -> Response:
        if request.method == "GET":
            token = request.query_params.get("request", "")
            fields: dict[str, Any] = {}
        else:
            form = await request.form()
            token = str(form.get("request", ""))
            fields = {"finviz_key": str(form.get("finviz_key", "")).strip()}

        pending = provider.open_pending(token)
        if pending is None:
            return HTMLResponse(
                "<p>This sign-in link has expired. Start again from your AI app.</p>",
                status_code=400,
            )
        destination = urlparse(pending["redirect_uri"]).netloc
        if request.method == "GET":
            return HTMLResponse(_connect_page(token, destination))

        client_host = _client_key(request, settings.trusted_proxy_hops)
        try:
            allowed = await store.allow(
                f"verify:{client_scope(client_host)}", settings.verify_per_minute
            )
        except StoreUnavailableError:
            return HTMLResponse(
                _connect_page(
                    token,
                    destination,
                    "Rate limit service is unavailable; try again in a minute.",
                ),
                status_code=503,
            )
        if not allowed:
            return HTMLResponse(
                _connect_page(
                    token,
                    destination,
                    "Rate limit reached for key verification; try again in a minute.",
                ),
                status_code=429,
            )

        finviz_key = fields["finviz_key"]
        try:
            ok = bool(finviz_key) and await verify_key(finviz_key)
        except Exception:  # never echo the key or the raw error
            logger.warning("Finviz key check could not reach Finviz")
            return HTMLResponse(
                _connect_page(
                    token,
                    destination,
                    "Finviz に接続できませんでした。少し待って再試行してください。",
                ),
                status_code=502,
            )
        if not ok:
            return HTMLResponse(
                _connect_page(
                    token,
                    destination,
                    "キーを確認できませんでした（Finviz Elite のキーか確認してください）。",
                ),
                status_code=400,
            )
        code = provider.issue_code(pending, finviz_key)
        redirect = construct_redirect_uri(
            pending["redirect_uri"], code=code, state=pending.get("state")
        )
        return RedirectResponse(redirect, status_code=302)

    @server.custom_route("/healthz", methods=["GET"])  # type: ignore[untyped-decorator]
    async def healthz(request: Request) -> Response:
        return JSONResponse({"ok": True})

    app = cast(
        Starlette,
        server.streamable_http_app(
            stateless_http=True,
            json_response=True,
            transport_security=transport_security,
            host=host,
        ),
    )
    app.add_middleware(RevocationMiddleware)
    app.state.oauth_provider = provider
    return app


def create_app() -> Starlette:
    """Entry point for ``uvicorn --factory finviz_cloud.app:create_app``."""
    return build_app(CloudSettings.from_env())
