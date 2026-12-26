# Module Architecture and Ownership

`server.py` and `base.py` were split incrementally to keep public MCP tool contracts stable while giving each concern a clear owner.

| Module | Responsibility | Target |
|---|---|---|
| `src/server.py` | MCPServer tool registration, validation, orchestration | Keep tool contracts in one place; extract formatting/transport helpers as they grow |
| `src/server_formatters.py` | Earnings/screening text formatting and browser URL generation | Formatting-only, independently testable |
| `src/tools/sec_edgar.py` | SEC filing and EDGAR tool handlers and registration | Tool handlers for one domain; dependencies injected by `server.py` |
| `src/finviz_client/base.py` | HTTP session, retries, rate limiting, CSV fetch/parse, field mapping | Transport and data-contract owner |
| `src/finviz_client/filter_builder.py` | Filter dictionary to Finviz parameter conversion | Pure conversion mixin; no network I/O |
| `src/cli.py` | `setup` / `doctor` / `uninstall` / `install-skill` / `serve` dispatch | Client configuration and diagnostics |
| `src/request_context.py` | Per-request Finviz key for hosted deployments | Request-scoped state, no I/O |
| `src/skill_installer.py` | Install the bundled agent skill | Local filesystem only |
| `src/server_instructions.py` | Connection-time guidance and research prompts | Prompt text only |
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

Current sizes (2026-12-25, after SEC/EDGAR extraction):

| Module | Lines | Status |
|---|---:|---|
| `src/server.py` | 3,855 | Above target — remaining extraction tracked in `REFACTORING_TODO.md` |
| `src/tools/sec_edgar.py` | 910 | Within target |
| `src/finviz_client/base.py` | 1,494 | Within target after filter conversion moved out |
| `src/server_formatters.py` | 969 | Within target |
| `src/finviz_client/filter_builder.py` | 887 | Within target |

## Completed Extraction Work

- Filter conversion moved from `base.py` to `src/finviz_client/filter_builder.py` (`FinvizFilterBuilderMixin`). Duplicated filter-range branches were consolidated into `_append_range_filter` and market-cap presets into `CAP_MAPPING`.
- Response formatting moved from `server.py` to `src/server_formatters.py`; `server.py` re-exports the previous helper names so existing imports keep working.
- CLI, transport security, request context, skill installer and server instructions live in their own modules.
- Public MCP tool names, signatures and response formats were preserved throughout.
- SEC filing and EDGAR tool handlers (9 tools) moved from `server.py` to `src/tools/sec_edgar.py` (#141). `server.py` injects the Finviz SEC client, lazy EDGAR client and diagnostics helpers, registers the tools in the original position and re-exports the function names; tool schemas, descriptions, error mappings and the 48-tool registration count were verified unchanged.

## Remaining Work

- Next candidate domain: extract fundamentals tools (`get_stock_fundamentals`, `get_multiple_stocks_fundamentals`, `_etf_fundamental_lines`) into `src/tools/fundamentals.py`.
- Then split the remaining domains (screeners, earnings, market/news) toward the ~1,500-line target.
- Optionally extract HTTP retry and CSV parsing from `base.py` when it is next touched.
- See `REFACTORING_TODO.md` for the prioritized task list.

## History

- 2026-12-25: Extracted SEC/EDGAR tools to `src/tools/sec_edgar.py` (#141); next candidate domain is fundamentals. `server.py` is down to 3,855 lines.
- 2026-12-20: Recorded current sizes after #100, #105, #125, #129 and #130 merged. `base.py` is now within the size target; `server.py` remains above it.
