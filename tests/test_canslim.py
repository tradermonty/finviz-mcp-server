"""Tests for CANSLIM screener helpers and tool."""

from unittest.mock import Mock

import pandas as pd
import pytest

from mcp.server.mcpserver.exceptions import ToolError
from src import server as server_module
from src.canslim import (
    build_canslim_filters,
    calculate_market_direction,
    composite_canslim_score,
    format_canslim_report,
    rank_canslim,
    score_annual_growth,
    score_canslim,
    score_current_earnings,
    score_institutional,
    score_leadership,
    score_newness,
    score_supply_demand,
)
from src.finviz_client.base import FinvizClient
from tests.factories import make_stock_data


def test_build_canslim_filters():
    assert build_canslim_filters("smallover", 10, "o500", 18, 25) == (
        "cap_smallover,sh_price_o10,sh_avgvol_o500,fa_epsqoq_o18,"
        "fa_eps5years_o25,fa_sales5years_pos,geo_usa"
    )


def test_component_scores():
    stock = make_stock_data(
        "ANET",
        eps_growth_qtr=60.0,
        sales_growth_qtr=30.0,
        eps_growth_past_5y=45.0,
        sales_past_5y=30.0,
        high_52w_relative=-0.3,
        relative_volume=1.8,
        institutional_ownership=55.0,
        performance_3m=35.0,
        performance_6m=35.0,
        performance_1y=35.0,
    )
    assert score_current_earnings(stock) == 100.0
    assert score_annual_growth(stock) == 90.0
    assert score_newness(stock) == 80.0
    assert score_supply_demand(stock) == 80.0
    assert score_institutional(stock) == 100.0
    benchmark_perf = {
        "performance_3m": 10.0,
        "performance_6m": 10.0,
        "performance_1y": 10.0,
    }
    assert score_leadership(stock, benchmark_perf) == 100.0
    scores = score_canslim(stock, benchmark_perf, 100.0)
    assert composite_canslim_score(scores) > 90


def test_market_direction_accepts_relative_percent_strings():
    market = calculate_market_direction(
        {"price": 727.39, "sma_50": "-1.97%", "sma_200": "-1.15%"}
    )
    assert market.score == 40.0
    assert market.label == "choppy"

    strong = calculate_market_direction(
        {"price": 100.0, "sma_50": "3.0%", "sma_200": "5.0%"}
    )
    assert strong.score == 100.0
    assert strong.label == "strong_uptrend"


def test_rank_canslim_and_report():
    stock = make_stock_data(
        "ANET",
        eps_growth_qtr=60.0,
        sales_growth_qtr=30.0,
        eps_growth_past_5y=45.0,
        sales_past_5y=30.0,
        high_52w_relative=-0.3,
        relative_volume=1.8,
        institutional_ownership=55.0,
        performance_3m=35.0,
        performance_6m=35.0,
        performance_1y=35.0,
    )
    benchmark_perf = {
        "performance_3m": 10.0,
        "performance_6m": 10.0,
        "performance_1y": 10.0,
    }
    rows = rank_canslim(
        [stock],
        benchmark_perf=benchmark_perf,
        market_score=100.0,
        min_score=50.0,
        max_results=10,
    )
    assert len(rows) == 1
    assert rows[0].rating == "Exceptional+"
    market = calculate_market_direction(
        {"price": 100.0, "sma_50": "3.0%", "sma_200": "5.0%"}
    )
    text = "\n".join(format_canslim_report(rows, "filters", market, min_score=50.0))
    assert "CANSLIM Screening" in text
    assert "ANET" in text
    assert "https://finviz.com/screener.ashx?v=111&t=ANET" in text


def test_parser_maps_growth_columns():
    client = FinvizClient(api_key="dummy-key")
    row = pd.Series(
        {
            "Ticker": "ANET",
            "Company": "Arista Networks Inc",
            "Sector": "Technology",
            "Industry": "Computer Hardware",
            "Country": "USA",
            "Market Cap": "100B",
            "Price": 226.2,
            "EPS Growth This Year": "12.5%",
            "EPS Growth Next Year": "15.0%",
            "EPS Growth Past 5 Years": "45.0%",
            "EPS Growth Next 5 Years": "20.0%",
            "Sales Growth Past 5 Years": "30.0%",
            "EPS Growth Quarter Over Quarter": "60.0%",
            "Sales Growth Quarter Over Quarter": "30.0%",
        }
    )
    stock = client._parse_stock_data_from_csv(row)
    assert stock.eps_growth_this_y == pytest.approx(12.5)
    assert stock.eps_growth_past_5y == pytest.approx(45.0)
    assert stock.sales_past_5y == pytest.approx(30.0)
    assert stock.eps_growth_qtr == pytest.approx(60.0)
    assert stock.sales_growth_qtr == pytest.approx(30.0)


async def test_canslim_mcp_tool(monkeypatch):
    rows = [
        make_stock_data(
            "ANET",
            eps_growth_qtr=60.0,
            sales_growth_qtr=30.0,
            eps_growth_past_5y=45.0,
            sales_past_5y=30.0,
            high_52w_relative=-0.3,
            relative_volume=1.8,
            institutional_ownership=55.0,
            performance_3m=20.0,
            performance_6m=20.0,
            performance_1y=20.0,
        )
    ]
    screener = Mock()
    screener.screen_stocks_raw.return_value = rows
    client = Mock()
    client.get_stock_fundamentals.return_value = {
        "price": 100.0,
        "sma_50": "3.0%",
        "sma_200": "5.0%",
        "performance_3m": 5.0,
        "performance_6m": 5.0,
        "performance_1y": 5.0,
    }
    monkeypatch.setattr(server_module, "finviz_screener", screener)
    monkeypatch.setattr(server_module, "finviz_client", client)
    result = await server_module.server.call_tool(
        "canslim_screener", {"max_results": 5}
    )
    text = str(result)
    assert "ANET" in text
    assert "CANSLIM Screening" in text
    assert screener.screen_stocks_raw.call_args.kwargs["order"] == "-epsqoq"
    assert screener.screen_stocks_raw.call_args.kwargs["max_results"] == 500


async def test_canslim_rejects_invalid_params():
    with pytest.raises(ToolError, match="max_results must be between 1 and 100"):
        await server_module.server.call_tool("canslim_screener", {"max_results": 101})
