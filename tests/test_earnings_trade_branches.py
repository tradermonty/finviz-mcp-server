"""Branch coverage for post-earnings trade scoring helpers."""

from datetime import date

from src.earnings_trade_analyzer import (
    _gap_input,
    filter_recent_earnings,
    format_earnings_trade_report,
    parse_earnings_date,
    rank_earnings_trades,
    score_gap_size,
    score_ma50_position,
    score_ma200_position,
    score_pre_earnings_trend,
    score_volume_trend,
    summarize_earnings_grade,
)
from tests.factories import make_stock_data


def test_parse_and_filter_earnings_dates():
    assert parse_earnings_date(None) is None
    assert parse_earnings_date("") is None
    assert parse_earnings_date("not-a-date") is None
    assert parse_earnings_date("01/15/2026") == date(2026, 1, 15)

    as_of = date(2026, 1, 20)
    stocks = [
        make_stock_data("IN", earnings_date="01/15/2026"),
        make_stock_data("BAD", earnings_date="not-a-date"),
        make_stock_data("OLD", earnings_date="01/01/2025"),
        make_stock_data("NONE", earnings_date=None),
    ]
    filtered = filter_recent_earnings(stocks, as_of=as_of, lookback_days=7)
    assert [stock.ticker for stock in filtered] == ["IN"]


def test_gap_size_score_bands():
    assert score_gap_size(None) == 0.0
    assert score_gap_size(8.0) == 85.0
    assert score_gap_size(-6.0) == 70.0
    assert score_gap_size(4.0) == 55.0
    assert score_gap_size(2.0) == 35.0
    assert score_gap_size(0.5) == 15.0


def test_trend_volume_and_ma_score_bands():
    assert score_pre_earnings_trend(None) == 0.0
    assert score_pre_earnings_trend(12.0) == 85.0
    assert score_pre_earnings_trend(7.0) == 70.0
    assert score_pre_earnings_trend(2.0) == 50.0
    assert score_pre_earnings_trend(-2.0) == 30.0
    assert score_pre_earnings_trend(-10.0) == 15.0

    assert score_volume_trend(None) == 0.0
    assert score_volume_trend(1.8) == 80.0
    assert score_volume_trend(1.3) == 60.0
    assert score_volume_trend(1.1) == 40.0
    assert score_volume_trend(0.5) == 20.0

    assert score_ma200_position(None) == 0.0
    assert score_ma200_position(7.0) == 70.0
    assert score_ma200_position(2.0) == 55.0
    assert score_ma200_position(-2.0) == 35.0
    assert score_ma200_position(-10.0) == 15.0

    assert score_ma50_position(None) == 0.0
    assert score_ma50_position(6.0) == 80.0
    assert score_ma50_position(2.0) == 60.0
    assert score_ma50_position(-2.0) == 35.0
    assert score_ma50_position(-10.0) == 15.0


def test_gap_input_and_summary_and_empty_report():
    assert _gap_input(make_stock_data("A", gap=None, performance_1w=None)) == (
        None,
        "N/A",
    )
    summary = summarize_earnings_grade(
        86.0, {"Gap": 100.0, "Trend": 85.0, "Volume": 80.0, "MA200": 70.0, "MA50": 60.0}
    )
    assert summary.grade == "A"
    assert summary.strongest == "Gap"
    assert summary.weakest == "MA50"

    rows = rank_earnings_trades(
        [make_stock_data("LOW", gap=None, performance_1w=None)],
        min_score=99.0,
        max_results=5,
    )
    assert rows == []
    text = "\n".join(
        format_earnings_trade_report(rows, "filters", lookback_days=7, min_score=99.0)
    )
    assert "No stocks passed the criteria." in text
