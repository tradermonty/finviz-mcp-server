"""Branch coverage for filter conversion helpers."""

from src.finviz_client.base import FinvizClient


def _client():
    return FinvizClient(api_key="dummy-key")


def test_safe_price_conversion_variants():
    client = _client()
    assert client._safe_price_conversion("o5") == "o5"
    assert client._safe_price_conversion("u10") == "u10"
    assert client._safe_price_conversion("12.0") == "12"
    assert client._safe_price_conversion("12.5") == "12.5"
    assert client._safe_price_conversion("abc") == "abc"
    assert client._safe_price_conversion(12) == "12"
    assert client._safe_price_conversion(12.5) == "12.5"
    assert client._safe_price_conversion(None) == "None"


def test_volume_conversion_variants():
    client = _client()
    assert client._convert_volume_to_finviz_format("o500") == "o500"
    assert client._convert_volume_to_finviz_format("") == ""
    assert client._convert_volume_to_finviz_format("frange") == "frange"
    assert client._convert_volume_to_finviz_format("100to500") == "100to500"
    assert client._convert_volume_to_finviz_format(2_000_000) == "o2000"
    assert client._convert_volume_to_finviz_format(750_000) == "o750"
    assert client._convert_volume_to_finviz_format(400_000) == "o400"
    assert client._convert_volume_to_finviz_format(300_000) == "o300"
    assert client._convert_volume_to_finviz_format(50_000) == "o50"
    assert client._convert_volume_to_finviz_format(0) == "o0"
    assert client._convert_volume_to_finviz_format("500000") == "o500"
    assert client._convert_volume_to_finviz_format("abc") == "o100"
    assert client._convert_volume_to_finviz_format(None) == "o100"


def test_safe_numeric_conversion_variants():
    client = _client()
    assert client._safe_numeric_conversion("o10") == "10"
    assert client._safe_numeric_conversion("12.0") == "12"
    assert client._safe_numeric_conversion("abc") == "abc"
    assert client._safe_numeric_conversion(7) == "7"
    assert client._safe_numeric_conversion(None) == "None"


def test_range_filter_max_only_and_preset_max_variants():
    client = _client()
    # Non-preset max-only branches.
    params = client._convert_filters_to_finviz({"rsi_max": 70})
    assert "ta_rsi_to70" in params["f"]
    params = client._convert_filters_to_finviz({"dividend_yield_max": 5})
    assert "fa_div_to5" in params["f"]
    # Converted preset max branch.
    params = client._convert_filters_to_finviz({"price_max": "u30"})
    assert "sh_price_u30" in params["f"]
    # Raw preset max branch for price change.
    params = client._convert_filters_to_finviz({"price_change_max": "u10"})
    assert "ta_change_u10" in params["f"]


def test_special_screener_paths():
    client = _client()
    afterhours = client._convert_filters_to_finviz(
        {
            "earnings_date": "thisweek",
            "price_change_min": 2.0,
            "market_cap": "smallover",
        }
    )
    assert "ta_change_u2" in afterhours["f"]
    assert "earningsdate_thisweek" in afterhours["f"]

    trading = client._convert_filters_to_finviz(
        {"screener_type": "earnings_trading", "volatility_min": 1.0}
    )
    assert "ta_volatility_1tox" in trading["f"]

    uptrend = client._convert_filters_to_finviz(
        {
            "market_cap": "microover",
            "near_52w_high": 30,
            "avg_volume_min": "oo5",
            "price_min": "o5",
        }
    )
    assert "sh_avgvol_o5" in uptrend["f"]
    assert "sh_price_o5" in uptrend["f"]


def test_generic_filter_branches():
    client = _client()
    params = client._convert_filters_to_finviz(
        {"market_cap_min": 10, "market_cap_max": 20}
    )
    assert "cap_10to20" in params["f"]

    params = client._convert_filters_to_finviz({"market_cap_min": 10})
    assert "cap_10to" in params["f"]

    params = client._convert_filters_to_finviz(
        {
            "near_52w_high": 30,
            "performance_4w_positive": True,
            "sma20_above": True,
            "sma50_above": True,
            "sma50_above_sma200": True,
        }
    )
    assert "ta_highlow52w_a30h" in params["f"]
    assert "ta_perf2_4wup" in params["f"]
    assert "ta_sma20_pa" in params["f"]
    assert "ta_sma50_pa" in params["f"]
    assert "ta_sma50_sa200" in params["f"]

    params = client._convert_filters_to_finviz(
        {"earnings_date": {"start": "2026-01-02", "end": "2026-01-09"}}
    )
    assert "earningsdate_01-02-2026x01-09-2026" in params["f"]

    params = client._convert_filters_to_finviz(
        {"earnings_date": ["today_after", "tomorrow_before"]}
    )
    assert "earningsdate_todayafter|tomorrowbefore" in params["f"]

    params = client._convert_filters_to_finviz(
        {
            "earnings_date": "next_week",
            "earnings_recent": True,
            "earnings_revision_positive": True,
            "price_change_positive": True,
            "performance_4w_range": "0_to_negative_4w",
            "volatility_min": 1.0,
            "afterhours_change_min": 2.0,
            "exclude_etfs": True,
        }
    )
    assert "earningsdate_yesterdayafter|todaybefore" in params["f"]
    assert "fa_epsrev_ep" in params["f"]
    assert "ta_change_u" in params["f"]
    assert "ta_perf_0to-4w" in params["f"]
    assert "ta_volatility_1tox" in params["f"]
    assert "ah_change_u2" in params["f"]
    assert "geo_usa" in params["f"]


def test_sort_order_ascending():
    client = _client()
    params = client._convert_filters_to_finviz(
        {"sort_by": "ticker", "sort_order": "asc"}
    )
    assert params["o"] == "ticker"


def test_format_date_for_finviz_variants():
    client = _client()
    assert client._format_date_for_finviz("01-02-2026") == "01-02-2026"
    assert client._format_date_for_finviz("01/02/2026") == "01-02-2026"
    assert client._format_date_for_finviz("2026/01/02") == "01-02-2026"
    assert client._format_date_for_finviz("1-2-2026") == "02-01-2026"
    assert client._format_date_for_finviz("not-a-date") is None
    assert client._format_date_for_finviz(123) is None
