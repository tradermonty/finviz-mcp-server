# MCP Python SDK 2.x compatibility assessment

Date: 2026-12-20
Status: **migration completed on mcp 2.4.0**
Tracking: issue #154 (assessment) and #159 (migration). Related: #147 and #150 (Dependabot PRs
that mixed the `mcp` major upgrade with compatible updates and failed CI).

## Decision

- Migrated local and hosted runtimes to `mcp>=2.4.0,<3` (`pyproject.toml` and root `requirements.txt`) and
  `mcp==2.4.0` (`deploy/cloud/requirements.txt`).
- Removed the Dependabot `mcp` major-update ignore after the migration passed local, hosted, packaging,
  and stdio contract tests.
- The 1.x findings below are retained as the historical assessment that guided the migration.

## SDK 2.x findings (tested with mcp 2.4.0, Python 3.11 and 3.12)

Verified in isolated virtual environments with `mcp==2.4.0` and the package runtime dependencies.

- `mcp.server.fastmcp` no longer exists. Importing it raises `ModuleNotFoundError` with a pointer to
  the migration guide (FastMCP was renamed to `MCPServer` in `mcp.server.mcpserver`).
- Present and import-compatible in 2.4.0:
  `mcp.server.mcpserver` (`MCPServer`, `Context`), `mcp.server.transport_security`
  (`TransportSecuritySettings`, `TransportSecurityMiddleware`), `mcp.server.auth.provider`
  (provider classes, `ProviderTokenVerifier`, `construct_redirect_uri`), `mcp.server.auth.settings`
  (`AuthSettings`, `ClientRegistrationOptions`), `mcp.shared.auth`
  (`OAuthClientInformationFull`, `OAuthToken`), `mcp.types.TextContent`, `mcp.client.stdio` and the
  top-level `mcp` client (`ClientSession`, `StdioServerParameters`).
- `ToolError` moved from `mcp.server.fastmcp.exceptions` to `mcp.server.mcpserver.exceptions`.
- `MCPServer` differences addressed by this migration (see Inventory):
  - SDK 2.x removed `get_context()`. The `FinvizFastMCP.call_tool(name, arguments, context=None)`
    override accepts the SDK context and passes it to the per-request key resolver. For direct
    calls without a context, it creates one if a resolver is configured.
  - `MCPServer.settings` exists, but its configurable fields changed. `host`, `port`,
    `transport_security`, `stateless_http` and `json_response` are no longer settings fields;
    pass them to `run(transport=..., host=..., port=..., transport_security=...)`, `sse_app(...)`
    or `streamable_http_app(stateless_http=..., json_response=..., transport_security=...,
    host=...)`.
  - `_mcp_server` was removed; instructions are the read-only `instructions` constructor argument
    (`MCPServer(name=..., instructions=server_instructions(...))`). Assigning
    `server.instructions = ...` raises `AttributeError: property 'instructions' has no setter`.
  - Auth is constructor input (`MCPServer(auth=..., auth_server_provider=...)`); the hosted app
    now constructs an auth-enabled server instead of assigning `server.settings.auth`,
    `server._auth_server_provider` and `server._token_verifier` after import.
    `streamable_http_app()` does not accept auth settings directly.
  - `call_tool(...)` returns `CallToolResult | InputRequiredResult`, not the 1.x tuple/list shape.
  - `server._tool_manager` and `Tool.fn` / `Tool.is_async` still exist on instances in 2.4.0 (used
    by `offload_sync_tools`), but they are internals without compatibility guarantees.

## Migration verification results

| Check | MCP 1.30.0 baseline | MCP 2.4.0 migrated |
|---|---|---|
| Tools | 48 | 48 |
| Prompts | 3 | 3 |
| `outputSchema` | 48 tools | 48 tools |
| Input schemas | baseline | match, excluding generated title differences |
| Prompt definitions | baseline | match |
| Free URL text output | normal | normal |
| Free URL `structuredContent` | present | present |
| Local suite | — | 936 passed, 81 skipped (92.47% coverage) |
| [CI offline suite](https://github.com/tradermonty/finviz-mcp-server/actions/runs/50695401554) (Python 3.11 and 3.12) | — | 940 passed, 1 skipped, 76 deselected per version (92.49% coverage, 90% gate) |
| Hosted OAuth + Redis tests | — | 17 passed |
| MCPB build + smoke | — | passed (48 tools) |
| CI Docker build | — | passed |

All 48 tool decorators explicitly set `structured_output=True`. The free URL tool
returned the same `structuredContent.result` over stdio in both versions. The SDK
2.4.0 output schema adds optional `annotations.lastModified` and defaults
`TextContent.type` to `text` instead of requiring that field.

While the request key is active, the server sanitizes messages from `ValueError`,
`TypeError` and `FinvizError` wrapped in `UnexpectedToolError`. Other wrapped
failures return `Tool execution failed`.

## Migration inventory (completed)

| Location | 1.x usage | Completed 2.x migration |
|---|---|---|
| `src/server.py:20` | `from mcp.server.fastmcp import Context, FastMCP` | `from mcp.server.mcpserver import Context, MCPServer` |
| `src/server.py` `FinvizFastMCP.call_tool` | `self.get_context()` and implicit context | Explicit `context` argument and context-scoped key resolver |
| `src/server.py` tool decorators | default structured output | 43 decorators explicitly set `structured_output=True` |
| `src/server.py` `cli_main` | `server.settings.host/port/transport_security` | `host`, `port`, `transport_security` passed to `run(...)` |
| `src/server_instructions.py` | `FastMCP` type hint | `MCPServer` type hint; 3 prompts verified |
| `src/transport_security.py` | `TransportSecuritySettings` | unchanged |
| `src/field_discovery/tools.py` | default structured output | 5 decorators explicitly set `structured_output=True` |
| `deploy/cloud/finviz_cloud/app.py` | post-import auth/settings mutation | constructor auth/provider and shared tool/prompt registries |
| `deploy/cloud/finviz_cloud/provider.py` | auth provider classes | verified under 2.4.0 |
| `scripts/check_mcpb.py` | `serverInfo`, `isError` | `server_info`, `is_error` |
| `tests/*.py` | `mcp.server.fastmcp.exceptions.ToolError` | `mcp.server.mcpserver.exceptions.ToolError` |
| `src/mcp/__init__.py` | `FastMCP` fallback stub | `MCPServer`/`Context` fallback stub |
| `pyproject.toml`, `requirements.txt`, `deploy/cloud/requirements.txt` | `mcp>=1.10.0,<2`, `mcp==1.30.0` | `mcp>=2.4.0,<3`, `mcp==2.4.0` |

## Completed migration checklist

- [x] Updated imports and `FinvizFastMCP.call_tool` for explicit context and `CallToolResult | InputRequiredResult`.
- [x] Preserved per-request key isolation and credential-redacted error conversion.
- [x] Moved transport settings to `run(...)` / app-factory arguments.
- [x] Constructed hosted `MCPServer` with constructor auth and shared registries.
- [x] Updated tests, generated reference, docs, MCPB smoke, and CI smoke dependency.
- [x] Verified Python 3.11/3.12 suites, coverage gate, hosted tests, MCPB smoke, and Docker CI.
- [x] Widened constraints to 2.x and removed the Dependabot `mcp` major ignore.

## Rollback plan

- `main` now uses `mcp>=2.4.0,<3` and hosted `mcp==2.4.0`.
- If a 2.x migration regression is found, revert the migration PR (restoring the 1.x constraints and
  imports) and release a patch from the restored commit. Do not retag or replace existing release assets.
- Existing published 1.x artifacts remain unchanged for consumers pinned to those versions.
