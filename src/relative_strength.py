"""Relative-strength ranking versus a benchmark ticker."""

from __future__ import annotations

import math
import re
from dataclasses import dataclass
from decimal import Decimal
from typing import Collection, Iterable, List, Literal

from .constants import AVERAGE_VOLUME_VALUES, MARKET_CAP_VALUES, PRICE_VALUES
from .models import StockData
from .utils.formatters import format_large_number, format_screener_footer

RankingMode = Literal["classic", "short_term", "medium_term", "long_term"]

# Integer percentages in display order. Only request data used by the mode.
WEIGHTS: dict[RankingMode, dict[str, int]] = {
    "classic": {"3M": 50, "6M": 50},
    "short_term": {"1M": 50, "3M": 30, "6M": 20},
    "medium_term": {"1M": 20, "3M": 40, "6M": 40},
    "long_term": {"3M": 40, "6M": 30, "12M": 30},
}
FIELDS = {
    "1M": ("performance_1m", "Performance (Month)"),
    "3M": ("performance_3m", "Performance (Quarter)"),
    "6M": ("performance_6m", "Performance (Half Year)"),
    "12M": ("performance_1y", "Performance (Year)"),
}


@dataclass(frozen=True)
class RelativeStrengthRow:
    stock: StockData
    excess_3m: float
    excess_6m: float
    score: float
    extra_excess: float | None = None

    @property
    def average_excess(self) -> float:
        return (self.excess_3m + self.excess_6m) / 2


def rank_relative_strength(
    candidates: Iterable[StockData],
    benchmark_3m: float,
    benchmark_6m: float,
    max_results: int,
    *,
    benchmark_ticker: str = "",
    ranking_mode: RankingMode = "classic",
    benchmark_extra: float | None = None,
) -> List[RelativeStrengthRow]:
    """Keep the 3M/6M eligibility gate fixed across all scoring modes."""
    weights = WEIGHTS[ranking_mode]
    extra = next((p for p in weights if p not in ("3M", "6M")), None)
    if not (math.isfinite(benchmark_3m) and math.isfinite(benchmark_6m)):
        raise ValueError("Benchmark 3M/6M performance must be finite")
    if extra and (benchmark_extra is None or not math.isfinite(benchmark_extra)):
        raise ValueError(f"Benchmark {extra} performance must be finite")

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
        excess_3m = stock.performance_3m - benchmark_3m
        excess_6m = stock.performance_6m - benchmark_6m
        score = (excess_3m + excess_6m) / 2
        extra_excess = None
        if extra and benchmark_extra is not None:
            value = getattr(stock, FIELDS[extra][0])
            if value is None or not math.isfinite(value):
                incomplete = True
                continue
            extra_excess = value - benchmark_extra
            score = (
                weights["3M"] * excess_3m
                + weights["6M"] * excess_6m
                + weights[extra] * extra_excess
            ) / 100
        # Use the first complete observation, never mix two snapshots.
        seen.add(ticker)
        if excess_3m <= 0 or excess_6m <= 0:
            continue
        ranked.append(
            RelativeStrengthRow(stock, excess_3m, excess_6m, score, extra_excess)
        )
    if incomplete and not seen:
        raise ValueError(
            "No candidates have usable " + "/".join(weights) + " performance data"
        )
    ranked.sort(key=lambda row: row.score, reverse=True)
    return ranked[:max_results]


def format_relative_strength_report(
    rows: List[RelativeStrengthRow],
    benchmark_ticker: str,
    benchmark_3m: float,
    benchmark_6m: float,
    filters: str,
    *,
    ranking_mode: RankingMode = "classic",
    benchmark_extra: float | None = None,
) -> List[str]:
    """Show the inputs to the score and chart only the ranked output."""
    weights = WEIGHTS[ranking_mode]
    extra = next((p for p in weights if p not in ("3M", "6M")), None)
    benchmark_line = f"Benchmark 3M: {benchmark_3m:+.2f}% | 6M: {benchmark_6m:+.2f}%"
    columns = [
        "#",
        "Ticker",
        "Company",
        "Sector",
        "Price",
        "3M",
        "6M",
        "3M Excess",
        "6M Excess",
    ]
    if extra and benchmark_extra is not None:
        benchmark_line += f" | {extra}: {benchmark_extra:+.2f}%"
        columns.extend([extra, f"{extra} Excess"])
    columns.extend(["Weighted Excess" if extra else "Avg Excess", "MCap"])
    mix = ", ".join(f"{period} {weight}%" for period, weight in weights.items())
    lines = [
        f"Relative Strength vs {benchmark_ticker.upper()}",
        "=" * 100,
        benchmark_line,
        f"Ranking: {ranking_mode} ({mix})",
        f"Filters: {filters}",
        f"Selected: {len(rows)}",
        "",
        "| " + " | ".join(columns) + " |",
        "|---:|---|---|---|" + "---:|" * (len(columns) - 4),
    ]
    for index, row in enumerate(rows, 1):
        stock = row.stock
        price = f"${stock.price:.2f}" if stock.price is not None else "N/A"
        mcap = (
            f"${format_large_number(stock.market_cap * 1e6)}"
            if stock.market_cap
            else "N/A"
        )
        cells = [
            str(index),
            stock.ticker,
            stock.company_name,
            stock.sector,
            price,
            f"{stock.performance_3m:+.2f}%",
            f"{stock.performance_6m:+.2f}%",
            f"{row.excess_3m:+.2f}pt",
            f"{row.excess_6m:+.2f}pt",
        ]
        if extra:
            cells.extend(
                [
                    f"{getattr(stock, FIELDS[extra][0]):+.2f}%",
                    f"{row.extra_excess:+.2f}pt",
                ]
            )
        cells.extend([f"{row.score:+.2f}pt", mcap])
        lines.append("| " + " | ".join(cells) + " |")
    if rows:
        lines.extend(
            format_screener_footer([row.stock.ticker for row in rows], charts=True)
        )
    else:
        lines.extend(
            ["", "No stocks beat the benchmark on both 3M and 6M performance."]
        )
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
