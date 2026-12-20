"""Kanchi-style high-dividend screening helpers."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable, List, Sequence, Tuple

from .constants import SECTOR_VALUES
from .models import StockData
from .utils.formatters import format_large_number

SECTOR_REVIEW_SECTORS = frozenset({"Financial", "Real Estate", "Utilities"})


@dataclass(frozen=True)
class KanchiDividendRow:
    stock: StockData
    pe_pb: float
    verdict: str
    flags: Tuple[str, ...]


def _format_filter_number(value: float) -> str:
    return str(int(value)) if float(value).is_integer() else str(value)


def build_kanchi_dividend_filters(
    market_cap: str,
    yield_floor: float,
    max_pe: float,
    max_pb: float,
    min_dividend_growth_3y: float,
) -> str:
    """Build raw Finviz filters for the Kanchi-style first pass."""
    return ",".join(
        [
            f"cap_{market_cap}",
            f"fa_div_o{_format_filter_number(yield_floor)}",
            f"fa_divgrowth_3yo{_format_filter_number(min_dividend_growth_3y)}",
            "fa_eps3years_pos",
            f"fa_pb_u{_format_filter_number(max_pb)}",
            f"fa_pe_u{_format_filter_number(max_pe)}",
            "fa_sales3years_pos",
            "geo_usa",
        ]
    )


def _flags_for(stock: StockData) -> Tuple[str, ...]:
    flags: List[str] = []
    if stock.dividend_yield is not None and stock.dividend_yield >= 8.0:
        flags.append("HIGH-YIELD-TRAP")
    if stock.payout_ratio is not None and stock.payout_ratio > 60.0:
        flags.append("PAYOUT-ELEVATED")
    if stock.debt_to_equity is not None and stock.debt_to_equity > 2.0:
        flags.append("HIGH-LEVERAGE")
    if stock.sector in SECTOR_REVIEW_SECTORS:
        flags.append("SECTOR-REVIEW")
    return tuple(flags)


def rank_kanchi_dividends(
    candidates: Iterable[StockData],
    *,
    yield_floor: float,
    max_pe: float,
    max_pb: float,
    max_pe_pb: float,
    max_payout_ratio: float,
    exclude_sectors: Sequence[str] = (),
    max_results: int,
) -> List[KanchiDividendRow]:
    """Filter and rank Kanchi-style dividend candidates."""
    excluded = {SECTOR_VALUES.get(sector, sector).lower() for sector in exclude_sectors}
    ranked: List[KanchiDividendRow] = []
    for stock in candidates:
        if (
            stock.dividend_yield is None
            or stock.pe_ratio is None
            or stock.pb_ratio is None
            or stock.payout_ratio is None
        ):
            continue
        if stock.sector and stock.sector.lower() in excluded:
            continue
        if stock.dividend_yield < yield_floor:
            continue
        if stock.pe_ratio <= 0 or stock.pe_ratio > max_pe:
            continue
        if stock.pb_ratio <= 0 or stock.pb_ratio > max_pb:
            continue
        pe_pb = stock.pe_ratio * stock.pb_ratio
        if pe_pb > max_pe_pb:
            continue
        if stock.payout_ratio > max_payout_ratio:
            continue
        flags = _flags_for(stock)
        verdict = "CLEAN-PASS" if not flags else "PASS-CAUTION"
        ranked.append(
            KanchiDividendRow(
                stock=stock,
                pe_pb=pe_pb,
                verdict=verdict,
                flags=flags,
            )
        )
    ranked.sort(
        key=lambda row: (
            row.stock.dividend_yield or 0.0,
            -row.pe_pb,
            row.stock.ticker,
        ),
        reverse=True,
    )
    return ranked[:max_results]


def format_kanchi_dividend_report(
    rows: List[KanchiDividendRow],
    filters: str,
    *,
    yield_floor: float,
    max_pe: float,
    max_pb: float,
    max_pe_pb: float,
    max_payout_ratio: float,
) -> List[str]:
    """Format Kanchi-style screening results for MCP output."""
    lines = [
        "Kanchi-style High Dividend Screening (Finviz first pass)",
        "=" * 110,
        f"Criteria: yield >= {yield_floor:.2f}%, P/E <= {max_pe:g}, P/B <= {max_pb:g}, "
        f"P/E*P/B <= {max_pe_pb:g}, payout <= {max_payout_ratio:g}%",
        f"Finviz filters: {filters}",
        f"Selected: {len(rows)}",
        "",
        "| # | Ticker | Company | Sector | Price | Yield | P/E | P/B | P/E*P/B | Payout | ROE | D/E | MCap | Verdict | Flags |",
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
        pe_text = f"{stock.pe_ratio:.2f}" if stock.pe_ratio is not None else "N/A"
        pb_text = f"{stock.pb_ratio:.2f}" if stock.pb_ratio is not None else "N/A"
        payout_text = (
            f"{stock.payout_ratio:.2f}%" if stock.payout_ratio is not None else "N/A"
        )
        roe_text = f"{stock.roe:.2f}%" if stock.roe is not None else "N/A"
        de_text = (
            f"{stock.debt_to_equity:.2f}" if stock.debt_to_equity is not None else "N/A"
        )
        mcap = (
            f"${format_large_number(stock.market_cap * 1e6)}"
            if stock.market_cap
            else "N/A"
        )
        flags = ", ".join(row.flags) if row.flags else "-"
        lines.append(
            f"| {index} | {stock.ticker} | {stock.company_name} | {stock.sector} | "
            f"{price} | {yield_text} | {pe_text} | {pb_text} | {row.pe_pb:.1f} | "
            f"{payout_text} | {roe_text} | {de_text} | {mcap} | {row.verdict} | {flags} |"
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
