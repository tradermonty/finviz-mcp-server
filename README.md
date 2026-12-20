# Finviz MCP Server

<!-- mcp-name: io.github.tradermonty/finviz-mcp-server -->

**English** | [日本語](https://github.com/tradermonty/finviz-mcp-server/blob/main/README_ja.md)

A Model Context Protocol (MCP) server that provides stock and ETF screening, fundamental analysis, news, sector analysis, SEC filings, and EDGAR data for AI assistants.

**[Quick Start Guide](https://tradermonty.github.io/finviz-mcp-server/html/finviz-mcp-server-usage-guide-en.html)** · **[簡単利用ガイド（日本語）](https://tradermonty.github.io/finviz-mcp-server/html/finviz-mcp-server-usage-guide-ja.html)**

[PyPI](https://pypi.org/project/finviz-mcp-server/) · [Installation](#install-with-pipx)

**Claude Desktop on macOS or Windows** · [Download the MCPB](https://github.com/tradermonty/finviz-mcp-server/releases/download/mcpb-v1.0.1/finviz-mcp-server-1.0.1.mcpb) · [Installation guide](https://github.com/tradermonty/finviz-mcp-server/blob/main/docs/claude-desktop.md). You can skip the pipx steps below.

## Features

- **48 MCP tools** for stock/ETF screening, fundamentals, news, sector analysis, SEC/EDGAR filings, field discovery, and custom raw Finviz screens
- **Finviz Elite integration** for CSV export and quote data
- **Stock and ETF product routing** with explicit `type=stocks` / `type=etf` export requests
- **Extended fundamental fields** for stocks and ETFs, including AUM, expense ratio, NAV, flows, and technical indicators
- **SEC/EDGAR support** through Finviz SEC listings and the SEC EDGAR API
- **Flexible custom screens** using raw Finviz filter codes
- **Safe diagnostics** that keep credentials out of MCP responses and logs

See [docs/tools_reference.md](https://github.com/tradermonty/finviz-mcp-server/blob/main/docs/tools_reference.md) for the complete generated tool reference.

## Requirements

- Python 3.11 or higher
- **Finviz Elite subscription and API key** (required to fetch data from Finviz)
- `EDGAR_USER_AGENT` for the five EDGAR API tools (for example `"Your Name your.email@example.com"`)

Public links, EDGAR and field discovery work without a Finviz key. The server can start without `FINVIZ_API_KEY`, but Finviz calls return an explicit authentication error.

## Install with pipx

Use Python 3.11+ and [pipx](https://pipx.pypa.io/stable/installation/) to install from [PyPI](https://pypi.org/project/finviz-mcp-server/). pipx creates the environment for you. Git is optional.

```bash
pipx install finviz-mcp-server
```

Choose **free** to view results in your browser or **Elite** to fetch Finviz data in Claude.

If the command is missing, run `pipx ensurepath` and reopen your terminal. Update the PyPI installation with `pipx upgrade finviz-mcp-server`.

<details><summary>Alternative for developers working from source</summary>

```bash
git clone https://github.com/tradermonty/finviz-mcp-server.git
cd finviz-mcp-server

python3.11 -m venv venv
source venv/bin/activate  # macOS/Linux
# Windows: venv\Scripts\activate

pip install -e .
```

</details>

## Create a free screener link

No API key is needed. Run both commands and restart Claude Desktop.

```bash
finviz-mcp-server setup --free --client claude-desktop
finviz-mcp-server doctor --free --client claude-desktop
```

> Use build_finviz_screener_url to link to small caps with a dividend yield over 3%.

Open the link in your browser and check the active filters. Results stay in the browser. Some filters require Elite. Existing keys are preserved.

## Agent skill and MCP prompts

> **Version note:** `install-skill`, `setup --with-skill`, the connection-time
> tool guidance and the MCP prompts below require **1.0.2 or later**. PyPI
> 1.0.1 ships `setup`, `doctor`, `serve`/`run` and `uninstall` only. With
> 1.0.1, copy the
> [`skills/finviz-mcp`](https://github.com/tradermonty/finviz-mcp-server/tree/main/skills/finviz-mcp)
> folder from the repository to `~/.claude/skills/finviz-mcp` (Claude Code)
> or `~/.agents/skills/finviz-mcp` (Codex), and ask for the tools directly
> (for example `build_finviz_screener_url`) instead of the MCP prompts.

The server sends tool selection guidance at connection time (1.0.2+). The optional [finviz-mcp skill](https://github.com/tradermonty/finviz-mcp-server/blob/main/skills/finviz-mcp/SKILL.md) adds filter examples, multi-step workflows and guidance on interpreting results.

**Claude Code** — register the local server and install the skill in one step. Omit `--free` for Elite setup.

```bash
finviz-mcp-server setup --client claude-code --with-skill --free
```

**Codex CLI** — register the local server if needed, then install the skill.

```bash
codex mcp add finviz -- finviz-mcp-server
finviz-mcp-server install-skill --client codex
```

Already connected? Use `finviz-mcp-server install-skill --client claude-code` or the Codex install command alone. Neither changes MCP settings or requests a key. Add `--dry-run` to preview the destination.

| Client | User skill directory | Try in a new session |
| --- | --- | --- |
| Claude Code | `~/.claude/skills/finviz-mcp` | `/finviz-mcp Link to small caps yielding over 3%.` |
| Codex | `~/.agents/skills/finviz-mcp` | `$finviz-mcp Link to small caps yielding over 3%.` |

The installer leaves identical files alone and refuses to overwrite differences. To update, move the old folder outside the skills directory and reinstall. To remove only the skill, move that folder out. `uninstall` only removes the MCP entry.

Clients that support MCP prompts can also request `free_screener_link(criteria)`, `post_earnings_review()` and `dividend_pullback_review()` without installing the skill (1.0.2+). Prompts provide instructions. Retrieving Finviz data requires Elite, while a public link only opens the screen in your browser.

## Elite setup

```bash
finviz-mcp-server setup --client claude-desktop
finviz-mcp-server doctor --client claude-desktop
```

`setup` prompts for your Finviz Elite API key (or reads `FINVIZ_API_KEY`), validates it, detects existing Claude Desktop / Claude Code / Cursor / Windsurf configurations, backs up existing files, and writes the `finviz` server entry.

Useful commands:

```bash
# --dry-run skips live API validation and only shows planned changes
finviz-mcp-server setup --dry-run
finviz-mcp-server setup --client cursor
finviz-mcp-server doctor
finviz-mcp-server uninstall --client claude-desktop
```

The generated configuration stores `FINVIZ_API_KEY` in the client config file with user-only permissions where supported. Restart your MCP client after setup.

See [docs/cli.md](https://github.com/tradermonty/finviz-mcp-server/blob/main/docs/cli.md) for every command, flag and environment variable (free vs Elite examples included). Hosted server settings are separate; see [deploy/cloud/README.md](https://github.com/tradermonty/finviz-mcp-server/blob/main/deploy/cloud/README.md).

- `setup` pins local commands to `MCP_TRANSPORT=stdio` and refuses to overwrite a remote `finviz` entry.
- `doctor` checks the environment first. Use `doctor --client cursor` to check Cursor's configuration directly, even if a key is set in your shell. Pair `--config-path` with a single client.
- `setup` and `uninstall` follow existing config symlinks and reject broken links. They keep the five most recent timestamped backups next to the target file. Backups may contain previous API keys.

## Manual configuration for source installs

Copy `.env.example` to `.env` and set your Finviz Elite API key:

```bash
cp .env.example .env
```

```env
FINVIZ_API_KEY=your_finviz_elite_api_key_here
```

Environment variables:

- `FINVIZ_API_KEY`: Finviz Elite API key (required to fetch data from Finviz)
- `EDGAR_USER_AGENT`: SEC-required User-Agent for the EDGAR API tools (`get_edgar_filing_content`, `get_multiple_edgar_filing_contents`, `get_edgar_company_filings`, `get_edgar_company_facts`, `get_edgar_company_concept`)
- `MCP_TRANSPORT`: Transport mode (`stdio` default, `sse`, or `streamable-http`)
- `MCP_HOST`: HTTP/SSE bind host (default `127.0.0.1`)
- `MCP_PORT`: HTTP/SSE port (default `8000`)
- `MCP_ALLOWED_HOSTS`: Extra allowed Host headers for HTTP/SSE (comma-separated)
- `MCP_ALLOWED_ORIGINS`: Extra allowed Origin headers for HTTP/SSE (comma-separated)
- `LOG_LEVEL`: Logging level (`INFO`, `DEBUG`, `WARNING`, `ERROR`; default `INFO`)
- `RATE_LIMIT_REQUESTS_PER_MINUTE`: Delay each request attempt by 60 divided by this value in seconds (default 100, or 0.6 seconds). Concurrent requests do not share a global quota.

Finviz SEC listing tools (`get_sec_filings`, `get_major_sec_filings`, `get_insider_sec_filings`, `get_sec_filing_summary`) use the Finviz key and do not require `EDGAR_USER_AGENT`.

## Running the Server

```bash
# Installed entry point (stdio)
finviz-mcp-server

# Alternative: module entry point
python -m src.server

# Alternative: helper script
python run_server.py
```

### Claude Desktop

Add the server to `claude_desktop_config.json`:

```json
{
  "mcpServers": {
    "finviz": {
      "command": "/absolute/path/to/finviz-mcp-server/venv/bin/finviz-mcp-server",
      "args": [],
      "cwd": "/absolute/path/to/finviz-mcp-server",
      "env": {
        "FINVIZ_API_KEY": "your_api_key_here",
        "LOG_LEVEL": "INFO",
        "RATE_LIMIT_REQUESTS_PER_MINUTE": "100"
      }
    }
  }
}
```

### Docker (SSE / Streamable HTTP)

```bash
docker build -t finviz-mcp-server .

# Local-only host exposure (recommended)
docker run -d -p 127.0.0.1:8000:8000 \
  -e MCP_TRANSPORT=sse \
  -e MCP_HOST=0.0.0.0 \
  -e MCP_PORT=8000 \
  -e FINVIZ_API_KEY=your_key \
  finviz-mcp-server
```

When running directly on the host, `MCP_HOST` defaults to `127.0.0.1`. Only set `MCP_HOST=0.0.0.0` when you intentionally need network exposure, and restrict access at the host/firewall/reverse-proxy layer. HTTP/SSE transports enforce DNS-rebinding protection with Host/Origin validation: loopback Host headers are allowed by default, and external hostnames/origins must be listed in `MCP_ALLOWED_HOSTS` / `MCP_ALLOWED_ORIGINS` (comma-separated).

## Tool Examples

### Stock and ETF Screeners

```python
# Earnings stocks
earnings_screener(
    earnings_date="today_after",
    market_cap="large",
    min_price=10,
    min_volume=1000000,
    sectors=["Technology", "Healthcare"],
)

# Fixed-criteria screeners take no parameters
volume_surge_screener()
uptrend_screener()
earnings_premarket_screener()
earnings_afterhours_screener()
earnings_trading_screener()

# ETFs
etf_screener(asset_class="equity", min_aum=1_000_000_000, max_expense_ratio=0.5)

# Custom raw Finviz filters
custom_screener(filters="cap_large,fa_div_o3,fa_roe_o15", order="-marketcap")
```

### Fundamentals and Technicals

```python
get_stock_fundamentals(
    ticker="AAPL",
    data_fields=["price", "pe_ratio", "eps", "dividend_yield", "market_cap"],
)

get_multiple_stocks_fundamentals(
    tickers=["AAPL", "MSFT", "GOOGL"],
    data_fields=["price", "market_cap", "pe_ratio"],
)

# Price position versus SMA 20/50/200
get_moving_average_position(ticker="AAPL")
```

### News, Sectors, SEC, and EDGAR

```python
get_stock_news(tickers="AAPL", days_back=7)
get_market_news(days_back=3, max_items=20)
get_sector_news(sector="Technology", days_back=5, max_items=15)

get_sector_performance()
get_industry_performance()
get_country_performance()
get_capitalization_performance()

get_sec_filings(ticker="AAPL", days_back=30)
get_major_sec_filings(ticker="AAPL", days_back=90)
get_insider_sec_filings(ticker="AAPL", days_back=30)
get_sec_filing_summary(ticker="AAPL", days_back=90)

# Requires EDGAR_USER_AGENT
get_edgar_company_filings(ticker="AAPL", form_types=["10-K", "10-Q"], max_count=5)
get_edgar_company_facts(ticker="AAPL")
get_edgar_company_concept(ticker="AAPL", concept="Assets", taxonomy="us-gaap")
```

### Field Discovery

```python
list_available_fields()
get_field_categories()
describe_field(field_name="pe_ratio")
search_fields(keyword="dividend")
validate_fields(field_names=["price", "pe_ratio", "unknown_field"])
```

## Development

```bash
pip install -e ".[dev]"

# Offline tests (live/E2E tests are skipped by default)
pytest -q

# Offline tests with coverage baseline gate (85%)
pytest -m "not e2e" -q --cov=src --cov-report=term-missing

# Lint and formatting
black --check --line-length=88 src/ tests/
isort --check-only --profile=black --line-length=88 src/ tests/
flake8 src/ tests/

# Optional: live tests
pytest --run-e2e -m e2e

# Focused live provider smoke
pytest --run-e2e -m e2e tests/test_live_mcp_smoke.py -q
```

### CI and live provider checks

- [CI workflow history](https://github.com/tradermonty/finviz-mcp-server/actions/workflows/ci.yml) — lint, type check, offline tests on Python 3.11/3.12 and macOS/Windows, packaging, desktop bundle and hosted-server jobs. Open the latest `Test (Python 3.11)` job and download the `coverage-xml` artifact to inspect the coverage report.
- [Live provider smoke history](https://github.com/tradermonty/finviz-mcp-server/actions/workflows/live-smoke.yml) — runs manually or Monday–Friday at 22:00 UTC. Configure repository secrets `FINVIZ_API_KEY` and `EDGAR_USER_AGENT` independently. Open a run and read its job summary table (`Provider path | Result | Rows or tools | Required fields`). Empty responses for the broad screens and AAPL reference queries fail the check, and raw provider output is suppressed.

How to read the live smoke summary:

| Summary state | Meaning |
|---|---|
| `Passed` | The check returned the required fields for the configured provider. |
| `Skipped (missing FINVIZ_API_KEY)` / `Skipped (missing EDGAR_USER_AGENT)` | The credential is not configured. This is not a pass; configure the repository secret to cover the path. |
| Failure text (e.g. `Missing or invalid required fields`) | The check ran and failed. |
| No run in the workflow history | The workflow has never run (or no run is visible); provider health is unknown. |

A successful workflow exit means only that no configured check failed. Skipped or never-run checks do not show green provider health.

More details:

- [Developer Guide](https://github.com/tradermonty/finviz-mcp-server/blob/main/docs/development_guide.md)
- [Setup Guide](https://github.com/tradermonty/finviz-mcp-server/blob/main/docs/setup.md)
- [Tools Reference](https://github.com/tradermonty/finviz-mcp-server/blob/main/docs/tools_reference.md)
- [Finviz Export Migration Notes](https://github.com/tradermonty/finviz-mcp-server/blob/main/docs/dev/finviz-export-migration.md)
- [GitHub Pages Usage Guide](https://tradermonty.github.io/finviz-mcp-server/)
- [Changelog](https://github.com/tradermonty/finviz-mcp-server/blob/main/CHANGELOG.md)
- [Contributing Guide](https://github.com/tradermonty/finviz-mcp-server/blob/main/CONTRIBUTING.md)
- [Security Policy](https://github.com/tradermonty/finviz-mcp-server/blob/main/SECURITY.md)

## Error Handling and Security

- Missing or rejected Finviz credentials return explicit authentication errors instead of empty results.
- Credentials are confined to outbound requests and are redacted from diagnostics and MCP error messages.
- HTTP failures are retried with exponential backoff; authentication failures are not retried.
- Logs go to stderr so MCP stdio transport remains protocol-safe.

## License

MIT License. See [LICENSE](https://github.com/tradermonty/finviz-mcp-server/blob/main/LICENSE).

## Disclaimer

This tool is for educational and research purposes only. It is not investment advice. Always conduct your own research before making investment decisions.
