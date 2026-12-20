"""Offline coverage for server-side formatting helpers and sector tools."""

from unittest.mock import Mock

from src import server as server_module
from src.models import UpcomingEarningsData
from tests.factories import make_stock_data


def _upcoming(ticker, date, **overrides):
    data = dict(
        ticker=ticker,
        company_name=f"{ticker} Inc.",
        sector="Technology",
        industry="Software",
        earnings_date=date,
        earnings_timing="after",
        current_price=100.0,
        market_cap=1000.0,
        pe_ratio=20.0,
        target_price=120.0,
        target_price_upside=20.0,
        analyst_recommendation="Buy",
        volatility=0.5,
        short_interest=2.0,
        avg_volume=1000,
        performance_1w=1.0,
        performance_1m=2.0,
        rsi=55.0,
    )
    data.update(overrides)
    return UpcomingEarningsData(**data)


def test_generate_finviz_url_variants():
    assert "cap_smallover" in server_module._generate_finviz_url(
        "smallover", "thisweek"
    )
    assert "earningsdate_01-02-2026x01-03-2026" in server_module._generate_finviz_url(
        "large", "01-02-2026x01-03-2026"
    )
    url = server_module._generate_finviz_url(
        None, {"start": "2026-01-02", "end": "2026-01-03"}
    )
    assert "earningsdate_" in url


def test_earnings_winners_list_formatter():
    stocks = [
        make_stock_data(
            "AAPL", earnings_date="2026-01-02", eps_surprise=5.0, revenue_surprise=2.0
        ),
        make_stock_data(
            "MSFT", earnings_date="2026-01-02", eps_surprise=-1.0, revenue_surprise=1.0
        ),
    ]
    params = {
        "earnings_date": "thisweek",
        "market_cap": "smallover",
        "min_eps_growth_qoq": 10,
        "min_eps_revision": 5,
        "min_sales_growth_qoq": 5,
        "min_avg_volume": "o500",
        "min_price": 10,
        "min_weekly_performance": "5to-1w",
        "max_results": 50,
    }
    lines = server_module._format_earnings_winners_list(stocks, params)
    text = "\n".join(lines)
    assert "AAPL" in text and "MSFT" in text
    assert "finviz.com/screener/stocks" in text
    assert server_module._format_earnings_winners_list([], params)


def test_upcoming_earnings_and_calendar_formatters():
    stocks = [
        _upcoming("AAPL", "2026-01-02"),
        _upcoming(
            "MSFT",
            "2026-01-01",
            current_price=None,
            target_price=None,
            target_price_upside=None,
            pe_ratio=None,
            market_cap=None,
            analyst_recommendation=None,
            volatility=None,
            short_interest=None,
            avg_volume=None,
            performance_1w=None,
            performance_1m=None,
            rsi=None,
        ),
        _upcoming("NVDA", "Unknown"),
    ]
    list_text = "\n".join(server_module._format_upcoming_earnings_list(stocks))
    assert "AAPL" in list_text and "MSFT" in list_text
    assert "Additional Metrics" in list_text
    calendar_text = "\n".join(server_module._format_earnings_calendar(stocks))
    assert "2026-01-02" in calendar_text
    assert "Unknown" in calendar_text


def test_earnings_event_list_formatters():
    stocks = [
        make_stock_data(
            "AAPL",
            premarket_change_percent=3.0,
            afterhours_change_percent=4.0,
            eps_surprise=5.0,
            revenue_surprise=2.0,
        ),
        make_stock_data(
            "MSFT",
            price_change=None,
            premarket_change_percent=None,
            afterhours_change_percent=None,
            eps_surprise=None,
            revenue_surprise=None,
        ),
    ]
    params = {"market_cap": "largeover", "min_price": 10, "min_avg_volume": 100000}
    for formatter in (
        server_module._format_earnings_premarket_list,
        server_module._format_earnings_afterhours_list,
        server_module._format_earnings_trading_list,
    ):
        text = "\n".join(formatter(stocks, params))
        assert "AAPL" in text
        assert formatter([], params)


def test_get_moving_average_position(monkeypatch):
    monkeypatch.setattr(
        server_module.finviz_client,
        "get_stock_fundamentals",
        Mock(
            return_value={
                "price": "100",
                "20_day_simple_moving_average": "5.0%",
                "50_day_simple_moving_average": "-2.0%",
                "200_day_simple_moving_average": "95",
            }
        ),
    )
    result = server_module.get_moving_average_position("AAPL")
    text = result[0].text
    assert "AAPL" in text
    assert "20-Day SMA" in text
    assert "compared to price" in text

    monkeypatch.setattr(
        server_module.finviz_client,
        "get_stock_fundamentals",
        Mock(return_value=None),
    )
    assert "No data found" in server_module.get_moving_average_position("AAPL")[0].text


def test_sector_and_capitalization_server_tools(monkeypatch):
    fake = Mock()
    fake.get_industry_performance.return_value = [
        {
            "industry": "Software",
            "market_cap": "1T",
            "pe_ratio": "30",
            "change": "1%",
            "stocks": "10",
        }
    ]
    fake.get_country_performance.return_value = [
        {
            "country": "USA",
            "market_cap": "20T",
            "pe_ratio": "20",
            "change": "1%",
            "stocks": "100",
        }
    ]
    fake.get_sector_specific_industry_performance.return_value = [
        {
            "industry": "Software",
            "market_cap": "1T",
            "pe_ratio": "30",
            "change": "1%",
            "stocks": "10",
        }
    ]
    fake.get_capitalization_performance.return_value = [
        {
            "capitalization": "Large",
            "market_cap": "20T",
            "pe_ratio": "20",
            "change": "1%",
            "stocks": "100",
        }
    ]
    monkeypatch.setattr(server_module, "finviz_sector", fake)

    assert "Software" in server_module.get_industry_performance()[0].text
    assert "USA" in server_module.get_country_performance()[0].text
    assert (
        "Technology"
        in server_module.get_sector_specific_industry_performance("technology")[0].text
    )
    assert "Large" in server_module.get_capitalization_performance()[0].text

    fake.get_industry_performance.return_value = []
    fake.get_country_performance.return_value = []
    fake.get_sector_specific_industry_performance.return_value = []
    fake.get_capitalization_performance.return_value = []
    assert "No industry" in server_module.get_industry_performance()[0].text
    assert "No country" in server_module.get_country_performance()[0].text
    assert (
        "No industry"
        in server_module.get_sector_specific_industry_performance("technology")[0].text
    )
    assert "No capitalization" in server_module.get_capitalization_performance()[0].text


def test_share_class_fundamentals_reach_client(monkeypatch):
    client = Mock()
    client.get_stock_fundamentals.return_value = None
    client.get_multiple_stocks_fundamentals.return_value = []
    monkeypatch.setattr(server_module, "finviz_client", client)

    server_module.get_stock_fundamentals("BRK-B")
    client.get_stock_fundamentals.assert_called_once_with("BRK-B", None)
    symbols = ["AAPL", "BF-A", "BRK-B"]
    server_module.get_multiple_stocks_fundamentals(symbols)
    client.get_multiple_stocks_fundamentals.assert_called_once_with(symbols, None)
