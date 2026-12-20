"""Tests for HTTP/SSE transport Host and Origin protection."""

import tomllib
from pathlib import Path
from unittest.mock import MagicMock

from packaging.requirements import Requirement

from mcp.server.transport_security import TransportSecurityMiddleware
from src import server as server_module
from src.transport_security import build_transport_security_settings


def test_install_paths_require_transport_security_support():
    root = Path(__file__).resolve().parents[1]
    project = tomllib.loads((root / "pyproject.toml").read_text(encoding="utf-8"))
    requirements = (root / "requirements.txt").read_text(encoding="utf-8").splitlines()
    for dependencies in (project["project"]["dependencies"], requirements):
        sdk = next(Requirement(d) for d in dependencies if d.startswith("mcp>"))
        # The 1.9 series lacks mcp.server.transport_security.
        assert "1.9.4" not in sdk.specifier
        assert "2.0.0" not in sdk.specifier


def test_loopback_settings_allow_local_hosts_and_origins(monkeypatch):
    monkeypatch.delenv("MCP_ALLOWED_HOSTS", raising=False)
    monkeypatch.delenv("MCP_ALLOWED_ORIGINS", raising=False)
    settings = build_transport_security_settings("127.0.0.1", 8000)
    assert settings.enable_dns_rebinding_protection is True
    assert "127.0.0.1:8000" in settings.allowed_hosts
    assert "localhost:8000" in settings.allowed_hosts
    assert "http://localhost:8000" in settings.allowed_origins

    middleware = TransportSecurityMiddleware(settings)
    assert middleware._validate_host("127.0.0.1:8000")
    assert middleware._validate_host("localhost:8000")
    assert not middleware._validate_host("evil.example")
    assert middleware._validate_origin("http://localhost:8000")
    assert not middleware._validate_origin("https://evil.example")


def test_non_loopback_requires_explicit_allowed_hosts(monkeypatch):
    monkeypatch.delenv("MCP_ALLOWED_HOSTS", raising=False)
    monkeypatch.delenv("MCP_ALLOWED_ORIGINS", raising=False)
    default_settings = build_transport_security_settings("0.0.0.0", 8000)
    assert "evil.example" not in default_settings.allowed_hosts
    assert "finance.example.com" not in default_settings.allowed_hosts

    monkeypatch.setenv(
        "MCP_ALLOWED_HOSTS", "finance.example.com, finance.example.com:8000"
    )
    monkeypatch.setenv("MCP_ALLOWED_ORIGINS", "https://finance.example.com")
    settings = build_transport_security_settings("0.0.0.0", 8000)
    assert "finance.example.com" in settings.allowed_hosts
    assert "finance.example.com:8000" in settings.allowed_hosts
    assert "https://finance.example.com" in settings.allowed_origins
    middleware = TransportSecurityMiddleware(settings)
    assert middleware._validate_host("finance.example.com:8000")
    assert not middleware._validate_host("other.example")


def test_allowed_env_entries_are_normalized(monkeypatch):
    monkeypatch.setenv("MCP_ALLOWED_HOSTS", "  Finance.Example.COM ")
    monkeypatch.setenv("MCP_ALLOWED_ORIGINS", "https://Finance.Example.com/")
    settings = build_transport_security_settings("0.0.0.0", 8000)
    assert "finance.example.com" in settings.allowed_hosts
    assert "https://finance.example.com" in settings.allowed_origins
    middleware = TransportSecurityMiddleware(settings)
    assert middleware._validate_host("finance.example.com")
    assert middleware._validate_origin("https://finance.example.com")


def test_non_loopback_ipv6_uses_bracketed_host_forms(monkeypatch):
    monkeypatch.delenv("MCP_ALLOWED_HOSTS", raising=False)
    settings = build_transport_security_settings("fd00::10", 8000)
    assert "fd00::10" in settings.allowed_hosts
    assert "[fd00::10]:8000" in settings.allowed_hosts
    middleware = TransportSecurityMiddleware(settings)
    assert middleware._validate_host("[fd00::10]:8000")
    assert not middleware._validate_host("[evil::1]:8000")


def test_cli_main_configures_transport_security(monkeypatch):
    settings = server_module.server.settings
    monkeypatch.setattr(settings, "host", settings.host)
    monkeypatch.setattr(settings, "port", settings.port)
    monkeypatch.setattr(settings, "transport_security", settings.transport_security)
    monkeypatch.setenv("MCP_TRANSPORT", "streamable-http")
    monkeypatch.setenv("MCP_HOST", "127.0.0.1")
    monkeypatch.setenv("MCP_PORT", "8123")
    monkeypatch.delenv("MCP_ALLOWED_HOSTS", raising=False)
    run = MagicMock()
    monkeypatch.setattr(server_module.server, "run", run)
    server_module.cli_main()
    security = server_module.server.settings.transport_security
    assert security is not None
    assert security.enable_dns_rebinding_protection is True
    assert "127.0.0.1:8123" in security.allowed_hosts
    run.assert_called_once_with(transport="streamable-http")
