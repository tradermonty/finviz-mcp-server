"""Regression tests for issues fixed while making mypy a hard gate."""

from unittest.mock import MagicMock, Mock

import pytest

from src import server as server_module
from src.finviz_client.screener import FinvizScreener


@pytest.mark.parametrize(
    "arguments,expected",
    [
        ({}, "o500"),
        ({"min_avg_volume": 1_000_000}, "o1000"),
        ({"min_avg_volume": 200_000.0}, "o200"),
        ({"min_avg_volume": "o750"}, "o750"),
    ],
)
async def test_upcoming_earnings_volume_reaches_export(
    monkeypatch, arguments, expected
):
    screener = FinvizScreener(api_key="synthetic-key")
    monkeypatch.setattr(server_module, "finviz_screener", screener)
    request = Mock(
        return_value=Mock(
            status_code=200, text="Ticker,Company,Price,Sector,Industry\n"
        )
    )
    monkeypatch.setattr(screener, "_make_request", request)
    await server_module.server.call_tool("upcoming_earnings_screener", arguments)
    request.assert_called_once()
    filters = request.call_args.args[1]["f"].split(",")
    assert [f for f in filters if f.startswith("sh_avgvol_")] == [
        f"sh_avgvol_{expected}"
    ]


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
    kwargs = run.call_args.kwargs
    assert kwargs["transport"] == "sse"
    assert kwargs["host"] == "127.0.0.1"
    assert kwargs["port"] == 8123
    assert kwargs["transport_security"] is not None
