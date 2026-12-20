"""Documentation must stay aligned with the registered MCP tools and local links."""

import re
from pathlib import Path

import pytest

from src import server

ROOT = Path(__file__).resolve().parents[1]
DOCS = [
    ROOT / "README.md",
    ROOT / "README_ja.md",
    ROOT / "docs" / "tools_reference.md",
    ROOT / "docs" / "development_guide.md",
    ROOT / "docs" / "setup.md",
    ROOT / "tests" / "README.md",
    ROOT / "deploy" / "cloud" / "README.md",
    ROOT / "CONTRIBUTING.md",
    ROOT / "SECURITY.md",
    ROOT / "docs" / "cli.md",
    ROOT / "docs" / "dev" / "release-readiness-1.0.2.md",
]
LEGACY_STRINGS = (
    "finviz_get_",
    "finviz_earnings_",
    "finviz_volume_",
    "finviz_uptrend_",
    "finviz_dividend_",
    "finviz_etf_",
    "finviz_upcoming_",
    "finviz_sector_",
    "finviz_industry_",
    "finviz_country_",
    "finviz_capitalization_",
    "finviz_technical_",
    "export.ashx",
    "IMPLEMENTATION_COMPLETE",
    "MCP_SERVER_PORT",
)


async def test_tools_reference_covers_every_registered_tool():
    tools = await server.server.list_tools()
    reference = (ROOT / "docs" / "tools_reference.md").read_text()
    for tool in tools:
        assert f"## `{tool.name}`" in reference


@pytest.mark.parametrize("path", DOCS, ids=lambda p: p.name)
def test_docs_do_not_reference_legacy_contracts(path):
    text = path.read_text()
    for legacy in LEGACY_STRINGS:
        assert legacy not in text, f"{path.name} contains stale reference: {legacy}"


@pytest.mark.parametrize("path", DOCS, ids=lambda p: p.name)
def test_local_markdown_links_exist(path):
    text = path.read_text()
    for target in re.findall(r"\[[^\]]+\]\(([^)]+)\)", text):
        if target.startswith(("http://", "https://", "#", "mailto:")):
            continue
        target_path = target.split("#", 1)[0]
        if not target_path:
            continue
        resolved = (path.parent / target_path).resolve()
        assert resolved.exists(), f"{path.name} has broken link: {target}"


def test_legacy_test_runners_and_manual_scripts_are_separated():
    assert not (ROOT / "run_tests.py").exists()
    assert not (ROOT / "run_release_tests.py").exists()
    for removed in (
        "test_all_features.py",
        "test_analysis.py",
        "debug_screener.py",
        "run_comprehensive_test.py",
        "test_mcp_system_validation.py",
        "test_volume_surge_screener.py",
        "test_uptrend_screener.py",
        "test_comprehensive_finviz_parameters.py",
    ):
        assert not (ROOT / "tests" / removed).exists()
    manual = ROOT / "scripts" / "manual"
    assert (manual / "README.md").exists()
    assert (manual / "analysis_volume_surge.py").exists()


def test_install_guides_start_with_pypi():
    for name in ("README.md", "README_ja.md", "docs/setup.md"):
        text = (ROOT / name).read_text(encoding="utf-8")
        assert "https://pypi.org/project/finviz-mcp-server/" in text, name
        assert text.split("```bash", 1)[1].strip().splitlines()[0] == (
            "pipx install finviz-mcp-server"
        ), name


def test_readmes_link_ci_and_live_provider_workflows():
    expectations = {
        "README.md": (
            "Passed",
            "Skipped",
            "Failure text",
            "No run in the workflow history",
        ),
        "README_ja.md": (
            "Passed",
            "Skipped",
            "失敗の文言",
            "ワークフロー履歴に実行がない",
        ),
    }
    for name, states in expectations.items():
        text = (ROOT / name).read_text(encoding="utf-8")
        assert "actions/workflows/ci.yml" in text
        assert "actions/workflows/live-smoke.yml" in text
        assert "coverage-xml" in text
        for state in states:
            assert state in text, f"{name} missing state: {state}"


def test_hosted_staging_checklist_covers_required_scenarios():
    checklist = (ROOT / "deploy" / "cloud" / "STAGING_VERIFICATION.md").read_text(
        encoding="utf-8"
    )
    for topic in (
        "Claude",
        "ChatGPT",
        "token",
        "Refresh",
        "reconnect",
        "independent users",
        "proxy",
        "rate",
        "Key rotation",
        "Rollback",
        "Redis outage",
        "revocation",
        "SDK version",
        "redacted",
    ):
        assert topic.lower() in checklist.lower(), f"checklist missing: {topic}"
    assert "old key kept second" in checklist
    assert "removing the old key" in checklist.lower()


def test_readmes_link_contributing_and_security_policies():
    for name, targets in {
        "README.md": ("CONTRIBUTING.md", "SECURITY.md"),
        "README_ja.md": ("CONTRIBUTING.md", "SECURITY.md"),
    }.items():
        text = (ROOT / name).read_text(encoding="utf-8")
        for target in targets:
            assert target in text, f"{name} is missing a link to {target}"


def test_security_policy_advertises_private_reporting():
    text = (ROOT / "SECURITY.md").read_text(encoding="utf-8")
    assert (
        "https://github.com/tradermonty/finviz-mcp-server/security/advisories/new"
        in text
    )
    assert "Do not open a public issue" in text
