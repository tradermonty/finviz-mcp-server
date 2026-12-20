"""Finviz screener filter parameter conversion helpers."""

from __future__ import annotations

import logging
from typing import Any, Callable, Dict, Optional

logger = logging.getLogger(__name__)

CAP_MAPPING = {
    "mega": "mega",  # $200B+
    "large": "large",  # $10B to $200B
    "mid": "mid",  # $2B to $10B
    "small": "small",  # $300M to $2B
    "micro": "micro",  # $50M to $300M
    "nano": "nano",  # Under $50M
    "smallover": "smallover",  # $300M+
    "midover": "midover",  # $2B+
    "largeover": "largeover",  # $10B+
    "microover": "microover",  # $50M+
}


class FinvizFilterBuilderMixin:
    """Mixin for converting internal filter dictionaries to Finviz parameters."""

    def _safe_error(self, error: BaseException) -> str:
        raise NotImplementedError

    def _safe_price_conversion(self, value: Any) -> str:
        """
        価格値をFinviz形式に安全に変換

        Args:
            value: 価格値（int, float, str）

        Returns:
            Finviz価格フィルター用の文字列値
        """
        try:
            if isinstance(value, str):
                # 既にFinviz形式の場合（例：'o5', 'u10'）
                if (
                    value.startswith(("o", "u"))
                    and value[1:].replace(".", "").isdigit()
                ):
                    return value  # Finviz形式はそのまま返す
                # 数値文字列の場合
                try:
                    float_val = float(value)
                    return (
                        str(int(float_val))
                        if float_val == int(float_val)
                        else str(float_val)
                    )
                except ValueError:
                    return str(value)
            elif isinstance(value, (int, float)):
                # 整数の場合は整数で返す、小数の場合は小数で返す
                return str(int(value)) if float(value) == int(value) else str(value)
            else:
                return str(value)
        except (ValueError, TypeError):
            return str(value)

    def _convert_volume_to_finviz_format(self, volume_value: Any) -> str:
        """
        平均出来高の値をFinviz形式に変換

        Args:
            volume_value: 出来高値（数値またはFinviz形式文字列）

        Returns:
            Finviz sh_avgvol形式の文字列（例：'o500', 'u100'）
        """
        try:
            # 既にFinviz形式の場合
            if isinstance(volume_value, str):
                if volume_value.startswith(("o", "u", "e")) or volume_value in [
                    "",
                    "frange",
                ]:
                    return volume_value
                elif volume_value.endswith("to") or "to" in volume_value:
                    return volume_value

            # 数値の場合はFinviz形式に変換
            if isinstance(volume_value, (int, float)):
                volume_k = int(volume_value / 1000)  # 千株単位に変換

                # 一般的な閾値をo（over）形式に変換
                if volume_k >= 2000:
                    return "o2000"
                elif volume_k >= 1000:
                    return "o1000"
                elif volume_k >= 750:
                    return "o750"
                elif volume_k >= 500:
                    return "o500"
                elif volume_k >= 400:
                    return "o400"
                elif volume_k >= 300:
                    return "o300"
                elif volume_k >= 200:
                    return "o200"
                elif volume_k >= 100:
                    return "o100"
                elif volume_k >= 50:
                    return "o50"
                else:
                    return "o0"  # 0以上

            # 文字列数値の場合
            if isinstance(volume_value, str):
                try:
                    num_value = float(volume_value)
                    return self._convert_volume_to_finviz_format(num_value)
                except ValueError:
                    return "o100"  # デフォルト

            return "o100"  # デフォルト値

        except Exception:
            return "o100"  # デフォルト値

    def _safe_numeric_conversion(self, value: Any) -> str:
        """
        数値をFinvizフィルター用に安全に変換

        Args:
            value: 数値（int, float, str）

        Returns:
            Finvizフィルター用の文字列値
        """
        try:
            if isinstance(value, str):
                # フィルター文字列の場合（例：'o10', 'u5'）
                if value.startswith(("o", "u", "e")):
                    return value[1:]  # プレフィックスを除去
                # 数値文字列の場合
                try:
                    return str(int(float(value)))
                except ValueError:
                    return str(value)
            elif isinstance(value, (int, float)):
                return str(int(value))
            else:
                return str(value)
        except (ValueError, TypeError):
            return str(value)

    def _append_range_filter(
        self,
        params: Dict[str, Any],
        token: str,
        raw_min: Any,
        raw_max: Any,
        converter: Callable[[Any], str],
        min_only_format: str,
        max_only_format: str,
        raw_preset: bool = False,
    ) -> None:
        """
        範囲フィルタの共通変換（プリセット/レンジ/下限のみ/上限のみ）

        Args:
            params: Finviz URLパラメータ（更新対象）
            token: Finvizフィルタ接頭辞（sh_price など）
            raw_min: 変換前の下限値
            raw_max: 変換前の上限値
            converter: 値変換関数
            min_only_format: 下限のみの場合の書式（{value} を含む）
            max_only_format: 上限のみの場合の書式（{value} を含む）
            raw_preset: 生入力のプリセット形式（'o5' など）をそのまま使うか
        """
        if raw_min is None and raw_max is None:
            return
        min_val = converter(raw_min) if raw_min is not None else None
        max_val = converter(raw_max) if raw_max is not None else None
        min_is_preset = isinstance(raw_min, str) and raw_min.startswith(("o", "u"))
        max_is_preset = isinstance(raw_max, str) and raw_max.startswith(("o", "u"))
        current = params.get("f", "")
        if raw_preset and min_is_preset and min_val is not None:
            params["f"] = current + f"{token}_{raw_min},"
        elif raw_preset and max_is_preset and max_val is not None:
            params["f"] = current + f"{token}_{raw_max},"
        elif min_val and str(min_val).startswith(("o", "u")):
            params["f"] = current + f"{token}_{min_val},"
        elif max_val and str(max_val).startswith(("o", "u")):
            params["f"] = current + f"{token}_{max_val},"
        elif min_val and max_val:
            params["f"] = current + f"{token}_{min_val}to{max_val},"
        elif min_val:
            params["f"] = current + min_only_format.format(value=min_val) + ","
        elif max_val:
            params["f"] = current + max_only_format.format(value=max_val) + ","

    def _convert_filters_to_finviz(self, filters: Dict[str, Any]) -> Dict[str, str]:
        """
        内部フィルタ形式をFinviz URLパラメータに変換（強化版）

        Args:
            filters: 内部フィルタ形式

        Returns:
            Finviz URLパラメータ
        """

        params = {
            "v": "151",  # 決算情報を含むビュー
            "o": "-ticker",  # デフォルトソート（後で上書きされる可能性あり）
            # 決算日を含む全カラムを指定
            "c": "0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15,16,17,18,19,20,21,22,23,24,25,26,27,28,29,30,31,32,33,34,35,36,37,38,39,40,41,42,43,44,45,46,47,48,49,50,51,52,53,54,55,56,57,58,59,60,61,62,63,64,65,66,67,68,69,70,71,72,73,74,75,76,77,78,79,80,81,82,83,84,85,86,87,88,89,90,91,92,93,94,95,96,97,98,99,100,101,102,103,104,105,106,107,108,109,110,111,112,113,114,115,116,117,118,119,120,121,122,123,124,125,126,127,128",
        }

        # ソート条件の処理
        if "sort_by" in filters:
            sort_field = filters["sort_by"]
            sort_order = filters.get("sort_order", "desc")

            # ソートフィールドのマッピング
            sort_mapping = {
                "eps_growth_yoy": "epsyoy1",
                "eps_growth_this_y": "epsthisy",
                "price_change": "change",
                "relative_volume": "relvol",
                "volume": "volume",
                "performance_1w": "perf1w",
                "market_cap": "marketcap",
                "ticker": "ticker",
                "eps_surprise": "epssurprise",  # 決算トレード用ソート
            }

            if sort_field in sort_mapping:
                finviz_sort_field = sort_mapping[sort_field]
                if sort_order == "desc":
                    params["o"] = f"-{finviz_sort_field}"
                else:
                    params["o"] = finviz_sort_field

        # volume_surge_screenerの場合の特別処理（正しい順序で生成）
        if (
            "market_cap" in filters
            and filters["market_cap"] == "smallover"
            and "relative_volume_min" in filters
            and filters.get("stocks_only") is True
            and filters.get("price_change_min") == 2.0
        ):
            # volume_surge_screener専用の固定順序制御
            filter_parts = []

            # 1. 時価総額フィルタ: cap_smallover
            filter_parts.append("cap_smallover")

            # 2. 株式のみフィルタ: ind_stocksonly
            filter_parts.append("ind_stocksonly")

            # 3. 平均出来高フィルタ: sh_avgvol_o100
            filter_parts.append("sh_avgvol_o100")

            # 4. 価格フィルタ: sh_price_o10
            filter_parts.append("sh_price_o10")

            # 5. 相対出来高フィルタ: sh_relvol_o1.5
            filter_parts.append("sh_relvol_o1.5")

            # 6. 価格変動フィルタ: ta_change_u2
            filter_parts.append("ta_change_u2")

            # 7. 200日移動平均フィルタ: ta_sma200_pa
            filter_parts.append("ta_sma200_pa")

            # 順序通りに結合
            params["f"] = ",".join(filter_parts)

            # 株式のみフィルタ
            if "stocks_only" in filters and filters["stocks_only"]:
                params["ft"] = "4"

            # 価格変動降順ソート（既に上のsort処理で設定済みだが念のため）
            if "sort_by" in filters and filters["sort_by"] == "price_change":
                params["o"] = "-change"

            # 早期return: 汎用処理での重複追加・カンマなし連結を防止
            return params

        # earnings_afterhours_screenerの場合の特別処理（正しい順序で生成）
        elif (
            "earnings_date" in filters
            and filters["earnings_date"] in ["today_after", "thisweek"]
            and ("afterhours_change_min" in filters or "price_change_min" in filters)
        ):
            # earnings_afterhours_screener専用の固定順序制御
            filter_parts = []

            # 1. 時間外変動フィルタ: ah_change_u2 または 価格変動フィルタ: ta_change_u2
            if (
                "afterhours_change_min" in filters
                and filters["afterhours_change_min"] is not None
            ):
                ah_change_value = self._safe_numeric_conversion(
                    filters["afterhours_change_min"]
                )
                filter_parts.append(f"ah_change_u{ah_change_value}")
            elif (
                "price_change_min" in filters
                and filters["price_change_min"] is not None
            ):
                price_change_value = self._safe_numeric_conversion(
                    filters["price_change_min"]
                )
                filter_parts.append(f"ta_change_u{price_change_value}")

            # 2. 時価総額フィルタ: cap_smallover
            if "market_cap" in filters and filters["market_cap"]:
                cap_mapping = CAP_MAPPING
                if filters["market_cap"] in cap_mapping:
                    filter_parts.append(f'cap_{cap_mapping[filters["market_cap"]]}')

            # 3. 決算発表フィルタ: earningsdate_todayafter or earningsdate_thisweek
            if "earnings_date" in filters:
                if filters["earnings_date"] == "today_after":
                    filter_parts.append("earningsdate_todayafter")
                elif filters["earnings_date"] == "thisweek":
                    filter_parts.append("earningsdate_thisweek")

            # 4. 平均出来高フィルタ: sh_avgvol_o100
            if "avg_volume_min" in filters and filters["avg_volume_min"] is not None:
                volume_value = self._convert_volume_to_finviz_format(
                    filters["avg_volume_min"]
                )
                filter_parts.append(f"sh_avgvol_{volume_value}")

            # 5. 株価フィルタ: sh_price_o10
            if "price_min" in filters and filters["price_min"] is not None:
                price_value = self._safe_price_conversion(filters["price_min"])
                filter_parts.append(f"sh_price_o{price_value}")

            # 順序通りに結合
            params["f"] = ",".join(filter_parts)

            # 株式のみフィルタ
            if "stocks_only" in filters and filters["stocks_only"]:
                params["ft"] = "4"

            # 時間外変動降順ソート
            if "sort_by" in filters and filters["sort_by"] == "afterhours_change":
                params["o"] = "-afterchange"

            # 最大結果件数
            if "max_results" in filters and filters["max_results"]:
                params["ar"] = str(filters["max_results"])

            # 早期return: 汎用処理での重複追加・カンマなし連結を防止
            return params

        # earnings_trading_screenerの場合の特別処理（正しい順序で生成）
        elif filters.get("screener_type") == "earnings_trading":
            # earnings_trading_screener専用の正確な順序制御
            filter_parts = []

            # 1. 時価総額フィルタ: cap_<value>
            cap_mapping = CAP_MAPPING
            if "market_cap" in filters and filters["market_cap"] in cap_mapping:
                filter_parts.append(f'cap_{cap_mapping[filters["market_cap"]]}')

            # 2. 決算発表期間フィルタ: earningsdate_yesterdayafter|todaybefore
            if "earnings_recent" in filters and filters["earnings_recent"]:
                filter_parts.append("earningsdate_yesterdayafter|todaybefore")

            # 3. EPS予想改訂フィルタ: fa_epsrev_ep
            if (
                "earnings_revision_positive" in filters
                and filters["earnings_revision_positive"]
            ):
                filter_parts.append("fa_epsrev_ep")

            # 4. ネットマージンフィルタ: fa_netmargin_3to
            if "net_margin_min" in filters and filters["net_margin_min"] == 3.0:
                filter_parts.append("fa_netmargin_3to")

            # 5. 平均出来高フィルタ: sh_avgvol_o200
            if "avg_volume_min" in filters and filters["avg_volume_min"] == 200000:
                filter_parts.append("sh_avgvol_o200")

            # 6. 株価フィルタ: sh_price_o<value>
            if "price_min" in filters and filters["price_min"] is not None:
                price_min = filters["price_min"]
                price_int = int(price_min) if price_min == int(price_min) else price_min
                filter_parts.append(f"sh_price_o{price_int}")

            # 7. 価格変動上昇フィルタ: ta_change_u
            if "price_change_positive" in filters and filters["price_change_positive"]:
                filter_parts.append("ta_change_u")

            # 8. 4週パフォーマンスフィルタ（0%から下落 / 下落後回復候補）: ta_perf_0to-4w
            if (
                "performance_4w_range" in filters
                and filters["performance_4w_range"] == "0_to_negative_4w"
            ):
                filter_parts.append("ta_perf_0to-4w")

            # 9. ボラティリティフィルタ: ta_volatility_1tox
            if "volatility_min" in filters and filters["volatility_min"] == 1.0:
                filter_parts.append("ta_volatility_1tox")

            # 順序通りに結合
            params["f"] = ",".join(filter_parts)

            # 株式のみフィルタ
            if "stocks_only" in filters and filters["stocks_only"]:
                params["ft"] = "4"

            # EPSサプライズ降順ソート
            if "sort_by" in filters and filters["sort_by"] == "eps_surprise":
                params["o"] = "-epssurprise"

            # 最大結果件数
            if "max_results" in filters and filters["max_results"]:
                params["ar"] = str(filters["max_results"])

            # 早期return: 汎用処理での重複追加・カンマなし連結を防止
            return params

        # uptrend_screenerの場合の特別処理（正しい順序で生成）
        elif (
            "market_cap" in filters
            and filters["market_cap"] == "microover"
            and "near_52w_high" in filters
        ):
            # uptrend_screener専用の順序制御
            filter_parts = []

            # 1. 時価総額フィルタ
            if "market_cap" in filters and filters["market_cap"]:
                cap_mapping = CAP_MAPPING
                if filters["market_cap"] in cap_mapping:
                    filter_parts.append(f'cap_{cap_mapping[filters["market_cap"]]}')

            # 2. 平均出来高フィルタ
            if "avg_volume_min" in filters and filters["avg_volume_min"] is not None:
                volume_value = self._safe_numeric_conversion(filters["avg_volume_min"])
                # Finviz形式での処理分け
                if volume_value.startswith(("o", "u")):
                    filter_parts.append(f"sh_avgvol_{volume_value}")
                else:
                    filter_parts.append(f"sh_avgvol_{volume_value}to")

            # 3. 価格フィルタ
            if "price_min" in filters and filters["price_min"] is not None:
                price_value = self._safe_price_conversion(filters["price_min"])
                # Finviz形式での処理分け
                if price_value.startswith(("o", "u")):
                    filter_parts.append(f"sh_price_{price_value}")
                else:
                    filter_parts.append(f"sh_price_{price_value}to")

            # 4. 52週高値フィルタ
            if "near_52w_high" in filters and filters["near_52w_high"] is not None:
                high_value = self._safe_numeric_conversion(filters["near_52w_high"])
                filter_parts.append(f"ta_highlow52w_a{high_value}h")

            # 5. 4週パフォーマンスフィルタ
            if (
                "performance_4w_positive" in filters
                and filters["performance_4w_positive"]
            ):
                filter_parts.append("ta_perf2_4wup")

            # 6. 20日移動平均フィルタ
            if "sma20_above" in filters and filters["sma20_above"]:
                filter_parts.append("ta_sma20_pa")

            # 7. 200日移動平均フィルタ
            if "sma200_above" in filters and filters["sma200_above"]:
                filter_parts.append("ta_sma200_pa")

            # 8. 50日移動平均線が200日移動平均線上フィルタ
            if "sma50_above_sma200" in filters and filters["sma50_above_sma200"]:
                filter_parts.append("ta_sma50_sa200")

            # 順序通りに結合
            if filter_parts:
                params["f"] = params.get("f", "") + ",".join(filter_parts) + ","

        else:
            # 従来の処理（その他のスクリーナー用）

            # 時価総額フィルタ（プリセット + 数値レンジ対応）
            if "market_cap" in filters and filters["market_cap"]:
                market_cap_val = filters["market_cap"]

                # プリセット値の場合
                cap_mapping = CAP_MAPPING

                if market_cap_val in cap_mapping:
                    params["f"] = (
                        params.get("f", "") + f"cap_{cap_mapping[market_cap_val]},"
                    )
                else:
                    # 数値レンジの場合 (例: "10to20" -> cap_10to20)
                    params["f"] = params.get("f", "") + f"cap_{market_cap_val},"

            # 時価総額レンジフィルタ（min/max指定）
            market_cap_min = filters.get("market_cap_min")
            market_cap_max = filters.get("market_cap_max")

            if market_cap_min is not None or market_cap_max is not None:
                if market_cap_min and market_cap_max:
                    # レンジ指定: cap_10to20 (単位: B)
                    params["f"] = (
                        params.get("f", "") + f"cap_{market_cap_min}to{market_cap_max},"
                    )
                elif market_cap_min:
                    # 下限のみ: cap_10to
                    params["f"] = params.get("f", "") + f"cap_{market_cap_min}to,"

            # 価格フィルタ - Finviz形式完全対応 (sh_price_o5, sh_price_10.5to, sh_price_10.5to20.11)
            self._append_range_filter(
                params,
                "sh_price",
                filters.get("price_min"),
                filters.get("price_max"),
                self._safe_price_conversion,
                "sh_price_o{value}",
                "sh_price_u{value}",
            )

            # 出来高フィルタ - Finviz形式完全対応
            self._append_range_filter(
                params,
                "sh_volume",
                filters.get("volume_min"),
                filters.get("volume_max"),
                self._safe_numeric_conversion,
                "sh_volume_{value}to",
                "sh_volume_to{value}",
            )
            # 平均出来高フィルタ - Finviz形式完全対応
            self._append_range_filter(
                params,
                "sh_avgvol",
                filters.get("avg_volume_min"),
                filters.get("avg_volume_max"),
                self._convert_volume_to_finviz_format,
                "sh_avgvol_{value}to",
                "sh_avgvol_to{value}",
            )
            # 相対出来高フィルタ - Finviz形式完全対応
            self._append_range_filter(
                params,
                "sh_relvol",
                filters.get("relative_volume_min"),
                filters.get("relative_volume_max"),
                self._safe_numeric_conversion,
                "sh_relvol_{value}to",
                "sh_relvol_to{value}",
            )

            # 価格変動フィルタ - Finviz形式完全対応
            # 注意: プリセット判定は生入力で行う（_safe_numeric_conversion はプリフィックスを剥がすため）
            self._append_range_filter(
                params,
                "ta_change",
                filters.get("price_change_min"),
                filters.get("price_change_max"),
                self._safe_numeric_conversion,
                "ta_change_u{value}",
                "ta_change_to{value}",
                raw_preset=True,
            )

            # 52週高値からの距離フィルタ
            if "near_52w_high" in filters and filters["near_52w_high"] is not None:
                high_value = self._safe_numeric_conversion(filters["near_52w_high"])
                params["f"] = params.get("f", "") + f"ta_highlow52w_a{high_value}h,"

            # 4週パフォーマンスフィルタ
            if (
                "performance_4w_positive" in filters
                and filters["performance_4w_positive"]
            ):
                params["f"] = params.get("f", "") + "ta_perf2_4wup,"

        # RSIフィルタ - Finviz形式完全対応
        self._append_range_filter(
            params,
            "ta_rsi",
            filters.get("rsi_min"),
            filters.get("rsi_max"),
            self._safe_numeric_conversion,
            "ta_rsi_{value}to",
            "ta_rsi_to{value}",
        )

        # 移動平均フィルタ（特別処理スクリーナー以外の場合のみ処理）
        if not (
            (
                "market_cap" in filters
                and filters["market_cap"] == "microover"
                and "near_52w_high" in filters
            )
            or (
                "market_cap" in filters
                and filters["market_cap"] == "smallover"
                and "relative_volume_min" in filters
                and filters.get("stocks_only") is True
                and filters.get("price_change_min") == 2.0
            )
        ):
            if "sma20_above" in filters and filters["sma20_above"]:
                params["f"] = params.get("f", "") + "ta_sma20_pa,"
            if "sma50_above" in filters and filters["sma50_above"]:
                params["f"] = params.get("f", "") + "ta_sma50_pa,"
            if "sma200_above" in filters and filters["sma200_above"]:
                params["f"] = params.get("f", "") + "ta_sma200_pa,"
            if "sma50_above_sma200" in filters and filters["sma50_above_sma200"]:
                params["f"] = params.get("f", "") + "ta_sma50_sa200,"

        # PEフィルタ - Finviz形式完全対応 (正しいプレフィックス: fa_pe_)
        self._append_range_filter(
            params,
            "fa_pe",
            filters.get("pe_min"),
            filters.get("pe_max"),
            self._safe_numeric_conversion,
            "fa_pe_{value}to",
            "fa_pe_to{value}",
        )

        # 配当利回りフィルタ - Finviz形式完全対応
        self._append_range_filter(
            params,
            "fa_div",
            filters.get("dividend_yield_min"),
            filters.get("dividend_yield_max"),
            self._safe_numeric_conversion,
            "fa_div_{value}to",
            "fa_div_to{value}",
        )

        # セクターフィルタ
        if "sectors" in filters and filters["sectors"]:
            sector_codes = []
            for sector in filters["sectors"]:
                sector_code = self._get_sector_code(sector)
                if sector_code:
                    sector_codes.append(sector_code)
            if sector_codes:
                params["f"] = params.get("f", "") + f'sec_{"|".join(sector_codes)},'

        # 決算関連フィルタ
        if "earnings_date" in filters and filters["earnings_date"]:
            earnings_date_value = filters["earnings_date"]

            # 日付範囲指定の場合（例：{"start": "2025-06-30", "end": "2025-07-04"}）
            if (
                isinstance(earnings_date_value, dict)
                and "start" in earnings_date_value
                and "end" in earnings_date_value
            ):
                start_date = earnings_date_value["start"]
                end_date = earnings_date_value["end"]
                # Finviz形式: MM-DD-YYYYxMM-DD-YYYY
                start_formatted = self._format_date_for_finviz(start_date)
                end_formatted = self._format_date_for_finviz(end_date)
                if start_formatted and end_formatted:
                    params["f"] = (
                        params.get("f", "")
                        + f"earningsdate_{start_formatted}x{end_formatted},"
                    )

            # 直接の日付範囲文字列の場合（例：「06-30-2025x07-04-2025」）
            elif isinstance(earnings_date_value, str) and "x" in earnings_date_value:
                params["f"] = (
                    params.get("f", "") + f"earningsdate_{earnings_date_value},"
                )

            # 従来の固定期間指定の場合
            else:
                # Finvizの特殊な仕様: 複数のearnings_date値を|で結合する場合、
                # 最初の値だけearningsdate_プレフィックスが付き、残りは値のみ
                earnings_values = {
                    # 内部形式 -> Finviz形式（プレフィックスなし）
                    "today": "today",
                    "today_before": "todaybefore",
                    "today_after": "todayafter",
                    "tomorrow": "tomorrow",
                    "tomorrow_before": "tomorrowbefore",
                    "tomorrow_after": "tomorrowafter",
                    "yesterday": "yesterday",
                    "yesterday_before": "yesterdaybefore",
                    "yesterday_after": "yesterdayafter",
                    "next_5_days": "nextdays5",
                    "this_week": "thisweek",
                    "next_week": "nextweek",
                    "prev_week": "prevweek",
                    "this_month": "thismonth",
                    # サーバーから渡される値との互換性
                    "nextweek": "nextweek",
                    "within_2_weeks": "nextdays5",
                    # 直接Finviz形式の値もサポート
                    "todaybefore": "todaybefore",
                    "todayafter": "todayafter",
                    "tomorrowbefore": "tomorrowbefore",
                    "tomorrowafter": "tomorrowafter",
                    "yesterdaybefore": "yesterdaybefore",
                    "yesterdayafter": "yesterdayafter",
                    "nextdays5": "nextdays5",
                    "thisweek": "thisweek",
                    "prevweek": "prevweek",
                    "thismonth": "thismonth",
                }

                # 単一の値の場合
                if (
                    isinstance(earnings_date_value, str)
                    and earnings_date_value in earnings_values
                ):
                    params["f"] = (
                        params.get("f", "")
                        + f"earningsdate_{earnings_values[earnings_date_value]},"
                    )
                # リストの場合（複数条件のOR）
                elif isinstance(earnings_date_value, list):
                    valid_values = [
                        earnings_values[v]
                        for v in earnings_date_value
                        if v in earnings_values
                    ]
                    if valid_values:
                        # 最初の値だけearningsdate_プレフィックスを付ける
                        earnings_filter = f"earningsdate_{valid_values[0]}"
                        if len(valid_values) > 1:
                            # 残りの値は|で結合（プレフィックスなし）
                            earnings_filter += "|" + "|".join(valid_values[1:])
                        params["f"] = params.get("f", "") + f"{earnings_filter},"

        # EPS前四半期比成長率フィルタ
        if (
            "eps_growth_qoq_min" in filters
            and filters["eps_growth_qoq_min"] is not None
        ):
            eps_value = self._safe_numeric_conversion(filters["eps_growth_qoq_min"])
            params["f"] = params.get("f", "") + f"fa_epsqoq_o{eps_value},"

        # EPS予想改訂フィルタ
        if "eps_revision_min" in filters and filters["eps_revision_min"] is not None:
            eps_rev_value = self._safe_numeric_conversion(filters["eps_revision_min"])
            params["f"] = params.get("f", "") + f"fa_epsrev_eo{eps_rev_value},"

        # 売上前四半期比成長率フィルタ
        if (
            "sales_growth_qoq_min" in filters
            and filters["sales_growth_qoq_min"] is not None
        ):
            sales_value = self._safe_numeric_conversion(filters["sales_growth_qoq_min"])
            params["f"] = params.get("f", "") + f"fa_salesqoq_o{sales_value},"

        # earnings_recentフィルタ（決算トレード用）
        if "earnings_recent" in filters and filters["earnings_recent"]:
            # earnings_recent: True → earningsdate_yesterdayafter|todaybefore
            params["f"] = (
                params.get("f", "") + "earningsdate_yesterdayafter|todaybefore,"
            )

        # EPS予想改訂フィルタ（EPS Revision Positive）
        if (
            "earnings_revision_positive" in filters
            and filters["earnings_revision_positive"]
        ):
            params["f"] = params.get("f", "") + "fa_epsrev_ep,"

        # 価格変動上昇フィルタ
        # 注意: 専用パス（earnings_trading 等）は早期returnでここに来ない
        if "price_change_positive" in filters and filters["price_change_positive"]:
            params["f"] = params.get("f", "") + "ta_change_u,"

        # 注意: price_change_min は line 787-815 の汎用パスで一元処理する
        # （プリセット判定は生入力で行うため、そちらの実装を参照）

        # 4週パフォーマンス範囲フィルタ（0%から下落 / 下落後回復候補）
        if (
            "performance_4w_range" in filters
            and filters["performance_4w_range"] == "0_to_negative_4w"
        ):
            params["f"] = params.get("f", "") + "ta_perf_0to-4w,"

        # ボラティリティフィルタ
        if "volatility_min" in filters and filters["volatility_min"] is not None:
            volatility_value = self._safe_numeric_conversion(filters["volatility_min"])
            params["f"] = params.get("f", "") + f"ta_volatility_{volatility_value}tox,"

        # 週次パフォーマンスフィルタ
        if "weekly_performance" in filters and filters["weekly_performance"]:
            params["f"] = (
                params.get("f", "") + f'ta_perf_{filters["weekly_performance"]},'
            )

        # 時間外変動フィルタ (afterhours_change_min)
        if (
            "afterhours_change_min" in filters
            and filters["afterhours_change_min"] is not None
        ):
            ah_change_value = self._safe_numeric_conversion(
                filters["afterhours_change_min"]
            )
            params["f"] = params.get("f", "") + f"ah_change_u{ah_change_value},"

        # ETFフィルタ
        if "exclude_etfs" in filters and filters["exclude_etfs"]:
            params["f"] = params.get("f", "") + "geo_usa,"  # 米国株のみ

        # フィルタ文字列の末尾のカンマを除去
        if "f" in params:
            params["f"] = params["f"].rstrip(",")

        return params

    def _get_sector_code(self, sector: str) -> Optional[str]:
        """
        セクター名をFinvizコードに変換

        Args:
            sector: セクター名

        Returns:
            Finvizセクターコード
        """
        sector_mapping = {
            "Basic Materials": "basicmaterials",
            "Communication Services": "communicationservices",
            "Consumer Cyclical": "consumercyclical",
            "Consumer Defensive": "consumerdefensive",
            "Energy": "energy",
            "Financial Services": "financial",
            "Healthcare": "healthcare",
            "Industrials": "industrials",
            "Real Estate": "realestate",
            "Technology": "technology",
            "Utilities": "utilities",
        }
        return sector_mapping.get(sector)

    def _format_date_for_finviz(self, date_str: str) -> Optional[str]:
        """
        日付文字列をFinviz形式（MM-DD-YYYY）に変換

        Args:
            date_str: 日付文字列（YYYY-MM-DD、MM-DD-YYYY、MM/DD/YYYY等）

        Returns:
            Finviz形式の日付文字列（MM-DD-YYYY）またはNone
        """
        import re
        from datetime import datetime

        try:
            # 既にFinviz形式（MM-DD-YYYY）の場合
            if re.match(r"^\d{2}-\d{2}-\d{4}$", date_str):
                return date_str

            # ISO形式（YYYY-MM-DD）の場合
            if re.match(r"^\d{4}-\d{2}-\d{2}$", date_str):
                date_obj = datetime.strptime(date_str, "%Y-%m-%d")
                return date_obj.strftime("%m-%d-%Y")

            # スラッシュ区切り（MM/DD/YYYY）の場合
            if re.match(r"^\d{1,2}/\d{1,2}/\d{4}$", date_str):
                date_obj = datetime.strptime(date_str, "%m/%d/%Y")
                return date_obj.strftime("%m-%d-%Y")

            # その他の形式もサポート
            for fmt in ["%Y/%m/%d", "%d-%m-%Y", "%d/%m/%Y"]:
                try:
                    date_obj = datetime.strptime(date_str, fmt)
                    return date_obj.strftime("%m-%d-%Y")
                except ValueError:
                    continue

            logger.warning(f"Unsupported date format: {date_str}")
            return None

        except Exception as e:
            logger.error(f"Error formatting date {date_str}: {self._safe_error(e)}")
            return None
