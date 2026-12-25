#!/usr/bin/env python3
import logging
import os
from datetime import datetime
from typing import (
    Any,
    Awaitable,
    Callable,
    Dict,
    List,
    Literal,
    Optional,
    Union,
)
from zoneinfo import ZoneInfo

from pydantic import StrictInt

from mcp.server.mcpserver import Context, MCPServer
from mcp.server.mcpserver.exceptions import ToolError, UnexpectedToolError
from mcp.types import TextContent

from .canslim import (
    build_canslim_filters,
    calculate_market_direction,
    format_canslim_report,
    rank_canslim,
)
from .dividend_growth_pullback import (
    build_dividend_growth_pullback_filters,
    format_dividend_growth_pullback_report,
    rank_dividend_growth_pullbacks,
)
from .earnings_trade_analyzer import (
    build_earnings_trade_filters,
    filter_recent_earnings,
    format_earnings_trade_report,
    rank_earnings_trades,
)
from .field_discovery.tools import register_field_discovery_tools
from .finviz_client.base import FinvizClient, FinvizError, fundamental_column_name
from .finviz_client.news import FinvizNewsClient
from .finviz_client.screener import FinvizScreener
from .finviz_client.sec_filings import FinvizSECFilingsClient
from .finviz_client.sector_analysis import FinvizSectorAnalysisClient
from .garp import build_garp_filters, format_garp_report, rank_garp
from .institutional_flow import (
    build_institutional_flow_filters,
    format_institutional_flow_report,
    rank_institutional_flows,
)
from .kanchi_dividend import (
    build_kanchi_dividend_filters,
    format_kanchi_dividend_report,
    rank_kanchi_dividends,
)
from .relative_strength import FIELDS as RS_FIELDS
from .relative_strength import WEIGHTS as RS_WEIGHTS
from .relative_strength import (
    RankingMode,
    build_relative_strength_filters,
    format_relative_strength_report,
    rank_relative_strength,
)
from .request_context import get_request_api_key, use_request_api_key
from .server_formatters import _format_earnings_trading_list  # noqa: F401
from .server_formatters import (
    _format_earnings_afterhours_list,
    _format_earnings_calendar,
    _format_earnings_premarket_list,
    _format_earnings_winners_list,
    _format_upcoming_earnings_list,
    _fundamental_coverage,
    _generate_finviz_url,
    _requested_fundamental_lines,
    public_screener_url,
)
from .server_instructions import register_prompts, server_instructions
from .transport_security import build_transport_security_settings
from .utils.diagnostics import (
    RequestLogFilter,
    sanitize_diagnostics,
    sanitize_exception,
)
from .utils.formatters import format_large_number
from .utils.validators import (
    validate_and_normalize_raw_filters,
    validate_data_fields,
    validate_earnings_date,
    validate_market_cap,
    validate_price_range,
    validate_raw_sort_order,
    validate_sector,
    validate_signal,
    validate_ticker,
    validate_volume,
)


# Configure logging
def _resolve_log_level(level_name: Optional[str]) -> int:
    level = getattr(logging, str(level_name or "INFO").strip().upper(), None)
    return level if isinstance(level, int) else logging.INFO


logging.basicConfig(level=_resolve_log_level(os.getenv("LOG_LEVEL", "INFO")))
logger = logging.getLogger(__name__)

ApiKeyResolver = Callable[[Context[Any, Any]], Awaitable[Optional[str]]]


class FinvizFastMCP(MCPServer):
    """MCPServer with an optional per-request Finviz key hook.

    Local (stdio) use leaves ``api_key_resolver`` unset, so tools behave
    exactly as before. A hosted deployment sets it to a coroutine that reads
    the caller's key (for example from their OAuth token); every tool call
    then runs with only that key, and with no key if it returns None.
    """

    api_key_resolver: Optional[ApiKeyResolver] = None

    @staticmethod
    def _unexpected_error_message(error: UnexpectedToolError) -> str:
        cause = error.__cause__
        if isinstance(cause, (ValueError, TypeError, FinvizError)):
            return _safe_error_text(cause)
        return "Tool execution failed"

    async def call_tool(
        self,
        name: str,
        arguments: dict[str, Any],
        context: Optional[Context[Any, Any]] = None,
    ) -> Any:
        resolver = self.api_key_resolver
        if resolver is None:
            try:
                return await super().call_tool(name, arguments, context=context)
            except UnexpectedToolError as exc:
                raise ToolError(self._unexpected_error_message(exc)) from None
        if context is None:
            context = Context(mcp_server=self, subscriptions=self._subscriptions)
        api_key = await resolver(context)
        with use_request_api_key(api_key):
            try:
                return await super().call_tool(name, arguments, context=context)
            except UnexpectedToolError as exc:
                raise ToolError(self._unexpected_error_message(exc)) from None


server = FinvizFastMCP("Finviz MCP Server", instructions=server_instructions())
register_prompts(server)

# Initialize Finviz clients
finviz_api_key = os.getenv("FINVIZ_API_KEY")
finviz_client = FinvizClient(api_key=finviz_api_key)
finviz_screener = FinvizScreener(api_key=finviz_api_key)
finviz_news = FinvizNewsClient(api_key=finviz_api_key)
finviz_sector = FinvizSectorAnalysisClient(api_key=finviz_api_key)
finviz_sec = FinvizSECFilingsClient(api_key=finviz_api_key)


def _known_finviz_secrets() -> tuple[str, ...]:
    secrets = []
    for name in (
        "finviz_client",
        "finviz_screener",
        "finviz_news",
        "finviz_sector",
        "finviz_sec",
    ):
        client = globals().get(name)
        key = getattr(client, "api_key", None)
        if key:
            secrets.append(key)
    request_key = get_request_api_key()
    if request_key:
        secrets.append(request_key)
    return tuple(secrets)


def _safe_error_text(error: BaseException) -> str:
    return sanitize_exception(error, _known_finviz_secrets())


def _raise_if_sensitive(error: BaseException) -> None:
    """Keep the original exception only when its display text is safe."""
    message = _safe_error_text(error)
    if message != str(error):
        # Some exceptions render separate attributes regardless of their args.
        raise RuntimeError(message) from None


logger.addFilter(RequestLogFilter(_known_finviz_secrets))

# EDGAR API client — lazy-initialized to keep ``import server`` cheap and to
# avoid hard-coupling unrelated tools (Finviz SEC listing tools never touch
# this client). Initialization requires ``EDGAR_USER_AGENT``; SEC requires a
# non-empty User-Agent header on every request.
# See https://www.sec.gov/os/accessing-edgar-data
_edgar_client: Optional[Any] = None


def _get_edgar_client() -> Any:
    """Return the lazily-initialized EDGAR API client.

    Imports ``EdgarAPIClient`` on first use so module-load does not pull in
    ``sec_edgar_api`` (which has fragile transitive deps in some environments).
    Raises ``ValueError`` if ``EDGAR_USER_AGENT`` is not set — MCPServer wraps
    that into ``ToolError`` at the boundary, giving callers a clear message.
    """
    global _edgar_client
    if _edgar_client is None:
        user_agent = os.getenv("EDGAR_USER_AGENT")
        if not user_agent:
            raise ValueError(
                "EDGAR_USER_AGENT environment variable is required to use "
                "EDGAR tools. SEC requires a User-Agent header (e.g. "
                "'Your Name your.email@example.com'). "
                "See https://www.sec.gov/os/accessing-edgar-data"
            )
        from .finviz_client.edgar_client import EdgarAPIClient

        _edgar_client = EdgarAPIClient(user_agent=user_agent)
    return _edgar_client


@server.tool(structured_output=True)
def earnings_screener(
    earnings_date: str,
    market_cap: Optional[str] = None,
    min_price: Optional[Union[int, float, str]] = None,
    max_price: Optional[Union[int, float, str]] = None,
    min_volume: Optional[Union[int, float, str]] = None,
    sectors: Optional[List[str]] = None,
    premarket_price_change: Optional[Dict[str, Any]] = None,
    afterhours_price_change: Optional[Dict[str, Any]] = None,
) -> List[TextContent]:
    """
    決算発表予定銘柄のスクリーニング

    Args:
        earnings_date: 決算発表日の指定 (today_after, tomorrow_before, this_week, within_2_weeks)
        market_cap: 時価総額フィルタ (small, mid, large, mega)
        min_price: 最低株価
        max_price: 最高株価
        min_volume: 最低出来高
        sectors: 対象セクター
        premarket_price_change: 寄り付き前価格変動フィルタ
        afterhours_price_change: 時間外価格変動フィルタ
    """
    try:
        # Validate parameters
        if not validate_earnings_date(earnings_date):
            raise ValueError(f"Invalid earnings_date: {earnings_date}")

        if market_cap is not None and not validate_market_cap(market_cap):
            raise ValueError(f"Invalid market_cap: {market_cap}")

        if not validate_price_range(min_price, max_price):
            raise ValueError("Invalid price range")

        if min_volume is not None and not validate_volume(min_volume):
            raise ValueError(f"Invalid min_volume: {min_volume}")

        if sectors:
            for sector in sectors:
                if not validate_sector(sector):
                    raise ValueError(f"Invalid sector: {sector}")

        # Prepare parameters
        params = {
            "earnings_date": earnings_date,
            "market_cap": market_cap,
            "min_price": min_price,
            "max_price": max_price,
            "min_volume": min_volume,
            "sectors": sectors or [],
            "premarket_price_change": premarket_price_change,
            "afterhours_price_change": afterhours_price_change,
        }

        results = finviz_screener.earnings_screener(**params)

        if not results:
            return [
                TextContent(type="text", text="No stocks found matching the criteria.")
            ]

        output_lines = [
            f"Earnings Screening Results ({len(results)} stocks found):",
            "=" * 60,
            "",
            "Default Screening Conditions Applied:",
            "- Market Cap: Small and above ($300M+)",
            "- Earnings Date: Yesterday after-hours OR today before-market",
            "- EPS Revision: Positive (upward revision)",
            "- Average Volume: 200,000+",
            "- Price: $10+",
            "- Price Trend: Positive change",
            "- 4-Week Performance: 0% to negative (recovery candidates)",
            "- Volatility: 1x and above",
            "- Stocks Only: ETFs excluded",
            "- Sort: EPS Surprise (descending)",
            "",
            "=" * 60,
            "",
        ]

        for stock in results:
            output_lines.extend(
                [
                    f"Ticker: {stock.ticker}",
                    f"Company: {stock.company_name}",
                    f"Sector: {stock.sector}",
                    f"Price: ${stock.price:.2f}" if stock.price else "Price: N/A",
                    (
                        f"Change: {stock.price_change:.2f}%"
                        if stock.price_change
                        else "Change: N/A"
                    ),
                    (
                        f"EPS Surprise: {stock.eps_surprise:.2f}%"
                        if stock.eps_surprise
                        else "EPS Surprise: N/A"
                    ),
                    (
                        f"Revenue Surprise: {stock.revenue_surprise:.2f}%"
                        if stock.revenue_surprise
                        else "Revenue Surprise: N/A"
                    ),
                    (
                        f"Volatility: {stock.volatility:.2f}"
                        if stock.volatility
                        else "Volatility: N/A"
                    ),
                    (
                        f"1M Performance: {stock.performance_1m:.2f}%"
                        if stock.performance_1m
                        else "1M Performance: N/A"
                    ),
                    "-" * 40,
                    "",
                ]
            )

        return [TextContent(type="text", text="\n".join(output_lines))]

    except Exception as e:
        _raise_if_sensitive(e)
        logger.error(f"Error in earnings_screener: {str(e)}")
        raise


@server.tool(structured_output=True)
def volume_surge_screener() -> List[TextContent]:
    """
    出来高急増を伴う上昇銘柄のスクリーニング（固定条件）

    固定フィルタ条件（変更不可）：
    f=cap_smallover,ind_stocksonly,sh_avgvol_o100,sh_price_o10,sh_relvol_o1.5,ta_change_u2,ta_sma200_pa&ft=4&o=-change

    - 時価総額：スモール以上 ($300M+)
    - 株式のみ：ETF除外
    - 平均出来高：100,000以上
    - 株価：$10以上
    - 相対出来高：1.5倍以上
    - 価格変動：2%以上上昇
    - 200日移動平均線上
    - 価格変動降順ソート
    - 全件取得（制限なし）

    パラメーターなし - 全ての条件は固定されています
    """
    try:
        # 固定条件で実行（パラメーターなし）
        results = finviz_screener.volume_surge_screener()

        if not results:
            return [
                TextContent(
                    type="text",
                    text="No stocks found matching the fixed volume surge criteria.",
                )
            ]

        # 固定条件の表示
        fixed_conditions = [
            "固定フィルタ条件:",
            "- 時価総額: スモール以上 ($300M+)",
            "- 株式のみ: ETF除外",
            "- 平均出来高: 100,000以上",
            "- 株価: $10以上",
            "- 相対出来高: 1.5倍以上",
            "- 価格変動: 2%以上上昇",
            "- 200日移動平均線上",
            "- 価格変動降順ソート",
            "- 全件取得（制限なし）",
        ]

        # 簡潔な出力形式（ティッカーのみ）
        output_lines = (
            [
                f"Volume Surge Screening Results ({len(results)} stocks found):",
                "=" * 60,
                "",
            ]
            + fixed_conditions
            + ["", "Detected Tickers:", "-" * 40, ""]
        )

        # ティッカーを10個ずつ1行に表示
        tickers = [stock.ticker for stock in results]
        for i in range(0, len(tickers), 10):
            line_tickers = tickers[i : i + 10]
            output_lines.append(" | ".join(line_tickers))

        return [TextContent(type="text", text="\n".join(output_lines))]

    except Exception as e:
        _raise_if_sensitive(e)
        logger.error(f"Error in volume_surge_screener: {str(e)}")
        raise


def _etf_fundamental_lines(data: Dict[str, Any]) -> List[str]:
    """Expose both selected aliases and the full export's column names."""
    lines = []
    for alias, column in (
        ("aum", "assets_under_management"),
        ("expense_ratio", "net_expense_ratio"),
        ("nav", "net_asset_value"),
        ("nav_percent", "net_asset_value_percent"),
        ("total_holdings", "total_holdings"),
    ):
        value = data.get(alias, data.get(column))
        if value is not None:
            lines.append(f"{alias}: {value}")
    return lines


@server.tool(structured_output=True)
def get_stock_fundamentals(
    ticker: str, data_fields: Optional[List[str]] = None
) -> List[TextContent]:
    """
    個別銘柄のファンダメンタルデータ取得（拡張カラム対応）

    Args:
        ticker: 銘柄ティッカー
        data_fields: 取得データフィールド（指定しない場合は全フィールド）
    """
    try:
        # Validate ticker
        if not validate_ticker(ticker):
            raise ValueError(f"Invalid ticker: {ticker}")

        # Validate data fields
        if data_fields:
            field_errors = validate_data_fields(data_fields)
            if field_errors:
                raise ValueError(f"Invalid data fields: {', '.join(field_errors)}")

        # Get fundamental data
        fundamental_data: Any = finviz_client.get_stock_fundamentals(
            ticker, data_fields
        )

        if not fundamental_data:
            return [
                TextContent(type="text", text=f"No data found for ticker: {ticker}")
            ]

        # Format output with categories
        output_lines = [f"📊 Fundamental Data for {ticker}:", "=" * 60, ""]

        if data_fields and isinstance(fundamental_data, dict):
            output_lines.extend(
                _requested_fundamental_lines(fundamental_data, data_fields)
            )
            output_lines.append(_fundamental_coverage(fundamental_data, data_fields)[0])
            return [TextContent(type="text", text="\n".join(output_lines))]

        if isinstance(fundamental_data, dict):
            output_lines.extend(_etf_fundamental_lines(fundamental_data))

        # データ取得用のヘルパー関数
        def get_data(key: str, default: Any = None) -> Any:
            if isinstance(fundamental_data, dict):
                return fundamental_data.get(key, default)
            else:
                return getattr(fundamental_data, key, default)

        # 重要な基本情報を最初に表示
        basic_info = {
            "Company": get_data("company"),  # 実際に取得されるフィールド名
            "Sector": get_data("sector"),
            "Industry": get_data("industry"),
            "Country": get_data("country"),
            "Market Cap": get_data("market_cap"),  # 実際に取得されるフィールド名
            "Price": get_data("price"),
            "Volume": get_data("volume"),
            "Avg Volume": get_data("average_volume"),  # 実際に取得されるフィールド名
        }

        output_lines.append("📋 Basic Information:")
        output_lines.append("-" * 30)
        for key, value in basic_info.items():
            if value is not None:
                if key == "Price" and isinstance(value, (int, float)):
                    output_lines.append(f"{key:15}: ${value:.2f}")
                elif key in ["Volume", "Avg Volume"] and isinstance(
                    value, (int, float)
                ):
                    output_lines.append(f"{key:15}: {value:,}")
                elif key == "Market Cap" and isinstance(value, (int, float)):
                    # 時価総額データは百万ドル単位で格納されているため、百万倍してから変換
                    actual_value = value * 1e6  # 百万ドル単位を実際の金額に変換
                    if actual_value >= 1e12:  # 1兆以上
                        output_lines.append(f"{key:15}: ${actual_value/1e12:.2f}T")
                    elif actual_value >= 1e9:  # 10億以上
                        output_lines.append(f"{key:15}: ${actual_value/1e9:.2f}B")
                    elif actual_value >= 1e6:  # 100万以上
                        output_lines.append(f"{key:15}: ${actual_value/1e6:.2f}M")
                    else:
                        output_lines.append(f"{key:15}: ${actual_value:,.0f}")
                else:
                    output_lines.append(f"{key:15}: {value}")
        output_lines.append("")

        # バリュエーション指標 - フィールド名を修正
        valuation_metrics = {
            "P/E Ratio": get_data("p_e"),  # 実際に取得されるフィールド名
            "Forward P/E": get_data("forward_p_e"),
            "PEG": get_data("peg"),
            "P/S Ratio": get_data("p_s"),
            "P/B Ratio": get_data("p_b"),
            "EPS": get_data("eps_ttm"),
            "Dividend Yield": get_data("dividend_yield"),
        }

        if any(v is not None for v in valuation_metrics.values()):
            output_lines.append("💰 Valuation Metrics:")
            output_lines.append("-" * 30)
            for key, value in valuation_metrics.items():
                if value is not None:
                    if key == "Dividend Yield" and isinstance(value, (int, float)):
                        output_lines.append(f"{key:15}: {value:.2f}%")
                    elif isinstance(value, (int, float)):
                        output_lines.append(f"{key:15}: {value:.2f}")
                    else:
                        output_lines.append(f"{key:15}: {value}")
            output_lines.append("")

        # パフォーマンス指標 - フィールド名を修正
        performance_metrics = {
            "1 Week": get_data("performance_week"),  # 実際に取得されるフィールド名
            "1 Month": get_data("performance_month"),  # 実際に取得されるフィールド名
            "3 Months": get_data("performance_quarter"),  # 実際に取得されるフィールド名
            "6 Months": get_data(
                "performance_half_year"
            ),  # 実際に取得されるフィールド名
            "YTD": get_data("performance_ytd"),
            "1 Year": get_data("performance_year"),  # 実際に取得されるフィールド名
        }

        if any(v is not None for v in performance_metrics.values()):
            output_lines.append("📈 Performance:")
            output_lines.append("-" * 30)
            for key, value in performance_metrics.items():
                if value is not None and isinstance(value, (int, float)):
                    output_lines.append(f"{key:15}: {value:+.2f}%")
            output_lines.append("")

        # 決算関連データ
        earnings_data = {
            "Earnings Date": get_data("earnings_date"),
            "EPS Surprise": get_data("eps_surprise"),
            "Revenue Surprise": get_data("revenue_surprise"),
            "EPS Growth QoQ": get_data("eps_growth_quarter_over_quarter"),
            "Sales Growth QoQ": get_data("sales_growth_quarter_over_quarter"),
        }

        if any(v is not None for v in earnings_data.values()):
            output_lines.append("📊 Earnings Data:")
            output_lines.append("-" * 30)
            for key, value in earnings_data.items():
                if value is not None:
                    if key in [
                        "EPS Surprise",
                        "Revenue Surprise",
                        "EPS Growth QoQ",
                        "Sales Growth QoQ",
                    ] and isinstance(value, (int, float)):
                        output_lines.append(f"{key:15}: {value:+.2f}%")
                    else:
                        output_lines.append(f"{key:15}: {value}")
            output_lines.append("")

        # テクニカル指標
        technical_data = {
            "RSI": get_data("relative_strength_index_14"),
            "Beta": get_data("beta"),
            "Volatility": get_data("volatility_week"),
            "Relative Volume": get_data("relative_volume"),
            "20D SMA": get_data("20_day_simple_moving_average") or get_data("sma_20"),
            "50D SMA": get_data("50_day_simple_moving_average") or get_data("sma_50"),
            "200D SMA": get_data("200_day_simple_moving_average")
            or get_data("sma_200"),
            "52W High": get_data("52_week_high"),
            "52W Low": get_data("52_week_low"),
        }

        if any(v is not None for v in technical_data.values()):
            output_lines.append("🔧 Technical Indicators:")
            output_lines.append("-" * 30)
            for key, value in technical_data.items():
                if value is not None:
                    if key in ["52W High", "52W Low"] and isinstance(
                        value, (int, float)
                    ):
                        output_lines.append(f"{key:15}: ${value:.2f}")
                    elif isinstance(value, (int, float)):
                        output_lines.append(f"{key:15}: {value:.2f}")
                    else:
                        output_lines.append(f"{key:15}: {value}")
            output_lines.append("")

        # 全フィールドの要約情報
        # fundamental_dataが辞書かオブジェクトかを判別
        if isinstance(fundamental_data, dict):
            fundamental_data_dict = fundamental_data
        else:
            fundamental_data_dict = (
                fundamental_data.to_dict()
                if hasattr(fundamental_data, "to_dict")
                else dict(fundamental_data)
            )

        output_lines.extend(
            [
                _fundamental_coverage(fundamental_data_dict, data_fields)[0],
                f"🔍 All Available Fields: {', '.join(sorted([k for k, v in fundamental_data_dict.items() if v is not None]))}",
            ]
        )

        return [TextContent(type="text", text="\n".join(output_lines))]

    except (ValueError, TypeError) as e:
        _raise_if_sensitive(e)
        logger.error(f"Validation error in get_stock_fundamentals: {str(e)}")
        raise e  # Re-raise validation errors
    except Exception as e:
        _raise_if_sensitive(e)
        logger.error(f"Error in get_stock_fundamentals: {str(e)}")
        raise


@server.tool(structured_output=True)
def get_multiple_stocks_fundamentals(
    tickers: List[str], data_fields: Optional[List[str]] = None
) -> List[TextContent]:
    """
    複数銘柄のファンダメンタルデータ一括取得（拡張カラム対応）

    Args:
        tickers: 銘柄ティッカーリスト
        data_fields: 取得データフィールド（指定しない場合は全フィールド）
    """
    try:
        if not tickers:
            raise ValueError("No tickers provided")

        # Validate all tickers
        invalid_tickers = [ticker for ticker in tickers if not validate_ticker(ticker)]
        if invalid_tickers:
            raise ValueError(f"Invalid tickers: {', '.join(invalid_tickers)}")

        # Validate data fields
        if data_fields:
            field_errors = validate_data_fields(data_fields)
            if field_errors:
                raise ValueError(f"Invalid data fields: {', '.join(field_errors)}")

        results: Any = finviz_client.get_multiple_stocks_fundamentals(
            tickers, data_fields
        )

        if not results:
            return [
                TextContent(
                    type="text", text="No data found for any of the provided tickers."
                )
            ]

        # Format output with enhanced table view
        output_lines = [f"📊 Fundamental Data for {len(results)} stocks:", "=" * 80, ""]

        # Create comparison table for key metrics
        key_metrics = [
            ("Ticker", "ticker"),
            ("Company", "company"),
            ("Sector", "sector"),
            ("Price", "price"),
            ("Market Cap", "market_cap"),  # 実際に取得されるフィールド名
            ("P/E", "p_e"),  # 実際に取得されるフィールド名
            ("Volume", "volume"),
            ("1D Perf", "change"),  # 本日のパフォーマンス
            ("1W Perf", "performance_week"),  # 実際に取得されるフィールド名
            ("EPS Surprise", "eps_surprise"),  # 実際に取得されるフィールド名
        ]

        # Selected rows retain the caller's keys. Use the corresponding CSV
        # column names for the comparison table's labels and units.
        selected = {fundamental_column_name(key): key for key in data_fields or []}
        if selected:
            key_metrics = [
                (name, key)
                for name, key in key_metrics
                if key == "ticker" or key in selected
            ]

        # Table header
        header = " | ".join([f"{name:12}" for name, _ in key_metrics])
        output_lines.append(header)
        output_lines.append("-" * len(header))

        # Helper function to get value from result (dict or object)
        def get_value(result: Any, field: str) -> Any:
            if isinstance(result, dict):
                return result.get(field)
            else:
                return getattr(result, field, None)

        # Table rows
        for result in results:
            row_values = []
            for name, field in key_metrics:
                value = get_value(result, selected.get(field, field))
                if value is not None:
                    if field == "price" and isinstance(value, (int, float)):
                        row_values.append(f"${value:.2f}".ljust(12))
                    elif field == "market_cap" and isinstance(value, (int, float)):
                        # 時価総額データは百万ドル単位で格納されているため、百万倍してから変換
                        actual_value = value * 1e6  # 百万ドル単位を実際の金額に変換
                        if actual_value >= 1e12:  # 1兆以上
                            row_values.append(f"${actual_value/1e12:.1f}T".ljust(12))
                        elif actual_value >= 1e9:  # 10億以上
                            row_values.append(f"${actual_value/1e9:.1f}B".ljust(12))
                        elif actual_value >= 1e6:  # 100万以上
                            row_values.append(f"${actual_value/1e6:.1f}M".ljust(12))
                        else:
                            row_values.append(f"${actual_value:,.0f}".ljust(12))
                    elif field in [
                        "p_e",
                        "change",
                        "performance_week",
                        "eps_surprise",
                    ] and isinstance(value, (int, float)):
                        if field in ["change", "performance_week"]:
                            row_values.append(f"{value:.2f}%".ljust(12))
                        else:
                            row_values.append(f"{value:.2f}".ljust(12))
                    elif field == "volume" and isinstance(value, (int, float)):
                        if value >= 1e6:
                            row_values.append(f"{value/1e6:.1f}M".ljust(12))
                        elif value >= 1e3:
                            row_values.append(f"{value/1e3:.1f}K".ljust(12))
                        else:
                            row_values.append(f"{value:,.0f}".ljust(12))
                    else:
                        str_value = str(value)
                        if len(str_value) > 12:
                            str_value = str_value[:9] + "..."
                        row_values.append(str_value.ljust(12))
                else:
                    row_values.append("N/A".ljust(12))

            row = " | ".join(row_values)
            output_lines.append(row)

        output_lines.append("")

        # Detailed breakdown for each stock
        output_lines.append("📋 Detailed Data:")
        output_lines.append("=" * 40)

        coverage_ratios = []
        for i, result in enumerate(results, 1):
            ticker = get_value(result, "ticker") or "Unknown"
            company = get_value(result, "company")
            output_lines.append(
                f"\n{i}. {ticker}" + (f" - {company}" if company else "")
            )
            output_lines.append("-" * 50)

            if isinstance(result, dict):
                result_dict = result
            elif hasattr(result, "to_dict"):
                result_dict = result.to_dict()
            else:
                result_dict = vars(result) if hasattr(result, "__dict__") else {}
            coverage, ratio = _fundamental_coverage(result_dict, data_fields)
            coverage_ratios.append(ratio)

            if data_fields and isinstance(result, dict):
                output_lines.extend(_requested_fundamental_lines(result, data_fields))
                output_lines.append(coverage)
                continue

            if isinstance(result, dict):
                output_lines.extend(_etf_fundamental_lines(result))

            # Categorized data
            categories = {
                "📈 Performance": [
                    ("1D", "change"),
                    ("1W", "performance_week"),
                    ("1M", "performance_month"),
                    ("3M", "performance_quarter"),
                    ("YTD", "performance_ytd"),
                ],
                "💰 Valuation": [
                    ("P/E", "p_e"),
                    ("Forward P/E", "forward_p_e"),
                    ("PEG", "peg"),
                    ("P/S", "p_s"),
                    ("P/B", "p_b"),
                ],
                "📊 Earnings": [
                    ("EPS", "eps_ttm"),
                    ("EPS Surprise", "eps_surprise"),
                    ("Revenue Surprise", "revenue_surprise"),
                    ("EPS Growth QoQ", "eps_growth_quarter_over_quarter"),
                ],
                "🔧 Technical": [
                    ("RSI", "relative_strength_index_14"),
                    ("Beta", "beta"),
                    ("Volatility", "volatility_week"),
                    ("Relative Vol", "relative_volume"),
                    ("20D SMA", "20_day_simple_moving_average"),
                    ("50D SMA", "50_day_simple_moving_average"),
                    ("200D SMA", "200_day_simple_moving_average"),
                    ("52W High", "52_week_high"),
                    ("52W Low", "52_week_low"),
                ],
            }

            for category, fields in categories.items():
                values = [
                    (name, get_value(result, field))
                    for name, field in fields
                    if get_value(result, field) is not None
                ]
                if values:
                    output_lines.append(
                        f"  {category}: "
                        + ", ".join(
                            [
                                (
                                    f"{name}={val:.2f}{'%' if 'Performance' in category or name in ['EPS Surprise', 'Revenue Surprise'] else ''}"
                                    if isinstance(val, (int, float))
                                    else f"{name}={val}"
                                )
                                for name, val in values
                            ]
                        )
                    )

            output_lines.append(f"  {coverage}")

        # Summary
        output_lines.extend(
            [
                "",
                "📊 Summary:",
                f"Total stocks processed: {len(results)}",
                f"Average data coverage: {sum(coverage_ratios)/len(coverage_ratios):.1%}",
            ]
        )

        return [TextContent(type="text", text="\n".join(output_lines))]

    except (ValueError, TypeError) as e:
        _raise_if_sensitive(e)
        logger.error(f"Validation error in get_multiple_stocks_fundamentals: {str(e)}")
        raise e  # Re-raise validation errors
    except Exception as e:
        _raise_if_sensitive(e)
        logger.error(f"Error in get_multiple_stocks_fundamentals: {str(e)}")
        raise


@server.tool(structured_output=True)
def trend_reversion_screener(
    market_cap: Optional[str] = "mid_large",
    eps_growth_qoq: Optional[float] = None,
    revenue_growth_qoq: Optional[float] = None,
    rsi_max: Optional[float] = None,
    sectors: Optional[List[str]] = None,
    exclude_sectors: Optional[List[str]] = None,
) -> List[TextContent]:
    """
    トレンド反転候補銘柄のスクリーニング

    Args:
        market_cap: 時価総額フィルタ (mid_large, large, mega)
        eps_growth_qoq: EPS成長率(QoQ) 最低値
        revenue_growth_qoq: 売上成長率(QoQ) 最低値
        rsi_max: RSI上限値
        sectors: 対象セクター
        exclude_sectors: 除外セクター
    """
    try:
        params = {
            "market_cap": market_cap,
            "eps_growth_qoq": eps_growth_qoq,
            "revenue_growth_qoq": revenue_growth_qoq,
            "rsi_max": rsi_max,
            "sectors": sectors or [],
            "exclude_sectors": exclude_sectors or [],
        }

        results = finviz_screener.trend_reversion_screener(**params)

        if not results:
            return [
                TextContent(type="text", text="No trend reversal candidates found.")
            ]

        output_lines = [
            f"Trend Reversal Screening Results ({len(results)} stocks found):",
            "=" * 60,
            "",
        ]

        for stock in results:
            output_lines.extend(
                [
                    f"Ticker: {stock.ticker}",
                    f"Company: {stock.company_name}",
                    f"Sector: {stock.sector}",
                    f"Price: ${stock.price:.2f}" if stock.price else "Price: N/A",
                    (
                        f"P/E Ratio: {stock.pe_ratio:.2f}"
                        if stock.pe_ratio
                        else "P/E Ratio: N/A"
                    ),
                    f"RSI: {stock.rsi:.2f}" if stock.rsi else "RSI: N/A",
                    (
                        f"EPS Growth: {stock.eps_qoq_growth:.2f}%"
                        if stock.eps_qoq_growth
                        else "EPS Growth: N/A"
                    ),
                    (
                        f"Revenue Growth: {stock.sales_qoq_growth:.2f}%"
                        if stock.sales_qoq_growth
                        else "Revenue Growth: N/A"
                    ),
                    "-" * 40,
                    "",
                ]
            )

        return [TextContent(type="text", text="\n".join(output_lines))]

    except Exception as e:
        _raise_if_sensitive(e)
        logger.error(f"Error in trend_reversion_screener: {str(e)}")
        raise


@server.tool(structured_output=True)
def uptrend_screener() -> List[TextContent]:
    """
    上昇トレンド銘柄のスクリーニング（固定条件）

    固定フィルタ条件：
    - 時価総額：マイクロ以上（$50M+）
    - 平均出来高：100K以上
    - 株価：10以上
    - 52週高値から30%以内
    - 4週パフォーマンス上昇
    - 20日移動平均線上
    - 200日移動平均線上
    - 50日移動平均線が200日移動平均線上
    - 株式のみ
    - EPS成長率（年次）降順ソート

    パラメーターなし - 全ての条件は固定されています
    """
    try:
        # 固定パラメーターで実行
        results = finviz_screener.uptrend_screener()

        if not results:
            return [
                TextContent(
                    type="text",
                    text="No stocks found matching the fixed uptrend criteria.",
                )
            ]

        # 固定条件の表示
        fixed_conditions = [
            "Fixed Filter Criteria:",
            "- Market Cap: Micro+ ($50M+)",
            "- Avg Volume: 100K+",
            "- Price: $10+",
            "- Within 30% of 52W high",
            "- 4W Performance: Up",
            "- Above SMA20",
            "- Above SMA200",
            "- SMA50 above SMA200",
            "- Stocks only",
            "- Sorted by EPS growth YoY desc",
        ]

        # ティッカーのみをコンパクトに表示
        tickers = [stock.ticker for stock in results]

        output_lines = (
            [f"Uptrend Screening Results ({len(results)} stocks found):", "=" * 60, ""]
            + fixed_conditions
            + ["", f"Detected Stocks ({len(tickers)} items):", "-" * 40, ""]
        )

        # ティッカーを1行に10個ずつ表示
        ticker_lines = []
        for i in range(0, len(tickers), 10):
            line_tickers = tickers[i : i + 10]
            ticker_lines.append("  " + " | ".join(line_tickers))

        output_lines.extend(ticker_lines)
        output_lines.append("")

        return [TextContent(type="text", text="\n".join(output_lines))]

    except Exception as e:
        _raise_if_sensitive(e)
        logger.error(f"Error in uptrend_screener: {str(e)}")
        raise


@server.tool(structured_output=True)
def dividend_growth_screener(
    market_cap: Optional[str] = "midover",
    min_dividend_yield: Optional[float] = 2.0,
    max_dividend_yield: Optional[float] = None,
    min_dividend_growth: Optional[float] = None,
    min_payout_ratio: Optional[float] = None,
    max_payout_ratio: Optional[float] = None,
    min_roe: Optional[float] = None,
    max_debt_equity: Optional[float] = None,
    max_pb_ratio: Optional[float] = 5.0,
    max_pe_ratio: Optional[float] = 30.0,
    eps_growth_5y_positive: Optional[bool] = True,
    eps_growth_qoq_positive: Optional[bool] = True,
    eps_growth_yoy_positive: Optional[bool] = True,
    sales_growth_5y_positive: Optional[bool] = True,
    sales_growth_qoq_positive: Optional[bool] = True,
    country: Optional[str] = "USA",
    stocks_only: Optional[bool] = True,
    sort_by: Optional[str] = "sma200",
    sort_order: Optional[str] = "asc",
    max_results: Optional[int] = 100,
) -> List[TextContent]:
    """
    配当成長銘柄のスクリーニング

    デフォルト条件（変更可能）：
    - 時価総額：ミッド以上 ($2B+)
    - 配当利回り：2%以上
    - EPS 5年成長率：プラス
    - EPS QoQ成長率：プラス
    - EPS YoY成長率：プラス
    - PBR：5以下
    - PER：30以下
    - 売上5年成長率：プラス
    - 売上QoQ成長率：プラス
    - 地域：アメリカ
    - 株式のみ
    - 200日移動平均でソート

    Args:
        market_cap: 時価総額フィルタ (デフォルト: midover)
        min_dividend_yield: 最低配当利回り (デフォルト: 2.0)
        max_dividend_yield: 最高配当利回り
        min_dividend_growth: 最低配当成長率
        min_payout_ratio: 最低配当性向
        max_payout_ratio: 最高配当性向
        min_roe: 最低ROE
        max_debt_equity: 最高負債比率
        max_pb_ratio: 最高PBR (デフォルト: 5.0)
        max_pe_ratio: 最高PER (デフォルト: 30.0)
        eps_growth_5y_positive: EPS 5年成長率プラス (デフォルト: True)
        eps_growth_qoq_positive: EPS QoQ成長率プラス (デフォルト: True)
        eps_growth_yoy_positive: EPS YoY成長率プラス (デフォルト: True)
        sales_growth_5y_positive: 売上5年成長率プラス (デフォルト: True)
        sales_growth_qoq_positive: 売上QoQ成長率プラス (デフォルト: True)
        country: 地域 (デフォルト: USA)
        stocks_only: 株式のみ (デフォルト: True)
        sort_by: ソート基準 (デフォルト: sma200)
        sort_order: ソート順序 (デフォルト: asc)
    """
    try:
        params = {
            "market_cap": market_cap,
            "min_dividend_yield": min_dividend_yield,
            "max_dividend_yield": max_dividend_yield,
            "min_dividend_growth": min_dividend_growth,
            "min_payout_ratio": min_payout_ratio,
            "max_payout_ratio": max_payout_ratio,
            "min_roe": min_roe,
            "max_debt_equity": max_debt_equity,
            "max_pb_ratio": max_pb_ratio,
            "max_pe_ratio": max_pe_ratio,
            "eps_growth_5y_positive": eps_growth_5y_positive,
            "eps_growth_qoq_positive": eps_growth_qoq_positive,
            "eps_growth_yoy_positive": eps_growth_yoy_positive,
            "sales_growth_5y_positive": sales_growth_5y_positive,
            "sales_growth_qoq_positive": sales_growth_qoq_positive,
            "country": country,
            "stocks_only": stocks_only,
            "sort_by": sort_by,
            "sort_order": sort_order,
            "max_results": max_results,
        }

        results = finviz_screener.dividend_growth_screener(**params)

        # Debug: log the first few results to check dividend_yield values
        if results:
            logger.info(
                f"Debug: First 3 results dividend yields: {[(stock.ticker, stock.dividend_yield) for stock in results[:3]]}"
            )

        if not results:
            return [TextContent(type="text", text="No dividend growth stocks found.")]

        # デフォルト条件の表示
        default_conditions = [
            "Default Criteria:",
            "- Market Cap: Mid+ ($2B+)",
            "- Dividend Yield: 2%+",
            "- EPS 5Y Growth: Positive",
            "- EPS QoQ Growth: Positive",
            "- EPS YoY Growth: Positive",
            "- P/B Ratio: ≤5",
            "- P/E Ratio: ≤30",
            "- Sales 5Y Growth: Positive",
            "- Sales QoQ Growth: Positive",
            "- Region: USA",
            "- Stocks Only",
            "- Sorted by SMA200",
        ]

        output_lines = [
            f"Dividend Growth Screening Results ({len(results)} stocks found):",
            "=" * 60,
            "",
        ]

        # デフォルト条件を表示
        output_lines.extend(default_conditions)
        output_lines.extend(["", "=" * 60, ""])

        # 結果を最大件数に制限
        limited_results = results[:max_results] if max_results else results

        for stock in limited_results:
            output_lines.extend(
                [
                    f"Ticker: {stock.ticker}",
                    f"Company: {stock.company_name}",
                    f"Sector: {stock.sector}",
                    f"Price: ${stock.price:.2f}" if stock.price else "Price: N/A",
                    (
                        f"Dividend Yield: {stock.dividend_yield:.2f}%"
                        if stock.dividend_yield is not None
                        else "Dividend Yield: N/A"
                    ),
                    (
                        f"P/E Ratio: {stock.pe_ratio:.2f}"
                        if stock.pe_ratio
                        else "P/E Ratio: N/A"
                    ),
                    (
                        f"Market Cap: {stock.market_cap}"
                        if stock.market_cap
                        else "Market Cap: N/A"
                    ),
                    "-" * 40,
                    "",
                ]
            )

        return [TextContent(type="text", text="\n".join(output_lines))]

    except Exception as e:
        _raise_if_sensitive(e)
        logger.error(f"Error in dividend_growth_screener: {str(e)}")
        raise


@server.tool(structured_output=True)
def etf_screener(
    strategy_type: Optional[str] = "long",
    asset_class: Optional[str] = "equity",
    min_aum: Optional[float] = None,
    max_expense_ratio: Optional[float] = None,
) -> List[TextContent]:
    """
    ETF戦略用スクリーニング

    Args:
        strategy_type: 戦略タイプ (long, short)
        asset_class: 資産クラス (equity, bond, commodity, currency)
        min_aum: 最低運用資産額
        max_expense_ratio: 最高経費率
    """
    try:
        params = {
            "strategy_type": strategy_type,
            "asset_class": asset_class,
            "min_aum": min_aum,
            "max_expense_ratio": max_expense_ratio,
        }

        results = finviz_screener.etf_screener(**params)

        if not results:
            return [TextContent(type="text", text="No ETFs found matching criteria.")]

        output_lines = [
            f"ETF Screening Results ({len(results)} ETFs found):",
            "=" * 60,
            "",
        ]

        for stock in results:
            output_lines.extend(
                [
                    f"Ticker: {stock.ticker}",
                    f"Name: {stock.company_name}",
                    f"Price: ${stock.price:.2f}" if stock.price else "Price: N/A",
                    f"Volume: {stock.volume:,}" if stock.volume else "Volume: N/A",
                    (
                        f"Change: {stock.price_change:.2f}%"
                        if stock.price_change
                        else "Change: N/A"
                    ),
                    "-" * 40,
                    "",
                ]
            )

        return [TextContent(type="text", text="\n".join(output_lines))]

    except Exception as e:
        _raise_if_sensitive(e)
        logger.error(f"Error in etf_screener: {str(e)}")
        raise


@server.tool(structured_output=True)
def earnings_premarket_screener() -> List[TextContent]:
    """
    寄り付き前決算発表で上昇している銘柄のスクリーニング（固定条件）

    固定フィルタ条件（変更不可）：
    f=cap_largeover,earningsdate_todaybefore,sh_avgvol_o100,sh_price_o30,ta_change_u2&ft=4&o=-change

    - 時価総額：ラージ以上（$10B+）
    - 決算発表：今日の寄り付き前
    - 平均出来高：100K以上
    - 株価：$30以上
    - 価格変動：2%以上上昇
    - 株式のみ
    - 価格変動降順ソート

    パラメーターなし - 全ての条件は固定されています
    """
    try:
        # 固定パラメーターで実行
        results = finviz_screener.earnings_premarket_screener()

        if not results:
            return [
                TextContent(
                    type="text",
                    text="No stocks found matching the fixed premarket earnings criteria.",
                )
            ]

        # 固定条件の表示
        fixed_conditions = [
            "Fixed Filter Criteria:",
            "- Market Cap: Large+ ($10B+)",
            "- Earnings: Today premarket",
            "- Avg Volume: 100K+",
            "- Price: $30+",
            "- Price Change: 2%+ up",
            "- Stocks only",
            "- Sorted by price change desc",
        ]

        # 詳細フォーマット出力を使用（固定パラメーター）
        params = {"earnings_timing": "today_before", "market_cap": "largeover"}
        formatted_output = _format_earnings_premarket_list(results, params)

        return [
            TextContent(
                type="text", text="\n".join(fixed_conditions + [""] + formatted_output)
            )
        ]

    except Exception as e:
        _raise_if_sensitive(e)
        logger.error(f"Error in earnings_premarket_screener: {str(e)}")
        raise


@server.tool(structured_output=True)
def earnings_afterhours_screener() -> List[TextContent]:
    """
    引け後決算発表で時間外取引上昇銘柄のスクリーニング（固定条件）

    固定フィルタ条件（変更不可）：
    f=ah_change_u2,cap_largeover,earningsdate_todayafter,sh_avgvol_o100,sh_price_o30&ft=4&o=-afterchange&ar=60

    - 時間外変動：2%以上上昇
    - 時価総額：ラージ以上（$10B+）
    - 決算発表：今日の引け後
    - 平均出来高：100K以上
    - 株価：$30以上
    - 株式のみ
    - 時間外変動降順ソート
    - 最大結果：60件

    パラメーターなし - 全ての条件は固定されています
    """
    try:
        # 固定パラメーターで実行
        results = finviz_screener.earnings_afterhours_screener()

        if not results:
            return [
                TextContent(
                    type="text",
                    text="No stocks found matching the fixed afterhours earnings criteria.",
                )
            ]

        # 固定条件の表示
        fixed_conditions = [
            "Fixed Filter Criteria:",
            "- After-hours Change: 2%+ up",
            "- Market Cap: Large+ ($10B+)",
            "- Earnings: Today after hours",
            "- Avg Volume: 100K+",
            "- Price: $30+",
            "- Stocks only",
            "- Sorted by after-hours change desc",
            "- Max results: 60",
        ]

        # 詳細フォーマット出力を使用（固定パラメーター）
        params = {"earnings_timing": "today_after", "market_cap": "largeover"}
        formatted_output = _format_earnings_afterhours_list(results, params)

        return [
            TextContent(
                type="text", text="\n".join(fixed_conditions + [""] + formatted_output)
            )
        ]

    except Exception as e:
        _raise_if_sensitive(e)
        logger.error(f"Error in earnings_afterhours_screener: {str(e)}")
        raise


@server.tool(structured_output=True)
def earnings_trading_screener() -> List[TextContent]:
    """
    決算トレード対象銘柄のスクリーニング（固定条件）

    固定フィルタ条件（変更不可）：
    f=cap_largeover,earningsdate_yesterdayafter|todaybefore,fa_epsrev_ep,fa_netmargin_3to,sh_avgvol_o200,sh_price_o30,ta_change_u,ta_perf_0to-4w&ft=4&o=-epssurprise&ar=60

    - 時価総額：ラージ以上 ($10B+)
    - 決算発表：昨日の引け後または今日の寄り付き前
    - EPS予想：上方修正
    - ネットマージン：3%以上
    - 平均出来高：200,000以上
    - 株価：$30以上
    - 価格変動：上昇トレンド
    - 4週パフォーマンス：0%から下落（下落後回復候補）
    - 株式のみ
    - EPSサプライズ降順ソート
    - 最大結果件数：60件

    パラメーターなし - 全ての条件は固定されています
    """
    try:
        # 固定条件で実行（パラメーターなし）
        results = finviz_screener.earnings_trading_screener()

        if not results:
            return [
                TextContent(
                    type="text",
                    text="No stocks found matching the specified earnings trading criteria.",
                )
            ]

        # 固定条件の表示
        fixed_conditions = [
            "Fixed Filter Criteria:",
            "- Market Cap: Large+ ($10B+)",
            "- Earnings: Yesterday after hours or today premarket",
            "- EPS Forecast: Upward revision",
            "- Net Margin: 3%+",
            "- Avg Volume: 200,000+",
            "- Price: $30+",
            "- Price Trend: Upward",
            "- 4W Performance: 0% to down (recovery candidate)",
            "- Stocks only",
            "- Sorted by EPS surprise desc",
            "- Max results: 60",
        ]

        # 簡潔な出力形式（ティッカーのみ）
        output_lines = (
            [
                f"Earnings Trading Screening Results ({len(results)} stocks found):",
                "=" * 60,
                "",
            ]
            + fixed_conditions
            + ["", "Detected Tickers:", "-" * 40, ""]
        )

        # ティッカーを10個ずつ1行に表示
        tickers = [stock.ticker for stock in results]
        for i in range(0, len(tickers), 10):
            line_tickers = tickers[i : i + 10]
            output_lines.append(" | ".join(line_tickers))

        return [TextContent(type="text", text="\n".join(output_lines))]

    except Exception as e:
        _raise_if_sensitive(e)
        logger.error(f"Error in earnings_trading_screener: {str(e)}")
        raise


@server.tool(structured_output=True)
def get_stock_news(
    tickers: Union[str, List[str]], days_back: int = 7, news_type: Optional[str] = "all"
) -> List[TextContent]:
    """
    銘柄関連ニュースの取得

    Args:
        tickers: 銘柄ティッカー（単一文字列、カンマ区切り文字列、またはリスト）
        days_back: 過去何日分のニュース
        news_type: ニュースタイプ (all, earnings, analyst, insider, general)
    """
    try:
        from .utils.validators import parse_tickers, validate_tickers

        # Validate tickers
        if not validate_tickers(tickers):
            raise ValueError(f"Invalid tickers: {tickers}")

        # Validate days_back
        if days_back <= 0:
            raise ValueError(f"Invalid days_back: {days_back}")

        # Parse tickers for display
        ticker_list = parse_tickers(tickers)
        ticker_display = ", ".join(ticker_list)

        # Get news data
        news_list = finviz_news.get_stock_news(
            tickers, days_back or 7, news_type or "all"
        )

        if not news_list:
            return [
                TextContent(
                    type="text",
                    text=f"No news found for {ticker_display} in the last {days_back} days.",
                )
            ]

        # Format output
        if len(ticker_list) == 1:
            header = f"News for {ticker_display} (last {days_back} days):"
        else:
            header = f"News for {ticker_display} (last {days_back} days):"

        output_lines = [header, "=" * 50, ""]

        for news in news_list:
            output_lines.extend(
                [
                    f"📰 {news.title}",
                    f"🏢 Source: {news.source}",
                    f"📅 Date: {news.date.strftime('%Y-%m-%d %H:%M')}",
                    f"🏷️ Category: {news.category}",
                    f"🔗 URL: {news.url}",
                    "-" * 40,
                    "",
                ]
            )

        return [TextContent(type="text", text="\n".join(output_lines))]

    except (ValueError, TypeError) as e:
        _raise_if_sensitive(e)
        logger.error(f"Validation error in get_stock_news: {str(e)}")
        raise e  # Re-raise validation errors
    except Exception as e:
        _raise_if_sensitive(e)
        logger.error(f"Error in get_stock_news: {str(e)}")
        raise


@server.tool(structured_output=True)
def get_market_news(days_back: int = 3, max_items: int = 20) -> List[TextContent]:
    """
    市場全体のニュースを取得

    Args:
        days_back: 過去何日分のニュース
        max_items: 最大取得件数
    """
    try:
        # Get market news
        news_list = finviz_news.get_market_news(days_back or 3, max_items or 20)

        if not news_list:
            return [
                TextContent(
                    type="text",
                    text=f"No market news found in the last {days_back} days.",
                )
            ]

        # Format output
        output_lines = [f"Market News (last {days_back} days):", "=" * 50, ""]

        for news in news_list:
            output_lines.extend(
                [
                    f"📰 {news.title}",
                    f"🏢 Source: {news.source}",
                    f"📅 Date: {news.date.strftime('%Y-%m-%d %H:%M')}",
                    f"🏷️ Category: {news.category}",
                    f"🔗 URL: {news.url}",
                    "-" * 30,
                    "",
                ]
            )

        return [TextContent(type="text", text="\n".join(output_lines))]

    except Exception as e:
        _raise_if_sensitive(e)
        logger.error(f"Error in get_market_news: {str(e)}")
        raise


@server.tool(structured_output=True)
def get_sector_news(
    sector: str, days_back: int = 5, max_items: int = 15
) -> List[TextContent]:
    """
    特定セクターのニュースを取得

    Args:
        sector: セクター名
        days_back: 過去何日分のニュース
        max_items: 最大取得件数
    """
    try:
        # Get sector news
        news_list = finviz_news.get_sector_news(sector, days_back or 5, max_items or 15)

        if not news_list:
            return [
                TextContent(
                    type="text",
                    text=f"No news found for {sector} sector in the last {days_back} days.",
                )
            ]

        # Format output
        output_lines = [f"{sector} Sector News (last {days_back} days):", "=" * 50, ""]

        for news in news_list:
            output_lines.extend(
                [
                    f"📰 {news.title}",
                    f"🏢 Source: {news.source}",
                    f"📅 Date: {news.date.strftime('%Y-%m-%d %H:%M')}",
                    f"🏷️ Category: {news.category}",
                    f"🔗 URL: {news.url}",
                    "-" * 30,
                    "",
                ]
            )

        return [TextContent(type="text", text="\n".join(output_lines))]

    except Exception as e:
        _raise_if_sensitive(e)
        logger.error(f"Error in get_sector_news: {str(e)}")
        raise


@server.tool(structured_output=True)
def get_sector_performance(sectors: Optional[List[str]] = None) -> List[TextContent]:
    """
    セクター別パフォーマンス分析

    Args:
        sectors: 対象セクター
    """
    try:
        # Get sector performance data
        sector_data = finviz_sector.get_sector_performance(sectors=sectors)

        if not sector_data:
            return [TextContent(type="text", text="No sector performance data found.")]

        # Format output
        output_lines = ["Sector Performance Analysis:", "=" * 60, ""]

        # ヘッダー行を実際のカラムデータに合わせて調整
        output_lines.extend(
            [
                f"{'Sector':<30} {'Market Cap':<15} {'P/E':<8} {'Div Yield':<10} {'Change':<8} {'Stocks':<6}",
                "-" * 75,
            ]
        )

        # データ行
        for sector in sector_data:
            output_lines.append(
                f"{sector.get('name', 'N/A'):<30} "
                f"{sector.get('market_cap', 'N/A'):<15} "
                f"{sector.get('pe_ratio', 'N/A'):<8} "
                f"{sector.get('dividend_yield', 'N/A'):<10} "
                f"{sector.get('change', 'N/A'):<8} "
                f"{sector.get('stocks', 'N/A'):<6}"
            )

        return [TextContent(type="text", text="\n".join(output_lines))]

    except Exception as e:
        _raise_if_sensitive(e)
        logger.error(f"Error in get_sector_performance: {str(e)}")
        raise


@server.tool(structured_output=True)
def get_industry_performance(
    industries: Optional[List[str]] = None,
) -> List[TextContent]:
    """
    業界別パフォーマンス分析

    Args:
        industries: 対象業界
    """
    try:
        # Get industry performance data
        industry_data = finviz_sector.get_industry_performance(industries)

        if not industry_data:
            return [
                TextContent(type="text", text="No industry performance data found.")
            ]

        # Format output
        output_lines = ["Industry Performance Analysis:", "=" * 60, ""]

        # ヘッダー行
        output_lines.extend(
            [
                f"{'Industry':<40} {'Market Cap':<15} {'P/E':<8} {'Change':<8} {'Stocks':<6}",
                "-" * 80,
            ]
        )

        # データ行
        for industry in industry_data:
            output_lines.append(
                f"{industry.get('industry', 'N/A'):<40} "
                f"{industry.get('market_cap', 'N/A'):<15} "
                f"{industry.get('pe_ratio', 'N/A'):<8} "
                f"{industry.get('change', 'N/A'):<8} "
                f"{industry.get('stocks', 'N/A'):<6}"
            )

        return [TextContent(type="text", text="\n".join(output_lines))]

    except Exception as e:
        _raise_if_sensitive(e)
        logger.error(f"Error in get_industry_performance: {str(e)}")
        raise


@server.tool(structured_output=True)
def get_country_performance(countries: Optional[List[str]] = None) -> List[TextContent]:
    """
    国別市場パフォーマンス分析

    Args:
        countries: 対象国
    """
    try:
        # Get country performance data
        country_data = finviz_sector.get_country_performance(countries)

        if not country_data:
            return [TextContent(type="text", text="No country performance data found.")]

        # Format output
        output_lines = ["Country Performance Analysis:", "=" * 60, ""]

        # ヘッダー行
        output_lines.extend(
            [
                f"{'Country':<30} {'Market Cap':<15} {'P/E':<8} {'Change':<8} {'Stocks':<6}",
                "-" * 70,
            ]
        )

        # データ行
        for country in country_data:
            output_lines.append(
                f"{country.get('country', 'N/A'):<30} "
                f"{country.get('market_cap', 'N/A'):<15} "
                f"{country.get('pe_ratio', 'N/A'):<8} "
                f"{country.get('change', 'N/A'):<8} "
                f"{country.get('stocks', 'N/A'):<6}"
            )

        return [TextContent(type="text", text="\n".join(output_lines))]

    except Exception as e:
        _raise_if_sensitive(e)
        logger.error(f"Error in get_country_performance: {str(e)}")
        raise


@server.tool(structured_output=True)
def get_sector_specific_industry_performance(sector: str) -> List[TextContent]:
    """
    特定セクター内の業界別パフォーマンス分析

    利用可能なセクター:
    - basicmaterials (Basic Materials)
    - communicationservices (Communication Services)
    - consumercyclical (Consumer Cyclical)
    - consumerdefensive (Consumer Defensive)
    - energy (Energy)
    - financial (Financial)
    - healthcare (Healthcare)
    - industrials (Industrials)
    - realestate (Real Estate)
    - technology (Technology)
    - utilities (Utilities)

    Args:
        sector: セクター名 (上記のセクター名から選択)
        timeframe: 分析期間 (1d, 1w, 1m, 3m, 6m, 1y)
    """
    try:
        # Get sector-specific industry performance data
        industry_data = finviz_sector.get_sector_specific_industry_performance(sector)

        if not industry_data:
            return [
                TextContent(
                    type="text",
                    text=f"No industry performance data found for {sector} sector.",
                )
            ]

        # Format output
        sector_display = sector.replace("_", " ").title()
        output_lines = [
            f"{sector_display} Sector - Industry Performance Analysis:",
            "=" * 70,
            "",
        ]

        # ヘッダー行
        output_lines.extend(
            [
                f"{'Industry':<45} {'Market Cap':<15} {'P/E':<8} {'Change':<8} {'Stocks':<6}",
                "-" * 85,
            ]
        )

        # データ行
        for industry in industry_data:
            output_lines.append(
                f"{industry.get('industry', 'N/A'):<45} "
                f"{industry.get('market_cap', 'N/A'):<15} "
                f"{industry.get('pe_ratio', 'N/A'):<8} "
                f"{industry.get('change', 'N/A'):<8} "
                f"{industry.get('stocks', 'N/A'):<6}"
            )

        return [TextContent(type="text", text="\n".join(output_lines))]

    except Exception as e:
        _raise_if_sensitive(e)
        logger.error(f"Error in get_sector_specific_industry_performance: {str(e)}")
        raise


@server.tool(structured_output=True)
def get_capitalization_performance() -> List[TextContent]:
    """
    時価総額別パフォーマンス分析
    """
    try:
        # Get capitalization performance data
        cap_data = finviz_sector.get_capitalization_performance()

        if not cap_data:
            return [
                TextContent(
                    type="text", text="No capitalization performance data found."
                )
            ]

        # Format output
        output_lines = ["Capitalization Performance Analysis:", "=" * 70, ""]

        # ヘッダー行
        output_lines.extend(
            [
                f"{'Capitalization':<30} {'Market Cap':<15} {'P/E':<8} {'Change':<8} {'Stocks':<6}",
                "-" * 70,
            ]
        )

        # データ行
        for cap in cap_data:
            output_lines.append(
                f"{cap.get('capitalization', 'N/A'):<30} "
                f"{cap.get('market_cap', 'N/A'):<15} "
                f"{cap.get('pe_ratio', 'N/A'):<8} "
                f"{cap.get('change', 'N/A'):<8} "
                f"{cap.get('stocks', 'N/A'):<6}"
            )

        return [TextContent(type="text", text="\n".join(output_lines))]

    except Exception as e:
        _raise_if_sensitive(e)
        logger.error(f"Error in get_capitalization_performance: {str(e)}")
        raise


@server.tool(structured_output=True)
def get_market_overview() -> List[TextContent]:
    """
    市場全体の概要を取得（実際のデータ）
    """
    try:
        import pandas as pd

        logger.info("Retrieving real market overview data...")

        # 主要ETFのティッカー（ユーザーが提供したデータと一致）
        major_etfs = ["SPY", "QQQ", "DIA", "IWM", "TLT", "GLD"]

        # 1. 主要ETFの実データを一括取得（Finvizの実フィールド名使用）
        logger.info("Fetching major ETF data using Finviz bulk API...")
        try:
            # 実際のFinvizレスポンスフィールドに対応
            etf_data_bulk: List[Any] = finviz_client.get_multiple_stocks_fundamentals(
                major_etfs,
                data_fields=[
                    "ticker",
                    "company",
                    "price",
                    "change",
                    "volume",
                    "market_cap",
                ],
            )
            logger.info(f"Successfully retrieved data for {len(etf_data_bulk)} ETFs")
        except FinvizError:
            raise
        except Exception as e:
            logger.warning(f"Bulk API failed: {e}, trying individual requests...")
            # フォールバック：個別取得
            etf_data_bulk = []
            for ticker in major_etfs:
                try:
                    data = finviz_client.get_stock_fundamentals(
                        ticker,
                        data_fields=[
                            "ticker",
                            "company",
                            "price",
                            "change",
                            "volume",
                            "market_cap",
                        ],
                    )
                    etf_data_bulk.append(data)
                except FinvizError:
                    raise
                except Exception as etf_error:
                    logger.warning(f"Failed to get data for {ticker}: {etf_error}")
                    etf_data_bulk.append({"ticker": ticker, "error": str(etf_error)})

        # 2. 市場統計を並列取得
        logger.info("Calculating market statistics...")

        # 出来高急増銘柄数を取得
        try:
            volume_surge_results = finviz_screener.volume_surge_screener()
            volume_surge_count = (
                len(volume_surge_results) if volume_surge_results else 0
            )
            # 統計計算
            if volume_surge_results:
                avg_rel_vol = sum(
                    [
                        getattr(stock, "relative_volume", 0)
                        for stock in volume_surge_results
                        if hasattr(stock, "relative_volume") and stock.relative_volume
                    ]
                ) / len(volume_surge_results)
                avg_change = sum(
                    [
                        getattr(stock, "price_change", 0)
                        for stock in volume_surge_results
                        if hasattr(stock, "price_change") and stock.price_change
                    ]
                ) / len(volume_surge_results)
            else:
                avg_rel_vol = 0
                avg_change = 0
        except FinvizError:
            raise
        except Exception as e:
            logger.warning(f"Volume surge calculation failed: {e}")
            volume_surge_count = 0
            avg_rel_vol = 0
            avg_change = 0

        # 上昇トレンド銘柄数を取得
        try:
            uptrend_results = finviz_screener.uptrend_screener()
            uptrend_count = len(uptrend_results) if uptrend_results else 0
            # セクター分析
            if uptrend_results:
                sectors_count: Dict[str, int] = {}
                for stock in uptrend_results:
                    sector = getattr(stock, "sector", None)
                    if sector:
                        sectors_count[sector] = sectors_count.get(sector, 0) + 1
                top_sectors = dict(
                    sorted(sectors_count.items(), key=lambda x: x[1], reverse=True)[:3]
                )
            else:
                top_sectors = {}
        except FinvizError:
            raise
        except Exception as e:
            logger.warning(f"Uptrend calculation failed: {e}")
            uptrend_count = 0
            top_sectors = {}

        # 決算関連統計
        try:
            earnings_results = finviz_screener.earnings_screener(
                earnings_date="this_week"
            )
            earnings_count = len(earnings_results) if earnings_results else 0
        except FinvizError:
            raise
        except Exception as e:
            logger.warning(f"Earnings calculation failed: {e}")
            earnings_count = 0

        # ETF名称マッピング（実際のFinvizと一致）
        etf_names = {
            "SPY": "SPDR S&P 500 ETF Trust",
            "QQQ": "Invesco QQQ Trust Series 1",
            "DIA": "SPDR Dow Jones Industrial Average ETF",
            "IWM": "iShares Russell 2000 ETF",
            "TLT": "iShares 20+ Year Treasury Bond ETF",
            "GLD": "SPDR Gold Shares ETF",
        }

        # 出力フォーマット
        output_lines = [
            "🏛️ リアルタイム市場概要",
            "=" * 70,
            f"📅 データ取得時刻: {pd.Timestamp.now().strftime('%Y-%m-%d %H:%M:%S')}",
            "📊 データソース: Finviz.com (Live Data)",
            "",
            "📈 主要ETF価格データ:",
            "-" * 50,
        ]

        # ETFデータを辞書に変換（ティッカーをキーとして）
        etf_data_dict = {}

        # 一括取得データをティッカーベースの辞書に変換
        if isinstance(etf_data_bulk, list):
            for data_item in etf_data_bulk:
                if isinstance(data_item, dict):
                    ticker_key = data_item.get("ticker")
                    if ticker_key:
                        etf_data_dict[ticker_key] = data_item
                else:
                    # オブジェクト形式の場合
                    if hasattr(data_item, "ticker"):
                        ticker_key = getattr(data_item, "ticker")
                        if ticker_key:
                            etf_data_dict[ticker_key] = {
                                "ticker": getattr(data_item, "ticker", ""),
                                "company": getattr(data_item, "company", ""),
                                "price": getattr(data_item, "price", None),
                                "change": getattr(data_item, "change", None),
                                "volume": getattr(data_item, "volume", None),
                                "market_cap": getattr(data_item, "market_cap", None),
                            }

        logger.info(f"Converted {len(etf_data_dict)} ETF records to dictionary")

        # ETFデータの表示（ティッカーベースで検索）
        for ticker in major_etfs:
            try:
                # 辞書からティッカーに対応するデータを取得
                etf_data = etf_data_dict.get(ticker)

                if etf_data and not etf_data.get("error"):
                    etf_record = etf_data
                    name = etf_names.get(ticker, ticker)

                    # データの安全な取得
                    def get_safe_data(key: str, default: Any = "N/A") -> Any:
                        value = etf_record.get(key, default)
                        return value if value is not None else default

                    price = get_safe_data("price")
                    change = get_safe_data("change")
                    volume = get_safe_data("volume")
                    market_cap = get_safe_data("market_cap")

                    # フォーマット処理
                    if isinstance(price, (int, float)):
                        price_str = f"${price:.2f}"
                    else:
                        price_str = str(price)

                    # 変動率の処理（Finvizからそのまま使用）
                    if isinstance(change, str) and "%" in change:
                        change_str = change  # 既に%付きの場合
                    elif isinstance(change, (int, float)):
                        change_str = f"{change:+.2f}%"
                    else:
                        change_str = str(change)

                    # 出来高のフォーマット
                    if isinstance(volume, (int, float)):
                        volume_str = f"{int(volume):,}"
                    else:
                        volume_str = str(volume)

                    # 時価総額のフォーマット
                    market_cap_str = str(market_cap) if market_cap != "N/A" else "N/A"

                    # 変動方向の絵文字
                    trend_emoji = (
                        "📈"
                        if change_str.startswith("+")
                        else "📉" if change_str.startswith("-") else "📊"
                    )

                    output_lines.extend(
                        [
                            f"🔹 {ticker} ({name})",
                            f"   💰 価格: {price_str}  {trend_emoji} 変動: {change_str}",
                            f"   📦 出来高: {volume_str}  💼 時価総額: {market_cap_str}",
                            "",
                        ]
                    )
                else:
                    # データが取得できない場合、個別取得を試行
                    logger.warning(
                        f"No data found for {ticker} in bulk result, trying individual fetch..."
                    )
                    try:
                        individual_data = finviz_client.get_stock_fundamentals(
                            ticker,
                            data_fields=[
                                "ticker",
                                "company",
                                "price",
                                "change",
                                "volume",
                                "market_cap",
                            ],
                        )
                        if individual_data:
                            # 個別取得データの処理
                            if hasattr(individual_data, "ticker"):
                                etf_data = {
                                    "ticker": getattr(
                                        individual_data, "ticker", ticker
                                    ),
                                    "company": getattr(individual_data, "company", ""),
                                    "price": getattr(individual_data, "price", None),
                                    "change": getattr(individual_data, "change", None),
                                    "volume": getattr(individual_data, "volume", None),
                                    "market_cap": getattr(
                                        individual_data, "market_cap", None
                                    ),
                                }
                                logger.info(
                                    f"Successfully retrieved individual data for {ticker}"
                                )
                            else:
                                etf_data = individual_data
                        else:
                            etf_data = None
                    except FinvizError:
                        raise
                    except Exception as individual_error:
                        logger.warning(
                            f"Individual fetch also failed for {ticker}: {individual_error}"
                        )
                        etf_data = None

                    # 個別取得が成功した場合、データを表示
                    if etf_data and not etf_data.get("error"):
                        name = etf_names.get(ticker, ticker)

                        # データの安全な取得（個別取得版）
                        def get_safe_data_individual(
                            key: str, default: Any = "N/A"
                        ) -> Any:
                            value = etf_data.get(key, default)
                            return value if value is not None else default

                        price = get_safe_data_individual("price")
                        change = get_safe_data_individual("change")
                        volume = get_safe_data_individual("volume")
                        market_cap = get_safe_data_individual("market_cap")

                        # フォーマット処理
                        if isinstance(price, (int, float)):
                            price_str = f"${price:.2f}"
                        else:
                            price_str = str(price)

                        # 変動率の処理
                        if isinstance(change, str) and "%" in change:
                            change_str = change
                        elif isinstance(change, (int, float)):
                            change_str = f"{change:+.2f}%"
                        else:
                            change_str = str(change)

                        # 出来高のフォーマット
                        if isinstance(volume, (int, float)):
                            volume_str = f"{int(volume):,}"
                        else:
                            volume_str = str(volume)

                        # 時価総額のフォーマット
                        market_cap_str = (
                            str(market_cap) if market_cap != "N/A" else "N/A"
                        )

                        # 変動方向の絵文字
                        trend_emoji = (
                            "📈"
                            if change_str.startswith("+")
                            else "📉" if change_str.startswith("-") else "📊"
                        )

                        output_lines.extend(
                            [
                                f"🔹 {ticker} ({name}) [個別取得]",
                                f"   💰 価格: {price_str}  {trend_emoji} 変動: {change_str}",
                                f"   📦 出来高: {volume_str}  💼 時価総額: {market_cap_str}",
                                "",
                            ]
                        )
                    else:
                        # 全ての取得方法が失敗した場合
                        name = etf_names.get(ticker, ticker)
                        error_msg = (
                            sanitize_diagnostics(
                                etf_data.get("error", "データなし"),
                                _known_finviz_secrets(),
                            )
                            if etf_data
                            else "データなし"
                        )
                        output_lines.extend(
                            [
                                f"🔹 {ticker} ({name})",
                                f"   ⚠️ Data fetch error: {error_msg}",
                                "",
                            ]
                        )

            except FinvizError:
                raise
            except Exception as e:
                logger.warning(f"Failed to process data for {ticker}: {e}")
                output_lines.extend(
                    [
                        f"🔹 {ticker} ({etf_names.get(ticker, ticker)})",
                        f"   ⚠️ Data processing error: {_safe_error_text(e)[:30]}...",
                        "",
                    ]
                )

        # 市場統計の表示
        output_lines.extend(
            [
                "📊 市場活動統計:",
                "-" * 50,
                f"🔥 出来高急増銘柄数: {volume_surge_count}銘柄",
                f"📈 上昇トレンド銘柄数: {uptrend_count}銘柄",
                f"📋 今週決算発表予定: {earnings_count}銘柄",
                "",
            ]
        )

        # 出来高急増銘柄の詳細統計
        if volume_surge_count > 0:
            output_lines.extend(
                [
                    "🔥 出来高急増銘柄詳細:",
                    f"   📊 平均相対出来高: {avg_rel_vol:.1f}x",
                    f"   📈 平均価格変動: +{avg_change:.1f}%",
                    "",
                ]
            )

        # 上昇トレンド主要セクター
        if top_sectors:
            output_lines.extend(
                [
                    "📈 上昇トレンド主要セクター:",
                ]
            )
            for sector, count in top_sectors.items():
                output_lines.append(f"   🏢 {sector}: {count}銘柄")
            output_lines.append("")

        output_lines.extend(
            [
                "=" * 70,
                "💡 詳細分析には以下の機能をご利用ください:",
                "🔍 get_stock_fundamentals - 個別銘柄詳細データ",
                "🔥 volume_surge_screener - 出来高急増銘柄詳細",
                "📈 uptrend_screener - 上昇トレンド銘柄詳細",
                "🏢 get_sector_performance - セクター別パフォーマンス分析",
                "",
                "🌐 データソース: Finviz Elite (https://elite.finviz.com/)",
                f"⏰ 最終更新: {pd.Timestamp.now().strftime('%H:%M:%S')}",
            ]
        )

        return [TextContent(type="text", text="\n".join(output_lines))]

    except Exception as e:
        _raise_if_sensitive(e)
        logger.error(f"Error in get_market_overview: {str(e)}")
        raise


@server.tool(structured_output=True)
def get_relative_volume_stocks(
    min_relative_volume: Any,
    min_price: Optional[Union[int, float, str]] = None,
    sectors: Optional[List[str]] = None,
    max_results: int = 50,
) -> List[TextContent]:
    """
    相対出来高異常銘柄の検出

    Args:
        min_relative_volume: 最低相対出来高
        min_price: 最低株価
        sectors: 対象セクター
        max_results: 最大取得件数
    """
    try:
        # Build screening parameters
        params = {  # noqa: F841
            "min_relative_volume": min_relative_volume,
            "min_price": min_price,
            "sectors": sectors or [],
            "max_results": max_results or 50,
        }

        # Use volume surge screener as the base
        results = finviz_screener.screen_stocks(
            {
                "relative_volume_min": min_relative_volume,
                "price_min": min_price,
                "sectors": sectors or [],
            }
        )

        # Sort by relative volume
        results.sort(key=lambda x: x.relative_volume or 0, reverse=True)
        results = results[: max_results or 50]

        if not results:
            return [
                TextContent(
                    type="text",
                    text=f"No stocks found with relative volume >= {min_relative_volume}x.",
                )
            ]

        # Format output
        output_lines = [
            f"High Relative Volume Stocks (>= {min_relative_volume}x):",
            "=" * 60,
            "",
        ]

        # ヘッダー行
        output_lines.extend(
            [
                f"{'Ticker':<8} {'Company':<25} {'Price':<8} {'Change%':<8} {'Volume':<12} {'Rel Vol':<8}",
                "-" * 70,
            ]
        )

        # データ行
        for stock in results:
            company_short = (
                (stock.company_name[:22] + "...")
                if stock.company_name and len(stock.company_name) > 25
                else (stock.company_name or "N/A")
            )
            price_str = f"${stock.price:.2f}" if stock.price is not None else "N/A"
            change_str = (
                f"{stock.price_change:.2f}%"
                if stock.price_change is not None
                else "N/A"
            )
            volume_str = f"{stock.volume:,}" if stock.volume is not None else "N/A"
            rel_volume_str = (
                f"{stock.relative_volume:.2f}x"
                if stock.relative_volume is not None
                else "N/A"
            )

            output_lines.append(
                f"{stock.ticker:<8} "
                f"{company_short:<25} "
                f"{price_str:<8} "
                f"{change_str:<8} "
                f"{volume_str:<12} "
                f"{rel_volume_str:<8}"
            )

        output_lines.extend(
            ["", f"Found {len(results)} stocks with unusual volume activity."]
        )

        return [TextContent(type="text", text="\n".join(output_lines))]

    except Exception as e:
        _raise_if_sensitive(e)
        logger.error(f"Error in get_relative_volume_stocks: {str(e)}")
        raise


@server.tool(structured_output=True)
def technical_analysis_screener(
    rsi_min: Optional[Union[int, float, str]] = None,
    rsi_max: Optional[Union[int, float, str]] = None,
    price_vs_sma20: Optional[str] = None,
    price_vs_sma50: Optional[str] = None,
    price_vs_sma200: Optional[str] = None,
    min_price: Optional[Union[int, float, str]] = None,
    min_volume: Optional[Union[int, float]] = None,
    sectors: Optional[List[str]] = None,
    max_results: int = 50,
) -> List[TextContent]:
    """
    テクニカル分析ベースのスクリーニング

    Args:
        rsi_min: RSI最低値
        rsi_max: RSI最高値
        price_vs_sma20: 20日移動平均との関係 (above, below)
        price_vs_sma50: 50日移動平均との関係 (above, below)
        price_vs_sma200: 200日移動平均との関係 (above, below)
        min_price: 最低株価
        min_volume: 最低出来高
        sectors: 対象セクター
        max_results: 最大取得件数
    """
    try:
        # Build screening parameters
        filters: Dict[str, Any] = {}

        if rsi_min is not None:
            filters["rsi_min"] = rsi_min
        if rsi_max is not None:
            filters["rsi_max"] = rsi_max
        if price_vs_sma20 == "above":
            filters["sma20_above"] = True
        elif price_vs_sma20 == "below":
            filters["sma20_below"] = True
        if price_vs_sma50 == "above":
            filters["sma50_above"] = True
        elif price_vs_sma50 == "below":
            filters["sma50_below"] = True
        if price_vs_sma200 == "above":
            filters["sma200_above"] = True
        elif price_vs_sma200 == "below":
            filters["sma200_below"] = True
        if min_price is not None:
            filters["price_min"] = min_price
        if min_volume is not None:
            filters["volume_min"] = min_volume
        if sectors:
            filters["sectors"] = sectors

        results = finviz_screener.screen_stocks(filters)
        results = results[: max_results or 50]

        if not results:
            return [
                TextContent(
                    type="text", text="No stocks found matching technical criteria."
                )
            ]

        # Format output
        criteria_text = []
        if rsi_min is not None and rsi_max is not None:
            criteria_text.append(f"RSI: {rsi_min}-{rsi_max}")
        elif rsi_min is not None:
            criteria_text.append(f"RSI >= {rsi_min}")
        elif rsi_max is not None:
            criteria_text.append(f"RSI <= {rsi_max}")

        if price_vs_sma20:
            criteria_text.append(f"Price {price_vs_sma20} SMA20")
        if price_vs_sma50:
            criteria_text.append(f"Price {price_vs_sma50} SMA50")
        if price_vs_sma200:
            criteria_text.append(f"Price {price_vs_sma200} SMA200")

        output_lines = [
            "Technical Analysis Screening Results:",
            f"Criteria: {', '.join(criteria_text) if criteria_text else 'All stocks'}",
            "=" * 60,
            "",
        ]

        for stock in results:
            output_lines.extend(
                [
                    f"Ticker: {stock.ticker}",
                    f"Company: {stock.company_name}",
                    f"Sector: {stock.sector}",
                    f"Price: ${stock.price:.2f}" if stock.price else "Price: N/A",
                    f"RSI: {stock.rsi:.2f}" if stock.rsi else "RSI: N/A",
                    f"SMA 20: ${stock.sma_20:.2f}" if stock.sma_20 else "SMA 20: N/A",
                    f"SMA 50: ${stock.sma_50:.2f}" if stock.sma_50 else "SMA 50: N/A",
                    (
                        f"SMA 200: ${stock.sma_200:.2f}"
                        if stock.sma_200
                        else "SMA 200: N/A"
                    ),
                    f"Volume: {stock.volume:,}" if stock.volume else "Volume: N/A",
                    "-" * 40,
                    "",
                ]
            )

        return [TextContent(type="text", text="\n".join(output_lines))]

    except Exception as e:
        _raise_if_sensitive(e)
        logger.error(f"Error in technical_analysis_screener: {str(e)}")
        raise


def cli_main() -> None:
    """CLI entry point - supports stdio (default) and sse transport for Docker.

    The HTTP/SSE bind defaults to ``127.0.0.1`` (loopback). Override with
    ``MCP_HOST=0.0.0.0`` only when you need the server reachable from
    outside the host (e.g. inside a Docker container with host port
    mapping). See README and Finding #6 in reviews/REVIEW_TRACKING.md.
    """
    transport = os.getenv("MCP_TRANSPORT", "stdio")

    if transport in ("sse", "streamable-http"):
        host = os.getenv("MCP_HOST", "127.0.0.1")
        port = int(os.getenv("MCP_PORT", "8000"))
        if host == "0.0.0.0":  # noqa: S104 - intentional opt-in pattern
            logger.warning(
                "MCP_HOST=0.0.0.0 binds the server to all network "
                "interfaces. For local-only access, use MCP_HOST=127.0.0.1 "
                "(the new default). If you are running in Docker and need "
                "host-side access, keep MCP_HOST=0.0.0.0 inside the "
                "container and restrict exposure via host port mapping "
                "(e.g. -p 127.0.0.1:8000:8000). Only loopback Host headers "
                "are allowed by default; set MCP_ALLOWED_HOSTS and "
                "MCP_ALLOWED_ORIGINS for external hostnames."
            )
        if host not in ("127.0.0.1", "localhost", "::1") and not os.getenv(
            "MCP_ALLOWED_HOSTS"
        ):
            logger.warning(
                "Non-loopback HTTP/SSE binding requires MCP_ALLOWED_HOSTS "
                "(and usually MCP_ALLOWED_ORIGINS) for non-local hostnames."
            )
        logger.info(f"Starting MCP server with {transport} transport on {host}:{port}")
        security = build_transport_security_settings(host, port)
        if transport == "sse":
            server.run(
                transport="sse",
                host=host,
                port=port,
                transport_security=security,
            )
        else:
            server.run(
                transport="streamable-http",
                host=host,
                port=port,
                transport_security=security,
            )
    else:
        server.run(transport="stdio")


@server.tool(structured_output=True)
def earnings_winners_screener(
    earnings_period: Optional[str] = "this_week",
    market_cap: Optional[str] = "smallover",
    min_price: Optional[Union[int, float, str]] = 10.0,
    min_avg_volume: Optional[str] = "o500",
    min_eps_growth_qoq: Optional[float] = 10.0,
    min_eps_revision: Optional[float] = 5.0,
    min_sales_growth_qoq: Optional[float] = 5.0,
    min_weekly_performance: Optional[str] = "5to-1w",
    sma200_filter: Optional[bool] = True,
    target_sectors: Optional[List[str]] = None,
    max_results: int = 50,
    sort_by: Optional[str] = "performance_1w",
    sort_order: Optional[str] = "desc",
) -> List[TextContent]:
    """
    決算勝ち組銘柄のスクリーニング - 週間パフォーマンス、EPSサプライズ、売上サプライズを含む詳細一覧

    Finviz URLと同一の条件・データで決算後に上昇した銘柄を検索し、表形式で詳細データを表示します。
    取得データには以下が含まれます：
    - 週間パフォーマンス（Performance Week）
    - EPSサプライズ（EPS Surprise）
    - 売上サプライズ（Revenue Surprise）
    - EPS前四半期比成長率（EPS QoQ Growth）
    - 売上前四半期比成長率（Sales QoQ Growth）
    - 基本的な株価・出来高データ

    Args:
        earnings_period: 決算発表期間 ('this_week', 'yesterday', 'today', 'custom')
        market_cap: 時価総額フィルタ ('small', 'mid', 'large', 'mega', 'smallover')
        min_price: 最低株価 (デフォルト: $10)
        min_avg_volume: 最低平均出来高 (数値または文字列形式、デフォルト: "o500" = 500,000以上)
        min_eps_growth_qoq: 最低EPS前四半期比成長率(%) (デフォルト: 10%)
        min_eps_revision: 最低EPS予想改訂率(%) (デフォルト: 5%)
        min_sales_growth_qoq: 最低売上前四半期比成長率(%) (デフォルト: 5%)
        min_weekly_performance: 週次パフォーマンスフィルタ (デフォルト: 5to-1w)
        sma200_filter: 200日移動平均線上のフィルタ (デフォルト: True)
        target_sectors: 対象セクター (デフォルト: 主要6セクター)
        max_results: 最大取得件数 (デフォルト: 50)
        sort_by: ソート基準 ('performance_1w', 'eps_growth_qoq', 'eps_surprise', 'price_change', 'volume')
        sort_order: ソート順序 ('asc', 'desc')

    Returns:
        決算勝ち組銘柄の詳細一覧（表形式 + 分析データ + Finviz URL）
        - メインテーブル: 銘柄 | 企業名 | セクター | 株価 | 週間パフォーマンス | EPSサプライズ | 売上サプライズ | 決算日
        - 上位5銘柄の詳細分析
        - EPSサプライズ統計
        - セクター別パフォーマンス分析
        - 元データのFinviz URL（CSV export形式）
    """
    try:
        # パラメータの準備
        params: Dict[str, Any] = {
            "earnings_period": earnings_period,
            "market_cap": market_cap,
            "min_price": min_price,
            "min_avg_volume": min_avg_volume,
            "min_eps_growth_qoq": min_eps_growth_qoq,
            "min_eps_revision": min_eps_revision,
            "min_sales_growth_qoq": min_sales_growth_qoq,
            "min_weekly_performance": min_weekly_performance,
            "sma200_filter": sma200_filter,
            "max_results": max_results,
            "sort_by": sort_by,
            "sort_order": sort_order,
        }

        # セクター設定
        if target_sectors:
            params["target_sectors"] = target_sectors
        else:
            params["target_sectors"] = [
                "Technology",
                "Industrials",
                "Healthcare",
                "Communication Services",
                "Consumer Cyclical",
                "Financial Services",
            ]

        # earnings_dateパラメータの設定
        if earnings_period == "this_week":
            params["earnings_date"] = "thisweek"
        elif earnings_period == "yesterday":
            params["earnings_date"] = "yesterday"
        elif earnings_period == "today":
            params["earnings_date"] = "today"
        else:
            params["earnings_date"] = "thisweek"  # デフォルト

        logger.info(f"Executing earnings winners screening with params: {params}")

        # スクリーニング実行
        try:
            results = finviz_screener.earnings_winners_screener(**params)
        except FinvizError:
            raise
        except Exception as e:
            logger.warning(
                f"earnings_winners_screener failed, trying earnings_screener: {e}"
            )
            # フォールバック: earnings_screenerメソッドを使用
            fallback_params = {
                "earnings_date": params.get("earnings_date", "thisweek"),
                "market_cap": params.get("market_cap", "smallover"),
                "min_price": params.get("min_price"),
                "sectors": params.get("target_sectors"),
            }
            fallback_params = {
                k: v for k, v in fallback_params.items() if v is not None
            }
            results = finviz_screener.earnings_screener(**fallback_params)

        if not results:
            return [
                TextContent(
                    type="text", text="No earnings winners found matching the criteria."
                )
            ]

        # 結果の表示
        output_lines = _format_earnings_winners_list(results, params)

        return [TextContent(type="text", text="\n".join(output_lines))]

    except Exception as e:
        _raise_if_sensitive(e)
        logger.error(f"Error in earnings_winners_screener: {str(e)}")
        raise


@server.tool(structured_output=True)
def upcoming_earnings_screener(
    earnings_period: Optional[str] = "next_week",
    market_cap: Optional[str] = "smallover",
    min_price: Optional[Union[int, float, str]] = 10,
    min_avg_volume: Optional[
        Union[str, int, float]
    ] = "o500",  # Support both numeric and string values - converts internally
    target_sectors: Optional[List[str]] = None,
    pre_earnings_analysis: Optional[Dict[str, Any]] = None,
    risk_assessment: Optional[Dict[str, Any]] = None,
    data_fields: Optional[List[str]] = None,
    max_results: int = 100,
    sort_by: Optional[str] = "earnings_date",
    sort_order: Optional[str] = "asc",
    include_chart_view: Optional[bool] = True,
    earnings_calendar_format: Optional[bool] = False,
    custom_date_range: Optional[
        str
    ] = None,  # 新機能: カスタム日付範囲 (例: "06-30-2025x07-04-2025")
    start_date: Optional[str] = None,  # 新機能: 開始日 (YYYY-MM-DD format)
    end_date: Optional[str] = None,  # 新機能: 終了日 (YYYY-MM-DD format)
) -> List[TextContent]:
    """
    来週決算予定銘柄のスクリーニング（決算トレード事前準備用）

    Args:
        earnings_period: 決算発表期間 ('next_week', 'next_2_weeks', 'next_month', 'custom_range')
        market_cap: 時価総額フィルタ ('small', 'mid', 'large', 'mega', 'smallover')
        min_price: 最低株価
        min_avg_volume: 最低平均出来高
        target_sectors: 対象セクター（8セクター）
        pre_earnings_analysis: 決算前分析項目の設定
        risk_assessment: リスク評価項目の設定
        data_fields: 取得するデータフィールド
        max_results: 最大取得件数
        sort_by: ソート基準 ('earnings_date', 'market_cap', 'target_price_upside', 'volatility', 'earnings_potential_score')
        sort_order: ソート順序 ('asc', 'desc')
        include_chart_view: 週足チャートビューを含める
        earnings_calendar_format: 決算カレンダー形式で出力
        custom_date_range: カスタム日付範囲（Finviz形式: "MM-DD-YYYYxMM-DD-YYYY"）
        start_date: 開始日（YYYY-MM-DD形式、end_dateと組み合わせて使用）
        end_date: 終了日（YYYY-MM-DD形式、start_dateと組み合わせて使用）

    Returns:
        来週決算予定銘柄のスクリーニング結果
    """
    try:
        # パラメータの準備と正規化
        params: Dict[str, Any] = {
            "earnings_period": earnings_period,
            "market_cap": market_cap,
            "min_price": min_price,
            "max_results": max_results,
            "sort_by": sort_by,
            "sort_order": sort_order,
        }

        # The screener converts numeric share counts and Finviz presets to sh_avgvol.
        if min_avg_volume is not None:
            params["min_avg_volume"] = min_avg_volume

        # セクターの正規化 - upcoming_earnings_screenで使用されるパラメータ名に合わせる
        if target_sectors:
            params["target_sectors"] = target_sectors
        else:
            params["target_sectors"] = [
                "Technology",
                "Industrials",
                "Healthcare",
                "Communication Services",
                "Consumer Cyclical",
                "Financial Services",
                "Consumer Defensive",
                "Basic Materials",
            ]

        # 決算前分析項目の設定
        if pre_earnings_analysis:
            params.update(pre_earnings_analysis)

        # リスク評価項目の設定
        if risk_assessment:
            params.update(risk_assessment)

        # データフィールドの設定は無視（新実装では不要）

        # earnings_dateパラメータの設定（優先順位順）
        # 1. カスタム日付範囲が指定されている場合
        if custom_date_range:
            params["earnings_date"] = custom_date_range
        # 2. 開始日と終了日が両方指定されている場合
        elif start_date and end_date:
            params["earnings_date"] = {"start": start_date, "end": end_date}
        # 3. 従来の期間指定
        elif earnings_period == "next_week":
            params["earnings_date"] = "nextweek"
        elif earnings_period == "next_2_weeks":
            params["earnings_date"] = "nextdays5"
        elif earnings_period == "next_month":
            params["earnings_date"] = "thismonth"
        else:
            params["earnings_date"] = "nextweek"  # デフォルト

        # スクリーニング実行 - 新しいadvanced_screenメソッドを使用
        logger.info(f"Executing upcoming earnings screening with params: {params}")
        logger.info(f"Final earnings_date parameter: {params.get('earnings_date')}")
        # upcoming_earnings_screenメソッドを使用
        try:
            results: Any = finviz_screener.upcoming_earnings_screener(**params)
        except FinvizError:
            raise
        except Exception as e:
            logger.warning(
                f"upcoming_earnings_screen failed, trying earnings_screen: {e}"
            )
            # フォールバック: earnings_screenメソッドを使用
            fallback_params: Dict[str, Any] = {
                "earnings_date": params.get("earnings_date", "nextweek"),
                "market_cap": params.get("market_cap", "smallover"),
                "min_price": params.get("min_price"),
                "sectors": params.get("target_sectors"),
            }
            # None値を除去
            fallback_params = {
                k: v for k, v in fallback_params.items() if v is not None
            }
            results = finviz_screener.earnings_screener(**fallback_params)

        if not results:
            return [TextContent(type="text", text="No upcoming earnings stocks found.")]

        # 結果の表示
        if earnings_calendar_format:
            output_lines = _format_earnings_calendar(results, bool(include_chart_view))
        else:
            output_lines = _format_upcoming_earnings_list(
                results, bool(include_chart_view)
            )

        # Finviz CSV制限についての注意書きを追加
        output_lines.extend(
            [
                "",
                "📋 Note: Finviz CSV export does not include earnings date information in the response,",
                "    even when filtering by earnings date. The stocks above match your earnings date",
                f"    criteria ({earnings_period}) but specific dates are not shown in the CSV data.",
                "    For exact earnings dates, please check the Finviz website directly.",
                "",
                "🔗 Finviz URL with your filters:",
                f"    {_generate_finviz_url(market_cap or 'smallover', params.get('earnings_date', 'nextweek'))}",
            ]
        )

        return [TextContent(type="text", text="\n".join(output_lines))]

    except Exception as e:
        _raise_if_sensitive(e)
        logger.error(f"Error in upcoming_earnings_screener: {str(e)}")
        raise


@server.tool(structured_output=True)
def get_sec_filings(
    ticker: str,
    form_types: Optional[List[str]] = None,
    days_back: StrictInt = 30,
    max_results: StrictInt = 50,
    sort_by: str = "filing_date",
    sort_order: str = "desc",
) -> List[TextContent]:
    """
    指定銘柄のSECファイリングデータを取得

    Args:
        ticker: 銘柄ティッカー
        form_types: フォームタイプフィルタ (例: ["10-K", "10-Q", "8-K"])
        days_back: 過去何日分のファイリング (デフォルト: 30日)
        max_results: 最大取得件数 (デフォルト: 50件)
        sort_by: ソート基準 ("filing_date", "report_date", "form")
        sort_order: ソート順序 ("asc", "desc")
    """
    try:
        # Validate ticker and limits before contacting Finviz
        if not validate_ticker(ticker):
            raise ValueError(f"Invalid ticker: {ticker}")
        if (
            isinstance(days_back, bool)
            or not isinstance(days_back, int)
            or days_back <= 0
        ):
            raise ValueError("days_back must be a positive integer")
        if (
            isinstance(max_results, bool)
            or not isinstance(max_results, int)
            or max_results <= 0
        ):
            raise ValueError("max_results must be a positive integer")

        # Get SEC filings data
        filings = finviz_sec.get_sec_filings(
            ticker=ticker,
            form_types=form_types,
            days_back=days_back,
            max_results=max_results,
            sort_by=sort_by,
            sort_order=sort_order,
        )

        if not filings:
            return [
                TextContent(
                    type="text",
                    text=f"No SEC filings found for {ticker} in the last {days_back} days.",
                )
            ]

        # Format output
        form_filter_text = f" (Forms: {', '.join(form_types)})" if form_types else ""
        output_lines = [
            f"📄 SEC Filings for {ticker}{form_filter_text}:",
            f"📅 Period: Last {days_back} days | Results: {len(filings)} filings",
            "=" * 80,
            "",
        ]

        for filing in filings:
            output_lines.extend(
                [
                    f"📅 Filing Date: {filing.filing_date} | Report Date: {filing.report_date}",
                    f"📋 Form: {filing.form}",
                    f"📝 Description: {filing.description}",
                    f"🔗 Filing URL: {filing.filing_url}",
                    f"📄 Document URL: {filing.document_url}",
                    "-" * 60,
                    "",
                ]
            )

        return [TextContent(type="text", text="\n".join(output_lines))]

    except (ValueError, TypeError) as e:
        _raise_if_sensitive(e)
        logger.error(f"Validation error in get_sec_filings: {str(e)}")
        raise e
    except Exception as e:
        _raise_if_sensitive(e)
        logger.error(f"Error in get_sec_filings: {str(e)}")
        raise


@server.tool(structured_output=True)
def get_major_sec_filings(ticker: str, days_back: StrictInt = 90) -> List[TextContent]:
    """
    主要なSECファイリング（10-K, 10-Q, 8-K等）を取得

    Args:
        ticker: 銘柄ティッカー
        days_back: 過去何日分のファイリング (デフォルト: 90日)
    """
    try:
        # Validate ticker and days_back before contacting Finviz
        if not validate_ticker(ticker):
            raise ValueError(f"Invalid ticker: {ticker}")
        if (
            isinstance(days_back, bool)
            or not isinstance(days_back, int)
            or days_back <= 0
        ):
            raise ValueError("days_back must be a positive integer")

        # Get major filings
        filings = finviz_sec.get_major_filings(ticker, days_back)

        if not filings:
            return [
                TextContent(
                    type="text",
                    text=f"No major SEC filings found for {ticker} in the last {days_back} days.",
                )
            ]

        # Format output
        output_lines = [
            f"📊 Major SEC Filings for {ticker}:",
            f"📅 Period: Last {days_back} days | Results: {len(filings)} filings",
            "=" * 80,
            "",
            "📋 Form Types: 10-K (Annual), 10-Q (Quarterly), 8-K (Current), DEF 14A (Proxy), SC 13G/D (Ownership)",
            "",
            "=" * 80,
            "",
        ]

        # Group by form type for better organization
        forms_dict: Dict[str, List[Any]] = {}
        for filing in filings:
            form_type = filing.form
            if form_type not in forms_dict:
                forms_dict[form_type] = []
            forms_dict[form_type].append(filing)

        for form_type, form_filings in forms_dict.items():
            output_lines.extend(
                [f"📋 Form {form_type} ({len(form_filings)} filings):", "-" * 40, ""]
            )

            for filing in form_filings:
                output_lines.extend(
                    [
                        f"  📅 {filing.filing_date} | Report: {filing.report_date}",
                        f"  📝 {filing.description}",
                        f"  🔗 Filing: {filing.filing_url}",
                        f"  📄 Document: {filing.document_url}",
                        "",
                    ]
                )

            output_lines.append("")

        return [TextContent(type="text", text="\n".join(output_lines))]

    except (ValueError, TypeError) as e:
        _raise_if_sensitive(e)
        logger.error(f"Validation error in get_major_sec_filings: {str(e)}")
        raise e
    except Exception as e:
        _raise_if_sensitive(e)
        logger.error(f"Error in get_major_sec_filings: {str(e)}")
        raise


@server.tool(structured_output=True)
def get_insider_sec_filings(
    ticker: str, days_back: StrictInt = 30
) -> List[TextContent]:
    """
    インサイダー取引関連のSECファイリング（フォーム3, 4, 5等）を取得

    Args:
        ticker: 銘柄ティッカー
        days_back: 過去何日分のファイリング (デフォルト: 30日)
    """
    try:
        # Validate ticker and days_back before contacting Finviz
        if not validate_ticker(ticker):
            raise ValueError(f"Invalid ticker: {ticker}")
        if (
            isinstance(days_back, bool)
            or not isinstance(days_back, int)
            or days_back <= 0
        ):
            raise ValueError("days_back must be a positive integer")

        # Get insider filings
        filings = finviz_sec.get_insider_filings(ticker, days_back)

        if not filings:
            return [
                TextContent(
                    type="text",
                    text=f"No insider SEC filings found for {ticker} in the last {days_back} days.",
                )
            ]

        # Format output
        output_lines = [
            f"👥 Insider SEC Filings for {ticker}:",
            f"📅 Period: Last {days_back} days | Results: {len(filings)} filings",
            "=" * 80,
            "",
            "📋 Form Types:",
            "  • Form 3: Initial ownership statement",
            "  • Form 4: Statement of changes in beneficial ownership",
            "  • Form 5: Annual statement of changes in beneficial ownership",
            "  • 11-K: Annual reports of employee stock purchase plans",
            "",
            "=" * 80,
            "",
        ]

        for filing in filings:
            # Determine filing type explanation
            form_explanation = {
                "3": "Initial ownership statement",
                "4": "Changes in beneficial ownership",
                "5": "Annual ownership changes",
                "11-K": "Employee stock purchase plan report",
            }.get(filing.form, "Insider-related filing")

            output_lines.extend(
                [
                    f"📋 Form {filing.form} - {form_explanation}",
                    f"📅 Filing: {filing.filing_date} | Report: {filing.report_date}",
                    f"📝 {filing.description}",
                    f"🔗 Filing: {filing.filing_url}",
                    f"📄 Document: {filing.document_url}",
                    "-" * 60,
                    "",
                ]
            )

        return [TextContent(type="text", text="\n".join(output_lines))]

    except (ValueError, TypeError) as e:
        _raise_if_sensitive(e)
        logger.error(f"Validation error in get_insider_sec_filings: {str(e)}")
        raise e
    except Exception as e:
        _raise_if_sensitive(e)
        logger.error(f"Error in get_insider_sec_filings: {str(e)}")
        raise


@server.tool(structured_output=True)
def get_sec_filing_summary(ticker: str, days_back: StrictInt = 90) -> List[TextContent]:
    """
    指定期間のSECファイリング概要とサマリーを取得

    Args:
        ticker: 銘柄ティッカー
        days_back: 過去何日分の概要 (デフォルト: 90日)
    """
    try:
        # Validate ticker and days_back before contacting Finviz
        if not validate_ticker(ticker):
            raise ValueError(f"Invalid ticker: {ticker}")
        if (
            isinstance(days_back, bool)
            or not isinstance(days_back, int)
            or days_back <= 0
        ):
            raise ValueError("days_back must be a positive integer")

        # Get filing summary
        summary = finviz_sec.get_filing_summary(ticker, days_back)

        if "error" in summary:
            return [
                TextContent(
                    type="text",
                    text=f"Error getting filing summary for {ticker}: {sanitize_diagnostics(summary['error'], _known_finviz_secrets())}",
                )
            ]

        if summary.get("total_filings", 0) == 0:
            return [
                TextContent(
                    type="text",
                    text=f"No SEC filings found for {ticker} in the last {days_back} days.",
                )
            ]

        # Format output
        output_lines = [
            f"📊 SEC Filing Summary for {ticker}:",
            f"📅 Period: Last {summary['period_days']} days",
            f"📄 Total Filings: {summary['total_filings']}",
            f"📅 Latest Filing: {summary.get('latest_filing_date', 'N/A')} ({summary.get('latest_filing_form', 'N/A')})",
            "=" * 60,
            "",
            "📋 Filing Breakdown by Form Type:",
            "-" * 40,
        ]

        # Sort forms by count (descending)
        forms = summary.get("forms", {})
        sorted_forms = sorted(forms.items(), key=lambda x: x[1], reverse=True)

        for form_type, count in sorted_forms:
            percentage = (
                (count / summary["total_filings"] * 100)
                if summary["total_filings"] > 0
                else 0
            )
            output_lines.append(
                f"  📋 {form_type}: {count} filings ({percentage:.1f}%)"
            )

        output_lines.extend(
            [
                "",
                "📝 Common Form Types:",
                "  • 10-K: Annual report (comprehensive overview)",
                "  • 10-Q: Quarterly report (financial updates)",
                "  • 8-K: Current report (material events)",
                "  • DEF 14A: Proxy statement (shareholder meetings)",
                "  • 4: Insider trading activities",
                "  • SC 13G/D: Beneficial ownership (>5% ownership changes)",
            ]
        )

        return [TextContent(type="text", text="\n".join(output_lines))]

    except (ValueError, TypeError) as e:
        _raise_if_sensitive(e)
        logger.error(f"Validation error in get_sec_filing_summary: {str(e)}")
        raise e
    except Exception as e:
        _raise_if_sensitive(e)
        logger.error(f"Error in get_sec_filing_summary: {str(e)}")
        raise


@server.tool(structured_output=True)
def get_edgar_filing_content(
    ticker: str, accession_number: str, primary_document: str, max_length: int = 50000
) -> List[TextContent]:
    """
    EDGAR API経由でSECファイリングドキュメント内容を取得

    Args:
        ticker: 銘柄ティッカー
        accession_number: SEC accession number (with dashes)
        primary_document: Primary document filename
        max_length: 最大コンテンツ長 (デフォルト: 50,000文字)
    """
    try:
        # Validate ticker
        if not validate_ticker(ticker):
            raise ValueError(f"Invalid ticker: {ticker}")

        logger.info(
            f"Fetching EDGAR document content for {ticker}: {accession_number}/{primary_document}"
        )

        # Get document content via EDGAR API
        content_data = _get_edgar_client().get_filing_document_content(
            ticker=ticker,
            accession_number=accession_number,
            primary_document=primary_document,
            max_length=max_length,
        )

        if content_data.get("status") == "error":
            return [
                TextContent(
                    type="text",
                    text=f"Error: {sanitize_diagnostics(content_data.get('error', 'Unknown error'), _known_finviz_secrets())}",
                )
            ]

        # Format output
        metadata = content_data.get("metadata", {})
        content = content_data.get("content", "")

        output_lines = [
            f"📄 SEC Filing Document Content for {ticker}:",
            f"🔗 Document: {accession_number}/{primary_document}",
            f"📅 Retrieved: {metadata.get('retrieved_at', 'N/A')}",
            f"📊 Content Length: {metadata.get('content_length', 0):,} characters",
            "=" * 80,
            "",
            content[:max_length] if len(content) > max_length else content,
        ]

        if len(content) > max_length:
            output_lines.extend(
                [
                    "",
                    "=" * 80,
                    f"[Content truncated - showing first {max_length:,} characters]",
                ]
            )

        return [TextContent(type="text", text="\n".join(output_lines))]

    except (ValueError, TypeError) as e:
        _raise_if_sensitive(e)
        logger.error(f"Validation error in get_edgar_filing_content: {str(e)}")
        raise e
    except Exception as e:
        _raise_if_sensitive(e)
        logger.error(f"Error in get_edgar_filing_content: {str(e)}")
        raise


@server.tool(structured_output=True)
def get_multiple_edgar_filing_contents(
    ticker: str, filings_data: List[Dict[str, str]], max_length: int = 20000
) -> List[TextContent]:
    """
    複数のSECファイリングドキュメント内容をEDGAR API経由で一括取得

    Args:
        ticker: 銘柄ティッカー
        filings_data: ファイリングデータのリスト [{"accession_number": "...", "primary_document": "..."}]
        max_length: 各ドキュメントの最大コンテンツ長 (デフォルト: 20,000文字)
    """
    try:
        # Validate ticker
        if not validate_ticker(ticker):
            raise ValueError(f"Invalid ticker: {ticker}")

        if not filings_data:
            return [TextContent(type="text", text="No filing data provided.")]

        logger.info(
            f"Fetching {len(filings_data)} EDGAR document contents for {ticker}"
        )

        # Prepare filing data with ticker
        filings_with_ticker = []
        for filing in filings_data:
            filing_copy = filing.copy()
            filing_copy["ticker"] = ticker
            filings_with_ticker.append(filing_copy)

        # Get multiple document contents via EDGAR API
        results = _get_edgar_client().get_multiple_filing_contents(
            filings_data=filings_with_ticker, max_length=max_length
        )

        if not results:
            return [
                TextContent(
                    type="text", text=f"No document contents retrieved for {ticker}."
                )
            ]

        # Format output
        output_lines = [
            f"📄 Multiple SEC Filing Document Contents for {ticker}:",
            f"📊 Retrieved: {len(results)} documents",
            "=" * 80,
            "",
        ]

        for i, result in enumerate(results, 1):
            metadata = result.get("metadata", {})
            content = result.get("content", "")
            status = result.get("status", "unknown")

            output_lines.extend(
                [
                    f"📋 Document {i}/{len(results)}:",
                    f"   📄 File: {metadata.get('accession_number', 'N/A')}/{metadata.get('primary_document', 'N/A')}",
                    f"   📅 Retrieved: {metadata.get('retrieved_at', 'N/A')}",
                    f"   📊 Length: {metadata.get('content_length', 0):,} characters",
                    f"   ✅ Status: {status}",
                    "",
                ]
            )

            if status == "error":
                error_msg = sanitize_diagnostics(
                    result.get("error", "Unknown error"), _known_finviz_secrets()
                )
                output_lines.extend([f"   ❌ Error: {error_msg}", ""])
            else:
                # Show first 500 characters of content
                preview_length = min(500, len(content))
                preview = content[:preview_length]
                output_lines.extend(
                    [
                        f"   📝 Content Preview ({preview_length} chars):",
                        f"   {preview}",
                        "",
                    ]
                )

                if len(content) > preview_length:
                    output_lines.append(
                        f"   [... {len(content) - preview_length:,} more characters]"
                    )
                    output_lines.append("")

            output_lines.extend(["-" * 60, ""])

        return [TextContent(type="text", text="\n".join(output_lines))]

    except (ValueError, TypeError) as e:
        _raise_if_sensitive(e)
        logger.error(
            f"Validation error in get_multiple_edgar_filing_contents: {str(e)}"
        )
        raise e
    except Exception as e:
        _raise_if_sensitive(e)
        logger.error(f"Error in get_multiple_edgar_filing_contents: {str(e)}")
        raise


@server.tool(structured_output=True)
def get_edgar_company_filings(
    ticker: str,
    form_types: Optional[List[str]] = None,
    max_count: int = 50,
    days_back: int = 365,
) -> List[TextContent]:
    """
    EDGAR API経由で企業のファイリング一覧を取得

    Args:
        ticker: 銘柄ティッカー
        form_types: フォームタイプフィルタ (例: ["10-K", "10-Q", "8-K"])
        max_count: 最大取得件数 (デフォルト: 50)
        days_back: 過去何日分 (デフォルト: 365日)
    """
    try:
        # Validate ticker
        if not validate_ticker(ticker):
            raise ValueError(f"Invalid ticker: {ticker}")

        logger.info(f"Fetching EDGAR filings for {ticker} via EDGAR API")

        # Calculate date range
        from datetime import datetime, timedelta

        date_to = datetime.now().strftime("%Y-%m-%d")
        date_from = (datetime.now() - timedelta(days=days_back)).strftime("%Y-%m-%d")

        # Get company filings via EDGAR API
        filings = _get_edgar_client().get_company_filings(
            ticker=ticker,
            form_types=form_types,
            date_from=date_from,
            date_to=date_to,
            max_count=max_count,
        )

        if not filings:
            form_filter_text = (
                f" (forms: {', '.join(form_types)})" if form_types else ""
            )
            return [
                TextContent(
                    type="text",
                    text=f"No EDGAR filings found for {ticker}{form_filter_text} in the last {days_back} days.",
                )
            ]

        # Format output
        output_lines = [
            f"📊 EDGAR Company Filings for {ticker}:",
            f"📅 Period: {date_from} to {date_to} ({days_back} days)",
            f"📄 Results: {len(filings)} filings",
        ]

        if form_types:
            output_lines.append(f"📋 Form Filter: {', '.join(form_types)}")

        output_lines.extend(
            [
                "=" * 80,
                "",
                "📋 Available Form Types:",
                "  • 10-K: Annual report",
                "  • 10-Q: Quarterly report",
                "  • 8-K: Current report (material events)",
                "  • DEF 14A: Proxy statement",
                "  • 4: Statement of changes in beneficial ownership",
                "",
                "=" * 80,
                "",
            ]
        )

        for filing in filings:
            output_lines.extend(
                [
                    f"📋 Form {filing['form']} - {filing.get('description', 'N/A')}",
                    f"📅 Filing: {filing['filing_date']} | Report: {filing['report_date']}",
                    f"📄 Document: {filing['accession_number']}/{filing['primary_document']}",
                    f"🔗 Filing URL: {filing['filing_url']}",
                    f"📄 Document URL: {filing['document_url']}",
                    "-" * 60,
                    "",
                ]
            )

        output_lines.extend(
            [
                "",
                "💡 To get document content, use get_edgar_filing_content with:",
                "   ticker, accession_number, and primary_document from above",
            ]
        )

        return [TextContent(type="text", text="\n".join(output_lines))]

    except (ValueError, TypeError) as e:
        _raise_if_sensitive(e)
        logger.error(f"Validation error in get_edgar_company_filings: {str(e)}")
        raise e
    except Exception as e:
        _raise_if_sensitive(e)
        logger.error(f"Error in get_edgar_company_filings: {str(e)}")
        raise


@server.tool(structured_output=True)
def get_edgar_company_facts(ticker: str) -> List[TextContent]:
    """
    EDGAR API経由で企業の基本情報とファクトデータを取得

    Args:
        ticker: 銘柄ティッカー
    """
    try:
        # Validate ticker
        if not validate_ticker(ticker):
            raise ValueError(f"Invalid ticker: {ticker}")

        logger.info(f"Fetching EDGAR company facts for {ticker}")

        # Get CIK from ticker first
        cik = _get_edgar_client()._get_cik_from_ticker(ticker)
        if not cik:
            return [
                TextContent(
                    type="text",
                    text=f"Could not find CIK for ticker {ticker}. Please verify the ticker symbol.",
                )
            ]

        # Get company facts via EDGAR API
        try:
            company_facts = _get_edgar_client().client.get_company_facts(cik)
        except Exception as e:
            return [
                TextContent(
                    type="text",
                    text=f"Error fetching company facts for {ticker}: {_safe_error_text(e)}",
                )
            ]

        if not company_facts:
            return [
                TextContent(type="text", text=f"No company facts found for {ticker}.")
            ]

        # Extract basic information
        cik = company_facts.get("cik", "N/A")
        entity_name = company_facts.get("entityName", "N/A")

        # Format output
        output_lines = [
            f"🏢 EDGAR Company Facts for {ticker}:",
            f"📊 Entity Name: {entity_name}",
            f"🔢 CIK: {cik}",
            "=" * 60,
            "",
        ]

        # Show available facts/concepts
        facts = company_facts.get("facts", {})
        if facts:
            output_lines.extend(["📋 Available Financial Concepts:", ""])

            # Group by taxonomy
            for taxonomy, concepts in facts.items():
                if concepts:
                    output_lines.extend(
                        [
                            f"📊 {taxonomy.upper()} Taxonomy:",
                            f"   📈 Available concepts: {len(concepts)}",
                            "",
                        ]
                    )

                    # Show first few concepts as examples
                    concept_names = list(concepts.keys())[:5]
                    for concept in concept_names:
                        concept_data = concepts[concept]
                        description = concept_data.get("description", concept)
                        output_lines.append(f"   • {concept}: {description}")

                    if len(concepts) > 5:
                        output_lines.append(
                            f"   ... and {len(concepts) - 5} more concepts"
                        )

                    output_lines.append("")

        output_lines.extend(
            [
                "💡 To get specific concept data, use get_edgar_company_concept with:",
                f"   ticker='{ticker}', concept='Assets', taxonomy='us-gaap'",
            ]
        )

        return [TextContent(type="text", text="\n".join(output_lines))]

    except (ValueError, TypeError) as e:
        _raise_if_sensitive(e)
        logger.error(f"Validation error in get_edgar_company_facts: {str(e)}")
        raise e
    except Exception as e:
        _raise_if_sensitive(e)
        logger.error(f"Error in get_edgar_company_facts: {str(e)}")
        raise


@server.tool(structured_output=True)
def get_edgar_company_concept(
    ticker: str, concept: str, taxonomy: str = "us-gaap"
) -> List[TextContent]:
    """
    EDGAR API経由で企業の特定の財務コンセプトデータを取得

    Args:
        ticker: 銘柄ティッカー
        concept: XBRLコンセプト (例: 'Assets', 'Revenues', 'NetIncomeLoss')
        taxonomy: タクソノミー ('us-gaap', 'dei', 'invest')
    """
    try:
        # Validate ticker
        if not validate_ticker(ticker):
            raise ValueError(f"Invalid ticker: {ticker}")

        logger.info(f"Fetching EDGAR concept {concept} for {ticker}")

        # Get company concept via EDGAR API
        concept_data = _get_edgar_client().get_company_concept(
            ticker=ticker, concept=concept, taxonomy=taxonomy
        )

        if "error" in concept_data:
            return [
                TextContent(
                    type="text",
                    text=f"Error: {sanitize_diagnostics(concept_data['error'], _known_finviz_secrets())}",
                )
            ]

        # Extract basic information
        cik = concept_data.get("cik", "N/A")
        entity_name = concept_data.get("entityName", "N/A")
        concept_label = concept_data.get("label", concept)
        description = concept_data.get("description", "N/A")

        # Format output
        output_lines = [
            f"📊 EDGAR Company Concept: {ticker} - {concept}",
            f"🏢 Entity: {entity_name} (CIK: {cik})",
            f"📋 Concept: {concept_label}",
            f"📝 Description: {description}",
            f"🏷️ Taxonomy: {taxonomy}",
            "=" * 80,
            "",
        ]

        # Show units and values
        units = concept_data.get("units", {})
        if units:
            output_lines.append("📊 Available Data Units:")
            output_lines.append("")

            for unit_type, unit_data in units.items():
                output_lines.extend(
                    [
                        f"💰 Unit: {unit_type}",
                        f"   📈 Data points: {len(unit_data)}",
                        "",
                    ]
                )

                # Show recent values
                if unit_data:
                    output_lines.append("   📅 Recent Values:")
                    # Sort by end date (most recent first)
                    sorted_data = sorted(
                        unit_data, key=lambda x: x.get("end", ""), reverse=True
                    )

                    for i, entry in enumerate(sorted_data[:10]):  # Show last 10 entries
                        end_date = entry.get("end", "N/A")
                        value = entry.get("val", "N/A")
                        form = entry.get("form", "N/A")
                        filed = entry.get("filed", "N/A")

                        # Format large numbers
                        if isinstance(value, (int, float)):
                            if value >= 1_000_000_000:
                                formatted_value = f"${value/1_000_000_000:.2f}B"
                            elif value >= 1_000_000:
                                formatted_value = f"${value/1_000_000:.2f}M"
                            elif value >= 1_000:
                                formatted_value = f"${value/1_000:.2f}K"
                            else:
                                formatted_value = f"${value:,.2f}"
                        else:
                            formatted_value = str(value)

                        output_lines.append(
                            f"   • {end_date}: {formatted_value} ({form} filed: {filed})"
                        )

                    if len(sorted_data) > 10:
                        output_lines.append(
                            f"   ... and {len(sorted_data) - 10} more entries"
                        )

                output_lines.append("")
        else:
            output_lines.append("⚠️ No unit data available for this concept.")

        return [TextContent(type="text", text="\n".join(output_lines))]

    except (ValueError, TypeError) as e:
        _raise_if_sensitive(e)
        logger.error(f"Validation error in get_edgar_company_concept: {str(e)}")
        raise e
    except Exception as e:
        _raise_if_sensitive(e)
        logger.error(f"Error in get_edgar_company_concept: {str(e)}")
        raise


# Register Field Discovery Tools
logger.info("Registering Field Discovery tools...")
register_field_discovery_tools(server)
logger.info("Field Discovery tools registered successfully")

# ---------------------------------------------------------------------------
# Moving Average Position Tool
# ---------------------------------------------------------------------------


@server.tool(structured_output=True)
def get_moving_average_position(ticker: str) -> List[TextContent]:
    """Return current price and its percentage distance to 20-, 50-, and 200-day SMAs.

    Args:
        ticker: Stock ticker symbol (e.g. "AAPL").

    Returns:
        Single TextContent with formatted analysis.
    """

    # Validate ticker first
    if not validate_ticker(ticker):
        raise ValueError(f"Invalid ticker: {ticker}")

    # Retrieve fundamentals (full set)
    fundamentals = finviz_client.get_stock_fundamentals(ticker.upper())
    if fundamentals is None:
        return [
            TextContent(type="text", text=f"No data found for ticker: {ticker.upper()}")
        ]

    # ------------------ ヘルパー: 値取得と float 変換 ------------------------
    def _to_float(val: Any) -> Optional[float]:
        """Convert Finviz numeric string to float.

        Handles:
        • Commas in thousands ("1,234")
        • Percentage signs ("12.3%")
        • Leading/trailing whitespace
        • Literal dash "-" as missing value
        """
        if val in ("-", "", None):
            return None
        try:
            if isinstance(val, (int, float)):
                return float(val)
            str_val = str(val).strip().replace(",", "")
            if str_val.endswith("%"):
                str_val = str_val.rstrip("%")
            return float(str_val)
        except (TypeError, ValueError):
            return None

    def _get_ma(period: int) -> tuple[Optional[float], Optional[float]]:
        """Return tuple (sma_price, diff_percent) if Finviz provides either.

        Finviz's SMA columns give *percentage distance* of price vs SMA.
        Example: "-3.37%" means price is 3.37 % below the SMA.
        If % is present, convert to absolute SMA value using current price.
        Otherwise assume column already contains SMA price.
        """
        candidate_keys = [
            f"{period}_day_simple_moving_average",
            f"{period}_day_moving_average",
            f"sma_{period}",
            f"sma{period}",
        ]

        raw_value = None
        found_key = None
        for key in candidate_keys:
            if key in fundamentals:
                raw_value = fundamentals.get(key)
                found_key = key
                break
        if raw_value is None:
            # Fallback pattern search
            for key in fundamentals.keys():
                if f"sma{period}" in key.replace("_", ""):
                    raw_value = fundamentals.get(key)
                    found_key = key  # noqa: F841
                    break

        if raw_value is None:
            return None, None  # not available

        # If the string ends with %, treat as percentage difference
        if isinstance(raw_value, str) and raw_value.strip().endswith("%"):
            diff_percent = _to_float(raw_value)  # after cleaning % we get float
            price_val_local = _to_float(
                fundamentals.get("price")
            )  # captured from outer scope – may be None
            if diff_percent is None or price_val_local is None:
                return None, diff_percent
            # Price = SMA * (1 + diff/100)  →  SMA = Price / (1 + diff/100)
            try:
                sma_val = price_val_local / (1 + diff_percent / 100)
            except ZeroDivisionError:
                sma_val = None
            return sma_val, diff_percent

        # Otherwise interpret as absolute SMA price
        sma_val = _to_float(raw_value)
        return sma_val, None

    price_val = _to_float(fundamentals.get("price"))
    ma20_val, diff20 = _get_ma(20)
    ma50_val, diff50 = _get_ma(50)
    ma200_val, diff200 = _get_ma(200)

    def _diff_str(price: Optional[float], ma: Optional[float]) -> str:
        if price is None or ma is None or ma == 0:
            return "N/A"
        diff = (price - ma) / ma * 100
        sign = "+" if diff >= 0 else ""
        return f"{sign}{diff:.2f}% {'above' if diff >= 0 else 'below'}"

    # Pre-compute diff text to avoid nested f-strings (Py3.8 compatible)
    def _format_diff(
        diff_val: Optional[float],
        price_val_local: Optional[float],
        ma_val_local: Optional[float],
    ) -> str:
        if diff_val is None:
            return _diff_str(price_val_local, ma_val_local)
        return f"{diff_val:+.2f}% {'above' if diff_val > 0 else 'below'}"

    diff20_text = _format_diff(diff20, price_val, ma20_val)
    diff50_text = _format_diff(diff50, price_val, ma50_val)
    diff200_text = _format_diff(diff200, price_val, ma200_val)

    lines = [
        f"📐 Moving Average Position for {ticker.upper()}",
        "=" * 60,
        "",
        f"Current Price         : {f'${price_val:.2f}' if price_val is not None else 'N/A'}",
        "-" * 60,
        f"20-Day SMA            : {f'${ma20_val:.2f}' if ma20_val is not None else 'N/A'}",
        f"   → {diff20_text} compared to price",
        "",
        f"50-Day SMA            : {f'${ma50_val:.2f}' if ma50_val is not None else 'N/A'}",
        f"   → {diff50_text} compared to price",
        "",
        f"200-Day SMA           : {f'${ma200_val:.2f}' if ma200_val is not None else 'N/A'}",
        f"   → {diff200_text} compared to price",
    ]

    return [TextContent(type="text", text="\n".join(lines))]


# ---------------------------------------------------------------------------
# Custom Screener Tool
# ---------------------------------------------------------------------------


@server.tool(structured_output=True)
def build_finviz_screener_url(
    filters: str,
    view: Literal[
        "overview", "valuation", "ownership", "performance", "financial", "technical"
    ] = "overview",
    order: Optional[str] = None,
) -> List[TextContent]:
    """Build a free public Finviz stock screener link without an API key.

    Use this for browser results, including when Elite data is unavailable.
    Translate user criteria to Finviz codes and return the URL to the user.
    This tool does not open a browser or retrieve quotes. Some filters may
    require Elite. Check the active filters on the linked page.

    Args:
        filters: Comma-separated Finviz codes (up to 30). Small caps yielding
            over 3%: cap_small,fa_div_o3. Oversold technology stocks:
            sec_technology,ta_rsi_os30. US stocks with ROE over 15%:
            geo_usa,fa_roe_o15. Group themes with theme_artificialintelligence|cybersecurity.
        view: Public results table, default overview.
        order: Optional sort code, e.g. price or -marketcap (descending).
    """
    url = public_screener_url(filters, view, order)
    return [TextContent(type="text", text=url)]


@server.tool(structured_output=True)
def custom_screener(
    filters: str,
    signal: Optional[str] = None,
    order: Optional[str] = None,
    max_results: int = 50,
) -> List[TextContent]:
    """Screen stocks using raw FinViz filter codes for maximum flexibility.

    Unlike the preset screener tools, this accepts raw FinViz filter tokens
    directly so you can combine any filters that FinViz supports.

    Args:
        filters: Comma-separated raw FinViz filter codes.
            Examples:
              "cap_large,fa_div_o3"              - Large cap, dividend > 3%
              "cap_small,fa_pe_u20"              - Small cap, P/E < 20
              "cap_mega,fa_roe_o20,fa_pb_u3"     - Mega cap, ROE > 20%, P/B < 3
              "sec_technology,fa_salesqoq_o25"    - Tech sector, quarterly sales growth > 25%
              "earningsdate_yesterdayafter|todaybefore" - Earnings yesterday after-close through today before-open
            Common filter prefixes:
              cap_  : Market cap (nano/micro/small/mid/large/mega)
              fa_   : Fundamental analysis (pe, div, roe, eps, etc.)
              ta_   : Technical analysis (sma, rsi, pattern, etc.)
              sec_  : Sector
              ind_  : Industry
              geo_  : Country
              sh_   : Share data (price, avgvol, float, etc.)
        signal: Optional FinViz signal identifier (e.g. "ta_topgainers",
            "ta_mostactive", "ta_unusualvolume", "ta_oversold").
        order: Optional sort order. Use a column name for ascending or prefix
            with '-' for descending (e.g. "-marketcap", "change", "-volume").
        max_results: Maximum number of results to return (1-500, default 50).

    Returns:
        List of TextContent with formatted screening results.
    """
    try:
        # --- Validate filters ---
        filter_errors, normalized_filters = validate_and_normalize_raw_filters(filters)
        if filter_errors:
            return [
                TextContent(
                    type="text",
                    text=f"Filter validation error: {'; '.join(filter_errors)}",
                )
            ]

        # --- Validate optional signal ---
        if signal is not None:
            signal_errors = validate_signal(signal)
            if signal_errors:
                return [
                    TextContent(
                        type="text",
                        text=f"Signal validation error: {'; '.join(signal_errors)}",
                    )
                ]

        # --- Validate optional order ---
        if order is not None:
            order_errors = validate_raw_sort_order(order)
            if order_errors:
                return [
                    TextContent(
                        type="text",
                        text=f"Order validation error: {'; '.join(order_errors)}",
                    )
                ]

        # --- Validate max_results ---
        if not isinstance(max_results, int) or max_results < 1 or max_results > 500:
            return [
                TextContent(
                    type="text",
                    text=f"Invalid max_results: {max_results} (must be an integer between 1 and 500)",
                )
            ]

        # --- Execute screening ---
        stocks = finviz_client.screen_stocks_raw(
            filters=normalized_filters,
            signal=signal,
            order=order,
            max_results=max_results,
        )

        if not stocks:
            return [
                TextContent(
                    type="text",
                    text=f"No stocks found matching filters: {normalized_filters}",
                )
            ]

        # --- Format output ---
        lines = []
        lines.append(f"Custom Screener Results ({len(stocks)} stocks)")
        lines.append("=" * 60)
        lines.append(f"Filters: {normalized_filters}")
        if signal:
            lines.append(f"Signal : {signal}")
        if order:
            lines.append(f"Order  : {order}")
        lines.append("")

        for stock in stocks:
            ticker = getattr(stock, "ticker", "N/A")
            company = getattr(stock, "company_name", "N/A")
            sector = getattr(stock, "sector", "N/A")
            industry = getattr(stock, "industry", "N/A")
            price = getattr(stock, "price", None)
            change = getattr(stock, "price_change", None)
            volume = getattr(stock, "volume", None)
            market_cap = getattr(stock, "market_cap", None)
            pe = getattr(stock, "pe_ratio", None)
            rel_volume = getattr(stock, "relative_volume", None)
            dividend_yield = getattr(stock, "dividend_yield", None)
            eps_surprise = getattr(stock, "eps_surprise", None)

            price_str = f"${price:.2f}" if price is not None else "N/A"
            change_str = f"{change:+.2f}%" if change is not None else "N/A"
            vol_str = format_large_number(volume) if volume is not None else "N/A"
            mcap_str = (
                format_large_number(market_cap * 1e6)
                if market_cap is not None
                else "N/A"
            )
            pe_str = f"{pe:.1f}" if pe is not None else "N/A"
            rv_str = f"{rel_volume:.2f}" if rel_volume is not None else "N/A"

            lines.append(f"{ticker} | {company}")
            lines.append(f"  Sector: {sector} | Industry: {industry}")
            lines.append(
                f"  Price: {price_str} | Change: {change_str} | Volume: {vol_str}"
            )
            lines.append(
                f"  Market Cap: {mcap_str} | P/E: {pe_str} | Rel Volume: {rv_str}"
            )

            extras = []
            if dividend_yield is not None:
                extras.append(f"Div Yield: {dividend_yield:.2f}%")
            if eps_surprise is not None:
                extras.append(f"EPS Surprise: {eps_surprise:+.2f}%")
            if extras:
                lines.append(f"  {' | '.join(extras)}")

            lines.append("")

        return [TextContent(type="text", text="\n".join(lines))]

    except Exception as e:
        _raise_if_sensitive(e)
        logger.error(f"Error in custom_screener: {str(e)}")
        raise


@server.tool(structured_output=True)
def relative_strength_screener(
    benchmark_ticker: str = "SPY",
    market_cap: str = "smallover",
    min_price: Union[int, float, str] = 10,
    min_avg_volume: Union[str, int, float] = "o500",
    max_results: int = 30,
    ranking_mode: RankingMode = "classic",
) -> List[TextContent]:
    """Select stocks beating a benchmark on both 3-month and 6-month performance.

    The candidate universe is the union of Finviz's top 500 stocks by 3M
    performance and top 500 by 6M performance under the supplied liquidity
    filters. Exclude the benchmark and rank complete observations by weighted
    excess return in percentage points. Numeric volume inputs are in shares.
    The chart link includes the final selection. Weights are percentages:
    classic (3M/6M) 50/50, short_term and medium_term (1M/3M/6M)
    50/30/20 and 20/40/40 respectively, long_term (3M/6M/12M) 40/30/30.

    Args:
        ranking_mode: classic (default), short_term, medium_term or long_term.
        benchmark_ticker: Benchmark ticker (default SPY).
        market_cap: Finviz market-cap filter (default smallover).
        min_price: Price in dollars or a Finviz price preset (default 10).
        min_avg_volume: Shares, Finviz preset or range in thousands (default o500).
        max_results: Maximum number of ranked stocks to return (1-100, default 30).
    """
    try:
        if not validate_ticker(benchmark_ticker):
            raise ValueError(f"Invalid benchmark_ticker: {benchmark_ticker}")
        if not isinstance(max_results, int) or max_results < 1 or max_results > 100:
            raise ValueError("max_results must be between 1 and 100")

        filters = build_relative_strength_filters(market_cap, min_price, min_avg_volume)
        periods = RS_WEIGHTS[ranking_mode]
        fields = [RS_FIELDS[period][0] for period in periods]
        required = tuple(RS_FIELDS[period][1] for period in periods)
        benchmark = (
            finviz_client.get_stock_fundamentals(benchmark_ticker.upper(), fields) or {}
        )
        try:
            returns = {
                period: float(benchmark[RS_FIELDS[period][0]]) for period in periods
            }
        except (KeyError, TypeError, ValueError, OverflowError):
            raise ValueError(
                f"Could not retrieve {'/'.join(periods)} performance for benchmark {benchmark_ticker}."
            ) from None
        benchmark_extra = returns.get("1M", returns.get("12M"))

        # Fetch each screen lazily, after the benchmark passes validation.
        candidates = (
            row
            for order in ("-perf13w", "-perf26w")
            for row in finviz_screener.screen_stocks_raw(
                filters,
                order=order,
                max_results=500,
                required_columns=required,
            )
        )
        ranked = rank_relative_strength(
            candidates,
            returns["3M"],
            returns["6M"],
            ranking_mode=ranking_mode,
            benchmark_extra=benchmark_extra,
            max_results=max_results,
            benchmark_ticker=benchmark_ticker,
        )
        lines = format_relative_strength_report(
            ranked,
            benchmark_ticker,
            returns["3M"],
            returns["6M"],
            filters,
            ranking_mode=ranking_mode,
            benchmark_extra=benchmark_extra,
        )
        return [TextContent(type="text", text="\n".join(lines))]
    except FinvizError:
        raise
    except Exception as e:
        _raise_if_sensitive(e)
        logger.error(f"Error in relative_strength_screener: {str(e)}")
        raise


@server.tool(structured_output=True)
def kanchi_dividend_screener(
    yield_floor: float = 3.5,
    max_pe: float = 20.0,
    max_pb: float = 2.0,
    max_pe_pb: float = 25.0,
    max_payout_ratio: float = 70.0,
    market_cap: str = "midover",
    min_dividend_growth_3y: float = 5.0,
    exclude_sectors: Optional[List[str]] = None,
    max_results: int = 20,
) -> List[TextContent]:
    """Screen high-dividend stocks using Kanchi-style first-pass criteria.

    This is a Finviz-based first pass: it applies yield, valuation (P/E x P/B),
    payout ratio, market-cap, growth filters and emits simple safety flags.
    Full Kanchi due diligence still requires FCF/adjusted-EPS coverage and
    event/sector-specific checks.

    Args:
        yield_floor: Minimum dividend yield percent (default 3.5).
        max_pe: Maximum P/E ratio (default 20).
        max_pb: Maximum P/B ratio (default 2.0).
        max_pe_pb: Maximum P/E x P/B product (default 25).
        max_payout_ratio: Maximum payout ratio percent (default 70).
        market_cap: Finviz market-cap filter (default midover).
        min_dividend_growth_3y: Minimum 3-year dividend growth percent (default 5).
        exclude_sectors: Optional sectors to exclude.
        max_results: Maximum number of results (1-100, default 20).
    """
    try:
        if not validate_market_cap(market_cap):
            raise ValueError(f"Invalid market_cap: {market_cap}")
        for name, value in (
            ("yield_floor", yield_floor),
            ("max_pe", max_pe),
            ("max_pb", max_pb),
            ("max_pe_pb", max_pe_pb),
            ("max_payout_ratio", max_payout_ratio),
            ("min_dividend_growth_3y", min_dividend_growth_3y),
        ):
            if not isinstance(value, (int, float)) or value <= 0:
                raise ValueError(f"Invalid {name}: {value}")
        if not isinstance(max_results, int) or max_results < 1 or max_results > 100:
            raise ValueError("max_results must be between 1 and 100")
        sectors = list(exclude_sectors or [])
        for sector in sectors:
            if not validate_sector(sector):
                raise ValueError(f"Invalid exclude_sector: {sector}")

        filters = build_kanchi_dividend_filters(
            market_cap,
            float(yield_floor),
            float(max_pe),
            float(max_pb),
            float(min_dividend_growth_3y),
        )
        rows = finviz_screener.screen_stocks_raw(
            filters, order="-dividendyield", max_results=500
        )
        ranked = rank_kanchi_dividends(
            rows,
            yield_floor=float(yield_floor),
            max_pe=float(max_pe),
            max_pb=float(max_pb),
            max_pe_pb=float(max_pe_pb),
            max_payout_ratio=float(max_payout_ratio),
            exclude_sectors=sectors,
            max_results=max_results,
        )
        lines = format_kanchi_dividend_report(
            ranked,
            filters,
            yield_floor=float(yield_floor),
            max_pe=float(max_pe),
            max_pb=float(max_pb),
            max_pe_pb=float(max_pe_pb),
            max_payout_ratio=float(max_payout_ratio),
        )
        return [TextContent(type="text", text="\n".join(lines))]
    except FinvizError:
        raise
    except Exception as e:
        _raise_if_sensitive(e)
        logger.error(f"Error in kanchi_dividend_screener: {str(e)}")
        raise


@server.tool(structured_output=True)
def dividend_growth_pullback_screener(
    min_yield: float = 1.5,
    max_yield: float = 3.0,
    min_dividend_growth_3y: float = 12.0,
    max_rsi: float = 40.0,
    min_eps_growth_3y: float = 5.0,
    min_sales_growth_3y: float = 5.0,
    market_cap: str = "midover",
    max_results: int = 30,
) -> List[TextContent]:
    """Screen dividend growth stocks experiencing an RSI pullback.

    This is a Finviz approximation of the dividend-growth-pullback workflow:
    Finviz enforces yield, 3Y dividend growth, 3Y EPS/sales growth, and RSI;
    the report scores financial quality, technical pullback, and valuation.

    Args:
        min_yield: Minimum dividend yield percent (default 1.5).
        max_yield: Maximum dividend yield percent (default 3.0).
        min_dividend_growth_3y: Minimum 3Y dividend growth percent (default 12).
        max_rsi: Maximum RSI(14) (default 40).
        min_eps_growth_3y: Minimum 3Y EPS growth percent (default 5).
        min_sales_growth_3y: Minimum 3Y sales growth percent (default 5).
        market_cap: Finviz market-cap filter (default midover).
        max_results: Maximum results (1-100, default 30).
    """
    try:
        if not validate_market_cap(market_cap):
            raise ValueError(f"Invalid market_cap: {market_cap}")
        for name, value in (
            ("min_yield", min_yield),
            ("max_yield", max_yield),
            ("min_dividend_growth_3y", min_dividend_growth_3y),
            ("max_rsi", max_rsi),
            ("min_eps_growth_3y", min_eps_growth_3y),
            ("min_sales_growth_3y", min_sales_growth_3y),
        ):
            if not isinstance(value, (int, float)) or value <= 0:
                raise ValueError(f"Invalid {name}: {value}")
        if min_yield >= max_yield:
            raise ValueError("min_yield must be less than max_yield")
        if max_rsi > 100:
            raise ValueError("max_rsi must be <= 100")
        if not isinstance(max_results, int) or max_results < 1 or max_results > 100:
            raise ValueError("max_results must be between 1 and 100")

        filters = build_dividend_growth_pullback_filters(
            market_cap,
            float(min_yield),
            float(max_yield),
            float(min_dividend_growth_3y),
            float(max_rsi),
            float(min_eps_growth_3y),
            float(min_sales_growth_3y),
        )
        rows = finviz_screener.screen_stocks_raw(filters, order="rsi", max_results=500)
        ranked = rank_dividend_growth_pullbacks(
            rows,
            min_yield=float(min_yield),
            max_yield=float(max_yield),
            max_rsi=float(max_rsi),
            max_results=max_results,
        )
        lines = format_dividend_growth_pullback_report(
            ranked,
            filters,
            min_yield=float(min_yield),
            max_yield=float(max_yield),
            max_rsi=float(max_rsi),
        )
        return [TextContent(type="text", text="\n".join(lines))]
    except FinvizError:
        raise
    except Exception as e:
        _raise_if_sensitive(e)
        logger.error(f"Error in dividend_growth_pullback_screener: {str(e)}")
        raise


@server.tool(structured_output=True)
def canslim_screener(
    market_cap: str = "smallover",
    min_price: float = 10.0,
    min_avg_volume: str = "o500",
    min_eps_growth_qtr: float = 18.0,
    min_eps_growth_annual: float = 25.0,
    min_score: float = 50.0,
    benchmark_ticker: str = "SPY",
    max_results: int = 20,
) -> List[TextContent]:
    """Score US stocks using a Finviz approximation of CANSLIM.

    Components: Current Earnings, Annual Growth, Newness, Supply/Demand,
    Leadership vs benchmark, Institutional sponsorship, Market Direction.
    The full FMP-based skill uses more historical data; this tool uses the
    Finviz snapshot and reports the approximation transparently.

    Args:
        market_cap: Finviz market-cap filter (default smallover).
        min_price: Minimum stock price (default 10).
        min_avg_volume: Finviz average-volume filter (default o500).
        min_eps_growth_qtr: Minimum quarterly EPS growth filter percent (default 18).
        min_eps_growth_annual: Minimum 5Y EPS growth filter percent (default 25).
        min_score: Minimum composite score (default 50).
        benchmark_ticker: Benchmark ticker for L and M components (default SPY).
        max_results: Maximum results (1-100, default 20).
    """
    try:
        if not validate_market_cap(market_cap):
            raise ValueError(f"Invalid market_cap: {market_cap}")
        if not validate_price_range(min_price, None):
            raise ValueError(f"Invalid min_price: {min_price}")
        if not validate_volume(min_avg_volume):
            raise ValueError(f"Invalid min_avg_volume: {min_avg_volume}")
        if not validate_ticker(benchmark_ticker):
            raise ValueError(f"Invalid benchmark_ticker: {benchmark_ticker}")
        for name, value in (
            ("min_eps_growth_qtr", min_eps_growth_qtr),
            ("min_eps_growth_annual", min_eps_growth_annual),
            ("min_score", min_score),
        ):
            if not isinstance(value, (int, float)) or value < 0:
                raise ValueError(f"Invalid {name}: {value}")
        if min_score > 100:
            raise ValueError("min_score must be <= 100")
        if not isinstance(max_results, int) or max_results < 1 or max_results > 100:
            raise ValueError("max_results must be between 1 and 100")

        benchmark = finviz_client.get_stock_fundamentals(
            benchmark_ticker.upper(),
            [
                "price",
                "sma_50",
                "sma_200",
                "performance_3m",
                "performance_6m",
                "performance_1y",
            ],
        )
        if not benchmark:
            raise ValueError(
                f"Could not retrieve benchmark data for {benchmark_ticker}."
            )
        market = calculate_market_direction(benchmark)
        benchmark_perf = {
            "performance_3m": benchmark.get("performance_3m"),
            "performance_6m": benchmark.get("performance_6m"),
            "performance_1y": benchmark.get("performance_1y"),
        }
        filters = build_canslim_filters(
            market_cap,
            float(min_price),
            min_avg_volume,
            float(min_eps_growth_qtr),
            float(min_eps_growth_annual),
        )
        rows = finviz_screener.screen_stocks_raw(
            filters, order="-epsqoq", max_results=500
        )
        ranked = rank_canslim(
            rows,
            benchmark_perf=benchmark_perf,
            market_score=market.score,
            min_score=float(min_score),
            max_results=max_results,
        )
        lines = format_canslim_report(
            ranked,
            filters,
            market,
            min_score=float(min_score),
        )
        return [TextContent(type="text", text="\n".join(lines))]
    except FinvizError:
        raise
    except Exception as e:
        _raise_if_sensitive(e)
        logger.error(f"Error in canslim_screener: {str(e)}")
        raise


@server.tool(structured_output=True)
def earnings_trade_analyzer(
    lookback_days: int = 2,
    market_cap: str = "smallover",
    min_price: float = 10.0,
    min_avg_volume: str = "o500",
    min_score: float = 0.0,
    max_results: int = 30,
) -> List[TextContent]:
    """Score recent post-earnings stocks with a 5-factor model.

    Finviz approximation of the earnings-trade-analyzer: Gap Size 25%,
    Pre-Earnings Trend 30%, Volume Trend 20%, MA200 15%, MA50 10%.
    Gap uses Finviz Gap when available, otherwise 1-week performance as a
    proxy; volume uses relative volume; MA positions use Finviz relative SMA
    columns. Grades A/B/C/D use the source thresholds 85/70/55.

    Args:
        lookback_days: Earnings lookback calendar days (1-7, default 2).
        market_cap: Finviz market-cap filter (default smallover).
        min_price: Minimum stock price (default 10).
        min_avg_volume: Finviz average-volume filter (default o500).
        min_score: Minimum composite score (default 0).
        max_results: Maximum results (1-100, default 30).
    """
    try:
        if not validate_market_cap(market_cap):
            raise ValueError(f"Invalid market_cap: {market_cap}")
        if not validate_price_range(min_price, None):
            raise ValueError(f"Invalid min_price: {min_price}")
        if not validate_volume(min_avg_volume):
            raise ValueError(f"Invalid min_avg_volume: {min_avg_volume}")
        if not isinstance(lookback_days, int) or lookback_days < 1 or lookback_days > 7:
            raise ValueError("lookback_days must be between 1 and 7")
        if not isinstance(min_score, (int, float)) or min_score < 0 or min_score > 100:
            raise ValueError("min_score must be between 0 and 100")
        if not isinstance(max_results, int) or max_results < 1 or max_results > 100:
            raise ValueError("max_results must be between 1 and 100")

        as_of = datetime.now(ZoneInfo("America/New_York")).date()
        filters = build_earnings_trade_filters(
            market_cap,
            float(min_price),
            min_avg_volume,
            as_of=as_of,
            lookback_days=lookback_days,
        )
        rows = finviz_screener.screen_stocks_raw(
            filters, order="-change", max_results=500
        )
        recent = filter_recent_earnings(
            rows,
            as_of=as_of,
            lookback_days=lookback_days,
        )
        ranked = rank_earnings_trades(
            recent,
            min_score=float(min_score),
            max_results=max_results,
        )
        lines = format_earnings_trade_report(
            ranked,
            filters,
            lookback_days=lookback_days,
            min_score=float(min_score),
        )
        return [TextContent(type="text", text="\n".join(lines))]
    except FinvizError:
        raise
    except Exception as e:
        _raise_if_sensitive(e)
        logger.error(f"Error in earnings_trade_analyzer: {str(e)}")
        raise


@server.tool(structured_output=True)
def garp_screener(
    market_cap: str = "midover",
    min_price: float = 10.0,
    min_avg_volume: str = "o500",
    max_forward_pe: float = 25.0,
    max_peg: float = 2.0,
    max_pfcf: float = 40.0,
    min_eps_growth_next_y: float = 12.0,
    min_eps_growth_next_5y: float = 10.0,
    min_sales_growth_5y: float = 5.0,
    min_roe: float = 10.0,
    min_profit_margin: float = 5.0,
    max_debt_to_equity: float = 2.0,
    min_score: float = 60.0,
    max_results: int = 20,
) -> List[TextContent]:
    """Screen GARP / undervalued-growth stocks using Finviz fundamentals.

    This is a Finviz approximation of the us-undervalued-growth-screener:
    it scores growth, valuation, and financial quality from the Finviz
    snapshot. It does not perform FMP forward-estimate, SEC, SBC, or
    cycle-normalization deep dives. Missing P/FCF is flagged and omitted
    from valuation scoring. Reported P/FCF must be finite, positive and
    at or below max_pfcf.

    Args:
        market_cap: Finviz market-cap filter (default midover).
        min_price: Minimum stock price (default 10).
        min_avg_volume: Finviz average-volume filter (default o500).
        max_forward_pe: Maximum forward P/E (default 25).
        max_peg: Maximum PEG (default 2.0).
        max_pfcf: Maximum P/FCF (default 40).
        min_eps_growth_next_y: Minimum next-year EPS growth percent (default 12).
        min_eps_growth_next_5y: Minimum next-5Y EPS growth percent (default 10).
        min_sales_growth_5y: Minimum 5Y sales growth percent (default 5).
        min_roe: Minimum ROE percent (default 10).
        min_profit_margin: Minimum profit margin percent (default 5).
        max_debt_to_equity: Maximum debt/equity (default 2.0).
        min_score: Minimum composite score (default 60).
        max_results: Maximum results (1-100, default 20).
    """
    try:
        if not validate_market_cap(market_cap):
            raise ValueError(f"Invalid market_cap: {market_cap}")
        if not validate_price_range(min_price, None):
            raise ValueError(f"Invalid min_price: {min_price}")
        if not validate_volume(min_avg_volume):
            raise ValueError(f"Invalid min_avg_volume: {min_avg_volume}")
        for name, value in (
            ("max_forward_pe", max_forward_pe),
            ("max_peg", max_peg),
            ("max_pfcf", max_pfcf),
            ("min_eps_growth_next_y", min_eps_growth_next_y),
            ("min_eps_growth_next_5y", min_eps_growth_next_5y),
            ("min_sales_growth_5y", min_sales_growth_5y),
            ("min_roe", min_roe),
            ("min_profit_margin", min_profit_margin),
            ("max_debt_to_equity", max_debt_to_equity),
            ("min_score", min_score),
        ):
            if not isinstance(value, (int, float)) or value < 0:
                raise ValueError(f"Invalid {name}: {value}")
        if min_score > 100:
            raise ValueError("min_score must be <= 100")
        if not isinstance(max_results, int) or max_results < 1 or max_results > 100:
            raise ValueError("max_results must be between 1 and 100")

        filters = build_garp_filters(
            market_cap,
            float(min_price),
            min_avg_volume,
            float(min_eps_growth_next_y),
            float(min_eps_growth_next_5y),
            float(min_sales_growth_5y),
        )
        rows = finviz_screener.screen_stocks_raw(
            filters, order="-epsyoy1", max_results=500
        )
        ranked = rank_garp(
            rows,
            max_forward_pe=float(max_forward_pe),
            max_peg=float(max_peg),
            max_pfcf=float(max_pfcf),
            min_eps_growth_next_y=float(min_eps_growth_next_y),
            min_eps_growth_next_5y=float(min_eps_growth_next_5y),
            min_sales_growth_5y=float(min_sales_growth_5y),
            min_roe=float(min_roe),
            min_profit_margin=float(min_profit_margin),
            max_debt_to_equity=float(max_debt_to_equity),
            min_score=float(min_score),
            max_results=max_results,
        )
        lines = format_garp_report(
            ranked,
            filters,
            max_forward_pe=float(max_forward_pe),
            max_peg=float(max_peg),
            max_pfcf=float(max_pfcf),
            min_score=float(min_score),
        )
        return [TextContent(type="text", text="\n".join(lines))]
    except FinvizError:
        raise
    except Exception as e:
        _raise_if_sensitive(e)
        logger.error(f"Error in garp_screener: {str(e)}")
        raise


@server.tool(structured_output=True)
def institutional_flow_tracker(
    direction: str = "accumulation",
    market_cap: str = "midover",
    min_price: float = 10.0,
    min_avg_volume: str = "o500",
    min_change_percent: float = 5.0,
    min_ownership: float = 10.0,
    max_ownership: float = 90.0,
    min_ipo_age_days: int = 365,
    max_results: int = 20,
) -> List[TextContent]:
    """Screen stocks by Finviz institutional-ownership flow snapshot.

    This is a Finviz approximation of the institutional-flow-tracker:
    it uses Institutional Transactions, Institutional Ownership, and Insider
    Transactions. It is not a 13F quarter-over-quarter ownership-change
    analysis and has no holder-level or multi-quarter trend data.

    Args:
        direction: accumulation, distribution, or all (default accumulation).
            In all mode, accumulation and distribution rows are interleaved by
            strength so neither side is crowded out by the result limit.
        market_cap: Finviz market-cap filter (default midover).
        min_price: Minimum stock price (default 10).
        min_avg_volume: Finviz average-volume filter (default o500).
        min_change_percent: Minimum absolute institutional transaction percent (default 5).
        min_ownership: Minimum institutional ownership percent (default 10).
        max_ownership: Maximum institutional ownership percent (default 90).
        min_ipo_age_days: Minimum IPO age in calendar days (default 365; use 0 to include recent IPOs).
        max_results: Maximum results (1-100, default 20).
    """
    try:
        if direction not in ("accumulation", "distribution", "all"):
            raise ValueError("direction must be accumulation, distribution, or all")
        if not validate_market_cap(market_cap):
            raise ValueError(f"Invalid market_cap: {market_cap}")
        if not validate_price_range(min_price, None):
            raise ValueError(f"Invalid min_price: {min_price}")
        if not validate_volume(min_avg_volume):
            raise ValueError(f"Invalid min_avg_volume: {min_avg_volume}")
        for name, value in (
            ("min_change_percent", min_change_percent),
            ("min_ownership", min_ownership),
            ("max_ownership", max_ownership),
        ):
            if not isinstance(value, (int, float)) or value < 0:
                raise ValueError(f"Invalid {name}: {value}")
        if min_ownership >= max_ownership:
            raise ValueError("min_ownership must be less than max_ownership")
        if (
            not isinstance(min_ipo_age_days, int)
            or min_ipo_age_days < 0
            or min_ipo_age_days > 3650
        ):
            raise ValueError("min_ipo_age_days must be between 0 and 3650")
        if not isinstance(max_results, int) or max_results < 1 or max_results > 100:
            raise ValueError("max_results must be between 1 and 100")

        filters = build_institutional_flow_filters(
            market_cap,
            float(min_price),
            min_avg_volume,
        )
        orders = ["-insttrans"] if direction == "accumulation" else ["insttrans"]
        if direction == "all":
            orders = ["-insttrans", "insttrans"]
        candidates: Dict[str, Any] = {}
        for order in orders:
            for row in finviz_screener.screen_stocks_raw(
                filters, order=order, max_results=500
            ):
                candidates.setdefault(row.ticker, row)
        ranked = rank_institutional_flows(
            candidates.values(),
            direction=direction,
            min_change_percent=float(min_change_percent),
            min_ownership=float(min_ownership),
            max_ownership=float(max_ownership),
            max_results=max_results,
            min_ipo_age_days=min_ipo_age_days,
            as_of=datetime.now(ZoneInfo("America/New_York")).date(),
        )
        lines = format_institutional_flow_report(
            ranked,
            filters,
            direction=direction,
            min_change_percent=float(min_change_percent),
            min_ownership=float(min_ownership),
            max_ownership=float(max_ownership),
            min_ipo_age_days=min_ipo_age_days,
        )
        return [TextContent(type="text", text="\n".join(lines))]
    except FinvizError:
        raise
    except Exception as e:
        _raise_if_sensitive(e)
        logger.error(f"Error in institutional_flow_tracker: {str(e)}")
        raise


if __name__ == "__main__":
    cli_main()
