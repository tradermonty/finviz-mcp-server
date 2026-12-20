# Release readiness: 1.0.2

Status: **prepared, not published.** Publishing requires a separately
authorized release (see [pypi-release.md](pypi-release.md) and
[development_guide.md](../development_guide.md) "Publish an approved MCPB").
Hosted server deployment (`deploy/cloud/`) is separate; see
[deploy/cloud/STAGING_VERIFICATION.md](../../deploy/cloud/STAGING_VERIFICATION.md).

## Version and current artifacts

Next version: **1.0.2** in `pyproject.toml`. The MCP Registry manifest version
(`scripts/build_registry_manifest.py`) and the Claude Desktop bundle manifest
version (`scripts/build_mcpb.py`) are derived from `pyproject.toml` at build
time; there is no separate version field to edit.

| Channel | Version | Commit | Run | Notes |
|---|---|---|---|---|
| PyPI `finviz-mcp-server` | 1.0.0 | `beab4fa` | 50643636843 (PyPI distribution) | first release |
| PyPI `finviz-mcp-server` | 1.0.1 | `eb91ad1` | 50658977409 (PyPI distribution) | |
| Claude Desktop bundle `mcpb-v1.0.1` | 1.0.1 | `fd29234` | 50666504367 (CI) | recorded in `.github/mcpb-release.json` |

## Fixes missing from the current artifacts

PyPI 1.0.1 (`eb91ad1`) lacks changes merged after `eb91ad1`:

- #110 skill, MCP prompts, connection-time guidance, `install-skill`, `setup --with-skill`
- #119 SEC filing dates, #120 share-class tickers
- #121 per-request keys and `deploy/cloud/`
- #125 EDGAR document input validation
- #129 hosted `/connect` rate limit
- #130 (#123 SEC argument validation, #124 rate limiter cleanup, #126 MCPB dotenv guard, #127 `direction="all"` interleave, #128 GARP non-finite metrics)
- #134 SECURITY/CONTRIBUTING, #135 action SHA pins and Dependabot, #136 coverage gate 85%
- #137 desktop OS tests, #138 docs refresh, #139 staging checklist, #140 live smoke visibility
- #131 CLI reference and version notes

Claude Desktop bundle `mcpb-v1.0.1` (`fd29234`) lacks:

- #121 per-request keys, #123, #126, #127, #128 (changes in bundled `src/`)
- #125 EDGAR document input validation
- #122 MCPB release workflow and release record (tooling)
- #129 and #124 are hosted-only (`deploy/cloud/`) and not part of the bundle
- #134–#140 are repository/CI/docs changes, not bundle content

## Changes included in 1.0.2

See `CHANGELOG.md` `Unreleased`, which lists the next-release changes
separately for the PyPI package and the Claude Desktop bundle.

## Upgrade notes

- **PyPI**: `pipx upgrade finviz-mcp-server`. After upgrading, `install-skill`,
  `setup --with-skill`, the MCP prompts and connection-time guidance are
  available. Existing MCP client configuration is unchanged; re-run `doctor`.
- **Claude Desktop bundle**: download the new release from GitHub Releases and
  replace the extension. Do not overwrite the existing `mcpb-v1.0.1` assets.
- **Skill**: The 1.0.1 and 1.0.2 Desktop bundles do not include the skill files. Use the 1.0.2 PyPI CLI for Claude Code or Codex. `install-skill` refuses to overwrite an edited skill directory.
  Move the old `finviz-mcp` folder outside the skills directory before
  reinstalling.
- **Hosted server**: separate deployment; not covered by this release.

## Dry-run verification (2026-12-20)

Run from a checkout at the 1.0.2 commit. No publication was performed.

| Check | Command | Result |
|---|---|---|
| Wheel and sdist | `python -m build` | `finviz_mcp_server-1.0.2-py3-none-any.whl`, `finviz_mcp_server-1.0.2.tar.gz` |
| Metadata | `python -m twine check --strict dist/*` | PASSED (both) |
| pipx install, CLI, skill | `python scripts/check_pipx.py dist/*.whl` | passed (setup, doctor, uninstall, skill installation) |
| Registry manifest | `python scripts/build_registry_manifest.py` | `io.github.tradermonty/finviz-mcp-server@1.0.2`; both version fields 1.0.2 |
| MCPB build | `python scripts/build_mcpb.py` | `finviz-mcp-server-1.0.2.mcpb`, SHA-256 `6ba552a68009f1e0e2aefd07fc72f81cd5a3fe9020e35048d2391d79e5362bbd` |
| MCPB manifest | `npx --yes --ignore-scripts @anthropic-ai/mcpb@2.1.2 validate <manifest>` | schema validation passes; version 1.0.2 |
| MCPB smoke | `python scripts/check_mcpb.py build/mcpb/*.mcpb` | initialized with 48 tools; keyless field discovery and public screener link passed |
| Keyless startup (wheel) | install wheel in a clean venv; stdio handshake with empty `FINVIZ_API_KEY` | 48 tools, 3 prompts, instructions report the missing key, `build_finviz_screener_url` returns a link |
| Documented CLI | `python scripts/check_documented_cli.py` | documented CLI commands match `--help` output |
| Offline tests | `pytest -m "not e2e" -q --cov=src` | 881 passed, 5 skipped, 76 deselected (Python 3.12, 85.89% coverage) |

Released 1.0.1 CLI check (isolated venv from PyPI): `--help` lists `setup`,
`doctor`, `serve`/`run`, `uninstall`; `setup --free --dry-run`,
`doctor --free` and `uninstall --dry-run` work; `install-skill` and
`setup --with-skill` are rejected as invalid arguments (they require 1.0.2).

## Release steps (requires separate authorization)

1. Confirm CI passed on the intended `main` commit and review `CHANGELOG.md`.
2. Follow [pypi-release.md](pypi-release.md): run **PyPI distribution** with
   version `1.0.2` and **publish** unchecked, inspect the artifacts, then run
   again with **publish** checked after approval. The `registry` job publishes
   the manifest with GitHub OIDC.
3. For the Claude Desktop bundle, after a successful `main` CI run, copy the
   version, full commit, run ID and bundle SHA-256 into
   `.github/mcpb-release.json`, update the download links in `README.md`,
   `README_ja.md` and `docs/claude-desktop.md`, and merge the release record
   to publish `mcpb-v1.0.2`.
4. Never replace existing PyPI files or the `mcpb-v1.0.1` release assets.

## Post-release verification

Use a clean pipx environment after publication. The free checks use a temporary
client configuration and need no Finviz key. The skill preview does not write files.

```bash
pipx install finviz-mcp-server==1.0.2
pipx list
finviz-mcp-server --help
check_dir="$(mktemp -d)" || exit 1
finviz-mcp-server setup --free --client claude-desktop --config-path "$check_dir/client.json"
finviz-mcp-server doctor --free --client claude-desktop --config-path "$check_dir/client.json"
finviz-mcp-server install-skill --client codex --dry-run
```

Confirm the installed version is 1.0.2, help lists `install-skill`, doctor
reports a local stdio registration, and the preview prints the Codex destination.

- Registry: set `VERSION=1.0.2` and query
  `https://registry.modelcontextprotocol.io/v0.1/servers/io.github.tradermonty%2Ffinviz-mcp-server/versions/$VERSION`;
  confirm active status and version 1.0.2.
- MCPB: download `finviz-mcp-server-1.0.2.mcpb` and its `.sha256` anonymously,
  verify the checksum and run the following from the repository root with the downloaded file in that directory. Confirm the
  `mcpb-v1.0.2` release.

  ```bash
  python scripts/check_mcpb.py finviz-mcp-server-1.0.2.mcpb
  ```

- Docs: re-check the examples in `README.md`, `README_ja.md` and
  `docs/cli.md` against the installed 1.0.2 CLI, and remove the 1.0.1 version
  notes once 1.0.2 is the published version.
- Hosted server deployment is separate; see
  [deploy/cloud/STAGING_VERIFICATION.md](../../deploy/cloud/STAGING_VERIFICATION.md).
