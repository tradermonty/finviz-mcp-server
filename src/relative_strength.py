"""Relative-strength ranking versus a benchmark ticker."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from decimal import Decimal
from typing import Collection, Iterable, List

from .constants import AVERAGE_VOLUME_VALUES, MARKET_CAP_VALUES, PRICE_VALUES
from .models import StockData
from .utils.formatters import format_large_number


@dataclass(frozen=True)
class RelativeStrengthRow:
    stock: StockData
    excess_3m: float
    excess_6m: float
    average_excess: float


def rank_relative_strength(
    candidates: Iterable[StockData],
    benchmark_3m: float,
    benchmark_6m: float,
    max_results: int,
    *,
    benchmark_ticker: str = "",
) -> List[RelativeStrengthRow]:
    """Return candidates beating the benchmark on both 3M and 6M performance."""
    if not (math.isfinite(benchmark_3m) and math.isfinite(benchmark_6m)):
        raise ValueError("Benchmark 3M/6M performance must be finite")

    benchmark = benchmark_ticker.strip().upper()
    seen: set[str] = set()
    incomplete = False
    ranked: List[RelativeStrengthRow] = []
    for stock in candidates:
        ticker = stock.ticker.strip().upper()
        if ticker == benchmark or ticker in seen:
            continue
        if (
            stock.performance_3m is None
            or stock.performance_6m is None
            or not math.isfinite(stock.performance_3m)
            or not math.isfinite(stock.performance_6m)
        ):
            incomplete = True
            continue
        # Use the first complete observation, never mix two snapshots.
        seen.add(ticker)
        excess_3m = stock.performance_3m - benchmark_3m
        excess_6m = stock.performance_6m - benchmark_6m
        if excess_3m <= 0 or excess_6m <= 0:
            continue
        ranked.append(
            RelativeStrengthRow(
                stock=stock,
                excess_3m=excess_3m,
                excess_6m=excess_6m,
                average_excess=(excess_3m + excess_6m) / 2,
            )
        )
    if incomplete and not seen:
        raise ValueError("No candidates have usable 3M and 6M performance data")
    ranked.sort(key=lambda row: row.average_excess, reverse=True)
    return ranked[:max_results]


def format_relative_strength_report(
    rows: List[RelativeStrengthRow],
    benchmark_ticker: str,
    benchmark_3m: float,
    benchmark_6m: float,
    filters: str,
) -> List[str]:
    """Format the relative-strength ranking for MCP output."""
    lines = [
        f"Relative Strength vs {benchmark_ticker.upper()}",
        "=" * 100,
        f"Benchmark 3M: {benchmark_3m:+.2f}% | 6M: {benchmark_6m:+.2f}%",
        f"Filters: {filters}",
        f"Selected: {len(rows)}",
        "",
        "| # | Ticker | Company | Sector | Price | 3M | 6M | 3M Excess | 6M Excess | Avg Excess | MCap |",
        "|---:|---|---|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for index, row in enumerate(rows, 1):
        stock = row.stock
        price = f"${stock.price:.2f}" if stock.price is not None else "N/A"
        p3 = (
            f"{stock.performance_3m:+.2f}%"
            if stock.performance_3m is not None
            else "N/A"
        )
        p6 = (
            f"{stock.performance_6m:+.2f}%"
            if stock.performance_6m is not None
            else "N/A"
        )
        mcap = (
            f"${format_large_number(stock.market_cap * 1e6)}"
            if stock.market_cap
            else "N/A"
        )
        lines.append(
            f"| {index} | {stock.ticker} | {stock.company_name} | {stock.sector} | "
            f"{price} | {p3} | {p6} | {row.excess_3m:+.2f}pt | "
            f"{row.excess_6m:+.2f}pt | {row.average_excess:+.2f}pt | {mcap} |"
        )
    if not rows:
        lines.append("")
        lines.append("No stocks beat the benchmark on both 3M and 6M performance.")
    return lines


def _minimum_suffix(
    text: str, parameter: str, presets: Collection[str], divisor: int = 1
) -> str:
    """Allow one preset or a nonnegative decimal, never extra filter tokens."""
    if text.startswith(("o", "u")) and text in presets:
        return text
    if not re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", text):
        raise ValueError(f"Invalid {parameter}: expected a number or Finviz preset")
    threshold = Decimal(text) / divisor
    amount = format(threshold.normalize(), "f")
    # Preserve custom cutoffs instead of rounding down to a nearby preset.
    return f"o{amount}" if f"o{amount}" in presets else f"{amount}to"


def build_relative_strength_filters(
    market_cap: str, min_price: int | float | str, min_avg_volume: int | float | str
) -> str:
    """Convert dollars and share counts to Finviz price and average-volume filters."""
    if market_cap not in MARKET_CAP_VALUES or market_cap == "frange":
        raise ValueError("Invalid market_cap: expected a Finviz market-cap preset")
    cap = f"cap_{market_cap}," if market_cap else ""
    price = _minimum_suffix(str(min_price).strip(), "min_price", PRICE_VALUES)
    volume = str(min_avg_volume).strip()
    # Explicit Finviz ranges are already in thousands of shares.
    bounds = re.fullmatch(r"([0-9]+)to([0-9]*)", volume)
    if bounds:
        low, high = bounds.groups()
        if high and Decimal(low) > Decimal(high):
            raise ValueError("Invalid min_avg_volume: reversed range")
    else:
        volume = _minimum_suffix(volume, "min_avg_volume", AVERAGE_VOLUME_VALUES, 1000)
    return f"{cap}sh_price_{price},sh_avgvol_{volume}"
