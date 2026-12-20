"""Branch coverage for CANSLIM scoring helpers."""

from src.canslim import (
    _as_float,
    _relative_distance,
    calculate_market_direction,
    canslim_rating,
    format_canslim_report,
    rank_canslim,
    score_annual_growth,
    score_current_earnings,
    score_institutional,
    score_leadership,
    score_newness,
    score_supply_demand,
)
from tests.factories import make_stock_data


def test_current_earnings_score_boundaries():
    assert score_current_earnings(make_stock_data("A", eps_growth_qtr=None)) == 0.0
    assert (
        score_current_earnings(
            make_stock_data("B", eps_growth_qtr=35.0, sales_growth_qtr=None)
        )
        == 40.0
    )
    assert (
        score_current_earnings(
            make_stock_data("C", eps_growth_qtr=35.0, sales_growth_qtr=20.0)
        )
        == 80.0
    )
    assert (
        score_current_earnings(
            make_stock_data("D", eps_growth_qtr=20.0, sales_growth_qtr=12.0)
        )
        == 60.0
    )
    assert (
        score_current_earnings(
            make_stock_data("E", eps_growth_qtr=12.0, sales_growth_qtr=5.0)
        )
        == 40.0
    )
    assert (
        score_current_earnings(
            make_stock_data("F", eps_growth_qtr=5.0, sales_growth_qtr=5.0)
        )
        == 0.0
    )


def test_annual_growth_score_boundaries():
    assert score_annual_growth(make_stock_data("A", eps_growth_past_5y=None)) == 0.0
    assert (
        score_annual_growth(
            make_stock_data("B", eps_growth_past_5y=35.0, sales_past_5y=20.0)
        )
        == 70.0
    )
    assert (
        score_annual_growth(
            make_stock_data("C", eps_growth_past_5y=35.0, sales_past_5y=10.0)
        )
        == 56.0
    )
    assert (
        score_annual_growth(
            make_stock_data("D", eps_growth_past_5y=27.0, sales_past_5y=20.0)
        )
        == 50.0
    )
    assert (
        score_annual_growth(
            make_stock_data("E", eps_growth_past_5y=18.0, sales_past_5y=10.0)
        )
        == 30.0
    )
    assert (
        score_annual_growth(
            make_stock_data("F", eps_growth_past_5y=10.0, sales_past_5y=10.0)
        )
        == 0.0
    )


def test_newness_score_branches():
    # Relative 52w distance missing: computed from price and 52w high.
    computed = make_stock_data(
        "A",
        high_52w_relative=None,
        price=100.0,
        week_52_high=100.0,
        relative_volume=1.5,
    )
    assert score_newness(computed) == 80.0

    # No distance at all.
    assert (
        score_newness(
            make_stock_data(
                "B",
                high_52w_relative=None,
                price=None,
                week_52_high=None,
                relative_volume=1.0,
            )
        )
        == 20.0
    )

    # Falls back to rel_volume when relative_volume is missing.
    fallback = make_stock_data(
        "C", high_52w_relative=-12.0, relative_volume=None, rel_volume=1.5
    )
    assert score_newness(fallback) == 60.0

    assert (
        score_newness(
            make_stock_data("D", high_52w_relative=-20.0, relative_volume=1.0)
        )
        == 40.0
    )
    assert (
        score_newness(
            make_stock_data("E", high_52w_relative=-30.0, relative_volume=1.0)
        )
        == 20.0
    )


def test_supply_demand_score_branches():
    assert (
        score_supply_demand(make_stock_data("A", relative_volume=None, rel_volume=None))
        == 0.0
    )
    assert (
        score_supply_demand(make_stock_data("B", relative_volume=None, rel_volume=1.6))
        == 80.0
    )
    assert score_supply_demand(make_stock_data("C", relative_volume=2.1)) == 100.0
    assert score_supply_demand(make_stock_data("D", relative_volume=1.3)) == 60.0
    assert score_supply_demand(make_stock_data("E", relative_volume=1.05)) == 40.0
    assert score_supply_demand(make_stock_data("F", relative_volume=0.5)) == 20.0


def test_leadership_score_branches():
    assert score_leadership(make_stock_data("A"), {}) == 0.0
    partial_benchmark = {"performance_3m": 10.0}
    assert (
        score_leadership(make_stock_data("B", performance_3m=15.0), partial_benchmark)
        == 60.0
    )
    assert (
        score_leadership(make_stock_data("C", performance_3m=5.0), partial_benchmark)
        == 40.0
    )
    assert (
        score_leadership(make_stock_data("D", performance_3m=-15.0), partial_benchmark)
        == 20.0
    )


def test_institutional_score_branches():
    assert (
        score_institutional(make_stock_data("A", institutional_ownership=None)) == 0.0
    )
    assert (
        score_institutional(make_stock_data("B", institutional_ownership=25.0)) == 80.0
    )
    assert (
        score_institutional(make_stock_data("C", institutional_ownership=75.0)) == 60.0
    )
    assert (
        score_institutional(make_stock_data("D", institutional_ownership=85.0)) == 40.0
    )
    assert (
        score_institutional(make_stock_data("E", institutional_ownership=5.0)) == 20.0
    )


def test_float_and_relative_distance_helpers():
    assert _as_float(None) is None
    assert _as_float(True) is None
    assert _as_float(5) == 5.0
    assert _as_float(" 12.5% ") == 12.5
    assert _as_float("1,000") == 1000.0
    assert _as_float("   ") is None
    assert _as_float("not-a-number") is None
    assert _as_float(object()) is None

    assert _relative_distance("3.5%") == 3.5
    assert _relative_distance("3.5") is None
    assert _relative_distance(None) is None


def test_market_direction_numeric_and_band_branches():
    strong = calculate_market_direction(
        {"price": 100.0, "sma_50": 90.0, "sma_200": 80.0}
    )
    assert (strong.score, strong.label) == (100.0, "strong_uptrend")

    capped = calculate_market_direction(
        {"price": 100.0, "sma_50": 90.0, "sma_200": 110.0}
    )
    assert (capped.score, capped.label) == (40.0, "strong_uptrend")

    uptrend = calculate_market_direction({"price": 100.0, "sma_50": "0.5%"})
    assert (uptrend.score, uptrend.label) == (60.0, "uptrend")

    downtrend = calculate_market_direction({"price": 100.0, "sma_50": "-3%"})
    assert (downtrend.score, downtrend.label) == (20.0, "downtrend")

    bear = calculate_market_direction({"price": 100.0, "sma_50": "-6%"})
    assert (bear.score, bear.label) == (0.0, "bear_market")

    unavailable = calculate_market_direction({"price": 100.0})
    assert (unavailable.score, unavailable.label) == (0.0, "unavailable")


def test_canslim_rating_bands():
    assert canslim_rating(95) == "Exceptional+"
    assert canslim_rating(85) == "Exceptional"
    assert canslim_rating(75) == "Strong"
    assert canslim_rating(65) == "Above Average"
    assert canslim_rating(55) == "Average"
    assert canslim_rating(45) == "Below Average"
    assert canslim_rating(30) == "Weak"


def test_rank_skips_low_score_and_report_warns_below_market_gate():
    stock = make_stock_data("LOW")
    rows = rank_canslim(
        [stock],
        benchmark_perf={},
        market_score=0.0,
        min_score=99.0,
        max_results=5,
    )
    assert rows == []

    market = calculate_market_direction({"price": 100.0, "sma_50": "-6%"})
    lines = format_canslim_report([], "filters", market, min_score=50.0)
    text = "\n".join(lines)
    assert "WARNING: M score below 40" in text
    assert "No stocks passed the criteria." in text
