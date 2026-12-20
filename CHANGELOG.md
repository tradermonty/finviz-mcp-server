# Changelog

All notable changes to this project are documented in this file.

## Unreleased

- Add `SECURITY.md` and `CONTRIBUTING.md`, and document GitHub private vulnerability reporting.
- Document the MCP Python SDK 2.x compatibility assessment and keep the 1.x constraints; Dependabot ignores `mcp` major updates (see `docs/dev/mcp-sdk-2-migration.md`).
- Pin GitHub Actions to release commit SHAs and add grouped Dependabot updates for Actions and Python manifests.
- Raise the offline coverage gate to 85%; Python 3.11 and 3.12 both measure 85.89%.
- Add MCP tool selection guidance, three research prompts and an optional
  `finviz-mcp` skill for Claude Code and Codex. Install it with `install-skill`
  or add `--with-skill` to Claude Code setup.
- Add per-request Finviz keys for hosted servers (`src.request_context`, `FinvizFastMCP.api_key_resolver`). Local use is unchanged; a hosted request's key always wins, never falls back to `FINVIZ_API_KEY`, and is redacted from logs and errors.
- Add `deploy/cloud/`: a multi-user hosted server for Claude and ChatGPT connectors with OAuth sign-in, keys sealed in encrypted tokens (no server-side storage), a callback allowlist and per-user rate limits. Not part of the PyPI package.
- Add a one-click Claude Desktop extension (MCPB) build, smoke tests and a verified release workflow.
- Parse Finviz four-digit SEC filing dates and exclude invalid dates from period filters.
- Accept hyphenated Finviz share-class symbols (such as `BRK-B` and `BF-A`) in single and batch tools.
- Reject non-positive `days_back` and `max_results` in the SEC filing tools.
- Reclaim idle per-user rate limiter windows in the hosted service.
- Keep ambient `.env` settings out of the MCPB runtime across supported `python-dotenv` versions.
- Interleave accumulation and distribution rows in `institutional_flow_tracker(direction="all")` so neither side is crowded out by the result limit.
- Reject non-finite required GARP metrics before filtering and scoring.
- Validate SEC filing document inputs (`accession_number`, `primary_document`) before URL lookup.
- Rate-limit Finviz key verification on the hosted `/connect` endpoint.

## 1.0.1

- Recommend the published PyPI package in the English and Japanese setup guides.
- Build verified MCP Registry metadata from the PyPI distributions and publish it with GitHub OIDC after approved PyPI releases.

## 1.0.0

- Initial release of the Finviz MCP Server.
- Stock/ETF screeners, fundamentals, news, sector analysis, SEC/EDGAR tools, and field discovery.
- MCP stdio/SSE/streamable-http support and Docker image.
- Add `finviz-mcp-server setup`, `doctor`, `uninstall`, `install-skill`, and `serve` commands for automatic MCP client configuration.
- Add public Finviz screener links and keyless setup and diagnostics with `--free`.
- Add GARP, institutional-flow, Kanchi dividend, dividend growth pullback, CANSLIM, earnings trade and relative-strength screener tools. Missing P/FCF is omitted from GARP valuation scoring.
- Add English and Japanese GitHub Pages usage guides for all 48 tools, with offline contract tests.
- Add HTTP/SSE Host/Origin validation with DNS-rebinding protection. Loopback hosts are allowed by default; external hostnames require `MCP_ALLOWED_HOSTS`/`MCP_ALLOWED_ORIGINS` (entries are case/trailing-slash normalized and non-loopback IPv6 hosts get bracketed `host:port` forms).
- Split filter conversion into `src/finviz_client/filter_builder.py` and response formatting into `src/server_formatters.py`, and consolidate duplicated filter-range and market-cap logic.
- Test pipx installation and client configuration in CI and prepare manual PyPI releases.
- Keep MCP stdio stdout clean, honor `LOG_LEVEL` and `RATE_LIMIT_REQUESTS_PER_MINUTE`, and align transport environment variables.
- Refresh README, setup and development guides, and the generated tools reference.
- Add offline EDGAR tests, align Python support on 3.11+, and verify package/Docker builds.
