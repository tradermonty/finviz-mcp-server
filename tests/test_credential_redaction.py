"""Synthetic credentials must not escape through MCP reports or diagnostics."""

import logging
from unittest.mock import Mock
from urllib.parse import quote, quote_plus

import pytest
import requests

from mcp.server.mcpserver.exceptions import ToolError
from src import server
from src.finviz_client.base import FinvizClient, FinvizRequestError
from src.finviz_client.screener import FinvizScreener
from src.models import StockData
from src.utils.diagnostics import sanitize_diagnostics

SECRET = "synthetic key+/=&secret"
VARIANTS = (SECRET, quote(SECRET, safe=""), quote_plus(SECRET))


def assert_no_secret(text):
    for value in VARIANTS:
        assert value not in text


def test_parameter_redaction_keeps_filters():
    result = sanitize_diagnostics({"auth": SECRET, "f": "cap_large", "o": "ticker"})
    assert_no_secret(result)
    assert "cap_large" in result and "ticker" in result
    for value in VARIANTS:
        assert_no_secret(sanitize_diagnostics(f"redirect?auth={value}&f=cap_large"))
        assert_no_secret(sanitize_diagnostics(f"unstructured {value}", [SECRET]))


async def test_successful_mcp_report_has_no_authenticated_link(
    monkeypatch, caplog, capsys
):
    monkeypatch.setenv("FINVIZ_API_KEY", SECRET)
    client = FinvizScreener(api_key=SECRET)
    monkeypatch.setattr(
        client,
        "earnings_winners_screener",
        Mock(
            return_value=[
                StockData(
                    ticker="TEST",
                    company_name="Synthetic Inc",
                    sector="Technology",
                    industry="Software",
                    price=30.0,
                )
            ]
        ),
    )
    monkeypatch.setattr(server, "finviz_screener", client)
    result = await server.server.call_tool("earnings_winners_screener", {})
    assert_no_secret(str(result) + caplog.text + capsys.readouterr().err)
    report = "\n".join(server._format_earnings_winners_list([], {}))
    assert "auth=" not in report
    assert "screener" in report and "cap_" in report


@pytest.mark.parametrize(
    "kind", [requests.Timeout, requests.ConnectionError, requests.HTTPError]
)
async def test_request_failure_is_safe_at_mcp_boundary(
    monkeypatch, caplog, capsys, kind
):
    monkeypatch.delenv("FINVIZ_API_KEY", raising=False)
    client = FinvizScreener(api_key=SECRET)
    monkeypatch.setattr("src.finviz_client.base.time.sleep", lambda _: None)
    message = f"503 redirect https://elite.finviz.com/export?auth={quote(SECRET, safe='')}&f=cap_large; key {SECRET}"
    monkeypatch.setattr(client.session, "get", Mock(side_effect=kind(message)))
    monkeypatch.setattr(server, "finviz_screener", client)
    with caplog.at_level(logging.DEBUG):
        with pytest.raises(ToolError) as exc:
            await server.server.call_tool("volume_surge_screener", {})
    combined = str(exc.value) + caplog.text + capsys.readouterr().err
    assert_no_secret(combined)
    assert "503" in combined and "cap_large" in combined
    assert "[REDACTED]" in combined


def test_success_diagnostics_and_transport_debug_are_safe(monkeypatch, caplog):
    monkeypatch.setenv("FINVIZ_API_KEY", SECRET)
    client = FinvizClient(api_key=SECRET)
    client.rate_limit_delay = 0
    response = requests.Response()
    response.status_code = 200
    response._content = b"Ticker\nTEST\n"
    monkeypatch.setattr(client.session, "get", Mock(return_value=response))
    with caplog.at_level(logging.DEBUG):
        client._make_request(client.EXPORT_URL, {"auth": SECRET, "f": "cap_large"})
        logging.getLogger("urllib3.connectionpool").debug(
            "GET /export?auth=%s&f=cap_large HTTP/1.1", quote_plus(SECRET)
        )
    assert_no_secret(caplog.text)
    assert "cap_large" in caplog.text
    assert client.session.get.call_args.kwargs["params"]["auth"] == SECRET


def test_nested_parameters_and_sequences_are_redacted_without_mutation():
    params = {
        "endpoint": "https://example.com/export",
        "params": {"token": "synthetic-nested-token", "f": "cap_large"},
        "redirects": [
            {"API_KEY": "synthetic-redirect-key"},
            ({"access_token": "synthetic-access-token"},),
        ],
    }
    result = sanitize_diagnostics(params)
    for value in (
        "synthetic-nested-token",
        "synthetic-redirect-key",
        "synthetic-access-token",
    ):
        assert value not in result
    assert "cap_large" in result
    assert params["params"]["token"] == "synthetic-nested-token"


@pytest.mark.parametrize("failure", [False, True])
async def test_extra_credential_is_redacted_in_real_request_diagnostics(
    monkeypatch, caplog, capsys, failure
):
    secondary = "synthetic-secondary-credential"
    client = FinvizScreener(api_key="synthetic-primary-credential")
    monkeypatch.delenv("FINVIZ_API_KEY", raising=False)
    monkeypatch.setattr("src.finviz_client.base.time.sleep", lambda _: None)
    real_request = client._make_request

    def inject_extra_credential(url, params):
        return real_request(url, dict(params, token=secondary))

    monkeypatch.setattr(client, "_make_request", inject_extra_credential)
    http_response = requests.Response()
    http_response.status_code = 200
    http_response._content = (
        b"Ticker,Company,Price,Sector,Industry\nTEST,Synthetic,30,Technology,Software\n"
    )
    client.session.get = Mock(
        side_effect=(
            requests.ConnectionError("proxy rejected " + secondary) if failure else None
        ),
        return_value=http_response,
    )
    monkeypatch.setattr(server, "finviz_screener", client)
    with caplog.at_level(logging.DEBUG):
        if failure:
            with pytest.raises(ToolError) as exc:
                await server.server.call_tool("volume_surge_screener", {})
            text = str(exc.value)
        else:
            text = str(await server.server.call_tool("volume_surge_screener", {}))
    text += caplog.text + capsys.readouterr().err
    assert secondary not in text
    assert client.api_key not in text
    assert "cap_smallover" in caplog.text
    assert client.session.get.call_args.kwargs["params"]["token"] == secondary


@pytest.mark.parametrize(
    "encoded",
    [
        "synthetic%2b%2fkey",
        "synthetic%2B%2fkey",
        "%73ynthetic%2b%2Fkey",
    ],
)
async def test_encoded_secret_hex_case_is_safe_at_mcp_boundary(
    monkeypatch, caplog, capsys, encoded
):
    client = FinvizScreener(api_key="synthetic+/key")
    monkeypatch.delenv("FINVIZ_API_KEY", raising=False)
    monkeypatch.setattr("src.finviz_client.base.time.sleep", lambda _: None)
    client.session.get = Mock(
        side_effect=requests.ConnectionError("proxy rejected credential " + encoded)
    )
    monkeypatch.setattr(server, "finviz_screener", client)
    with caplog.at_level(logging.DEBUG):
        with pytest.raises(ToolError) as exc:
            await server.server.call_tool("volume_surge_screener", {})
    text = str(exc.value) + caplog.text + capsys.readouterr().err
    assert encoded not in text
    assert client.api_key not in text
    assert "proxy rejected credential" in text
    assert "cap_smallover" in text


def test_mapping_style_credentials_are_redacted():
    for text in (
        "{'auth': 'synthetic-map-secret', 'f': 'cap_large'}",
        '{"api_key": "synthetic-map-secret", "f": "cap_large"}',
    ):
        result = sanitize_diagnostics(text)
        assert "synthetic-map-secret" not in result
        assert "cap_large" in result
    assert "synthetic-map-secret" not in sanitize_diagnostics(
        "Authorization: 'synthetic-map-secret'"
    )


def test_helper_failure_logs_are_sanitized_without_env(monkeypatch, caplog):
    monkeypatch.delenv("FINVIZ_API_KEY", raising=False)
    client = FinvizClient(api_key=SECRET)

    def fail(url, params):
        raise requests.ConnectionError(
            "503 redirect https://elite.finviz.com/export"
            f"?auth={quote(SECRET, safe='')}&f=cap_large; key {SECRET}"
        )

    monkeypatch.setattr(client, "_make_request", fail)
    with caplog.at_level(logging.DEBUG):
        result = client._fetch_csv_from_url(client.EXPORT_URL, {"f": "cap_large"})
    assert result.empty
    assert_no_secret(caplog.text)
    assert "503" in caplog.text and "cap_large" in caplog.text


def test_urllib3_retry_log_is_redacted(monkeypatch, caplog):
    monkeypatch.delenv("FINVIZ_API_KEY", raising=False)
    with caplog.at_level(logging.DEBUG):
        logging.getLogger("urllib3.util.retry").warning(
            "Retrying after connection broken for url: "
            "https://elite.finviz.com/export?auth=%s&f=cap_large",
            quote_plus(SECRET),
        )
    assert_no_secret(caplog.text)
    assert "cap_large" in caplog.text


async def test_unexpected_client_exception_is_sanitized_at_mcp_boundary(
    monkeypatch, caplog, capsys
):
    monkeypatch.delenv("FINVIZ_API_KEY", raising=False)
    client = FinvizScreener(api_key=SECRET)

    def fail():
        raise RuntimeError(
            "503 redirect https://elite.finviz.com/export"
            f"?auth={quote(SECRET, safe='')}&f=cap_smallover; key {SECRET}"
        )

    monkeypatch.setattr(client, "volume_surge_screener", fail)
    monkeypatch.setattr(server, "finviz_screener", client)
    with caplog.at_level(logging.DEBUG):
        with pytest.raises(ToolError) as exc:
            await server.server.call_tool("volume_surge_screener", {})
    combined = str(exc.value) + caplog.text + capsys.readouterr().err
    assert_no_secret(combined)
    assert "Tool execution failed" in str(exc.value)


def test_generated_screener_links_never_include_credentials(monkeypatch):
    monkeypatch.setenv("FINVIZ_API_KEY", SECRET)
    url = server._generate_finviz_url("smallover", "thisweek")
    assert_no_secret(url)
    assert "auth" not in url


@pytest.mark.parametrize(
    "error",
    [OSError(5, SECRET), UnicodeDecodeError("utf8", b"x", 0, 1, SECRET)],
)
async def test_mcp_masks_exception_attributes(monkeypatch, caplog, error):
    monkeypatch.setenv("FINVIZ_API_KEY", SECRET)
    # Patching the shared instance can leave a bound method shadowing later class mocks.
    monkeypatch.setattr(
        FinvizScreener, "volume_surge_screener", Mock(side_effect=error)
    )
    with pytest.raises(ToolError) as exc:
        await server.server.call_tool("volume_surge_screener", {})
    assert "Tool execution failed" in str(exc.value)
    assert_no_secret(str(exc.value) + caplog.text)


def test_unquoted_bearer_header():
    message = sanitize_diagnostics(
        "Authorization: Bearer test-only.token+value=, status 403"
    )
    assert message == "Authorization: Bearer [REDACTED], status 403"


def test_shared_screener_has_no_instance_method_override():
    assert "volume_surge_screener" not in server.finviz_screener.__dict__


def test_filing_summary_error_dict_does_not_expose_credentials(monkeypatch):
    from src.finviz_client.sec_filings import FinvizSECFilingsClient

    monkeypatch.delenv("FINVIZ_API_KEY", raising=False)
    client = FinvizSECFilingsClient(api_key=SECRET)
    monkeypatch.setattr(
        client,
        "get_sec_filings",
        Mock(side_effect=RuntimeError(f"request failed: auth={SECRET}")),
    )
    summary = client.get_filing_summary("AAPL")
    assert_no_secret(str(summary))
    assert "[REDACTED]" in summary["error"]
