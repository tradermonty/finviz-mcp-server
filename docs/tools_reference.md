# Finviz MCP Server - Tools Reference

Generated from the registered MCPServer tools by `scripts/generate_tools_reference.py`.

Total tools: 48

## `earnings_screener`

決算発表予定銘柄のスクリーニング

| Parameter | Type | Required | Default |
|---|---|---|---|
| `earnings_date` | `string` | yes | `-` |
| `market_cap` | `string` | no | `null` |
| `min_price` | `integer \| number \| string` | no | `null` |
| `max_price` | `integer \| number \| string` | no | `null` |
| `min_volume` | `integer \| number \| string` | no | `null` |
| `sectors` | `list[string]` | no | `null` |
| `premarket_price_change` | `object` | no | `null` |
| `afterhours_price_change` | `object` | no | `null` |

## `volume_surge_screener`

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

No parameters.

## `get_stock_fundamentals`

個別銘柄のファンダメンタルデータ取得（拡張カラム対応）

| Parameter | Type | Required | Default |
|---|---|---|---|
| `ticker` | `string` | yes | `-` |
| `data_fields` | `list[string]` | no | `null` |

## `get_multiple_stocks_fundamentals`

複数銘柄のファンダメンタルデータ一括取得（拡張カラム対応）

| Parameter | Type | Required | Default |
|---|---|---|---|
| `tickers` | `list[string]` | yes | `-` |
| `data_fields` | `list[string]` | no | `null` |

## `trend_reversion_screener`

トレンド反転候補銘柄のスクリーニング

| Parameter | Type | Required | Default |
|---|---|---|---|
| `market_cap` | `string` | no | `mid_large` |
| `eps_growth_qoq` | `number` | no | `null` |
| `revenue_growth_qoq` | `number` | no | `null` |
| `rsi_max` | `number` | no | `null` |
| `sectors` | `list[string]` | no | `null` |
| `exclude_sectors` | `list[string]` | no | `null` |

## `uptrend_screener`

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

No parameters.

## `dividend_growth_screener`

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

| Parameter | Type | Required | Default |
|---|---|---|---|
| `market_cap` | `string` | no | `midover` |
| `min_dividend_yield` | `number` | no | `2.0` |
| `max_dividend_yield` | `number` | no | `null` |
| `min_dividend_growth` | `number` | no | `null` |
| `min_payout_ratio` | `number` | no | `null` |
| `max_payout_ratio` | `number` | no | `null` |
| `min_roe` | `number` | no | `null` |
| `max_debt_equity` | `number` | no | `null` |
| `max_pb_ratio` | `number` | no | `5.0` |
| `max_pe_ratio` | `number` | no | `30.0` |
| `eps_growth_5y_positive` | `boolean` | no | `true` |
| `eps_growth_qoq_positive` | `boolean` | no | `true` |
| `eps_growth_yoy_positive` | `boolean` | no | `true` |
| `sales_growth_5y_positive` | `boolean` | no | `true` |
| `sales_growth_qoq_positive` | `boolean` | no | `true` |
| `country` | `string` | no | `USA` |
| `stocks_only` | `boolean` | no | `true` |
| `sort_by` | `string` | no | `sma200` |
| `sort_order` | `string` | no | `asc` |
| `max_results` | `integer` | no | `100` |

## `etf_screener`

ETF戦略用スクリーニング

| Parameter | Type | Required | Default |
|---|---|---|---|
| `strategy_type` | `string` | no | `long` |
| `asset_class` | `string` | no | `equity` |
| `min_aum` | `number` | no | `null` |
| `max_expense_ratio` | `number` | no | `null` |

## `earnings_premarket_screener`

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

No parameters.

## `earnings_afterhours_screener`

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

No parameters.

## `earnings_trading_screener`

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

No parameters.

## `get_stock_news`

銘柄関連ニュースの取得

| Parameter | Type | Required | Default |
|---|---|---|---|
| `tickers` | `list[string] \| string` | yes | `-` |
| `days_back` | `integer` | no | `7` |
| `news_type` | `string` | no | `all` |

## `get_market_news`

市場全体のニュースを取得

| Parameter | Type | Required | Default |
|---|---|---|---|
| `days_back` | `integer` | no | `3` |
| `max_items` | `integer` | no | `20` |

## `get_sector_news`

特定セクターのニュースを取得

| Parameter | Type | Required | Default |
|---|---|---|---|
| `sector` | `string` | yes | `-` |
| `days_back` | `integer` | no | `5` |
| `max_items` | `integer` | no | `15` |

## `get_sector_performance`

セクター別パフォーマンス分析

| Parameter | Type | Required | Default |
|---|---|---|---|
| `sectors` | `list[string]` | no | `null` |

## `get_industry_performance`

業界別パフォーマンス分析

| Parameter | Type | Required | Default |
|---|---|---|---|
| `industries` | `list[string]` | no | `null` |

## `get_country_performance`

国別市場パフォーマンス分析

| Parameter | Type | Required | Default |
|---|---|---|---|
| `countries` | `list[string]` | no | `null` |

## `get_sector_specific_industry_performance`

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

| Parameter | Type | Required | Default |
|---|---|---|---|
| `sector` | `string` | yes | `-` |

## `get_capitalization_performance`

時価総額別パフォーマンス分析

No parameters.

## `get_market_overview`

市場全体の概要を取得（実際のデータ）

No parameters.

## `get_relative_volume_stocks`

相対出来高異常銘柄の検出

| Parameter | Type | Required | Default |
|---|---|---|---|
| `min_relative_volume` | `any` | yes | `-` |
| `min_price` | `integer \| number \| string` | no | `null` |
| `sectors` | `list[string]` | no | `null` |
| `max_results` | `integer` | no | `50` |

## `technical_analysis_screener`

テクニカル分析ベースのスクリーニング

| Parameter | Type | Required | Default |
|---|---|---|---|
| `rsi_min` | `integer \| number \| string` | no | `null` |
| `rsi_max` | `integer \| number \| string` | no | `null` |
| `price_vs_sma20` | `string` | no | `null` |
| `price_vs_sma50` | `string` | no | `null` |
| `price_vs_sma200` | `string` | no | `null` |
| `min_price` | `integer \| number \| string` | no | `null` |
| `min_volume` | `integer \| number` | no | `null` |
| `sectors` | `list[string]` | no | `null` |
| `max_results` | `integer` | no | `50` |

## `earnings_winners_screener`

決算勝ち組銘柄のスクリーニング - 週間パフォーマンス、EPSサプライズ、売上サプライズを含む詳細一覧

    Finviz URLと同一の条件・データで決算後に上昇した銘柄を検索し、表形式で詳細データを表示します。
    取得データには以下が含まれます：
    - 週間パフォーマンス（Performance Week）
    - EPSサプライズ（EPS Surprise）
    - 売上サプライズ（Revenue Surprise）
    - EPS前四半期比成長率（EPS QoQ Growth）
    - 売上前四半期比成長率（Sales QoQ Growth）
    - 基本的な株価・出来高データ

| Parameter | Type | Required | Default |
|---|---|---|---|
| `earnings_period` | `string` | no | `this_week` |
| `market_cap` | `string` | no | `smallover` |
| `min_price` | `integer \| number \| string` | no | `10.0` |
| `min_avg_volume` | `string` | no | `o500` |
| `min_eps_growth_qoq` | `number` | no | `10.0` |
| `min_eps_revision` | `number` | no | `5.0` |
| `min_sales_growth_qoq` | `number` | no | `5.0` |
| `min_weekly_performance` | `string` | no | `5to-1w` |
| `sma200_filter` | `boolean` | no | `true` |
| `target_sectors` | `list[string]` | no | `null` |
| `max_results` | `integer` | no | `50` |
| `sort_by` | `string` | no | `performance_1w` |
| `sort_order` | `string` | no | `desc` |

## `upcoming_earnings_screener`

来週決算予定銘柄のスクリーニング（決算トレード事前準備用）

| Parameter | Type | Required | Default |
|---|---|---|---|
| `earnings_period` | `string` | no | `next_week` |
| `market_cap` | `string` | no | `smallover` |
| `min_price` | `integer \| number \| string` | no | `10` |
| `min_avg_volume` | `integer \| number \| string` | no | `o500` |
| `target_sectors` | `list[string]` | no | `null` |
| `pre_earnings_analysis` | `object` | no | `null` |
| `risk_assessment` | `object` | no | `null` |
| `data_fields` | `list[string]` | no | `null` |
| `max_results` | `integer` | no | `100` |
| `sort_by` | `string` | no | `earnings_date` |
| `sort_order` | `string` | no | `asc` |
| `include_chart_view` | `boolean` | no | `true` |
| `earnings_calendar_format` | `boolean` | no | `false` |
| `custom_date_range` | `string` | no | `null` |
| `start_date` | `string` | no | `null` |
| `end_date` | `string` | no | `null` |

## `get_sec_filings`

指定銘柄のSECファイリングデータを取得

| Parameter | Type | Required | Default |
|---|---|---|---|
| `ticker` | `string` | yes | `-` |
| `form_types` | `list[string]` | no | `null` |
| `days_back` | `integer` | no | `30` |
| `max_results` | `integer` | no | `50` |
| `sort_by` | `string` | no | `filing_date` |
| `sort_order` | `string` | no | `desc` |

## `get_major_sec_filings`

主要なSECファイリング（10-K, 10-Q, 8-K等）を取得

| Parameter | Type | Required | Default |
|---|---|---|---|
| `ticker` | `string` | yes | `-` |
| `days_back` | `integer` | no | `90` |

## `get_insider_sec_filings`

インサイダー取引関連のSECファイリング（フォーム3, 4, 5等）を取得

| Parameter | Type | Required | Default |
|---|---|---|---|
| `ticker` | `string` | yes | `-` |
| `days_back` | `integer` | no | `30` |

## `get_sec_filing_summary`

指定期間のSECファイリング概要とサマリーを取得

| Parameter | Type | Required | Default |
|---|---|---|---|
| `ticker` | `string` | yes | `-` |
| `days_back` | `integer` | no | `90` |

## `get_edgar_filing_content`

EDGAR API経由でSECファイリングドキュメント内容を取得

| Parameter | Type | Required | Default |
|---|---|---|---|
| `ticker` | `string` | yes | `-` |
| `accession_number` | `string` | yes | `-` |
| `primary_document` | `string` | yes | `-` |
| `max_length` | `integer` | no | `50000` |

## `get_multiple_edgar_filing_contents`

複数のSECファイリングドキュメント内容をEDGAR API経由で一括取得

| Parameter | Type | Required | Default |
|---|---|---|---|
| `ticker` | `string` | yes | `-` |
| `filings_data` | `list[object]` | yes | `-` |
| `max_length` | `integer` | no | `20000` |

## `get_edgar_company_filings`

EDGAR API経由で企業のファイリング一覧を取得

| Parameter | Type | Required | Default |
|---|---|---|---|
| `ticker` | `string` | yes | `-` |
| `form_types` | `list[string]` | no | `null` |
| `max_count` | `integer` | no | `50` |
| `days_back` | `integer` | no | `365` |

## `get_edgar_company_facts`

EDGAR API経由で企業の基本情報とファクトデータを取得

| Parameter | Type | Required | Default |
|---|---|---|---|
| `ticker` | `string` | yes | `-` |

## `get_edgar_company_concept`

EDGAR API経由で企業の特定の財務コンセプトデータを取得

| Parameter | Type | Required | Default |
|---|---|---|---|
| `ticker` | `string` | yes | `-` |
| `concept` | `string` | yes | `-` |
| `taxonomy` | `string` | no | `us-gaap` |

## `list_available_fields`

List all available data fields for stock fundamentals.

    Returns:
        Complete list of field names that can be used with
        get_stock_fundamentals and get_multiple_stocks_fundamentals

No parameters.

## `get_field_categories`

Get available data fields organized by category.

    Returns:
        Fields grouped by functionality (valuation, performance,
        technical, fundamental, etc.)

No parameters.

## `describe_field`

Get detailed description and metadata for a specific field.

| Parameter | Type | Required | Default |
|---|---|---|---|
| `field_name` | `string` | yes | `-` |

## `search_fields`

Search for fields matching a keyword or pattern.

| Parameter | Type | Required | Default |
|---|---|---|---|
| `keyword` | `string` | yes | `-` |
| `category` | `string` | no | `null` |

## `validate_fields`

Validate a list of field names and suggest corrections.

| Parameter | Type | Required | Default |
|---|---|---|---|
| `field_names` | `list[string]` | yes | `-` |

## `get_moving_average_position`

Return current price and its percentage distance to 20-, 50-, and 200-day SMAs.

| Parameter | Type | Required | Default |
|---|---|---|---|
| `ticker` | `string` | yes | `-` |

## `build_finviz_screener_url`

Build a free public Finviz stock screener link without an API key.

    Use this for browser results, including when Elite data is unavailable.
    Translate user criteria to Finviz codes and return the URL to the user.
    This tool does not open a browser or retrieve quotes. Some filters may
    require Elite. Check the active filters on the linked page.

| Parameter | Type | Required | Default |
|---|---|---|---|
| `filters` | `string` | yes | `-` |
| `view` | `string` | no | `overview` |
| `order` | `string` | no | `null` |

## `custom_screener`

Screen stocks using raw FinViz filter codes for maximum flexibility.

    Unlike the preset screener tools, this accepts raw FinViz filter tokens
    directly so you can combine any filters that FinViz supports.

| Parameter | Type | Required | Default |
|---|---|---|---|
| `filters` | `string` | yes | `-` |
| `signal` | `string` | no | `null` |
| `order` | `string` | no | `null` |
| `max_results` | `integer` | no | `50` |

## `relative_strength_screener`

Select stocks beating a benchmark on both 3-month and 6-month performance.

    The candidate universe is the union of Finviz's top 500 stocks by 3M
    performance and top 500 by 6M performance under the supplied liquidity
    filters. Exclude the benchmark and rank complete observations by weighted
    excess return in percentage points. Numeric volume inputs are in shares.
    The chart link includes the final selection. Weights are percentages:
    classic (3M/6M) 50/50, short_term and medium_term (1M/3M/6M)
    50/30/20 and 20/40/40 respectively, long_term (3M/6M/12M) 40/30/30.

| Parameter | Type | Required | Default |
|---|---|---|---|
| `benchmark_ticker` | `string` | no | `SPY` |
| `market_cap` | `string` | no | `smallover` |
| `min_price` | `integer \| number \| string` | no | `10` |
| `min_avg_volume` | `integer \| number \| string` | no | `o500` |
| `max_results` | `integer` | no | `30` |
| `ranking_mode` | `string` | no | `classic` |

## `kanchi_dividend_screener`

Screen high-dividend stocks using Kanchi-style first-pass criteria.

    This is a Finviz-based first pass: it applies yield, valuation (P/E x P/B),
    payout ratio, market-cap, growth filters and emits simple safety flags.
    Full Kanchi due diligence still requires FCF/adjusted-EPS coverage and
    event/sector-specific checks.

| Parameter | Type | Required | Default |
|---|---|---|---|
| `yield_floor` | `number` | no | `3.5` |
| `max_pe` | `number` | no | `20.0` |
| `max_pb` | `number` | no | `2.0` |
| `max_pe_pb` | `number` | no | `25.0` |
| `max_payout_ratio` | `number` | no | `70.0` |
| `market_cap` | `string` | no | `midover` |
| `min_dividend_growth_3y` | `number` | no | `5.0` |
| `exclude_sectors` | `list[string]` | no | `null` |
| `max_results` | `integer` | no | `20` |

## `dividend_growth_pullback_screener`

Screen dividend growth stocks experiencing an RSI pullback.

    This is a Finviz approximation of the dividend-growth-pullback workflow:
    Finviz enforces yield, 3Y dividend growth, 3Y EPS/sales growth, and RSI;
    the report scores financial quality, technical pullback, and valuation.

| Parameter | Type | Required | Default |
|---|---|---|---|
| `min_yield` | `number` | no | `1.5` |
| `max_yield` | `number` | no | `3.0` |
| `min_dividend_growth_3y` | `number` | no | `12.0` |
| `max_rsi` | `number` | no | `40.0` |
| `min_eps_growth_3y` | `number` | no | `5.0` |
| `min_sales_growth_3y` | `number` | no | `5.0` |
| `market_cap` | `string` | no | `midover` |
| `max_results` | `integer` | no | `30` |

## `canslim_screener`

Score US stocks using a Finviz approximation of CANSLIM.

    Components: Current Earnings, Annual Growth, Newness, Supply/Demand,
    Leadership vs benchmark, Institutional sponsorship, Market Direction.
    The full FMP-based skill uses more historical data; this tool uses the
    Finviz snapshot and reports the approximation transparently.

| Parameter | Type | Required | Default |
|---|---|---|---|
| `market_cap` | `string` | no | `smallover` |
| `min_price` | `number` | no | `10.0` |
| `min_avg_volume` | `string` | no | `o500` |
| `min_eps_growth_qtr` | `number` | no | `18.0` |
| `min_eps_growth_annual` | `number` | no | `25.0` |
| `min_score` | `number` | no | `50.0` |
| `benchmark_ticker` | `string` | no | `SPY` |
| `max_results` | `integer` | no | `20` |

## `earnings_trade_analyzer`

Score recent post-earnings stocks with a 5-factor model.

    Finviz approximation of the earnings-trade-analyzer: Gap Size 25%,
    Pre-Earnings Trend 30%, Volume Trend 20%, MA200 15%, MA50 10%.
    Gap uses Finviz Gap when available, otherwise 1-week performance as a
    proxy; volume uses relative volume; MA positions use Finviz relative SMA
    columns. Grades A/B/C/D use the source thresholds 85/70/55.

| Parameter | Type | Required | Default |
|---|---|---|---|
| `lookback_days` | `integer` | no | `2` |
| `market_cap` | `string` | no | `smallover` |
| `min_price` | `number` | no | `10.0` |
| `min_avg_volume` | `string` | no | `o500` |
| `min_score` | `number` | no | `0.0` |
| `max_results` | `integer` | no | `30` |

## `garp_screener`

Screen GARP / undervalued-growth stocks using Finviz fundamentals.

    This is a Finviz approximation of the us-undervalued-growth-screener:
    it scores growth, valuation, and financial quality from the Finviz
    snapshot. It does not perform FMP forward-estimate, SEC, SBC, or
    cycle-normalization deep dives. Missing P/FCF is flagged and omitted
    from valuation scoring. Reported P/FCF must be finite, positive and
    at or below max_pfcf.

| Parameter | Type | Required | Default |
|---|---|---|---|
| `market_cap` | `string` | no | `midover` |
| `min_price` | `number` | no | `10.0` |
| `min_avg_volume` | `string` | no | `o500` |
| `max_forward_pe` | `number` | no | `25.0` |
| `max_peg` | `number` | no | `2.0` |
| `max_pfcf` | `number` | no | `40.0` |
| `min_eps_growth_next_y` | `number` | no | `12.0` |
| `min_eps_growth_next_5y` | `number` | no | `10.0` |
| `min_sales_growth_5y` | `number` | no | `5.0` |
| `min_roe` | `number` | no | `10.0` |
| `min_profit_margin` | `number` | no | `5.0` |
| `max_debt_to_equity` | `number` | no | `2.0` |
| `min_score` | `number` | no | `60.0` |
| `max_results` | `integer` | no | `20` |

## `institutional_flow_tracker`

Screen stocks by Finviz institutional-ownership flow snapshot.

    This is a Finviz approximation of the institutional-flow-tracker:
    it uses Institutional Transactions, Institutional Ownership, and Insider
    Transactions. It is not a 13F quarter-over-quarter ownership-change
    analysis and has no holder-level or multi-quarter trend data.

| Parameter | Type | Required | Default |
|---|---|---|---|
| `direction` | `string` | no | `accumulation` |
| `market_cap` | `string` | no | `midover` |
| `min_price` | `number` | no | `10.0` |
| `min_avg_volume` | `string` | no | `o500` |
| `min_change_percent` | `number` | no | `5.0` |
| `min_ownership` | `number` | no | `10.0` |
| `max_ownership` | `number` | no | `90.0` |
| `min_ipo_age_days` | `integer` | no | `365` |
| `max_results` | `integer` | no | `20` |

