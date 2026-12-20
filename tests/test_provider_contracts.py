"""Offline fault injection for the live smoke harness."""

from types import SimpleNamespace
from unittest.mock import Mock
from urllib.parse import quote, quote_plus

import pytest
import requests
import test_live_mcp_smoke as smoke

KEY = "dummy-test key+/="


@pytest.mark.parametrize("path", sorted(set(smoke.FIELDS) - {"stdio"}))
async def test_transport_failure_cannot_pass(monkeypatch, tmp_path, path, caplog):
    summary = tmp_path / "summary"
    monkeypatch.setenv("SMOKE_SUMMARY", str(summary))
    monkeypatch.setenv("FINVIZ_API_KEY", KEY)
    monkeypatch.setenv("EDGAR_USER_AGENT", "Test test@example.com")
    monkeypatch.setattr("time.sleep", lambda _: None)
    get = Mock(side_effect=RuntimeError(f"https://example.org/?auth={quote_plus(KEY)}"))
    monkeypatch.setattr(requests.Session, "get", get)
    with pytest.raises(pytest.fail.Exception) as failure:
        await smoke.test_provider(path)
    assert get.called
    text = summary.read_text()
    assert f"| {path} |" in text and "Passed" not in text
    diagnostic = text + str(failure.value) + caplog.text
    assert "example.org" not in diagnostic
    assert KEY not in diagnostic and quote_plus(KEY) not in diagnostic


@pytest.mark.parametrize("value", [KEY, quote(KEY, safe=""), quote_plus(KEY)])
def test_output_failure_does_not_echo_key(value):
    with pytest.raises(smoke.InvalidResponse) as exc:
        smoke._check_output(f"message {value}", KEY)
    assert str(exc.value) == "Credential detected in output"


def _result(error, text):
    return SimpleNamespace(is_error=error, content=[SimpleNamespace(text=text)])


@pytest.mark.parametrize(
    "error,text",
    [
        (True, "AAPL\nPrice : $10.00"),
        (False, "Error for AAPL"),
        (False, "AAPL\nPrice : $0.00"),
    ],
)
def test_price_requires_success_and_value(error, text):
    with pytest.raises(smoke.InvalidResponse):
        smoke._check_price(_result(error, text), KEY)


def test_price_accepts_formatted_value():
    smoke._check_price(_result(False, "AAPL\nPrice          : $120.45\n"), KEY)


@pytest.mark.parametrize(
    "path,missing", [("edgar", "EDGAR_USER_AGENT"), ("sec", "FINVIZ_API_KEY")]
)
async def test_missing_credentials_skip_only_affected_probe(
    monkeypatch, tmp_path, path, missing
):
    summary = tmp_path / "summary"
    monkeypatch.setenv("SMOKE_SUMMARY", str(summary))
    monkeypatch.setenv("EDGAR_USER_AGENT", "Test test@example.com")
    monkeypatch.setenv("FINVIZ_API_KEY", KEY)
    monkeypatch.delenv(missing)
    monkeypatch.setattr(smoke, "_probe", lambda *_: 1)
    with pytest.raises(pytest.skip.Exception):
        await smoke.test_provider(path)
    await smoke.test_provider("edgar" if path == "sec" else "sec")
    assert f"Skipped (missing {missing})" in summary.read_text()
    assert "Passed | 1" in summary.read_text()


async def test_real_stdio_with_offline_export(monkeypatch):
    """Use the real CLI and MCP session, replacing only outbound HTTP."""
    params = smoke.StdioServerParameters
    script = """
import runpy
import requests

def fake_request(self, method, url, **kwargs):
    response = requests.Response()
    response.status_code = 200
    response.encoding = 'utf-8'
    response._content = (
        b'Ticker,Company,Price,Sector,Industry\\n'
        b'AAPL,Apple,120.45,Technology,Hardware\\n'
    )
    return response

requests.Session.request = fake_request
runpy.run_module('src.server', run_name='__main__')
"""

    def offline_params(**kwargs):
        kwargs["args"] = ["-c", script]
        return params(**kwargs)

    monkeypatch.setattr(smoke, "StdioServerParameters", offline_params)
    assert await smoke.asyncio.wait_for(smoke._stdio(KEY), timeout=30) >= 40
