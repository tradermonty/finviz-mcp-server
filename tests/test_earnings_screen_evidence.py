"""Only a complete, authenticated export can establish zero matches."""

from datetime import datetime
from unittest.mock import Mock

import pytest
import requests

from src import server
from src.finviz_client.base import FinvizError
from src.finviz_client.screener import FinvizScreener

HEADER = "Ticker,Company,Price,Sector,Industry\n"


@pytest.fixture
def client(monkeypatch):
    screener = FinvizScreener(api_key="test-only")
    monkeypatch.setattr(server, "finviz_screener", screener)
    monkeypatch.setattr(screener, "rate_limit_delay", 0)
    monkeypatch.setattr(screener.session, "get", Mock())
    return screener


def export(body, status=200):
    response = requests.Response()
    response.status_code = status
    response._content = body.encode()
    return response


def test_verified_zero(client):
    client.session.get.return_value = export(HEADER)
    text = server.earnings_trading_screener()[0].text
    assert "authenticated Finviz Elite stock CSV validated" in text
    assert "0 rows, 0 matches" in text
    assert datetime.fromisoformat(text.split("Checked at ")[1].rstrip(".")).tzinfo
    params = client.session.get.call_args.kwargs["params"]
    assert params["auth"] == "test-only"
    assert params["f"] == (
        "cap_largeover,earningsdate_yesterdayafter|todaybefore,fa_epsrev_ep,"
        "fa_netmargin_3to,sh_avgvol_o200,sh_price_o30,ta_change_u,ta_perf_0to-4w"
    )
    assert (params["ft"], params["o"], params["ar"]) == ("4", "-epssurprise", "60")


@pytest.mark.parametrize(
    "status,body",
    [
        (403, HEADER),
        (206, HEADER),
        (200, "<html>"),
        (200, ""),
        (200, "Ticker\n"),
        (200, HEADER + "ABC,x\n"),
    ],
)
def test_invalid_export(client, status, body):
    client.session.get.return_value = export(body, status)
    with pytest.raises(FinvizError):
        client.earnings_trading_screener()


def test_unexpected_transport_failure(client):
    client.session.get.side_effect = RuntimeError("provider unavailable")
    with pytest.raises(FinvizError):
        client.earnings_trading_screener()


def test_incomplete_rows(client, monkeypatch):
    client.session.get.return_value = export(HEADER + "AAA,A,32,S,I\nBBB,B,33,S,I\n")
    monkeypatch.setattr(
        client, "_parse_stock_data_from_csv", Mock(side_effect=[Mock(), ValueError()])
    )
    with pytest.raises(FinvizError):
        client.earnings_trading_screener()


def test_unexpected_screen_failure(client, monkeypatch):
    monkeypatch.setattr(client, "_fetch_csv_data", Mock(side_effect=RuntimeError()))
    with pytest.raises(FinvizError):
        client.earnings_trading_screener()
