"""Formatting helpers for server-side screening responses."""

from __future__ import annotations

from typing import Any, Dict, List, Optional
from urllib.parse import urlencode

from .finviz_client.base import fundamental_column_name
from .utils.formatters import format_field_value, format_large_number
from .utils.validators import (
    validate_and_normalize_raw_filters,
    validate_raw_sort_order,
)


def _fundamental_coverage(
    data: Dict[str, Any], fields: Optional[List[str]]
) -> tuple[str, float]:
    """Count only requested fields, excluding extra identifiers in bulk rows."""
    keys = dict.fromkeys(fields) if fields else data
    count = sum(data.get(key) is not None for key in keys)
    ratio = count / len(keys) if keys else 0.0
    return f"📋 Data Coverage: {count}/{len(keys)} fields ({ratio:.1%})", ratio


def _requested_fundamental_lines(data: Dict[str, Any], fields: List[str]) -> List[str]:
    """Display the requested keys, including metrics outside the default report."""
    lines = []
    missing = []
    for field in dict.fromkeys(fields):
        value = data.get(field)
        if value is None:
            missing.append(field)
            continue
        column = fundamental_column_name(field)
        if column == "market_cap" and isinstance(value, (int, float)):
            # The screener exports market capitalization in millions of USD.
            rendered = f"${format_large_number(value * 1e6)}"
        elif isinstance(value, (int, float)) and (
            column.startswith(("performance_", "return_on_"))
            or column
            in {"dividend_yield", "change", "eps_surprise", "revenue_surprise"}
        ):
            rendered = f"{value:.2f}%"
        else:
            rendered = format_field_value(field, value)
        # The stdio smoke check and existing consumers read the Price label.
        label = "Price" if field == "price" else field
        lines.append(f"{label}: {rendered}")
    if missing:
        lines.append("Unavailable: " + ", ".join(missing))
    return lines


def _format_earnings_winners_list(results: List, params: Dict[str, Any]) -> List[str]:
    """決算後上昇銘柄をリスト形式でフォーマット"""

    # 安全に数値を取得するヘルパー関数
    def safe_float(value: Any, default: float = 0.0) -> float:
        try:
            return float(value) if value is not None else default
        except (ValueError, TypeError):
            return default

    def safe_int(value: Any, default: int = 0) -> int:
        try:
            return int(value) if value is not None else default
        except (ValueError, TypeError):
            return default

    # パラメータを安全に取得
    min_price = safe_float(params.get("min_price", 10))
    min_eps_growth = safe_float(params.get("min_eps_growth_qoq", 10))
    min_eps_revision = safe_float(params.get("min_eps_revision", 5))
    min_sales_growth = safe_float(params.get("min_sales_growth_qoq", 5))

    output_lines = [
        "📈 決算勝ち組銘柄一覧 - WeeklyパフォーマンスとEPSサプライズ",
        "",
        "🎯 スクリーニング条件:",
        f"- 決算発表期間: {params.get('earnings_period', 'this_week')}",
        f"- 時価総額: {params.get('market_cap', 'smallover')} ($300M+)",
        f"- 最低株価: ${min_price:.1f}",
        f"- 最低平均出来高: {params.get('min_avg_volume', 'o500')}",
        f"- 最低EPS QoQ成長率: {min_eps_growth:.1f}%+",
        f"- 最低EPS予想改訂: {min_eps_revision:.1f}%+",
        f"- 最低売上QoQ成長率: {min_sales_growth:.1f}%+",
        f"- SMA200上: {params.get('sma200_filter', True)}",
        "",
        "=" * 120,
        "",
    ]

    # テーブルヘッダー
    output_lines.extend(
        [
            "| 銘柄    | 企業名                              | セクター        | 株価    | 週間パフォーマンス | EPSサプライズ | 売上サプライズ | 決算日      |",
            "|---------|-------------------------------------|-----------------|---------|-------------------|---------------|---------------|-------------|",
        ]
    )

    for stock in results:
        # データの整理
        ticker = stock.ticker or "N/A"
        company = (stock.company_name or "N/A")[:35]  # 35文字に制限
        sector = (stock.sector or "N/A")[:15]  # 15文字に制限
        price = f"${stock.price:.2f}" if stock.price else "N/A"

        # 週間パフォーマンス
        weekly_perf = (
            f"+{safe_float(stock.performance_1w):.1f}%"
            if stock.performance_1w
            else "N/A"
        )

        # EPSサプライズ
        eps_surprise = (
            f"+{safe_float(stock.eps_surprise):.1f}%" if stock.eps_surprise else "N/A"
        )

        # 売上サプライズ
        revenue_surprise = (
            f"+{safe_float(stock.revenue_surprise):.1f}%"
            if stock.revenue_surprise
            else "N/A"
        )

        # 決算日
        earnings_date = stock.earnings_date or "N/A"

        # テーブル行を作成
        row = f"| {ticker:<7} | {company:<35} | {sector:<15} | {price:<7} | {weekly_perf:>17} | {eps_surprise:>13} | {revenue_surprise:>13} | {earnings_date:<11} |"
        output_lines.append(row)

    output_lines.extend(["", "=" * 120, "", "🎯 パフォーマンス分析:", ""])

    # 上位パフォーマーの詳細分析
    if results:
        top_performers = sorted(
            [s for s in results if s.performance_1w],
            key=lambda x: x.performance_1w,
            reverse=True,
        )[:5]

        output_lines.append("📈 週間パフォーマンス上位5銘柄:")
        for i, stock in enumerate(top_performers, 1):
            output_lines.extend(
                [
                    "",
                    f"🏆 #{i} **{stock.ticker}** - {stock.company_name}",
                    f"   📊 週間パフォーマンス: **+{safe_float(stock.performance_1w):.1f}%**",
                    (
                        f"   💰 株価: ${safe_float(stock.price):.2f}"
                        if stock.price
                        else "   💰 株価: N/A"
                    ),
                    (
                        f"   🎯 EPSサプライズ: {safe_float(stock.eps_surprise):.1f}%"
                        if stock.eps_surprise
                        else "   🎯 EPSサプライズ: N/A"
                    ),
                    (
                        f"   📈 売上サプライズ: {safe_float(stock.revenue_surprise):.1f}%"
                        if stock.revenue_surprise
                        else "   📈 売上サプライズ: N/A"
                    ),
                    f"   🏢 セクター: {stock.sector}",
                    (
                        f"   📅 決算日: {stock.earnings_date}"
                        if stock.earnings_date
                        else "   📅 決算日: N/A"
                    ),
                ]
            )

            # 追加メトリクス
            metrics = []
            if stock.eps_qoq_growth or stock.eps_growth_qtr:
                eps_growth = safe_float(stock.eps_qoq_growth or stock.eps_growth_qtr)
                metrics.append(f"EPS QoQ: {eps_growth:.1f}%")
            if stock.sales_qoq_growth or stock.sales_growth_qtr:
                sales_growth = safe_float(
                    stock.sales_qoq_growth or stock.sales_growth_qtr
                )
                metrics.append(f"売上QoQ: {sales_growth:.1f}%")
            if stock.volume and stock.avg_volume and safe_float(stock.avg_volume) > 0:
                rel_vol = safe_float(stock.volume) / safe_float(stock.avg_volume)
                metrics.append(f"相対出来高: {rel_vol:.1f}x")
            if stock.pe_ratio:
                metrics.append(f"PER: {safe_float(stock.pe_ratio):.1f}")

            if metrics:
                output_lines.append(f"   📋 財務指標: {' | '.join(metrics)}")

    # サプライズ分析
    surprise_stocks = [
        s for s in results if s.eps_surprise and safe_float(s.eps_surprise) > 0
    ]
    if surprise_stocks:
        avg_eps_surprise = sum(
            safe_float(s.eps_surprise) for s in surprise_stocks
        ) / len(surprise_stocks)
        max_eps_surprise = max(safe_float(s.eps_surprise) for s in surprise_stocks)

        output_lines.extend(
            [
                "",
                "🎯 EPSサプライズ分析:",
                f"   • 平均EPSサプライズ: {avg_eps_surprise:.1f}%",
                f"   • 最大EPSサプライズ: {max_eps_surprise:.1f}%",
                f"   • ポジティブサプライズ銘柄数: {len(surprise_stocks)}件",
            ]
        )

    # セクター分析
    sector_performance: Dict[str, List[float]] = {}
    for stock in results:
        if stock.sector and stock.performance_1w:
            perf_value = safe_float(stock.performance_1w)
            if perf_value != 0:  # 有効な値のみ追加
                if stock.sector not in sector_performance:
                    sector_performance[stock.sector] = []
                sector_performance[stock.sector].append(perf_value)

    if sector_performance:
        output_lines.extend(
            [
                "",
                "🏢 セクター別パフォーマンス:",
            ]
        )

        for sector, performances in sector_performance.items():
            avg_perf = sum(performances) / len(performances)
            count = len(performances)
            output_lines.append(f"   • {sector}: 平均 {avg_perf:.1f}% ({count}銘柄)")

    # Finviz URLを追加
    earnings_date_param = params.get("earnings_date", "thisweek")
    market_cap_param = params.get("market_cap", "smallover")

    finviz_url = f"https://elite.finviz.com/screener/stocks?v=151&f=cap_{market_cap_param},earningsdate_{earnings_date_param},fa_epsqoq_o{safe_int(params.get('min_eps_growth_qoq', 10))},fa_epsrev_eo{safe_int(params.get('min_eps_revision', 5))},fa_salesqoq_o{safe_int(params.get('min_sales_growth_qoq', 5))},sec_technology|industrials|healthcare|communicationservices|consumercyclical|financial,sh_avgvol_{params.get('min_avg_volume', 'o500')},sh_price_o{safe_int(params.get('min_price', 10))},ta_perf_{params.get('min_weekly_performance', '5to-1w')},ta_sma200_pa&ft=4&o=ticker&ar={safe_int(params.get('max_results', 50))}&c=0,1,2,79,3,4,5,6,7,8,9,10,11,12,13,73,74,75,14,15,16,77,17,18,19,20,21,23,22,82,78,127,128,24,25,85,26,27,28,29,30,31,84,32,33,34,35,36,37,38,39,40,41,90,91,92,93,94,95,96,97,98,99,42,43,44,45,46,47,48,49,50,51,52,53,54,55,56,57,58,80,83,76,60,61,62,63,64,67,89,69,81,86,87,88,65,66,71,72,103,100,101,104,102,106,107,108,109,110,125,126,59,68,70,111,112,113,114,115,116,117,118,119,120,121,122,123,124,105"

    output_lines.extend(
        [
            "",
            "🔗 同一結果をFinvizで確認:",
            f"   {finviz_url}",
            "",
            "💡 これらの銘柄は最近決算を発表し、強いパフォーマンスと良好なファンダメンタル指標を示しています。",
            "   モメンタム取引や詳細分析の対象として検討してください。",
        ]
    )

    return output_lines


def _generate_finviz_url(market_cap: Optional[str], earnings_date: Any) -> str:
    """Finviz URLを生成"""
    base_url = "https://elite.finviz.com/screener/stocks?v=311&f="

    # Market cap filter
    cap_filter = f"cap_{market_cap or 'smallover'}"

    # Earnings date filter
    if isinstance(earnings_date, dict):
        # 辞書形式の場合（start/end）
        from .finviz_client.base import FinvizClient

        client = FinvizClient()
        start_formatted = client._format_date_for_finviz(earnings_date["start"])
        end_formatted = client._format_date_for_finviz(earnings_date["end"])
        earnings_filter = f"earningsdate_{start_formatted}x{end_formatted}"
    elif isinstance(earnings_date, str) and "x" in earnings_date:
        # 日付範囲文字列の場合
        earnings_filter = f"earningsdate_{earnings_date}"
    else:
        # 固定期間の場合
        earnings_filter = f"earningsdate_{earnings_date}"

    return f"{base_url}{cap_filter},{earnings_filter}"


def _format_upcoming_earnings_list(
    results: List, include_chart_view: bool = True
) -> List[str]:
    """来週決算予定銘柄をリスト形式でフォーマット"""
    output_lines = [
        f"Upcoming Earnings Screening Results ({len(results)} stocks found):",
        "=" * 70,
        "",
    ]

    for stock in results:
        output_lines.extend(
            [
                f"📈 {stock.ticker} - {stock.company_name}",
                f"   Sector: {stock.sector} | Industry: {stock.industry}",
                f"   Earnings Date: {stock.earnings_date or 'Not available in CSV'} | Timing: {stock.earnings_timing or 'N/A'}",
                (
                    f"   Current Price: ${stock.current_price:.2f}"
                    if stock.current_price
                    else "   Current Price: N/A"
                ),
                (
                    f"   Market Cap: {format_large_number(stock.market_cap * 1e6)}"
                    if stock.market_cap
                    else "   Market Cap: N/A"
                ),
                (
                    f"   PE Ratio: {stock.pe_ratio:.2f}"
                    if stock.pe_ratio
                    else "   PE Ratio: N/A"
                ),
                (
                    f"   Target Price: ${stock.target_price:.2f}"
                    if stock.target_price
                    else "   Target Price: N/A"
                ),
                (
                    f"   Target Upside: {stock.target_price_upside:.1f}%"
                    if stock.target_price_upside
                    else "   Target Upside: N/A"
                ),
                (
                    f"   Analyst Recommendation: {stock.analyst_recommendation}"
                    if stock.analyst_recommendation
                    else "   Analyst Recommendation: N/A"
                ),
                (
                    f"   Volatility: {stock.volatility:.2f}"
                    if stock.volatility
                    else "   Volatility: N/A"
                ),
                (
                    f"   Short Interest: {stock.short_interest:.1f}%"
                    if stock.short_interest
                    else "   Short Interest: N/A"
                ),
                (
                    f"   Avg Volume: {format_large_number(stock.avg_volume)}"
                    if stock.avg_volume
                    else "   Avg Volume: N/A"
                ),
                "",
            ]
        )

        # Additional metrics (if available)
        additional_metrics = []
        if stock.performance_1w is not None:
            additional_metrics.append(
                f"   • 1W Performance: {stock.performance_1w:.1f}%"
            )
        if stock.performance_1m is not None:
            additional_metrics.append(
                f"   • 1M Performance: {stock.performance_1m:.1f}%"
            )
        if stock.rsi is not None:
            additional_metrics.append(f"   • RSI: {stock.rsi:.1f}")

        if additional_metrics:
            output_lines.extend(["   📊 Additional Metrics:", *additional_metrics, ""])

        output_lines.append("-" * 70)
        output_lines.append("")

    return output_lines


def _format_earnings_calendar(
    results: List, include_chart_view: bool = True
) -> List[str]:
    """来週決算予定銘柄をカレンダー形式でフォーマット"""
    output_lines = [
        f"📅 Upcoming Earnings Calendar ({len(results)} stocks)",
        "=" * 70,
        "",
    ]

    # 日付ごとにグループ化
    by_date: Dict[str, List[Any]] = {}
    for stock in results:
        date = stock.earnings_date or "Unknown"
        if date not in by_date:
            by_date[date] = []
        by_date[date].append(stock)

    # 日付順でソート
    for date in sorted(by_date.keys()):
        stocks = by_date[date]
        output_lines.extend([f"📅 {date}", "-" * 30, ""])

        for stock in stocks:
            upside_str = (
                f"(+{stock.target_price_upside:.1f}%)"
                if stock.target_price_upside and stock.target_price_upside > 0
                else ""
            )
            output_lines.extend(
                [
                    f"  • {stock.ticker} - {stock.company_name}",
                    (
                        f"    ${stock.current_price:.2f} → ${stock.target_price:.2f} {upside_str}"
                        if stock.current_price and stock.target_price
                        else (
                            f"    Current: ${stock.current_price:.2f}"
                            if stock.current_price
                            else "    Price: N/A"
                        )
                    ),
                    (
                        f"    {stock.sector} | PE: {stock.pe_ratio:.1f}"
                        if stock.pe_ratio
                        else f"    {stock.sector}"
                    ),
                    "",
                ]
            )

        output_lines.append("")

    return output_lines


def _format_earnings_premarket_list(results: List, params: Dict[str, Any]) -> List[str]:
    """寄り付き前決算上昇銘柄の詳細フォーマット"""

    def format_large_number(num: Any) -> str:
        if not num:
            return "N/A"
        if num >= 1_000_000_000:
            return f"{num/1_000_000_000:.1f}B"
        elif num >= 1_000_000:
            return f"{num/1_000_000:.1f}M"
        elif num >= 1_000:
            return f"{num/1_000:.1f}K"
        else:
            return f"{num:.0f}"

    output_lines = [
        "🔍 Premarket Earnings Screening Results",
        f"📊 Stocks Detected: {len(results)}",
        "=" * 100,
        "",
        "📋 Applied Screening Criteria:",
        f"   • Market Cap: {params.get('market_cap', 'smallover')} (Small+)",
        f"   • Earnings Timing: {params.get('earnings_timing', 'today_before')} (Today Premarket)",
        f"   • Min Price: ${params.get('min_price', 10):.2f}",
        f"   • Min Avg Volume: {format_large_number(params.get('min_avg_volume', 100000))}",
        f"   • Min Price Change: {params.get('min_price_change', 2.0):.1f}%",
        f"   • Sort: {params.get('sort_by', 'price_change')} ({params.get('sort_order', 'desc')})",
        "",
        "=" * 100,
        "",
    ]

    # 詳細な銘柄一覧
    output_lines.extend(
        [
            "📈 Detailed Data:",
            "",
            "| Ticker | Company | Sector | Price | Change | PreMkt | EPS Surprise | Revenue Surprise | Perf 1W | Volume |",
            "|--------|---------|--------|-------|--------|--------|--------------|------------------|---------|--------|",
        ]
    )

    for i, stock in enumerate(results[:10]):  # 上位10銘柄
        price_str = f"${stock.price:.2f}" if stock.price else "N/A"
        change_str = f"{stock.price_change:.2f}%" if stock.price_change else "N/A"
        premarket_str = (
            f"{stock.premarket_change_percent:.2f}%"
            if stock.premarket_change_percent
            else "N/A"
        )
        eps_surprise_str = f"{stock.eps_surprise:.2f}%" if stock.eps_surprise else "N/A"
        revenue_surprise_str = (
            f"{stock.revenue_surprise:.2f}%" if stock.revenue_surprise else "N/A"
        )
        perf_1w_str = f"{stock.performance_1w:.2f}%" if stock.performance_1w else "N/A"
        volume_str = format_large_number(stock.volume) if stock.volume else "N/A"

        ticker_display = stock.ticker or "N/A"
        company_display = (
            (stock.company_name[:15] + "...")
            if stock.company_name and len(stock.company_name) > 15
            else (stock.company_name or "N/A")
        )
        sector_display = (
            (stock.sector[:12] + "...")
            if stock.sector and len(stock.sector) > 12
            else (stock.sector or "N/A")
        )

        output_lines.append(
            f"| {ticker_display:<6} | {company_display:<15} | {sector_display:<12} | {price_str:<7} | {change_str:<8} | {premarket_str:<8} | {eps_surprise_str:<12} | {revenue_surprise_str:<16} | {perf_1w_str:<7} | {volume_str:<6} |"
        )

    output_lines.extend(["", "=" * 100, "", "🏆 上位5銘柄の詳細分析:", ""])

    # 上位5銘柄の詳細情報
    for i, stock in enumerate(results[:5], 1):
        output_lines.extend(
            [
                f"#{i} 📊 {stock.ticker} - {stock.company_name}",
                (
                    f"   📈 Price: ${stock.price:.2f} | Change: {stock.price_change:.2f}%"
                    if stock.price and stock.price_change
                    else (
                        f"   📈 Price: {stock.price:.2f} | Change: N/A"
                        if stock.price
                        else "   📈 Price: N/A | Change: N/A"
                    )
                ),
                (
                    f"   🔔 Premarket: {stock.premarket_change_percent:.2f}%"
                    if stock.premarket_change_percent
                    else "   🔔 Premarket: N/A"
                ),
                (
                    f"   💼 Sector: {stock.sector} | Volume: {format_large_number(stock.volume)}"
                    if stock.sector and stock.volume
                    else f"   💼 Sector: {stock.sector or 'N/A'} | Volume: {format_large_number(stock.volume) if stock.volume else 'N/A'}"
                ),
                (
                    f"   📊 EPS Surprise: {stock.eps_surprise:.2f}%"
                    if stock.eps_surprise
                    else "   📊 EPS Surprise: N/A"
                ),
                (
                    f"   💰 Revenue Surprise: {stock.revenue_surprise:.2f}%"
                    if stock.revenue_surprise
                    else "   💰 Revenue Surprise: N/A"
                ),
                (
                    f"   📈 Performance 1W: {stock.performance_1w:.2f}%"
                    if stock.performance_1w
                    else "   📈 Performance 1W: N/A"
                ),
                "",
            ]
        )

    # 統計情報
    eps_surprises = [s.eps_surprise for s in results if s.eps_surprise is not None]
    revenue_surprises = [  # noqa: F841
        s.revenue_surprise for s in results if s.revenue_surprise is not None
    ]

    if eps_surprises:
        avg_eps = sum(eps_surprises) / len(eps_surprises)
        max_eps = max(eps_surprises)
        output_lines.extend(
            [
                "📊 EPSサプライズ統計:",
                f"   • 平均: {avg_eps:.2f}%",
                f"   • 最大: {max_eps:.2f}%",
                f"   • サンプル数: {len(eps_surprises)}",
                "",
            ]
        )

    # セクター別分析
    sector_counts: Dict[str, int] = {}
    for stock in results:
        if stock.sector:
            sector_counts[stock.sector] = sector_counts.get(stock.sector, 0) + 1

    if sector_counts:
        output_lines.extend(
            [
                "🏢 セクター別分析:",
                *[
                    f"   • {sector}: {count}銘柄"
                    for sector, count in sorted(
                        sector_counts.items(), key=lambda x: x[1], reverse=True
                    )[:5]
                ],
                "",
            ]
        )

    return output_lines


def _format_earnings_afterhours_list(
    results: List, params: Dict[str, Any]
) -> List[str]:
    """時間外決算上昇銘柄の詳細フォーマット"""

    def format_large_number(num: Any) -> str:
        if not num:
            return "N/A"
        if num >= 1_000_000_000:
            return f"{num/1_000_000_000:.1f}B"
        elif num >= 1_000_000:
            return f"{num/1_000_000:.1f}M"
        elif num >= 1_000:
            return f"{num/1_000:.1f}K"
        else:
            return f"{num:.0f}"

    output_lines = [
        "🌙 After-Hours Earnings Screening Results",
        f"📊 Stocks Detected: {len(results)}",
        "=" * 100,
        "",
        "📋 Applied Screening Criteria:",
        f"   • Market Cap: {params.get('market_cap', 'smallover')} (Small+)",
        f"   • Earnings Timing: {params.get('earnings_timing', 'today_after')} (Today After Hours)",
        f"   • Min Price: ${params.get('min_price', 10):.2f}",
        f"   • Min Avg Volume: {format_large_number(params.get('min_avg_volume', 100000))}",
        f"   • Min After-Hours Change: {params.get('min_afterhours_change', 2.0):.1f}%",
        f"   • Sort: {params.get('sort_by', 'afterhours_change')} ({params.get('sort_order', 'desc')})",
        "",
        "=" * 100,
        "",
    ]

    # 詳細な銘柄一覧
    output_lines.extend(
        [
            "📈 Detailed Data:",
            "",
            "| Ticker | Company | Sector | Price | Change | AftHrs | EPS Surprise | Revenue Surprise | Perf 1W | Volume |",
            "|--------|---------|--------|-------|--------|--------|--------------|------------------|---------|--------|",
        ]
    )

    for i, stock in enumerate(results[:10]):  # 上位10銘柄
        price_str = f"${stock.price:.2f}" if stock.price else "N/A"
        change_str = f"{stock.price_change:.2f}%" if stock.price_change else "N/A"
        afterhours_str = (
            f"{stock.afterhours_change_percent:.2f}%"
            if stock.afterhours_change_percent
            else "N/A"
        )
        eps_surprise_str = f"{stock.eps_surprise:.2f}%" if stock.eps_surprise else "N/A"
        revenue_surprise_str = (
            f"{stock.revenue_surprise:.2f}%" if stock.revenue_surprise else "N/A"
        )
        perf_1w_str = f"{stock.performance_1w:.2f}%" if stock.performance_1w else "N/A"
        volume_str = format_large_number(stock.volume) if stock.volume else "N/A"

        ticker_display = stock.ticker or "N/A"
        company_display = (
            (stock.company_name[:15] + "...")
            if stock.company_name and len(stock.company_name) > 15
            else (stock.company_name or "N/A")
        )
        sector_display = (
            (stock.sector[:12] + "...")
            if stock.sector and len(stock.sector) > 12
            else (stock.sector or "N/A")
        )

        output_lines.append(
            f"| {ticker_display:<6} | {company_display:<15} | {sector_display:<12} | {price_str:<7} | {change_str:<8} | {afterhours_str:<8} | {eps_surprise_str:<12} | {revenue_surprise_str:<16} | {perf_1w_str:<7} | {volume_str:<6} |"
        )

    output_lines.extend(["", "=" * 100, "", "🏆 上位5銘柄の詳細分析:", ""])

    # 上位5銘柄の詳細情報
    for i, stock in enumerate(results[:5], 1):
        output_lines.extend(
            [
                f"#{i} 📊 {stock.ticker} - {stock.company_name}",
                (
                    f"   📈 Price: ${stock.price:.2f} | Change: {stock.price_change:.2f}%"
                    if stock.price and stock.price_change
                    else (
                        f"   📈 Price: {stock.price:.2f} | Change: N/A"
                        if stock.price
                        else "   📈 Price: N/A | Change: N/A"
                    )
                ),
                (
                    f"   🌙 After Hours: {stock.afterhours_change_percent:.2f}%"
                    if stock.afterhours_change_percent
                    else "   🌙 After Hours: N/A"
                ),
                (
                    f"   💼 Sector: {stock.sector} | Volume: {format_large_number(stock.volume)}"
                    if stock.sector and stock.volume
                    else f"   💼 Sector: {stock.sector or 'N/A'} | Volume: {format_large_number(stock.volume) if stock.volume else 'N/A'}"
                ),
                (
                    f"   📊 EPS Surprise: {stock.eps_surprise:.2f}%"
                    if stock.eps_surprise
                    else "   📊 EPS Surprise: N/A"
                ),
                (
                    f"   💰 Revenue Surprise: {stock.revenue_surprise:.2f}%"
                    if stock.revenue_surprise
                    else "   💰 Revenue Surprise: N/A"
                ),
                (
                    f"   📈 Performance 1W: {stock.performance_1w:.2f}%"
                    if stock.performance_1w
                    else "   📈 Performance 1W: N/A"
                ),
                "",
            ]
        )

    # 統計情報
    eps_surprises = [s.eps_surprise for s in results if s.eps_surprise is not None]
    revenue_surprises = [  # noqa: F841
        s.revenue_surprise for s in results if s.revenue_surprise is not None
    ]

    if eps_surprises:
        avg_eps = sum(eps_surprises) / len(eps_surprises)
        max_eps = max(eps_surprises)
        output_lines.extend(
            [
                "📊 EPSサプライズ統計:",
                f"   • 平均: {avg_eps:.2f}%",
                f"   • 最大: {max_eps:.2f}%",
                f"   • サンプル数: {len(eps_surprises)}",
                "",
            ]
        )

    # セクター別分析
    sector_counts: Dict[str, int] = {}
    for stock in results:
        if stock.sector:
            sector_counts[stock.sector] = sector_counts.get(stock.sector, 0) + 1

    if sector_counts:
        output_lines.extend(
            [
                "🏢 セクター別分析:",
                *[
                    f"   • {sector}: {count}銘柄"
                    for sector, count in sorted(
                        sector_counts.items(), key=lambda x: x[1], reverse=True
                    )[:5]
                ],
                "",
            ]
        )

    return output_lines


def _format_earnings_trading_list(results: List, params: Dict[str, Any]) -> List[str]:
    """決算トレード対象銘柄の詳細フォーマット"""

    def format_large_number(num: Any) -> str:
        if not num:
            return "N/A"
        if num >= 1_000_000_000:
            return f"{num/1_000_000_000:.1f}B"
        elif num >= 1_000_000:
            return f"{num/1_000_000:.1f}M"
        elif num >= 1_000:
            return f"{num/1_000:.1f}K"
        else:
            return f"{num:.0f}"

    output_lines = [
        "🎯 決算トレード対象銘柄スクリーニング結果",
        f"📊 検出銘柄数: {len(results)}",
        "=" * 100,
        "",
        "📋 適用されたスクリーニング条件:",
        f"   • 時価総額: {params.get('market_cap', 'smallover')} (スモール以上)",
        f"   • 決算期間: {params.get('earnings_window', 'yesterday_after_today_before')} (昨日引け後-今日寄り付き前)",
        f"   • 最低価格: ${params.get('min_price', 10):.2f}",
        f"   • 最低平均出来高: {format_large_number(params.get('min_avg_volume', 200000))}",
        f"   • 決算予想修正: {params.get('earnings_revision', 'eps_revenue_positive')} (EPS/売上上方修正)",
        f"   • 価格トレンド: {params.get('price_trend', 'positive_change')} (ポジティブ)",
        f"   • 4週パフォーマンス: {params.get('performance_4w_range', '0_to_negative_4w')} (回復候補)",
        f"   • 最低ボラティリティ: {params.get('min_volatility', 1.0):.1f}倍",
        f"   • ソート: {params.get('sort_by', 'eps_surprise')} ({params.get('sort_order', 'desc')})",
        "",
        "=" * 100,
        "",
    ]

    # 詳細な銘柄一覧
    output_lines.extend(
        [
            "📈 詳細データ:",
            "",
            "| Ticker | Company | Sector | Price | Change | EPS Surprise | Revenue Surprise | Perf 1W | Volatility | Volume |",
            "|--------|---------|--------|-------|--------|--------------|------------------|---------|------------|--------|",
        ]
    )

    for i, stock in enumerate(results[:10]):  # 上位10銘柄
        price_str = f"${stock.price:.2f}" if stock.price else "N/A"
        change_str = f"{stock.price_change:.2f}%" if stock.price_change else "N/A"
        eps_surprise_str = f"{stock.eps_surprise:.2f}%" if stock.eps_surprise else "N/A"
        revenue_surprise_str = (
            f"{stock.revenue_surprise:.2f}%" if stock.revenue_surprise else "N/A"
        )
        perf_1w_str = f"{stock.performance_1w:.2f}%" if stock.performance_1w else "N/A"
        volatility_str = f"{stock.volatility:.2f}" if stock.volatility else "N/A"
        volume_str = format_large_number(stock.volume) if stock.volume else "N/A"

        ticker_display = stock.ticker or "N/A"
        company_display = (
            (stock.company_name[:15] + "...")
            if stock.company_name and len(stock.company_name) > 15
            else (stock.company_name or "N/A")
        )
        sector_display = (
            (stock.sector[:12] + "...")
            if stock.sector and len(stock.sector) > 12
            else (stock.sector or "N/A")
        )

        output_lines.append(
            f"| {ticker_display:<6} | {company_display:<15} | {sector_display:<12} | {price_str:<7} | {change_str:<8} | {eps_surprise_str:<12} | {revenue_surprise_str:<16} | {perf_1w_str:<7} | {volatility_str:<10} | {volume_str:<6} |"
        )

    output_lines.extend(["", "=" * 100, "", "🏆 上位5銘柄の詳細分析:", ""])

    # 上位5銘柄の詳細情報
    for i, stock in enumerate(results[:5], 1):
        output_lines.extend(
            [
                f"#{i} 📊 {stock.ticker} - {stock.company_name}",
                (
                    f"   📈 Price: ${stock.price:.2f} | Change: {stock.price_change:.2f}%"
                    if stock.price and stock.price_change
                    else (
                        f"   📈 Price: {stock.price:.2f} | Change: N/A"
                        if stock.price
                        else "   📈 Price: N/A | Change: N/A"
                    )
                ),
                (
                    f"   💼 Sector: {stock.sector} | Volume: {format_large_number(stock.volume)}"
                    if stock.sector and stock.volume
                    else f"   💼 Sector: {stock.sector or 'N/A'} | Volume: {format_large_number(stock.volume) if stock.volume else 'N/A'}"
                ),
                (
                    f"   📊 EPS Surprise: {stock.eps_surprise:.2f}%"
                    if stock.eps_surprise
                    else "   📊 EPS Surprise: N/A"
                ),
                (
                    f"   💰 Revenue Surprise: {stock.revenue_surprise:.2f}%"
                    if stock.revenue_surprise
                    else "   💰 Revenue Surprise: N/A"
                ),
                (
                    f"   📈 Performance 1W: {stock.performance_1w:.2f}%"
                    if stock.performance_1w
                    else "   📈 Performance 1W: N/A"
                ),
                (
                    f"   📊 Volatility: {stock.volatility:.2f}"
                    if stock.volatility
                    else "   📊 Volatility: N/A"
                ),
                (
                    f"   📈 Performance 1M: {stock.performance_1m:.2f}%"
                    if stock.performance_1m
                    else "   📈 Performance 1M: N/A"
                ),
                "",
            ]
        )

    # 統計情報
    eps_surprises = [s.eps_surprise for s in results if s.eps_surprise is not None]
    revenue_surprises = [  # noqa: F841
        s.revenue_surprise for s in results if s.revenue_surprise is not None
    ]
    volatilities = [s.volatility for s in results if s.volatility is not None]

    if eps_surprises:
        avg_eps = sum(eps_surprises) / len(eps_surprises)
        max_eps = max(eps_surprises)
        output_lines.extend(
            [
                "📊 EPSサプライズ統計:",
                f"   • 平均: {avg_eps:.2f}%",
                f"   • 最大: {max_eps:.2f}%",
                f"   • サンプル数: {len(eps_surprises)}",
                "",
            ]
        )

    if volatilities:
        avg_volatility = sum(volatilities) / len(volatilities)
        max_volatility = max(volatilities)
        output_lines.extend(
            [
                "📊 ボラティリティ統計:",
                f"   • 平均: {avg_volatility:.2f}",
                f"   • 最大: {max_volatility:.2f}",
                f"   • サンプル数: {len(volatilities)}",
                "",
            ]
        )

    # セクター別分析
    sector_counts: Dict[str, int] = {}
    for stock in results:
        if stock.sector:
            sector_counts[stock.sector] = sector_counts.get(stock.sector, 0) + 1

    if sector_counts:
        output_lines.extend(
            [
                "🏢 セクター別分析:",
                *[
                    f"   • {sector}: {count}銘柄"
                    for sector, count in sorted(
                        sector_counts.items(), key=lambda x: x[1], reverse=True
                    )[:5]
                ],
                "",
            ]
        )

    return output_lines


def public_screener_url(filters: str, view: str, order: Optional[str]) -> str:
    """Build a public link without using credentials or making a request."""
    errors, normalized = validate_and_normalize_raw_filters(filters)
    prefixes = {
        "an",
        "cap",
        "earningsdate",
        "etf",
        "exch",
        "fa",
        "geo",
        "idx",
        "ind",
        "ipodate",
        "news",
        "sec",
        "sh",
        "subtheme",
        "ta",
        "targetprice",
        "theme",
    }
    for token in normalized.split(","):
        prefix, _, value = token.partition("_")
        if errors or prefix not in prefixes or not all(value.split("|")):
            raise ValueError(
                "Provide valid comma-separated filters such as cap_small,fa_div_o3"
            )
    views = {
        "overview": "111",
        "valuation": "121",
        "ownership": "131",
        "performance": "141",
        "financial": "161",
        "technical": "171",
    }
    params = {"v": views[view], "f": normalized}
    if order is not None:
        if validate_raw_sort_order(order) or order != order.strip():
            raise ValueError(
                "Invalid sort order. Use price or -marketcap, for example."
            )
        params["o"] = order
    return "https://finviz.com/screener/stocks?" + urlencode(params, safe=",")
