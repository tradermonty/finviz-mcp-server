"""Tests for institutional-flow tracker helpers and tool."""

from datetime import datetime
from unittest.mock import Mock

import pytest

from mcp.server.mcpserver.exceptions import ToolError
from src import server as server_module
from src.institutional_flow import (
    _flags_for,
    _flow_score,
    _insider_score,
    _ownership_score,
    _signal,
    build_institutional_flow_filters,
    calculate_ipo_age_days,
    format_institutional_flow_report,
    parse_ipo_date,
    rank_institutional_flows,
)
from tests.factories import make_stock_data


def test_build_institutional_flow_filters():
    assert build_institutional_flow_filters("midover", 10, "o500") == (
        "cap_midover,sh_price_o10,sh_avgvol_o500,geo_usa"
    )


def test_institutional_sub_scores():
    assert _flow_score(20) == 100.0
    assert _flow_score(7) == 80.0
    assert _flow_score(-10) == 25.0
    assert _ownership_score(45) == 100.0
    assert _ownership_score(85) == 40.0
    assert _ownership_score(5) == 20.0
    assert _insider_score(2) == 75.0
    assert _insider_score(None) == 50.0
    assert _signal(20, 85) == "STRONG-ACCUMULATION"
    assert _signal(-20, 20) == "STRONG-DISTRIBUTION"


def test_rank_institutional_flows_accumulation_and_distribution():
    accumulating = make_stock_data(
        "ACC",
        institutional_ownership=45.0,
        institutional_transactions=12.0,
        insider_transactions=2.0,
        performance_3m=10.0,
    )
    distributing = make_stock_data(
        "DIS",
        institutional_ownership=85.0,
        institutional_transactions=-20.0,
        insider_transactions=-2.0,
        performance_3m=35.0,
    )
    acc_rows = rank_institutional_flows(
        [accumulating, distributing],
        direction="accumulation",
        min_change_percent=5,
        min_ownership=10,
        max_ownership=90,
        max_results=10,
    )
    assert [row.stock.ticker for row in acc_rows] == ["ACC"]
    assert acc_rows[0].signal == "ACCUMULATION"
    dist_rows = rank_institutional_flows(
        [accumulating, distributing],
        direction="distribution",
        min_change_percent=5,
        min_ownership=10,
        max_ownership=90,
        max_results=10,
    )
    assert [row.stock.ticker for row in dist_rows] == ["DIS"]
    assert dist_rows[0].signal == "STRONG-DISTRIBUTION"
    assert "CROWDED-OWNERSHIP" in dist_rows[0].flags
    assert "EXTENDED" in dist_rows[0].flags
    assert "INSIDER-BUYING" in _flags_for(accumulating)


def test_rank_institutional_flows_all_interleaves_both_directions():
    candidates = [
        make_stock_data(
            "ACC6",
            institutional_ownership=50.0,
            institutional_transactions=6.0,
            insider_transactions=0.0,
        ),
        make_stock_data(
            "ACC7",
            institutional_ownership=50.0,
            institutional_transactions=7.0,
            insider_transactions=0.0,
        ),
        make_stock_data(
            "DIS",
            institutional_ownership=50.0,
            institutional_transactions=-30.0,
            insider_transactions=0.0,
        ),
    ]
    two = rank_institutional_flows(
        candidates,
        direction="all",
        min_change_percent=5,
        min_ownership=10,
        max_ownership=90,
        max_results=2,
        min_ipo_age_days=0,
    )
    assert [row.stock.ticker for row in two] == ["ACC6", "DIS"]
    three = rank_institutional_flows(
        candidates,
        direction="all",
        min_change_percent=5,
        min_ownership=10,
        max_ownership=90,
        max_results=3,
        min_ipo_age_days=0,
    )
    assert [row.stock.ticker for row in three] == ["ACC6", "DIS", "ACC7"]
    one_sided = rank_institutional_flows(
        candidates[:2],
        direction="all",
        min_change_percent=5,
        min_ownership=10,
        max_ownership=90,
        max_results=10,
        min_ipo_age_days=0,
    )
    assert [row.stock.ticker for row in one_sided] == ["ACC6", "ACC7"]


def test_ipo_age_parsing_and_recent_ipo_exclusion():
    as_of = datetime(2026, 12, 20).date()
    recent = make_stock_data(
        "NEW",
        ipo_date="04/16/2026",
        institutional_ownership=30.0,
        institutional_transactions=20.0,
    )
    old = make_stock_data(
        "OLD",
        ipo_date="03/01/2020",
        institutional_ownership=45.0,
        institutional_transactions=12.0,
    )
    assert parse_ipo_date("04/16/2026") == datetime(2026, 4, 16).date()
    assert calculate_ipo_age_days(recent, as_of) == 248
    excluded = rank_institutional_flows(
        [recent, old],
        direction="accumulation",
        min_change_percent=5,
        min_ownership=10,
        max_ownership=90,
        max_results=10,
        min_ipo_age_days=365,
        as_of=as_of,
    )
    assert [row.stock.ticker for row in excluded] == ["OLD"]
    included = rank_institutional_flows(
        [recent, old],
        direction="accumulation",
        min_change_percent=5,
        min_ownership=10,
        max_ownership=90,
        max_results=10,
        min_ipo_age_days=0,
        as_of=as_of,
    )
    assert {row.stock.ticker for row in included} == {"NEW", "OLD"}
    new_row = next(row for row in included if row.stock.ticker == "NEW")
    assert new_row.ipo_age_days == 248
    assert "RECENT-IPO" in new_row.flags


def test_format_institutional_flow_report():
    stock = make_stock_data(
        "ACC",
        institutional_ownership=45.0,
        institutional_transactions=12.0,
        insider_transactions=2.0,
    )
    rows = rank_institutional_flows(
        [stock],
        direction="accumulation",
        min_change_percent=5,
        min_ownership=10,
        max_ownership=90,
        max_results=10,
    )
    text = "\n".join(
        format_institutional_flow_report(
            rows,
            "filters",
            direction="accumulation",
            min_change_percent=5,
            min_ownership=10,
            max_ownership=90,
        )
    )
    assert "Institutional Flow Screening" in text
    assert "ACC" in text
    assert "Mixed direction mode" not in text
    assert "https://finviz.com/screener.ashx?v=111&t=ACC" in text


async def test_institutional_flow_tracker_mcp_tool(monkeypatch):
    rows = [
        make_stock_data(
            "ACC",
            ipo_date="03/01/2020",
            institutional_ownership=45.0,
            institutional_transactions=12.0,
            insider_transactions=2.0,
        ),
        make_stock_data(
            "NEW",
            ipo_date="04/16/2026",
            institutional_ownership=30.0,
            institutional_transactions=40.0,
        ),
    ]
    screener = Mock()
    screener.screen_stocks_raw.return_value = rows
    monkeypatch.setattr(server_module, "finviz_screener", screener)
    result = await server_module.server.call_tool(
        "institutional_flow_tracker", {"max_results": 5}
    )
    text = str(result)
    assert "ACC" in text
    assert "NEW" not in text
    assert "Institutional Flow Screening" in text
    assert screener.screen_stocks_raw.call_args.kwargs["max_results"] == 500
    with_recent = await server_module.server.call_tool(
        "institutional_flow_tracker",
        {"max_results": 5, "min_ipo_age_days": 0},
    )
    recent_text = str(with_recent)
    assert "NEW" in recent_text
    assert "RECENT-IPO" in recent_text


async def test_institutional_flow_tracker_rejects_invalid_params():
    with pytest.raises(ToolError, match="direction must be"):
        await server_module.server.call_tool(
            "institutional_flow_tracker", {"direction": "sideways"}
        )
    with pytest.raises(ToolError, match="min_ipo_age_days must be"):
        await server_module.server.call_tool(
            "institutional_flow_tracker", {"min_ipo_age_days": -1}
        )


def test_format_institutional_flow_report_notes_mixed_mode_only_for_all():
    stock = make_stock_data(
        "ACC",
        institutional_ownership=45.0,
        institutional_transactions=12.0,
        insider_transactions=2.0,
    )
    rows = rank_institutional_flows(
        [stock],
        direction="all",
        min_change_percent=5,
        min_ownership=10,
        max_ownership=90,
        max_results=10,
    )
    text = "\n".join(
        format_institutional_flow_report(
            rows,
            "filters",
            direction="all",
            min_change_percent=5,
            min_ownership=10,
            max_ownership=90,
        )
    )
    assert "Mixed direction mode" in text
