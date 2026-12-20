"""Offline coverage for FinvizScreener preset methods and filter builders."""

from unittest.mock import Mock

import pytest

from src.finviz_client.base import FinvizAuthenticationError
from src.finviz_client.screener import FinvizScreener
from tests.factories import make_stock_data


@pytest.fixture
def screener():
    client = FinvizScreener(api_key="synthetic-screener-key")
    client.rate_limit_delay = 0
    return client


def _screen_results(stocks):
    # Each preset sorts its own response in place.
    return Mock(side_effect=lambda *args, **kwargs: list(stocks))


def test_basic_preset_screeners(screener):
    screener.screen_stocks = _screen_results(
        [
            make_stock_data(
                "A", price_change=1.0, afterhours_change_percent=1.0, eps_surprise=2.0
            ),
            make_stock_data(
                "B", price_change=5.0, afterhours_change_percent=4.0, eps_surprise=6.0
            ),
        ]
    )
    assert [s.ticker for s in screener.volume_surge_screener()] == ["B", "A"]
    assert len(screener.uptrend_screener()) == 2
    assert [s.ticker for s in screener.earnings_premarket_screener()] == ["B", "A"]
    assert [s.ticker for s in screener.earnings_afterhours_screener()] == ["B", "A"]
    assert [s.ticker for s in screener.earnings_trading_screener()] == ["B", "A"]
    assert screener.earnings_screener(
        earnings_date="today_after",
        market_cap="large",
        min_price=10,
        max_price=100,
        min_volume=1000,
        sectors=["Technology"],
    )
    filters = screener.screen_stocks.call_args.args[0]
    assert filters["earnings_date"] == "today_after"
    assert filters["sectors"] == ["Technology"]


def test_dividend_etf_and_positive_surprise_screeners(screener):
    stocks = [
        make_stock_data(
            "A",
            dividend_yield=1.0,
            market_cap=100.0,
            aum=100.0,
            net_expense_ratio=0.5,
            eps_growth_qtr=5.0,
            performance_1w=4.0,
        ),
        make_stock_data(
            "B",
            dividend_yield=3.0,
            market_cap=50.0,
            aum=500.0,
            net_expense_ratio=0.1,
            eps_growth_qtr=10.0,
            performance_1w=1.0,
        ),
    ]
    screener.screen_stocks = _screen_results(stocks)
    assert [s.ticker for s in screener.dividend_growth_screener()] == ["B", "A"]
    assert [
        s.ticker for s in screener.dividend_growth_screener(sort_by="market_cap")
    ] == ["A", "B"]
    assert [s.ticker for s in screener.dividend_growth_screener(max_results=1)] == ["B"]

    assert [s.ticker for s in screener.etf_screener()] == ["B", "A"]
    assert [
        s.ticker
        for s in screener.etf_screener(sort_by="expense_ratio", sort_order="asc")
    ] == ["B", "A"]
    assert [s.ticker for s in screener.etf_screener(min_aum=200.0)] == ["B"]
    assert [s.ticker for s in screener.etf_screener(max_expense_ratio=0.2)] == ["B"]

    assert [s.ticker for s in screener.earnings_positive_surprise_screener()] == [
        "B",
        "A",
    ]
    screener.screen_stocks = _screen_results(stocks[::-1])
    assert [
        s.ticker
        for s in screener.earnings_positive_surprise_screener(sort_by="performance_1w")
    ] == ["A", "B"]


def test_trend_relative_volume_and_technical_screeners(screener):
    stocks = [
        make_stock_data("A", rsi=70.0, eps_growth_qtr=1.0, relative_volume=1.2),
        make_stock_data("B", rsi=30.0, eps_growth_qtr=5.0, relative_volume=3.0),
    ]
    screener.screen_stocks = _screen_results(stocks)
    assert [s.ticker for s in screener.trend_reversion_screener()] == ["B", "A"]
    assert [
        s.ticker
        for s in screener.trend_reversion_screener(
            sort_by="eps_growth_qoq", sort_order="desc"
        )
    ] == ["B", "A"]
    assert [
        s.ticker for s in screener.get_relative_volume_stocks(min_relative_volume=1.0)
    ] == ["B", "A"]
    assert (
        len(
            screener.technical_analysis_screener(
                rsi_min=20,
                rsi_max=80,
                price_vs_sma20="above",
                price_vs_sma50="below",
                price_vs_sma200="above",
                min_price=10,
                min_volume=100,
                sectors=["Technology"],
            )
        )
        == 2
    )
    filters = screener.screen_stocks.call_args.args[0]
    assert filters["sma20_above"] is True
    assert filters["sma50_below"] is True
    assert filters["sma200_above"] is True


def test_earnings_winners_sorting_and_upcoming(screener):
    stocks = [
        make_stock_data(
            "A",
            performance_1w=1.0,
            eps_growth_qtr=5.0,
            price_change=3.0,
            volume=300,
            earnings_date="2026-01-03",
            market_cap=300.0,
            target_price=175.0,
            volatility=0.8,
        ),
        make_stock_data(
            "B",
            performance_1w=5.0,
            eps_growth_qtr=1.0,
            price_change=1.0,
            volume=500,
            earnings_date="2026-01-02",
            market_cap=200.0,
            target_price=300.0,
            volatility=0.5,
        ),
        make_stock_data(
            "C",
            performance_1w=3.0,
            eps_growth_qtr=3.0,
            price_change=5.0,
            volume=100,
            earnings_date="2026-01-01",
            market_cap=100.0,
            target_price=100.0,
            volatility=1.0,
        ),
    ]
    screener.screen_stocks = _screen_results(stocks)
    assert [s.ticker for s in screener.earnings_winners_screener()] == ["B", "C", "A"]
    assert [
        s.ticker for s in screener.earnings_winners_screener(sort_by="eps_growth_qoq")
    ] == ["A", "C", "B"]
    assert [
        s.ticker for s in screener.earnings_winners_screener(sort_by="price_change")
    ] == ["C", "A", "B"]
    assert [s.ticker for s in screener.earnings_winners_screener(sort_by="volume")] == [
        "B",
        "A",
        "C",
    ]
    assert [s.ticker for s in screener.earnings_winners_screener(max_results=1)] == [
        "B"
    ]

    upcoming = screener.upcoming_earnings_screener(
        earnings_period="next_week",
        market_cap="smallover",
        min_price=10,
        min_avg_volume="o500",
        target_sectors=["Technology"],
        sort_by="earnings_date",
        max_results=2,
    )
    assert [u.ticker for u in upcoming] == ["C", "B"]
    for sort_by, sort_order, expected in (
        ("market_cap", "asc", ["C", "B", "A"]),
        ("target_price_upside", "asc", ["C", "A", "B"]),
        ("volatility", "asc", ["B", "A", "C"]),
        ("ticker", "desc", ["C", "B", "A"]),
    ):
        result = screener.upcoming_earnings_screener(
            sort_by=sort_by, sort_order=sort_order
        )
        assert [u.ticker for u in result] == expected, sort_by


def test_filter_builders_cover_optional_kwargs(screener):
    assert (
        screener._build_earnings_filters(earnings_date="this_week")["earnings_date"]
        == "this_week"
    )
    dividend = screener._build_dividend_growth_filters(
        market_cap="midover",
        min_dividend_yield=3,
        max_dividend_yield=6,
        min_dividend_growth=5,
        min_payout_ratio=20,
        max_payout_ratio=80,
        min_roe=10,
        max_debt_equity=1,
        max_pb_ratio=3,
        max_pe_ratio=20,
        eps_growth_5y_positive=False,
        eps_growth_qoq_positive=False,
        eps_growth_yoy_positive=False,
        sales_growth_5y_positive=False,
        sales_growth_qoq_positive=False,
        country="USA",
        stocks_only=False,
        sort_by="market_cap",
        sort_order="asc",
    )
    assert dividend["dividend_yield_max"] == 6
    assert dividend["debt_equity_max"] == 1
    assert (
        screener._build_etf_filters(min_aum=1, max_expense_ratio=0.2)["instrument_type"]
        == "etf"
    )
    assert (
        screener._build_earnings_positive_surprise_filters(
            min_price=5,
            growth_criteria={"min_eps_qoq_growth": 10},
            performance_criteria={"above_sma200": True},
        )["eps_growth_min"]
        == 10
    )
    winners = screener._build_earnings_winners_filters(
        earnings_date="thisweek",
        market_cap="large",
        min_price=10,
        min_avg_volume="o500",
        min_eps_growth_qoq=10,
        min_eps_revision=5,
        min_sales_growth_qoq=5,
        min_weekly_performance="5to-1w",
        sma200_filter=False,
        target_sectors=["Technology"],
    )
    assert winners["sectors"] == ["Technology"]
    upcoming = screener._build_upcoming_earnings_filters(
        earnings_period="next_week",
        market_cap="smallover",
        min_price=10,
        min_avg_volume="o500",
        target_sectors=["Technology"],
    )
    assert upcoming["earnings_date"] == "next_week"
    assert (
        screener._build_trend_reversion_filters(
            eps_growth_qoq=1,
            revenue_growth_qoq=2,
            rsi_max=40,
            sectors=["Technology"],
            exclude_sectors=["Energy"],
        )["rsi_max"]
        == 40
    )
    assert (
        screener._build_relative_volume_filters(
            min_relative_volume=1.5, min_price=5, sectors=["Technology"]
        )["price_min"]
        == 5
    )


def test_screener_errors_propagate_auth_and_return_empty(screener):
    screener.screen_stocks = Mock(side_effect=FinvizAuthenticationError("auth"))
    with pytest.raises(FinvizAuthenticationError):
        screener.earnings_winners_screener()
    with pytest.raises(FinvizAuthenticationError):
        screener.upcoming_earnings_screener()

    screener.screen_stocks = Mock(side_effect=RuntimeError("boom"))
    assert screener.earnings_winners_screener() == []
    assert screener.upcoming_earnings_screener() == []
