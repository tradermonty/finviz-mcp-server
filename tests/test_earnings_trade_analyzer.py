"""Tests for earnings trade analyzer helpers and tool."""

from datetime import date, datetime, timedelta
from unittest.mock import Mock
from zoneinfo import ZoneInfo

import pytest

from mcp.server.mcpserver.exceptions import ToolError
from src import server as server_module
from src.earnings_trade_analyzer import (
    build_earnings_trade_filters,
    calculate_grade,
    filter_recent_earnings,
    format_earnings_trade_report,
    parse_earnings_date,
    rank_earnings_trades,
    score_earnings_trade,
    score_gap_size,
    score_ma50_position,
    score_ma200_position,
    score_pre_earnings_trend,
    score_volume_trend,
)
from tests.factories import make_stock_data


def test_build_earnings_trade_filters():
    assert build_earnings_trade_filters(
        "smallover", 10, "o500", as_of=date(2027, 1, 3), lookback_days=7
    ) == (
        "cap_smallover,earningsdate_12-27-2026x01-03-2027,sh_price_o10,sh_avgvol_o500,geo_usa"
    )


def test_parse_earnings_date_with_time():
    parsed = parse_earnings_date("12/18/2026 8:30:00 AM")
    assert parsed == datetime(2026, 12, 18).date()


def test_score_components():
    assert score_gap_size(10.0) == 100.0
    assert score_gap_size(-3.0) == 55.0
    assert score_gap_size(None) == 0.0
    assert score_pre_earnings_trend(15.0) == 100.0
    assert score_pre_earnings_trend(-6.0) == 15.0
    assert score_volume_trend(2.0) == 100.0
    assert score_volume_trend(0.9) == 20.0
    assert score_ma200_position(20.0) == 100.0
    assert score_ma50_position(10.0) == 100.0
    assert calculate_grade(85.0) == "A"
    assert calculate_grade(70.0) == "B"
    assert calculate_grade(55.0) == "C"
    assert calculate_grade(54.9) == "D"


def test_filter_recent_earnings():
    as_of = datetime(2026, 12, 20).date()
    recent = make_stock_data("RECENT", earnings_date="12/18/2026 8:30:00 AM")
    old = make_stock_data("OLD", earnings_date="12/10/2026 8:30:00 AM")
    filtered = filter_recent_earnings(
        [recent, old],
        as_of=as_of,
        lookback_days=2,
    )
    assert [stock.ticker for stock in filtered] == ["RECENT"]


def test_rank_earnings_trades_and_report():
    stock = make_stock_data(
        "KMX",
        earnings_date="12/18/2026 8:30:00 AM",
        gap=3.93,
        performance_1m=18.14,
        relative_volume=2.21,
        sma_200_relative=19.11,
        sma_50_relative=15.48,
    )
    scores, gap_used, gap_source = score_earnings_trade(stock)
    assert scores["Gap"] == 55.0
    assert gap_used == 3.93
    assert gap_source == "Gap"
    rows = rank_earnings_trades([stock], min_score=0.0, max_results=10)
    assert len(rows) == 1
    assert rows[0].grade == "A"
    text = "\n".join(
        format_earnings_trade_report(
            rows,
            "filters",
            lookback_days=2,
            min_score=0.0,
        )
    )
    assert "Earnings Trade Analyzer" in text
    assert "KMX" in text
    assert "https://finviz.com/screener.ashx?v=111&t=KMX" in text


@pytest.mark.parametrize("days", [1, 2, 6, 7])
async def test_earnings_trade_analyzer_mcp_tool(monkeypatch, days):
    today = datetime.now(ZoneInfo("America/New_York")).date()
    cutoff = today - timedelta(days=days)
    recent_date = cutoff.strftime("%m/%d/%Y") + " 8:30:00 AM"
    rows = [
        make_stock_data(
            "KMX",
            earnings_date=recent_date,
            gap=4.0,
            performance_1m=18.0,
            relative_volume=2.2,
            sma_200_relative=19.0,
            sma_50_relative=15.0,
        ),
        make_stock_data(
            "OLD",
            earnings_date=(today - timedelta(days=days + 1)).strftime("%m/%d/%Y")
            + " 8:30:00 AM",
            gap=4.0,
        ),
    ]
    screener = Mock()
    screener.screen_stocks_raw.return_value = rows
    monkeypatch.setattr(server_module, "finviz_screener", screener)
    result = await server_module.server.call_tool(
        "earnings_trade_analyzer", {"lookback_days": days, "max_results": 5}
    )
    assert (
        f"earningsdate_{cutoff:%m-%d-%Y}x{today:%m-%d-%Y}"
        in screener.screen_stocks_raw.call_args.args[0]
    )
    text = str(result)
    assert "KMX" in text
    assert "OLD" not in text
    assert "Grade" in text


async def test_earnings_trade_analyzer_rejects_invalid_params():
    with pytest.raises(ToolError, match="lookback_days must be between 1 and 7"):
        await server_module.server.call_tool(
            "earnings_trade_analyzer", {"lookback_days": 8}
        )
