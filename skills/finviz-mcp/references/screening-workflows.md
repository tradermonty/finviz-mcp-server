# Worked examples

## “SPYより強い銘柄を10社、3カ月と6カ月で比較して”

Call `relative_strength_screener` with these arguments.

```json
{"benchmark_ticker": "SPY", "max_results": 10}
```

The default filters are small cap or larger (`smallover`), price over $10 and average volume over 500,000 shares (`o500`). Report both windows and rank by average excess return in percentage points. Candidates come from the union of the top 500 for each window under the applied filters. Only stocks beating SPY in both windows qualify. Avoid claiming full-universe percentiles. The default `ranking_mode="classic"` weights 3M/6M excess 50/50. For 1M/3M/6M use `short_term` (50/30/20) or `medium_term` (20/40/40). For 3M/6M/12M use `long_term` (40/30/30). Keep the same 3M and 6M eligibility rule in every mode. Only complete observations for the chosen windows are scored. Include the returned Finviz chart link when there are matches.

## “Find ten dividend growers that pulled back and look inexpensive”

1. Start with `dividend_growth_pullback_screener`. For an explicit Kanchi high-yield request, start with `kanchi_dividend_screener` instead. Check the yield bounds before accepting defaults.
2. For candidates returned, use `search_fields` and `validate_fields` if needed. Pass the selected names as `data_fields` to `get_multiple_stocks_fundamentals`. Compare yield, payout and valuation using available data.
3. For finalists, check `get_moving_average_position` and relevant `get_stock_news` or `get_major_sec_filings`. Report missing cash flow coverage, adjusted earnings and sector-specific risks. A low P/E alone cannot establish dividend safety.
4. Return up to ten supported matches. Show the selection rule and any shortfall. Keep the requested thresholds intact.

## “Prepare next week's earnings watchlist”

Use `upcoming_earnings_screener` with these arguments.

```json
{"earnings_period": "next_week", "max_results": 20}
```

Separate scheduled dates from announcements already released. After results, use `earnings_winners_screener` for gainers or `earnings_trade_analyzer` for scores. Identify proxies such as weekly performance used in place of a missing gap.

## “Read the most recent 10-K”

For example, use `get_edgar_company_filings` with a window long enough to span more than a year.

```json
{"ticker": "AAPL", "form_types": ["10-K"], "days_back": 550}
```

Pick the latest filing by filing date. Pass `ticker`, the exact dashed `accession_number` and the `primary_document` filename from that filing to `get_edgar_filing_content`. Cite the filing date and document URL. The default `max_length` is 50,000 characters. If the text is truncated, identify the portions you could verify.

## “Confirm institutional buying in these growth stocks”

Use `institutional_flow_tracker` for a snapshot. A holder-by-holder quarterly change requires historical 13F data. Similarly, `garp_screener` and `canslim_screener` are first-pass scores. Label any gaps in the evidence before drawing conclusions.
