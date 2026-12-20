# Manual Live Scripts

These scripts are kept outside `tests/` so pytest does not collect them. They are print-oriented diagnostics that call live Finviz/SEC APIs and require credentials (typically `FINVIZ_API_KEY` in `.env` or the environment).

Run from the repository root with the project installed (`pip install -e .`):

```bash
python scripts/manual/analysis_volume_surge.py
python scripts/manual/volume_surge_screener_live.py
python scripts/manual/uptrend_screener_live.py
python scripts/manual/finviz_parameters_live.py
python scripts/manual/mcp_system_validation.py
python scripts/manual/run_comprehensive_test.py
```

For repeatable/CI-safe tests use pytest instead:

```bash
pytest -q
pytest --run-e2e -m e2e
```

These scripts are not part of CI and may need updates if provider endpoints or tool signatures change.
