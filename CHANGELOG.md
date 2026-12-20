# Changelog

All notable changes to this project are documented in this file.

## Unreleased

- Add `SECURITY.md` and `CONTRIBUTING.md`, and document GitHub private vulnerability reporting.
- Pin GitHub Actions to release commit SHAs and add grouped Dependabot updates for Actions and Python manifests.
- Raise the offline coverage gate to 85%; Python 3.11 and 3.12 both measure 85.89%.
- Add MCP tool selection guidance, three research prompts and an optional
  `finviz-mcp` skill for Claude Code and Codex. Install it with `install-skill`
  or add `--with-skill` to Claude Code setup.
- Add per-request Finviz keys for hosted servers (`src.request_context`, `FinvizFastMCP.api_key_resolver`). Local use is unchanged; a hosted request's key always wins, never falls back to `FINVIZ_API_KEY`, and is redacted from logs and errors.
- Add `deploy/cloud/`: a multi-user hosted server for Claude and ChatGPT connectors with OAuth sign-in, keys sealed in encrypted tokens (no server-side storage), a callback allowlist and per-user rate limits. Not part of the PyPI package.

- Add public Finviz screener links and keyless setup and diagnostics with `--free`.

- Test pipx installation and client configuration in CI and prepare manual PyPI releases.
- Prepare local PyPI package metadata for the official MCP Registry and check ownership in both distributions.
- Publish verified MCP Registry updates automatically after approved PyPI releases.

- Add GARP and institutional-flow screener tools. Missing P/FCF is omitted from valuation scoring.
- Add Kanchi dividend, dividend growth pullback, CANSLIM and earnings trade tools.
- Add `relative_strength_screener` to rank stocks that beat a benchmark over both three and six months by their average excess return.
- Add English and Japanese GitHub Pages guides for all 48 tools, with offline tests for the guides.
- Add HTTP/SSE Host/Origin validation with DNS-rebinding protection. Loopback hosts are allowed by default; external hostnames require `MCP_ALLOWED_HOSTS`/`MCP_ALLOWED_ORIGINS` (entries are case/trailing-slash normalized and non-loopback IPv6 hosts get bracketed `host:port` forms).
- Split filter conversion into `src/finviz_client/filter_builder.py` and response formatting into `src/server_formatters.py`, and consolidate the duplicated filter-range branches and market-cap mappings.
- Add `finviz-mcp-server setup`, `doctor`, and `uninstall` commands for automatic MCP client configuration.
- Keep MCP stdio stdout clean by moving entry-point/debug output to logging.
- Honor documented `LOG_LEVEL` and `RATE_LIMIT_REQUESTS_PER_MINUTE` environment variables.
- Align transport environment variables on `MCP_TRANSPORT`, `MCP_HOST`, and `MCP_PORT`.
- Refresh README, setup, development guide, and generated tools reference.
- Add offline EDGAR client/tool tests and re-enable EDGAR test collection in CI.
- Align Python support on 3.11+, dependency metadata, and package/Docker build checks.

## 1.0.0

- Initial release of the Finviz MCP Server.
- Stock/ETF screeners, fundamentals, news, sector analysis, SEC/EDGAR tools, and field discovery.
- MCP stdio/SSE/streamable-http support and Docker image.
