# Development Guide

Guidance for developing and testing the Finviz MCP Server.

## Environment Setup

```bash
python3.11 -m venv venv
source venv/bin/activate  # macOS/Linux
# Windows: venv\Scripts\activate

pip install -e ".[dev]"
```

Python 3.11 or higher is required.

## Running the Server

```bash
# Installed entry point (stdio)
finviz-mcp-server

# Alternative entry points
python -m src.server
python run_server.py
```

## Setup and Diagnostics CLI

```bash
# --dry-run skips live validation and only reports planned changes
finviz-mcp-server setup --free --dry-run
finviz-mcp-server setup --client cursor
finviz-mcp-server doctor
finviz-mcp-server uninstall --client claude-desktop
```

The `finviz-mcp-server` entry point defaults to the stdio MCP server when run without arguments; subcommands handle client configuration and diagnostics. See [the CLI reference](cli.md) for all commands, flags and environment variables. `install-skill` and `setup --with-skill` require 1.0.2 or later.

## Claude Desktop bundle

For [installation and settings](claude-desktop.md), use [GitHub Releases](https://github.com/tradermonty/finviz-mcp-server/releases).
CI artifacts are temporary previews.
To build locally, run the following in a Git checkout with Python 3.11+.
The builder uses the standard library and Git. The validation and smoke checks
also need Node.js with npm, `uv`, the MCP Python SDK and internet access.

```bash
python scripts/build_mcpb.py
python -m zipfile -e build/mcpb/*.mcpb build/mcpb/inspect
npx --yes --ignore-scripts @anthropic-ai/mcpb@2.1.2 validate build/mcpb/inspect/manifest.json
python scripts/check_mcpb.py build/mcpb/*.mcpb
```

Use a clean `build/mcpb/` directory so the wildcard selects one version.
The build prints the SHA-256 and uses the version and runtime dependencies from
`pyproject.toml`. It packages tracked Python sources under `src/`, the launcher,
license and generated metadata. Stage new source files before building.
The smoke check launches the extracted bundle from a temporary directory with
blank settings. It makes no Finviz or SEC requests. CI uses the same artifact
on macOS and Windows. The PyPI and MCP Registry workflows remain independent.

### Publish an approved MCPB

Choose a successful `CI` push run on `main` after both desktop checks pass.
Copy its project version, full commit SHA, run ID and bundle SHA-256 into
`.github/mcpb-release.json`. Update the download links in both READMEs and
the [desktop guide](claude-desktop.md) for that version. The release workflow
checks the selected build in the pull request. For an older commit with
different workflows, keep a release branch pointing at that commit so
[GitHub can tag it](https://github.blog/changelog/2023-11-02-github-actions-enforcing-workflow-scope-when-creating-a-release/).

**Merging a change to the release record into main publishes the selected
artifact.** The workflow tags the source commit as `mcpb-v<version>`, attaches
the verified MCPB and its checksum, then downloads both anonymously. Existing
release assets are never replaced. Ordinary pushes leave releases unchanged.

## Testing

The default test suite is offline-safe; live/E2E tests are auto-marked and skipped.

```bash
# Offline tests
pytest -q

# Offline tests with coverage (baseline gate: 90%)
pytest -m "not e2e" -q --cov=src --cov-report=term-missing

# Live / E2E tests (requires FINVIZ_API_KEY; some require EDGAR_USER_AGENT)
pytest --run-e2e -m e2e

# Focused live provider smoke (same set used by .github/workflows/live-smoke.yml)
pytest --run-e2e -m e2e tests/test_live_mcp_smoke.py -q

# Generate/update the tool reference
python scripts/generate_tools_reference.py
```

### Offline coverage policy

Both CI Python versions must reach 90% line coverage across `src/`. The
initial offline measurement was 59.28%. Coverage is evaluated to two decimal
places. The Python 3.11 job publishes `coverage.xml` as `coverage-xml` even
when tests or the threshold fail, provided the report was generated.

Coverage improvement after the #155 test pass (identical on Python 3.11 and 3.12):

- Before: 85.89% (881 missed statements out of 6,244)
- After: 92.44% (472 missed statements out of 6,244)
- `fail_under` raised from 85 to 90 after both versions measured 92.44%

The remaining gap is concentrated in untested MCP tool result branches and
provider error paths. Raise `fail_under` again only after both Python versions
consistently exceed the next threshold.

The offline run deselects tests marked `e2e`. The package launcher
(`src/__main__.py`) and fallback MCP stub (`src/mcp/__init__.py`) are omitted.
The line exclusions in `pyproject.toml` cover explicit no-cover pragmas,
type-only guards and unimplemented stubs. Provider clients stay in scope.

Prioritize offline tests for news, sector and SEC CSV parsing, then formatter
edge cases and screener filters. Raise `fail_under` after both Python versions
consistently clear the next threshold. Document any change to exclusions here.

### Live provider smoke

Run **Live provider smoke** manually from Actions or on its Monday–Friday schedule at 22:00 UTC. Configure repository secrets `FINVIZ_API_KEY` and `EDGAR_USER_AGENT` independently. Each missing credential skips only its own checks. The job summary lists each path, result, row or tool count and required fields. Empty responses for the broad screens and AAPL reference queries fail the check. Raw provider output is suppressed.

### Desktop OS tests

CI runs a small portable offline subset on `macos-latest` and `windows-latest`
(`Desktop OS tests` job) in addition to the Ubuntu matrix and the desktop
bundle smoke tests:

```bash
pytest -q tests/test_cli_setup.py tests/test_skill_install.py \
  tests/test_stdio_hygiene.py tests/test_free_screener.py
```

The job first checks that at least 80 tests are collected so a runner cannot
pass by collecting nothing. Platform-specific skips:

- POSIX permission assertions (`0o600` on config files and backups) are
  skipped on Windows, where `chmod` only toggles the read-only bit.
- Symlink tests are skipped where the OS or account cannot create symlinks
  (Windows without developer mode or the symlink privilege).

## Code Quality

```bash
black --check --line-length=88 src/ tests/
isort --check-only --profile=black --line-length=88 src/ tests/
flake8 src/ tests/
mypy src/  # CI requires zero errors across src/
```

## Architecture Overview

- `src/server.py`: MCPServer tool registration and orchestration (48 tools); response formatting is delegated
- `src/server_formatters.py`: Earnings/screening response formatting and browser screener URL generation
- `src/finviz_client/base.py`: Finviz HTTP client, retry/rate limiting, CSV contracts, and field mapping
- `src/finviz_client/filter_builder.py`: Internal filter dictionary to Finviz URL parameter conversion
- `src/finviz_client/screener.py`: Preset screeners and ETF routing
- `src/finviz_client/news.py`: News retrieval
- `src/finviz_client/sector_analysis.py`: Sector/industry/country performance
- `src/finviz_client/sec_filings.py`: Finviz SEC listing tools
- `src/finviz_client/edgar_client.py`: SEC EDGAR API client
- `src/field_discovery/`: Field discovery metadata and tools
- `src/models.py`: Data models (`StockData`, `NewsData`, `SECFilingData`, etc.)
- `src/constants.py`: Finviz filter/field constants
- `src/relative_strength.py`: Relative-strength-vs-benchmark ranking and report formatting
- `src/kanchi_dividend.py`: Kanchi-style high-dividend filtering, flags, and report formatting
- `src/dividend_growth_pullback.py`: Dividend-growth RSI pullback scoring and report formatting
- `src/canslim.py`: CANSLIM component scoring and report formatting
- `src/earnings_trade_analyzer.py`: Post-earnings 5-factor scoring and report formatting
- `src/garp.py`: GARP growth/valuation/quality scoring and report formatting
- `src/institutional_flow.py`: Institutional-flow snapshot scoring and report formatting
- `src/transport_security.py`: HTTP/SSE Host/Origin validation settings
- `src/utils/validators.py`, `src/utils/formatters.py`, `src/utils/diagnostics.py`: Validation, formatting, credential-safe diagnostics

See [docs/dev/module-architecture.md](dev/module-architecture.md) for ownership and size targets.

## Configuration

Environment variables:

- `FINVIZ_API_KEY`: Finviz Elite API key (required to fetch data from Finviz)
- `EDGAR_USER_AGENT`: Required for the EDGAR API tools only
- `MCP_TRANSPORT`: `stdio` (default), `sse`, or `streamable-http`
- `MCP_HOST`: HTTP/SSE bind host (default `127.0.0.1`)
- `MCP_PORT`: HTTP/SSE port (default `8000`)
- `MCP_ALLOWED_HOSTS`: Extra Host headers allowed for HTTP/SSE (comma-separated)
- `MCP_ALLOWED_ORIGINS`: Extra Origin headers allowed for HTTP/SSE (comma-separated)
- `LOG_LEVEL`: `INFO` (default), `DEBUG`, `WARNING`, or `ERROR`
- `RATE_LIMIT_REQUESTS_PER_MINUTE`: Delay each request attempt by 60 divided by this value in seconds (default 100, or 0.6 seconds). Concurrent requests do not share a global quota.

## MCP Integration

### Claude Desktop

Configure `~/Library/Application Support/Claude/claude_desktop_config.json` (macOS) or `%APPDATA%\Claude\claude_desktop_config.json` (Windows):

```json
{
  "mcpServers": {
    "finviz": {
      "command": "/path/to/finviz-mcp-server/venv/bin/finviz-mcp-server",
      "args": [],
      "cwd": "/path/to/finviz-mcp-server",
      "env": {
        "FINVIZ_API_KEY": "your_finviz_elite_api_key",
        "LOG_LEVEL": "INFO",
        "RATE_LIMIT_REQUESTS_PER_MINUTE": "100"
      }
    }
  }
}
```

### Claude Code

Claude Code can use the same MCP server configuration. Keep secrets in your environment or `.env` file, never in committed files.

## Troubleshooting

- **Import errors**: Run `pip install -e ".[dev]"` with Python 3.11+.
- **Authentication**: Set `FINVIZ_API_KEY` to a valid Finviz Elite key. Missing or rejected keys produce an explicit authentication error.
- **EDGAR errors**: Set `EDGAR_USER_AGENT` to a non-empty SEC-compliant User-Agent.
- **Rate limits**: Adjust `RATE_LIMIT_REQUESTS_PER_MINUTE` or the client delay.
- **Data parsing errors**: Check `docs/dev/finviz-export-migration.md` for provider contract notes.

## Contributing

See [CONTRIBUTING.md](../CONTRIBUTING.md) for the contributor entry point and dependency-update policy.

- Follow PEP 8 and the existing black/isort/flake8 configuration.
- Add tests for new behavior and keep live tests opt-in via `pytest.mark.e2e`.
- Update `docs/tools_reference.md` with `scripts/generate_tools_reference.py` when tool signatures change.
- Keep credentials out of logs, diagnostics, examples, and MCP responses.
