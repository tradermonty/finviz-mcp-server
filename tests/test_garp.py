"""Tests for GARP screener helpers and tool."""

import math
from unittest.mock import Mock

import pandas as pd
import pytest

from mcp.server.mcpserver.exceptions import ToolError
from src import server as server_module
from src.finviz_client.base import FinvizClient
from src.garp import (
    _flags_for,
    _growth_score,
    _quality_score,
    _valuation_score,
    build_garp_filters,
    format_garp_report,
    rank_garp,
)
from tests.factories import make_stock_data


def test_build_garp_filters():
    assert build_garp_filters("midover", 10, "o500", 12, 10, 5) == (
        "cap_midover,sh_price_o10,sh_avgvol_o500,fa_epsyoy1_o12,"
        "fa_estltgrowth_o10,fa_sales5years_o5,fa_fpe_profitable,geo_usa"
    )


def test_garp_sub_scores_and_rank():
    stock = make_stock_data(
        "GARP",
        forward_pe=12.0,
        peg=0.8,
        price_to_free_cash_flow=14.0,
        eps_growth_next_y=25.0,
        eps_growth_next_5y=18.0,
        sales_past_5y=12.0,
        roe=22.0,
        profit_margin=18.0,
        debt_to_equity=0.3,
    )
    assert _growth_score(stock) >= 80
    assert _valuation_score(stock) > 80
    assert _quality_score(stock) > 80
    rows = rank_garp(
        [stock],
        max_forward_pe=25,
        max_peg=2,
        max_pfcf=40,
        min_eps_growth_next_y=12,
        min_eps_growth_next_5y=10,
        min_sales_growth_5y=5,
        min_roe=10,
        min_profit_margin=5,
        max_debt_to_equity=2,
        min_score=60,
        max_results=10,
    )
    assert len(rows) == 1
    assert rows[0].rating in ("GARP-LEADER", "QUALITY-GARP")


def test_valuation_ignores_missing_pfcf():
    base = dict(
        peg=1.3,
        forward_pe=18.0,
        eps_growth_next_y=25.0,
        eps_growth_next_5y=18.0,
        sales_past_5y=12.0,
        roe=22.0,
        profit_margin=18.0,
        debt_to_equity=0.3,
    )
    with_pfcf = make_stock_data("P", price_to_free_cash_flow=14.0, **base)
    without_pfcf = make_stock_data("N", price_to_free_cash_flow=None, **base)
    assert _valuation_score(without_pfcf) == 70.0
    assert _valuation_score(with_pfcf) == 79.0
    assert "NO-P/FCF" in _flags_for(without_pfcf)


@pytest.mark.parametrize(
    "forward_pe, peg, pfcf, expected",
    [
        (40, 0.8, 14, 0),
        (12, 3, 14, 0),
        (12, 0.8, None, 1),
        (12, 0.8, 0, 0),
        (12, 0.8, -10, 0),
        (12, 0.8, float("nan"), 0),
        (12, 0.8, float("inf"), 0),
        (12, 0.8, 40.01, 0),
        (12, 0.8, 40, 1),
    ],
)
def test_rank_garp_valuation_limits(forward_pe, peg, pfcf, expected):
    candidate = make_stock_data(
        "EXP",
        forward_pe=forward_pe,
        peg=peg,
        price_to_free_cash_flow=pfcf,
        eps_growth_next_y=25.0,
        eps_growth_next_5y=18.0,
        sales_past_5y=12.0,
        roe=22.0,
        profit_margin=18.0,
        debt_to_equity=0.3,
    )
    rows = rank_garp(
        [candidate],
        max_forward_pe=25,
        max_peg=2,
        max_pfcf=40,
        min_eps_growth_next_y=12,
        min_eps_growth_next_5y=10,
        min_sales_growth_5y=5,
        min_roe=10,
        min_profit_margin=5,
        max_debt_to_equity=2,
        min_score=0,
        max_results=10,
    )
    assert len(rows) == expected


@pytest.mark.parametrize(
    "field",
    [
        "forward_pe",
        "peg",
        "eps_growth_next_y",
        "eps_growth_next_5y",
        "sales_past_5y",
        "roe",
        "profit_margin",
        "debt_to_equity",
    ],
)
@pytest.mark.parametrize("value", [float("nan"), float("inf"), float("-inf")])
def test_rank_garp_rejects_non_finite_required_metrics(field, value):
    candidate = make_stock_data(
        "BAD",
        forward_pe=12.0,
        peg=0.8,
        price_to_free_cash_flow=14.0,
        eps_growth_next_y=25.0,
        eps_growth_next_5y=18.0,
        sales_past_5y=12.0,
        roe=22.0,
        profit_margin=18.0,
        debt_to_equity=0.3,
    )
    setattr(candidate, field, value)
    rows = rank_garp(
        [candidate],
        max_forward_pe=25,
        max_peg=2,
        max_pfcf=40,
        min_eps_growth_next_y=12,
        min_eps_growth_next_5y=10,
        min_sales_growth_5y=5,
        min_roe=10,
        min_profit_margin=5,
        max_debt_to_equity=2,
        min_score=0,
        max_results=10,
    )
    assert rows == []


def test_rank_garp_rejects_nan_from_malformed_percentage_csv():
    client = FinvizClient(api_key="dummy-key")
    row = pd.Series(
        {
            "Ticker": "BAD",
            "Company": "Bad Data Inc",
            "Sector": "Technology",
            "Industry": "Software",
            "Country": "USA",
            "Market Cap": "10B",
            "Price": 50.0,
            "Forward P/E": "12.0",
            "PEG": "0.8",
            "P/Free Cash Flow": "14.0",
            "EPS Growth Next Year": "25.0%",
            "EPS Growth Next 5 Years": "18.0%",
            "Sales Growth Past 5 Years": "12.0%",
            "Return on Equity": "22.0%",
            "Profit Margin": "NaN%",
            "Total Debt/Equity": "0.3",
        }
    )
    stock = client._parse_stock_data_from_csv(row)
    assert math.isnan(stock.profit_margin)
    rows = rank_garp(
        [stock],
        max_forward_pe=25,
        max_peg=2,
        max_pfcf=40,
        min_eps_growth_next_y=12,
        min_eps_growth_next_5y=10,
        min_sales_growth_5y=5,
        min_roe=10,
        min_profit_margin=5,
        max_debt_to_equity=2,
        min_score=0,
        max_results=10,
    )
    assert rows == []


def test_format_garp_report():
    stock = make_stock_data(
        "GARP",
        forward_pe=12.0,
        peg=0.8,
        price_to_free_cash_flow=14.0,
        eps_growth_next_y=25.0,
        eps_growth_next_5y=18.0,
        sales_past_5y=12.0,
        roe=22.0,
        profit_margin=18.0,
        debt_to_equity=0.3,
    )
    rows = rank_garp(
        [stock],
        max_forward_pe=25,
        max_peg=2,
        max_pfcf=40,
        min_eps_growth_next_y=12,
        min_eps_growth_next_5y=10,
        min_sales_growth_5y=5,
        min_roe=10,
        min_profit_margin=5,
        max_debt_to_equity=2,
        min_score=60,
        max_results=10,
    )
    text = "\n".join(
        format_garp_report(
            rows,
            "filters",
            max_forward_pe=25,
            max_peg=2,
            max_pfcf=40,
            min_score=60,
        )
    )
    assert "GARP / Undervalued Growth Screening" in text
    assert "GARP" in text
    assert "https://finviz.com/screener.ashx?v=111&t=GARP" in text


async def test_garp_screener_mcp_tool(monkeypatch):
    rows = [
        make_stock_data(
            "GARP",
            forward_pe=12.0,
            peg=0.8,
            price_to_free_cash_flow=14.0,
            eps_growth_next_y=25.0,
            eps_growth_next_5y=18.0,
            sales_past_5y=12.0,
            roe=22.0,
            profit_margin=18.0,
            debt_to_equity=0.3,
        )
    ]
    screener = Mock()
    screener.screen_stocks_raw.return_value = rows
    monkeypatch.setattr(server_module, "finviz_screener", screener)
    result = await server_module.server.call_tool("garp_screener", {"max_results": 5})
    text = str(result)
    assert "GARP" in text
    assert screener.screen_stocks_raw.call_args.kwargs["max_results"] == 500


async def test_garp_screener_rejects_invalid_params():
    with pytest.raises(ToolError, match="Invalid max_peg"):
        await server_module.server.call_tool("garp_screener", {"max_peg": -1})
