"""MCP stdio transport must keep stdout free of non-protocol output."""

from unittest.mock import Mock

import pytest

from src import server
from src.models import StockData


async def test_dividend_growth_screener_writes_no_stdout(monkeypatch, capsys):
    client = Mock()
    client.dividend_growth_screener.return_value = [
        StockData(
            ticker="TEST",
            company_name="Synthetic Inc",
            sector="Technology",
            industry="Software",
            price=10.0,
            dividend_yield=2.5,
        )
    ]
    monkeypatch.setattr(server, "finviz_screener", client)
    result = await server.server.call_tool("dividend_growth_screener", {})
    assert result
    assert capsys.readouterr().out == ""


@pytest.mark.parametrize("failure", [None, KeyboardInterrupt(), RuntimeError("boom")])
def test_run_server_entrypoint_writes_no_stdout(monkeypatch, capsys, failure):
    import run_server

    def fake_cli_main():
        if failure is not None:
            raise failure

    monkeypatch.setattr(run_server, "cli_main", fake_cli_main)
    if isinstance(failure, RuntimeError):
        with pytest.raises(SystemExit):
            run_server.main()
    else:
        run_server.main()
    assert capsys.readouterr().out == ""
