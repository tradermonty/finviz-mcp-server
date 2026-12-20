# CLI reference

`finviz-mcp-server` runs the stdio/SSE MCP server by default and provides
subcommands for client configuration, diagnostics and the optional agent skill.

## Availability by version

PyPI `1.0.1` exposes `setup`, `doctor`, `serve`/`run` and `uninstall`.
`install-skill` and `setup --with-skill` require `1.0.2` or later.

| Command | 1.0.1 | 1.0.2+ |
|---|---|---|
| `setup`, `doctor`, `serve` / `run`, `uninstall` | yes | yes |
| `setup --free`, `doctor --free` | yes | yes |
| `install-skill`, `setup --with-skill` | no | yes |

## Commands and flags

Run `finviz-mcp-server --help` or `finviz-mcp-server <command> --help` for the
authoritative help text. Run `finviz-mcp-server` with no arguments to start the
stdio MCP server.

### `setup`

Configure the `finviz` server entry in one or more MCP client configs.

| Flag | Meaning |
|---|---|
| `--client` | `claude-desktop`, `claude-code`, `cursor`, `windsurf`, `all`, `auto` (default), or comma-separated |
| `--config-path` | Override the client config path (requires a single client) |
| `--free` | Configure public screener links without requesting an API key |
| `--api-key` | Finviz Elite API key (prefer `FINVIZ_API_KEY` or the interactive prompt) |
| `--skip-validation` | Do not call Finviz to validate the key |
| `--dry-run` | Show planned changes without writing files or validating live |
| `--with-skill` | Also install the user skill (requires `--client claude-code`, 1.0.2+) |

### `doctor`

Check Python, credential sources, live Finviz validation and the resolved
server command.

| Flag | Meaning |
|---|---|
| `--client` | Inspect the selected client config directly (default `auto` checks the environment first) |
| `--free` | Check local stdio registration without a Finviz API call |
| `--config-path` | Override the client config path |
| `--skip-validation` | Skip live Finviz validation |

### `serve` (alias `run`)

Start the MCP server with the transport selected by environment variables.
No command flags.

### `uninstall`

Remove the `finviz` entry from client configuration.

| Flag | Meaning |
|---|---|
| `--client` | Client(s) to update (default `auto`) |
| `--config-path` | Override the client config path |
| `--dry-run` | Show changes without writing files |

### `install-skill` (1.0.2+)

Install the bundled `finviz-mcp` skill without changing MCP settings.

| Flag | Meaning |
|---|---|
| `--client` | `claude-code` or `codex` (required) |
| `--dry-run` | Check the destination without writing files |

## Examples: free vs Elite

Free (public screener links, no API key):

```bash
finviz-mcp-server setup --free --client claude-desktop
finviz-mcp-server doctor --free --client claude-desktop
# 1.0.2+ only
finviz-mcp-server setup --client claude-code --with-skill --free
```

Elite (Finviz data, key validated against Finviz):

```bash
finviz-mcp-server setup --client claude-desktop
finviz-mcp-server doctor --client claude-desktop
finviz-mcp-server setup --client cursor --dry-run
```

To remove the registration, run `finviz-mcp-server uninstall --client claude-desktop`.

Skill only (1.0.2+):

```bash
finviz-mcp-server install-skill --client claude-code --dry-run
finviz-mcp-server install-skill --client codex
```

## Environment variables

| Variable | Default | Meaning |
|---|---|---|
| `FINVIZ_API_KEY` | unset | Finviz Elite API key. Without it, Finviz tools return an explicit authentication error; public links and field discovery still work |
| `EDGAR_USER_AGENT` | unset | Name and contact email for SEC EDGAR API tools (required for the EDGAR tools only) |
| `MCP_TRANSPORT` | `stdio` | `stdio`, `sse` or `streamable-http` |
| `MCP_HOST` | `127.0.0.1` | Bind host for HTTP/SSE transports |
| `MCP_PORT` | `8000` | Bind port for HTTP/SSE transports |
| `MCP_ALLOWED_HOSTS` | loopback only | Extra allowed `Host` headers for HTTP/SSE (comma-separated) |
| `MCP_ALLOWED_ORIGINS` | loopback only | Extra allowed `Origin` headers for HTTP/SSE (comma-separated) |
| `LOG_LEVEL` | `INFO` | Logging level (logs go to stderr) |
| `RATE_LIMIT_REQUESTS_PER_MINUTE` | `100` | Finviz request pacing (delay between attempts is 60 divided by this value) |

## Hosted settings are separate

The hosted multi-user server (`deploy/cloud/`) uses its own `FINVIZ_CLOUD_*`
settings and OAuth. They are not read by the local CLI. See
[deploy/cloud/README.md](../deploy/cloud/README.md).
