"""Live provider smoke tests (opt-in via --run-e2e / -m e2e)."""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from src.finviz_client.base import FinvizClient
from src.finviz_client.edgar_client import EdgarAPIClient
from src.finviz_client.news import FinvizNewsClient
from src.finviz_client.screener import FinvizScreener
from src.finviz_client.sec_filings import FinvizSECFilingsClient
from src.finviz_client.sector_analysis import FinvizSectorAnalysisClient

pytestmark = pytest.mark.e2e

ROOT = Path(__file__).resolve().parents[1]


def _assert_secret_absent(text: str, secret: str) -> None:
    assert secret not in text


def test_live_stock_and_etf_screens(require_api_key):
    screener = FinvizScreener(api_key=require_api_key)
    screener.rate_limit_delay = 0
    stocks = screener.volume_surge_screener()
    assert isinstance(stocks, list)
    if stocks:
        assert stocks[0].ticker
        assert stocks[0].price is not None

    etfs = screener.etf_screener(max_results=3)
    assert isinstance(etfs, list)
    if not etfs:
        pytest.skip("ETF screen returned no results in this live run.")
    assert etfs[0].ticker
    assert etfs[0].aum is not None
    assert etfs[0].net_expense_ratio is not None


def test_live_fundamentals_single_and_mixed(require_api_key):
    client = FinvizClient(api_key=require_api_key)
    client.rate_limit_delay = 0
    aapl = client.get_stock_fundamentals("AAPL", ["price"])
    assert aapl is not None
    assert aapl.get("price") is not None
    _assert_secret_absent(str(aapl), require_api_key)

    mixed = client.get_multiple_stocks_fundamentals(
        ["SPY", "AAPL"], ["ticker", "price"]
    )
    assert [row.get("ticker") for row in mixed] == ["SPY", "AAPL"]
    assert all(row.get("price") is not None for row in mixed)


def test_live_news_sector_and_sec_listings(require_api_key):
    news_client = FinvizNewsClient(api_key=require_api_key)
    news_client.rate_limit_delay = 0
    news = news_client.get_stock_news("AAPL", days_back=7)
    assert isinstance(news, list)

    sector_client = FinvizSectorAnalysisClient(api_key=require_api_key)
    sector_client.rate_limit_delay = 0
    sectors = sector_client.get_sector_performance(sectors=["Technology"])
    assert isinstance(sectors, list)

    sec_client = FinvizSECFilingsClient(api_key=require_api_key)
    sec_client.rate_limit_delay = 0
    filings = sec_client.get_sec_filings("AAPL", days_back=30, max_results=5)
    assert isinstance(filings, list)


def test_live_edgar_company_filings():
    user_agent = os.getenv("EDGAR_USER_AGENT")
    if not user_agent:
        pytest.skip("EDGAR_USER_AGENT is not set; skipping live EDGAR smoke.")
    client = EdgarAPIClient(user_agent=user_agent)
    filings = client.get_company_filings(ticker="AAPL", max_count=1)
    assert isinstance(filings, list)


async def test_live_mcp_stdio_protocol(require_api_key):
    env = dict(os.environ)
    env["FINVIZ_API_KEY"] = require_api_key
    env["PYTHONPATH"] = str(ROOT)
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "src.server"],
        cwd=str(ROOT),
        env=env,
    )
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = await session.list_tools()
            assert len(tools.tools) >= 40
            result = await session.call_tool(
                "get_stock_fundamentals",
                {"ticker": "AAPL", "data_fields": ["price"]},
            )
            text = result.content[0].text if result.content else ""
            assert "AAPL" in text
            _assert_secret_absent(text, require_api_key)
            error_result = await session.call_tool(
                "get_stock_fundamentals", {"ticker": "INVALID"}
            )
            assert error_result.isError is True
