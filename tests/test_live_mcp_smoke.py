"""Opt-in probes. Only fixed labels and counts may enter the job summary."""

from __future__ import annotations

import asyncio
import logging
import math
import os
import re
import sys
from pathlib import Path

import pytest

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from src.finviz_client.base import FinvizClient
from src.finviz_client.news import FinvizNewsClient
from src.finviz_client.screener import FinvizScreener
from src.finviz_client.sec_filings import FinvizSECFilingsClient
from src.finviz_client.sector_analysis import FinvizSectorAnalysisClient
from src.utils.diagnostics import sanitize_diagnostics

pytestmark = pytest.mark.e2e
ROOT = Path(__file__).resolve().parents[1]
FIELDS = {
    "stocks": "ticker, price",
    "etfs": "ticker, AUM, net expense ratio",
    "single": "AAPL price",
    "mixed": "SPY/AAPL order and prices",
    "news": "AAPL headline and URL",
    "sectors": "Technology change",
    "sec": "AAPL form and filing date",
    "edgar": "AAPL form and accession",
    "stdio": "tool count, AAPL price, invalid ticker error",
}


class InvalidResponse(Exception):
    """A fixed diagnostic with no provider data."""


def _check(condition):
    if not condition:
        raise InvalidResponse("Missing or invalid required fields")


def _check_output(value, key):
    text = str(value)
    if sanitize_diagnostics(text, (key,)) != text:
        raise InvalidResponse("Credential detected in output")


def _positive(value):
    return isinstance(value, (float, int)) and math.isfinite(value) and value > 0


def _probe(path, credential):
    if path == "stocks":
        # A selective volume-surge screen can legitimately have no matches.
        rows = FinvizScreener(credential).screen_stocks(
            {"market_cap": "largeover", "max_results": 3}
        )
        _check(rows and rows[0].ticker and _positive(rows[0].price))
    elif path == "etfs":
        rows = FinvizScreener(credential).etf_screener(max_results=3)
        _check(rows and rows[0].ticker and _positive(rows[0].aum))
        ratio = rows[0].net_expense_ratio
        _check(ratio is not None and math.isfinite(ratio) and ratio >= 0)
    elif path == "single":
        row = FinvizClient(credential).get_stock_fundamentals("AAPL", ["price"])
        _check_output(row, credential)
        _check(row and _positive(row.get("price")))
        return 1
    elif path == "mixed":
        rows = FinvizClient(credential).get_multiple_stocks_fundamentals(
            ["SPY", "AAPL"], ["ticker", "price"]
        )
        _check_output(rows, credential)
        _check([r.get("ticker") for r in rows] == ["SPY", "AAPL"])
        _check(all(_positive(r.get("price")) for r in rows))
    elif path == "news":
        rows = FinvizNewsClient(credential).get_stock_news("AAPL", days_back=30)
        _check(
            any(
                r.title.strip() and r.url.startswith(("https://", "http://"))
                for r in rows
            )
        )
    elif path == "sectors":
        rows = FinvizSectorAnalysisClient(credential).get_sector_performance(
            sectors=["Technology"]
        )
        _check(rows and rows[0].get("name") == "Technology")
        _check(math.isfinite(float(str(rows[0].get("change")).rstrip("%"))))
    elif path == "sec":
        rows = FinvizSECFilingsClient(credential).get_sec_filings(
            "AAPL", days_back=365, max_results=5
        )
        _check(rows and rows[0].form and rows[0].filing_date)
    elif path == "edgar":
        from src.finviz_client.edgar_client import EdgarAPIClient

        rows = EdgarAPIClient(user_agent=credential).get_company_filings(
            ticker="AAPL", max_count=1
        )
        _check(rows and rows[0].get("form") and rows[0].get("accession_number"))
    else:
        raise ValueError("Unknown probe")
    return len(rows)


def _check_price(result, key):
    _check_output(result, key)
    _check(not result.is_error)
    text = "\n".join(getattr(item, "text", "") for item in result.content)
    match = re.search(r"^Price\s*:\s*\$(\d+(?:\.\d+)?)\s*$", text, re.M)
    _check("AAPL" in text and match and _positive(float(match.group(1))))


async def _stdio(key):
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "src.server"],
        cwd=str(ROOT),
        env={"FINVIZ_API_KEY": key, "MCP_TRANSPORT": "stdio", "PYTHONPATH": str(ROOT)},
    )
    with open(os.devnull, "w") as errlog:
        async with stdio_client(params, errlog=errlog) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                tools = await session.list_tools()
                _check(len(tools.tools) >= 40)
                result = await session.call_tool(
                    "get_stock_fundamentals",
                    {"ticker": "AAPL", "data_fields": ["price"]},
                )
                _check_price(result, key)
                error = await session.call_tool(
                    "get_stock_fundamentals", {"ticker": "INVALID"}
                )
                _check_output(error, key)
                _check(error.is_error is True)
                return len(tools.tools)


def _report(path, status, count=None):
    summary = os.getenv("SMOKE_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as stream:
            print(
                f"| {path} | {status} | {count if count is not None else '-'} | {FIELDS[path]} |",
                file=stream,
            )


@pytest.mark.parametrize("path", FIELDS)
async def test_provider(path):
    name = "EDGAR_USER_AGENT" if path == "edgar" else "FINVIZ_API_KEY"
    credential = os.getenv(name, "").strip()
    if not credential:
        _report(path, f"Skipped (missing {name})")
        pytest.skip(f"Missing {name}")

    # Provider exceptions and logs can contain authenticated URLs.
    previous = logging.root.manager.disable
    logging.disable(logging.CRITICAL)
    try:
        if path == "stdio":
            count = await asyncio.wait_for(_stdio(credential), timeout=90)
        else:
            count = _probe(path, credential)
    except InvalidResponse as exc:
        failure = str(exc)
    except Exception:
        failure = "Request or protocol failed"
    else:
        _report(path, "Passed", count)
        return
    finally:
        logging.disable(previous)
    _report(path, failure)
    pytest.fail(f"{path}: {failure}", pytrace=False)
