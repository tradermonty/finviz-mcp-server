"""Offline tests for formatter utilities."""

from src.models import SectorPerformance
from src.utils.formatters import (
    create_ascii_table,
    format_earnings_summary,
    format_field_value,
    format_large_number,
    format_news_summary,
    format_screening_result_summary,
    format_sector_performance,
    format_stock_data_table,
)
from tests.factories import (
    make_news_data,
    make_sector_performance,
    make_stock_data,
)


def test_large_number_and_field_value_branches():
    assert format_large_number(2_500_000_000) == "2.50B"
    assert format_large_number(2_500_000) == "2.50M"
    assert format_large_number(2_500) == "2.50K"
    assert format_large_number(500) == "500"
    assert format_field_value("price", 12.5) == "$12.50"
    assert format_field_value("price", "12.5") == "12.5"
    assert format_field_value("price_change", 1.25) == "1.25%"
    assert format_field_value("volume", 1500) == "1.50K"
    assert format_field_value("pe_ratio", 20) == "20.00x"
    assert format_field_value("ticker", None) == "N/A"
    assert format_field_value("ticker", "AAPL") == "AAPL"


def test_ascii_table_and_stock_table():
    assert create_ascii_table([], []) == ""
    assert create_ascii_table(["A"], []) == ""
    table = create_ascii_table(["Ticker", "Price"], [["AAPL", "150.00"]])
    assert "Ticker" in table and "AAPL" in table
    stocks = [make_stock_data("AAPL"), make_stock_data("MSFT", price=200.0)]
    formatted = format_stock_data_table(stocks, ["ticker", "price", "custom"])
    assert "AAPL" in formatted and "MSFT" in formatted
    assert format_stock_data_table([]) == "No stocks found."
    assert "AAPL" in format_stock_data_table(stocks)


def test_earnings_summary_and_empty():
    assert format_earnings_summary([]) == "No earnings data found."
    stocks = [
        make_stock_data("AAPL", eps_surprise=5.0),
        make_stock_data("MSFT", sector=None, eps_surprise=-1.0),
        make_stock_data("NVDA", eps_surprise=None),
    ]
    summary = format_earnings_summary(stocks)
    assert "Positive: 1" in summary
    assert "Negative: 1" in summary
    assert "Unknown: 1" in summary


def test_sector_performance_formatter():
    assert format_sector_performance([]) == "No sector performance data found."
    sectors = [
        make_sector_performance("Technology"),
        SectorPerformance(
            sector="Energy",
            performance_1d=0,
            performance_1w=0,
            performance_1m=0,
            performance_3m=0,
            performance_6m=0,
            performance_1y=0,
            stock_count=10,
        ),
    ]
    text = format_sector_performance(sectors)
    assert "Technology" in text and "Energy" in text


def test_news_summary_formatter():
    assert format_news_summary([]) == "No news found."
    news = [make_news_data("AAPL"), make_news_data("MSFT", category="earnings")]
    text = format_news_summary(news)
    assert "AAPL" in text
    assert "earnings" in text


def test_screening_result_summary():
    stocks = [make_stock_data("AAPL"), make_stock_data("MSFT", price=200.0)]
    text = format_screening_result_summary(
        stocks, {"market_cap": "large", "min_price": 10, "empty": None}
    )
    assert "Total stocks found: 2" in text
    assert "market_cap: large" in text
    assert "Price range" in text
    assert "Average volume" in text

    empty = format_screening_result_summary([], {"sector": "Technology"})
    assert "Total stocks found: 0" in empty
    assert "Statistics:" not in empty
