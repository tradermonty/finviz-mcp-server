"""GARP / undervalued-growth screening helpers (Finviz approximation)."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Iterable, List, Sequence, Tuple

from .models import StockData


@dataclass(frozen=True)
class GarpRow:
    stock: StockData
    growth_score: float
    valuation_score: float
    quality_score: float
    composite: float
    rating: str
    flags: Tuple[str, ...]


def _format_filter_number(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else str(value)


def build_garp_filters(
    market_cap: str,
    min_price: float,
    min_avg_volume: str,
    min_eps_growth_next_y: float,
    min_eps_growth_next_5y: float,
    min_sales_growth_5y: float,
) -> str:
    """Build raw Finviz filters for the GARP candidate universe."""
    return ",".join(
        [
            f"cap_{market_cap}",
            f"sh_price_o{_format_filter_number(min_price)}",
            f"sh_avgvol_{min_avg_volume}",
            f"fa_epsyoy1_o{_format_filter_number(min_eps_growth_next_y)}",
            f"fa_estltgrowth_o{_format_filter_number(min_eps_growth_next_5y)}",
            f"fa_sales5years_o{_format_filter_number(min_sales_growth_5y)}",
            "fa_fpe_profitable",
            "geo_usa",
        ]
    )


def _threshold_score(value: float, thresholds: Sequence[Tuple[float, float]]) -> float:
    for threshold, score in thresholds:
        if value >= threshold:
            return score
    return thresholds[-1][1]


def _growth_score(stock: StockData) -> float:
    next_y = _threshold_score(
        stock.eps_growth_next_y or 0.0,
        ((30, 100), (20, 80), (12, 60), (5, 30), (float("-inf"), 0)),
    )
    next_5y = _threshold_score(
        stock.eps_growth_next_5y or 0.0,
        ((20, 100), (15, 80), (10, 60), (5, 30), (float("-inf"), 0)),
    )
    sales_5y = _threshold_score(
        stock.sales_past_5y or 0.0,
        ((15, 100), (10, 80), (5, 60), (0, 30), (float("-inf"), 0)),
    )
    return round((next_y * 0.45) + (next_5y * 0.35) + (sales_5y * 0.20), 1)


def _valuation_score(stock: StockData) -> float:
    peg_score = _threshold_score(
        -(stock.peg or 0.0),
        ((-0.8, 100), (-1.2, 85), (-1.5, 70), (-2.0, 50), (float("-inf"), 20)),
    )
    fpe_score = _threshold_score(
        -(stock.forward_pe or 0.0),
        ((-12, 100), (-15, 85), (-20, 70), (-25, 50), (float("-inf"), 20)),
    )
    components = [(peg_score, 0.40), (fpe_score, 0.30)]
    if stock.price_to_free_cash_flow is not None:
        pfcf_score = _threshold_score(
            -stock.price_to_free_cash_flow,
            ((-15, 100), (-20, 85), (-30, 70), (-40, 50), (float("-inf"), 20)),
        )
        components.append((pfcf_score, 0.30))
    total_weight = sum(weight for _, weight in components)
    return round(sum(score * weight for score, weight in components) / total_weight, 1)


def _quality_score(stock: StockData) -> float:
    roe = _threshold_score(
        stock.roe or 0.0,
        ((25, 100), (20, 85), (15, 70), (10, 50), (float("-inf"), 20)),
    )
    margin = _threshold_score(
        stock.profit_margin or 0.0,
        ((20, 100), (15, 80), (10, 60), (5, 40), (float("-inf"), 20)),
    )
    debt = stock.debt_to_equity
    if debt is None:
        debt_score = 20.0
    elif debt <= 0.3:
        debt_score = 100.0
    elif debt <= 0.5:
        debt_score = 85.0
    elif debt <= 1.0:
        debt_score = 70.0
    elif debt <= 1.5:
        debt_score = 50.0
    elif debt <= 2.0:
        debt_score = 30.0
    else:
        debt_score = 10.0
    components = [roe, margin, debt_score]
    if stock.roic is not None:
        roic_score = _threshold_score(
            stock.roic,
            ((15, 100), (10, 80), (8, 60), (0, 30), (float("-inf"), 0)),
        )
        components.append(roic_score)
    return round(sum(components) / len(components), 1)


def _flags_for(stock: StockData) -> Tuple[str, ...]:
    flags: List[str] = []
    if stock.peg is not None and stock.peg > 1.5:
        flags.append("HIGH-PEG")
    if stock.debt_to_equity is not None and stock.debt_to_equity > 1.5:
        flags.append("HIGH-LEVERAGE")
    if stock.profit_margin is not None and stock.profit_margin < 5:
        flags.append("LOW-MARGIN")
    if stock.price_to_free_cash_flow is None:
        flags.append("NO-P/FCF")
    return tuple(flags)


def _rating(composite: float) -> str:
    if composite >= 80:
        return "GARP-LEADER"
    if composite >= 70:
        return "QUALITY-GARP"
    if composite >= 60:
        return "WATCH"
    return "WEAK"


def rank_garp(
    candidates: Iterable[StockData],
    *,
    max_forward_pe: float,
    max_peg: float,
    max_pfcf: float,
    min_eps_growth_next_y: float,
    min_eps_growth_next_5y: float,
    min_sales_growth_5y: float,
    min_roe: float,
    min_profit_margin: float,
    max_debt_to_equity: float,
    min_score: float,
    max_results: int,
) -> List[GarpRow]:
    """Filter and rank GARP candidates."""
    rows: List[GarpRow] = []
    for stock in candidates:
        if (
            stock.forward_pe is None
            or stock.peg is None
            or stock.eps_growth_next_y is None
            or stock.eps_growth_next_5y is None
            or stock.sales_past_5y is None
            or stock.roe is None
            or stock.profit_margin is None
            or stock.debt_to_equity is None
        ):
            continue
        if not all(
            math.isfinite(value)
            for value in (
                stock.forward_pe,
                stock.peg,
                stock.eps_growth_next_y,
                stock.eps_growth_next_5y,
                stock.sales_past_5y,
                stock.roe,
                stock.profit_margin,
                stock.debt_to_equity,
            )
        ):
            continue
        if stock.forward_pe <= 0 or stock.forward_pe > max_forward_pe:
            continue
        if stock.peg <= 0 or stock.peg > max_peg:
            continue
        if stock.price_to_free_cash_flow is not None and (
            not math.isfinite(stock.price_to_free_cash_flow)
            or not 0 < stock.price_to_free_cash_flow <= max_pfcf
        ):
            continue
        if stock.eps_growth_next_y < min_eps_growth_next_y:
            continue
        if stock.eps_growth_next_5y < min_eps_growth_next_5y:
            continue
        if stock.sales_past_5y < min_sales_growth_5y:
            continue
        if stock.roe < min_roe:
            continue
        if stock.profit_margin < min_profit_margin:
            continue
        if stock.debt_to_equity > max_debt_to_equity:
            continue
        growth = _growth_score(stock)
        valuation = _valuation_score(stock)
        quality = _quality_score(stock)
        composite = round((growth * 0.35) + (valuation * 0.35) + (quality * 0.30), 1)
        if composite < min_score:
            continue
        rows.append(
            GarpRow(
                stock=stock,
                growth_score=growth,
                valuation_score=valuation,
                quality_score=quality,
                composite=composite,
                rating=_rating(composite),
                flags=_flags_for(stock),
            )
        )
    rows.sort(key=lambda row: (-row.composite, row.stock.ticker))
    return rows[:max_results]


def format_garp_report(
    rows: Sequence[GarpRow],
    filters: str,
    *,
    max_forward_pe: float,
    max_peg: float,
    max_pfcf: float,
    min_score: float,
) -> List[str]:
    """Format GARP screening results for MCP output."""
    lines = [
        "GARP / Undervalued Growth Screening (Finviz approximation)",
        "=" * 130,
        f"Finviz filters: {filters}",
        f"Criteria: Forward P/E <= {max_forward_pe:g}, PEG <= {max_peg:g}, "
        f"0 < P/FCF <= {max_pfcf:g} when available, minimum composite {min_score:g}",
        f"Selected: {len(rows)}",
        "",
        "| # | Ticker | Company | Sector | Price | Score | Rating | Growth | Valuation | Quality | FwdPE | PEG | P/FCF | EPS NextY | EPS Next5Y | Sales5Y | ROE | Margin | D/E | Flags |",
        "|---:|---|---|---|---:|---:|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|",
    ]
    for index, row in enumerate(rows, 1):
        stock = row.stock
        price = f"${stock.price:.2f}" if stock.price is not None else "N/A"
        fpe = f"{stock.forward_pe:.1f}" if stock.forward_pe is not None else "N/A"
        peg = f"{stock.peg:.2f}" if stock.peg is not None else "N/A"
        pfcf = (
            f"{stock.price_to_free_cash_flow:.1f}"
            if stock.price_to_free_cash_flow is not None
            else "N/A"
        )
        eps_y = (
            f"{stock.eps_growth_next_y:+.1f}%"
            if stock.eps_growth_next_y is not None
            else "N/A"
        )
        eps_5y = (
            f"{stock.eps_growth_next_5y:+.1f}%"
            if stock.eps_growth_next_5y is not None
            else "N/A"
        )
        sales_5y = (
            f"{stock.sales_past_5y:+.1f}%" if stock.sales_past_5y is not None else "N/A"
        )
        roe = f"{stock.roe:.1f}%" if stock.roe is not None else "N/A"
        margin = (
            f"{stock.profit_margin:.1f}%" if stock.profit_margin is not None else "N/A"
        )
        debt = (
            f"{stock.debt_to_equity:.2f}" if stock.debt_to_equity is not None else "N/A"
        )
        flags = ", ".join(row.flags) if row.flags else "-"
        lines.append(
            f"| {index} | {stock.ticker} | {stock.company_name} | {stock.sector} | "
            f"{price} | {row.composite:.1f} | {row.rating} | {row.growth_score:.1f} | "
            f"{row.valuation_score:.1f} | {row.quality_score:.1f} | {fpe} | {peg} | "
            f"{pfcf} | {eps_y} | {eps_5y} | {sales_5y} | {roe} | {margin} | {debt} | {flags} |"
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
