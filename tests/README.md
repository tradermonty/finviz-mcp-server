# Finviz MCP Server - Test Suite

`tests/` is the pytest entry point for the Finviz MCP Server. Use `pytest` from the project root; there is no separate legacy test runner.

## Test Layers

### Offline suite (default)

```bash
pytest -q
pytest -m "not e2e" -q --cov=src --cov-report=term-missing
```

The default suite uses mocked HTTP/CSV fixtures and is safe for CI. It covers screeners, fundamentals, authentication, export routing, credential redaction, field discovery, EDGAR offline paths, and formatters.

Key files:

- `test_basic.py`, `test_factories.py`, `test_stockdata_integration.py`
- `test_mcp_integration.py`, `test_error_handling.py`, `test_parameter_combinations.py`
- `test_export_migration.py`, `test_finviz_authentication.py`, `test_credential_redaction.py`
- `test_edgar_offline.py`, `test_edgar_lazy_init.py`
- `test_52w_high_low_parsing.py`, `test_custom_screener.py`, `test_market_overview.py`
- `test_moving_average_position.py`, `test_parser_unit_contracts.py`, `test_screener_url_generation.py`
- `test_sma_50_200_invariant.py`, `test_sma_field_parsing.py`, `test_stdio_hygiene.py`
- `test_runtime_config.py`, `test_provider_contracts.py`, `test_live_mcp_smoke.py`
- `field_discovery/`

### Desktop OS subset (macOS / Windows)

CI also runs a portable offline subset on macOS and Windows:

```bash
pytest -q tests/test_cli_setup.py tests/test_skill_install.py \
  tests/test_stdio_hygiene.py tests/test_free_screener.py
```

POSIX permission assertions are skipped on Windows (`chmod` only toggles the
read-only bit), and symlink tests skip where the platform cannot create
symlinks.

### Live / E2E suite (opt-in)

```bash
# All live/E2E tests
pytest --run-e2e -m e2e

# Focused provider smoke
pytest --run-e2e -m e2e tests/test_live_mcp_smoke.py -q
```

Live tests are marked `e2e` and skipped by default. `tests/conftest.py` auto-marks files such as `test_e2e_*`, `test_live_*`, and `test_edgar_api.py`; explicit `pytestmark` is preferred. See `tests/E2E_TESTING.md` for the screener invariant suite.

### Manual live scripts

Print-oriented/manual live scripts are kept out of the pytest collection path in `scripts/manual/` (see `scripts/manual/README.md`). They are not part of CI.

## Quality Checks

```bash
black --check --line-length=88 src/ tests/
isort --check-only --profile=black --line-length=88 src/ tests/
flake8 src/ tests/
mypy src/
```

## Test Environment

```bash
pip install -e ".[dev]"
```

Optional live credentials:

```bash
export FINVIZ_API_KEY=your_finviz_elite_api_key
export EDGAR_USER_AGENT="Your Name your.email@example.com"
```

Do not commit real keys or authenticated URLs. Use synthetic values in fixtures and tests.

## Adding Tests

- Prefer small offline tests with mocked HTTP/CSV responses.
- Mark live tests with `pytest.mark.e2e`; avoid mixing print-only scripts into `tests/`.
- Use `tests/factories.py` for model-shaped fixtures.
- Keep tests independent of order and restore monkeypatched globals.
- Add regression tests when fixing a provider-contract or security bug.
