# Contributing

Thanks for contributing to Finviz MCP Server. For setup, diagnostics, and client configuration, start with [docs/setup.md](docs/setup.md). Detailed development notes are in [docs/development_guide.md](docs/development_guide.md).

## Local setup

```bash
python3.11 -m venv venv
source venv/bin/activate  # macOS/Linux
# Windows: venv\Scripts\activate

pip install -e ".[dev]"
```

## Offline checks

Run these before opening a pull request:

```bash
# Offline tests
pytest -q

# Offline tests with coverage
pytest -m "not e2e" -q --cov=src --cov-report=term-missing

# Formatting and lint
black --check --line-length=88 src/ tests/ desktop/ scripts/*mcpb.py
isort --check-only --profile=black --line-length=88 src/ tests/ desktop/ scripts/*mcpb.py
flake8 src/ tests/ desktop/ scripts/*mcpb.py
mypy src/
```

Live/E2E tests are opt-in and require provider credentials:

```bash
pytest --run-e2e -m e2e
pytest --run-e2e -m e2e tests/test_live_mcp_smoke.py -q
```

Never commit real `FINVIZ_API_KEY` or `EDGAR_USER_AGENT` values. Use synthetic values in tests and fixtures.

## Hosted server checks

The hosted server uses its own dependency pins, including the MCP SDK version that the OAuth integration is tested against. Start a disposable Redis instance on `localhost:6379` before running the tests; tests use database 15 by default and `TEST_REDIS_URL` overrides it.

```bash
pip install -r deploy/cloud/requirements.txt
cd deploy/cloud
black --check --line-length=88 .
isort --check-only --profile=black .
flake8 --max-line-length=88 .
mypy --ignore-missing-imports finviz_cloud
pytest
```

See [deploy/cloud/README.md](deploy/cloud/README.md) for local Redis setup, deployment, and configuration details.

The MCP Python SDK stays on the 1.x line until the 2.x migration checklist passes; see [docs/dev/mcp-sdk-2-migration.md](docs/dev/mcp-sdk-2-migration.md) for the compatibility findings, concrete blockers, and rollback plan.

## Generated documentation

When tool signatures or tool lists change, regenerate the tool reference:

```bash
python scripts/generate_tools_reference.py
```

Update the English and Japanese Pages guides when the tool catalog or setup flow changes. See [docs/development_guide.md](docs/development_guide.md) for documentation checks and release notes.

## Dependency updates

Dependabot groups updates for GitHub Actions and for these Python manifests:

- `/` (`pyproject.toml` and `requirements.txt`)
- `/deploy/cloud/requirements.txt`
- `/scripts/requirements.txt`

Hosted MCP SDK changes are gated by the `Hosted server (deploy/cloud)` CI job, which runs against the pinned `deploy/cloud/requirements.txt`. Docker base-image tags and release-pinned publisher versions are updated manually during release review.

## Security

Do not report vulnerabilities in public issues. Follow [SECURITY.md](SECURITY.md) and redact credentials from all reports.
