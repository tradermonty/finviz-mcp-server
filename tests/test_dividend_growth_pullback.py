"""Tests for dividend growth pullback screener."""

from unittest.mock import Mock

import pytest

from mcp.server.mcpserver.exceptions import ToolError
from src import server as server_module
from src.dividend_growth_pullback import (
    build_dividend_growth_pullback_filters,
    format_dividend_growth_pullback_report,
    rank_dividend_growth_pullbacks,
    score_dividend_growth_pullback,
)
from tests.factories import make_stock_data


def test_build_dividend_growth_pullback_filters():
    assert build_dividend_growth_pullback_filters(
        "midover", 1.5, 3.0, 12, 40, 5, 5
    ) == (
        "cap_midover,fa_div_1.5to3,fa_divgrowth_3yo12,fa_eps3years_o5,"
        "fa_sales3years_o5,geo_usa,ta_rsi_os40"
    )


def test_score_and_rank_dividend_growth_pullback():
    strong = make_stock_data(
        "STRONG",
        dividend_yield=2.0,
        rsi=20.0,
        roe=25.0,
        profit_margin=25.0,
        debt_to_equity=0.2,
        pe_ratio=10.0,
        pb_ratio=1.0,
    )
    weak = make_stock_data(
        "WEAK",
        dividend_yield=2.0,
        rsi=39.0,
        roe=5.0,
        profit_margin=4.0,
        debt_to_equity=3.0,
        pe_ratio=30.0,
        pb_ratio=6.0,
    )
    assert score_dividend_growth_pullback(strong) > score_dividend_growth_pullback(weak)
    ranked = rank_dividend_growth_pullbacks(
        [weak, strong],
        min_yield=1.5,
        max_yield=3.0,
        max_rsi=40,
        max_results=10,
    )
    assert [row.stock.ticker for row in ranked] == ["STRONG", "WEAK"]
    assert ranked[0].verdict == "PULLBACK-CANDIDATE"
    assert "DEEP-OVERSOLD" in ranked[0].flags
    assert "HIGH-LEVERAGE" in ranked[1].flags


def test_rank_filters_yield_and_rsi():
    high_yield = make_stock_data("HY", dividend_yield=4.0, rsi=30.0)
    high_rsi = make_stock_data("HR", dividend_yield=2.0, rsi=45.0)
    ranked = rank_dividend_growth_pullbacks(
        [high_yield, high_rsi],
        min_yield=1.5,
        max_yield=3.0,
        max_rsi=40,
        max_results=10,
    )
    assert ranked == []


def test_format_dividend_growth_pullback_report():
    stock = make_stock_data(
        "HIG",
        dividend_yield=2.0,
        rsi=29.9,
        roe=22.7,
        profit_margin=15.8,
        debt_to_equity=0.23,
        pe_ratio=7.5,
        pb_ratio=1.8,
    )
    ranked = rank_dividend_growth_pullbacks(
        [stock],
        min_yield=1.5,
        max_yield=3.0,
        max_rsi=40,
        max_results=10,
    )
    text = "\n".join(
        format_dividend_growth_pullback_report(
            ranked,
            "filters",
            min_yield=1.5,
            max_yield=3.0,
            max_rsi=40,
        )
    )
    assert "Dividend Growth Pullback Screening" in text
    assert "HIG" in text
    assert "https://finviz.com/screener.ashx?v=111&t=HIG" in text


async def test_dividend_growth_pullback_mcp_tool(monkeypatch):
    rows = [
        make_stock_data("STRONG", dividend_yield=2.0, rsi=20.0),
        make_stock_data("HIGHRSI", dividend_yield=2.0, rsi=60.0),
    ]
    screener = Mock()
    screener.screen_stocks_raw.return_value = rows
    monkeypatch.setattr(server_module, "finviz_screener", screener)
    result = await server_module.server.call_tool(
        "dividend_growth_pullback_screener", {"max_results": 5}
    )
    text = str(result)
    assert "STRONG" in text
    assert "HIGHRSI" not in text
    assert screener.screen_stocks_raw.call_args.kwargs["max_results"] == 500


async def test_dividend_growth_pullback_rejects_invalid_params():
    with pytest.raises(ToolError, match="min_yield must be less than max_yield"):
        await server_module.server.call_tool(
            "dividend_growth_pullback_screener",
            {"min_yield": 3.0, "max_yield": 2.0},
        )
