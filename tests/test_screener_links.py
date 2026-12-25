"""Regression tests for ranked Finviz chart links."""

import pytest

from src.kanchi_dividend import format_kanchi_dividend_report, rank_kanchi_dividends
from tests.factories import make_stock_data


@pytest.mark.parametrize(
    "symbols, expected",
    [
        (["ZED", "MID", "ABC.B", "ABC.A"], "ZED,MID,ABC.B"),
        (["ZED", "MID", "ABC.A", "ABC.B"], "ZED,MID,ABC.A"),
        (["ZED", "ABC.B", "ABC.A", "MID"], "ZED,ABC.B,ABC.A"),
        ([], None),
    ],
)
def test_kanchi_chart_link_at_rank_cutoff(symbols, expected):
    # Distinct yields fix the ranking independently of ticker tie-breaks.
    candidates = [
        make_stock_data(
            symbol,
            dividend_yield=7.0 - index,
            pe_ratio=10.0,
            pb_ratio=1.0,
            payout_ratio=40.0,
        )
        for index, symbol in enumerate(symbols)
    ]
    criteria = dict(
        yield_floor=3.0,
        max_pe=15.0,
        max_pb=2.0,
        max_pe_pb=22.5,
        max_payout_ratio=70.0,
    )
    rows = rank_kanchi_dividends(candidates, max_results=3, **criteria)
    lines = format_kanchi_dividend_report(rows, "", **criteria)
    links = [line for line in lines if "screener.ashx" in line]
    if expected is None:
        assert links == []
        assert lines[-2:] == ["", "No stocks passed the criteria."]
    else:
        assert links == [f"https://finviz.com/screener.ashx?v=111&t={expected}"]
