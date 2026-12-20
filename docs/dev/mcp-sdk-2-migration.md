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
- `MCPServer` differences that block this codebase (see Inventory):
  - `get_context()` was removed. `MCPServer.call_tool(name, arguments, context=None)` receives the
    context explicitly; the `FinvizFastMCP.call_tool(self, name, arguments)` override both rejects
    the extra argument and relies on `self.get_context()` for the per-request key resolver.
  - `MCPServer.settings` exists, but its configurable fields changed. `host`, `port`,
    `transport_security`, `stateless_http` and `json_response` are no longer settings fields;
    pass them to `run(transport=..., host=..., port=..., transport_security=...)`, `sse_app(...)`
    or `streamable_http_app(stateless_http=..., json_response=..., transport_security=...,
    host=...)`.
  - `_mcp_server` was removed; instructions are the read-only `instructions` constructor argument
    (`MCPServer(name=..., instructions=server_instructions(...))`). Assigning
    `server.instructions = ...` raises `AttributeError: property 'instructions' has no setter`.
  - Auth is constructor input (`MCPServer(auth=..., auth_server_provider=..., token_verifier=...)`);
    the hosted app currently assigns `server.settings.auth`, `server._auth_server_provider` and
    `server._token_verifier` after import. `streamable_http_app()` does not accept auth settings
    directly.
  - `call_tool(...)` returns `CallToolResult | InputRequiredResult`, not the 1.x tuple/list shape.
  - `server._tool_manager` and `Tool.fn` / `Tool.is_async` still exist on instances in 2.4.0 (used
    by `offload_sync_tools`), but they are internals without compatibility guarantees.

## Compatibility test results (isolated mcp==2.4.0)

| Surface | Python 3.11 | Python 3.12 | Result |
|---|---|---|---|
| `import src.server` | FAIL | FAIL | `ModuleNotFoundError: mcp.server.fastmcp` |
| `import src.server_instructions` | FAIL | FAIL | same |
| `import src.transport_security` | OK | OK | compatible |
| `import src.field_discovery.tools` | OK | OK | compatible (`mcp.types.TextContent`) |
| `import src.cli` | OK | OK | CLI dispatch imports the server lazily |
| wheel install + `finviz-mcp-server --help` | OK | — | help works |
| wheel install + server start (no args) | FAIL | — | same import error |
| MCPB launcher (`desktop/main.py`) | FAIL | — | same import error |
| Hosted app `finviz_cloud.app` | FAIL | — | fails at `from src.server import ...`; `finviz_cloud.tokens` and `finviz_cloud.provider` import OK |
| Hosted OAuth + Redis flow | not run | — | blocked at import |
| Docker build/run with 2.x | not run | — | Docker daemon unavailable in the assessment environment; same import failure expected (the image installs the root requirements) |
| Tool schemas / client behavior comparison | not run | — | blocked: the server cannot start under 2.x; the 1.x baseline is 48 tools and 3 prompts via stdio handshake |

## Inventory (files and APIs to change)

| Location | Usage | 2.x action |
|---|---|---|
| `src/server.py:20` | `from mcp.server.fastmcp import Context, FastMCP` | `from mcp.server.mcpserver import Context, MCPServer` |
| `src/server.py:109-126` | `FinvizFastMCP(FastMCP)` overriding `call_tool` and calling `self.get_context()` | `get_context()` is removed; accept `context` in `call_tool(self, name, arguments, context=None)` and pass it through; take the request context from that argument |
| `src/server.py` `@server.tool()` (43 registrations) | tool registration | Re-verify signatures and return handling; `call_tool` returns `CallToolResult \| InputRequiredResult` in 2.x |
| `src/server.py:2524-2531` (`cli_main`) | `server.settings.host/port/transport_security`, `server.run(transport=...)` | `settings` exists but those fields moved; pass `host`, `port`, `transport_security` as `run(...)` / app-factory arguments |
| `src/server_instructions.py:6,40,56,69` | `FastMCP` type hint; `@server.prompt()` (3 prompts) | `MCPServer` type hint; re-verify prompt registration |
| `src/transport_security.py:8` | `TransportSecuritySettings` | unchanged (module present in 2.x) |
| `src/field_discovery/tools.py:20` | `mcp.types.TextContent` | unchanged |
| `deploy/cloud/finviz_cloud/app.py:34-36` | `mcp.server.auth.provider`, `mcp.server.auth.settings`, `mcp.server.transport_security` | modules present; re-verify `AuthSettings` / `ClientRegistrationOptions` fields |
| `deploy/cloud/finviz_cloud/app.py:181-190` | `server._tool_manager.list_tools()`, `tool.fn`, `tool.is_async` | internals still exist in 2.4.0; replace with a supported hook or pin with a contract test |
| `deploy/cloud/finviz_cloud/app.py:254-271` | `server.settings.auth/stateless_http/json_response/transport_security`, `server._auth_server_provider`, `server._token_verifier` | Construct the server with `MCPServer(auth=..., auth_server_provider=..., token_verifier=...)`; module-level server construction must change. `streamable_http_app()` does not take auth settings directly |
| `deploy/cloud/finviz_cloud/app.py:282` | `server._mcp_server.instructions` | `_mcp_server` is removed; pass `instructions=server_instructions(...)` to the `MCPServer(...)` constructor |
| `deploy/cloud/finviz_cloud/provider.py:24-33` | auth provider classes, `mcp.shared.auth` | modules import OK under 2.4.0; re-verify provider protocol methods |
| `scripts/check_mcpb.py:11-12`, `tests/test_live_mcp_smoke.py:15-16`, `tests/test_server_instructions.py:9-10` | `mcp` client / `mcp.client.stdio` | present in 2.x |
| `tests/*.py` (15 files, 19 imports) | `from mcp.server.fastmcp.exceptions import ToolError` | `from mcp.server.mcpserver.exceptions import ToolError` |
| `src/mcp/__init__.py` | fallback stub for environments without `mcp` | update stub names if kept |
| `pyproject.toml:37`, root `requirements.txt:1`, `deploy/cloud/requirements.txt:5` | `mcp>=1.10.0,<2`, `mcp==1.30.0` | widen only after the migration passes the checklist |

## Migration checklist (when the upgrade is scheduled)

1. Branch from `main`; update imports and `FinvizFastMCP.call_tool` to accept the explicit
   `context`; keep per-request key isolation (a hosted request's key wins, empty means no key, and
   it never falls back to `FINVIZ_API_KEY`). Update return handling for
   `CallToolResult | InputRequiredResult`.
2. Construct `MCPServer` with `instructions=server_instructions(...)`; do not assign to
   `server.instructions` after construction. Move transport settings from `server.settings` to
   `run(...)` / app-factory arguments; verify Host/Origin validation and `MCP_ALLOWED_HOSTS` /
   `MCP_ALLOWED_ORIGINS` behavior is unchanged.
3. Update the hosted app to construct the server with 2.x auth arguments (or equivalent), keeping
   the encrypted-token OAuth flow and atomic code redemption. Do not pass auth through
   `streamable_http_app()`.
4. Update `ToolError` imports in tests; run `pytest -q` on Python 3.11 and 3.12 with `--cov=src`
   (gate 90%).
5. Verify wheel and pipx (`scripts/check_pipx.py`), MCPB build + smoke on macOS and Windows
   (`scripts/build_mcpb.py`, `scripts/check_mcpb.py`), Docker build, and the hosted test suite with
   Redis (`deploy/cloud`).
6. Compare the 1.x baseline tool schemas and prompts (48 tools, 3 prompts) with the 2.x build and
   record the diff.
7. Only then widen `pyproject.toml`, root `requirements.txt` and `deploy/cloud/requirements.txt`
   and remove the Dependabot `mcp` major ignore.

## Rollback plan

- Until the checklist passes, `main` stays on `mcp>=1.10.0,<2` and `mcp==1.30.0`; no released
  artifact changes.
- If a migration PR causes a regression, revert the constraint commit (restore `mcp<2` /
  `mcp==1.30.0`) and re-release from the previous commit. 1.x users are unaffected because the
  published PyPI 1.0.1 and MCPB v1.0.1 artifacts remain pinned to 1.x dependencies.
- If a 2.x-compatible release is published and must be withdrawn, publish a patch release with the
  1.x constraints restored. Do not retag or replace existing release assets.
