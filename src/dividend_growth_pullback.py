"""Dividend-growth pullback screening helpers (Finviz approximation)."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, List, Sequence, Tuple

from .models import StockData


@dataclass(frozen=True)
class DividendGrowthPullbackRow:
    stock: StockData
    score: float
    verdict: str
    flags: Tuple[str, ...]


def _format_filter_number(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else str(value)


def build_dividend_growth_pullback_filters(
    market_cap: str,
    min_yield: float,
    max_yield: float,
    min_dividend_growth_3y: float,
    max_rsi: float,
    min_eps_growth_3y: float,
    min_sales_growth_3y: float,
) -> str:
    """Build raw Finviz filters for dividend growers in a pullback."""
    return ",".join(
        [
            f"cap_{market_cap}",
            f"fa_div_{_format_filter_number(min_yield)}to{_format_filter_number(max_yield)}",
            f"fa_divgrowth_3yo{_format_filter_number(min_dividend_growth_3y)}",
            f"fa_eps3years_o{_format_filter_number(min_eps_growth_3y)}",
            f"fa_sales3years_o{_format_filter_number(min_sales_growth_3y)}",
            "geo_usa",
            f"ta_rsi_os{_format_filter_number(max_rsi)}",
        ]
    )


def _flags_for(stock: StockData) -> Tuple[str, ...]:
    flags: List[str] = []
    if stock.rsi is not None and stock.rsi <= 25:
        flags.append("DEEP-OVERSOLD")
    if stock.debt_to_equity is not None and stock.debt_to_equity >= 2.0:
        flags.append("HIGH-LEVERAGE")
    if stock.profit_margin is not None and stock.profit_margin < 5.0:
        flags.append("LOW-MARGIN")
    if (stock.pe_ratio is not None and stock.pe_ratio >= 25) or (
        stock.pb_ratio is not None and stock.pb_ratio >= 5
    ):
        flags.append("HIGH-VALUATION")
    return tuple(flags)


def score_dividend_growth_pullback(stock: StockData) -> float:
    """Score a candidate using the source skill's Finviz-compatible weights.

    The dividend-growth filter is enforced by Finviz, so all candidates receive
    the 40-point growth block. Financial quality, RSI pullback, and valuation
    are scored from the Finviz snapshot.
    """
    score = 40.0

    roe = stock.roe if stock.roe is not None else 0.0
    margin = stock.profit_margin if stock.profit_margin is not None else 0.0
    debt = stock.debt_to_equity if stock.debt_to_equity is not None else 999.0

    if roe >= 20:
        score += 12
    elif roe >= 15:
        score += 10
    elif roe >= 10:
        score += 7
    else:
        score += 3

    if margin >= 20:
        score += 10
    elif margin >= 15:
        score += 8
    elif margin >= 10:
        score += 6
    else:
        score += 3

    if debt < 0.5:
        score += 8
    elif debt < 1.0:
        score += 6
    elif debt < 2.0:
        score += 3

    rsi = stock.rsi if stock.rsi is not None else 50.0
    if rsi <= 25:
        score += 20
    elif rsi <= 30:
        score += 18
    elif rsi <= 35:
        score += 15
    elif rsi <= 40:
        score += 12
    else:
        score += 5

    pe = stock.pe_ratio if stock.pe_ratio is not None else 999.0
    pb = stock.pb_ratio if stock.pb_ratio is not None else 999.0
    if pe < 15:
        score += 5
    elif pe < 25:
        score += 3
    if pb < 3:
        score += 5
    elif pb < 5:
        score += 3

    return round(min(score, 100.0), 1)


def rank_dividend_growth_pullbacks(
    candidates: Iterable[StockData],
    *,
    min_yield: float,
    max_yield: float,
    max_rsi: float,
    max_results: int,
) -> List[DividendGrowthPullbackRow]:
    """Filter and rank dividend-growth pullback candidates."""
    ranked: List[DividendGrowthPullbackRow] = []
    for stock in candidates:
        if stock.dividend_yield is None or stock.rsi is None:
            continue
        if stock.dividend_yield < min_yield or stock.dividend_yield > max_yield:
            continue
        if stock.rsi > max_rsi:
            continue
        score = score_dividend_growth_pullback(stock)
        flags = _flags_for(stock)
        if score >= 75:
            verdict = "PULLBACK-CANDIDATE"
        elif score >= 60:
            verdict = "WATCH"
        else:
            verdict = "WEAK"
        ranked.append(
            DividendGrowthPullbackRow(
                stock=stock,
                score=score,
                verdict=verdict,
                flags=flags,
            )
        )
    ranked.sort(
        key=lambda row: (
            -row.score,
            row.stock.rsi if row.stock.rsi is not None else 100.0,
            -(row.stock.dividend_yield or 0.0),
            row.stock.ticker,
        )
    )
    return ranked[:max_results]


def format_dividend_growth_pullback_report(
    rows: Sequence[DividendGrowthPullbackRow],
    filters: str,
    *,
    min_yield: float,
    max_yield: float,
    max_rsi: float,
) -> List[str]:
    """Format dividend-growth pullback results for MCP output."""
    lines = [
        "Dividend Growth Pullback Screening (Finviz approximation)",
        "=" * 120,
        f"Criteria: yield {min_yield:g}-{max_yield:g}%, RSI <= {max_rsi:g}, "
        "3Y dividend growth and 3Y EPS/sales growth enforced by Finviz filters",
        f"Finviz filters: {filters}",
        f"Selected: {len(rows)}",
        "",
        "| # | Ticker | Company | Sector | Price | Yield | RSI | ROE | Margin | D/E | P/E | P/B | Score | Verdict | Flags |",
        "|---:|---|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|---|",
    ]
    for index, row in enumerate(rows, 1):
        stock = row.stock
        price = f"${stock.price:.2f}" if stock.price is not None else "N/A"
        yield_text = (
            f"{stock.dividend_yield:.2f}%"
            if stock.dividend_yield is not None
            else "N/A"
        )
        rsi_text = f"{stock.rsi:.1f}" if stock.rsi is not None else "N/A"
        roe_text = f"{stock.roe:.1f}%" if stock.roe is not None else "N/A"
        margin_text = (
            f"{stock.profit_margin:.1f}%" if stock.profit_margin is not None else "N/A"
        )
        debt_text = (
            f"{stock.debt_to_equity:.2f}" if stock.debt_to_equity is not None else "N/A"
        )
        pe_text = f"{stock.pe_ratio:.1f}" if stock.pe_ratio is not None else "N/A"
        pb_text = f"{stock.pb_ratio:.2f}" if stock.pb_ratio is not None else "N/A"
        flags = ", ".join(row.flags) if row.flags else "-"
        lines.append(
            f"| {index} | {stock.ticker} | {stock.company_name} | {stock.sector} | "
            f"{price} | {yield_text} | {rsi_text} | {roe_text} | {margin_text} | "
            f"{debt_text} | {pe_text} | {pb_text} | {row.score:.1f} | {row.verdict} | {flags} |"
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
