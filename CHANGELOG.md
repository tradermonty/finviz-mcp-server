# Changelog

All notable changes to this project are documented in this file.

Release artifacts are built from `main` per channel. The PyPI package and the
Claude Desktop bundle (MCPB) can come from different commits; each section
below records the commit and workflow run that produced the artifact.

## Unreleased

Changes merged after PyPI `1.0.1` (`eb91ad1`) and after the Claude Desktop
bundle `mcpb-v1.0.1` (`fd29234`). These are prepared for the next patch release
(`1.0.2`); see `docs/dev/release-readiness-1.0.2.md`.

### PyPI package (next release: 1.0.2)

- Add MCP tool selection guidance, three research prompts and an optional
  `finviz-mcp` skill for Claude Code and Codex. Install it with `install-skill`
  or add `--with-skill` to Claude Code setup. (#110)
- Parse Finviz four-digit SEC filing dates and exclude invalid dates from period filters. (#119)
- Accept hyphenated Finviz share-class symbols (such as `BRK-B` and `BF-A`) in single and batch tools. (#120)
- Add per-request Finviz keys for hosted servers (`src.request_context`, `FinvizFastMCP.api_key_resolver`). Local use is unchanged; a hosted request's key always wins, never falls back to `FINVIZ_API_KEY`, and is redacted from logs and errors. (#121)
- Add `deploy/cloud/`: a multi-user hosted server for Claude and ChatGPT connectors with OAuth sign-in, keys sealed in encrypted tokens (no server-side storage), a callback allowlist and per-user rate limits. Not part of the PyPI package. (#121)
- Validate SEC filing document inputs (`accession_number`, `primary_document`) before URL lookup. (#125)
- Reject non-positive `days_back` and `max_results` in the SEC filing tools. (#123)
- Reclaim idle per-user rate limiter windows in the hosted service. (#124)
- Keep ambient `.env` settings out of the MCPB runtime across supported `python-dotenv` versions. (#126)
- Interleave accumulation and distribution rows in `institutional_flow_tracker(direction="all")` so neither side is crowded out by the result limit. (#127)
- Reject non-finite required GARP metrics before filtering and scoring. (#128)
- Rate-limit Finviz key verification on the hosted `/connect` endpoint. (#129)
- Add `SECURITY.md` and `CONTRIBUTING.md`, and document GitHub private vulnerability reporting. (#134)
- Pin GitHub Actions to release commit SHAs and add grouped Dependabot updates for Actions and Python manifests. (#135)
- Raise the offline coverage gate to 90%; Python 3.11 and 3.12 both measure 92.44%. (#155)
- Run portable CLI and stdio tests on macOS and Windows, refresh architecture and review tracking, add the hosted staging checklist and link CI/live-provider history from both READMEs. (#137, #138, #139, #140)
- Document the MCP Python SDK 2.x compatibility assessment and keep the 1.x constraints; Dependabot ignores `mcp` major updates (see `docs/dev/mcp-sdk-2-migration.md`). (#154)
- Migrate local and hosted runtimes to MCP Python SDK 2.x (`mcp>=2.4.0,<3`, hosted `mcp==2.4.0`), including constructor auth, transport arguments, and updated test contracts. (#159)
- Add a CLI reference, mark commands that require 1.0.2 or later, and add a documented-CLI release check. (#131)

### Claude Desktop bundle (next release: MCPB v1.0.2)

Changes after `mcpb-v1.0.1` (`fd29234`) that ship inside the bundle (`src/`, launcher and metadata):

- Add per-request Finviz keys for hosted servers (`src.request_context`, `FinvizFastMCP.api_key_resolver`). (#121)
- Validate SEC filing document inputs (`accession_number`, `primary_document`) before URL lookup. (#125)
- Reject non-positive `days_back` and `max_results` in the SEC filing tools. (#123)
- Keep ambient `.env` settings out of the MCPB runtime across supported `python-dotenv` versions. (#126)
- Interleave accumulation and distribution rows in `institutional_flow_tracker(direction="all")`. (#127)
- Reject non-finite required GARP metrics before filtering and scoring. (#128)
- Add the verified MCPB release workflow and release record. (#122)

## 1.0.1 - 2026-12-20

### PyPI package (`eb91ad1`, run 50658977409)

- Recommend the published PyPI package in the English and Japanese setup guides. (#111)
- Build verified MCP Registry metadata from the PyPI distributions and publish it with GitHub OIDC after approved PyPI releases. (#112, #113)

### Claude Desktop bundle v1.0.1 (`fd29234`, run 50666504367)

The bundle ships the server and Desktop launcher. The separate Claude Code and Codex skill files are not bundled.

- Add MCP tool selection guidance and three research prompts. (#110)
- Add a one-click Claude Desktop extension (MCPB) build, smoke tests and cross-platform checks. (#116)
- Parse Finviz four-digit SEC filing dates and exclude invalid dates from period filters. (#119)
- Accept hyphenated Finviz share-class symbols (such as `BRK-B` and `BF-A`) in single and batch tools. (#120)

## 1.0.0 - 2026-12-20 (PyPI, `beab4fa`, run 50643636843)

- Initial release of the Finviz MCP Server.
- Stock/ETF screeners, fundamentals, news, sector analysis, SEC/EDGAR tools, and field discovery.
- MCP stdio/SSE/streamable-http support and Docker image.
- Add `finviz-mcp-server setup`, `doctor`, `uninstall`, and `serve` commands for automatic MCP client configuration.
- Add public Finviz screener links and keyless setup and diagnostics with `--free`.
- Add GARP, institutional-flow, Kanchi dividend, dividend growth pullback, CANSLIM, earnings trade and relative-strength screener tools. Missing P/FCF is omitted from GARP valuation scoring.
- Add English and Japanese GitHub Pages usage guides for all 48 tools, with offline contract tests.
- Add HTTP/SSE Host/Origin validation with DNS-rebinding protection. Loopback hosts are allowed by default; external hostnames require `MCP_ALLOWED_HOSTS`/`MCP_ALLOWED_ORIGINS` (entries are case/trailing-slash normalized and non-loopback IPv6 hosts get bracketed `host:port` forms).
- Split filter conversion into `src/finviz_client/filter_builder.py` and response formatting into `src/server_formatters.py`, and consolidate duplicated filter-range and market-cap logic.
- Test pipx installation and client configuration in CI and prepare manual PyPI releases.
- Keep MCP stdio stdout clean, honor `LOG_LEVEL` and `RATE_LIMIT_REQUESTS_PER_MINUTE`, and align transport environment variables.
- Refresh README, setup and development guides, and the generated tools reference.
- Add offline EDGAR tests, align Python support on 3.11+, and verify package/Docker builds.
