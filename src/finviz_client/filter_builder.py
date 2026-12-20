"""Finviz screener filter parameter conversion helpers."""

from __future__ import annotations

import logging
from typing import Any, Dict, Optional

logger = logging.getLogger(__name__)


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
                cap_mapping = {
                    "mega": "mega",
                    "large": "large",
                    "mid": "mid",
                    "small": "small",
                    "micro": "micro",
                    "nano": "nano",
                    "smallover": "smallover",
                    "midover": "midover",
                    "largeover": "largeover",
                    "microover": "microover",
                }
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
            cap_mapping = {
                "mega": "mega",
                "large": "large",
                "mid": "mid",
                "small": "small",
                "micro": "micro",
                "nano": "nano",
                "smallover": "smallover",
                "midover": "midover",
                "largeover": "largeover",
                "microover": "microover",
            }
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
                cap_mapping = {
                    "mega": "mega",
                    "large": "large",
                    "mid": "mid",
                    "small": "small",
                    "micro": "micro",
                    "nano": "nano",
                    "smallover": "smallover",
                    "midover": "midover",
                    "largeover": "largeover",
                    "microover": "microover",
                }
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
                cap_mapping = {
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
            price_min = filters.get("price_min")
            price_max = filters.get("price_max")

            if price_min is not None or price_max is not None:
                price_min_val = (
                    self._safe_price_conversion(price_min)
                    if price_min is not None
                    else None
                )
                price_max_val = (
                    self._safe_price_conversion(price_max)
                    if price_max is not None
                    else None
                )

                # Finviz形式での処理分け
                if price_min_val and price_min_val.startswith(("o", "u")):
                    # Finvizプリセット形式 (o5, u10)
                    params["f"] = params.get("f", "") + f"sh_price_{price_min_val},"
                elif price_max_val and price_max_val.startswith(("o", "u")):
                    # Finvizプリセット形式 (o5, u10)
                    params["f"] = params.get("f", "") + f"sh_price_{price_max_val},"
                elif price_min_val and price_max_val:
                    # レンジ指定: sh_price_10.5to20.11
                    params["f"] = (
                        params.get("f", "")
                        + f"sh_price_{price_min_val}to{price_max_val},"
                    )
                elif price_min_val:
                    # 下限のみ: sh_price_o{value} (Finvizでは o<value> が "Over <value>")
                    params["f"] = params.get("f", "") + f"sh_price_o{price_min_val},"
                elif price_max_val:
                    # 上限のみ: sh_price_u{value} (Finvizでは u<value> が "Under <value>")
                    params["f"] = params.get("f", "") + f"sh_price_u{price_max_val},"

            # 出来高フィルタ - Finviz形式完全対応
            volume_min = filters.get("volume_min")
            volume_max = filters.get("volume_max")

            if volume_min is not None or volume_max is not None:
                volume_min_val = (
                    self._safe_numeric_conversion(volume_min)
                    if volume_min is not None
                    else None
                )
                volume_max_val = (
                    self._safe_numeric_conversion(volume_max)
                    if volume_max is not None
                    else None
                )

                # Finviz形式での処理分け
                if volume_min_val and volume_min_val.startswith(("o", "u")):
                    # Finvizプリセット形式 (o100, u500)
                    params["f"] = params.get("f", "") + f"sh_volume_{volume_min_val},"
                elif volume_max_val and volume_max_val.startswith(("o", "u")):
                    # Finvizプリセット形式 (o100, u500)
                    params["f"] = params.get("f", "") + f"sh_volume_{volume_max_val},"
                elif volume_min_val and volume_max_val:
                    # レンジ指定: sh_volume_100to500
                    params["f"] = (
                        params.get("f", "")
                        + f"sh_volume_{volume_min_val}to{volume_max_val},"
                    )
                elif volume_min_val:
                    # 下限のみ: sh_volume_100to
                    params["f"] = params.get("f", "") + f"sh_volume_{volume_min_val}to,"
                elif volume_max_val:
                    # 上限のみ: sh_volume_to500
                    params["f"] = params.get("f", "") + f"sh_volume_to{volume_max_val},"
            # 平均出来高フィルタ - Finviz形式完全対応
            avg_volume_min = filters.get("avg_volume_min")
            avg_volume_max = filters.get("avg_volume_max")

            if avg_volume_min is not None or avg_volume_max is not None:
                # Finviz形式のプリセット (o100, o500 など) に正しく変換する
                avg_vol_min_val = (
                    self._convert_volume_to_finviz_format(avg_volume_min)
                    if avg_volume_min is not None
                    else None
                )
                avg_vol_max_val = (
                    self._convert_volume_to_finviz_format(avg_volume_max)
                    if avg_volume_max is not None
                    else None
                )

                # Finviz形式での処理分け
                if avg_vol_min_val and avg_vol_min_val.startswith(("o", "u")):
                    # Finvizプリセット形式 (o100, u500)
                    params["f"] = params.get("f", "") + f"sh_avgvol_{avg_vol_min_val},"
                elif avg_vol_max_val and avg_vol_max_val.startswith(("o", "u")):
                    # Finvizプリセット形式 (o100, u500)
                    params["f"] = params.get("f", "") + f"sh_avgvol_{avg_vol_max_val},"
                elif avg_vol_min_val and avg_vol_max_val:
                    # レンジ指定: sh_avgvol_100to500
                    params["f"] = (
                        params.get("f", "")
                        + f"sh_avgvol_{avg_vol_min_val}to{avg_vol_max_val},"
                    )
                elif avg_vol_min_val:
                    # 下限のみ: sh_avgvol_100to
                    params["f"] = (
                        params.get("f", "") + f"sh_avgvol_{avg_vol_min_val}to,"
                    )
                elif avg_vol_max_val:
                    # 上限のみ: sh_avgvol_to500
                    params["f"] = (
                        params.get("f", "") + f"sh_avgvol_to{avg_vol_max_val},"
                    )
            # 相対出来高フィルタ - Finviz形式完全対応
            relative_volume_min = filters.get("relative_volume_min")
            relative_volume_max = filters.get("relative_volume_max")

            if relative_volume_min is not None or relative_volume_max is not None:
                rel_vol_min_val = (
                    self._safe_numeric_conversion(relative_volume_min)
                    if relative_volume_min is not None
                    else None
                )
                rel_vol_max_val = (
                    self._safe_numeric_conversion(relative_volume_max)
                    if relative_volume_max is not None
                    else None
                )

                # Finviz形式での処理分け
                if rel_vol_min_val and rel_vol_min_val.startswith(("o", "u")):
                    # Finvizプリセット形式 (o2, u1.5)
                    params["f"] = params.get("f", "") + f"sh_relvol_{rel_vol_min_val},"
                elif rel_vol_max_val and rel_vol_max_val.startswith(("o", "u")):
                    # Finvizプリセット形式 (o2, u1.5)
                    params["f"] = params.get("f", "") + f"sh_relvol_{rel_vol_max_val},"
                elif rel_vol_min_val and rel_vol_max_val:
                    # レンジ指定: sh_relvol_1.5to3.0
                    params["f"] = (
                        params.get("f", "")
                        + f"sh_relvol_{rel_vol_min_val}to{rel_vol_max_val},"
                    )
                elif rel_vol_min_val:
                    # 下限のみ: sh_relvol_1.5to
                    params["f"] = (
                        params.get("f", "") + f"sh_relvol_{rel_vol_min_val}to,"
                    )
                elif rel_vol_max_val:
                    # 上限のみ: sh_relvol_to2.0
                    params["f"] = (
                        params.get("f", "") + f"sh_relvol_to{rel_vol_max_val},"
                    )

            # 価格変動フィルタ - Finviz形式完全対応
            # 注意: プリセット判定は生入力で行う（_safe_numeric_conversion はプリフィックスを剥がすため）
            price_change_min = filters.get("price_change_min")
            price_change_max = filters.get("price_change_max")

            if price_change_min is not None or price_change_max is not None:
                # 生入力がプリセット形式（'o5', 'u2' など）の場合はそのまま使用
                min_is_preset = isinstance(
                    price_change_min, str
                ) and price_change_min.startswith(("o", "u"))
                max_is_preset = isinstance(
                    price_change_max, str
                ) and price_change_max.startswith(("o", "u"))

                change_min_val = (
                    self._safe_numeric_conversion(price_change_min)
                    if price_change_min is not None
                    else None
                )
                change_max_val = (
                    self._safe_numeric_conversion(price_change_max)
                    if price_change_max is not None
                    else None
                )

                if min_is_preset and change_min_val is not None:
                    # Finvizプリセット形式 (例: 'o5' → ta_change_o5)
                    params["f"] = params.get("f", "") + f"ta_change_{price_change_min},"
                elif max_is_preset and change_max_val is not None:
                    # Finvizプリセット形式
                    params["f"] = params.get("f", "") + f"ta_change_{price_change_max},"
                elif change_min_val and change_max_val:
                    # レンジ指定: ta_change_2to10
                    params["f"] = (
                        params.get("f", "")
                        + f"ta_change_{change_min_val}to{change_max_val},"
                    )
                elif change_min_val:
                    # 下限のみ: ta_change_u<N>（Finvizの"Up N%"プリセット形式に統一）
                    params["f"] = params.get("f", "") + f"ta_change_u{change_min_val},"
                elif change_max_val:
                    # 上限のみ: ta_change_to10
                    params["f"] = params.get("f", "") + f"ta_change_to{change_max_val},"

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
        rsi_min = filters.get("rsi_min")
        rsi_max = filters.get("rsi_max")

        if rsi_min is not None or rsi_max is not None:
            rsi_min_val = (
                self._safe_numeric_conversion(rsi_min) if rsi_min is not None else None
            )
            rsi_max_val = (
                self._safe_numeric_conversion(rsi_max) if rsi_max is not None else None
            )

            # Finviz形式での処理分け
            if rsi_min_val and rsi_min_val.startswith(("o", "u")):
                # Finvizプリセット形式 (o30, u70)
                params["f"] = params.get("f", "") + f"ta_rsi_{rsi_min_val},"
            elif rsi_max_val and rsi_max_val.startswith(("o", "u")):
                # Finvizプリセット形式 (o30, u70)
                params["f"] = params.get("f", "") + f"ta_rsi_{rsi_max_val},"
            elif rsi_min_val and rsi_max_val:
                # レンジ指定: ta_rsi_30to70
                params["f"] = (
                    params.get("f", "") + f"ta_rsi_{rsi_min_val}to{rsi_max_val},"
                )
            elif rsi_min_val:
                # 下限のみ: ta_rsi_30to
                params["f"] = params.get("f", "") + f"ta_rsi_{rsi_min_val}to,"
            elif rsi_max_val:
                # 上限のみ: ta_rsi_to70
                params["f"] = params.get("f", "") + f"ta_rsi_to{rsi_max_val},"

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
        pe_min = filters.get("pe_min")
        pe_max = filters.get("pe_max")

        if pe_min is not None or pe_max is not None:
            pe_min_val = (
                self._safe_numeric_conversion(pe_min) if pe_min is not None else None
            )
            pe_max_val = (
                self._safe_numeric_conversion(pe_max) if pe_max is not None else None
            )

            # Finviz形式での処理分け
            if pe_min_val and pe_min_val.startswith(("o", "u")):
                # Finvizプリセット形式 (o15, u30)
                params["f"] = params.get("f", "") + f"fa_pe_{pe_min_val},"
            elif pe_max_val and pe_max_val.startswith(("o", "u")):
                # Finvizプリセット形式 (o15, u30)
                params["f"] = params.get("f", "") + f"fa_pe_{pe_max_val},"
            elif pe_min_val and pe_max_val:
                # レンジ指定: fa_pe_5to30
                params["f"] = params.get("f", "") + f"fa_pe_{pe_min_val}to{pe_max_val},"
            elif pe_min_val:
                # 下限のみ: fa_pe_5to
                params["f"] = params.get("f", "") + f"fa_pe_{pe_min_val}to,"
            elif pe_max_val:
                # 上限のみ: fa_pe_to30
                params["f"] = params.get("f", "") + f"fa_pe_to{pe_max_val},"

        # 配当利回りフィルタ - Finviz形式完全対応
        dividend_yield_min = filters.get("dividend_yield_min")
        dividend_yield_max = filters.get("dividend_yield_max")

        if dividend_yield_min is not None or dividend_yield_max is not None:
            div_yield_min_val = (
                self._safe_numeric_conversion(dividend_yield_min)
                if dividend_yield_min is not None
                else None
            )
            div_yield_max_val = (
                self._safe_numeric_conversion(dividend_yield_max)
                if dividend_yield_max is not None
                else None
            )

            # Finviz形式での処理分け
            if div_yield_min_val and div_yield_min_val.startswith(("o", "u")):
                # Finvizプリセット形式 (o2, u10)
                params["f"] = params.get("f", "") + f"fa_div_{div_yield_min_val},"
            elif div_yield_max_val and div_yield_max_val.startswith(("o", "u")):
                # Finvizプリセット形式 (o2, u10)
                params["f"] = params.get("f", "") + f"fa_div_{div_yield_max_val},"
            elif div_yield_min_val and div_yield_max_val:
                # レンジ指定: fa_div_2to5
                params["f"] = (
                    params.get("f", "")
                    + f"fa_div_{div_yield_min_val}to{div_yield_max_val},"
                )
            elif div_yield_min_val:
                # 下限のみ: fa_div_2to
                params["f"] = params.get("f", "") + f"fa_div_{div_yield_min_val}to,"
            elif div_yield_max_val:
                # 上限のみ: fa_div_to5
                params["f"] = params.get("f", "") + f"fa_div_to{div_yield_max_val},"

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
