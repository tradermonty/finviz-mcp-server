"""Tests for the relative-strength-vs-benchmark screening tool."""

from unittest.mock import Mock

import pytest

from mcp.server.fastmcp.exceptions import ToolError
from src import server as server_module
from src.relative_strength import (
    build_relative_strength_filters,
    format_relative_strength_report,
    rank_relative_strength,
)
from tests.factories import make_stock_data


def test_build_relative_strength_filters():
    assert build_relative_strength_filters("smallover", 10, "o500") == (
        "cap_smallover,sh_price_o10,sh_avgvol_o500"
    )
    assert build_relative_strength_filters("large", "u50", 500000) == (
        "cap_large,sh_price_u50,sh_avgvol_o500"
    )


def test_rank_relative_strength_filters_and_sorts():
    stocks = [
        make_stock_data("AAA", performance_3m=10.0, performance_6m=20.0),
        make_stock_data("BBB", performance_3m=30.0, performance_6m=40.0),
        make_stock_data("CCC", performance_3m=10.0, performance_6m=-10.0),
        make_stock_data("DDD", performance_3m=None, performance_6m=50.0),
    ]
    ranked = rank_relative_strength(
        stocks, benchmark_3m=0.0, benchmark_6m=0.0, max_results=10
    )
    assert [row.stock.ticker for row in ranked] == ["BBB", "AAA"]
    assert ranked[0].average_excess == pytest.approx(35.0)
    assert ranked[1].average_excess == pytest.approx(15.0)


def test_format_relative_strength_report():
    stock = make_stock_data(
        "AAA", performance_3m=10.0, performance_6m=20.0, market_cap=2000.0
    )
    row = rank_relative_strength([stock], 0.0, 0.0, 10)[0]
    lines = format_relative_strength_report([row], "SPY", -5.96, -2.28, "filters")
    text = "\n".join(lines)
    assert "Relative Strength vs SPY" in text
    assert "AAA" in text
    assert "Benchmark 3M: -5.96%" in text


async def test_relative_strength_screener_mcp_tool(monkeypatch):
    benchmark_client = Mock()
    benchmark_client.get_stock_fundamentals.return_value = {
        "performance_3m": -5.96,
        "performance_6m": -2.28,
    }
    rows_3m = [
        make_stock_data("AAA", performance_3m=10.0, performance_6m=20.0),
        make_stock_data("BBB", performance_3m=5.0, performance_6m=5.0),
    ]
    rows_6m = [
        make_stock_data("BBB", performance_3m=5.0, performance_6m=5.0),
        make_stock_data("CCC", performance_3m=20.0, performance_6m=30.0),
    ]
    screener = Mock()
    screener.screen_stocks_raw.side_effect = [rows_3m, rows_6m]
    monkeypatch.setattr(server_module, "finviz_client", benchmark_client)
    monkeypatch.setattr(server_module, "finviz_screener", screener)

    result = await server_module.server.call_tool(
        "relative_strength_screener",
        {"benchmark_ticker": "SPY", "max_results": 2},
    )
    text = str(result)
    assert "Relative Strength vs SPY" in text
    assert "CCC" in text
    assert "AAA" in text
    assert screener.screen_stocks_raw.call_count == 2
    assert screener.screen_stocks_raw.call_args_list[0].kwargs["order"] == "-perf13w"
    assert screener.screen_stocks_raw.call_args_list[1].kwargs["order"] == "-perf26w"


async def test_relative_strength_screener_rejects_bad_benchmark():
    with pytest.raises(ToolError, match="Invalid benchmark_ticker"):
        await server_module.server.call_tool(
            "relative_strength_screener", {"benchmark_ticker": "BAD!"}
        )
