"""Shareable request diagnostics: credentials belong only in outbound requests."""

import logging
import os
import re
from typing import Any, Callable, Iterable, Mapping, Optional

from ..request_context import get_request_api_key

_SENSITIVE = re.compile(
    r"^(?:auth|authorization|api[_-]?key|token|access_token)$", re.I
)
_CREDENTIAL_KEY = r"(?:auth|authorization|api[_-]?key|token|access_token)"
_QUERY_SECRET = re.compile(
    rf"(\b{_CREDENTIAL_KEY}(?:=|%3d))([^&\s\"'<>]+)",
    re.I,
)
_BEARER_SECRET = re.compile(r"(\bauthorization\s*:\s*bearer\s+)[^\s,;\"'<>]+", re.I)
_MAPPING_SECRET = re.compile(
    rf"((?:['\"]?{_CREDENTIAL_KEY}['\"]?\s*[:=]\s*['\"]))([^'\"]+)(?=['\"])",
    re.I,
)


def credential_values(value: Any) -> Iterable[str]:
    """Find credential values before request diagnostics are wrapped or formatted."""
    if isinstance(value, Mapping):
        for key, item in value.items():
            if _SENSITIVE.fullmatch(str(key)):
                yield from _string_values(item)
            else:
                yield from credential_values(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from credential_values(item)


def _string_values(value: Any) -> Iterable[str]:
    if isinstance(value, Mapping):
        for item in value.values():
            yield from _string_values(item)
    elif isinstance(value, (list, tuple)):
        for item in value:
            yield from _string_values(item)
    elif value is not None:
        yield str(value)


def _secret_pattern(secret: str) -> str:
    # Percent escape hex digits are case-insensitive. Each character can be
    # literal or escaped, including normally unreserved letters (e.g. %73).
    parts = []
    for char in secret:
        encoded = ""
        for byte in char.encode("utf-8"):
            digits = f"{byte:02X}"
            encoded += "%" + "".join(
                f"[{d.lower()}{d}]" if d.isalpha() else d for d in digits
            )
        alternatives = [re.escape(char), encoded]
        if char == " ":
            alternatives.append(r"\+")  # application/x-www-form-urlencoded
        parts.append("(?:" + "|".join(alternatives) + ")")
    return "".join(parts)


def sanitize_diagnostics(value: Any, secrets: Iterable[str] = ()) -> str:
    """Recursively redact parameters, then known raw/encoded secrets in text."""
    known = {
        str(secret)
        for secret in (
            *secrets,
            *credential_values(value),
            os.getenv("FINVIZ_API_KEY", ""),
            # A hosted request's key is redacted wherever text is sanitized.
            get_request_api_key() or "",
        )
        if secret
    }
    patterns = [
        re.compile(_secret_pattern(s)) for s in sorted(known, key=len, reverse=True)
    ]

    def redact_text(text: str) -> str:
        for pattern in patterns:
            text = pattern.sub("[REDACTED]", text)
        text = _BEARER_SECRET.sub(r"\1[REDACTED]", text)
        text = _MAPPING_SECRET.sub(r"\1[REDACTED]", text)
        return _QUERY_SECRET.sub(r"\1[REDACTED]", text)

    def redact(item: Any) -> Any:
        if isinstance(item, Mapping):
            return {
                redact_text(str(key)): (
                    "[REDACTED]" if _SENSITIVE.fullmatch(str(key)) else redact(val)
                )
                for key, val in item.items()
            }
        if isinstance(item, list):
            return [redact(val) for val in item]
        if isinstance(item, tuple):
            return tuple(redact(val) for val in item)
        return redact_text(item) if isinstance(item, str) else item

    return redact_text(str(redact(value)))


def sanitize_exception(error: BaseException, secrets: Iterable[str] = ()) -> str:
    """Return an exception message that is safe to log or show to MCP clients."""
    return sanitize_diagnostics(str(error), secrets)


class RequestLogFilter(logging.Filter):
    """Prevent request/transport log records from exposing credentials."""

    def __init__(
        self, secrets_provider: Optional[Callable[[], Iterable[str]]] = None
    ) -> None:
        super().__init__()
        self._secrets_provider = secrets_provider

    def filter(self, record: logging.LogRecord) -> bool:
        secrets = self._secrets_provider() if self._secrets_provider else ()
        record.msg = sanitize_diagnostics(record.getMessage(), secrets)
        record.args = ()
        if record.exc_info:
            record.exc_text = sanitize_diagnostics(
                logging.Formatter().formatException(record.exc_info), secrets
            )
            record.exc_info = None
        return True


# Filters at the emitting loggers, so custom/root handlers are protected too.
for _logger_name in (
    "urllib3",
    "urllib3.connection",
    "urllib3.connectionpool",
    "urllib3.util.retry",
    "requests",
):
    logging.getLogger(_logger_name).addFilter(RequestLogFilter())
