"""Institutional-flow screening helpers (Finviz snapshot approximation)."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from typing import Iterable, List, Optional, Sequence, Tuple

from .models import StockData


@dataclass(frozen=True)
class InstitutionalFlowRow:
    stock: StockData
    flow_score: float
    ownership_score: float
    insider_score: float
    composite: float
    signal: str
    flags: Tuple[str, ...]
    ipo_age_days: Optional[int]


def _format_filter_number(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else str(value)


def build_institutional_flow_filters(
    market_cap: str,
    min_price: float,
    min_avg_volume: str,
) -> str:
    """Build raw Finviz filters for the institutional-flow universe."""
    return ",".join(
        [
            f"cap_{market_cap}",
            f"sh_price_o{_format_filter_number(min_price)}",
            f"sh_avgvol_{min_avg_volume}",
            "geo_usa",
        ]
    )


def parse_ipo_date(value: Optional[str]) -> Optional[date]:
    """Parse Finviz IPO date text."""
    if not value:
        return None
    text = value.strip().split()[0]
    for fmt in ("%m/%d/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def calculate_ipo_age_days(
    stock: StockData,
    as_of: date,
) -> Optional[int]:
    """Return calendar days since IPO, or None when the date is unavailable."""
    ipo_date = parse_ipo_date(stock.ipo_date)
    if ipo_date is None:
        return None
    return (as_of - ipo_date).days


def _flow_score(transaction_percent: float) -> float:
    if transaction_percent >= 15:
        return 100.0
    if transaction_percent >= 5:
        return 80.0
    if transaction_percent >= 0:
        return 60.0
    if transaction_percent >= -5:
        return 45.0
    if transaction_percent >= -15:
        return 25.0
    return 0.0


def _ownership_score(ownership_percent: float) -> float:
    if 30 <= ownership_percent <= 60:
        return 100.0
    if 20 <= ownership_percent < 30 or 60 < ownership_percent <= 70:
        return 80.0
    if 10 <= ownership_percent < 20 or 70 < ownership_percent <= 80:
        return 60.0
    if 80 < ownership_percent <= 90:
        return 40.0
    return 20.0


def _insider_score(insider_transactions: float | None) -> float:
    if insider_transactions is None:
        return 50.0
    if insider_transactions >= 5:
        return 100.0
    if insider_transactions > 0:
        return 75.0
    if insider_transactions == 0:
        return 50.0
    if insider_transactions >= -5:
        return 35.0
    return 15.0


def _signal(transaction_percent: float, composite: float) -> str:
    if transaction_percent >= 15 and composite >= 75:
        return "STRONG-ACCUMULATION"
    if transaction_percent >= 5 and composite >= 60:
        return "ACCUMULATION"
    if transaction_percent <= -15:
        return "STRONG-DISTRIBUTION"
    if transaction_percent <= -5:
        return "DISTRIBUTION"
    return "NEUTRAL"


def _flags_for(
    stock: StockData,
    ipo_age_days: Optional[int] = None,
) -> Tuple[str, ...]:
    flags: List[str] = []
    ownership = stock.institutional_ownership
    if ownership is not None and ownership >= 80:
        flags.append("CROWDED-OWNERSHIP")
    if ownership is not None and ownership < 10:
        flags.append("LOW-OWNERSHIP")
    if stock.insider_transactions is not None and stock.insider_transactions > 0:
        flags.append("INSIDER-BUYING")
    if stock.insider_transactions is not None and stock.insider_transactions < 0:
        flags.append("INSIDER-SELLING")
    if stock.performance_3m is not None and stock.performance_3m >= 30:
        flags.append("EXTENDED")
    if ipo_age_days is not None and ipo_age_days < 365:
        flags.append("RECENT-IPO")
    return tuple(flags)


def rank_institutional_flows(
    candidates: Iterable[StockData],
    *,
    direction: str,
    min_change_percent: float,
    min_ownership: float,
    max_ownership: float,
    max_results: int,
    min_ipo_age_days: int = 0,
    as_of: Optional[date] = None,
) -> List[InstitutionalFlowRow]:
    """Filter and rank stocks by Finviz institutional-flow snapshot."""
    rows: List[InstitutionalFlowRow] = []
    as_of = as_of or date.today()
    for stock in candidates:
        if (
            stock.institutional_transactions is None
            or stock.institutional_ownership is None
        ):
            continue
        transaction = stock.institutional_transactions
        ownership = stock.institutional_ownership
        if ownership < min_ownership or ownership > max_ownership:
            continue
        ipo_age = calculate_ipo_age_days(stock, as_of)
        if min_ipo_age_days > 0 and (ipo_age is None or ipo_age < min_ipo_age_days):
            continue
        if direction == "accumulation" and transaction < min_change_percent:
            continue
        if direction == "distribution" and transaction > -min_change_percent:
            continue
        if direction == "all" and abs(transaction) < min_change_percent:
            continue
        flow = _flow_score(transaction)
        own = _ownership_score(ownership)
        insider = _insider_score(stock.insider_transactions)
        composite = round((flow * 0.60) + (own * 0.25) + (insider * 0.15), 1)
        rows.append(
            InstitutionalFlowRow(
                stock=stock,
                flow_score=flow,
                ownership_score=own,
                insider_score=insider,
                composite=composite,
                signal=_signal(transaction, composite),
                flags=_flags_for(stock, ipo_age),
                ipo_age_days=ipo_age,
            )
        )
    if direction == "distribution":
        rows.sort(key=lambda row: (row.composite, row.stock.ticker))
        return rows[:max_results]
    if direction == "all":
        accumulation = [
            row for row in rows if (row.stock.institutional_transactions or 0.0) >= 0
        ]
        distribution = [
            row for row in rows if (row.stock.institutional_transactions or 0.0) < 0
        ]
        accumulation.sort(key=lambda row: (-row.composite, row.stock.ticker))
        distribution.sort(key=lambda row: (row.composite, row.stock.ticker))
        mixed: List[InstitutionalFlowRow] = []
        for index in range(max(len(accumulation), len(distribution))):
            if index < len(accumulation):
                mixed.append(accumulation[index])
            if index < len(distribution):
                mixed.append(distribution[index])
        return mixed[:max_results]
    rows.sort(key=lambda row: (-row.composite, row.stock.ticker))
    return rows[:max_results]


def format_institutional_flow_report(
    rows: Sequence[InstitutionalFlowRow],
    filters: str,
    *,
    direction: str,
    min_change_percent: float,
    min_ownership: float,
    max_ownership: float,
    min_ipo_age_days: int = 0,
) -> List[str]:
    """Format institutional-flow screening results for MCP output."""
    lines = [
        "Institutional Flow Screening (Finviz snapshot approximation)",
        "=" * 120,
        f"Finviz filters: {filters}",
        f"Direction: {direction} | minimum transaction change: {min_change_percent:g}% | "
        f"ownership range: {min_ownership:g}-{max_ownership:g}% | "
        f"minimum IPO age: {min_ipo_age_days} days",
        "Note: Finviz Institutional Transactions is a snapshot metric, not a 13F quarter-over-quarter flow.",
    ]
    if direction == "all":
        lines.append(
            "Mixed direction mode interleaves the strongest accumulation and distribution rows."
        )
    lines.extend(
        [
            f"Selected: {len(rows)}",
            "",
            "| # | Ticker | Company | Sector | Price | Score | Signal | InstOwn | InstTrans | InsiderTrans | 3M Perf | IPO Date | Flags |",
            "|---:|---|---|---|---:|---:|---|---:|---:|---:|---:|---|---|",
        ]
    )
    for index, row in enumerate(rows, 1):
        stock = row.stock
        price = f"${stock.price:.2f}" if stock.price is not None else "N/A"
        ownership = (
            f"{stock.institutional_ownership:.1f}%"
            if stock.institutional_ownership is not None
            else "N/A"
        )
        transaction = (
            f"{stock.institutional_transactions:+.2f}%"
            if stock.institutional_transactions is not None
            else "N/A"
        )
        insider = (
            f"{stock.insider_transactions:+.2f}%"
            if stock.insider_transactions is not None
            else "N/A"
        )
        perf = (
            f"{stock.performance_3m:+.1f}%"
            if stock.performance_3m is not None
            else "N/A"
        )
        ipo_date = stock.ipo_date or "N/A"
        flags = ", ".join(row.flags) if row.flags else "-"
        lines.append(
            f"| {index} | {stock.ticker} | {stock.company_name} | {stock.sector} | "
            f"{price} | {row.composite:.1f} | {row.signal} | {ownership} | "
            f"{transaction} | {insider} | {perf} | {ipo_date} | {flags} |"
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
