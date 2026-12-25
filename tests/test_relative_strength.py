"""Tests for the relative-strength-vs-benchmark screening tool."""

from unittest.mock import Mock

import pytest

from mcp.server.mcpserver.exceptions import ToolError
from src import server as server_module
from src.finviz_client.base import FinvizClient
from src.finviz_client.screener import FinvizScreener
from src.relative_strength import (
    build_relative_strength_filters,
    format_relative_strength_report,
    rank_relative_strength,
)
from tests.factories import make_stock_data


def test_build_relative_strength_filters():
    assert build_relative_strength_filters("smallover", 10, "o500") == (
        "cap_smallover,sh_price_o10,sh_avgvol_o500"
    )
    assert build_relative_strength_filters("large", "u50", 500000) == (
        "cap_large,sh_price_u50,sh_avgvol_o500"
    )


def test_rank_relative_strength_filters_and_sorts():
    stocks = [
        make_stock_data("AAA", performance_3m=10.0, performance_6m=20.0),
        make_stock_data("BBB", performance_3m=30.0, performance_6m=40.0),
        make_stock_data("CCC", performance_3m=10.0, performance_6m=-10.0),
        make_stock_data("DDD", performance_3m=None, performance_6m=50.0),
    ]
    ranked = rank_relative_strength(
        stocks, benchmark_3m=0.0, benchmark_6m=0.0, max_results=10
    )
    assert [row.stock.ticker for row in ranked] == ["BBB", "AAA"]
    assert ranked[0].average_excess == pytest.approx(35.0)
    assert ranked[1].average_excess == pytest.approx(15.0)


def test_format_relative_strength_report():
    stock = make_stock_data(
        "AAA", performance_3m=10.0, performance_6m=20.0, market_cap=2000.0
    )
    row = rank_relative_strength([stock], 0.0, 0.0, 10)[0]
    lines = format_relative_strength_report([row], "SPY", -5.96, -2.28, "filters")
    text = "\n".join(lines)
    assert "Relative Strength vs SPY" in text
    assert "AAA" in text
    assert "Benchmark 3M: -5.96%" in text


PERFORMANCE = "Performance (Quarter),Performance (Half Year)"


def _stocks(*rows, headers=PERFORMANCE):
    return f"Ticker,Company,Price,Sector,Industry,{headers}\n" + "".join(
        f"{ticker},Example,25,Tech,Software,{values}\n" for ticker, values in rows
    )


@pytest.fixture
def exports(monkeypatch):
    """Exercise the MCP entry point and both CSV readers, replacing only HTTP."""
    responses = {
        "SPY": (
            "Ticker,Company,Price,Security Type,Assets Under Management,"
            f"Net Expense Ratio,{PERFORMANCE}\n"
            "SPY,Example ETF,500,Exchange Traded Fund,1000000,0.1%,-5.96%,-2.28%\n"
        ),
        "-perf13w": _stocks(("AAA", "20%,10%"), ("BBB", "5%,5%")),
        "-perf26w": _stocks(("CCC", "10%,30%"), ("BBB", "5%,5%")),
    }

    def fetch(url, params):
        if params.get("t") == "SPY" and params["type"] == "stocks":
            return Mock(status_code=200, text=_stocks())
        return Mock(status_code=200, text=responses[params.get("t") or params["o"]])

    for name, factory in (
        ("finviz_client", FinvizClient),
        ("finviz_screener", FinvizScreener),
    ):
        client = factory(api_key="synthetic-key")
        client._make_request = Mock(side_effect=fetch)
        monkeypatch.setattr(server_module, name, client)
    return responses


async def _screen(**kwargs):
    result = await server_module.server.call_tool("relative_strength_screener", kwargs)
    content = (
        result.content
        if hasattr(result, "content")
        else (result[0] if isinstance(result, tuple) else result)
    )
    return content[0].text


@pytest.mark.parametrize("volume", [500000, 500000.0, "500000", "500000.0", "o500"])
async def test_equivalent_volume_inputs_filter_both_exports(exports, volume):
    await _screen(min_avg_volume=volume)
    calls = server_module.finviz_screener._make_request.call_args_list
    assert [c.args[1]["f"] for c in calls] == [
        "cap_smallover,sh_price_o10,sh_avgvol_o500"
    ] * 2


@pytest.mark.parametrize(
    "param,value",
    [
        ("market_cap", "frange"),
        ("market_cap", "smallover,sec_energy"),
        ("min_price", "bogus"),
        ("min_price", "o10,sec_energy"),
        ("min_price", "NaN"),
        ("min_price", "-2"),
        ("min_avg_volume", "inf"),
        ("min_avg_volume", "o500,sec_energy"),
        ("min_avg_volume", "500to100"),
        ("min_avg_volume", "frange"),
    ],
)
async def test_invalid_filter_stops_before_fetch(exports, param, value):
    with pytest.raises(ToolError, match=param):
        await _screen(**{param: value})
    server_module.finviz_client._make_request.assert_not_called()
    server_module.finviz_screener._make_request.assert_not_called()


def test_custom_liquidity_thresholds_keep_their_units():
    assert build_relative_strength_filters("", "10.0", "o500") == (
        "sh_price_o10,sh_avgvol_o500"
    )
    assert build_relative_strength_filters("large", 12.5, 525000) == (
        "cap_large,sh_price_12.5to,sh_avgvol_525to"
    )
    assert build_relative_strength_filters("smallover", "o10", "500to1500") == (
        "cap_smallover,sh_price_o10,sh_avgvol_500to1500"
    )


async def test_relative_strength_screener_mcp_tool(exports):
    text = await _screen(max_results=2)
    assert "Benchmark 3M: -5.96% | 6M: -2.28%" in text
    assert "| 1 | CCC |" in text and "+24.12pt" in text
    assert "| 2 | AAA |" in text and "| BBB |" not in text
    requests = server_module.finviz_screener._make_request.call_args_list
    assert [(c.args[1]["o"], c.args[1]["ar"]) for c in requests] == [
        ("-perf13w", "500"),
        ("-perf26w", "500"),
    ]


@pytest.mark.parametrize("invalid", ["NaN%", "inf%", "-"])
async def test_unusable_benchmark_stops_screening(exports, invalid):
    exports["SPY"] = exports["SPY"].replace("-5.96%", invalid)
    with pytest.raises(ToolError, match="(?i)benchmark"):
        await _screen()
    server_module.finviz_screener._make_request.assert_not_called()


async def test_nonfinite_candidates_do_not_displace_valid_winners(exports):
    exports["-perf13w"] = _stocks(("BAD", "NaN%,55%"), ("INF", "50%,inf%"))
    text = await _screen(max_results=1)
    assert "| 1 | CCC |" in text


@pytest.mark.parametrize("order", ["-perf13w", "-perf26w"])
@pytest.mark.parametrize("remaining", PERFORMANCE.split(","))
async def test_missing_return_column_fails_entire_screen(exports, order, remaining):
    exports[order] = _stocks(("XYZ", "50%"), headers=remaining)
    with pytest.raises(ToolError, match="(?i)performance"):
        await _screen()


async def test_complete_second_sighting_replaces_missing_returns(exports):
    exports["-perf13w"] = _stocks(("CCC", "10%,-"), ("BBB", "5%,5%"))
    text = await _screen()
    assert "| 1 | CCC |" in text and "| 2 | BBB |" in text
    assert text.count("| BBB |") == 1


async def test_unusable_returns_are_not_reported_as_zero_matches(exports):
    exports["-perf13w"] = _stocks(("AAA", "10%,-"))
    exports["-perf26w"] = _stocks(("AAA", "-,20%"))
    with pytest.raises(ToolError, match="(?i)performance"):
        await _screen()

    # Equality in either period does not beat the benchmark.
    exports["-perf13w"] = _stocks(("AAA", "-5.96%,20%"))
    exports["-perf26w"] = _stocks(("BBB", "10%,-2.28%"))
    assert "No stocks beat" in await _screen()


async def test_header_only_exports_are_valid_only_if_both_columns_exist(exports):
    exports["-perf13w"] = exports["-perf26w"] = _stocks()
    assert "No stocks beat" in await _screen()
    exports["-perf26w"] = _stocks(headers="Performance (Half Year)")
    with pytest.raises(ToolError, match="Performance .Quarter"):
        await _screen()


async def test_stock_benchmark_cannot_outrank_itself_on_a_later_quote(exports):
    exports["AAA"] = _stocks(("AAA", "1%,1%"))
    text = await _screen(benchmark_ticker="aaa")
    assert "| AAA |" not in text and "| 1 | CCC |" in text


async def test_relative_strength_screener_rejects_bad_benchmark():
    with pytest.raises(ToolError, match="Invalid benchmark_ticker"):
        await server_module.server.call_tool(
            "relative_strength_screener", {"benchmark_ticker": "BAD!"}
        )


@pytest.mark.parametrize(
    "mode,winner,score",
    [
        ("classic", "AAA", "+30.00pt"),
        ("short_term", "BBB", "+28.00pt"),
        ("medium_term", "CCC", "+22.80pt"),
        ("long_term", "DDD", "+33.50pt"),
    ],
)
async def test_mode_changes_winner_and_chart_after_ranking(
    exports, mode, winner, score
):
    headers = PERFORMANCE + ",Performance (Month),Performance (Year)"
    exports["SPY"] = (
        exports["SPY"]
        .replace(PERFORMANCE, headers)
        .replace("-5.96%,-2.28%", "5%,10%,2%,20%")
    )
    exports["-perf13w"] = _stocks(
        ("AAA", "15%,60%,-8%,10%"),
        ("BBB", "25%,20%,42%,20%"),
        ("FAIL3", "5%,99%,200%,500%"),
        headers=headers,
    )
    exports["-perf26w"] = _stocks(
        ("CCC", "20%,35%,36%,20%"),
        ("DDD", "10%,15%,2%,120%"),
        ("FAIL6", "99%,10%,200%,500%"),
        headers=headers,
    )
    text = await _screen(ranking_mode=mode, max_results=1)
    assert f"Ranking: {mode} " in text
    assert f"| 1 | {winner} |" in text
    assert f"| {score} |" in text
    assert text.splitlines()[-1] == f"https://finviz.com/screener.ashx?v=211&t={winner}"
    if mode == "classic":
        assert text == await _screen(max_results=1)
    elif mode == "long_term":
        assert "12M: +20.00%" in text and "12M Excess" in text
    else:
        assert "1M: +2.00%" in text and "1M Excess" in text


@pytest.mark.parametrize("first,second", [("ABC.B", "ABC.A"), ("ABC.A", "ABC.B")])
async def test_rs_chart_preserves_ties_and_share_class_at_cutoff(
    exports, first, second
):
    exports["-perf13w"] = _stocks(("ZED", "10%,10%"), (first, "10%,10%"))
    exports["-perf26w"] = _stocks((second, "10%,10%"), ("ZED", "10%,10%"))
    link = "https://finviz.com/screener.ashx?v=211&t="
    assert (await _screen(max_results=2)).splitlines()[-1] == f"{link}ZED,{first}"
    assert (await _screen()).splitlines()[-1] == f"{link}ZED,{first},{second}"
    exports["-perf13w"] = exports["-perf26w"] = _stocks()
    assert "screener.ashx" not in await _screen()


@pytest.mark.parametrize(
    "mode,period",
    [("short_term", "Month"), ("medium_term", "Month"), ("long_term", "Year")],
)
async def test_extra_return_required_only_for_selected_mode(exports, mode, period):
    with pytest.raises(ToolError, match="(?i)benchmark"):
        await _screen(ranking_mode=mode)
    server_module.finviz_screener._make_request.assert_not_called()
    headers = PERFORMANCE + f",Performance ({period})"
    exports["SPY"] = (
        exports["SPY"]
        .replace(PERFORMANCE, headers)
        .replace("-5.96%,-2.28%", "1%,2%,3%")
    )
    with pytest.raises(ToolError, match=period):
        await _screen(ranking_mode=mode)
    exports["-perf13w"] = _stocks(
        ("AAA", "99%,99%,-"), ("BAD", "80%,80%,inf%"), headers=headers
    )
    exports["-perf26w"] = _stocks(("AAA", "2%,3%,4%"), headers=headers)
    text = await _screen(ranking_mode=mode)
    assert "| 1 | AAA |" in text and "| +1.00pt |" in text
    assert "BAD" not in text and "99.00%" not in text


async def test_unknown_ranking_mode_stops_before_fetch(exports):
    with pytest.raises(ToolError, match="ranking_mode"):
        await _screen(ranking_mode="unknown")
    server_module.finviz_client._make_request.assert_not_called()
    server_module.finviz_screener._make_request.assert_not_called()
