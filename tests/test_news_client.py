"""Offline tests for FinvizNewsClient parsing and request behavior."""

from datetime import datetime, timedelta
from unittest.mock import Mock

import pandas as pd
import pytest

from src.finviz_client.base import FinvizAuthenticationError
from src.finviz_client.news import FinvizNewsClient


@pytest.fixture
def client():
    return FinvizNewsClient(api_key="synthetic-news-key")


def _news_frame(url_column="URL"):
    return pd.DataFrame(
        [
            {
                "Title": "Company earnings beat estimates",
                "Source": "Example Wire",
                url_column: "https://example.test/earnings",
                "Date": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            },
            {
                "Title": "Analyst upgrade after guidance",
                "Source": "Example Analyst",
                url_column: "https://example.test/upgrade",
                "Date": datetime.now().strftime("%Y-%m-%d"),
            },
        ]
    )


def test_parse_news_date_formats(client):
    assert client._parse_news_date_from_csv("") is None
    assert client._parse_news_date_from_csv("-") is None
    assert client._parse_news_date_from_csv("2026-01-02T15:30:00Z").year == 2026
    assert client._parse_news_date_from_csv("2026-01-02 15:30:00").year == 2026
    assert client._parse_news_date_from_csv("2026-01-02").month == 1
    assert client._parse_news_date_from_csv("01/02/2026").day == 2
    assert client._parse_news_date_from_csv("01-02-2026").year == 2026
    assert client._parse_news_date_from_csv("not-a-date") is None


def test_parse_human_news_dates(client):
    assert client._parse_news_date("").__class__ is type(None)
    assert client._parse_news_date("Today 08:00AM").date() == datetime.now().date()
    assert (
        client._parse_news_date("Yesterday 08:00AM").date()
        == (datetime.now() - timedelta(days=1)).date()
    )
    assert client._parse_news_date("08:00AM").date() == datetime.now().date()
    parsed = client._parse_news_date("Dec-29-23 08:00AM")
    assert (parsed.year, parsed.month, parsed.day) == (2023, 12, 29)
    assert client._parse_news_date("weird-date").year >= 2024


def test_categorize_news_keywords(client):
    assert client._categorize_news("Earnings revenue beat") == "earnings"
    assert client._categorize_news("Analyst upgrade rating") == "analyst"
    assert client._categorize_news("CEO insider sale") == "insider"
    assert client._categorize_news("Company merger deal") == "merger"
    assert client._categorize_news("FDA approval clinical trial") == "regulatory"
    assert (
        client._categorize_news("Dividend increase and buyback") == "corporate_action"
    )
    assert client._categorize_news("General market update") == "general"


def test_extract_news_source_variants(client):
    span = Mock()
    span.get_text.return_value = "Wire"
    element = Mock()
    element.find.return_value = span
    assert client._extract_news_source(element) == "Wire"

    element.find.return_value = None
    element.get_text.return_value = "Headline (Example Source)"
    assert client._extract_news_source(element) == "Example Source"

    element.get_text.return_value = "No source here"
    assert client._extract_news_source(element) == "Finviz"

    element.find.side_effect = RuntimeError("bad element")
    assert client._extract_news_source(element) == "Unknown"


def test_parse_news_row_filters_old_items(client):
    row = pd.Series(
        {
            "Title": "Earnings beat",
            "Source": "Wire",
            "URL": "https://example.test/a",
            "Date": datetime.now().strftime("%Y-%m-%d"),
        }
    )
    parsed = client._parse_news_from_csv(
        row, "AAPL", datetime.now() - timedelta(days=7)
    )
    assert parsed is not None
    assert parsed.ticker == "AAPL"
    assert parsed.category == "earnings"

    old = pd.Series(
        {
            "Title": "Old news",
            "Source": "Wire",
            "URL": "https://example.test/old",
            "Date": "2020-01-01",
        }
    )
    assert (
        client._parse_news_from_csv(old, "AAPL", datetime.now() - timedelta(days=7))
        is None
    )

    bad = pd.Series({"Title": "Bad", "Source": "Wire", "URL": "", "Date": ""})
    assert client._parse_news_from_csv(bad, "AAPL", datetime.now()) is None


@pytest.mark.parametrize("url_column", ["URL", "Url", "Link"])
def test_get_stock_news_parses_and_forwards_filter(client, url_column):
    fetch = Mock(return_value=_news_frame(url_column))
    client._fetch_csv_from_url = fetch
    results = client.get_stock_news(["AAPL", "MSFT"], days_back=7, news_type="earnings")
    assert [item.url for item in results] == [
        "https://example.test/earnings",
        "https://example.test/upgrade",
    ]
    assert results[0].ticker == "AAPL,MSFT"
    args = fetch.call_args.args
    assert args[0] == client.NEWS_EXPORT_URL
    assert args[1]["t"] == "AAPL,MSFT"
    assert args[1]["filter"] == "earnings"


def test_get_stock_news_empty_invalid_and_auth_error(client):
    client._fetch_csv_from_url = Mock(return_value=pd.DataFrame())
    assert client.get_stock_news("AAPL") == []
    client._fetch_csv_from_url.reset_mock()
    assert client.get_stock_news("bad!") == []
    client._fetch_csv_from_url.assert_not_called()
    client._fetch_csv_from_url = Mock(side_effect=FinvizAuthenticationError("auth"))
    with pytest.raises(FinvizAuthenticationError):
        client.get_stock_news("AAPL")


def test_market_and_sector_news_limit_and_empty(client):
    client._fetch_csv_from_url = Mock(return_value=_news_frame())
    market = client.get_market_news(days_back=3, max_items=1)
    assert len(market) == 1
    assert market[0].ticker == "MARKET"
    sector = client.get_sector_news("Technology", days_back=5, max_items=1)
    assert len(sector) == 1
    assert sector[0].ticker == "SECTOR_Technology"
    assert client._fetch_csv_from_url.call_args.args[1]["sec"] == "technology"

    client._fetch_csv_from_url = Mock(return_value=pd.DataFrame())
    assert client.get_market_news() == []
    assert client.get_sector_news("Energy") == []


def test_news_unexpected_error_returns_empty(client):
    client._fetch_csv_from_url = Mock(side_effect=RuntimeError("boom"))
    assert client.get_stock_news("AAPL") == []
    assert client.get_market_news() == []
    assert client.get_sector_news("Technology") == []
