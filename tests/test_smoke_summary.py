"""Offline checks for the live provider smoke job-summary display."""

from pathlib import Path

from tests.test_live_mcp_smoke import FIELDS, _report

ROOT = Path(__file__).resolve().parents[1]
WORKFLOW = ROOT / ".github" / "workflows" / "live-smoke.yml"


def test_summary_rows_show_passed_skipped_and_failed_states(tmp_path, monkeypatch):
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("SMOKE_SUMMARY", str(summary))
    _report("stocks", "Passed", 3)
    _report("single", "Passed", 1)
    _report("edgar", "Skipped (missing EDGAR_USER_AGENT)")
    _report("stdio", "Missing or invalid required fields")
    text = summary.read_text(encoding="utf-8")
    assert "| stocks | Passed | 3 | ticker, price |" in text
    assert "| single | Passed | 1 | AAPL price |" in text
    assert (
        "| edgar | Skipped (missing EDGAR_USER_AGENT) | - | AAPL form and accession |"
        in text
    )
    assert (
        "| stdio | Missing or invalid required fields | - | "
        "tool count, AAPL price, invalid ticker error |"
    ) in text
    assert set(FIELDS) == {
        "stocks",
        "etfs",
        "single",
        "mixed",
        "news",
        "sectors",
        "sec",
        "edgar",
        "stdio",
    }


def test_summary_rows_only_use_fixed_labels(tmp_path, monkeypatch):
    summary = tmp_path / "summary.md"
    monkeypatch.setenv("SMOKE_SUMMARY", str(summary))
    for path in FIELDS:
        _report(path, "Passed", 1)
    lines = summary.read_text(encoding="utf-8").splitlines()
    assert len(lines) == len(FIELDS)
    for path, line in zip(FIELDS, lines):
        assert line == f"| {path} | Passed | 1 | {FIELDS[path]} |"


def test_report_is_silent_without_summary_path(monkeypatch):
    monkeypatch.delenv("SMOKE_SUMMARY", raising=False)
    _report("stocks", "Passed", 1)


def test_workflow_writes_the_documented_summary():
    workflow = WORKFLOW.read_text(encoding="utf-8")
    assert "| Provider path | Result | Rows or tools | Required fields |" in workflow
    assert "Missing rows indicate collection or runner failure." in workflow
    assert 'export SMOKE_SUMMARY="$GITHUB_STEP_SUMMARY"' in workflow
    assert ">/dev/null 2>&1" in workflow.replace("> /dev/null 2>&1", ">/dev/null 2>&1")
