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

import logging
import math
import secrets
import time
import uuid
from contextvars import ContextVar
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

from .store import RedisStore, StoreUnavailableError, now_ms, user_scope
from .tokens import ACCESS, CODE, PENDING, REFRESH, TokenCodec

SCOPE = "finviz"
revocation_request: ContextVar[bool] = ContextVar("revocation_request", default=False)

logger = logging.getLogger(__name__)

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
    jti: Optional[str] = None
    sid: Optional[str] = None
    iat: Optional[int] = None
    iat_ms: Optional[int] = None


class FinvizAccessToken(AccessToken):
    finviz_key: SecretStr
    jti: Optional[str] = None
    sid: Optional[str] = None
    iat: Optional[int] = None
    iat_ms: Optional[int] = None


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
        self.store = RedisStore(redis_url)
        self.codec = codec
        self.base_url = base_url.rstrip("/")
        self.allowed_redirect_uris = tuple(allowed_redirect_uris)
        self.access_ttl = access_ttl
        self.refresh_ttl = refresh_ttl
        self.revocation_ttl = max(access_ttl, refresh_ttl)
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
        ttl = max(1, int(authorization_code.expires_at - time.time()) + 61)
        try:
            claimed = await self.store.claim_code(authorization_code.code_id, ttl)
        except StoreUnavailableError:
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
        model = FinvizRefreshToken(
            token=refresh_token,
            client_id=body["client_id"],
            scopes=body["scopes"],
            expires_at=int(body["exp"]),
            resource=body.get("resource"),
            finviz_key=SecretStr(body["finviz_key"]),
            jti=body.get("jti"),
            sid=body.get("sid"),
            iat=body.get("iat"),
            iat_ms=body.get("iat_ms"),
        )
        if await self._is_revoked(model):
            return None
        return model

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
            sid=refresh_token.sid,
            signed_in_ms=refresh_token.iat_ms or (refresh_token.iat or 0) * 1000,
        )

    # -- access ------------------------------------------------------------

    async def load_access_token(self, token: str) -> Optional[FinvizAccessToken]:
        body = self.codec.open(token, ACCESS)
        if body is None:
            return None
        model = FinvizAccessToken(
            token=token,
            client_id=body["client_id"],
            scopes=body["scopes"],
            expires_at=int(body["exp"]),
            resource=body.get("resource"),
            finviz_key=SecretStr(body["finviz_key"]),
            jti=body.get("jti"),
            sid=body.get("sid"),
            iat=body.get("iat"),
            iat_ms=body.get("iat_ms"),
        )
        if await self._is_revoked(model):
            return None
        return model

    async def _is_revoked(self, token: FinvizAccessToken | FinvizRefreshToken) -> bool:
        key = token.finviz_key.get_secret_value()
        iat_ms = token.iat_ms
        if iat_ms is None:
            iat_ms = int(token.iat or 0) * 1000
        try:
            revoked = await self.store.is_token_revoked(
                jti=token.jti,
                sid=token.sid,
                user_hash=user_scope(key),
                iat_ms=iat_ms,
            )
        except StoreUnavailableError:
            if revocation_request.get():
                # The SDK treats a missing token as a successful revocation.
                raise
            logger.warning("Revocation store unavailable; refusing token")
            return True
        return revoked

    async def revoke_token(self, token: Any) -> None:
        """Revoke a token and its session pair for the longer token lifetime.

        The MCP SDK calls this from ``/revoke``. Tokens issued together share a
        ``sid``, so either token revokes both. Legacy tokens without ``sid``
        fall back to revoking their own ``jti`` until expiry.
        """
        sid = getattr(token, "sid", None)
        if sid:
            await self.revoke_session(sid)
            return
        jti = getattr(token, "jti", None)
        expires_at = getattr(token, "expires_at", None)
        if jti and expires_at:
            await self.store.revoke_jti(
                jti, max(1, math.ceil(expires_at - time.time()))
            )

    async def revoke_session(self, sid: str) -> None:
        """Operator: revoke one sign-in session (access + refresh tokens)."""
        await self.store.revoke_session(sid, self.revocation_ttl)

    async def revoke_user_key(self, finviz_key: str) -> None:
        """Operator: revoke every token issued for this Finviz key so far."""
        await self.store.revoke_user(
            user_scope(finviz_key), now_ms(), self.revocation_ttl
        )

    async def revoke_jti(self, jti: str, ttl_seconds: int) -> None:
        """Operator: revoke one token ID for its remaining lifetime."""
        await self.store.revoke_jti(jti, ttl_seconds)

    def _issue_tokens(
        self,
        client_id: str,
        scopes: list[str],
        resource: Optional[str],
        finviz_key: str,
        sid: Optional[str] = None,
        signed_in_ms: Optional[int] = None,
    ) -> OAuthToken:
        common = {
            "client_id": client_id,
            "scopes": scopes,
            "resource": resource,
            "finviz_key": finviz_key,
            "iat": int(time.time()),
            "iat_ms": now_ms() if signed_in_ms is None else signed_in_ms,
            "sid": sid or secrets.token_urlsafe(12),
        }
        return OAuthToken(
            access_token=self.codec.seal(ACCESS, common, self.access_ttl),
            token_type="Bearer",
            expires_in=self.access_ttl,
            refresh_token=self.codec.seal(REFRESH, common, self.refresh_ttl),
            scope=" ".join(scopes),
        )
