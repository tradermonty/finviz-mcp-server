# Choose the tool by the requested output

Use the live schema for arguments and defaults. Fixed screens take no parameters.

## Screening

| Request | Tool |
| --- | --- |
| A public stock screen to open in a browser | `build_finviz_screener_url` |
| Stock results using raw Finviz filter codes | `custom_screener` |
| ETF strategy, asset class, AUM or fees | `etf_screener` |
| Price and volume surge above the 200-day average, fixed | `volume_surge_screener` |
| User-selected relative volume threshold | `get_relative_volume_stocks` |
| Established uptrends, fixed | `uptrend_screener` |
| Reversal candidates with growth or RSI filters | `trend_reversion_screener` |
| RSI and moving-average conditions | `technical_analysis_screener` |
| Dividend yield, growth and payout filters | `dividend_growth_screener` |
| Kanchi-style high yield and valuation | `kanchi_dividend_screener` |
| Dividend growers in an RSI pullback | `dividend_growth_pullback_screener` |
| Outperformance over both three and six months | `relative_strength_screener` |
| CANSLIM snapshot score | `canslim_screener` |
| Growth at a reasonable price | `garp_screener` |
| Institutional accumulation or distribution snapshot | `institutional_flow_tracker` |

## Earnings

| Request | Tool |
| --- | --- |
| Screen by earnings date | `earnings_screener` |
| Prepare a forward calendar or watchlist | `upcoming_earnings_screener` |
| Today's premarket earnings gainers, fixed | `earnings_premarket_screener` |
| Today's after-hours earnings gainers, fixed | `earnings_afterhours_screener` |
| Yesterday after close or today before open with preset trading filters, fixed | `earnings_trading_screener` |
| Post-report gainers with surprise and growth data | `earnings_winners_screener` |
| Five-factor scoring of recent reports | `earnings_trade_analyzer` |

## Known tickers and fundamentals fields

| Request | Tool |
| --- | --- |
| One ticker | `get_stock_fundamentals` |
| Compare several tickers in one call | `get_multiple_stocks_fundamentals` |
| Distance to the 20-, 50- and 200-day averages | `get_moving_average_position` |
| All selectable fields | `list_available_fields` |
| Browse fields by category | `get_field_categories` |
| Find a field by keyword | `search_fields` |
| Check the meaning of a field | `describe_field` |
| Check field names before retrieval | `validate_fields` |

## Markets and news

| Request | Tool |
| --- | --- |
| Broad market snapshot | `get_market_overview` |
| Compare sectors | `get_sector_performance` |
| Compare industries | `get_industry_performance` |
| Industries within one sector | `get_sector_specific_industry_performance` |
| Compare countries | `get_country_performance` |
| Compare capitalization groups | `get_capitalization_performance` |
| Headlines for one or several tickers | `get_stock_news` |
| Broad headlines | `get_market_news` |
| Sector headlines | `get_sector_news` |

## SEC filings

| Request | Tool |
| --- | --- |
| Finviz filing list by ticker, form or date | `get_sec_filings` |
| Major filings such as 10-K, 10-Q and 8-K | `get_major_sec_filings` |
| Insider filings such as Forms 3, 4 and 5 | `get_insider_sec_filings` |
| Summary of filing activity | `get_sec_filing_summary` |
| EDGAR list with document identifiers | `get_edgar_company_filings` |
| One EDGAR document | `get_edgar_filing_content` |
| Several EDGAR documents for the same ticker | `get_multiple_edgar_filing_contents` |
| Discover company XBRL concepts | `get_edgar_company_facts` |
| Inspect values for a specific XBRL concept | `get_edgar_company_concept` |
