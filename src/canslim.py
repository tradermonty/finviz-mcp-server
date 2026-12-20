"""CANSLIM growth-stock scoring helpers (Finviz approximation)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Dict, Iterable, List, Optional, Sequence

from .models import StockData

WEIGHTS = {
    "C": 0.15,
    "A": 0.20,
    "N": 0.15,
    "S": 0.15,
    "L": 0.20,
    "I": 0.10,
    "M": 0.05,
}

COMPONENT_LABELS = {
    "C": "Current Earnings",
    "A": "Annual Growth",
    "N": "Newness",
    "S": "Supply/Demand",
    "L": "Leadership",
    "I": "Institutional",
    "M": "Market Direction",
}


@dataclass(frozen=True)
class CanslimRow:
    stock: StockData
    scores: Dict[str, float]
    composite: float
    rating: str
    weakest: str


@dataclass(frozen=True)
class MarketDirection:
    score: float
    label: str
    price: Optional[float]
    sma_50: Optional[float]
    sma_200: Optional[float]


def _format_filter_number(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else str(value)


def build_canslim_filters(
    market_cap: str,
    min_price: float,
    min_avg_volume: str,
    min_eps_growth_qtr: float,
    min_eps_growth_annual: float,
) -> str:
    """Build raw Finviz filters for the CANSLIM candidate universe."""
    return ",".join(
        [
            f"cap_{market_cap}",
            f"sh_price_o{_format_filter_number(min_price)}",
            f"sh_avgvol_{min_avg_volume}",
            f"fa_epsyoy_o{_format_filter_number(min_eps_growth_qtr)}",
            f"fa_eps5years_o{_format_filter_number(min_eps_growth_annual)}",
            "fa_sales5years_pos",
            "geo_usa",
        ]
    )


def score_current_earnings(stock: StockData) -> float:
    eps_growth = stock.eps_growth_qtr
    revenue_growth = stock.sales_growth_qtr
    if eps_growth is None:
        return 0.0
    if revenue_growth is None:
        revenue_growth = 0.0
    if eps_growth >= 50 and revenue_growth >= 25:
        return 100.0
    if eps_growth >= 30 and revenue_growth >= 15:
        return 80.0
    if eps_growth >= 18 and revenue_growth >= 10:
        return 60.0
    if eps_growth >= 10:
        return 40.0
    return 0.0


def score_annual_growth(stock: StockData) -> float:
    eps_growth = stock.eps_growth_past_5y
    if eps_growth is None:
        return 0.0
    if eps_growth >= 40:
        score = 90.0
    elif eps_growth >= 30:
        score = 70.0
    elif eps_growth >= 25:
        score = 50.0
    elif eps_growth >= 15:
        score = 30.0
    else:
        score = 0.0
    revenue_growth = stock.sales_past_5y
    if (
        revenue_growth is not None
        and eps_growth > 0
        and revenue_growth < eps_growth * 0.5
    ):
        score *= 0.8
    return round(min(score, 100.0), 1)


def score_newness(stock: StockData) -> float:
    distance: Optional[float] = None
    if stock.high_52w_relative is not None:
        distance = stock.high_52w_relative
    elif (
        stock.price is not None
        and stock.week_52_high is not None
        and stock.week_52_high > 0
    ):
        distance = ((stock.price / stock.week_52_high) - 1.0) * 100.0
    if distance is None:
        return 20.0
    relative_volume = stock.relative_volume
    if relative_volume is None:
        relative_volume = stock.rel_volume
    breakout = distance >= -0.5 and (relative_volume or 0.0) >= 1.4
    if distance >= -10 and breakout:
        return 80.0
    if distance >= -15 or breakout:
        return 60.0
    if distance >= -25:
        return 40.0
    return 20.0


def score_supply_demand(stock: StockData) -> float:
    relative_volume = stock.relative_volume
    if relative_volume is None:
        relative_volume = stock.rel_volume
    if relative_volume is None:
        return 0.0
    if relative_volume >= 2.0:
        return 100.0
    if relative_volume >= 1.5:
        return 80.0
    if relative_volume >= 1.2:
        return 60.0
    if relative_volume >= 1.0:
        return 40.0
    return 20.0


def score_leadership(
    stock: StockData,
    benchmark_perf: Dict[str, Optional[float]],
) -> float:
    periods = (
        ("performance_3m", 0.40),
        ("performance_6m", 0.30),
        ("performance_1y", 0.30),
    )
    weighted_excess = 0.0
    weight_sum = 0.0
    for attr, weight in periods:
        stock_value = _as_float(getattr(stock, attr))
        benchmark_value = _as_float(benchmark_perf.get(attr))
        if stock_value is None or benchmark_value is None:
            continue
        weighted_excess += (stock_value - benchmark_value) * weight
        weight_sum += weight
    if weight_sum == 0:
        return 0.0
    weighted_excess /= weight_sum
    if weighted_excess >= 20:
        return 100.0
    if weighted_excess >= 10:
        return 80.0
    if weighted_excess >= 0:
        return 60.0
    if weighted_excess >= -10:
        return 40.0
    return 20.0


def score_institutional(stock: StockData) -> float:
    ownership = stock.institutional_ownership
    if ownership is None:
        return 0.0
    if 30 <= ownership <= 60:
        return 100.0
    if 20 <= ownership < 30 or 60 < ownership <= 70:
        return 80.0
    if 10 <= ownership < 20 or 70 < ownership <= 80:
        return 60.0
    if 80 < ownership <= 90:
        return 40.0
    return 20.0


def _as_float(value: object) -> Optional[float]:
    if value is None or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return float(value)
    if isinstance(value, str):
        text = value.strip().rstrip("%").replace(",", "")
        if not text:
            return None
        try:
            return float(text)
        except ValueError:
            return None
    return None


def _relative_distance(value: object) -> Optional[float]:
    """Return percent distance from an SMA, accepting relative or absolute values."""
    if isinstance(value, str) and "%" in value:
        return _as_float(value)
    return None


def calculate_market_direction(
    benchmark: Dict[str, object],
) -> MarketDirection:
    price = _as_float(benchmark.get("price"))
    raw_sma_50 = benchmark.get("sma_50")
    raw_sma_200 = benchmark.get("sma_200")
    sma_50 = _as_float(raw_sma_50)
    sma_200 = _as_float(raw_sma_200)
    distance_50 = _relative_distance(raw_sma_50)
    if distance_50 is None and price is not None and sma_50 is not None and sma_50 > 0:
        distance_50 = ((price / sma_50) - 1.0) * 100.0
    distance_200 = _relative_distance(raw_sma_200)
    if (
        distance_200 is None
        and price is not None
        and sma_200 is not None
        and sma_200 > 0
    ):
        distance_200 = ((price / sma_200) - 1.0) * 100.0
    if distance_50 is None:
        return MarketDirection(0.0, "unavailable", price, sma_50, sma_200)
    if distance_50 >= 2.0:
        base = 100.0 if distance_200 is not None and distance_200 >= 0 else 80.0
        label = "strong_uptrend"
    elif distance_50 >= 0:
        base = 60.0
        label = "uptrend"
    elif distance_50 >= -2.0:
        base = 40.0
        label = "choppy"
    elif distance_50 >= -5.0:
        base = 20.0
        label = "downtrend"
    else:
        base = 0.0
        label = "bear_market"
    if distance_200 is not None and distance_200 < 0:
        base = min(base, 40.0)
    return MarketDirection(base, label, price, sma_50, sma_200)


def score_canslim(
    stock: StockData,
    benchmark_perf: Dict[str, Optional[float]],
    market_score: float,
) -> Dict[str, float]:
    return {
        "C": score_current_earnings(stock),
        "A": score_annual_growth(stock),
        "N": score_newness(stock),
        "S": score_supply_demand(stock),
        "L": score_leadership(stock, benchmark_perf),
        "I": score_institutional(stock),
        "M": market_score,
    }


def composite_canslim_score(scores: Dict[str, float]) -> float:
    return round(sum(scores[key] * WEIGHTS[key] for key in WEIGHTS), 1)


def canslim_rating(composite: float) -> str:
    if composite >= 90:
        return "Exceptional+"
    if composite >= 80:
        return "Exceptional"
    if composite >= 70:
        return "Strong"
    if composite >= 60:
        return "Above Average"
    if composite >= 50:
        return "Average"
    if composite >= 40:
        return "Below Average"
    return "Weak"


def rank_canslim(
    candidates: Iterable[StockData],
    *,
    benchmark_perf: Dict[str, Optional[float]],
    market_score: float,
    min_score: float,
    max_results: int,
) -> List[CanslimRow]:
    """Score, filter, and rank CANSLIM candidates."""
    rows: List[CanslimRow] = []
    for stock in candidates:
        scores = score_canslim(stock, benchmark_perf, market_score)
        composite = composite_canslim_score(scores)
        if composite < min_score:
            continue
        weakest = min(scores, key=lambda key: (scores[key], key))
        rows.append(
            CanslimRow(
                stock=stock,
                scores=scores,
                composite=composite,
                rating=canslim_rating(composite),
                weakest=weakest,
            )
        )
    rows.sort(key=lambda row: (-row.composite, row.stock.ticker))
    return rows[:max_results]


def format_canslim_report(
    rows: Sequence[CanslimRow],
    filters: str,
    market: MarketDirection,
    *,
    min_score: float,
) -> List[str]:
    """Format CANSLIM results for MCP output."""
    lines = [
        "CANSLIM Screening (Finviz approximation)",
        "=" * 120,
        f"Finviz filters: {filters}",
        f"Minimum composite score: {min_score:g}",
        f"Market direction (M): {market.score:.1f}/100 ({market.label})",
        f"Selected: {len(rows)}",
    ]
    if market.score < 40:
        lines.append(
            "WARNING: M score below 40; CANSLIM market gate advises reducing equity exposure."
        )
    lines.extend(
        [
            "",
            "| # | Ticker | Company | Sector | Price | Score | Rating | C | A | N | S | L | I | M | Weakest |",
            "|---:|---|---|---|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---|",
        ]
    )
    for index, row in enumerate(rows, 1):
        stock = row.stock
        price = f"${stock.price:.2f}" if stock.price is not None else "N/A"
        scores = row.scores
        lines.append(
            f"| {index} | {stock.ticker} | {stock.company_name} | {stock.sector} | "
            f"{price} | {row.composite:.1f} | {row.rating} | "
            f"{scores['C']:.0f} | {scores['A']:.0f} | {scores['N']:.0f} | "
            f"{scores['S']:.0f} | {scores['L']:.0f} | {scores['I']:.0f} | "
            f"{scores['M']:.0f} | {row.weakest} |"
        )
    if rows:
        tickers = ",".join(row.stock.ticker for row in rows)
        lines.extend(
            [
                "",
                "Chart check (Finviz, no credentials):",
                f"https://finviz.com/screener.ashx?v=111&t={tickers}",
            ]
        )
    else:
        lines.extend(["", "No stocks passed the criteria."])
    return lines
