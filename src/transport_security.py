"""Transport security settings for HTTP/SSE MCP transports."""

from __future__ import annotations

import os
from typing import List

from mcp.server.transport_security import TransportSecuritySettings

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


def _env_values(name: str) -> List[str]:
    raw = os.getenv(name, "")
    return [item.strip() for item in raw.split(",") if item.strip()]


def _host_candidates(host: str, port: int) -> List[str]:
    loopback = [
        "127.0.0.1",
        f"127.0.0.1:{port}",
        "localhost",
        f"localhost:{port}",
        "::1",
        f"[::1]:{port}",
    ]
    if host in LOOPBACK_HOSTS:
        loopback.extend([host, f"{host}:{port}"])
    elif host not in {"0.0.0.0", "::"}:
        loopback.extend([host, f"{host}:{port}"])
    return loopback


def build_transport_security_settings(
    host: str, port: int
) -> TransportSecuritySettings:
    """Build Host/Origin validation settings for HTTP and SSE transports."""
    allowed_hosts = _host_candidates(host, port) + _env_values("MCP_ALLOWED_HOSTS")
    allowed_origins = [
        f"http://localhost:{port}",
        f"http://127.0.0.1:{port}",
        f"http://[::1]:{port}",
    ] + _env_values("MCP_ALLOWED_ORIGINS")
    return TransportSecuritySettings(
        enable_dns_rebinding_protection=True,
        allowed_hosts=sorted(set(allowed_hosts)),
        allowed_origins=sorted(set(allowed_origins)),
    )
