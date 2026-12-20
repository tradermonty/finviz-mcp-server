import csv
import logging
import math
import os
import re
import time
from io import StringIO
from typing import Any, Dict, List, Optional, Union

import pandas as pd
import requests
from dotenv import load_dotenv

from ..constants import FINVIZ_COMPREHENSIVE_FIELD_MAPPING
from ..models import StockData
from ..utils.diagnostics import (
    credential_values,
    sanitize_diagnostics,
    sanitize_exception,
)
from .filter_builder import FinvizFilterBuilderMixin

# 環境変数の読み込み
load_dotenv()

logger = logging.getLogger(__name__)


def _normalize_field_name(name: str) -> str:
    return (
        name.lower()
        .replace(" ", "_")
        .replace("/", "_")
        .replace("(", "")
        .replace(")", "")
        .replace(".", "")
        .replace("-", "_")
        .replace("%", "percent")
    )


def _build_fundamental_field_aliases() -> Dict[str, str]:
    aliases: Dict[str, str] = {}
    for field, info in FINVIZ_COMPREHENSIVE_FIELD_MAPPING.items():
        if isinstance(info, dict):
            csv_name = info.get("csv_name")
            if isinstance(csv_name, str) and csv_name:
                aliases[field] = _normalize_field_name(csv_name)
    aliases.update(
        {
            "roi": aliases.get("roic", "return_on_invested_capital"),
            "debt_equity": aliases.get("debt_to_equity", "total_debt_equity"),
            "book_value": aliases.get("book_value_per_share", "book_sh"),
            "performance_week": aliases.get("performance_1w", "performance_week"),
            "performance_month": aliases.get("performance_1m", "performance_month"),
            "expense_ratio": "net_expense_ratio",
            "aum": aliases.get("aum", "assets_under_management"),
            "nav": aliases.get("nav", "net_asset_value"),
            "nav_percent": aliases.get("nav_percent", "net_asset_value_percent"),
        }
    )
    return aliases


_FUNDAMENTAL_FIELD_ALIASES = _build_fundamental_field_aliases()


class FinvizError(RuntimeError):
    """A safe-to-display Finviz failure."""


class FinvizRequestError(FinvizError):
    """A request failed; diagnostic text has been sanitized."""


class FinvizDataError(FinvizError):
    """The provider returned data that violates the requested product contract."""


class FinvizAuthenticationError(FinvizError):
    """Finviz Elite credentials are missing or could not authorize an export."""


class FinvizClient(FinvizFilterBuilderMixin):
    """Finviz APIクライアントの基本クラス"""

    DEFAULT_RATE_LIMIT_REQUESTS_PER_MINUTE = 100
    BASE_URL = "https://elite.finviz.com"
    EXPORT_URL = f"{BASE_URL}/export/screener"
    GROUPS_EXPORT_URL = f"{BASE_URL}/grp_export.ashx"
    NEWS_EXPORT_URL = f"{BASE_URL}/news_export.ashx"
    QUOTE_EXPORT_URL = f"{BASE_URL}/quote_export.ashx"

    def __init__(self, api_key: Optional[str] = None):
        """
        初期化

        Args:
            api_key: Finviz Elite API キー（環境変数FINVIZ_API_KEYからも取得可能）
        """
        self.api_key = api_key or os.getenv("FINVIZ_API_KEY")
        self.session = requests.Session()
        self.rate_limit_delay = self._rate_limit_delay_from_env()

        # ヘッダーの設定
        self.headers = {
            "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36"
        }
        self.session.headers.update(self.headers)

    @classmethod
    def _rate_limit_delay_from_env(cls) -> float:
        raw = (os.getenv("RATE_LIMIT_REQUESTS_PER_MINUTE") or "").strip()
        if not raw:
            return 60.0 / cls.DEFAULT_RATE_LIMIT_REQUESTS_PER_MINUTE
        try:
            requests_per_minute = float(raw)
        except ValueError:
            logger.warning(
                "Invalid RATE_LIMIT_REQUESTS_PER_MINUTE=%r; using default", raw
            )
            return 60.0 / cls.DEFAULT_RATE_LIMIT_REQUESTS_PER_MINUTE
        if not math.isfinite(requests_per_minute) or requests_per_minute <= 0:
            logger.warning(
                "RATE_LIMIT_REQUESTS_PER_MINUTE must be finite and positive; using default"
            )
            return 60.0 / cls.DEFAULT_RATE_LIMIT_REQUESTS_PER_MINUTE
        delay = 60.0 / requests_per_minute
        # time.sleep converts seconds to signed 64-bit nanoseconds.
        if not 0 < delay < (2**63 - 1) / 1e9:
            logger.warning("Rate limit delay outside sleep range; using default")
            return 60.0 / cls.DEFAULT_RATE_LIMIT_REQUESTS_PER_MINUTE
        return delay

    def _require_api_key(self) -> str:
        # Check at request time so EDGAR and server startup remain independent.
        api_key = (self.api_key or "").strip() or (
            os.getenv("FINVIZ_API_KEY") or ""
        ).strip()
        if not api_key:
            raise FinvizAuthenticationError(
                "FINVIZ_API_KEY is required for all Finviz tools. "
                "Set a valid Finviz Elite API key in your environment."
            )
        return api_key

    def _safe_error(self, error: BaseException) -> str:
        return sanitize_exception(error, (self.api_key or "",))

    @staticmethod
    def _check_export_response(response: requests.Response) -> None:
        if response.status_code in (401, 403):
            raise FinvizAuthenticationError(
                "Finviz authorization failed (HTTP 401/403); the API key was "
                "rejected or lacks Finviz Elite access. Check FINVIZ_API_KEY "
                "and your Finviz Elite subscription."
            )
        # Keep HTTP failures in the normal retry path before checking HTML.
        response.raise_for_status()
        if re.match(
            r"(?:\s|<!--[\s\S]*?-->)*(?:<!doctype\s+html\b|<html\b)",
            response.text.lstrip("\ufeff"),
            re.IGNORECASE,
        ):
            raise FinvizAuthenticationError(
                "Finviz returned HTML instead of CSV (login page); authentication "
                "may have failed or the API key was rejected. Check FINVIZ_API_KEY "
                "and your Finviz Elite subscription."
            )

    def _make_request(
        self, url: str, params: Optional[Dict[str, Any]] = None, retries: int = 3
    ) -> requests.Response:
        """
        HTTPリクエストを実行

        Args:
            url: リクエストURL
            params: パラメータ
            retries: リトライ回数

        Returns:
            Response オブジェクト
        """
        secrets = tuple(s for s in (self.api_key, *credential_values(params)) if s)
        diagnostic = sanitize_diagnostics({"endpoint": url, "params": params}, secrets)
        for attempt in range(retries):
            try:
                # レート制限対応
                time.sleep(self.rate_limit_delay)

                response = self.session.get(url, params=params, timeout=30)
                self._check_export_response(response)

                logger.debug("Request successful: %s", diagnostic)
                return response

            except requests.exceptions.RequestException as e:
                message = sanitize_diagnostics(str(e), secrets)
                logger.warning(
                    "Request failed (attempt %s/%s): %s; %s",
                    attempt + 1,
                    retries,
                    diagnostic,
                    message,
                )
                if attempt == retries - 1:
                    raise FinvizRequestError(
                        f"Finviz request failed: {diagnostic}; {message}"
                    ) from None
                time.sleep(2**attempt)  # 指数バックオフ

        raise Exception("Max retries exceeded")

    # Explicit selections avoid depending on saved custom-view settings.
    # IDs are scoped by Finviz's product; ETF 0..128 includes AUM and expenses.
    SCREENER_COLUMNS = ",".join(str(i) for i in range(129))
    ETF_COLUMNS = ",".join(str(i) for i in range(150))

    @staticmethod
    def _screen_product(filters: Dict[str, Any]) -> str:
        product = filters.get("instrument_type", "stocks")
        if not isinstance(product, str) or product not in ("stocks", "etf"):
            raise FinvizDataError("instrument_type must be stocks or etf")
        return product

    @staticmethod
    def _read_screener_csv(text: str, product: str) -> pd.DataFrame:
        try:
            reader = csv.reader(StringIO(text.lstrip("\ufeff")), strict=True)
            headers = next(reader)
            ticker_index = headers.index("Ticker") if "Ticker" in headers else None
            tickers = []
            for row in reader:
                if not row:
                    continue
                if len(row) != len(headers):
                    raise FinvizDataError("Finviz screener returned malformed CSV rows")
                if ticker_index is not None:
                    tickers.append(row[ticker_index])
        except (StopIteration, csv.Error):
            raise FinvizDataError("Finviz screener returned no CSV headers") from None
        required = {"Ticker", "Company", "Price"}
        if product == "etf":
            required.update(
                {"Security Type", "Assets Under Management", "Net Expense Ratio"}
            )
        else:
            required.update({"Sector", "Industry"})
        if len(headers) != len(set(headers)):
            raise FinvizDataError("Finviz screener returned duplicate CSV headers")
        missing = required - set(headers)
        if missing:
            raise FinvizDataError(
                "Finviz "
                + product
                + " export missing required columns: "
                + ", ".join(sorted(missing))
            )
        try:
            df = pd.read_csv(StringIO(text))
        except (pd.errors.ParserError, pd.errors.EmptyDataError):
            raise FinvizDataError("Finviz screener returned malformed CSV") from None
        if len(df) != len(tickers):
            raise FinvizDataError("Finviz screener CSV row alignment failed")
        # Preserve identifiers from the validated CSV independently of pandas'
        # version-specific NA handling. Other columns retain normal inference.
        # Empty/whitespace tickers still fail the validation below.
        df["Ticker"] = tickers
        if not df.empty:
            if (
                df["Ticker"].isna().any()
                or df["Ticker"].astype(str).str.strip().eq("").any()
            ):
                raise FinvizDataError("Finviz screener returned a missing ticker")
            if df["Ticker"].astype(str).str.upper().duplicated().any():
                raise FinvizDataError("Finviz screener returned duplicate tickers")
            if product == "etf":
                kinds = df["Security Type"].fillna("").astype(str)
                if not kinds.isin(
                    {
                        "Exchange Traded Fund",
                        "Closed-End Fund - Debt",
                        "Closed-End Fund - Equity",
                        "Closed-End Fund - Foreign",
                    }
                ).all():
                    raise FinvizDataError(
                        "Finviz ETF export returned a non-ETF security type"
                    )
                for column in ("Assets Under Management", "Net Expense Ratio"):
                    numeric = pd.to_numeric(
                        df.loc[kinds == "Exchange Traded Fund", column]
                        .astype(str)
                        .str.rstrip("%"),
                        errors="coerce",
                    )
                    if numeric.isna().any():
                        logger.warning(
                            "Finviz ETF export has %s rows with missing/invalid %s; "
                            "incomplete rows are excluded from ETF ranking",
                            int(numeric.isna().sum()),
                            column,
                        )
            elif (
                "Security Type" in df
                and df["Security Type"]
                .astype(str)
                .str.startswith("Exchange Traded ")
                .any()
            ):
                raise FinvizDataError("Finviz stock export returned an ETF")
        return df

    def _fetch_ticker_fundamentals(self, params: Dict[str, Any]) -> pd.DataFrame:
        """Resolve mixed ticker lists without assuming that unknown symbols are stocks.

        Query stocks first, then query ETFs only for symbols absent there. Merge
        by ticker in caller order. Unresolved symbols remain absent (no data).
        """
        tickers = list(
            dict.fromkeys(
                t.strip().upper() for t in params["t"].split(",") if t.strip()
            )
        )
        if not tickers:
            return pd.DataFrame()
        frames = []
        missing = tickers
        for product in ("stocks", "etf"):
            if not missing:
                break
            request_params = dict(
                params,
                type=product,
                t=",".join(missing),
                c=(
                    self.ETF_COLUMNS
                    if product == "etf"
                    else params.get("c", self.SCREENER_COLUMNS)
                ),
            )
            frame = self._fetch_csv_from_url(self.EXPORT_URL, request_params)
            if not frame.empty:
                returned = frame["Ticker"].astype(str).str.upper()
                if not set(returned).issubset(missing):
                    raise FinvizDataError(
                        "Finviz ticker export returned an unrequested symbol"
                    )
                frame = frame.copy()
                frame["Ticker"] = returned
                frames.append(frame)
                missing = [t for t in missing if t not in set(returned)]
        if not frames:
            return pd.DataFrame()
        combined = pd.concat(frames, ignore_index=True, sort=False)
        return (
            combined.set_index("Ticker")
            .loc[[t for t in tickers if t in set(combined["Ticker"])]]
            .reset_index()
        )

    def _clean_numeric_value(self, value: str) -> Optional[Union[float, int]]:
        """
        数値文字列をクリーンアップして数値に変換

        Args:
            value: 文字列値

        Returns:
            数値またはNone
        """
        if not value or value == "-" or value == "N/A":
            return None

        # パーセント記号を削除
        if value.endswith("%"):
            try:
                return float(value[:-1])
            except ValueError:
                return None

        # 通貨記号を削除
        if value.startswith("$"):
            value = value[1:]

        # カンマを削除
        value = value.replace(",", "")

        # 単位を処理 (B = billion, M = million, K = thousand)
        multipliers = {"B": 1e9, "M": 1e6, "K": 1e3}
        for suffix, multiplier in multipliers.items():
            if value.endswith(suffix):
                try:
                    return float(value[:-1]) * multiplier
                except ValueError:
                    return None

        # 普通の数値として処理
        try:
            if "." in value:
                return float(value)
            else:
                return int(value)
        except ValueError:
            return None

    def get_stock_data(
        self, ticker: str, fields: Optional[List[str]] = None
    ) -> Optional[StockData]:
        """
        個別銘柄のデータを取得（CSV export使用）

        Args:
            ticker: 銘柄ティッカー
            fields: 取得するフィールドのリスト（Noneの場合は全フィールド）

        Returns:
            StockData オブジェクトまたはNone
        """
        try:
            params = {"t": ticker}

            # CSVから銘柄データを取得
            df = self._fetch_csv_from_url(self.QUOTE_EXPORT_URL, params)

            if df.empty:
                logger.warning(f"No data returned for ticker: {ticker}")
                return None

            # CSVの最初の行からStockDataオブジェクトを作成
            first_row = df.iloc[0]
            stock_data = self._parse_stock_data_from_csv(first_row)

            logger.info(f"Successfully retrieved data for {ticker}")
            return stock_data

        except FinvizError:
            raise
        except Exception as e:
            logger.error(f"Error retrieving data for {ticker}: {self._safe_error(e)}")
            return None

    def screen_stocks(self, filters: Dict[str, Any]) -> List[StockData]:
        """
        株式スクリーニングを実行（CSV export使用）

        Args:
            filters: スクリーニングフィルタ

        Returns:
            StockData オブジェクトのリスト
        """
        try:
            # CSVデータを取得
            df = self._fetch_csv_data(filters)

            if df.empty:
                logger.warning("No data returned from CSV export")
                return []

            # CSVデータからStockDataオブジェクトのリストに変換
            stocks = []
            total_rows = len(df)

            # 大量データの場合は進捗をログ出力
            log_interval = max(1, total_rows // 10) if total_rows > 100 else total_rows

            for idx, (_, row) in enumerate(df.iterrows()):
                try:
                    stock_data = self._parse_stock_data_from_csv(row)
                    stocks.append(stock_data)

                    # 進捗ログ（大量データの場合のみ）
                    if total_rows > 100 and (idx + 1) % log_interval == 0:
                        logger.info(
                            f"Processing stocks: {idx + 1}/{total_rows} ({((idx + 1)/total_rows*100):.1f}%)"
                        )

                except Exception as e:
                    logger.warning(
                        f"Failed to parse stock data from CSV row {idx + 1}: {self._safe_error(e)}"
                    )
                    continue

            logger.info(f"Successfully screened {len(stocks)} stocks using CSV export")
            return stocks

        except FinvizError:
            raise
        except Exception as e:
            logger.error(f"Error in stock screening: {self._safe_error(e)}")
            return []

    def screen_stocks_raw(
        self,
        filters: str,
        signal: Optional[str] = None,
        order: Optional[str] = None,
        max_results: Optional[int] = None,
        *,
        required_columns: tuple[str, ...] = (),
    ) -> List[StockData]:
        """
        Screen stocks using raw FinViz filter codes, bypassing _convert_filters_to_finviz().

        Args:
            filters: Pre-validated, normalized comma-separated FinViz filter string
                     (e.g. "cap_small,fa_div_o3,fa_pe_u20").
            signal: Optional FinViz signal (e.g. "ta_topgainers").
            order: Optional sort order (e.g. "-marketcap" for descending market cap).
            max_results: Maximum number of results (1-500). None means no limit.
            required_columns: Additional CSV headers required by this screen.

        Returns:
            List of StockData objects.
        """
        try:
            if any(
                "exchangetradedfund" in token.lower() for token in filters.split(",")
            ):
                raise FinvizDataError(
                    "custom_screener is stock-only; use etf_screener for ETFs"
                )
            all_columns = ",".join(str(i) for i in range(129))
            params = {
                "v": "151",
                "f": filters,
                "c": all_columns,
            }

            if signal:
                params["s"] = signal
            if order:
                params["o"] = order

            # Server-side result limit
            effective_max = None
            if max_results is not None:
                effective_max = max(1, min(max_results, 500))
                params["ar"] = str(effective_max)

            df = self._fetch_csv_from_url(self.EXPORT_URL, params)

            missing = set(required_columns).difference(df.columns)
            if missing:
                raise FinvizDataError(
                    f"Finviz stock export ({order or 'default'}) missing required columns: "
                    + ", ".join(sorted(missing))
                )
            if df.empty:
                logger.warning("No data returned from raw CSV export")
                return []

            # Client-side limit as fallback
            if effective_max is not None and len(df) > effective_max:
                df = df.head(effective_max)

            stocks = []
            for _, row in df.iterrows():
                try:
                    stock_data = self._parse_stock_data_from_csv(row)
                    stocks.append(stock_data)
                except Exception as e:
                    logger.warning(
                        f"Failed to parse stock data from raw CSV row: {self._safe_error(e)}"
                    )
                    continue

            if required_columns and not stocks:
                raise FinvizDataError(
                    "No readable rows in non-empty Finviz stock export"
                )
            logger.info(f"Successfully screened {len(stocks)} stocks using raw filters")
            return stocks

        except FinvizError:
            raise
        except Exception as e:
            if required_columns:
                raise FinvizDataError(
                    f"Failed to read Finviz stock export: {self._safe_error(e)}"
                ) from None
            logger.error(f"Error in raw stock screening: {self._safe_error(e)}")
            return []

    def _fetch_csv_data(self, filters: Dict[str, Any]) -> pd.DataFrame:
        """
        FinvizからCSVデータを取得

        Args:
            filters: スクリーニングフィルタ

        Returns:
            pandas DataFrame
        """
        try:
            # フィルタをFinviz形式に変換
            finviz_params = self._convert_filters_to_finviz(filters)

            # CSV export用のパラメータを追加
            finviz_params["ft"] = "4"
            finviz_params["type"] = self._screen_product(filters)
            finviz_params["c"] = (
                self.ETF_COLUMNS
                if finviz_params["type"] == "etf"
                else self.SCREENER_COLUMNS
            )  # CSV形式を指定

            # 結果数制限（max_resultsに基づく）
            if "max_results" in filters:
                finviz_params["ar"] = str(
                    min(filters["max_results"], 1000)
                )  # 最大1000に制限

            finviz_params["auth"] = self._require_api_key()

            # CSV データを取得
            logger.info(
                f"Finviz CSV export URL: "
                f"{sanitize_diagnostics(self.EXPORT_URL, (self.api_key or '',))}"
            )
            response = self._make_request(self.EXPORT_URL, finviz_params)

            self._check_export_response(response)

            # CSVをDataFrameに変換
            df = self._read_screener_csv(response.text, finviz_params["type"])
            if finviz_params["type"] == "etf" and not df.empty:
                # The ETF product also contains closed-end funds. Only ETFs
                # with ranking data may enter the ETF tool's ranked result.
                complete = df["Security Type"] == "Exchange Traded Fund"
                for column in ("Assets Under Management", "Net Expense Ratio"):
                    complete &= pd.to_numeric(
                        df[column].astype(str).str.rstrip("%"), errors="coerce"
                    ).notna()
                df = df.loc[complete].copy()

            # 強制的に結果数を制限（Finvizのarパラメータが機能しない場合の対策）
            if "max_results" in filters and filters["max_results"] is not None:
                max_results = min(filters["max_results"], 1000)  # 最大1000に制限
                if len(df) > max_results:
                    df = df.head(max_results)
                    logger.info(
                        f"Results truncated from {len(pd.read_csv(StringIO(response.text)))} to {max_results} rows"
                    )

            logger.info(f"Successfully fetched CSV data with {len(df)} rows")
            # デバッグ: CSVのカラムを確認（大量データの場合は省略）
            if len(df) <= 100:
                logger.debug(f"CSV columns: {list(df.columns)}")
                if len(df) > 0:
                    logger.debug(f"First row sample: {df.iloc[0].to_dict()}")
            else:
                logger.info(
                    f"Large dataset ({len(df)} rows), skipping detailed debug output"
                )

            return df

        except FinvizError:
            raise
        except Exception as e:
            logger.error(f"Error fetching CSV data: {self._safe_error(e)}")
            return pd.DataFrame()

    def _parse_stock_data_from_csv(self, row: pd.Series) -> StockData:
        """
        CSV行からStockDataオブジェクトを作成

        Args:
            row: pandasのSeries（CSV行データ）

        Returns:
            StockData オブジェクト
        """
        # 基本情報
        ticker = str(row.get("Ticker", ""))
        company = str(row.get("Company", ""))
        sector = str(row.get("Sector", ""))
        industry = str(row.get("Industry", ""))

        # StockDataオブジェクトを作成
        stock_data = StockData(
            ticker=ticker, company_name=company, sector=sector, industry=industry
        )

        # 数値フィールドのマッピング（完全版 - 拡張カラム対応）
        numeric_fields = {
            # 基本価格・出来高
            "price": "Price",
            "market_cap": "Market Cap",
            "volume": "Volume",
            "avg_volume": "Average Volume",
            "relative_volume": "Relative Volume",
            "price_change": "Change",
            "price_change_percent": "Change",  # パーセント値として処理
            "prev_close": "Prev Close",
            "open_price": "Open",
            "high_price": "High",
            "low_price": "Low",
            "change_from_open": "Change from Open",
            "trades_count": "Trades",
            # 時間外取引データ
            "premarket_price": "After-Hours Close",  # Note: Finviz doesn't separate pre/after
            "premarket_change": "After-Hours Change",
            "premarket_change_percent": "After-Hours Change",  # Same column, processed as %
            "afterhours_price": "After-Hours Close",
            "afterhours_change": "After-Hours Change",
            "afterhours_change_percent": "After-Hours Change",  # Same column, processed as %
            # 市場データ
            "income": "Income",
            "sales": "Sales",
            "book_value_per_share": "Book/sh",
            "cash_per_share": "Cash/sh",
            "dividend": "Dividend",
            "dividend_yield": "Dividend Yield",
            "employees": "Employees",
            # バリュエーション指標
            "pe_ratio": "P/E",
            "forward_pe": "Forward P/E",
            "peg": "PEG",
            "ps_ratio": "P/S",
            "pb_ratio": "P/B",
            "price_to_cash": "P/Cash",
            "price_to_free_cash_flow": "P/Free Cash Flow",
            # 収益性指標
            "eps": "EPS (ttm)",
            "eps_this_y": "EPS this Y",
            "eps_next_y": "EPS next Y",
            "eps_past_5y": "EPS past 5Y",
            "eps_next_5y": "EPS next 5Y",
            "eps_next_q": "EPS Next Q",
            "sales_past_5y": "Sales Growth Past 5 Years",
            "eps_growth_this_y": "EPS Growth This Year",
            "eps_growth_next_y": "EPS Growth Next Year",
            "eps_growth_past_5y": "EPS Growth Past 5 Years",
            "eps_growth_next_5y": "EPS Growth Next 5 Years",
            # 決算関連（重要）
            "eps_surprise": "EPS Surprise",
            "revenue_surprise": "Revenue Surprise",
            "eps_growth_qtr": "EPS Growth Quarter Over Quarter",
            "sales_growth_qtr": "Sales Growth Quarter Over Quarter",
            "sales_qoq_growth": "Sales Growth Quarter Over Quarter",  # 別名
            "eps_qoq_growth": "EPS Growth Quarter Over Quarter",  # 別名
            "eps_estimate": "EPS Estimate",
            "revenue_estimate": "Revenue Estimate",
            "eps_actual": "EPS Actual",
            "revenue_actual": "Revenue Actual",
            # eps_revision / revenue_revision: kept for forward
            # compatibility, but the Finviz Elite CSV export does not
            # expose these columns under any view (v=151, v=152 verified
            # to return 151 columns with no "Revision" entry). The
            # filter tokens (fa_epsrev_ep, fa_epsrev_eo<X>) still apply
            # server-side; this mapping is a no-op for screener results.
            # See issue #19. Re-enable once Finviz adds the column.
            "eps_revision": "EPS Revision",
            "revenue_revision": "Revenue Revision",
            # パフォーマンス指標（完全版）
            "performance_1min": "Performance (1 Minute)",
            "performance_2min": "Performance (2 Minutes)",
            "performance_3min": "Performance (3 Minutes)",
            "performance_5min": "Performance (5 Minutes)",
            "performance_10min": "Performance (10 Minutes)",
            "performance_15min": "Performance (15 Minutes)",
            "performance_30min": "Performance (30 Minutes)",
            "performance_1h": "Performance (1 Hour)",
            "performance_2h": "Performance (2 Hours)",
            "performance_4h": "Performance (4 Hours)",
            "performance_1w": "Performance (Week)",
            "performance_1m": "Performance (Month)",
            "performance_3m": "Performance (Quarter)",
            "performance_6m": "Performance (Half Year)",
            "performance_ytd": "Performance (YTD)",
            "performance_1y": "Performance (Year)",
            "performance_2y": "Performance (Year)",  # Note: 2-year performance not available in CSV
            "performance_3y": "Return 3 Year",
            "performance_5y": "Return 5 Year",
            "performance_10y": "Return 10 Year",
            "performance_since_inception": "Return Since Inception",
            # 財務健全性指標
            "debt_to_equity": "Total Debt/Equity",
            "current_ratio": "Current Ratio",
            "quick_ratio": "Quick Ratio",
            "lt_debt_to_equity": "LT Debt/Equity",
            # 収益性マージン
            "gross_margin": "Gross Margin",
            "operating_margin": "Operating Margin",
            "profit_margin": "Profit Margin",
            # ROE・ROA・ROI
            "roe": "Return on Equity",
            "roa": "Return on Assets",
            "roi": "Return on Invested Capital",  # Note: ROI maps to ROIC in Finviz
            "roic": "Return on Invested Capital",
            # 配当関連
            "payout_ratio": "Payout Ratio",
            # 持株構造
            "insider_ownership": "Insider Ownership",
            "insider_transactions": "Insider Transactions",
            "institutional_ownership": "Institutional Ownership",
            "institutional_transactions": "Institutional Transactions",
            "float_short": "Short Float",
            "short_ratio": "Short Ratio",
            "short_interest": "Short Interest",
            "shares_outstanding": "Shares Outstanding",
            "shares_float": "Shares Float",
            "float_percentage": "Float %",
            # テクニカル・ボラティリティ指標
            "volatility": "Volatility",
            "volatility_week": "Volatility (Week)",
            "volatility_month": "Volatility (Month)",
            "beta": "Beta",
            "atr": "Average True Range",
            "rsi": "Relative Strength Index (14)",
            "rsi_14": "Relative Strength Index (14)",
            "rel_volume": "Relative Volume",
            "avg_true_range": "Average True Range",
            # 移動平均線
            #
            # Finviz Elite screener CSV (v=151) では "20-Day Simple Moving Average"
            # 等のカラムは絶対 SMA 価格ではなく current price からの relative
            # percentage を返す。そのため sma_20 / sma_50 / sma_200 (絶対価格) は
            # このカラムから直接取得できない。necessary なら row 解析後に price と
            # sma_*_relative から復元する（_compute_sma_fields 参照）。
            "sma_20_relative": "20-Day Simple Moving Average",
            "sma_50_relative": "50-Day Simple Moving Average",
            "sma_200_relative": "200-Day Simple Moving Average",
            # 高値・安値
            #
            # Finviz Elite screener CSV (v=151) では "52-Week High" / "52-Week Low"
            # カラムは絶対価格ではなく現在価格からの relative percentage を返す。
            # そのため week_52_high / week_52_low (絶対価格) はこのカラムから取得できない。
            # 必要なら row 解析後に price と high_52w_relative / low_52w_relative から
            # 算出する（_compute_absolute_52w_extremes 参照）。
            "day_50_high": "50-Day High",
            "day_50_low": "50-Day Low",
            "all_time_high": "All-Time High",
            "all_time_low": "All-Time Low",
            "high_52w_relative": "52-Week High",  # percent: 現在価格と 52w high の relative distance
            "low_52w_relative": "52-Week Low",  # percent: 現在価格と 52w low の relative distance
            # アナリスト関連
            "target_price": "Target Price",
            # ETF関連
            "total_holdings": "Total Holdings",
            "aum": "Assets Under Management",
            "net_expense_ratio": "Net Expense Ratio",
            "nav": "Net Asset Value",
            "nav_percent": "Net Asset Value %",
            "net_flows_1m": "Net Flows (1 Month)",
            "net_flows_1m_percent": "Net Flows % (1 Month)",
            "net_flows_3m": "Net Flows (3 Month)",
            "net_flows_3m_percent": "Net Flows % (3 Month)",
            "net_flows_ytd": "Net Flows (YTD)",
            "net_flows_ytd_percent": "Net Flows % (YTD)",
            "net_flows_1y": "Net Flows (1 Year)",
            "net_flows_1y_percent": "Net Flows % (1 Year)",
            # その他指標
            "gap": "Gap",
            "average_volume": "Average Volume",
        }

        # 数値フィールドを設定
        for field, csv_column in numeric_fields.items():
            if csv_column in row.index:
                value = row[csv_column]
                if pd.notna(value):
                    # 数値変換
                    if isinstance(value, str):
                        cleaned_value = self._clean_numeric_value(value)
                        setattr(stock_data, field, cleaned_value)
                    else:
                        setattr(stock_data, field, float(value))

        # 文字列フィールドを設定（拡張版）
        string_fields = {
            "country": "Country",
            "index": "Index",
            "analyst_recommendation": "Recom",
            "ipo_date": "IPO Date",
            "earnings_timing": "Earnings Time",
            "single_category": "Single Category",
            "asset_type": "Asset Type",
            "etf_type": "ETF Type",
            "sector_theme": "Sector/Theme",
            "region": "Region",
            "active_passive": "Active/Passive",
            "tags": "Tags",
        }

        # 決算日フィールドの代替名も確認（拡張版）
        earnings_columns = [
            "Earnings Date",
            "Earnings",
            "earnings_date",
            "Earnings_Date",
            "Next Earnings Date",
            "Earnings Time",
        ]

        for field, csv_column in string_fields.items():
            if field == "earnings_date":
                # 複数の可能なカラム名をチェック
                for col in earnings_columns:
                    if col in row.index:
                        value = row[col]
                        if pd.notna(value) and str(value) != "-" and str(value) != "":
                            setattr(stock_data, field, str(value))
                            break
            elif csv_column in row.index:
                value = row[csv_column]
                if pd.notna(value) and str(value) != "-":
                    setattr(stock_data, field, str(value))

        # 決算日の処理（特別処理）
        for col in earnings_columns:
            if col in row.index:
                value = row[col]
                if pd.notna(value) and str(value) != "-" and str(value) != "":
                    stock_data.earnings_date = str(value)
                    break

        # Boolean フィールドの設定（拡張版）
        # 注意: above_sma_* は v=151 に SMA20/SMA50/SMA200 カラムが存在しない
        # ため、_compute_sma_fields で sma_*_relative （% from SMA）から判定する。
        boolean_fields = {
            "optionable": "Optionable",
            "shortable": "Shortable",
        }

        for field, csv_column in boolean_fields.items():
            if csv_column in row.index:
                value = row[csv_column]
                if pd.notna(value):
                    setattr(
                        stock_data, field, str(value).lower() in ["yes", "true", "1"]
                    )

        # SMA boolean および絶対 SMA 価格を relative percentage から復元
        self._compute_sma_fields(stock_data)

        # 52週高値・安値の絶対価格を relative percentage から復元
        self._compute_absolute_52w_extremes(stock_data)

        return stock_data

    @staticmethod
    def _compute_sma_fields(stock_data: StockData) -> None:
        """
        Finviz screener CSV view では 20/50/200-Day Simple Moving Average は
        relative percentage（% from SMA）で返ってくる。sma_*_relative に
        生の % が入っている前提で:
        - above_sma_*: 正なら True、負/0 なら False
        - sma_*: price と % から絶対価格を復元
        """
        price = stock_data.price
        relatives = [
            ("sma_20_relative", "sma_20", "above_sma_20"),
            ("sma_50_relative", "sma_50", "above_sma_50"),
            ("sma_200_relative", "sma_200", "above_sma_200"),
        ]
        for rel_field, abs_field, bool_field in relatives:
            rel = getattr(stock_data, rel_field, None)
            if rel is None:
                continue
            # above_sma: 現在価格が SMA より上か（relative > 0 なら True）
            setattr(stock_data, bool_field, rel > 0)
            # 絶対 SMA 価格を復元: price が SMA より rel% 上 → SMA = price / (1 + rel/100)
            if price and getattr(stock_data, abs_field, None) is None:
                denom = 1 + rel / 100.0
                if denom > 0:
                    setattr(stock_data, abs_field, round(price / denom, 2))

    @staticmethod
    def _compute_absolute_52w_extremes(stock_data: StockData) -> None:
        """
        Finviz screener CSV view では 52-Week High/Low は relative percentage で
        返ってくる（current price からの距離）ため、絶対価格を直接取得できない。
        price と relative% から復元してフィールドを populate する。

        Convention assumed (Finviz Elite v=151 で観測された値より):
        - high_52w_relative > 0: current price は 52w high より低く、% 分だけ離れている
        - low_52w_relative  > 0: current price は 52w low  より高く、% 分だけ離れている

        どちらも convention は "abs(distance / price) * 100" の形と推定。
        """
        price = stock_data.price
        if not price:
            return

        rel_high = stock_data.high_52w_relative
        if rel_high is not None and stock_data.week_52_high is None:
            # current price から +rel_high% 上にあるのが 52w high
            stock_data.week_52_high = round(price * (1 + rel_high / 100.0), 2)

        rel_low = stock_data.low_52w_relative
        if rel_low is not None and stock_data.week_52_low is None:
            # current price から rel_low% 下にあるのが 52w low
            # rel_low が "current は low より rel_low% 上" の場合: low = price / (1 + rel_low/100)
            denom = 1 + rel_low / 100.0
            if denom > 0:
                stock_data.week_52_low = round(price / denom, 2)

    def _fetch_csv_from_url(
        self, export_url: str, params: Optional[Dict[str, Any]] = None
    ) -> pd.DataFrame:
        """
        指定されたエクスポートURLからCSVデータを取得

        Args:
            export_url: エクスポートURL
            params: パラメータ（オプション）

        Returns:
            pandas DataFrame
        """
        try:
            # パラメータを準備
            export_params = params.copy() if params else {}

            # CSV形式を指定
            export_params["ft"] = "4"
            if export_url == self.EXPORT_URL:
                export_params.setdefault("type", "stocks")
                export_params.setdefault(
                    "c",
                    (
                        self.ETF_COLUMNS
                        if export_params["type"] == "etf"
                        else self.SCREENER_COLUMNS
                    ),
                )
                if export_params["type"] not in ("stocks", "etf"):
                    raise FinvizDataError("Invalid Finviz screener product")

            export_params["auth"] = self._require_api_key()

            # CSV データを取得
            response = self._make_request(export_url, export_params)

            self._check_export_response(response)

            if export_url == self.EXPORT_URL:
                return self._read_screener_csv(response.text, export_params["type"])

            # CSV形式かどうかを確認
            if not response.text.strip():
                logger.error(
                    f"Empty response from "
                    f"{sanitize_diagnostics(export_url, (self.api_key or '',))}"
                )
                return pd.DataFrame()

            # CSVをDataFrameに変換
            from io import StringIO

            csv_data = StringIO(response.text)
            df = pd.read_csv(csv_data)

            return df

        except FinvizError:
            raise
        except Exception as e:
            logger.error(
                f"Error fetching CSV data from "
                f"{sanitize_diagnostics(export_url, (self.api_key or '',))}: "
                f"{self._safe_error(e)}"
            )
            return pd.DataFrame()

    def get_stock_fundamentals(
        self, ticker: str, data_fields: Optional[List[str]] = None
    ) -> Optional[Dict[str, Any]]:
        """
        個別銘柄のファンダメンタルデータを取得（全128フィールド対応）

        Args:
            ticker: 銘柄ティッカー
            data_fields: 取得するデータフィールド（指定しない場合は全フィールド）

        Returns:
            ファンダメンタルデータ辞書またはNone
        """
        try:
            # 全フィールドを取得するためのコラムインデックス（ユーザー提供のURL参考）
            all_columns_param = "0,1,2,79,3,4,5,129,6,7,8,9,10,11,12,13,73,74,75,14,130,131,147,148,149,15,16,77,17,18,142,19,20,143,21,23,22,132,133,82,78,127,128,144,145,146,24,25,85,26,27,28,29,30,31,84,32,33,34,35,36,37,38,39,40,41,90,91,92,93,94,95,96,97,98,99,42,43,44,45,47,46,138,139,140,48,49,50,51,52,53,54,55,56,57,58,134,125,126,59,68,70,80,83,76,60,61,62,63,64,67,89,69,81,86,87,88,65,66,71,72,141,135,136,137,103,100,101,104,102,106,107,108,109,110,111,112,113,114,115,116,117,118,119,120,121,122,123,124,105"

            # 正しいFinviz形式で特定ティッカーを指定（ユーザー提供URLと同じ形式）
            params = {
                "v": "152",  # 最新バージョン指定（ユーザー提供URLと同じ）
                "t": ticker.upper(),  # 特定ティッカーを直接指定
                "c": all_columns_param,  # 全カラム指定
                "ft": "4",  # CSV形式
            }

            # APIキーがある場合は追加
            if self.api_key:
                params["auth"] = self.api_key

            # Resolve the ticker against both stock and ETF products.
            df = self._fetch_ticker_fundamentals(params)

            if df.empty:
                logger.warning(f"No data returned for ticker: {ticker}")
                return None

            # 特定ティッカーを指定しているので、最初の行を使用
            first_row = df.iloc[0]
            logger.info(f"Retrieved data for {ticker} with {len(df.columns)} columns")

            # 利用可能なフィールドを直接CSVから取得
            result: Dict[str, Any] = {}

            # 実際にCSVに存在するカラムのみ処理
            available_columns = df.columns.tolist()

            # データ抽出（実際の列名をそのまま使用）
            for col in available_columns:
                value = first_row[col]
                if pd.notna(value) and value != "-" and value != "":
                    # 列名を小文字・アンダースコア形式に変換
                    field_name = (
                        col.lower()
                        .replace(" ", "_")
                        .replace("/", "_")
                        .replace("(", "")
                        .replace(")", "")
                        .replace(".", "")
                        .replace("-", "_")
                        .replace("%", "percent")
                    )

                    # 数値フィールドの変換処理
                    numeric_keywords = [
                        "price",
                        "volume",
                        "ratio",
                        "margin",
                        "growth",
                        "return",
                        "debt",
                        "shares",
                        "cash",
                        "income",
                        "sales",
                        "eps",
                        "dividend",
                        "beta",
                        "avg",
                        "high",
                        "low",
                        "change",
                        "float",
                        "cap",
                        "pe",
                        "pb",
                        "ps",
                        "asset",
                        "holdings",
                        "aum",
                        "nav",
                        "p_e",
                        "p_b",
                        "p_s",
                        "p_cash",
                        "p_free_cash_flow",
                        "peg",
                        "book",
                    ]

                    is_numeric = any(
                        keyword in field_name for keyword in numeric_keywords
                    ) or any(keyword in col.lower() for keyword in numeric_keywords)

                    if is_numeric:
                        converted_value = self._clean_numeric_value(str(value))
                        result[field_name] = (
                            converted_value
                            if converted_value is not None
                            else str(value)
                        )
                    else:
                        result[field_name] = str(value)
                else:
                    # 空の値も列名として保持（構造の一貫性のため）
                    field_name = (
                        col.lower()
                        .replace(" ", "_")
                        .replace("/", "_")
                        .replace("(", "")
                        .replace(")", "")
                        .replace(".", "")
                        .replace("-", "_")
                        .replace("%", "percent")
                    )
                    result[field_name] = None

            # 常に基本情報は含める
            result["ticker"] = ticker

            # 指定されたフィールドのみ返す
            if data_fields:
                # フィールド名の代替マッピング
                field_aliases = _FUNDAMENTAL_FIELD_ALIASES

                filtered_result = {}
                for field in data_fields:
                    # エイリアスがあるか確認
                    actual_field = field_aliases.get(field, field)

                    # フィールド名の正規化
                    normalized_field = (
                        actual_field.lower()
                        .replace(" ", "_")
                        .replace("/", "_")
                        .replace("(", "")
                        .replace(")", "")
                        .replace(".", "")
                        .replace("-", "_")
                        .replace("%", "percent")
                    )

                    if normalized_field in result:
                        filtered_result[field] = result[normalized_field]
                    elif actual_field in result:
                        filtered_result[field] = result[actual_field]
                    else:
                        # 部分一致で検索
                        found = False
                        for key in result.keys():
                            if (
                                actual_field.lower() in key.lower()
                                or key.lower() in actual_field.lower()
                            ):
                                filtered_result[field] = result[key]
                                found = True
                                break
                        if not found:
                            logger.warning(
                                f"Field '{field}' (mapped to '{actual_field}') not found for {ticker}"
                            )
                            filtered_result[field] = None

                return filtered_result

            # すべての利用可能フィールドを返す
            return result

        except FinvizError:
            raise
        except Exception as e:
            logger.error(
                f"Error getting fundamentals for {ticker}: {self._safe_error(e)}"
            )
            return None

    def get_multiple_stocks_fundamentals(
        self, tickers: List[str], data_fields: Optional[List[str]] = None
    ) -> List[Dict[str, Any]]:
        """
        複数銘柄のファンダメンタルデータ一括取得（全128フィールド対応）

        Args:
            tickers: 銘柄ティッカーリスト
            data_fields: 取得するデータフィールド（指定しない場合は全フィールド）

        Returns:
            ファンダメンタルデータのリスト
        """
        results = []

        logger.info(
            f"Getting fundamentals for {len(tickers)} stocks with full field support"
        )

        try:
            # ユーザー提供の一括取得URLと同じ形式で実装
            # 全フィールドを取得するためのコラムインデックス（ユーザー提供のURL参考）
            all_columns_param = "0,1,2,79,3,4,5,129,6,7,8,9,10,11,12,13,73,74,75,14,130,131,147,148,149,15,16,77,17,18,142,19,20,143,21,23,22,132,133,82,78,127,128,144,145,146,24,25,85,26,27,28,29,30,31,84,32,33,34,35,36,37,38,39,40,41,90,91,92,93,94,95,96,97,98,99,42,43,44,45,47,46,138,139,140,48,49,50,51,52,53,54,55,56,57,58,134,125,126,59,68,70,80,83,76,60,61,62,63,64,67,89,69,81,86,87,88,65,66,71,72,141,135,136,137,103,100,101,104,102,106,107,108,109,110,111,112,113,114,115,116,117,118,119,120,121,122,123,124,105"

            # 複数ティッカーをカンマ区切りで指定（ユーザー提供URLと同じ形式）
            tickers_str = ",".join([t.upper() for t in tickers])

            params = {
                "v": "152",  # 最新バージョン指定（ユーザー提供URLと同じ）
                "t": tickers_str,  # 複数ティッカーをカンマ区切りで指定
                "c": all_columns_param,  # 全カラム指定
                "ft": "4",  # CSV形式
            }

            # APIキーがある場合は追加
            if self.api_key:
                params["auth"] = self.api_key

            # 一括取得を実行
            df = self._fetch_ticker_fundamentals(params)

            if df.empty:
                logger.warning(f"No data returned for tickers: {tickers}")
                # 空データの場合は個別取得にフォールバック
                logger.info("Falling back to individual ticker fetching...")
                for ticker in tickers:
                    individual_data = self.get_stock_fundamentals(ticker, data_fields)
                    if individual_data:
                        results.append(individual_data)
                    else:
                        # 空の結果を追加
                        empty_result: Dict[str, Any] = {"ticker": ticker}
                        if data_fields:
                            for field in data_fields:
                                empty_result[field] = None
                        results.append(empty_result)
                return results

            logger.info(
                f"Successfully retrieved bulk data with {len(df)} rows and {len(df.columns)} columns"
            )

            # DataFrameの各行を処理してデータを抽出
            for idx, (_, row) in enumerate(df.iterrows()):
                try:
                    result: Dict[str, Any] = {}

                    # 実際にCSVに存在するカラムのみ処理
                    available_columns = df.columns.tolist()

                    # データ抽出（実際の列名をそのまま使用）
                    for col in available_columns:
                        value = row[col]
                        if pd.notna(value) and value != "-" and value != "":
                            # 列名を小文字・アンダースコア形式に変換
                            field_name = (
                                col.lower()
                                .replace(" ", "_")
                                .replace("/", "_")
                                .replace("(", "")
                                .replace(")", "")
                                .replace(".", "")
                                .replace("-", "_")
                                .replace("%", "percent")
                            )

                            # 数値フィールドの変換処理
                            numeric_keywords = [
                                "price",
                                "volume",
                                "ratio",
                                "margin",
                                "growth",
                                "return",
                                "debt",
                                "shares",
                                "cash",
                                "income",
                                "sales",
                                "eps",
                                "dividend",
                                "beta",
                                "avg",
                                "high",
                                "low",
                                "change",
                                "float",
                                "cap",
                                "pe",
                                "pb",
                                "ps",
                                "asset",
                                "holdings",
                                "aum",
                                "nav",
                                "p_e",
                                "p_b",
                                "p_s",
                                "p_cash",
                                "p_free_cash_flow",
                                "peg",
                                "book",
                            ]

                            is_numeric = any(
                                keyword in field_name for keyword in numeric_keywords
                            ) or any(
                                keyword in col.lower() for keyword in numeric_keywords
                            )

                            if is_numeric:
                                converted_value = self._clean_numeric_value(str(value))
                                result[field_name] = (
                                    converted_value
                                    if converted_value is not None
                                    else str(value)
                                )
                            else:
                                result[field_name] = str(value)
                        else:
                            # 空の値も列名として保持（構造の一貫性のため）
                            field_name = (
                                col.lower()
                                .replace(" ", "_")
                                .replace("/", "_")
                                .replace("(", "")
                                .replace(")", "")
                                .replace(".", "")
                                .replace("-", "_")
                                .replace("%", "percent")
                            )
                            result[field_name] = None

                    # ティッカー情報を確実に含める
                    if "ticker" in result and result["ticker"]:
                        logger.info(f"Processed ticker: {result['ticker']}")
                    else:
                        # ティッカーがない場合は順番で推定
                        if idx < len(tickers):
                            result["ticker"] = tickers[idx]
                            logger.warning(
                                f"No ticker in data, using position-based ticker: {tickers[idx]}"
                            )
                        else:
                            logger.warning(f"No ticker information for row {idx}")
                            continue

                    # 指定されたフィールドのみ返す
                    if data_fields:
                        # フィールド名の代替マッピング
                        field_aliases = _FUNDAMENTAL_FIELD_ALIASES

                        filtered_result = {
                            "ticker": result["ticker"]
                        }  # 常にtickerは含める
                        for field in data_fields:
                            # エイリアスがあるか確認
                            actual_field = field_aliases.get(field, field)

                            # フィールド名の正規化
                            normalized_field = (
                                actual_field.lower()
                                .replace(" ", "_")
                                .replace("/", "_")
                                .replace("(", "")
                                .replace(")", "")
                                .replace(".", "")
                                .replace("-", "_")
                                .replace("%", "percent")
                            )

                            if normalized_field in result:
                                filtered_result[field] = result[normalized_field]
                            elif actual_field in result:
                                filtered_result[field] = result[actual_field]
                            else:
                                # 部分一致で検索
                                found = False
                                for key in result.keys():
                                    if (
                                        actual_field.lower() in key.lower()
                                        or key.lower() in actual_field.lower()
                                    ):
                                        filtered_result[field] = result[key]
                                        found = True
                                        break
                                if not found:
                                    logger.warning(
                                        f"Field '{field}' (mapped to '{actual_field}') not found for {result.get('ticker', f'row {idx}')}"
                                    )
                                    filtered_result[field] = None

                        results.append(filtered_result)
                    else:
                        # すべての利用可能フィールドを返す
                        results.append(result)

                except Exception as e:
                    logger.warning(f"Error processing row {idx}: {self._safe_error(e)}")
                    # エラーの場合でも基本情報は返す
                    ticker = tickers[idx] if idx < len(tickers) else f"Unknown_{idx}"
                    error_result: Dict[str, Any] = {
                        "ticker": ticker,
                        "error": self._safe_error(e),
                    }
                    if data_fields:
                        for field in data_fields:
                            error_result[field] = None
                    results.append(error_result)
                    continue

            logger.info(
                f"Successfully processed {len(results)} stocks out of {len(tickers)} requested"
            )
            return results

        except FinvizError:
            raise
        except Exception as e:
            logger.error(f"Error in bulk fundamentals retrieval: {self._safe_error(e)}")
            logger.info("Falling back to individual ticker fetching...")

            # エラーが発生した場合は個別取得にフォールバック
            for ticker in tickers:
                try:
                    individual_data = self.get_stock_fundamentals(ticker, data_fields)
                    if individual_data:
                        results.append(individual_data)
                    else:
                        # 空の結果を追加
                        empty_result = {"ticker": ticker}
                        if data_fields:
                            for field in data_fields:
                                empty_result[field] = None
                        results.append(empty_result)

                    # レート制限対応
                    time.sleep(0.2)

                except FinvizError:
                    raise
                except Exception as individual_error:
                    logger.warning(
                        f"Failed to get fundamentals for {ticker}: {individual_error}"
                    )
                    # エラーの場合でも基本情報は返す
                    error_result = {
                        "ticker": ticker,
                        "error": self._safe_error(individual_error),
                    }
                    if data_fields:
                        for field in data_fields:
                            error_result[field] = None
                    results.append(error_result)
                    continue

            return results

    def get_market_overview(self) -> Dict[str, Any]:
        """
        市場全体の概要を取得

        Returns:
            市場概要データ
        """
        try:
            # シンプルな市場概要を返す（実際のFinvizからのデータ取得が困難な場合）
            overview = {
                "market_status": "Active",
                "timestamp": pd.Timestamp.now().isoformat(),
                "major_indices": {
                    "S&P 500": {"symbol": "SPY", "status": "Available"},
                    "NASDAQ": {"symbol": "QQQ", "status": "Available"},
                    "Dow Jones": {"symbol": "DIA", "status": "Available"},
                },
                "market_sectors": [
                    "Technology",
                    "Healthcare",
                    "Financial Services",
                    "Consumer Cyclical",
                    "Communication Services",
                    "Industrials",
                    "Consumer Defensive",
                    "Energy",
                    "Utilities",
                    "Real Estate",
                    "Basic Materials",
                ],
                "available_screeners": [
                    "earnings_screener",
                    "volume_surge_screener",
                    "uptrend_screener",
                    "dividend_growth_screener",
                ],
            }

            return overview

        except Exception as e:
            logger.error(f"Error getting market overview: {self._safe_error(e)}")
            return {"error": self._safe_error(e)}
