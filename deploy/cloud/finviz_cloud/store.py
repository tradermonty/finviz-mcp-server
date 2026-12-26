"""Shared Redis state for the hosted server: rate limits and revocation.

Every replica of the hosted server talks to the same Redis store so that:

* per-user tool-call limits and per-client-IP key-verification limits hold
  across replicas (sliding one-minute window per scope);
* spent authorization codes are claimed atomically (single use);
* individual sessions, individual tokens and whole Finviz keys can be revoked
  until their encrypted tokens expire.

Only hashes, random token IDs, counters and timestamps are stored. Raw Finviz
keys and raw bearer tokens are never written to Redis.
"""

from __future__ import annotations

import hashlib
import time
import uuid
from typing import Any, Optional

from redis.asyncio import Redis
from redis.exceptions import RedisError

KEY_PREFIX = "finviz:"
WINDOW_SECONDS = 60

_LIMIT_SCRIPT = """
local key = KEYS[1]
local now = tonumber(ARGV[1])
local window = tonumber(ARGV[2])
local limit = tonumber(ARGV[3])
local member = ARGV[4]
redis.call('ZREMRANGEBYSCORE', key, '-inf', now - window)
if redis.call('ZCARD', key) >= limit then
  return 0
end
redis.call('ZADD', key, now, member)
redis.call('PEXPIRE', key, window + 1000)
return 1
"""


class StoreUnavailableError(RuntimeError):
    """Raised when Redis cannot be reached or returns an error."""


class RateLimitExceededError(RuntimeError):
    """Raised when a shared sliding-window limit is exhausted."""


def user_scope(finviz_key: str) -> str:
    """Stable, non-reversible scope for a Finviz key (never the raw key)."""
    return hashlib.sha256(finviz_key.encode()).hexdigest()


def client_scope(client_key: str) -> str:
    """Stable, non-reversible scope for a client address."""
    return hashlib.sha256(client_key.encode()).hexdigest()[:32]


def now_ms() -> int:
    return time.time_ns() // 1_000_000


def _jti_key(jti: str) -> str:
    return f"{KEY_PREFIX}revoked:jti:{jti}"


def _sid_key(sid: str) -> str:
    return f"{KEY_PREFIX}revoked:sid:{sid}"


def _user_key(user_hash: str) -> str:
    return f"{KEY_PREFIX}revoked:user:{user_hash}"


class RedisStore:
    """Redis operations shared by all hosted-server replicas."""

    def __init__(self, redis_url: str, window_seconds: int = WINDOW_SECONDS) -> None:
        self.redis_url = redis_url
        self.window_seconds = window_seconds

    def _client(self) -> Redis:
        return Redis.from_url(
            self.redis_url,
            socket_connect_timeout=3,
            socket_timeout=3,
            decode_responses=True,
        )

    @staticmethod
    def _wrap_error(error: BaseException) -> StoreUnavailableError:
        return StoreUnavailableError("Shared state store is unavailable")

    async def allow(
        self, scope: str, limit: int, window_seconds: Optional[int] = None
    ) -> bool:
        """Record one hit for ``scope`` if it is below ``limit`` in the window."""
        window = window_seconds if window_seconds is not None else self.window_seconds
        window_ms = int(window * 1000)
        try:
            async with self._client() as store:
                allowed = await store.eval(
                    _LIMIT_SCRIPT,
                    1,
                    f"{KEY_PREFIX}rl:{scope}",
                    now_ms(),
                    window_ms,
                    limit,
                    uuid.uuid4().hex,
                )
        except (RedisError, OSError, ValueError) as exc:
            raise self._wrap_error(exc) from None
        return bool(int(allowed))

    async def claim_code(self, code_id: str, ttl_seconds: int) -> bool:
        """Atomically claim a spent authorization code ID until ``ttl_seconds``."""
        try:
            async with self._client() as store:
                claimed = await store.set(
                    f"{KEY_PREFIX}spent:{code_id}",
                    "1",
                    nx=True,
                    ex=max(1, int(ttl_seconds)),
                )
        except (RedisError, OSError, ValueError) as exc:
            raise self._wrap_error(exc) from None
        return bool(claimed)

    async def revoke_jti(self, jti: str, ttl_seconds: int) -> None:
        if ttl_seconds <= 0:
            return
        try:
            async with self._client() as store:
                await store.set(_jti_key(jti), "1", ex=ttl_seconds)
        except (RedisError, OSError, ValueError) as exc:
            raise self._wrap_error(exc) from None

    async def revoke_session(self, sid: str, ttl_seconds: int) -> None:
        if ttl_seconds <= 0:
            return
        try:
            async with self._client() as store:
                await store.set(_sid_key(sid), "1", ex=ttl_seconds)
        except (RedisError, OSError, ValueError) as exc:
            raise self._wrap_error(exc) from None

    async def revoke_user(
        self, user_hash: str, revoked_at_ms: int, ttl_seconds: int
    ) -> None:
        if ttl_seconds <= 0:
            return
        try:
            async with self._client() as store:
                await store.set(
                    _user_key(user_hash), str(revoked_at_ms), ex=ttl_seconds
                )
        except (RedisError, OSError, ValueError) as exc:
            raise self._wrap_error(exc) from None

    async def is_token_revoked(
        self,
        *,
        jti: Optional[str],
        sid: Optional[str],
        user_hash: Optional[str],
        iat_ms: int,
    ) -> bool:
        """True if the token, its session, or its Finviz key was revoked.

        Raises ``StoreUnavailableError`` when Redis cannot be reached so
        callers can fail closed instead of accepting a possibly revoked token.
        """
        keys: list[str] = []
        if jti:
            keys.append(_jti_key(jti))
        if sid:
            keys.append(_sid_key(sid))
        if user_hash:
            keys.append(_user_key(user_hash))
        if not keys:
            return False
        try:
            async with self._client() as store:
                values: list[Any] = await store.mget(keys)
        except (RedisError, OSError, ValueError) as exc:
            raise self._wrap_error(exc) from None

        offset = 0
        if jti:
            if values[offset] is not None:
                return True
            offset += 1
        if sid:
            if values[offset] is not None:
                return True
            offset += 1
        if user_hash and values[offset] is not None:
            try:
                revoked_at = int(values[offset])
            except (TypeError, ValueError):
                return True
            if iat_ms <= revoked_at:
                return True
        return False
