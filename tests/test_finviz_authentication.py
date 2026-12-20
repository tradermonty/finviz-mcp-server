"""Authentication failures must survive client fallbacks and reach MCP users."""

import inspect
from unittest.mock import Mock

import pytest
import requests

from mcp.server.mcpserver.exceptions import ToolError as McpToolError
from src import server
from src.finviz_client.base import FinvizAuthenticationError, FinvizClient
from src.finviz_client.news import FinvizNewsClient
from src.finviz_client.screener import FinvizScreener
from src.finviz_client.sec_filings import FinvizSECFilingsClient
from src.finviz_client.sector_analysis import FinvizSectorAnalysisClient


def response(text, status=200):
    result = requests.Response()
    result.status_code = status
    result._content = text.encode()
    result.encoding = "utf-8"
    return result


# Exercise the real client paths, not mocks of high-level methods.
CLIENT_CALLS = [
    (FinvizClient, "get_stock_data", ("AAPL",)),
    (FinvizClient, "screen_stocks", ({},)),
    (FinvizClient, "screen_stocks_raw", ("cap_large",)),
    (FinvizClient, "get_stock_fundamentals", ("AAPL",)),
    (FinvizClient, "get_multiple_stocks_fundamentals", (["AAPL", "MSFT"],)),
    (FinvizScreener, "volume_surge_screener", ()),
    (FinvizScreener, "upcoming_earnings_screener", ()),
    (FinvizScreener, "earnings_winners_screener", ()),
    (FinvizNewsClient, "get_stock_news", ("AAPL",)),
    (FinvizNewsClient, "get_market_news", ()),
    (FinvizNewsClient, "get_sector_news", ("Technology",)),
    (FinvizSectorAnalysisClient, "get_sector_performance", ()),
    (FinvizSectorAnalysisClient, "get_industry_performance", ()),
    (FinvizSectorAnalysisClient, "get_country_performance", ()),
    (
        FinvizSectorAnalysisClient,
        "get_sector_specific_industry_performance",
        ("Technology",),
    ),
    (FinvizSectorAnalysisClient, "get_capitalization_performance", ()),
    (FinvizSECFilingsClient, "get_sec_filings", ("AAPL",)),
    (FinvizSECFilingsClient, "get_filing_summary", ("AAPL",)),
]


@pytest.mark.parametrize("client_type,method,args", CLIENT_CALLS)
@pytest.mark.parametrize("failure", ["missing", "html", "401", "403"])
def test_client_auth_errors_reach_caller(
    monkeypatch, client_type, method, args, failure
):
    monkeypatch.delenv("FINVIZ_API_KEY", raising=False)
    key = None if failure == "missing" else "secret-test-key"
    client = client_type(api_key=key)
    client.rate_limit_delay = 0
    client.session.get = Mock(
        return_value=response(
            "  <!DoCtYpE hTmL><html>Login</html>",
            int(failure) if failure.isdigit() else 200,
        )
    )
    with pytest.raises(FinvizAuthenticationError) as exc:
        getattr(client, method)(*args)
    assert "FINVIZ_API_KEY" in str(exc.value)
    assert "secret-test-key" not in str(exc.value)
    if failure == "missing":
        assert "required" in str(exc.value)
        client.session.get.assert_not_called()
    else:
        assert "required" not in str(exc.value)
        assert client.session.get.call_count == 1


@pytest.mark.parametrize(
    "body",
    [
        "<!DOCTYPE html>Login",
        "\ufeff \n<HTML>Login</HTML>",
        " \n<!doctype HTML>Login",
    ],
)
@pytest.mark.parametrize("fetch", ["filters", "url"])
def test_both_csv_helpers_reject_html(monkeypatch, body, fetch):
    client = FinvizClient(api_key="test-key")
    monkeypatch.setattr(client, "_make_request", Mock(return_value=response(body)))
    with pytest.raises(FinvizAuthenticationError, match="HTML instead of CSV"):
        if fetch == "filters":
            client._fetch_csv_data({})
        else:
            client._fetch_csv_from_url(client.NEWS_EXPORT_URL)


@pytest.mark.parametrize("fetch", ["filters", "url"])
def test_valid_empty_csv_is_still_no_results(monkeypatch, fetch, caplog):
    client = FinvizClient(api_key="secret-test-key")
    request = Mock(return_value=response("Ticker,Company,Price,Sector,Industry\n"))
    monkeypatch.setattr(client, "_make_request", request)
    with caplog.at_level("INFO"):
        result = (
            client._fetch_csv_data({})
            if fetch == "filters"
            else client._fetch_csv_from_url(client.EXPORT_URL)
        )
    assert result.empty
    assert list(result.columns) == ["Ticker", "Company", "Price", "Sector", "Industry"]
    assert "secret-test-key" not in caplog.text
    assert request.call_args.args[1]["auth"] == "secret-test-key"


def test_environment_key_resolved_at_request_time(monkeypatch):
    monkeypatch.delenv("FINVIZ_API_KEY", raising=False)
    client = FinvizClient()
    monkeypatch.setenv("FINVIZ_API_KEY", "later-key")
    request = Mock(
        return_value=response(
            "Ticker,Company,Price,Sector,Industry\nAAPL,Synthetic,100,Technology,Software\n"
        )
    )
    monkeypatch.setattr(client, "_make_request", request)
    assert client._fetch_csv_from_url(client.EXPORT_URL).iloc[0]["Ticker"] == "AAPL"
    assert request.call_args.args[1]["auth"] == "later-key"


@pytest.mark.parametrize(
    "tool,args",
    [
        (server.volume_surge_screener, ()),
        (server.get_relative_volume_stocks, (1.2,)),
        (server.get_stock_fundamentals, ("AAPL",)),
        (server.get_multiple_stocks_fundamentals, (["AAPL", "MSFT"],)),
        (server.get_stock_news, ("AAPL",)),
        (server.get_market_news, ()),
        (server.get_sector_performance, ()),
        (server.get_sec_filings, ("AAPL",)),
        (server.get_market_overview, ()),
        (server.earnings_winners_screener, ()),
        (server.upcoming_earnings_screener, ()),
    ],
)
@pytest.mark.parametrize("key", [None, "rejected-test-key"])
async def test_mcp_tools_report_actionable_auth_errors(monkeypatch, tool, args, key):
    monkeypatch.delenv("FINVIZ_API_KEY", raising=False)
    clients = {
        "finviz_client": FinvizClient,
        "finviz_screener": FinvizScreener,
        "finviz_news": FinvizNewsClient,
        "finviz_sector": FinvizSectorAnalysisClient,
        "finviz_sec": FinvizSECFilingsClient,
    }
    for name, cls in clients.items():
        client = cls(api_key=key)
        client.rate_limit_delay = 0
        client.session.get = Mock(return_value=response("<html>Login</html>"))
        monkeypatch.setattr(server, name, client)
    arguments = dict(inspect.signature(tool).bind(*args).arguments)
    with pytest.raises(McpToolError) as exc:
        await server.server.call_tool(tool.__name__, arguments)
    text = str(exc.value)
    assert "FINVIZ_API_KEY" in text
    assert "No stocks found" not in text
    assert "No data found" not in text
    assert "rejected-test-key" not in text


@pytest.mark.parametrize("status", [429, 503])
def test_html_transient_http_failure_retries_before_auth_check(monkeypatch, status):
    client = FinvizClient(api_key="synthetic-retry-key")
    monkeypatch.setattr("src.finviz_client.base.time.sleep", lambda _: None)
    client.session.get = Mock(
        side_effect=[
            response("<html>Temporary provider error</html>", status),
            response("Ticker,Company\nTEST,Synthetic\n"),
        ]
    )
    result = client._make_request(client.EXPORT_URL, {"auth": client.api_key})
    assert result.status_code == 200
    assert client.session.get.call_count == 2


@pytest.mark.parametrize(
    "body",
    [
        "<!-- login -->\n<html><title>Finviz Elite</title></html>",
        "\ufeff \n<!-- first -->\n<!-- second -->\n<!DoCtYpE HTML><html>Login</html>",
    ],
)
async def test_commented_login_page_is_an_mcp_auth_error(monkeypatch, body):
    client = FinvizClient(api_key="synthetic-comment-key")
    client.rate_limit_delay = 0
    client.session.get = Mock(return_value=response(body))
    monkeypatch.setattr(server, "finviz_client", client)
    with pytest.raises(McpToolError, match="HTML instead of CSV"):
        await server.server.call_tool("get_stock_fundamentals", {"ticker": "AAPL"})
    assert client.session.get.call_count == 1


def test_csv_field_containing_html_is_not_a_login_page(monkeypatch):
    client = FinvizNewsClient(api_key="synthetic-html-field-key")
    client.rate_limit_delay = 0
    client.session.get = Mock(
        return_value=response(
            'Title,Url\n"A tutorial about <html> tags",https://example.com/story\n'
        )
    )
    result = client._fetch_csv_from_url(client.NEWS_EXPORT_URL)
    assert len(result) == 1


REMAINING_MCP_TOOLS = [
    (server.earnings_screener, ("today_after",)),
    (server.trend_reversion_screener, ()),
    (server.uptrend_screener, ()),
    (server.dividend_growth_screener, ()),
    (server.etf_screener, ()),
    (server.earnings_premarket_screener, ()),
    (server.earnings_afterhours_screener, ()),
    (server.earnings_trading_screener, ()),
    (server.get_sector_news, ("Technology",)),
    (server.get_industry_performance, ()),
    (server.get_country_performance, ()),
    (server.get_sector_specific_industry_performance, ("Technology",)),
    (server.get_capitalization_performance, ()),
    (server.technical_analysis_screener, ()),
    (server.get_major_sec_filings, ("AAPL",)),
    (server.get_insider_sec_filings, ("AAPL",)),
    (server.get_sec_filing_summary, ("AAPL",)),
    (server.custom_screener, ("cap_large",)),
]


@pytest.mark.parametrize("tool,args", REMAINING_MCP_TOOLS)
@pytest.mark.parametrize("key", [None, "rejected-test-key"])
async def test_remaining_mcp_tools_report_actionable_auth_errors(
    monkeypatch, tool, args, key
):
    monkeypatch.delenv("FINVIZ_API_KEY", raising=False)
    clients = {
        "finviz_client": FinvizClient,
        "finviz_screener": FinvizScreener,
        "finviz_news": FinvizNewsClient,
        "finviz_sector": FinvizSectorAnalysisClient,
        "finviz_sec": FinvizSECFilingsClient,
    }
    for name, cls in clients.items():
        client = cls(api_key=key)
        client.rate_limit_delay = 0
        client.session.get = Mock(return_value=response("<html>Login</html>"))
        monkeypatch.setattr(server, name, client)
    arguments = dict(inspect.signature(tool).bind(*args).arguments)
    with pytest.raises(McpToolError) as exc:
        await server.server.call_tool(tool.__name__, arguments)
    text = str(exc.value)
    assert "FINVIZ_API_KEY" in text
    assert "No stocks found" not in text
    assert "No data found" not in text
    assert "rejected-test-key" not in text


def test_auth_error_messages_distinguish_missing_rejected_and_login_page(monkeypatch):
    monkeypatch.delenv("FINVIZ_API_KEY", raising=False)
    client = FinvizClient(api_key=None)
    with pytest.raises(FinvizAuthenticationError) as missing:
        client._require_api_key()
    with pytest.raises(FinvizAuthenticationError) as rejected:
        FinvizClient._check_export_response(response("", 403))
    with pytest.raises(FinvizAuthenticationError) as login_page:
        FinvizClient._check_export_response(response("<html>Login</html>"))
    assert "required" in str(missing.value)
    assert "rejected" in str(rejected.value)
    assert "login page" in str(login_page.value)
    assert "required" not in str(rejected.value)
    assert "required" not in str(login_page.value)


def test_whitespace_api_key_falls_back_to_environment(monkeypatch):
    monkeypatch.setenv("FINVIZ_API_KEY", "synthetic-env-key")
    assert FinvizClient(api_key="   ")._require_api_key() == "synthetic-env-key"
    monkeypatch.setenv("FINVIZ_API_KEY", "   ")
    with pytest.raises(FinvizAuthenticationError, match="required"):
        FinvizClient(api_key=None)._require_api_key()
