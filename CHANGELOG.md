# Changelog

All notable changes to this project are documented in this file.

## Unreleased

- Add GitHub Pages EN/JA usage guides for the current 40-tool contract, with offline Pages contract tests.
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
