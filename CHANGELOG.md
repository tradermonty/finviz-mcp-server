# Changelog

All notable changes to this project are documented in this file.

## Unreleased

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
