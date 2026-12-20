"""Relative-strength ranking versus a benchmark ticker."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, List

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
) -> List[RelativeStrengthRow]:
    """Return candidates beating the benchmark on both 3M and 6M performance."""
    ranked: List[RelativeStrengthRow] = []
    for stock in candidates:
        if stock.performance_3m is None or stock.performance_6m is None:
            continue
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


def build_relative_strength_filters(
    market_cap: str, min_price: object, min_avg_volume: object
) -> str:
    """Build raw Finviz filter string for the relative-strength universe."""
    if isinstance(min_price, str) and min_price.startswith(("o", "u")):
        price_filter = f"sh_price_{min_price}"
    else:
        price_text = str(min_price)
        if isinstance(min_price, float) and min_price.is_integer():
            price_text = str(int(min_price))
        price_filter = f"sh_price_o{price_text}"
    if isinstance(min_avg_volume, str) and (
        min_avg_volume.startswith(("o", "u", "e")) or "to" in min_avg_volume
    ):
        volume_suffix = min_avg_volume
    elif isinstance(min_avg_volume, (int, float)):
        volume_suffix = f"o{int(min_avg_volume / 1000)}"
    else:
        volume_suffix = str(min_avg_volume)
    return f"cap_{market_cap},{price_filter},sh_avgvol_{volume_suffix}"
