"""Stateless encrypted tokens.

Every OAuth artifact this server hands out (the pending sign-in request, the
authorization code, access and refresh tokens) is a Fernet token: AES-128-CBC
with an HMAC-SHA256 tag. Its payload carries the user's Finviz key, so the
server stores no API keys in Redis. Only someone holding ``FINVIZ_CLOUD_TOKEN_KEYS``
can read or forge one.

Rotate keys by putting a new key first and keeping the old one second until
the longest-lived refresh tokens issued with it have expired.
"""

from __future__ import annotations

import json
import secrets
import time
from typing import Any, Optional

from cryptography.fernet import Fernet, InvalidToken, MultiFernet

PENDING = "pending"
CODE = "code"
ACCESS = "access"
REFRESH = "refresh"


class TokenCodec:
    def __init__(self, keys: list[str]) -> None:
        cleaned = [k.strip() for k in keys if k.strip()]
        if not cleaned:
            raise ValueError("At least one Fernet key is required")
        self._fernet = MultiFernet([Fernet(k.encode()) for k in cleaned])

    @classmethod
    def from_csv(cls, value: str) -> "TokenCodec":
        return cls(value.split(","))

    @staticmethod
    def generate_key() -> str:
        return Fernet.generate_key().decode()

    def seal(self, kind: str, payload: dict[str, Any], ttl_seconds: int) -> str:
        body = {
            **payload,
            "typ": kind,
            "exp": int(time.time()) + ttl_seconds,
            "jti": secrets.token_urlsafe(12),
        }
        return self._fernet.encrypt(json.dumps(body).encode()).decode()

    def open(self, token: str, kind: str) -> Optional[dict[str, Any]]:
        """Return the payload, or None if forged, expired or of another kind."""
        try:
            body = json.loads(self._fernet.decrypt(token.encode()))
        except (InvalidToken, ValueError, TypeError):
            return None
        if not isinstance(body, dict) or body.get("typ") != kind:
            return None
        if int(body.get("exp", 0)) < time.time():
            return None
        return body
