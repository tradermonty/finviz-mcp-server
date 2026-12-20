"""Regression tests for issues fixed while making mypy a hard gate."""

from unittest.mock import MagicMock, Mock

from src import server as server_module


async def test_sector_performance_forwards_sectors_as_keyword(monkeypatch):
    fake = Mock()
    fake.get_sector_performance.return_value = []
    monkeypatch.setattr(server_module, "finviz_sector", fake)
    await server_module.server.call_tool(
        "get_sector_performance", {"sectors": ["Technology"]}
    )
    fake.get_sector_performance.assert_called_once_with(sectors=["Technology"])


def test_cli_main_configures_http_settings(monkeypatch):
    monkeypatch.setenv("MCP_TRANSPORT", "sse")
    monkeypatch.setenv("MCP_HOST", "127.0.0.1")
    monkeypatch.setenv("MCP_PORT", "8123")
    run = MagicMock()
    monkeypatch.setattr(server_module.server, "run", run)
    server_module.cli_main()
    assert server_module.server.settings.host == "127.0.0.1"
    assert server_module.server.settings.port == 8123
    run.assert_called_once_with(transport="sse")
