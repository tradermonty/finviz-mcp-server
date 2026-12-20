"""Tests for the Kanchi-style high-dividend screener tool."""

from unittest.mock import Mock

import pytest

from mcp.server.mcpserver.exceptions import ToolError
from src import server as server_module
from src.kanchi_dividend import (
    build_kanchi_dividend_filters,
    format_kanchi_dividend_report,
    rank_kanchi_dividends,
)
from tests.factories import make_stock_data


def test_build_kanchi_dividend_filters():
    assert build_kanchi_dividend_filters("midover", 3.5, 20, 2, 5) == (
        "cap_midover,fa_div_o3.5,fa_divgrowth_3yo5,fa_eps3years_pos,"
        "fa_pb_u2,fa_pe_u20,fa_sales3years_pos,geo_usa"
    )


def test_rank_kanchi_dividends_filters_and_flags():
    stocks = [
        make_stock_data(
            "CLEAN",
            dividend_yield=4.0,
            pe_ratio=10.0,
            pb_ratio=1.2,
            payout_ratio=40.0,
            roe=15.0,
            debt_to_equity=0.5,
            sector="Industrials",
        ),
        make_stock_data(
            "BANK",
            dividend_yield=5.0,
            pe_ratio=8.0,
            pb_ratio=1.0,
            payout_ratio=35.0,
            roe=12.0,
            debt_to_equity=0.4,
            sector="Financial",
        ),
        make_stock_data(
            "LOWY",
            dividend_yield=3.0,
            pe_ratio=10.0,
            pb_ratio=1.0,
            payout_ratio=40.0,
        ),
        make_stock_data(
            "HIGH",
            dividend_yield=9.0,
            pe_ratio=10.0,
            pb_ratio=1.0,
            payout_ratio=65.0,
        ),
    ]
    ranked = rank_kanchi_dividends(
        stocks,
        yield_floor=3.5,
        max_pe=20,
        max_pb=2,
        max_pe_pb=25,
        max_payout_ratio=70,
        max_results=10,
    )
    assert [row.stock.ticker for row in ranked] == ["HIGH", "BANK", "CLEAN"]
    assert ranked[0].verdict == "PASS-CAUTION"
    assert "HIGH-YIELD-TRAP" in ranked[0].flags
    assert "SECTOR-REVIEW" in ranked[1].flags
    assert ranked[2].verdict == "CLEAN-PASS"


def test_kanchi_excludes_sectors_and_payout():
    stocks = [
        make_stock_data(
            "BANK",
            dividend_yield=5.0,
            pe_ratio=8.0,
            pb_ratio=1.0,
            payout_ratio=35.0,
            sector="Financial",
        ),
        make_stock_data(
            "PAY",
            dividend_yield=5.0,
            pe_ratio=8.0,
            pb_ratio=1.0,
            payout_ratio=80.0,
            sector="Industrials",
        ),
    ]
    ranked = rank_kanchi_dividends(
        stocks,
        yield_floor=3.5,
        max_pe=20,
        max_pb=2,
        max_pe_pb=25,
        max_payout_ratio=70,
        exclude_sectors=["Financial"],
        max_results=10,
    )
    assert ranked == []


def test_format_kanchi_dividend_report_includes_chart_url():
    stock = make_stock_data(
        "CLEAN",
        dividend_yield=4.0,
        pe_ratio=10.0,
        pb_ratio=1.2,
        payout_ratio=40.0,
        roe=15.0,
        debt_to_equity=0.5,
    )
    ranked = rank_kanchi_dividends(
        [stock],
        yield_floor=3.5,
        max_pe=20,
        max_pb=2,
        max_pe_pb=25,
        max_payout_ratio=70,
        max_results=10,
    )
    text = "\n".join(
        format_kanchi_dividend_report(
            ranked,
            "filters",
            yield_floor=3.5,
            max_pe=20,
            max_pb=2,
            max_pe_pb=25,
            max_payout_ratio=70,
        )
    )
    assert "CLEAN" in text
    assert "CLEAN-PASS" in text
    assert "https://finviz.com/screener.ashx?v=111&t=CLEAN" in text


@pytest.mark.parametrize(
    "sector,excluded",
    [
        ("Financial", "Financial"),
        ("Real Estate", "realestate"),
        ("Basic Materials", "basicmaterials"),
    ],
)
async def test_kanchi_dividend_screener_mcp_tool(monkeypatch, sector, excluded):
    rows = [
        make_stock_data(
            "CLEAN",
            dividend_yield=4.0,
            pe_ratio=10.0,
            pb_ratio=1.2,
            payout_ratio=40.0,
            roe=15.0,
            debt_to_equity=0.5,
            sector="Industrials",
        ),
        make_stock_data(
            "BANK",
            dividend_yield=5.0,
            pe_ratio=8.0,
            pb_ratio=1.0,
            payout_ratio=35.0,
            roe=12.0,
            debt_to_equity=0.4,
            sector=sector,
        ),
    ]
    screener = Mock()
    screener.screen_stocks_raw.return_value = rows
    monkeypatch.setattr(server_module, "finviz_screener", screener)
    result = await server_module.server.call_tool(
        "kanchi_dividend_screener", {"max_results": 1, "exclude_sectors": [excluded]}
    )
    text = str(result)
    assert "Kanchi-style High Dividend Screening" in text
    assert "CLEAN" in text
    assert "BANK" not in text
    assert screener.screen_stocks_raw.call_args.kwargs["order"] == "-dividendyield"


async def test_kanchi_dividend_screener_rejects_invalid_params():
    with pytest.raises(ToolError, match="Invalid max_pe"):
        await server_module.server.call_tool("kanchi_dividend_screener", {"max_pe": 0})
