"""Offline coverage for large MCP server tool result and failure paths."""

from types import SimpleNamespace
from unittest.mock import Mock

from src import server as server_module
from src.models import SECFilingData
from tests.factories import make_stock_data


def _etf_rows():
    return [
        {
            "ticker": "SPY",
            "company": "SPDR S&P 500 ETF Trust",
            "price": 500.0,
            "change": "+1.25%",
            "volume": 1_000_000,
            "market_cap": "500B",
        },
        {
            "ticker": "QQQ",
            "company": "Invesco QQQ Trust",
            "price": 450.0,
            "change": -0.5,
            "volume": 500_000.0,
            "market_cap": None,
        },
        {
            "ticker": "DIA",
            "company": "SPDR Dow Jones ETF",
            "price": "N/A",
            "change": "N/A",
            "volume": "N/A",
            "market_cap": "N/A",
        },
    ]


def test_get_market_overview_bulk_and_statistics(monkeypatch):
    client = Mock()
    client.get_multiple_stocks_fundamentals.return_value = _etf_rows()
    screener = Mock()
    screener.volume_surge_screener.return_value = [
        make_stock_data("SURGE", relative_volume=2.0, price_change=3.0),
        make_stock_data("SURGE2", relative_volume=1.5, price_change=1.0),
    ]
    screener.uptrend_screener.return_value = [
        make_stock_data("UP1", sector="Technology"),
        make_stock_data("UP2", sector="Technology"),
        make_stock_data("UP3", sector="Energy"),
        make_stock_data("UP4", sector="Financial"),
    ]
    screener.earnings_screener.return_value = [make_stock_data("EARN")]
    monkeypatch.setattr(server_module, "finviz_client", client)
    monkeypatch.setattr(server_module, "finviz_screener", screener)

    text = server_module.get_market_overview()[0].text
    assert "リアルタイム市場概要" in text
    assert "SPY" in text and "$500.00" in text
    assert "QQQ" in text and "-0.50%" in text
    assert "DIA" in text
    assert "平均相対出来高: 1.8x" in text
    assert "Technology: 2銘柄" in text
    assert "出来高急増銘柄数: 2銘柄" in text


def test_get_market_overview_fallback_and_failure_paths(monkeypatch):
    client = Mock()
    client.get_multiple_stocks_fundamentals.side_effect = RuntimeError("bulk failed")

    def individual(ticker, data_fields=None):
        if ticker == "SPY":
            return {
                "ticker": "SPY",
                "company": "SPDR S&P 500 ETF Trust",
                "price": 500.0,
                "change": "+1.0%",
                "volume": 1000,
                "market_cap": "500B",
            }
        if ticker == "QQQ":
            return SimpleNamespace(
                ticker="QQQ",
                company="Invesco QQQ Trust",
                price=450.0,
                change=0.5,
                volume=2000,
                market_cap="400B",
            )
        if ticker == "DIA":
            raise RuntimeError("individual failed")
        return None

    client.get_stock_fundamentals.side_effect = individual
    screener = Mock()
    screener.volume_surge_screener.side_effect = RuntimeError("volume failed")
    screener.uptrend_screener.side_effect = RuntimeError("uptrend failed")
    screener.earnings_screener.side_effect = RuntimeError("earnings failed")
    monkeypatch.setattr(server_module, "finviz_client", client)
    monkeypatch.setattr(server_module, "finviz_screener", screener)

    text = server_module.get_market_overview()[0].text
    assert "SPY" in text
    assert "QQQ" in text and "+0.50%" in text
    assert "Data fetch error" in text
    assert "出来高急増銘柄数: 0銘柄" in text
    assert "上昇トレンド銘柄数: 0銘柄" in text


def _filing(ticker="AAPL", form="10-K"):
    return SECFilingData(
        ticker=ticker,
        filing_date="2026-01-02",
        report_date="2026-01-01",
        form=form,
        description=f"{form} filing",
        filing_url="https://example.test/filing",
        document_url="https://example.test/document",
    )


def test_sec_listing_tools_format_empty_and_summary(monkeypatch):
    sec = Mock()
    sec.get_sec_filings.return_value = [_filing()]
    sec.get_major_filings.return_value = [_filing(form="10-Q")]
    sec.get_insider_filings.return_value = [_filing(form="4")]
    sec.get_filing_summary.return_value = {
        "ticker": "AAPL",
        "total_filings": 3,
        "forms": {"10-K": 2, "8-K": 1},
        "latest_filing_date": "2026-01-02",
        "latest_filing_form": "10-K",
        "period_days": 90,
    }
    monkeypatch.setattr(server_module, "finviz_sec", sec)

    assert "SEC Filings for AAPL" in server_module.get_sec_filings("AAPL")[0].text
    assert "Major SEC Filings" in server_module.get_major_sec_filings("AAPL")[0].text
    assert (
        "Insider SEC Filings" in server_module.get_insider_sec_filings("AAPL")[0].text
    )
    summary = server_module.get_sec_filing_summary("AAPL")[0].text
    assert "SEC Filing Summary" in summary
    assert "10-K: 2 filings" in summary

    sec.get_sec_filings.return_value = []
    sec.get_major_filings.return_value = []
    sec.get_insider_filings.return_value = []
    sec.get_filing_summary.return_value = {"total_filings": 0}
    assert "No SEC filings" in server_module.get_sec_filings("AAPL")[0].text
    assert "No major SEC filings" in server_module.get_major_sec_filings("AAPL")[0].text
    assert (
        "No insider SEC filings"
        in server_module.get_insider_sec_filings("AAPL")[0].text
    )
    assert "No SEC filings" in server_module.get_sec_filing_summary("AAPL")[0].text

    sec.get_filing_summary.return_value = {"error": "bad summary"}
    assert (
        "Error getting filing summary"
        in server_module.get_sec_filing_summary("AAPL")[0].text
    )


def test_edgar_filing_content_and_multiple(monkeypatch):
    fake = Mock()
    fake.get_filing_document_content.return_value = {
        "status": "success",
        "metadata": {"retrieved_at": "2026-01-02", "content_length": 20},
        "content": "x" * 20,
    }
    monkeypatch.setattr(server_module, "_get_edgar_client", lambda: fake)
    text = server_module.get_edgar_filing_content(
        "AAPL", "0001-01-01", "doc.htm", max_length=5
    )[0].text
    assert "SEC Filing Document Content" in text
    assert "Content truncated" in text

    fake.get_filing_document_content.return_value = {"status": "error", "error": "bad"}
    assert (
        "Error: bad"
        in server_module.get_edgar_filing_content("AAPL", "0001-01-01", "doc.htm")[
            0
        ].text
    )

    fake.get_multiple_filing_contents.return_value = [
        {
            "status": "success",
            "metadata": {
                "accession_number": "0001",
                "primary_document": "doc.htm",
                "retrieved_at": "2026-01-02",
                "content_length": 600,
            },
            "content": "y" * 600,
        },
        {"status": "error", "error": "bad doc"},
    ]
    text = server_module.get_multiple_edgar_filing_contents(
        "AAPL", [{"accession_number": "0001", "primary_document": "doc.htm"}]
    )[0].text
    assert "Multiple SEC Filing Document Contents" in text
    assert "more characters" in text
    assert "Error: bad doc" in text
    assert (
        "No filing data provided"
        in server_module.get_multiple_edgar_filing_contents("AAPL", [])[0].text
    )
    fake.get_multiple_filing_contents.return_value = []
    assert (
        "No document contents"
        in server_module.get_multiple_edgar_filing_contents(
            "AAPL", [{"accession_number": "0001", "primary_document": "doc.htm"}]
        )[0].text
    )


def test_edgar_company_filings_facts_and_concept(monkeypatch):
    fake = Mock()
    fake.get_company_filings.return_value = [
        {
            "form": "10-K",
            "description": "Annual",
            "filing_date": "2026-01-02",
            "report_date": "2026-01-01",
            "accession_number": "0001",
            "primary_document": "doc.htm",
            "filing_url": "https://example.test/filing",
            "document_url": "https://example.test/doc",
        }
    ]
    fake._get_cik_from_ticker.return_value = "0000320193"
    fake.client.get_company_facts.return_value = {
        "cik": "0000320193",
        "entityName": "Apple Inc.",
        "facts": {"us-gaap": {"Assets": {"description": "Assets description"}}},
    }
    fake.get_company_concept.return_value = {
        "cik": "0000320193",
        "entityName": "Apple Inc.",
        "label": "Assets",
        "description": "Assets description",
        "units": {
            "USD": [
                {
                    "end": f"2026-01-{index:02d}",
                    "val": 1_000_000_000 * index,
                    "form": "10-Q",
                    "filed": "2026-02-01",
                }
                for index in range(1, 13)
            ]
        },
    }
    monkeypatch.setattr(server_module, "_get_edgar_client", lambda: fake)

    assert (
        "EDGAR Company Filings"
        in server_module.get_edgar_company_filings("AAPL")[0].text
    )
    assert (
        "EDGAR Company Facts" in server_module.get_edgar_company_facts("AAPL")[0].text
    )
    concept = server_module.get_edgar_company_concept("AAPL", "Assets")[0].text
    assert "EDGAR Company Concept" in concept
    assert "more entries" in concept

    fake.get_company_filings.return_value = []
    assert "No EDGAR filings" in server_module.get_edgar_company_filings("AAPL")[0].text
    fake._get_cik_from_ticker.return_value = None
    assert "Could not find CIK" in server_module.get_edgar_company_facts("AAPL")[0].text
    fake._get_cik_from_ticker.return_value = "0000320193"
    fake.client.get_company_facts.side_effect = RuntimeError("facts failed")
    assert (
        "Error fetching company facts"
        in server_module.get_edgar_company_facts("AAPL")[0].text
    )
    fake.client.get_company_facts.side_effect = None
    fake.client.get_company_facts.return_value = None
    assert "No company facts" in server_module.get_edgar_company_facts("AAPL")[0].text
    fake.get_company_concept.return_value = {"error": "concept failed"}
    assert (
        "Error: concept failed"
        in server_module.get_edgar_company_concept("AAPL", "Assets")[0].text
    )
    fake.get_company_concept.return_value = {"units": {}}
    assert (
        "No unit data"
        in server_module.get_edgar_company_concept("AAPL", "Assets")[0].text
    )
