# Module Architecture and Ownership

`server.py` and `base.py` were split incrementally to keep public MCP tool contracts stable while giving each concern a clear owner.

| Module | Responsibility | Target |
|---|---|---|
| `src/server.py` | FastMCP tool registration, validation, orchestration | Keep tool contracts in one place; extract formatting/transport helpers as they grow |
| `src/server_formatters.py` | Earnings/screening text formatting and browser URL generation | Formatting-only, independently testable |
| `src/finviz_client/base.py` | HTTP session, retries, rate limiting, CSV fetch/parse, field mapping | Transport and data-contract owner |
| `src/finviz_client/filter_builder.py` | Filter dictionary to Finviz parameter conversion | Pure conversion mixin; no network I/O |
| `src/relative_strength.py` | Benchmark-relative 3M/6M ranking and report formatting | Pure ranking logic, no network I/O |
| `src/kanchi_dividend.py` | Kanchi-style dividend filtering, flags, and report formatting | Pure screening logic, no network I/O |
| `src/dividend_growth_pullback.py` | Dividend-growth pullback scoring and formatting | Pure screening logic, no network I/O |
| `src/canslim.py` | CANSLIM component scoring and formatting | Pure scoring logic, no network I/O |
| `src/earnings_trade_analyzer.py` | Post-earnings 5-factor scoring and formatting | Pure scoring logic, no network I/O |
| `src/garp.py` | GARP growth/valuation/quality scoring and formatting | Pure scoring logic, no network I/O |
| `src/institutional_flow.py` | Institutional-flow snapshot scoring and formatting | Pure scoring logic, no network I/O |
| `src/transport_security.py` | HTTP/SSE Host/Origin validation settings | Security policy, no tool logic |
| `src/utils/` | Validation, formatting, credential-safe diagnostics | Shared utilities |

## Size Target

- New or substantially changed modules should stay below roughly 1,500 lines; larger legacy modules should be split by the responsibility above when touched.
- `src/server.py` and `src/finviz_client/base.py` are still larger than the target; further extraction is tracked in `REFACTORING_TODO.md`. This split reduces `server.py` and `base.py` by moving formatting and filter conversion into focused modules without changing MCP tool names or signatures. Duplicated filter-range conversion branches were consolidated into `_append_range_filter` and the repeated market-cap mapping into the shared `CAP_MAPPING` constant in `filter_builder.py`.
