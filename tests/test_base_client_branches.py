"""Branch coverage for the Finviz client internals."""

from types import SimpleNamespace
from unittest.mock import Mock

import pandas as pd
import pytest

from src.finviz_client.base import FinvizClient, FinvizDataError


def test_make_request_retries_zero_raises():
    client = FinvizClient(api_key="synthetic-key")
    with pytest.raises(Exception, match="Max retries exceeded"):
        client._make_request("https://example.test/export", retries=0)


def test_screen_product_rejects_unknown_product():
    with pytest.raises(FinvizDataError, match="instrument_type"):
        FinvizClient._screen_product({"instrument_type": "bad"})


def test_read_screener_csv_rejects_empty_text():
    with pytest.raises(FinvizDataError, match="no CSV headers"):
        FinvizClient._read_screener_csv("", "stocks")


def test_read_screener_csv_rejects_etf_in_stock_export():
    text = (
        "Ticker,Company,Price,Sector,Industry,Security Type\n"
        "AAPL,Apple,10,Tech,Hardware,Exchange Traded Fund\n"
    )
    with pytest.raises(FinvizDataError, match="stock export returned an ETF"):
        FinvizClient._read_screener_csv(text, "stocks")


def test_fetch_ticker_fundamentals_empty_tickers():
    client = FinvizClient(api_key="synthetic-key")
    assert client._fetch_ticker_fundamentals({"t": " , "}).empty


def test_clean_numeric_value_variants():
    client = FinvizClient(api_key="synthetic-key")
    assert client._clean_numeric_value("abc%") is None
    assert client._clean_numeric_value("$1,000") == 1000.0
    assert client._clean_numeric_value("abcB") is None
    assert client._clean_numeric_value("1,500.5") == 1500.5
    assert client._clean_numeric_value("42") == 42
    assert client._clean_numeric_value("N/A") is None


def test_get_stock_data_paths(monkeypatch):
    client = FinvizClient(api_key="synthetic-key")
    df = pd.DataFrame(
        [
            {
                "Ticker": "AAPL",
                "Company": "Apple",
                "Sector": "Tech",
                "Industry": "HW",
                "Price": 100.0,
            }
        ]
    )
    monkeypatch.setattr(
        client, "_fetch_csv_from_url", lambda url, params=None: pd.DataFrame()
    )
    assert client.get_stock_data("AAPL") is None
    monkeypatch.setattr(client, "_fetch_csv_from_url", lambda url, params=None: df)
    data = client.get_stock_data("AAPL")
    assert data.ticker == "AAPL"
    monkeypatch.setattr(
        client, "_fetch_csv_from_url", Mock(side_effect=RuntimeError("boom"))
    )
    assert client.get_stock_data("AAPL") is None


def test_screen_stocks_row_parse_failure_and_unexpected_error(monkeypatch):
    client = FinvizClient(api_key="synthetic-key")
    df = pd.DataFrame([{"Ticker": "AAPL", "Company": "Apple", "Price": 1.0}])
    monkeypatch.setattr(client, "_fetch_csv_data", lambda filters: df)
    monkeypatch.setattr(
        client, "_parse_stock_data_from_csv", Mock(side_effect=RuntimeError("bad"))
    )
    assert client.screen_stocks({"market_cap": "smallover"}) == []
    monkeypatch.setattr(
        client, "_fetch_csv_data", Mock(side_effect=RuntimeError("boom"))
    )
    assert client.screen_stocks({"market_cap": "smallover"}) == []


def test_screen_stocks_raw_error_paths(monkeypatch):
    client = FinvizClient(api_key="synthetic-key")
    df = pd.DataFrame([{"Ticker": "AAPL"}])
    monkeypatch.setattr(client, "_fetch_csv_from_url", lambda url, params=None: df)
    monkeypatch.setattr(
        client, "_parse_stock_data_from_csv", Mock(side_effect=RuntimeError("bad"))
    )
    assert client.screen_stocks_raw("cap_small") == []

    with pytest.raises(FinvizDataError, match="missing required columns"):
        client.screen_stocks_raw("cap_small", required_columns=("Ticker", "Missing"))

    monkeypatch.setattr(
        client, "_fetch_csv_from_url", Mock(side_effect=RuntimeError("boom"))
    )
    assert client.screen_stocks_raw("cap_small") == []
    with pytest.raises(FinvizDataError, match="Failed to read"):
        client.screen_stocks_raw("cap_small", required_columns=("Ticker",))


def test_fetch_csv_from_url_invalid_product_and_empty_quote(monkeypatch):
    client = FinvizClient(api_key="synthetic-key")
    with pytest.raises(FinvizDataError, match="Invalid Finviz screener product"):
        client._fetch_csv_from_url(client.EXPORT_URL, {"type": "bad"})
    response = SimpleNamespace(status_code=200, text="", raise_for_status=lambda: None)
    monkeypatch.setattr(client, "_make_request", lambda url, params=None: response)
    assert client._fetch_csv_from_url(client.QUOTE_EXPORT_URL, {}).empty


def test_parse_stock_data_reads_earnings_and_boolean_columns():
    client = FinvizClient(api_key="synthetic-key")
    row = pd.Series(
        {
            "Ticker": "AAPL",
            "Company": "Apple",
            "Sector": "Technology",
            "Industry": "Hardware",
            "Price": 100.0,
            "Earnings Date": "2026-01-02",
            "Optionable": "Yes",
            "Shortable": "No",
        }
    )
    data = client._parse_stock_data_from_csv(row)
    assert data.earnings_date == "2026-01-02"
    assert data.optionable is True
    assert data.shortable is False


def test_get_stock_fundamentals_full_fields_and_error(monkeypatch):
    client = FinvizClient(api_key="synthetic-key")
    df = pd.DataFrame(
        [{"Ticker": "AAPL", "Company": "Apple", "Price": 100.0, "P/E": 20.0}]
    )
    monkeypatch.setattr(client, "_fetch_ticker_fundamentals", lambda params: df)
    result = client.get_stock_fundamentals("AAPL")
    assert result["ticker"] == "AAPL"
    monkeypatch.setattr(
        client, "_fetch_ticker_fundamentals", Mock(side_effect=RuntimeError("boom"))
    )
    assert client.get_stock_fundamentals("AAPL") is None
