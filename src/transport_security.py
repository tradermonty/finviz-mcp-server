"""Transport security settings for HTTP/SSE MCP transports."""

from __future__ import annotations

import os
from typing import Callable, List

from mcp.server.transport_security import TransportSecuritySettings

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def _normalize_host(value: str) -> str:
    return value.strip().lower()


def _normalize_origin(value: str) -> str:
    normalized = value.strip().rstrip("/")
    if "://" in normalized:
        scheme, _, rest = normalized.partition("://")
        host, _, path = rest.partition("/")
        if path:
            return f"{scheme.lower()}://{host.lower()}/{path}"
        return f"{scheme.lower()}://{host.lower()}"
    return normalized


def _env_values(name: str, normalizer: Callable[[str], str]) -> List[str]:
    raw = os.getenv(name, "")
    return [normalizer(item) for item in raw.split(",") if item.strip()]


def _host_with_port(host: str, port: int) -> str:
    if ":" in host and not host.startswith("["):
        return f"[{host}]:{port}"
    return f"{host}:{port}"


def _host_candidates(host: str, port: int) -> List[str]:
    candidates = [
        "127.0.0.1",
        f"127.0.0.1:{port}",
        "localhost",
        f"localhost:{port}",
        "::1",
        f"[::1]:{port}",
    ]
    if host in LOOPBACK_HOSTS or host not in {"0.0.0.0", "::"}:
        if host not in candidates:
            candidates.append(host)
        candidates.append(_host_with_port(host, port))
    return candidates


def build_transport_security_settings(
    host: str, port: int
) -> TransportSecuritySettings:
    """Build Host/Origin validation settings for HTTP and SSE transports."""
    normalized_host = _normalize_host(host)
    allowed_hosts = _host_candidates(normalized_host, port) + _env_values(
        "MCP_ALLOWED_HOSTS", _normalize_host
    )
    allowed_origins = [
        f"http://localhost:{port}",
        f"http://127.0.0.1:{port}",
        f"http://[::1]:{port}",
    ] + _env_values("MCP_ALLOWED_ORIGINS", _normalize_origin)
    return TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=sorted(set(allowed_hosts)),
        allowed_origins=sorted(set(allowed_origins)),
    )
