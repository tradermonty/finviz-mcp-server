"""Behavior coverage for server tool branches and error paths."""

from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from src import server as server_module
from tests.factories import make_news_data, make_stock_data

FULL_DICT = {
    "ticker": "AAPL",
    "company": "Apple Inc",
    "sector": "Technology",
    "industry": "Consumer Electronics",
    "country": "USA",
    "market_cap": 1500000.0,
    "price": 150.0,
    "volume": 1000000,
    "average_volume": 900000,
    "p_e": 25.0,
    "forward_p_e": 20.0,
    "peg": 1.2,
    "p_s": 5.0,
    "p_b": 6.0,
    "eps_ttm": 6.0,
    "dividend_yield": 0.6,
    "performance_week": 2.0,
    "performance_month": 5.0,
    "performance_quarter": 8.0,
    "performance_half_year": 12.0,
    "performance_ytd": 15.0,
    "performance_year": 20.0,
    "earnings_date": "2026-01-02",
    "eps_surprise": 4.5,
    "revenue_surprise": 3.0,
    "eps_growth_quarter_over_quarter": 10.0,
    "sales_growth_quarter_over_quarter": 8.0,
    "relative_strength_index_14": 55.0,
    "beta": 1.1,
    "volatility_week": 2.0,
    "relative_volume": 1.2,
    "20_day_simple_moving_average": 145.0,
    "50_day_simple_moving_average": 140.0,
    "200_day_simple_moving_average": 130.0,
    "52_week_high": 180.0,
    "52_week_low": 110.0,
    "aum": "100B",
}


def _text(result):
    return result[0].text


def test_stock_fundamentals_full_report_dict(monkeypatch):
    client = Mock()
    client.get_stock_fundamentals.return_value = dict(FULL_DICT)
    monkeypatch.setattr(server_module, "finviz_client", client)
    text = _text(server_module.get_stock_fundamentals("AAPL"))
    for expected in (
        "Basic Information",
        "Valuation Metrics",
        "Performance:",
        "Earnings Data",
        "Technical Indicators",
        "Data Coverage",
        "All Available Fields",
    ):
        assert expected in text


@pytest.mark.parametrize(
    "market_cap,expected",
    [
        (1500000.0, "$1.50T"),
        (50000.0, "$50.00B"),
        (500.0, "$500.00M"),
        (0.5, "$500,000"),
    ],
)
def test_stock_fundamentals_market_cap_formats(monkeypatch, market_cap, expected):
    client = Mock()
    client.get_stock_fundamentals.return_value = dict(FULL_DICT, market_cap=market_cap)
    monkeypatch.setattr(server_module, "finviz_client", client)
    text = _text(server_module.get_stock_fundamentals("AAPL"))
    assert "Market Cap" in text
    assert expected in text


def test_stock_fundamentals_non_numeric_values(monkeypatch):
    client = Mock()
    client.get_stock_fundamentals.return_value = dict(
        FULL_DICT, market_cap="N/A", p_e="N/A", beta="N/A"
    )
    monkeypatch.setattr(server_module, "finviz_client", client)
    text = _text(server_module.get_stock_fundamentals("AAPL"))
    assert "N/A" in text


def test_stock_fundamentals_full_report_object(monkeypatch):
    client = Mock()
    client.get_stock_fundamentals.return_value = make_stock_data("AAPL")
    monkeypatch.setattr(server_module, "finviz_client", client)
    text = _text(server_module.get_stock_fundamentals("AAPL"))
    assert "AAPL" in text
    assert "Data Coverage" in text


def test_stock_fundamentals_invalid_ticker():
    with pytest.raises(ValueError, match="Invalid ticker"):
        server_module.get_stock_fundamentals("bad!")


def test_multiple_stock_fundamentals_table_branches(monkeypatch):
    results = [
        {
            "ticker": "AAA",
            "company": "A" * 20,
            "sector": "Tech",
            "price": 10.0,
            "market_cap": 1500000.0,
            "p_e": 10.0,
            "volume": 1500,
            "change": 1.5,
            "performance_week": 2.0,
            "eps_surprise": 3.0,
        },
        {
            "ticker": "BBB",
            "company": "B",
            "sector": "Tech",
            "price": 20.0,
            "market_cap": 500.0,
            "p_e": 12.0,
            "volume": 500,
            "change": -1.0,
            "performance_week": -2.0,
            "eps_surprise": 1.0,
        },
        {
            "ticker": "CCC",
            "company": "C",
            "sector": "Tech",
            "price": 30.0,
            "market_cap": 0.5,
            "p_e": 15.0,
            "volume": 1000000,
            "change": 0.5,
            "performance_week": 1.0,
            "eps_surprise": 0.0,
        },
        SimpleNamespace(ticker="DDD", company="D", price=5.0),
    ]
    client = Mock()
    client.get_multiple_stocks_fundamentals.return_value = results
    monkeypatch.setattr(server_module, "finviz_client", client)
    text = _text(
        server_module.get_multiple_stocks_fundamentals(["AAA", "BBB", "CCC", "DDD"])
    )
    assert "AAA" in text
    assert "..." in text
    assert "DDD" in text


def test_multiple_fundamentals_validation_errors():
    with pytest.raises(ValueError, match="No tickers"):
        server_module.get_multiple_stocks_fundamentals([])
    with pytest.raises(ValueError, match="Invalid tickers"):
        server_module.get_multiple_stocks_fundamentals(["bad!"])
    with pytest.raises(ValueError, match="Invalid data fields"):
        server_module.get_multiple_stocks_fundamentals(["AAPL"], ["bad_field"])


def test_fixed_screener_empty_results(monkeypatch):
    screener = Mock()
    for name in (
        "volume_surge_screener",
        "trend_reversion_screener",
        "uptrend_screener",
        "etf_screener",
        "etf_screener",
        "earnings_premarket_screener",
        "earnings_afterhours_screener",
        "earnings_trading_screener",
        "earnings_winners_screener",
        "earnings_screener",
    ):
        getattr(screener, name).return_value = []
    monkeypatch.setattr(server_module, "finviz_screener", screener)

    assert "No stocks found matching the fixed volume surge criteria." in _text(
        server_module.volume_surge_screener()
    )
    assert "No trend reversal candidates found." in _text(
        server_module.trend_reversion_screener()
    )
    assert "No stocks found matching the fixed uptrend criteria." in _text(
        server_module.uptrend_screener()
    )
    assert "No ETFs found matching criteria." in _text(server_module.etf_screener())
    assert "No stocks found matching the fixed premarket earnings criteria." in _text(
        server_module.earnings_premarket_screener()
    )
    assert "No stocks found matching the fixed afterhours earnings criteria." in _text(
        server_module.earnings_afterhours_screener()
    )
    assert "No stocks found matching the specified earnings trading criteria." in _text(
        server_module.earnings_trading_screener()
    )
    assert "No earnings winners found matching the criteria." in _text(
        server_module.earnings_winners_screener()
    )


def test_earnings_trading_screener_ticker_lines(monkeypatch):
    screener = Mock()
    screener.earnings_trading_screener.return_value = [
        make_stock_data(f"T{i}") for i in range(12)
    ]
    monkeypatch.setattr(server_module, "finviz_screener", screener)
    text = _text(server_module.earnings_trading_screener())
    assert "Detected Tickers:" in text
    assert "T0 | T1" in text


def test_news_tools_empty_and_validation(monkeypatch):
    with pytest.raises(ValueError, match="Invalid tickers"):
        server_module.get_stock_news("bad!", 7)
    with pytest.raises(ValueError, match="Invalid days_back"):
        server_module.get_stock_news("AAPL", 0)

    news = Mock()
    news.get_stock_news.return_value = []
    news.get_market_news.return_value = []
    news.get_sector_news.return_value = []
    monkeypatch.setattr(server_module, "finviz_news", news)
    assert "No news found for AAPL" in _text(server_module.get_stock_news("AAPL"))
    assert "No market news found" in _text(server_module.get_market_news())
    assert "No news found for Technology sector" in _text(
        server_module.get_sector_news("Technology")
    )

    news.get_stock_news.return_value = [make_news_data("AAPL")]
    text = _text(server_module.get_stock_news(["AAPL", "MSFT"]))
    assert "News for AAPL, MSFT" in text
