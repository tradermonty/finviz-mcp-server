"""Offline tests for FinvizSectorAnalysisClient CSV parsing and filters."""

from unittest.mock import Mock

import pandas as pd
import pytest

from src.finviz_client.base import FinvizAuthenticationError
from src.finviz_client.sector_analysis import FinvizSectorAnalysisClient


@pytest.fixture
def client():
    return FinvizSectorAnalysisClient(api_key="synthetic-sector-key")


def test_sector_performance_parsing_and_filter(client):
    frame = pd.DataFrame(
        [
            {
                "Name": "Technology",
                "Market Cap": "$10T",
                "P/E": "30",
                "Dividend Yield": "0.5%",
                "Change": "1.2%",
                "Stocks": "500",
            },
            {
                "Name": "Energy",
                "Market Cap": "$2T",
                "P/E": "10",
                "Change": "-0.5%",
                "Stocks": "100",
            },
        ]
    )
    client._fetch_csv_from_url = Mock(return_value=frame)
    data = client.get_sector_performance(sectors=["Technology"])
    assert len(data) == 1
    assert data[0]["name"] == "Technology"
    assert data[0]["market_cap"] == "$10T"

    client._fetch_csv_from_url = Mock(return_value=pd.DataFrame())
    assert client.get_sector_performance() == []
    client._fetch_csv_from_url = Mock(side_effect=FinvizAuthenticationError("auth"))
    with pytest.raises(FinvizAuthenticationError):
        client.get_sector_performance()


def test_industry_and_country_performance_parsing_and_filters(client):
    frame = pd.DataFrame(
        [
            {
                "Industry": "Software",
                "1D %": "1.5%",
                "1W %": "-2%",
                "1M %": "N/A",
                "Stocks": "1,200",
            },
            {
                "Industry": "Banks",
                "1D %": 0.5,
                "1W %": "-",
                "1M %": "3.0%",
                "Stocks": 50,
            },
        ]
    )
    client._fetch_csv_from_url = Mock(return_value=frame)
    industries = client.get_industry_performance(industries=["Software"])
    assert len(industries) == 1
    assert industries[0]["industry"] == "Software"
    assert industries[0]["performance_1d"] == 1.5
    assert industries[0]["performance_1w"] == -2.0
    assert industries[0]["stock_count"] == 1200

    country_frame = pd.DataFrame(
        [
            {
                "Country": "USA",
                "1D %": "1%",
                "1W %": "2%",
                "Stocks": "100",
            },
            {
                "Country": "Japan",
                "1D %": "0.5%",
                "1W %": "1%",
                "Stocks": "50",
            },
        ]
    )
    client._fetch_csv_from_url = Mock(return_value=country_frame)
    countries = client.get_country_performance(countries=["Japan"])
    assert len(countries) == 1
    assert countries[0]["country"] == "Japan"

    client._fetch_csv_from_url = Mock(return_value=pd.DataFrame())
    assert client.get_industry_performance() == []
    assert client.get_country_performance() == []


def test_sector_specific_industry_and_capitalization(client):
    frame = pd.DataFrame([{"Industry": "Software", "1D %": "1%", "Stocks": "10"}])
    client._fetch_csv_from_url = Mock(return_value=frame)
    industries = client.get_sector_specific_industry_performance("Technology")
    assert industries[0]["parent_sector"] == "Technology"
    assert client._fetch_csv_from_url.call_args.args[1]["sg"] == "technology"

    cap_frame = pd.DataFrame(
        [
            {
                "Name": "Large Cap",
                "Market Cap": "$20T",
                "P/E": "20",
                "Change": "1%",
                "Stocks": "500",
            }
        ]
    )
    client._fetch_csv_from_url = Mock(return_value=cap_frame)
    caps = client.get_capitalization_performance()
    assert caps[0]["capitalization"] == "Large Cap"

    client._fetch_csv_from_url = Mock(return_value=pd.DataFrame())
    assert client.get_sector_specific_industry_performance("Energy") == []
    assert client.get_capitalization_performance() == []


def test_parse_helpers_handle_bad_values(client):
    assert client._safe_parse_percentage(None) == 0.0
    assert client._safe_parse_percentage("N/A") == 0.0
    assert client._safe_parse_percentage("12.5%") == 12.5
    assert client._safe_parse_percentage(3) == 3.0
    assert client._safe_parse_percentage("bad") == 0.0
    assert client._safe_parse_number(None) == 0
    assert client._safe_parse_number("1,234") == 1234
    assert client._safe_parse_number("1,234.5") == 1234
    assert client._safe_parse_number(7) == 7
    assert client._safe_parse_number("bad") == 0

    assert client._parse_sector_performance_from_csv(pd.Series({"Name": ""})) is None
    assert (
        client._parse_industry_performance_from_csv(pd.Series({"Industry": ""})) is None
    )
    assert (
        client._parse_country_performance_from_csv(pd.Series({"Country": ""})) is None
    )
    assert (
        client._parse_capitalization_performance_from_csv(pd.Series({"Name": ""}))
        is None
    )


def test_sector_unexpected_error_returns_empty(client):
    client._fetch_csv_from_url = Mock(side_effect=RuntimeError("boom"))
    assert client.get_sector_performance() == []
    assert client.get_industry_performance() == []
    assert client.get_country_performance() == []
    assert client.get_sector_specific_industry_performance("Technology") == []
    assert client.get_capitalization_performance() == []
