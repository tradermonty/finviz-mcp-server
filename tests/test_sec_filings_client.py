"""Offline tests for FinvizSECFilingsClient parsing, filtering, and summary."""

from datetime import datetime, timedelta
from unittest.mock import Mock

import pytest

from src.finviz_client.base import FinvizAuthenticationError
from src.finviz_client.sec_filings import FinvizSECFilingsClient


@pytest.fixture
def client():
    return FinvizSECFilingsClient(api_key="synthetic-sec-key")


def _response(text):
    response = Mock()
    response.status_code = 200
    response.text = text
    response.raise_for_status.return_value = None
    return response


def _csv(rows=None):
    if rows is None:
        recent = datetime.now().strftime("%m/%d/%y")
        older = (datetime.now() - timedelta(days=400)).strftime("%Y-%m-%d")
        rows = [
            "Filing Date,Report Date,Form,Description,Filing,Document",
            f"{recent},{recent},10-K,Annual report,https://example.test/f1,https://example.test/d1",
            f"{recent},{recent},10-Q,Quarterly report,https://example.test/f2,https://example.test/d2",
            f"{older},{older},8-K,Current report,https://example.test/f3,https://example.test/d3",
        ]
    return "\n".join(rows)


def test_get_sec_filings_filters_and_limits(client):
    client._make_request = Mock(return_value=_response(_csv()))
    filings = client.get_sec_filings(
        "AAPL",
        form_types=["10-K"],
        days_back=30,
        max_results=5,
        sort_by="filing_date",
        sort_order="desc",
    )
    assert len(filings) == 1
    assert filings[0].form == "10-K"
    assert filings[0].description == "Annual report"
    params = client._make_request.call_args.args[1]
    assert params["t"] == "AAPL"
    assert params["o"] == "-filingDate"
    assert params["auth"] == "synthetic-sec-key"

    client.get_sec_filings("AAPL", sort_by="form", sort_order="asc")
    assert client._make_request.call_args.args[1]["o"] == "form"


def test_sec_filings_helpers_forward_filters(client):
    client.get_sec_filings = Mock(return_value=[])
    client.get_recent_filings_by_form("AAPL", "10-Q", limit=3)
    assert client.get_sec_filings.call_args.kwargs["form_types"] == ["10-Q"]
    assert client.get_sec_filings.call_args.kwargs["max_results"] == 3

    client.get_major_filings("AAPL", days_back=90)
    assert "10-K" in client.get_sec_filings.call_args.kwargs["form_types"]
    client.get_insider_filings("AAPL", days_back=30)
    assert client.get_sec_filings.call_args.kwargs["form_types"] == [
        "3",
        "4",
        "5",
        "11-K",
    ]


def test_parse_sec_filings_csv_handles_missing_and_invalid_rows(client):
    csv_text = "\n".join(
        [
            "Filing Date,Report Date,Form,Description,Filing,Document",
            ",,10-K,Missing date,url,doc",
            "01/02/2026,,8-K,,url,doc",
            "01/03/2026,01/01/2026,10-Q,Quarterly,url,doc",
        ]
    )
    filings = client._parse_sec_filings_csv(csv_text, "AAPL")
    assert len(filings) == 2
    assert filings[0].report_date == "01/02/2026"
    assert filings[0].description == "8-K filing"
    assert filings[1].form == "10-Q"
    assert client._parse_sec_filings_csv("not,a,valid\ncsv", "AAPL") == []


def test_parse_date_formats(client):
    assert client._parse_date("01/02/26").month == 1
    assert client._parse_date("2026-01-02").day == 2
    assert client._parse_date("bad-date").year >= 2024


def test_get_filing_summary_and_empty(client):
    client.get_sec_filings = Mock(
        return_value=client._parse_sec_filings_csv(_csv(), "AAPL")
    )
    summary = client.get_filing_summary("AAPL", days_back=90)
    assert summary["total_filings"] == 3
    assert summary["forms"]["10-K"] == 1
    assert summary["latest_filing_form"] in {"10-K", "10-Q"}

    client.get_sec_filings = Mock(return_value=[])
    assert client.get_filing_summary("AAPL")["total_filings"] == 0

    client.get_sec_filings = Mock(side_effect=RuntimeError("boom"))
    assert "error" in client.get_filing_summary("AAPL")


def test_sec_filings_auth_and_empty_errors(client):
    client._make_request = Mock(side_effect=FinvizAuthenticationError("auth"))
    with pytest.raises(FinvizAuthenticationError):
        client.get_sec_filings("AAPL")

    client._make_request = Mock(side_effect=RuntimeError("boom"))
    assert client.get_sec_filings("AAPL") == []
