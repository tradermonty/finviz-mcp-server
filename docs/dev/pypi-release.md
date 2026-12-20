# Publishing finviz-mcp-server

A merge never uploads to PyPI. The **PyPI distribution** workflow runs manually on main.
Leave **publish** unchecked to test the build, pipx installation and client configuration.
Download the distributions artifact and compare its SHA-256 hashes with the job summary.

## One-time setup

1. Configure the GitHub environment `pypi` to allow only main and require reviewer approval.
2. In [PyPI account publishing](https://pypi.org/manage/account/publishing/), add a pending GitHub publisher for the first release. For an existing project use its publishing settings.
   Use project `finviz-mcp-server`, owner `tradermonty`, repository `finviz-mcp-server`, workflow `publish.yml`, environment `pypi`.
   No PyPI password or API token belongs in the repository.
3. Verify the project name is available or owned by the intended PyPI account. A pending publisher does not reserve the name.

## Release

1. Review the changelog and unused version in pyproject.toml. Confirm CI passed for the intended main commit.
2. Run **PyPI distribution** from main with that exact version, leaving **publish** unchecked. Inspect the wheel and source archive.
3. Only with release approval, run again with **publish** checked. Review the commit and built artifacts before approving the environment. Uploaded filenames cannot be reused.
4. From a clean pipx installation, run `pipx install finviz-mcp-server`, `finviz-mcp-server --help` and `finviz-mcp-server setup --dry-run`. Confirm the installed version with `pipx list`. Update the installation examples in both READMEs, docs/setup.md and both Pages guides to recommend the verified PyPI package.

See [PyPI Trusted Publishing](https://docs.pypi.org/trusted-publishers/creating-a-project-through-oidc/).

## Official MCP Registry metadata

The first eligible release is 1.0.1. Version 1.0.0 shipped without the
[PyPI ownership marker](https://modelcontextprotocol.io/registry/package-types)
in its long description. Keep the hidden `mcp-name` line in README.md aligned
with `io.github.tradermonty/finviz-mcp-server` in [server.json.in](../../server.json.in).

For each release change the version only in `pyproject.toml`. From a clean
checkout with Python 3.11+ and the build package installed, run

```bash
python -m build
python scripts/build_registry_manifest.py
```

The script checks the project name, version and ownership marker in both
the wheel and the source archive. It writes the two version fields in
`build/mcp/server.json`. Keep this file separate from the PyPI uploads in
`dist/`. Inspect it before approving a release. It describes a local stdio
server with optional client inputs. Never include actual keys or contact
details in the template.
