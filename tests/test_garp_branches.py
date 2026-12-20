"""Branch coverage for GARP scoring helpers."""

from src.garp import (
    _flags_for,
    _quality_score,
    _rating,
    _threshold_score,
    format_garp_report,
    rank_garp,
)
from tests.factories import make_stock_data


def _candidate(ticker="GARP", **overrides):
    data = dict(
        forward_pe=12.0,
        peg=0.8,
        price_to_free_cash_flow=14.0,
        eps_growth_next_y=25.0,
        eps_growth_next_5y=18.0,
        sales_past_5y=12.0,
        roe=22.0,
        profit_margin=18.0,
        debt_to_equity=0.3,
    )
    data.update(overrides)
    return make_stock_data(ticker, **data)


def _rank(stocks, min_score=60.0):
    return rank_garp(
        stocks,
        max_forward_pe=25,
        max_peg=2,
        max_pfcf=40,
        min_eps_growth_next_y=12,
        min_eps_growth_next_5y=10,
        min_sales_growth_5y=5,
        min_roe=10,
        min_profit_margin=5,
        max_debt_to_equity=2,
        min_score=min_score,
        max_results=10,
    )


def test_threshold_score_falls_back_for_nan():
    assert _threshold_score(float("nan"), ((10, 100), (float("-inf"), 0))) == 0


def test_quality_score_debt_branches_and_roic():
    base = dict(roe=22.0, profit_margin=18.0)
    assert _quality_score(make_stock_data("A", debt_to_equity=None, **base)) == 61.7
    assert _quality_score(make_stock_data("B", debt_to_equity=0.5, **base)) == 83.3
    assert _quality_score(make_stock_data("C", debt_to_equity=0.8, **base)) == 78.3
    assert _quality_score(make_stock_data("D", debt_to_equity=1.2, **base)) == 71.7
    assert _quality_score(make_stock_data("E", debt_to_equity=1.8, **base)) == 65.0
    assert _quality_score(make_stock_data("F", debt_to_equity=3.0, **base)) == 58.3
    with_roic = _quality_score(
        make_stock_data("G", debt_to_equity=0.3, roic=16.0, **base)
    )
    assert with_roic == 91.2


def test_flags_and_rating_bands():
    flagged = make_stock_data("FLAG", peg=1.8, debt_to_equity=2.0, profit_margin=2.0)
    flags = _flags_for(flagged)
    assert "HIGH-PEG" in flags
    assert "HIGH-LEVERAGE" in flags
    assert "LOW-MARGIN" in flags
    assert "NO-P/FCF" in flags

    assert _rating(85) == "GARP-LEADER"
    assert _rating(75) == "QUALITY-GARP"
    assert _rating(65) == "WATCH"
    assert _rating(50) == "WEAK"


def test_rank_garp_filter_branches():
    assert _rank([_candidate(forward_pe=None)]) == []
    assert _rank([_candidate(eps_growth_next_y=5.0)]) == []
    assert _rank([_candidate(eps_growth_next_5y=5.0)]) == []
    assert _rank([_candidate(sales_past_5y=2.0)]) == []
    assert _rank([_candidate(roe=5.0)]) == []
    assert _rank([_candidate(profit_margin=2.0)]) == []
    assert _rank([_candidate(debt_to_equity=3.0)]) == []
    assert _rank([_candidate()], min_score=99.0) == []


def test_format_garp_report_empty():
    lines = format_garp_report(
        [],
        "filters",
        max_forward_pe=25,
        max_peg=2,
        max_pfcf=40,
        min_score=60,
    )
    assert "No stocks passed the criteria." in "\n".join(lines)
