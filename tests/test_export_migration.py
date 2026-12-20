"""Offline product routing and CSV contracts for the December export migration."""

import csv
import io
from unittest.mock import Mock

import pandas as pd
import pytest
import requests

from src.finviz_client.base import FinvizClient, FinvizDataError
from src.finviz_client.screener import FinvizScreener

STOCK_HEADERS = ["Ticker", "Company", "Price", "Sector", "Industry"]
ETF_HEADERS = [
    "Ticker",
    "Company",
    "Price",
    "Security Type",
    "Assets Under Management",
    "Net Expense Ratio",
]
STOCK_ROW = ["AAPL", "Synthetic Stock", "100", "Technology", "Software"]
ETF_ROW = [
    "SPY",
    "Synthetic Fund",
    "500",
    "Exchange Traded Fund",
    "1000000000",
    "0.09%",
]


def csv_response(headers, rows=()):
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow(headers)
    writer.writerows(rows)
    response = requests.Response()
    response.status_code = 200
    response._content = output.getvalue().encode()
    response.encoding = "utf-8"
    return response


@pytest.fixture
def client(monkeypatch):
    client = FinvizScreener(api_key="synthetic-export-key")
    client.rate_limit_delay = 0
    monkeypatch.setattr("src.finviz_client.base.time.sleep", lambda _: None)
    return client


def test_stock_request_preserves_filters_and_sort(client):
    client.session.get = Mock(return_value=csv_response(STOCK_HEADERS, [STOCK_ROW]))
    expected = client._convert_filters_to_finviz(client._build_volume_surge_filters())
    assert client.volume_surge_screener()[0].ticker == "AAPL"
    request = client.session.get.call_args
    assert request.args[0] == "https://elite.finviz.com/export/screener"
    params = request.kwargs["params"]
    assert params["type"] == "stocks"
    assert params["f"] == expected["f"]
    assert params["o"] == expected["o"]
    assert params["c"] == client.SCREENER_COLUMNS


def test_etf_request_ranking_and_thresholds(client):
    smaller = ["SMALL", "Small Fund", "50", "Exchange Traded Fund", "100", "0.02%"]
    client.session.get = Mock(
        return_value=csv_response(ETF_HEADERS, [smaller, ETF_ROW])
    )
    result = client.etf_screener()
    assert [r.ticker for r in result] == ["SPY", "SMALL"]
    assert result[0].aum == 1000000000
    assert result[0].net_expense_ratio == 0.09
    assert client.session.get.call_args.kwargs["params"]["type"] == "etf"
    assert client.session.get.call_args.kwargs["params"]["c"] == client.ETF_COLUMNS
    assert [
        r.ticker for r in client.etf_screener(sort_by="expense_ratio", sort_order="asc")
    ] == ["SMALL", "SPY"]
    assert [r.ticker for r in client.etf_screener(min_aum=1000)] == ["SPY"]
    assert [r.ticker for r in client.etf_screener(max_expense_ratio=0.03)] == ["SMALL"]


@pytest.mark.parametrize(
    "product,headers,row",
    [("stocks", STOCK_HEADERS, STOCK_ROW), ("etf", ETF_HEADERS, ETF_ROW)],
)
def test_reordered_columns_and_valid_empty(client, product, headers, row):
    client.session.get = Mock(return_value=csv_response(headers[::-1], [row[::-1]]))
    assert client.screen_stocks({"instrument_type": product})[0].ticker == row[0]
    client.session.get.return_value = csv_response(headers)
    assert client.screen_stocks({"instrument_type": product}) == []


@pytest.mark.parametrize(
    "headers,rows",
    [
        (STOCK_HEADERS, [STOCK_ROW]),
        (ETF_HEADERS[:-1], [ETF_ROW[:-1]]),
        (ETF_HEADERS + ["Ticker"], [ETF_ROW + ["SPY"]]),
        (ETF_HEADERS, [ETF_ROW[:3] + ["Common Stock"] + ETF_ROW[4:]]),
    ],
)
def test_wrong_product_or_missing_etf_columns_fails(client, headers, rows):
    client.session.get = Mock(return_value=csv_response(headers, rows))
    with pytest.raises(FinvizDataError):
        client.etf_screener()


def test_generic_and_custom_screens_are_stock_only(client):
    client.session.get = Mock(return_value=csv_response(STOCK_HEADERS, [STOCK_ROW]))
    client.screen_stocks({})
    assert client.session.get.call_args.kwargs["params"]["type"] == "stocks"
    client.screen_stocks_raw("cap_large", order="-volume")
    assert client.session.get.call_args.kwargs["params"]["type"] == "stocks"
    assert client.session.get.call_args.kwargs["params"]["o"] == "-volume"
    with pytest.raises(FinvizDataError, match="stock-only"):
        client.screen_stocks_raw("ind_exchangetradedfund")


def route_mixed(client):
    def get(url, params, **kwargs):
        assert url == client.EXPORT_URL
        assert params["c"]
        if params["type"] == "stocks":
            return csv_response(
                STOCK_HEADERS, [STOCK_ROW] if "AAPL" in params["t"] else []
            )
        assert params["t"] == "SPY"
        return csv_response(ETF_HEADERS, [ETF_ROW])

    client.session.get = Mock(side_effect=get)


def test_single_fundamentals_stock_and_etf(client):
    route_mixed(client)
    assert client.get_stock_fundamentals("AAPL", ["price"])["price"] == 100
    assert client.session.get.call_count == 1
    assert client.get_stock_fundamentals("SPY", ["price"])["price"] == 500
    assert client.session.get.call_count == 3


def test_mixed_fundamentals_preserve_order_and_query_only_unresolved(client):
    route_mixed(client)
    results = client.get_multiple_stocks_fundamentals(
        ["SPY", "AAPL"], ["ticker", "price"]
    )
    assert [r["ticker"] for r in results] == ["SPY", "AAPL"]
    assert [r["price"] for r in results] == [500, 100]
    assert client.session.get.call_count == 2
    assert client.session.get.call_args_list[0].kwargs["params"]["t"] == "SPY,AAPL"
    assert client.session.get.call_args_list[1].kwargs["params"]["t"] == "SPY"


def test_fundamentals_reject_unrequested_symbols(client):
    client.session.get = Mock(return_value=csv_response(STOCK_HEADERS, [STOCK_ROW]))
    with pytest.raises(FinvizDataError, match="unrequested"):
        client.get_stock_fundamentals("MSFT")


def test_other_export_endpoints_are_not_rerouted(client):
    client.session.get = Mock(return_value=csv_response(["Title", "Url"]))
    for url in (
        client.NEWS_EXPORT_URL,
        client.GROUPS_EXPORT_URL,
        client.QUOTE_EXPORT_URL,
    ):
        client._fetch_csv_from_url(url, {})
        request = client.session.get.call_args
        assert request.args[0] == url
        assert "type" not in request.kwargs["params"]


def test_missing_and_duplicate_tickers_fail():
    for rows in ([STOCK_ROW, STOCK_ROW], [[None] + STOCK_ROW[1:]]):
        response = csv_response(STOCK_HEADERS, rows)
        with pytest.raises(FinvizDataError):
            FinvizClient._read_screener_csv(response.text, "stocks")


def test_closed_end_funds_do_not_break_or_enter_etf_ranking(client):
    cef = ["CLOSED", "Synthetic CEF", "30", "Closed-End Fund - Debt", "-", "-"]
    client.session.get = Mock(return_value=csv_response(ETF_HEADERS, [cef, ETF_ROW]))
    assert [r.ticker for r in client.etf_screener()] == ["SPY"]


def test_malformed_csv_row_does_not_become_a_success(client):
    response = csv_response(STOCK_HEADERS, [STOCK_ROW + ["extra value"]])
    client.session.get = Mock(return_value=response)
    with pytest.raises(FinvizDataError, match="malformed"):
        client.screen_stocks({})


def test_missing_etf_values_are_excluded_with_a_warning(client, caplog):
    incomplete = ["GAP", "Missing data", "20", "Exchange Traded Fund", "-", "-"]
    client.session.get = Mock(
        return_value=csv_response(ETF_HEADERS, [incomplete, ETF_ROW])
    )
    assert [r.ticker for r in client.etf_screener()] == ["SPY"]
    assert "missing/invalid" in caplog.text
    assert "excluded from ETF ranking" in caplog.text


@pytest.mark.parametrize("include_other_stock", [False, True])
def test_literal_na_ticker_does_not_abort_a_stock_screen(client, include_other_stock):
    na_row = ["NA", "Synthetic NA issuer", "2.5", "Technology", "Semiconductors"]
    rows = [STOCK_ROW, na_row] if include_other_stock else [na_row]
    client.session.get = Mock(return_value=csv_response(STOCK_HEADERS, rows))
    assert [r.ticker for r in client.screen_stocks({})] == [r[0] for r in rows]


def test_literal_na_ticker_single_fundamentals(client):
    na_row = ["NA", "Synthetic NA issuer", "2.5", "Technology", "Semiconductors"]
    client.session.get = Mock(return_value=csv_response(STOCK_HEADERS, [na_row]))
    result = client.get_stock_fundamentals("NA", ["ticker", "price"])
    assert result == {"ticker": "NA", "price": 2.5}
    assert client.session.get.call_count == 1


def test_literal_na_ticker_with_an_etf_preserves_requested_order(client):
    na_row = ["NA", "Synthetic NA issuer", "2.5", "Technology", "Semiconductors"]

    def get(url, params, **kwargs):
        if params["type"] == "stocks":
            assert params["t"] == "SPY,NA"
            return csv_response(STOCK_HEADERS, [na_row])
        assert params["t"] == "SPY"
        return csv_response(ETF_HEADERS, [ETF_ROW])

    client.session.get = Mock(side_effect=get)
    result = client.get_multiple_stocks_fundamentals(["SPY", "NA"], ["ticker", "price"])
    assert result == [{"ticker": "SPY", "price": 500.0}, {"ticker": "NA", "price": 2.5}]
    assert client.session.get.call_count == 2


@pytest.mark.parametrize("ticker", ["", " ", "\t"])
def test_blank_ticker_remains_an_error_with_literal_ticker_parsing(client, ticker):
    row = [ticker, *STOCK_ROW[1:]]
    client.session.get = Mock(return_value=csv_response(STOCK_HEADERS, [row]))
    with pytest.raises(FinvizDataError, match="missing ticker"):
        client.screen_stocks({})


def test_literal_ticker_preservation_keeps_other_column_missing_value_inference(client):
    row = ["NA", "Synthetic NA issuer", "2.5", "Technology", "N/A"]
    frame = FinvizClient._read_screener_csv(
        csv_response(STOCK_HEADERS, [row]).text, "stocks"
    )
    assert frame.iloc[0]["Ticker"] == "NA"
    assert frame.iloc[0]["Price"] == 2.5
    assert pd.isna(frame.iloc[0]["Industry"])


def test_literal_ticker_alignment_with_quoted_multiline_csv_and_blank_lines(client):
    row = [
        "NA",
        "Synthetic issuer,\nwith a multiline name",
        "2.5",
        "Technology",
        "Software",
    ]
    text = csv_response(STOCK_HEADERS, [row, STOCK_ROW]).text + "\n\n"
    frame = FinvizClient._read_screener_csv(text, "stocks")
    assert list(frame["Ticker"]) == ["NA", "AAPL"]
    assert frame.iloc[0]["Company"] == row[1]


ETF_DETAIL_HEADERS = ETF_HEADERS + [
    "Net Asset Value",
    "Net Asset Value %",
    "Total Holdings",
]
ETF_DETAIL_ROW = ETF_ROW + ["495.5", "0.0", "500"]


def test_etf_fundamentals_expose_ranking_fields(client):
    def get(url, params, **kwargs):
        assert url == client.EXPORT_URL
        if params["type"] == "stocks":
            return csv_response(STOCK_HEADERS)
        assert params["type"] == "etf"
        assert params["c"] == client.ETF_COLUMNS
        return csv_response(ETF_DETAIL_HEADERS, [ETF_DETAIL_ROW])

    client.session.get = Mock(side_effect=get)
    result = client.get_stock_fundamentals(
        "SPY", ["aum", "expense_ratio", "nav", "nav_percent", "total_holdings"]
    )
    assert result == {
        "aum": 1000000000,
        "expense_ratio": 0.09,
        "nav": 495.5,
        "nav_percent": 0.0,
        "total_holdings": 500,
    }


def test_multiple_fundamentals_apply_etf_field_aliases(client):
    def get(url, params, **kwargs):
        if params["type"] == "stocks":
            return csv_response(STOCK_HEADERS, [STOCK_ROW])
        assert params["t"] == "SPY"
        return csv_response(ETF_DETAIL_HEADERS, [ETF_DETAIL_ROW])

    client.session.get = Mock(side_effect=get)
    results = client.get_multiple_stocks_fundamentals(
        ["SPY", "AAPL"], ["ticker", "aum", "expense_ratio"]
    )
    assert results == [
        {"ticker": "SPY", "aum": 1000000000, "expense_ratio": 0.09},
        {"ticker": "AAPL", "aum": None, "expense_ratio": None},
    ]


@pytest.mark.parametrize(
    "headers",
    [
        ["Ticker", "Company", "Price", "Sector"],
        ["Ticker", "Company", "Price", "Industry"],
    ],
)
def test_stock_missing_required_columns_fails(client, headers):
    client.session.get = Mock(return_value=csv_response(headers))
    with pytest.raises(FinvizDataError, match="missing required columns"):
        client.screen_stocks({})


def test_empty_wrong_product_etf_response_fails(client):
    client.session.get = Mock(return_value=csv_response(STOCK_HEADERS))
    with pytest.raises(FinvizDataError, match="missing required columns"):
        client.etf_screener()


def test_explicit_type_is_preserved_and_caller_params_are_not_mutated(client):
    client.session.get = Mock(return_value=csv_response(ETF_HEADERS, [ETF_ROW]))
    params = {"type": "etf"}
    result = client._fetch_csv_from_url(client.EXPORT_URL, params)
    assert len(result) == 1
    assert params == {"type": "etf"}
    sent = client.session.get.call_args.kwargs["params"]
    assert sent["type"] == "etf"
    assert sent["c"] == client.ETF_COLUMNS


def test_custom_raw_screen_rejects_etf_filter_case_insensitively(client):
    with pytest.raises(FinvizDataError, match="stock-only"):
        client.screen_stocks_raw("ind_ExchangeTradedFund")


def test_sec_export_endpoint_is_distinct_and_has_no_product_type(client):
    from src.finviz_client.sec_filings import FinvizSECFilingsClient

    sec = FinvizSECFilingsClient(api_key="synthetic-export-key")
    sec.session.get = Mock(return_value=csv_response(["Filing Date", "Form"]))
    assert sec.get_sec_filings("AAPL") == []
    request = sec.session.get.call_args
    assert request.args[0] == sec.SEC_FILINGS_EXPORT_URL
    assert request.args[0] != client.EXPORT_URL
    params = request.kwargs["params"]
    assert "type" not in params
    assert params["auth"] == "synthetic-export-key"


def test_generated_browser_links_use_screener_path_without_credentials(monkeypatch):
    from src import server

    monkeypatch.setenv("FINVIZ_API_KEY", "synthetic-export-key")
    url = server._generate_finviz_url("smallover", "thisweek")
    assert url.startswith("https://elite.finviz.com/screener/stocks")
    assert "/export/" not in url and "auth" not in url
    report = "\n".join(server._format_earnings_winners_list([], {}))
    assert "https://elite.finviz.com/screener/stocks" in report
    assert "/export/" not in report and "auth" not in report
    assert "synthetic-export-key" not in url + report


@pytest.mark.parametrize("batch", [False, True])
async def test_mcp_etf_values_reach_user(client, monkeypatch, batch):
    from src import server

    def get(url, params, **kwargs):
        if params["type"] == "stocks":
            return csv_response(STOCK_HEADERS, [STOCK_ROW] if batch else [])
        return csv_response(ETF_DETAIL_HEADERS, [ETF_DETAIL_ROW])

    client.session.get = Mock(side_effect=get)
    monkeypatch.setattr(server, "finviz_client", client)
    fields = ["aum", "expense_ratio", "nav", "nav_percent", "total_holdings"]
    name = "get_multiple_stocks_fundamentals" if batch else "get_stock_fundamentals"
    args = {"tickers": ["SPY", "AAPL"]} if batch else {"ticker": "SPY"}
    response = await server.server.call_tool(name, dict(args, data_fields=fields))
    content = (
        response.content
        if hasattr(response, "content")
        else (response[0] if isinstance(response, tuple) else response)
    )
    text = "\n".join(item.text for item in content)
    assert "SPY" in text
    for field, value in zip(fields, ["1000000000", "0.09", "495.5", "0.0", "500"]):
        assert f"{field}: {value}" in text
    if batch:
        assert "AAPL" in text
        assert "aum:" not in text.rsplit("AAPL", 1)[1]


@pytest.mark.parametrize("batch", [False, True])
def test_fundamentals_documented_field_aliases(client, batch):
    headers = [
        "Ticker",
        "Company",
        "Price",
        "Sector",
        "Industry",
        "P/E",
        "Forward P/E",
        "EPS (ttm)",
        "Return on Invested Capital",
        "Total Debt/Equity",
        "Performance (Week)",
        "Short Float",
    ]
    row = [
        "AAPL",
        "Synthetic Stock",
        "100",
        "Technology",
        "Software",
        "30.5",
        "28.0",
        "6.0",
        "15.0",
        "1.2",
        "2.5%",
        "3.1%",
    ]
    client.session.get = Mock(return_value=csv_response(headers, [row]))
    expected = {
        "pe_ratio": 30.5,
        "forward_pe": 28.0,
        "eps": 6.0,
        "roic": 15.0,
        "roi": 15.0,
        "debt_equity": 1.2,
        "performance_1w": 2.5,
        "performance_week": 2.5,
        "short_float": 3.1,
    }
    fields = list(expected)
    if batch:
        assert client.get_multiple_stocks_fundamentals(["AAPL"], fields) == [
            {"ticker": "AAPL", **expected}
        ]
    else:
        assert client.get_stock_fundamentals("AAPL", fields) == expected


@pytest.mark.parametrize("batch", [False, True])
@pytest.mark.parametrize(
    "column,present,missing",
    [("P/E", "pe_ratio", "forward_pe"), ("Forward P/E", "forward_pe", "pe_ratio")],
)
def test_absent_fundamentals_never_borrow_related_columns(
    client, batch, column, present, missing
):
    headers = STOCK_HEADERS + [column, "Volume", "Low", "Sales", "Index", "Change"]
    row = STOCK_ROW + ["12.3", "1000000", "25", "30000", "S&P 500", "2.45%"]
    client.session.get = Mock(return_value=csv_response(headers, [row]))
    expected = {
        present: 12.3,
        missing: None,
        "avg_volume": None,
        "week_52_low": None,
        "price_to_free_cash_flow": None,
        "sales_growth_qtr": None,
        "rsi": None,
        "afterhours_change": None,
    }
    fields = list(expected)
    if batch:
        assert client.get_multiple_stocks_fundamentals(["AAPL"], fields) == [
            {"ticker": "AAPL", **expected}
        ]
    else:
        assert client.get_stock_fundamentals("AAPL", fields) == expected


def test_explicit_legacy_aliases_preserve_zero_and_missing_values(client):
    headers = STOCK_HEADERS + [
        "Sales Growth Quarter Over Quarter",
        "Analyst Recom",
        "Insider Ownership",
        "Institutional Ownership",
        "Forward P/E",
        "P/E",
    ]
    row = STOCK_ROW + ["0%", "2.1", "3%", "20%", "-", "22"]
    client.session.get = Mock(return_value=csv_response(headers, [row]))
    expected = {
        "sales_growth_qoq": 0.0,
        "recommendation": "2.1",
        "insider_own": "3%",
        "institutional_own": "20%",
        "forward_pe": None,
        "p_e": 22,
    }
    assert client.get_stock_fundamentals("AAPL", list(expected)) == expected


@pytest.mark.parametrize("empty_batch", [True, False])
def test_fallback_keeps_ticker_with_selected_or_missing_fields(client, empty_batch):
    client._fetch_ticker_fundamentals = (
        Mock(return_value=pd.DataFrame())
        if empty_batch
        else Mock(side_effect=RuntimeError("batch unavailable"))
    )
    client.get_stock_fundamentals = Mock(side_effect=[{"pe_ratio": 12}, None])
    assert client.get_multiple_stocks_fundamentals(["AAPL", "MSFT"], ["pe_ratio"]) == [
        {"ticker": "AAPL", "pe_ratio": 12},
        {"ticker": "MSFT", "pe_ratio": None},
    ]
    client.get_stock_fundamentals = Mock(return_value=None)
    assert client.get_multiple_stocks_fundamentals(["AAPL"], ["ticker", "eps"]) == [
        {"ticker": "AAPL", "eps": None},
    ]
