"""Post-earnings 5-factor scoring helpers (Finviz approximation)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

from .models import StockData

WEIGHTS = {
    "Gap": 0.25,
    "Trend": 0.30,
    "Volume": 0.20,
    "MA200": 0.15,
    "MA50": 0.10,
}

GRADE_DESCRIPTIONS = {
    "A": "Strong earnings reaction with institutional accumulation",
    "B": "Good earnings reaction worth monitoring",
    "C": "Mixed signals, use caution",
    "D": "Weak setup, avoid",
}

GRADE_GUIDANCE = {
    "A": "Consider entry on pullback to gap support or breakout continuation.",
    "B": "Monitor for follow-through buying; wait for support or volume confirmation.",
    "C": "Additional analysis needed; wait for clearer price action.",
    "D": "Avoid trading; weak setup with poor risk/reward.",
}


@dataclass(frozen=True)
class EarningsTradeRow:
    stock: StockData
    scores: Dict[str, float]
    composite: float
    grade: str
    weakest: str
    gap_used: Optional[float]
    gap_source: str


@dataclass(frozen=True)
class EarningsGradeSummary:
    grade: str
    composite: float
    description: str
    guidance: str
    weakest: str
    strongest: str


def _format_filter_number(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else str(value)


def build_earnings_trade_filters(
    market_cap: str,
    min_price: float,
    min_avg_volume: str,
    *,
    as_of: date,
    lookback_days: int,
) -> str:
    """Build raw Finviz filters for recent post-earnings stocks."""
    cutoff = as_of - timedelta(days=lookback_days)
    return ",".join(
        [
            f"cap_{market_cap}",
            f"earningsdate_{cutoff:%m-%d-%Y}x{as_of:%m-%d-%Y}",
            f"sh_price_o{_format_filter_number(min_price)}",
            f"sh_avgvol_{min_avg_volume}",
            "geo_usa",
        ]
    )


def parse_earnings_date(value: Optional[str]) -> Optional[date]:
    if not value:
        return None
    text = value.strip().split()[0]
    for fmt in ("%m/%d/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def filter_recent_earnings(
    candidates: Iterable[StockData],
    *,
    as_of: date,
    lookback_days: int,
) -> List[StockData]:
    """Keep candidates whose earnings date falls inside the lookback window."""
    cutoff = as_of - timedelta(days=lookback_days)
    filtered: List[StockData] = []
    for stock in candidates:
        parsed = parse_earnings_date(stock.earnings_date)
        if parsed is None:
            continue
        if cutoff <= parsed <= as_of:
            filtered.append(stock)
    return filtered


def score_gap_size(gap_percent: Optional[float]) -> float:
    if gap_percent is None:
        return 0.0
    gap = abs(gap_percent)
    if gap >= 10:
        return 100.0
    if gap >= 7:
        return 85.0
    if gap >= 5:
        return 70.0
    if gap >= 3:
        return 55.0
    if gap >= 1:
        return 35.0
    return 15.0


def score_pre_earnings_trend(return_1m: Optional[float]) -> float:
    if return_1m is None:
        return 0.0
    if return_1m >= 15:
        return 100.0
    if return_1m >= 10:
        return 85.0
    if return_1m >= 5:
        return 70.0
    if return_1m >= 0:
        return 50.0
    if return_1m >= -5:
        return 30.0
    return 15.0


def score_volume_trend(relative_volume: Optional[float]) -> float:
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


def score_ma200_position(distance_percent: Optional[float]) -> float:
    if distance_percent is None:
        return 0.0
    if distance_percent >= 20:
        return 100.0
    if distance_percent >= 10:
        return 85.0
    if distance_percent >= 5:
        return 70.0
    if distance_percent >= 0:
        return 55.0
    if distance_percent >= -5:
        return 35.0
    return 15.0


def score_ma50_position(distance_percent: Optional[float]) -> float:
    if distance_percent is None:
        return 0.0
    if distance_percent >= 10:
        return 100.0
    if distance_percent >= 5:
        return 80.0
    if distance_percent >= 0:
        return 60.0
    if distance_percent >= -5:
        return 35.0
    return 15.0


def _gap_input(stock: StockData) -> Tuple[Optional[float], str]:
    if stock.gap is not None:
        return stock.gap, "Gap"
    if stock.performance_1w is not None:
        return stock.performance_1w, "1W proxy"
    return None, "N/A"


def calculate_grade(composite: float) -> str:
    if composite >= 85:
        return "A"
    if composite >= 70:
        return "B"
    if composite >= 55:
        return "C"
    return "D"


def score_earnings_trade(
    stock: StockData,
) -> Tuple[Dict[str, float], Optional[float], str]:
    gap_used, gap_source = _gap_input(stock)
    scores = {
        "Gap": score_gap_size(gap_used),
        "Trend": score_pre_earnings_trend(stock.performance_1m),
        "Volume": score_volume_trend(stock.relative_volume or stock.rel_volume),
        "MA200": score_ma200_position(stock.sma_200_relative),
        "MA50": score_ma50_position(stock.sma_50_relative),
    }
    return scores, gap_used, gap_source


def summarize_earnings_grade(
    composite: float, scores: Dict[str, float]
) -> EarningsGradeSummary:
    grade = calculate_grade(composite)
    weakest = min(scores, key=lambda key: (scores[key], key))
    strongest = max(scores, key=lambda key: (scores[key], key))
    return EarningsGradeSummary(
        grade=grade,
        composite=round(composite, 1),
        description=GRADE_DESCRIPTIONS[grade],
        guidance=GRADE_GUIDANCE[grade],
        weakest=weakest,
        strongest=strongest,
    )


def rank_earnings_trades(
    candidates: Iterable[StockData],
    *,
    min_score: float,
    max_results: int,
) -> List[EarningsTradeRow]:
    """Score and rank recent post-earnings stocks."""
    rows: List[EarningsTradeRow] = []
    for stock in candidates:
        scores, gap_used, gap_source = score_earnings_trade(stock)
        composite = round(
            sum(scores[key] * WEIGHTS[key] for key in WEIGHTS),
            1,
        )
        if composite < min_score:
            continue
        weakest = min(scores, key=lambda key: (scores[key], key))
        rows.append(
            EarningsTradeRow(
                stock=stock,
                scores=scores,
                composite=composite,
                grade=calculate_grade(composite),
                weakest=weakest,
                gap_used=gap_used,
                gap_source=gap_source,
            )
        )
    rows.sort(key=lambda row: (-row.composite, row.stock.ticker))
    return rows[:max_results]


def format_earnings_trade_report(
    rows: Sequence[EarningsTradeRow],
    filters: str,
    *,
    lookback_days: int,
    min_score: float,
) -> List[str]:
    """Format earnings trade analysis results for MCP output."""
    lines = [
        "Earnings Trade Analyzer (Finviz approximation)",
        "=" * 130,
        f"Finviz filters: {filters}",
        f"Lookback window: {lookback_days} calendar days | minimum score: {min_score:g}",
        "Note: Gap uses Finviz Gap or 1-week performance proxy; volume uses relative volume; "
        "MA distances use Finviz relative SMA columns.",
        f"Selected: {len(rows)}",
        "",
        "| # | Ticker | Company | Sector | Price | Gap/1W | Trend1M | VolRel | MA200% | MA50% | Score | Grade | Weakest |",
        "|---:|---|---|---|---:|---:|---:|---:|---:|---:|---:|---|---|",
    ]
    for index, row in enumerate(rows, 1):
        stock = row.stock
        price = f"${stock.price:.2f}" if stock.price is not None else "N/A"
        gap_text = f"{row.gap_used:+.1f}%" if row.gap_used is not None else "N/A"
        trend_text = (
            f"{stock.performance_1m:+.1f}%"
            if stock.performance_1m is not None
            else "N/A"
        )
        volume_text = (
            f"{stock.relative_volume:.2f}x"
            if stock.relative_volume is not None
            else "N/A"
        )
        ma200_text = (
            f"{stock.sma_200_relative:+.1f}%"
            if stock.sma_200_relative is not None
            else "N/A"
        )
        ma50_text = (
            f"{stock.sma_50_relative:+.1f}%"
            if stock.sma_50_relative is not None
            else "N/A"
        )
        lines.append(
            f"| {index} | {stock.ticker} | {stock.company_name} | {stock.sector} | "
            f"{price} | {gap_text} | {trend_text} | {volume_text} | {ma200_text} | "
            f"{ma50_text} | {row.composite:.1f} | {row.grade} | {row.weakest} |"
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
