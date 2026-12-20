"""Offline tests for the EDGAR API client and MCP tools."""

from unittest.mock import MagicMock, Mock

import pytest
import requests

from src import server as server_module
from src.finviz_client.edgar_client import EdgarAPIClient


@pytest.fixture
def client():
    client = EdgarAPIClient(user_agent="Synthetic Test test@example.com")
    client.client = MagicMock()
    return client


def _response(payload=None, text="", status=200):
    response = Mock()
    response.status_code = status
    response.text = text
    response.json.return_value = payload or {}
    if status >= 400:
        response.raise_for_status.side_effect = requests.HTTPError("http error")
    return response


def test_get_cik_from_ticker(client):
    client.session.get = Mock(
        return_value=_response({"0": {"ticker": "AAPL", "cik_str": 320193}})
    )
    assert client._get_cik_from_ticker("aapl") == "0000320193"
    client.session.get.return_value = _response({})
    assert client._get_cik_from_ticker("NOPE") is None


def test_get_cik_from_ticker_handles_request_error(client):
    client.session.get = Mock(side_effect=requests.ConnectionError("network down"))
    assert client._get_cik_from_ticker("AAPL") is None


def test_get_company_filings_filters_and_builds_urls(client, monkeypatch):
    monkeypatch.setattr(client, "_get_cik_from_ticker", lambda _: "0000320193")
    client.client.get_submissions.return_value = {
        "filings": {
            "recent": {
                "form": ["10-K", "10-Q", "8-K"],
                "filingDate": ["2024-01-01", "2024-06-01", "2024-09-01"],
                "reportDate": ["2023-12-31", "2024-05-31", "2024-08-31"],
                "accessionNumber": ["0001-01", "0002-02", "0003-03"],
                "primaryDocument": ["a.htm", "b.htm", "c.htm"],
                "primaryDocDescription": ["annual", "quarterly", "current"],
            }
        }
    }
    filings = client.get_company_filings(
        ticker="AAPL",
        form_types=["10-K", "10-Q"],
        date_from="2024-01-01",
        date_to="2024-12-31",
        max_count=10,
    )
    assert [f["form"] for f in filings] == ["10-K", "10-Q"]
    assert filings[0]["cik"] == "0000320193"
    assert filings[0]["document_url"].endswith("/0000320193/000101/a.htm")


def test_get_company_filings_returns_empty_without_cik(client, monkeypatch):
    monkeypatch.setattr(client, "_get_cik_from_ticker", lambda _: None)
    assert client.get_company_filings("AAPL") == []


def test_get_filing_document_content_success_and_truncation(client, monkeypatch):
    monkeypatch.setattr(client, "_get_cik_from_ticker", lambda _: "0000320193")
    client.session.get = Mock(return_value=_response(text="abcdef"))
    result = client.get_filing_document_content(
        "AAPL", "0001-01", "a.htm", max_length=3
    )
    assert result["status"] == "success"
    assert result["content"].startswith("abc")
    assert "truncated" in result["content"]
    assert result["metadata"]["cik"] == "0000320193"


def test_get_filing_document_content_network_error(client, monkeypatch):
    monkeypatch.setattr(client, "_get_cik_from_ticker", lambda _: "0000320193")
    client.session.get = Mock(side_effect=requests.ConnectionError("down"))
    result = client.get_filing_document_content("AAPL", "0001-01", "a.htm")
    assert result["status"] == "error"
    assert "Network error" in result["error"]


def test_get_multiple_filing_contents_handles_missing_fields(client, monkeypatch):
    monkeypatch.setattr(
        client,
        "get_filing_document_content",
        lambda **kwargs: {"status": "success", "content": "ok", "metadata": kwargs},
    )
    results = client.get_multiple_filing_contents(
        [
            {"ticker": "AAPL", "accession_number": "1", "primary_document": "a"},
            {"ticker": "AAPL"},
        ]
    )
    assert results[0]["status"] == "success"
    assert results[1]["status"] == "error"
    assert "Missing required" in results[1]["error"]


def test_get_company_concept_returns_error_on_failure(client, monkeypatch):
    monkeypatch.setattr(client, "_get_cik_from_ticker", lambda _: "0000320193")
    client.client.get_company_concept.side_effect = RuntimeError("boom")
    assert "error" in client.get_company_concept("AAPL", "Assets")


@pytest.fixture
def fake_edgar(monkeypatch):
    fake = MagicMock()
    fake._get_cik_from_ticker.return_value = "0000320193"
    monkeypatch.setattr(server_module, "_edgar_client", fake)
    return fake


async def test_edgar_mcp_tool_success_paths(fake_edgar):
    fake_edgar.get_filing_document_content.return_value = {
        "status": "success",
        "content": "filing body",
        "metadata": {"retrieved_at": "2024-01-01", "content_length": 11},
    }
    fake_edgar.get_multiple_filing_contents.return_value = [
        {
            "status": "success",
            "content": "filing body",
            "metadata": {"accession_number": "1", "primary_document": "a"},
        }
    ]
    fake_edgar.get_company_filings.return_value = [
        {
            "form": "10-K",
            "description": "annual",
            "filing_date": "2024-01-01",
            "report_date": "2023-12-31",
            "accession_number": "1",
            "primary_document": "a.htm",
            "filing_url": "https://example.test/filing",
            "document_url": "https://example.test/doc",
        }
    ]
    fake_edgar.client.get_company_facts.return_value = {
        "cik": "320193",
        "entityName": "Synthetic Corp",
        "facts": {"us-gaap": {"Assets": {"description": "Total assets"}}},
    }
    fake_edgar.get_company_concept.return_value = {
        "cik": "320193",
        "entityName": "Synthetic Corp",
        "label": "Assets",
        "description": "Total assets",
        "units": {
            "USD": [
                {
                    "end": "2024-01-01",
                    "val": 1000,
                    "form": "10-K",
                    "filed": "2024-02-01",
                }
            ]
        },
    }

    calls = [
        (
            "get_edgar_filing_content",
            {"ticker": "AAPL", "accession_number": "1", "primary_document": "a"},
            "filing body",
        ),
        (
            "get_multiple_edgar_filing_contents",
            {
                "ticker": "AAPL",
                "filings_data": [{"accession_number": "1", "primary_document": "a"}],
            },
            "filing body",
        ),
        ("get_edgar_company_filings", {"ticker": "AAPL"}, "10-K"),
        ("get_edgar_company_facts", {"ticker": "AAPL"}, "Synthetic Corp"),
        (
            "get_edgar_company_concept",
            {"ticker": "AAPL", "concept": "Assets"},
            "Total assets",
        ),
    ]
    for tool_name, arguments, expected in calls:
        result = await server_module.server.call_tool(tool_name, arguments)
        assert expected in str(result)


@pytest.mark.parametrize(
    "accession, document",
    [
        ("0001-01", "../other.htm"),
        ("0001-01", "a%2Fb.htm"),
        ("0001-01", "a.htm?query"),
        ("../other", "a.htm"),
    ],
)
def test_invalid_document_input_stops_before_lookup(
    client, monkeypatch, accession, document
):
    lookup = Mock()
    monkeypatch.setattr(client, "_get_cik_from_ticker", lookup)
    client.session.get = Mock()
    result = client.get_filing_document_content("AAPL", accession, document)
    assert result["status"] == "error"
    lookup.assert_not_called()
    client.session.get.assert_not_called()


def test_xsl_document(client, monkeypatch):
    monkeypatch.setattr(client, "_get_cik_from_ticker", lambda _: "0000320193")
    client.session.get = Mock(return_value=_response(text="abc"))
    result = client.get_filing_document_content(
        "AAPL", "0001-01", "xslF345X05/form4.xml"
    )
    assert result["status"] == "success"
