"""Additional offline coverage for validator helpers."""

import pytest

from src.utils.validators import (
    get_all_valid_values,
    sanitize_input,
    validate_analyst_recommendation,
    validate_and_normalize_raw_filters,
    validate_country,
    validate_custom_range,
    validate_data_fields,
    validate_dividend_yield_filter,
    validate_exchange,
    validate_index,
    validate_industry,
    validate_ipo_date,
    validate_option_short,
    validate_parameter_combination,
    validate_percentage,
    validate_price_filter,
    validate_raw_sort_order,
    validate_screening_params,
    validate_shares_filter,
    validate_short_float,
    validate_signal,
    validate_target_price,
    validate_volume,
    validate_volume_filter,
)


def test_simple_filter_validators():
    values = get_all_valid_values()
    assert values
    assert validate_exchange(next(iter(values["exch"])))
    assert not validate_exchange("bad-exchange")
    assert validate_index(next(iter(values["idx"])))
    assert not validate_index("bad-index")
    assert validate_industry(next(iter(values["ind"])))
    assert not validate_industry("bad-industry")
    assert validate_country(next(iter(values["geo"])))
    assert not validate_country("bad-country")
    assert validate_price_filter(next(iter(values["sh_price"])))
    assert not validate_price_filter("bad-price")
    assert validate_target_price(next(iter(values["targetprice"])))
    assert not validate_target_price("bad-target")
    assert validate_dividend_yield_filter(next(iter(values["fa_div"])))
    assert not validate_dividend_yield_filter("bad-dividend")
    assert validate_short_float(next(iter(values["sh_short"])))
    assert not validate_short_float("bad-short")
    assert validate_analyst_recommendation(next(iter(values["an_recom"])))
    assert not validate_analyst_recommendation("bad-rec")
    assert validate_option_short(next(iter(values["sh_opt"])))
    assert not validate_option_short("bad-option")
    assert validate_ipo_date(next(iter(values["ipodate"])))
    assert not validate_ipo_date("bad-ipo")


def test_volume_shares_and_custom_range_validators():
    assert validate_volume_filter("sh_avgvol", "o100")
    assert not validate_volume_filter("sh_avgvol", "bad")
    assert not validate_volume_filter("missing", "o100")
    assert validate_shares_filter(
        "sh_float", next(iter(get_all_valid_values()["sh_float"]))
    )
    assert not validate_shares_filter("sh_float", "bad")
    assert not validate_shares_filter("missing", "bad")
    assert validate_custom_range("price", 1, 10)
    assert validate_custom_range("price", 10, 1) is False
    assert validate_custom_range("price", None, None)
    assert validate_custom_range("unknown", 1, 2) is False
    assert validate_percentage(50)
    assert not validate_percentage(2000)


def test_validate_volume_patterns():
    for value in (100, 10.5, "500", "o100", "u500", "500to2000", "frange"):
        assert validate_volume(value) is True
    for value in (-1, "bad", None):
        assert validate_volume(value) is False


def test_screening_params_and_data_fields():
    assert validate_screening_params({}) == []
    errors = validate_screening_params(
        {
            "market_cap": "bad",
            "min_price": 100,
            "max_price": 10,
            "pe_min": "not-numeric",
            "sectors": ["Bad Sector"],
            "exclude_sectors": ["Bad Sector"],
            "sma_filter": "bad",
            "sort_by": "bad",
            "sort_order": "sideways",
            "max_results": 0,
            "view": "999",
        }
    )
    assert any("Invalid market_cap" in e for e in errors)
    assert "Invalid price range" in errors
    assert any("Invalid pe_min" in e for e in errors)
    assert any("Invalid sector" in e for e in errors)
    assert any("Invalid sma_filter" in e for e in errors)
    assert any("Invalid sort_by" in e for e in errors)
    assert any("Invalid sort_order" in e for e in errors)
    assert any("Invalid max_results" in e for e in errors)
    assert any("Invalid view" in e for e in errors)

    assert validate_data_fields(["price", "pe_ratio"]) == []
    invalid = validate_data_fields(["price", "unknown_field"])
    assert invalid == ["unknown_field"]


def test_parameter_combination_and_sanitize():
    assert validate_parameter_combination({"exclude_etfs": True, "only_etfs": True})
    assert validate_parameter_combination({"price": "o10", "price_min": 1})
    assert validate_parameter_combination({"average_volume": "o100", "volume_min": 1})
    assert validate_parameter_combination(
        {"relative_volume": "o2", "relative_volume_min": 1}
    )
    assert validate_parameter_combination({"price_min": 1, "volume_min": 2}) == []
    assert sanitize_input("<script>alert('x')</script>") == "scriptalertx/script"
    assert sanitize_input(123) == 123


def test_raw_filter_sort_and_signal_validation():
    assert validate_and_normalize_raw_filters("")[0]
    assert validate_and_normalize_raw_filters(" , ")[0]
    assert validate_and_normalize_raw_filters(",".join(["cap_large"] * 31))[0]
    assert validate_and_normalize_raw_filters("cap_large,BAD!")[0]
    assert validate_and_normalize_raw_filters(" cap_large, fa_div_o3 ")[1] == (
        "cap_large,fa_div_o3"
    )
    assert validate_raw_sort_order("") == ["order must be a non-empty string"]
    assert validate_raw_sort_order("-marketcap") == []
    assert validate_raw_sort_order("Bad Order")
    assert validate_signal("") == ["signal must be a non-empty string"]
    assert validate_signal("ta_topgainers") == []
    assert validate_signal("Bad Signal")
