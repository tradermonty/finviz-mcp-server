# Finviz stock filters

Pass a single comma-separated string of up to 30 raw codes in `filters`. Keep full URLs, query parameters and credentials out of the string. Use a pipe only for supported grouped values such as `earningsdate_yesterdayafter|todaybefore`. Never invent a code for an unsupported condition.

## Common conditions

| Condition | Code |
| --- | --- |
| US companies | `geo_usa` |
| Stocks only | `ind_stocksonly` |
| Small cap only / small cap or larger | `cap_small` / `cap_smallover` |
| Large cap or larger | `cap_largeover` |
| Price over $10 / average volume over 500,000 shares | `sh_price_o10` / `sh_avgvol_o500` |
| Yield over 3% / P/E below 20 | `fa_div_o3` / `fa_pe_u20` |
| Return on equity over 15% | `fa_roe_o15` |
| RSI below 30 / above the 200-day moving average | `ta_rsi_os30` / `ta_sma200_pa` |
| Earnings yesterday after the close or today before the open | `earningsdate_yesterdayafter\|todaybefore` |

## Example arguments for `build_finviz_screener_url`

Small caps yielding over 3%, largest first

```json
{"filters": "cap_small,fa_div_o3", "order": "-marketcap"}
```

Technology stocks with RSI below 30

```json
{"filters": "sec_technology,ta_rsi_os30", "view": "technical"}
```

US companies with return on equity above 15%

```json
{"filters": "geo_usa,fa_roe_o15", "view": "financial"}
```

A leading minus in `order` sorts descending. The public link defaults to the overview table. For Elite results, pass `filters` and optional `order` to `custom_screener` and omit `view`. Request 1–500 rows with `max_results`.

Filter validation checks syntax. Ask the reader to verify active filters on the linked page, especially where Elite access may be required. Field discovery describes fundamentals columns and cannot verify screener codes.
