# Publishing finviz-mcp-server

A merge never publishes to PyPI or the MCP Registry. The **PyPI distribution** workflow runs manually on main.
Leave **publish** unchecked to test the build, pipx installation and client configuration.
Download the distributions artifact and compare its SHA-256 hashes with the job summary.

For the prepared 1.0.2 release (artifact boundaries, fixes missing from each
artifact, dry-run evidence and post-release checks), see
[release-readiness-1.0.2.md](release-readiness-1.0.2.md).

## One-time setup

1. Configure the GitHub environment `pypi` to allow only main and require reviewer approval.
2. In [PyPI account publishing](https://pypi.org/manage/account/publishing/), add a pending GitHub publisher for the first release. For an existing project use its publishing settings.
   Use project `finviz-mcp-server`, owner `tradermonty`, repository `finviz-mcp-server`, workflow `publish.yml`, environment `pypi`.
   No PyPI password or API token belongs in the repository.
3. Verify the project name is available or owned by the intended PyPI account. A pending publisher does not reserve the name.

## Release

1. Review the changelog and unused version in pyproject.toml. Confirm CI passed for the intended main commit. Run `python scripts/check_documented_cli.py` and confirm the documented CLI matches `--help`.
2. Run **PyPI distribution** from main with that exact version, leaving **publish** unchecked. Inspect the wheel and source archive.
3. Only with release approval, run again with **publish** checked. Review the commit and built artifacts before approving the environment. Uploaded filenames cannot be reused.
4. From a clean pipx installation, run `pipx install finviz-mcp-server`, `finviz-mcp-server --help` and `finviz-mcp-server setup --free --dry-run`. Confirm the installed version with `pipx list`. Verify the installation examples in both READMEs, docs/setup.md and both Pages guides.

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

### First publication and updates

The manual **PyPI distribution** workflow validates the manifest with
`mcp-publisher validate` before upload. This sends the public metadata to
the Registry for validation even on a dry run. If validation is unavailable
or fails, the workflow stops before PyPI publication. Review the
`mcp-registry` artifact and its SHA-256 in the build summary alongside
`distributions`.

Approving a production PyPI release on main also authorizes Registry
publication. After a successful PyPI upload, the `registry` job checks
the manifest digest and uses [GitHub OIDC](https://modelcontextprotocol.io/registry/github-actions)
to publish the same manifest. No long-lived token or provider credentials
are required. When upgrading the publisher, update the version and Linux
amd64 archive SHA-256 together from the [official releases](https://github.com/modelcontextprotocol/registry/releases).

Check the exact version after release. Set `VERSION` to the approved value.

```bash
VERSION=1.0.1
curl -fsS "https://registry.modelcontextprotocol.io/v0.1/servers/io.github.tradermonty%2Ffinviz-mcp-server/versions/$VERSION"
```

Confirm active status and compare the returned server and PyPI versions
with the approved artifact. Check the [public listing](https://registry.modelcontextprotocol.io/?q=finviz).

### Recovery

If PyPI succeeded but the Registry job failed, inspect that job first.
The publisher retries missing PyPI versions for up to four minutes. For
a transient error, choose **Re-run failed jobs** on the original run while
its artifacts are available. Re-running the whole workflow would try to
upload the immutable PyPI files again. The publisher accepts an existing
active version only when the metadata is identical. For conflicting
metadata or a missing ownership marker, fix the source and prepare a fresh
version for approval.
