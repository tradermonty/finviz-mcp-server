"""OAuth 2.1 authorization server whose tokens carry the user's Finviz key.

The flow (all handled by the MCP SDK's /authorize, /token and /register
routes plus our /connect page):

1. The AI client registers (DCR) and opens /authorize with PKCE.
2. ``authorize`` sends the browser to /connect with the request sealed.
3. The user pastes their Finviz Elite key; we check it against Finviz.
4. We redirect back with an authorization code that holds the key.
5. The SDK checks PKCE and calls ``exchange_authorization_code``; the access
   and refresh tokens we return also hold the key, encrypted.

Only spent code IDs are stored in Redis. Redirect URIs are limited to an allowlist of
known AI clients, so a code can only ever be delivered to them.
"""

from __future__ import annotations

import time
import uuid
from typing import Any, Optional
from urllib.parse import urlencode

from mcp.server.auth.provider import (
    AccessToken,
    AuthorizationCode,
    AuthorizationParams,
    OAuthAuthorizationServerProvider,
    RefreshToken,
    RegistrationError,
    TokenError,
)
from mcp.shared.auth import OAuthClientInformationFull, OAuthToken
from pydantic import AnyUrl, SecretStr
from redis.asyncio import Redis
from redis.exceptions import RedisError

from .tokens import ACCESS, CODE, PENDING, REFRESH, TokenCodec

SCOPE = "finviz"

DEFAULT_REDIRECT_URIS = (
    "https://claude.ai/api/mcp/auth_callback",
    "https://claude.com/api/mcp/auth_callback",
    "https://chatgpt.com/connector_platform_oauth_redirect",
)


class FinvizAuthorizationCode(AuthorizationCode):
    code_id: str
    finviz_key: SecretStr


class FinvizRefreshToken(RefreshToken):
    finviz_key: SecretStr


class FinvizAccessToken(AccessToken):
    finviz_key: SecretStr


class FinvizOAuthProvider(
    OAuthAuthorizationServerProvider[
        FinvizAuthorizationCode, FinvizRefreshToken, FinvizAccessToken
    ]
):
    """The SDK's authorization-server provider, with keys sealed in tokens."""

    def __init__(
        self,
        codec: TokenCodec,
        base_url: str,
        redis_url: str,
        allowed_redirect_uris: tuple[str, ...] = DEFAULT_REDIRECT_URIS,
        access_ttl: int = 3600,
        refresh_ttl: int = 30 * 24 * 3600,
        code_ttl: int = 300,
        pending_ttl: int = 900,
    ) -> None:
        self.redis_url = redis_url
        self.codec = codec
        self.base_url = base_url.rstrip("/")
        self.allowed_redirect_uris = tuple(allowed_redirect_uris)
        self.access_ttl = access_ttl
        self.refresh_ttl = refresh_ttl
        self.code_ttl = code_ttl
        self.pending_ttl = pending_ttl

    # -- clients -----------------------------------------------------------
    # Registration is stateless: any well-formed client id maps to a public
    # PKCE client that may only use the allowlisted redirect URIs.

    async def get_client(self, client_id: str) -> Optional[OAuthClientInformationFull]:
        try:
            uuid.UUID(client_id)
        except ValueError:
            return None
        return OAuthClientInformationFull(
            client_id=client_id,
            redirect_uris=[AnyUrl(u) for u in self.allowed_redirect_uris],
            token_endpoint_auth_method="none",
            grant_types=["authorization_code", "refresh_token"],
            response_types=["code"],
            scope=SCOPE,
        )

    async def register_client(self, client_info: OAuthClientInformationFull) -> None:
        requested = {str(u) for u in client_info.redirect_uris or []}
        if not requested or not requested <= set(self.allowed_redirect_uris):
            raise RegistrationError(
                error="invalid_redirect_uri",
                error_description="This server only accepts known AI client callbacks.",
            )

    # -- authorization -----------------------------------------------------

    async def authorize(
        self, client: OAuthClientInformationFull, params: AuthorizationParams
    ) -> str:
        if client.client_id is None:
            raise ValueError("client_id is required")
        pending = self.codec.seal(
            PENDING,
            {
                "client_id": client.client_id,
                "redirect_uri": str(params.redirect_uri),
                "redirect_uri_provided_explicitly": params.redirect_uri_provided_explicitly,
                "state": params.state,
                "code_challenge": params.code_challenge,
                "scopes": params.scopes or [SCOPE],
                "resource": params.resource,
            },
            self.pending_ttl,
        )
        return f"{self.base_url}/connect?{urlencode({'request': pending})}"

    def open_pending(self, request: str) -> Optional[dict[str, Any]]:
        return self.codec.open(request, PENDING)

    def issue_code(self, pending: dict[str, Any], finviz_key: str) -> str:
        payload = {k: v for k, v in pending.items() if k not in ("typ", "exp", "jti")}
        payload["finviz_key"] = finviz_key
        return self.codec.seal(CODE, payload, self.code_ttl)

    async def load_authorization_code(
        self, client: OAuthClientInformationFull, authorization_code: str
    ) -> Optional[FinvizAuthorizationCode]:
        body = self.codec.open(authorization_code, CODE)
        if body is None or body.get("client_id") != client.client_id:
            return None
        return FinvizAuthorizationCode(
            code=authorization_code,
            code_id=body["jti"],
            scopes=body["scopes"],
            expires_at=float(body["exp"]),
            client_id=body["client_id"],
            code_challenge=body["code_challenge"],
            redirect_uri=AnyUrl(body["redirect_uri"]),
            redirect_uri_provided_explicitly=body["redirect_uri_provided_explicitly"],
            resource=body.get("resource"),
            finviz_key=SecretStr(body["finviz_key"]),
        )

    async def exchange_authorization_code(
        self,
        client: OAuthClientInformationFull,
        authorization_code: FinvizAuthorizationCode,
    ) -> OAuthToken:
        # Only claim after the SDK verifies PKCE. Use the sealed ID, independent
        # of token serialization. Keep the marker past expiry for clock skew.
        if authorization_code.expires_at <= time.time():
            raise TokenError(error="invalid_grant")
        try:
            async with Redis.from_url(
                self.redis_url, socket_connect_timeout=3, socket_timeout=3
            ) as store:
                claimed = await store.set(
                    f"finviz:spent:{authorization_code.code_id}",
                    "1",
                    nx=True,
                    ex=max(1, int(authorization_code.expires_at - time.time()) + 61),
                )
        except (RedisError, OSError, ValueError):
            raise TokenError(
                error="invalid_grant",
                error_description="Cannot confirm code use. Please sign in again.",
            ) from None
        if not claimed or authorization_code.expires_at <= time.time():
            raise TokenError(error="invalid_grant")
        return self._issue_tokens(
            authorization_code.client_id,
            authorization_code.scopes,
            authorization_code.resource,
            authorization_code.finviz_key.get_secret_value(),
        )

    # -- refresh -----------------------------------------------------------

    async def load_refresh_token(
        self, client: OAuthClientInformationFull, refresh_token: str
    ) -> Optional[FinvizRefreshToken]:
        body = self.codec.open(refresh_token, REFRESH)
        if body is None or body.get("client_id") != client.client_id:
            return None
        return FinvizRefreshToken(
            token=refresh_token,
            client_id=body["client_id"],
            scopes=body["scopes"],
            expires_at=int(body["exp"]),
            resource=body.get("resource"),
            finviz_key=SecretStr(body["finviz_key"]),
        )

    async def exchange_refresh_token(
        self,
        client: OAuthClientInformationFull,
        refresh_token: FinvizRefreshToken,
        scopes: list[str],
    ) -> OAuthToken:
        if scopes and not set(scopes) <= set(refresh_token.scopes):
            raise TokenError(error="invalid_scope")
        return self._issue_tokens(
            refresh_token.client_id,
            scopes or refresh_token.scopes,
            refresh_token.resource,
            refresh_token.finviz_key.get_secret_value(),
        )

    # -- access ------------------------------------------------------------

    async def load_access_token(self, token: str) -> Optional[FinvizAccessToken]:
        body = self.codec.open(token, ACCESS)
        if body is None:
            return None
        return FinvizAccessToken(
            token=token,
            client_id=body["client_id"],
            scopes=body["scopes"],
            expires_at=int(body["exp"]),
            resource=body.get("resource"),
            finviz_key=SecretStr(body["finviz_key"]),
        )

    async def revoke_token(self, token: Any) -> None:
        # Stateless tokens cannot be revoked one by one; they expire instead
        # (access: 1 hour). Rotating FINVIZ_CLOUD_TOKEN_KEYS revokes everything.
        return None

    def _issue_tokens(
        self,
        client_id: str,
        scopes: list[str],
        resource: Optional[str],
        finviz_key: str,
    ) -> OAuthToken:
        common = {
            "client_id": client_id,
            "scopes": scopes,
            "resource": resource,
            "finviz_key": finviz_key,
            "iat": int(time.time()),
        }
        return OAuthToken(
            access_token=self.codec.seal(ACCESS, common, self.access_ttl),
            token_type="Bearer",
            expires_in=self.access_ttl,
            refresh_token=self.codec.seal(REFRESH, common, self.refresh_ttl),
            scope=" ".join(scopes),
        )
